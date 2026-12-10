"""Bounded HUD presentation timing. No hooks, game calls or polling threads."""
import ctypes as C
from ctypes import wintypes as W
import math


def compatible_camera_span(previous, current, width):
    """The native renderer can recenter a change below half a screen pixel."""
    return abs(previous-current)*max(1,width) <= current*.5


def content_period(rate, draw_seconds, panning=False, *, native=False):
    """Leave more camera ticks between costly ordinary layouts during panning."""
    interval=1 / min(60, max(1, rate))
    if panning and draw_seconds>=.018:
        ceiling = .160 if native else .100
        return max(interval,min(ceiling,4.25*draw_seconds))
    return max(interval,min(.075,3*draw_seconds))


class MonitorInfo(C.Structure):
    _fields_ = [('size', W.DWORD), ('monitor', W.RECT), ('work', W.RECT),
                ('flags', W.DWORD), ('device', W.WCHAR * 32)]


class DisplayMode(C.Structure):
    _fields_ = [('device', W.WCHAR * 32), ('spec', W.WORD), ('driver', W.WORD),
        ('size', W.WORD), ('extra', W.WORD), ('fields', W.DWORD),
        ('position', W.POINT), ('orientation', W.DWORD), ('fixed', W.DWORD),
        ('color', W.SHORT), ('duplex', W.SHORT), ('y_resolution', W.SHORT),
        ('tt', W.SHORT), ('collate', W.SHORT), ('form', W.WCHAR * 32),
        ('log_pixels', W.WORD), ('bits', W.DWORD), ('width', W.DWORD),
        ('height', W.DWORD), ('flags', W.DWORD), ('frequency', W.DWORD),
        ('icm_method', W.DWORD), ('icm_intent', W.DWORD), ('media', W.DWORD),
        ('dither', W.DWORD), ('reserved1', W.DWORD), ('reserved2', W.DWORD),
        ('pan_width', W.DWORD), ('pan_height', W.DWORD)]


class MotionClock:
    """Use the game's monitor for cheap position-only frames, at most 180 Hz.

    Windows' default timer quantum turned Tk's short waits into ~15.6 ms waits.
    Request precision only while visible world bars are active, release on idle,
    hide, shutdown or mode switch. Full HUD content has a separate user limit.
    """
    def __init__(self):
        self.precise = False
        self._due = self._rate = None
        self._monitor = None
        self._monitor_due = 0.
        self._window = None
        self.refresh = 60
        self.user = C.WinDLL('user32', use_last_error=True)
        self.user.MonitorFromWindow.argtypes = [W.HWND, W.DWORD]
        self.user.MonitorFromWindow.restype = W.HANDLE
        self.user.GetMonitorInfoW.argtypes = [W.HANDLE, C.POINTER(MonitorInfo)]
        self.user.EnumDisplaySettingsW.argtypes = [W.LPCWSTR, W.DWORD, C.POINTER(DisplayMode)]
        self.timer = C.WinDLL('winmm')
        for name in ('timeBeginPeriod', 'timeEndPeriod'):
            fn = getattr(self.timer, name)
            fn.argtypes = [W.UINT]
            fn.restype = W.UINT

    def monitor_rate(self, hwnd, now):
        if not hwnd:
            return self.refresh
        if hwnd == self._window and now < self._monitor_due:
            return self.refresh
        self._window = hwnd
        self._monitor_due = now + 2.
        monitor = self.user.MonitorFromWindow(hwnd, 2)
        if monitor:
            info, mode = MonitorInfo(), DisplayMode()
            info.size, mode.size = C.sizeof(info), C.sizeof(mode)
            if self.user.GetMonitorInfoW(monitor, C.byref(info)) and self.user.EnumDisplaySettingsW(info.device, 0xffffffff, C.byref(mode)):
                self.refresh = max(30, min(180, int(mode.frequency))) if mode.frequency > 1 else 60
                self._monitor = monitor
        return self.refresh

    def set_active(self, active):
        if active and not self.precise:
            self.precise = self.timer.timeBeginPeriod(1) == 0
        elif not active and self.precise:
            self.timer.timeEndPeriod(1)
            self.precise = False
        if not active:
            self._due = self._rate = None

    def delay(self, rate, started, finished):
        period = 1. / max(1, rate)
        if self._rate != rate or self._due is None or started - self._due > period:
            self._due = started
            self._rate = rate
        self._due += period
        # Skip missed deadlines; never burst queued catch-up paints.
        if self._due < finished:
            self._due += math.ceil((finished-self._due)/period)*period
        return max(1, round((self._due-finished)*1000))

    def close(self):
        self.set_active(False)
