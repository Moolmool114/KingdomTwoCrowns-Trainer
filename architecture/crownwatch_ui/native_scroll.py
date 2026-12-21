"""Native paint and activation policies for the desktop window."""

import ctypes as c
from ctypes import wintypes as w
import sys


if sys.platform == 'win32':
    _comctl = c.WinDLL('comctl32', use_last_error=True)
    _callback = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, c.c_size_t,
                             c.c_ssize_t, c.c_size_t, c.c_size_t)
    _comctl.SetWindowSubclass.argtypes = w.HWND, _callback, c.c_size_t, c.c_size_t
    _comctl.SetWindowSubclass.restype = w.BOOL
    _comctl.DefSubclassProc.argtypes = w.HWND, w.UINT, c.c_size_t, c.c_ssize_t
    _comctl.DefSubclassProc.restype = c.c_ssize_t
    _comctl.RemoveWindowSubclass.argtypes = w.HWND, _callback, c.c_size_t
    _comctl.RemoveWindowSubclass.restype = w.BOOL
    _activation_guards = {}

    class _WindowPos(c.Structure):
        _fields_ = [('window', w.HWND), ('after', w.HWND), ('x', c.c_int),
                    ('y', c.c_int), ('width', c.c_int), ('height', c.c_int),
                    ('flags', w.UINT)]

    @_callback
    def _discard_copied_pixels(hwnd, message, param, address, ident, discard):
        if message == 0x0046 and address and discard:  # WM_WINDOWPOSCHANGING
            position = _WindowPos.from_address(address)
            if not position.flags & 0x0002:  # SWP_NOMOVE
                position.flags |= 0x0100  # SWP_NOCOPYBITS
        elif message == 0x0082:  # WM_NCDESTROY
            _comctl.RemoveWindowSubclass(hwnd, _discard_copied_pixels, ident)
        return _comctl.DefSubclassProc(hwnd, message, param, address)


    @_callback
    def _mouse_activation(hwnd, message, param, address, ident, _):
        if message == 0x0021:  # WM_MOUSEACTIVATE
            guard = _activation_guards.get(hwnd)
            if guard is not None and guard():
                return 3  # MA_NOACTIVATE. Deliver the mouse message.
        elif message == 0x0082:  # WM_NCDESTROY
            _activation_guards.pop(hwnd, None)
            _comctl.RemoveWindowSubclass(hwnd, _mouse_activation, ident)
        return _comctl.DefSubclassProc(hwnd, message, param, address)


def set_copy_policy(strip, discard):
    if sys.platform == 'win32':
        return bool(_comctl.SetWindowSubclass(strip.winfo_id(), _discard_copied_pixels, 1, int(discard)))
    return False


def guard_mouse_activation(hwnd, guard):
    if sys.platform == 'win32' and hwnd and _comctl.SetWindowSubclass(hwnd, _mouse_activation, 2, 0):
        _activation_guards[hwnd] = guard
        return True
    return False
