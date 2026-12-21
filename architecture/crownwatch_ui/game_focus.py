"""Keep fullscreen Kingdom visible while Windows maps or activates Crownwatch windows."""

import ctypes as C
from ctypes import wintypes as W
import os
from threading import Event, Thread
import cwmodel as tk
from time import monotonic

from win32_bindings import MonitorInfo, fullscreen_client, window_client_rect


EVENT_SYSTEM_FOREGROUND = 3
SW_SHOWNOACTIVATE = 4
WS_POPUP = 0x80000000


class _Placement(C.Structure):
    _fields_ = [('length', W.UINT), ('flags', W.UINT), ('show_cmd', W.UINT),
                ('minimum', W.POINT), ('maximum', W.POINT), ('normal', W.RECT)]


def _signature(api, name, arguments, result):
    fn = getattr(api, name)
    fn.argtypes, fn.restype = arguments, result
    return fn


class GameFocus:
    def __init__(self, root, user):
        self.root, self.user = root, user
        self.owner = None
        self.process_id = os.getpid()
        self.owners={self.process_id}
        if getattr(root,'_shell_pid',0):self.owners.add(root._shell_pid)
        self.last_game = None
        self._restore_request = None
        self._wake = Event()
        self._closed = False
        self._window_class = _signature(user, 'GetClassNameW', [W.HWND, W.LPWSTR, C.c_int], C.c_int)
        self._placement = _signature(user, 'GetWindowPlacement', [W.HWND, C.POINTER(_Placement)], W.BOOL)
        self._restore_window = _signature(user, 'ShowWindowAsync', [W.HWND, C.c_int], W.BOOL)
        watch_type = C.WINFUNCTYPE(None, W.HANDLE, W.DWORD, W.HWND, W.LONG, W.LONG, W.DWORD, W.DWORD)
        watch = _signature(user, 'SetWinEventHook',
                           [W.DWORD, W.DWORD, W.HMODULE, watch_type, W.DWORD, W.DWORD, W.DWORD], W.HANDLE)
        self._unwatch = _signature(user, 'UnhookWinEvent', [W.HANDLE], W.BOOL)
        self._watch_callback = watch_type(self._foreground_changed)
        self.watcher = watch(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None, self._watch_callback, 0, 0, 0)
        self.launch_game = self.foreground_game() or self._fullscreen_game(
            self.user.FindWindowW('UnityWndClass', 'KingdomTwoCrowns'), minimized=True)
        Thread(target=self._restore_loop, name='CrownwatchWindowRestore', daemon=True).start()
        root.bind('<Destroy>', self._destroy, add='+')

    def _pid(self, window):
        pid = W.DWORD()
        if window:
            self.user.GetWindowThreadProcessId(window, C.byref(pid))
        return pid.value

    def _class(self, window):
        name = C.create_unicode_buffer(64)
        self._window_class(window, name, len(name))
        return name.value

    def _fullscreen_game(self, game, *, minimized=False):
        if not game or self._class(game) != 'UnityWndClass':
            return None
        pid = self._pid(game)
        attached = getattr(getattr(self.owner, 'hooker', None), 'pid', None)
        if not pid or (attached and pid != attached):
            return None
        if not attached:
            name = C.create_unicode_buffer(64)
            self.user.GetWindowTextW(game, name, len(name))
            if name.value != 'KingdomTwoCrowns':
                return None
        rect = window_client_rect(self.user, game)
        if rect is None and minimized and self.user.IsIconic(game):
            rect = self._minimized_fullscreen_rect(game)
        if fullscreen_client(self.user, rect):
            return game, pid
        return None

    def _minimized_fullscreen_rect(self, game):
        if not self.user.GetWindowLongW(game, -16) & WS_POPUP:
            return None
        placement = _Placement(length=C.sizeof(_Placement))
        monitor = MonitorInfo(size=C.sizeof(MonitorInfo))
        handle = self.user.MonitorFromWindow(game, 2)
        if not handle or not self._placement(game, C.byref(placement)):
            return None
        if not self.user.GetMonitorInfoW(handle, C.byref(monitor)):
            return None
        area = placement.normal
        # WINDOWPLACEMENT uses work-area coordinates for regular taskbar windows.
        x = area.left + monitor.work.left - monitor.monitor.left
        y = area.top + monitor.work.top - monitor.monitor.top
        return game, x, y, area.right - area.left, area.bottom - area.top

    def _foreground_changed(self, _hook, _event, window, _object, _child, _thread, _time):
        # The event may arrive after another window became foreground.
        if not window or self.user.GetForegroundWindow() != window:
            return
        if self._pid(window) in self.owners:
            if self.last_game:
                self._keep_visible(self.last_game)
        else:
            self.last_game = self._fullscreen_game(window)

    def foreground_game(self):
        current = self.user.GetForegroundWindow()
        if current:
            if self._pid(current) in self.owners:
                return None
            self.last_game = self._fullscreen_game(current)
        elif self.last_game:
            # Win32 can report NULL between deactivation and WM_MOUSEACTIVATE.
            # Retain only a verified fullscreen window from the last foreground event.
            window, pid = self.last_game
            if self._pid(window) != pid or not self.user.IsWindowVisible(window):
                self.last_game = None
            elif not self.user.IsIconic(window):
                self.last_game = self._fullscreen_game(window)
        return self.last_game

    def reveal(self, window):
        """Handle visibility around Tk's synchronous first show or deiconify."""
        game = self.foreground_game()
        if window is self.root:
            game = game or self.launch_game
            self.launch_game = None
        window.deiconify()
        if game:
            self._keep_visible(game)

    def _keep_visible(self, game):
        self._restore_request = game, monotonic() + .22
        self._wake.set()

    def _try_restore(self, game):
        window, pid = game
        foreground_pid = self._pid(self.user.GetForegroundWindow())
        if self._pid(window) != pid or foreground_pid not in (0, pid, *self.owners):
            return True  # This activation is no longer ours to handle.
        if foreground_pid in (0, *self.owners) and self.user.IsIconic(window):
            return bool(self._restore_window(window, SW_SHOWNOACTIVATE))
        return False

    def _restore_loop(self):
        # Unity may minimize a little after the foreground event. Watch only this
        # activation, off the Tk thread, so startup layout or a native drag can continue.
        while True:
            self._wake.wait()
            self._wake.clear()
            if self._closed:
                return
            request = self._restore_request
            game, deadline = request
            while request is self._restore_request and monotonic() < deadline:
                if self._try_restore(game) or self._wake.wait(.012):
                    break

    def _destroy(self, event):
        if event.widget is not self.root:
            return
        if self.watcher:
            self._unwatch(self.watcher)
            self.watcher = None
        self._closed = True
        self._wake.set()


def install(root, user):
    if not isinstance(root, tk.Tk) or root.tk.call('tk', 'windowingsystem') != 'win32':
        return None
    focus = getattr(root, '_crownwatch_game_focus', None)
    if focus is None:
        focus = root._crownwatch_game_focus = GameFocus(root, user)
    return focus
