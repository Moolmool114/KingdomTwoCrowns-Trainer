import ctypes as C
from types import SimpleNamespace

import crownwatch_ui.scroll_motion as module
import crownwatch_ui.scroll_presenter as presenter_module
from crownwatch_ui.scroll_motion import ScrollMotion
from crownwatch_ui.scroll_presenter import ScrollPresenter
from crownwatch_ui.scroll_texture import PageTexture


class RawRows(ScrollPresenter):
    """Exercise the real row-copy code without creating a native popup."""

    def __init__(self, width, height):
        self.size = SimpleNamespace(cx=width, cy=height)
        self.storage = C.create_string_buffer(width * height * 4)
        self.pixels = C.addressof(self.storage)
        self.crop = self.target = self.dc = None
        self.shown = None
        self.destination = lambda: object()
        self.publish = lambda destination: setattr(
            self, 'shown', C.string_at(self.pixels, len(self.storage))) or True


def rows(*names):
    # One distinct four-byte RGBA value per viewport row.
    return b''.join(bytes((number, 3, 5, 7)) * 4 for number in names)


def test_clean_scroll_frames_copy_only_complete_old_or_new_rows():
    presenter = RawRows(4, 3)

    assert presenter.show_scroll(rows(30, 31, 32), rows(20, 21, 22), 2, 0, 1)
    assert presenter.shown == rows(21, 30, 31)  # down: revealed row 1 above old
    assert presenter.show_scroll(rows(30, 31, 32), rows(40, 41, 42), 0, 2, 1)
    assert presenter.shown == rows(31, 32, 41)  # up: old middle rows, revealed row 1 below

    # At either endpoint the result is exactly the owned endpoint, untouched.
    assert presenter.show_scroll(rows(30, 31, 32), rows(20, 21, 22), 2, 0, 2)
    assert presenter.shown == rows(30, 31, 32)
    assert presenter.show_scroll(rows(30, 31, 32), rows(20, 21, 22), 2, 0, 0)
    assert presenter.shown == rows(20, 21, 22)


def test_scroll_frame_rejects_disjoint_or_invalid_endpoints():
    presenter = RawRows(4, 3)
    presenter.publish = lambda destination: (_ for _ in ()).throw(AssertionError('must not publish'))
    assert not presenter.show_scroll(rows(30, 31, 32), rows(20, 21, 22), 4, 0, 2)
    assert not presenter.show_scroll(b'A', rows(20, 21, 22), 0, 0, 0)


def test_settled_capture_prefers_printwindow_and_falls_back(monkeypatch):
    presenter = RawRows(2, 1)
    presenter.copy_viewport = lambda destination: (_ for _ in ()).throw(
        AssertionError('PrintWindow succeeded; no direct copy expected'))

    def printed(hwnd, dc, flags):
        assert flags == 2
        C.memmove(presenter.pixels, b'printed!', 8)
        return 1

    monkeypatch.setattr(presenter_module.user, 'PrintWindow', printed)
    assert presenter.capture_current() == b'printed!'

    monkeypatch.setattr(presenter_module.user, 'PrintWindow', lambda *args: 0)

    def fallback(destination):
        C.memmove(presenter.pixels, b'fallback', 8)
        return True

    presenter.copy_viewport = fallback
    assert presenter.capture_current() == b'fallback'


class FakeWindow:
    def __init__(self):
        self.alpha = '1.0'
        self.callbacks = {}
        self.next_job = 1
        self.cancelled = []

    def attributes(self, name):
        assert name == '-alpha'
        return self.alpha

    def after(self, delay, callback):
        job = self.next_job
        self.next_job += 1
        self.callbacks[job] = (delay, callback)
        return job

    def after_cancel(self, job):
        self.cancelled.append(job)
        self.callbacks.pop(job, None)


class FakeCover:
    def __init__(self):
        self.size = SimpleNamespace(cy=100, cx=120)
        self.output = b'first'
        self.final = b'last'
        self.closed = False
        self.shown = []

    def frame_bytes(self):
        return self.output

    def capture_current(self):
        return self.final

    def show_scroll(self, first, last, first_top, last_top, top):
        self.shown.append((first, last, first_top, last_top, top))
        self.output = b'frame-' + str(top).encode()
        return True

    def show_frame(self, frame):
        self.output = frame
        self.shown.append(('texture', frame))
        return True

    def close(self):
        self.closed = True


class FakeUi:
    def __init__(self, window, cover):
        self.window = window
        self.cover = cover
        self.ready = True
        self.preparing_main = False
        self.motion = SimpleNamespace(allowed=True, tracks={})
        self.resize_controller = None
        self.tab_cover = None
        self.page = SimpleNamespace(stack_job=None, layout_dirty=False)
        self.viewport = object()
        self.scroll_top = 0
        self.thumb_history = []
        self.owner = SimpleNamespace(_hud_ui_quiet_until=0.)

    def update_thumb(self, top):
        self.thumb_history.append(top)


def setup_motion(monkeypatch, clock):
    window, cover = FakeWindow(), FakeCover()
    ui = FakeUi(window, cover)
    created = []

    def begin(window_arg, viewport, **kwargs):
        created.append(True)
        return cover

    monkeypatch.setattr(module, 'begin_presenting', begin)
    monkeypatch.setattr(module, 'foreground', lambda window_arg: True)
    monkeypatch.setattr(module, 'monotonic', lambda: clock[0])
    return ScrollMotion(ui), ui, cover, created


def finish_native_settle(motion, window):
    job = motion.job
    assert job is not None
    delay, callback = window.callbacks.pop(job)
    assert delay == module.NATIVE_SETTLE_MS
    callback()


def test_wheel_freezes_then_glides_clean_endpoints(monkeypatch):
    clock = [10.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)

    assert motion.prepare_wheel(200)
    assert created == [True]
    assert motion.controls_thumb() and cover.shown == []
    ui.scroll_top = 20
    motion.wheel_finished(20)
    motion.native_painted()

    assert cover.shown == [] and motion.job is not None
    finish_native_settle(motion, ui.window)
    assert cover.shown[-1] == (b'first', b'last', 0., 20., 0)
    assert motion.controls_thumb()
    clock[0] += .1
    motion._tick()  # halfway through 200 ms: smoothstep(0.5) == 0.5
    assert cover.shown[-1][-1] == 10
    assert ui.thumb_history == [0, 10]

    clock[0] += .11
    motion._tick()
    assert cover.shown[-1][-1] == 20
    assert cover.closed and not motion.busy
    assert ui.thumb_history[-1] == 20


def test_new_wheel_keeps_current_clean_frame_and_restarts_from_it(monkeypatch):
    clock = [20.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)
    assert motion.prepare_wheel(200)
    ui.scroll_top = 20
    motion.wheel_finished(20)
    motion.native_painted()
    finish_native_settle(motion, ui.window)
    clock[0] += .1
    motion._tick()
    assert motion.display_top == 10

    # A second notch freezes the frame actually on screen, not the old or
    # already-final native viewport, and reuses the same owned popup.
    ui.scroll_top = 20
    assert motion.prepare_wheel(220)
    assert created == [True] and not cover.closed
    assert motion.first == b'frame-10' and motion.first_top == 10
    ui.scroll_top = 40
    motion.wheel_finished(40)
    cover.final = b'last-40'
    motion.native_painted()
    finish_native_settle(motion, ui.window)
    clock[0] += .23
    motion._tick()
    assert cover.shown[-1] == (b'frame-10', b'last-40', 10., 40., 40)
    assert cover.closed and not motion.busy


def test_drag_holds_old_view_and_glides_from_release_target(monkeypatch):
    clock = [30.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)
    assert motion.hold_for_drag()
    assert not motion.controls_thumb()
    ui.scroll_top = 30
    motion.drag_finished(30)
    motion.native_painted()
    finish_native_settle(motion, ui.window)
    assert cover.shown[-1][-1] == 0
    clock[0] += 1.
    motion._tick()
    assert cover.shown[-1][-1] == 30
    assert cover.closed and ui.thumb_history == [30]


def test_second_wheel_cancels_pending_endpoint_capture(monkeypatch):
    clock = [35.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)
    assert motion.prepare_wheel(200)
    ui.scroll_top = 20
    motion.wheel_finished(20)
    motion.native_painted()
    old_job = motion.job
    assert old_job is not None

    assert motion.prepare_wheel(220)
    assert old_job in ui.window.cancelled and motion.job is None
    assert motion.pending is None and cover.shown == []
    ui.scroll_top = 40
    motion.wheel_finished(40)
    cover.final = b'last-40'
    motion.native_painted()
    finish_native_settle(motion, ui.window)
    clock[0] += .23
    motion._tick()
    assert cover.shown[-1] == (b'first', b'last-40', 0., 40., 40)
    assert cover.closed and not motion.busy


def test_focus_loss_reveals_native_final_and_cancels_cleanup(monkeypatch):
    clock = [40.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)
    assert motion.prepare_wheel(200)
    ui.scroll_top = 20
    motion.wheel_finished(20)
    motion.native_painted()
    assert motion.job is not None
    ui.motion.allowed = False
    finish_native_settle(motion, ui.window)
    assert cover.closed and not motion.busy
    assert not cover.shown or cover.shown[-1][-1] == 0


def textured_page(height=300):
    texture = PageTexture(120, height)
    frame = b''.join(bytes((row % 256, 0, 0, 255)) * 120
                     for row in range(height))
    texture.put_rows(0, 0, 120, height, frame, source_row=0,
                     row_count=height)
    return texture, frame


def textured_row(frame):
    return frame[0]


def test_texture_wheel_presents_input_directly_and_reveals_native_endpoint(
        monkeypatch):
    clock = [100.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)
    texture, _ = textured_page()
    motion.set_texture(texture)
    assert motion.prepare_wheel(236)
    assert textured_row(cover.output) == 0
    assert motion.controls_thumb() and motion.texture_active
    # No clock tick, endpoint capture or glide is needed for input feedback.
    assert motion.present_texture(20)
    assert textured_row(cover.output) == 20
    assert len(cover.shown) == 2  # initial frame, then direct input frame
    assert motion.present_texture(20) and len(cover.shown) == 2
    ui.scroll_top = 20
    motion.wheel_finished(20)
    assert textured_row(cover.output) == 20
    motion.native_painted()
    assert motion.job is not None and not cover.closed
    finish_native_settle(motion, ui.window)
    assert cover.closed and not motion.busy
    assert all(entry[0] == 'texture' for entry in cover.shown)
    assert ui.thumb_history[-1] == 20 and 20 in ui.thumb_history


def test_texture_second_wheel_keeps_cover_and_endpoint_job_replaced(
        monkeypatch):
    clock = [110.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)
    motion.set_texture(textured_page()[0])
    assert motion.prepare_wheel(236)
    assert motion.present_texture(20)
    ui.scroll_top = 20
    motion.wheel_finished(20)
    motion.native_painted()
    old_job = motion.job
    assert old_job is not None
    ui.scroll_top = 44
    assert motion.prepare_wheel(200)
    assert old_job in ui.window.cancelled and motion.job is None
    assert not cover.closed and textured_row(cover.output) == 20
    assert motion.present_texture(44)
    assert textured_row(cover.output) == 44
    motion.wheel_finished(44)
    motion.native_painted()
    finish_native_settle(motion, ui.window)
    assert cover.closed and not motion.busy


def test_texture_drag_updates_each_real_thumb_position_without_tween(
        monkeypatch):
    clock = [120.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)
    motion.set_texture(textured_page()[0])
    assert motion.hold_for_drag()
    assert not motion.controls_thumb()
    track = []
    for top in (7, 23, 51, 88):
        assert motion.present_texture(top)
        assert textured_row(cover.output) == top
        track.append(top)
    ui.scroll_top = 88
    motion.drag_finished(88)
    motion.native_painted()
    finish_native_settle(motion, ui.window)
    assert cover.closed and not motion.busy
    assert all(entry[0] == 'texture' for entry in cover.shown)
    assert ui.thumb_history[-1] == 88
    assert [textured_row(entry[1]) for entry in cover.shown] == [
        0, 7, 23, 51, 88]


def test_texture_rejects_geometry_mismatch_and_invalidation_closes_cover(
        monkeypatch):
    clock = [130.]
    motion, ui, cover, created = setup_motion(monkeypatch, clock)
    wrong = PageTexture(119, 300)
    motion.set_texture(wrong)
    assert not motion.prepare_wheel(236)
    assert cover.closed and not motion.busy and motion.texture is None

    motion, ui, cover, created = setup_motion(monkeypatch, [131.])
    motion.set_texture(textured_page()[0])
    assert motion.prepare_wheel(236)
    assert motion.texture_active
    motion.invalidate_texture()
    assert cover.closed and not motion.busy and motion.texture is None
