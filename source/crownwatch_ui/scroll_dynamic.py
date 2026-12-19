"""Incremental, worker-captured page material for direct scroll presentation.

The full-page seed is captured once before the window is revealed.  After
that, stationary ticks recapture only mapped section frames on a worker
thread.  Completed rows patch the owned texture in place; layout changes
compose a new texture from cached section material and let the worker fill
only blocks whose dimensions are not cached yet.

Tk is touched exclusively by the scheduled main-thread ``tick``.  The worker
receives native handles and dimensions only.
"""
from collections import namedtuple
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic

from .scroll_cache import _bgra_pixel, capture_page_texture
from .scroll_texture import PageTexture
from .scroll_texture_win import WindowCapturer


SectionSpec = namedtuple('SectionSpec', 'key name x y width height widget')


class _Block:
    __slots__ = ('pixels', 'covered')

    def __init__(self, width, height, pixels=None, covered=None):
        self.pixels = pixels if pixels is not None else bytearray(width * height * 4)
        self.covered = covered if covered is not None else bytearray(height)


class DynamicScrollCache:
    """Keep scroll material fresh without rebuilding the page on interaction."""

    INTERVAL_MS = 40

    def __init__(self, ui, *, capturer_factory=WindowCapturer):
        self.ui = ui
        self.window = ui.window
        self.capturer_factory = capturer_factory
        self.history = {}
        self.texture = self.specs = self.signature = None
        self.pending = set()
        self.ready = False
        self.started = False
        self.closed = False
        self.job = self.after_job = None
        self.serial = 0
        self.layout_version = 0
        self.activity_mark = 0
        self.was_busy = False
        self.cursor = 0
        self.refresh_soon = True
        self.captures = 0
        self.patches = 0
        self.last_error = ''
        self.background = None
        self._jobs = Queue()
        self._results = Queue()
        self._stopped = Event()
        self.worker = Thread(target=self._work, name='crownwatch-page-capture', daemon=True)
        self.worker.start()

    # -- worker ---------------------------------------------------------
    def _work(self):
        while True:
            data = self._jobs.get()
            if data is None:
                return
            serial, version, mark, key, hwnd, width, height, first, last = data
            raw = None
            error = ''
            started = monotonic()
            try:
                cap = self.capturer_factory(width, height)
                try:
                    if hasattr(cap, 'capture_hwnd'):
                        raw, _ = cap.capture_hwnd(hwnd)
                    else:
                        class Handle:
                            def winfo_id(self, value=hwnd):
                                return value
                        raw, _ = cap.capture(Handle())
                finally:
                    cap.close()
            except Exception as exc:
                error = f'{type(exc).__name__}: {exc}'[:240]
            self._results.put((serial, version, mark, key, raw, error,
                               (monotonic() - started) * 1000., first, last))

    # -- main-thread lifecycle -----------------------------------------
    def prime(self):
        """Synchronously seed all sections while the window is still hidden."""
        if self.closed or self.ui.page is None:
            return False
        try:
            texture = capture_page_texture(self.ui)
            snap = self._snapshot()
            if snap is None:
                raise RuntimeError('page geometry unavailable after seed capture')
            self._archive(texture, snap.specs)
            self._reload(snap, texture)
            self.texture = texture
            self.ready = True
            self.ui.scroll_motion.set_texture(texture)
            self._schedule_tick()
            return True
        except Exception as exc:
            self.last_error = f'{type(exc).__name__}: {exc}'[:240]
            self.ui.scroll_motion.set_texture(None)
            self._schedule_tick()
            return False

    def close(self):
        if self.closed:
            return
        self.closed = True
        self._stopped.set()
        if self.after_job is not None:
            try:
                self.window.after_cancel(self.after_job)
            except Exception:
                pass
            self.after_job = None
        self._jobs.put(None)
        self.texture = None
        self.history.clear()

    def invalidate(self):
        """Geometry/content can no longer be presented from current material."""
        self.layout_version += 1
        self.activity_mark += 1
        self.signature = None
        self.ready = False
        self.refresh_soon = True
        self.pending.clear()
        self.ui.scroll_motion.set_texture(None)

    def touch(self):
        """Ask for the next stationary frames to be recaptured, without a gap."""
        self.refresh_soon = True
        self.cursor = 0

    def _schedule_tick(self):
        if self.closed or self.after_job is not None:
            return
        try:
            self.after_job = self.window.after(self.INTERVAL_MS, self._tick)
        except Exception:
            self.after_job = None

    # -- geometry -------------------------------------------------------
    def _snapshot(self):
        ui = self.ui
        page = ui.page
        if page is None:
            return None
        try:
            width, clip = int(ui.viewport.winfo_width()), int(ui.viewport.winfo_height())
            if width <= 0 or clip <= 0:
                return None
            total = max(clip, int(page.intro_height + page.visible_extent))
            intro_height = max(0, min(total, int(page.intro_height)))
            page_key = str(getattr(page, 'key', ''))
            specs = []
            if intro_height:
                specs.append(SectionSpec(('intro', page_key, width, intro_height),
                                         'intro', 0, 0, width, intro_height, page.intro))
            for name, row in page.sections.items():
                geo = row.get('geometry')
                if not geo:
                    continue
                local_y, height = geo
                y = int(page.intro_height) + int(local_y)
                x = int(row.get('workspace_x', 0) or 0)
                section_width = int(row.get('workspace_width') or width)
                height = int(height)
                if (section_width <= 0 or height <= 0 or x < 0 or
                        x + section_width > width or y < 0 or y + height > total):
                    continue
                specs.append(SectionSpec(('section', page_key, name, section_width, height),
                                         name, x, y, section_width, height, row['frame']))
        except Exception as exc:
            self.last_error = f'snapshot {type(exc).__name__}: {exc}'[:240]
            return None
        sig = (page_key, width, total, tuple(tuple(s)[:5] for s in specs))
        return _Snapshot(sig, width, clip, total, specs)

    def _archive(self, texture, specs):
        if texture is None or not texture.ready:
            return
        stride = texture.width * 4
        for spec in specs:
            row_bytes = spec.width * 4
            pixels = bytearray(row_bytes * spec.height)
            start = spec.y * stride + spec.x * 4
            for row in range(spec.height):
                src = start + row * stride
                dst = row * row_bytes
                pixels[dst:dst + row_bytes] = texture.pixels[src:src + row_bytes]
            self.history[spec.key] = _Block(spec.width, spec.height, pixels,
                                            bytearray(b'\x01') * spec.height)

    # -- composition ----------------------------------------------------
    def _reload(self, snap, existing=None):
        self.signature = snap.signature
        self.specs = snap.specs
        if existing is not None and (existing.width != snap.width or existing.height != snap.height):
            raise ValueError('seed texture dimensions differ from page geometry')
        texture = existing or PageTexture(snap.width, snap.height)
        self.background = _bgra_pixel(self.window, self.ui.page.strip)
        self.pending.clear()
        self.ready = False
        self.ui.scroll_motion.set_texture(None)
        if existing is not None:
            self.texture = texture
            self.ready = True
            self.pending.clear()
            return
        for spec in snap.specs:
            block = self.history.get(spec.key)
            if block is not None and all(block.covered):
                texture.put_frame(spec.x, spec.y, spec.width, spec.height, block.pixels)
            else:
                self.pending.add(spec.key)
        self.texture = texture
        if not self.pending:
            self._finish_composition()

    def _fill_gaps(self):
        texture = self.texture
        if self.background is None or texture is None:
            return
        for start, count in texture.uncovered_runs():
            texture.fill_rect(0, start, texture.width, count, self.background)

    def _finish_composition(self):
        if not self.pending and self.texture is not None:
            self._fill_gaps()
            if self.texture.ready:
                self.ready = True
                self.ui.scroll_motion.set_texture(self.texture)
                return True
        self.ready = False
        return False

    # -- scheduled idle work -------------------------------------------
    def _busy(self):
        ui = self.ui
        if not getattr(ui, 'ready', False) or getattr(ui, 'preparing_main', False):
            return True
        if ui.page is None or not self.window.winfo_exists():
            return True
        motion = getattr(ui, 'scroll_motion', None)
        if motion is None or motion.busy:
            return True
        if ui.dragging_thumb or getattr(ui.motion, 'tracks', None):
            return True
        if getattr(ui, 'tab_cover', None) is not None:
            return True
        resize = getattr(ui, 'resize_controller', None)
        if resize is not None and (resize.waiting or resize.applying):
            return True
        if getattr(ui, 'view_job', None) is not None or getattr(ui.page, 'stack_job', None) is not None:
            return True
        if getattr(ui.page, 'layout_dirty', False):
            return True
        if getattr(ui, 'idle_work', None) is not None and ui.idle_work.busy():
            return True
        try:
            if float(self.window.attributes('-alpha')) < .995:
                return True
        except Exception:
            return True
        from .resize_native import foreground
        return not foreground(self.window)

    def _tick(self):
        self.after_job = None
        if self.closed:
            return
        try:
            self._one_tick()
        except Exception as exc:
            self.last_error = f'tick {type(exc).__name__}: {exc}'[:240]
        finally:
            self._schedule_tick()

    def _one_tick(self):
        busy = self._busy()
        if busy:
            if not self.was_busy:
                self.activity_mark += 1
                self.was_busy = True
            self._drain_results(busy=True)
            return
        self.was_busy = False
        self._drain_results(busy=False)
        snap = self._snapshot()
        if snap is None:
            return
        if self.signature != snap.signature:
            if self.texture is not None and self.specs is not None:
                self._archive(self.texture, self.specs)
            self.layout_version += 1
            self._reload(snap)
        if self.texture is None or self.ui.page is None:
            return
        if self.job is None:
            self._enqueue(snap)

    def _drain_results(self, *, busy):
        while True:
            try:
                serial, version, mark, key, raw, error, elapsed, first, last = \
                    self._results.get_nowait()
            except Empty:
                break
            if self.job is not None and self.job[:2] == (serial, key):
                self.job = None
            if version != self.layout_version or mark != self.activity_mark or busy:
                continue
            if error or raw is None:
                self.last_error = error or 'empty capture'
                continue
            spec = next((item for item in self.specs or () if item.key == key), None)
            if spec is None:
                continue
            block = self.history.get(key)
            if block is None:
                block = self.history[key] = _Block(spec.width, spec.height)
            row_bytes = spec.width * 4
            if len(raw) != row_bytes * spec.height:
                self.last_error = f'capture length {len(raw)} != {row_bytes * spec.height}'
                continue
            raw = bytes(raw)
            first, last = max(0, int(first)), min(spec.height, int(last))
            if last <= first:
                continue
            for row in range(first, last):
                src = row * row_bytes
                dst = src
                block.pixels[dst:dst + row_bytes] = raw[src:src + row_bytes]
                block.covered[row] = 1
            self.captures += 1
            if all(block.covered):
                if key in self.pending:
                    self.texture.put_frame(spec.x, spec.y, spec.width, spec.height, block.pixels)
                    self.pending.discard(key)
                    if not self.pending:
                        self._finish_composition()
                elif self.ready:
                    self.texture.put_rows(spec.x, spec.y + first, spec.width, spec.height,
                                          raw, source_row=first, row_count=last - first)
                    self.patches += 1
            elif key in self.pending:
                # Keep covered rows for a later vertical reveal, but do not
                # publish a partially captured section.
                pass

    def _enqueue(self, snap):
        ui = self.ui
        vp = ui.viewport
        vp_top, clip = vp.winfo_rooty(), snap.clip
        candidates = list(snap.specs)
        count = len(candidates)
        if not count:
            return
        # Missing blocks are visited first so a layout change becomes
        # presentable promptly.  Stable pages refresh one section per tick.
        start = 0 if self.pending else self.cursor % count
        for step in range(count):
            index = (start + step) % count
            spec = candidates[index]
            widget = spec.widget
            try:
                if not widget.winfo_exists() or not widget.winfo_ismapped():
                    continue
                actual_width, actual_height = widget.winfo_width(), widget.winfo_height()
                top = widget.winfo_rooty() - vp_top
            except Exception:
                continue
            if actual_width != spec.width or actual_height != spec.height:
                continue
            first, last = max(0, -top), min(spec.height, clip - top)
            if last <= first:
                continue
            if spec.key in self.pending:
                block = self.history.get(spec.key)
                if block is not None and all(block.covered[row]
                                              for row in range(first, last)):
                    continue
            elif not self.ready:
                continue
            serial = self.serial = self.serial + 1
            job = (serial, self.layout_version, self.activity_mark, spec.key,
                   int(widget.winfo_id()), spec.width, spec.height, first, last)
            self.job = (serial, spec.key)
            self.cursor = index + 1
            self.refresh_soon = False
            self._jobs.put(job)
            return


_Snapshot = namedtuple('_Snapshot', 'signature width clip height specs')
