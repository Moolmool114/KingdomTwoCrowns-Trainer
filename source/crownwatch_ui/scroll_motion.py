"""Present clean intermediate frames while the native scroll view catches up."""
from time import monotonic

from .idle_work import input_waiting
from .resize_native import foreground
from .scroll_presenter import begin_presenting


FRAME_MS = 11
NATIVE_MS = 16
NATIVE_SETTLE_MS = 64


class ScrollMotion:
    """Animate between two clean owned snapshots behind one layered cover.

    The native layout is allowed to reach its final, painted position under
    the cover.  Only then is that final viewport captured.  Intermediate
    frames copy still-visible rows from the first viewport and newly exposed
    rows from the last one, so every frame shown by the cover is a complete
    viewport rather than a copy of a half-painted native window.
    """

    def __init__(self, ui):
        self.ui = ui
        self.window = ui.window
        self.cover = None
        self.mode = ''
        self.first = self.last = None
        self.first_top = self.display_top = self.last_top = 0.
        self.glide_from = 0.
        self.seconds = .25
        self.pending = None
        self.job = None
        self.started = 0.
        self.gliding = False
        self.presented = None
        # Optional persistent page material.  When supplied, wheel and drag
        # presentation reads directly from this owned texture instead of
        # freezing the old viewport and tweening between captured endpoints.
        self.texture = None

    @property
    def busy(self):
        return self.cover is not None or self.job is not None

    def controls_thumb(self):
        # Wheel/trackpad motion is paced by the clean frames.  During a
        # manual thumb drag the real scrollbar already follows the pointer.
        return self.cover is not None and self.mode == 'wheel'

    def _allowed(self):
        ui = self.ui
        if not getattr(ui, 'ready', False) or getattr(ui, 'preparing_main', False):
            return False
        if not getattr(ui.motion, 'allowed', False):
            return False
        resize = getattr(ui, 'resize_controller', None)
        if resize is not None and getattr(resize, 'waiting', False):
            return False
        if getattr(ui, 'tab_cover', None) is not None:
            return False
        try:
            if float(self.window.attributes('-alpha')) < .995:
                return False
        except Exception:
            return False
        return bool(foreground(self.window))

    def _stop_timer(self):
        if self.job is not None:
            try:
                self.window.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def _stable_layout(self):
        tracks = getattr(self.ui.motion, 'tracks', {})
        if any(isinstance(key, tuple) and key[0] == 'fold' for key in tracks):
            return False
        page = getattr(self.ui, 'page', None)
        if page is None:
            return False
        return (getattr(page, 'stack_job', None) is None and
                not getattr(page, 'layout_dirty', False))

    @property
    def texture_active(self):
        return self.cover is not None and self.texture is not None

    def set_texture(self, texture):
        """Install owned page material for subsequent scroll input."""
        self.texture = texture

    def invalidate_texture(self):
        """Drop material whenever mapped page content or geometry changes."""
        self.texture = None
        if self.cover is not None and not self.gliding and self.first is None:
            self.abort()

    def _texture_frame(self, top, cover=None):
        cover = cover or self.cover
        if self.texture is None or cover is None:
            return None
        if (self.texture.width != cover.size.cx or
                self.texture.height < cover.size.cy):
            return None
        top = max(0, min(int(round(top)),
                         self.texture.height - cover.size.cy))
        return self.texture.viewport(top, cover.size.cy)

    def _show_texture(self, top):
        frame = self._texture_frame(top)
        if frame is None or not self.cover.show_frame(frame):
            return False
        top = max(0, min(int(round(top)),
                         self.texture.height - self.cover.size.cy))
        self.display_top = float(top)
        self.presented = top
        owner = getattr(self.ui, 'owner', None)
        if owner is not None:
            owner._hud_ui_quiet_until = max(
                getattr(owner, '_hud_ui_quiet_until', 0.), monotonic() + .12)
        if self.mode == 'wheel':
            self.ui.update_thumb(top)
        return True

    def present_texture(self, top):
        """Publish a visible frame synchronously for direct manipulation."""
        if (self.cover is None or self.texture is None or
                self.mode not in ('wheel', 'drag')):
            return False
        candidate = max(0, min(int(round(top)),
                               self.texture.height - self.cover.size.cy))
        if candidate == self.presented:
            return True
        if not self._show_texture(candidate):
            self.abort()
            return False
        return True

    def _keep_current(self, mode, seconds):
        """Freeze what is already visible, or capture the clean native view."""
        self._stop_timer()
        self.gliding = False
        if self.cover is not None:
            if self.texture is not None and self.mode in ('wheel', 'drag'):
                self.mode = mode
                self.seconds = max(.001, seconds / 1000)
                self.pending = None
                return True
            frame = self.cover.frame_bytes()
            if frame is None:
                self.abort()
                return False
            self.first = frame
            self.last = None
            self.first_top = self.display_top
            self.mode = mode
            self.seconds = max(.001, seconds / 1000)
            self.pending = None
            return True
        if not self._allowed() or not self._stable_layout():
            return False
        cover = begin_presenting(self.window, self.ui.viewport, click_through=True)
        if cover is None:
            return False
        frame = cover.frame_bytes()
        if frame is None:
            cover.close()
            return False
        if self.texture is not None:
            frame = self._texture_frame(self.ui.scroll_top, cover)
            if frame is None or not cover.show_frame(frame):
                self.texture = None
                cover.close()
                return False
            self.cover = cover
            self.first = self.last = None
            self.first_top = self.display_top = float(self.ui.scroll_top)
            self.last_top = self.first_top
            self.mode = mode
            self.seconds = max(.001, seconds / 1000)
            self.pending = None
            self.presented = int(round(self.display_top))
            return True
        self.cover = cover
        self.first = frame
        self.last = None
        self.first_top = self.display_top = float(self.ui.scroll_top)
        self.last_top = self.first_top
        self.mode = mode
        self.seconds = max(.001, seconds / 1000)
        self.pending = None
        self.presented = None
        return True

    def prepare_wheel(self, duration):
        """Hold the old viewport before a wheel or key scroll starts."""
        return self._keep_current('wheel', duration)

    def hold_for_drag(self):
        """Hold the viewport while the real thumb follows the pointer."""
        return self._keep_current('drag', 180)

    def wheel_finished(self, target):
        if self.cover is None or self.mode != 'wheel':
            return
        self.pending = float(target)
        if self.texture is not None:
            self.present_texture(target)

    def drag_finished(self, target):
        if self.cover is None or self.mode != 'drag':
            return
        self.pending = float(target)
        if self.texture is not None:
            self.present_texture(target)
            return
        distance = abs(self.pending - self.display_top)
        # Hand release gets a short settle rather than a wheel's full glide.
        self.seconds = min(.22, max(.12, (.08 + distance * .00035)))

    def native_painted(self):
        """Let the native window finish presenting, then capture its endpoint."""
        if (self.cover is None or self.pending is None or self.gliding or
                self.job is not None):
            return
        if not self._allowed():
            self.abort()
            return
        if self.texture is not None:
            # Direct frames are already on screen at the native target.
            # Only keep the cover until the underlying native window has
            # actually painted that endpoint, then reveal it without a tween.
            self.job = self.window.after(NATIVE_SETTLE_MS,
                                         self._finish_textured)
            return
        # Layout invalidation runs ahead of the compositor.  Reading the
        # client immediately can still return the preceding move's pixels;
        # even a forced render may land in the last queued client update.
        # Keep the frozen first frame visible across those presentation
        # frames before taking the endpoint snapshot.
        self.job = self.window.after(NATIVE_SETTLE_MS, self._capture_endpoint)

    def _finish_textured(self):
        self.job = None
        if self.cover is None or self.texture is None or self.gliding:
            return
        if not self._allowed():
            self.abort()
            return
        target,self.pending = self.pending,None
        if target is not None and self.presented != int(round(max(0, min(
                target, self.texture.height - self.cover.size.cy)))):
            if not self.present_texture(target):
                return
        self.finish()

    def _capture_endpoint(self):
        self.job = None
        if (self.cover is None or self.pending is None or self.gliding):
            return
        if not self._allowed():
            self.abort()
            return
        target = self.pending
        self.pending = None
        frame = self.cover.capture_current()
        if frame is None:
            self.abort()
            return
        self.last = frame
        self.last_top = float(round(target))
        if (abs(self.last_top - self.display_top) < .5 or
                abs(self.last_top - self.display_top) > self.cover.size.cy or
                not self._allowed()):
            self.abort()
            return
        self.gliding = True
        self.glide_from = self.display_top
        self.started = monotonic()
        self.presented = None
        self._tick()

    def _tick(self):
        self.job = None
        if (self.cover is None or not self.gliding or self.last is None):
            return
        if not self._allowed():
            self.abort()
            return
        fraction = (monotonic() - self.started) / max(.001, self.seconds)
        if fraction >= 1.:
            fraction = 1.
        eased = fraction * fraction * (3. - 2. * fraction)
        top = round(self.glide_from + (self.last_top - self.glide_from) * eased)
        if top != self.presented:
            if not self.cover.show_scroll(
                    self.first, self.last, self.first_top, self.last_top, top):
                self.abort()
                return
            self.presented = top
            self.display_top = float(top)
            owner = getattr(self.ui, 'owner', None)
            if owner is not None:
                owner._hud_ui_quiet_until = max(
                    getattr(owner, '_hud_ui_quiet_until', 0.), monotonic() + .12)
            if self.mode == 'wheel':
                self.ui.update_thumb(top)
        if fraction >= 1.:
            self.finish()
            return
        self.job = self.window.after(FRAME_MS, self._tick)

    def finish(self):
        self._stop_timer()
        if self.cover is not None:
            self.cover.close()
        self.cover = None
        self.first = self.last = None
        self.mode = ''
        self.pending = None
        self.gliding = False
        self.presented = None
        if getattr(self.ui, 'ready', False):
            try:
                self.ui.update_thumb(self.ui.scroll_top)
            except Exception:
                pass

    def abort(self):
        """Reveal the native view after it changed layout, focus or geometry."""
        self.finish()
