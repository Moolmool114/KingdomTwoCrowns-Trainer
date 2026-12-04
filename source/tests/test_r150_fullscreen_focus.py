"""Exercise fullscreen detection, activation and keyboard recovery independently of HUD state."""

import ctypes as C
from types import SimpleNamespace as NS

from crownwatch_ui.game_focus import GameFocus


def test_fullscreen_detection_uses_the_live_game_before_connection():
    def rectangle(_, output):
        output._obj.right, output._obj.bottom = 2560, 1440
        return True

    def monitor(_, output):
        return rectangle(None, C.byref(output._obj.monitor))

    focus = GameFocus.__new__(GameFocus)
    focus.owner = None
    focus.last_game = None
    focus.process_id = 7
    focus._pid = lambda _: 123
    focus._class = lambda _: 'UnityWndClass'
    focus.user = NS(GetForegroundWindow=lambda: 11, GetWindowTextW=lambda _, name, __: setattr(name, 'value', 'KingdomTwoCrowns'),
                    IsIconic=lambda _: False, IsWindowVisible=lambda _: True, GetClientRect=rectangle,
                    ClientToScreen=lambda *_: True, MonitorFromWindow=lambda *_: 4, GetMonitorInfoW=monitor)
    assert focus.foreground_game() == (11, 123)
    focus.user.GetForegroundWindow = lambda: None
    assert focus.foreground_game() == (11, 123)
    focus.user.GetForegroundWindow = lambda: 11
    focus.owner = NS(hooker=NS(pid=124), _hud_window_state=(11, 0, 0, 2560, 1440))
    assert focus.foreground_game() is None
    focus.owner.hooker.pid = 123
    focus.user.GetClientRect = lambda *_: False
    assert focus.foreground_game() is None  # stale HUD geometry cannot keep the guard active


def test_only_a_minimized_fullscreen_popup_is_eligible_at_launch():
    focus = GameFocus.__new__(GameFocus)

    def placement(_, result):
        result._obj.normal.right = 2560
        result._obj.normal.bottom = 1440
        return 1

    focus._placement = placement
    focus.user = NS(GetWindowLongW=lambda *_: 0x80000000, MonitorFromWindow=lambda *_: 1,
                    GetMonitorInfoW=lambda *_: 1)
    assert focus._minimized_fullscreen_rect(10) == (10, 0, 0, 2560, 1440)
    focus.user.GetWindowLongW = lambda *_: 0x00C00000
    assert focus._minimized_fullscreen_rect(10) is None


def test_foreground_events_cover_opening_and_do_not_reopen_game_for_other_apps():
    focus = GameFocus.__new__(GameFocus)
    focus.process_id = 7
    focus._pid = {10: 123, 20: 7, 30: 44}.get
    focus._fullscreen_game = lambda window: (10, 123) if window == 10 else None
    restores = []
    focus._keep_visible = restores.append
    focus.user = NS()

    def event(window):
        focus.user.GetForegroundWindow = lambda: window
        focus._foreground_changed(None, 3, window, 0, 0, 0, 0)

    event(10)
    event(20)
    event(30)
    event(20)
    assert restores == [(10, 123)]


def test_keyboard_recovery_reveals_the_same_game_without_foreground_activation():
    focus = GameFocus.__new__(GameFocus)
    focus.process_id = 7
    completed = []
    focus._pid = {11: 123, 22: 7, 33: 10}.get
    def restore(window, command):
        completed.append((window, command))
        return True
    focus._restore_window = restore
    focus.user = NS(GetForegroundWindow=lambda: 22, IsIconic=lambda hwnd: hwnd == 11)
    assert focus._try_restore((11, 123))
    assert completed == [(11, 4)]
    focus.user.GetForegroundWindow = lambda: 33
    assert focus._try_restore((11, 123))
    focus.user.GetForegroundWindow = lambda: 22
    assert focus._try_restore((11, 124))
    assert completed == [(11, 4)]
