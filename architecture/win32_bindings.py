"""One-time, pointer-width-correct declarations; no process or window queries."""
import ctypes as C
from ctypes import wintypes as W

class MonitorInfo(C.Structure):
    _fields_ = [('size', W.DWORD), ('monitor', W.RECT), ('work', W.RECT), ('flags', W.DWORD)]

def configure_memory_api(api=None):
    api=api or C.windll.kernel32
    signatures={
        'VirtualAllocEx':([W.HANDLE,C.c_void_p,C.c_size_t,W.DWORD,W.DWORD],C.c_void_p),
        'VirtualFreeEx':([W.HANDLE,C.c_void_p,C.c_size_t,W.DWORD],W.BOOL),
    }
    for name,(args,result) in signatures.items():
        fn=getattr(api,name);fn.argtypes=args;fn.restype=result
    return api

def configure_win32(kernel,user,gdi):
    configure_memory_api(kernel)
    signatures={
        'OpenProcess':([W.DWORD,W.BOOL,W.DWORD],W.HANDLE),
        'CloseHandle':([W.HANDLE],W.BOOL),
        'CreateToolhelp32Snapshot':([W.DWORD,W.DWORD],W.HANDLE),
        'Process32FirstW':([W.HANDLE,C.c_void_p],W.BOOL),
        'Process32NextW':([W.HANDLE,C.c_void_p],W.BOOL),
        'GetExitCodeProcess':([W.HANDLE,C.POINTER(W.DWORD)],W.BOOL),
        'QueryFullProcessImageNameW':([W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)],W.BOOL),
    }
    for name,(args,result) in signatures.items():
        fn=getattr(kernel,name);fn.argtypes=args;fn.restype=result
    signatures={
        'GetForegroundWindow':([],W.HWND),
        'SetForegroundWindow':([W.HWND],W.BOOL),
        'FindWindowW':([W.LPCWSTR,W.LPCWSTR],W.HWND),
        'GetWindowThreadProcessId':([W.HWND,C.POINTER(W.DWORD)],W.DWORD),
        'IsIconic':([W.HWND],W.BOOL),'IsWindowVisible':([W.HWND],W.BOOL),
        'GetAncestor':([W.HWND,W.UINT],W.HWND),
        'GetClientRect':([W.HWND,C.POINTER(W.RECT)],W.BOOL),
        'ClientToScreen':([W.HWND,C.POINTER(W.POINT)],W.BOOL),
        'GetWindow':([W.HWND,W.UINT],W.HWND),
        'ShowWindow':([W.HWND,C.c_int],W.BOOL),
        'MonitorFromWindow':([W.HWND,W.DWORD],W.HANDLE),
        'GetMonitorInfoW':([W.HANDLE,C.POINTER(MonitorInfo)],W.BOOL),
        'WindowFromPoint':([W.POINT],W.HWND),
        'GetCursorPos':([C.POINTER(W.POINT)],W.BOOL),'GetDoubleClickTime':([],W.UINT),
        'GetAsyncKeyState':([C.c_int],C.c_short),
        'GetWindowTextW':([W.HWND,W.LPWSTR,C.c_int],C.c_int),
        'EnumWindows':([C.c_void_p,W.LPARAM],W.BOOL),
        'GetWindowLongW':([W.HWND,C.c_int],W.LONG),
        'SetWindowLongW':([W.HWND,C.c_int,W.LONG],W.LONG),
        'SetWindowPos':([W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT],W.BOOL),
        'RedrawWindow':([W.HWND,C.c_void_p,W.HANDLE,W.UINT],W.BOOL),
        'SendMessageW':([W.HWND,W.UINT,C.c_size_t,C.c_ssize_t],C.c_ssize_t),
    }
    for name,(args,result) in signatures.items():
        fn=getattr(user,name);fn.argtypes=args;fn.restype=result
    gdi.AddFontResourceExW.argtypes=[W.LPCWSTR,W.DWORD,C.c_void_p]
    gdi.AddFontResourceExW.restype=C.c_int


def hud_foreground_owned(user, foreground, game):
    """Use the same focus rule before scheduling and before presenting a frame."""
    if not foreground or foreground == game:
        return True
    import os
    from ctypes import byref
    from ctypes.wintypes import DWORD

    owner = DWORD()
    reader = getattr(user, 'GetWindowThreadProcessId', None)
    if reader is not None:
        reader(foreground, byref(owner))
    return owner.value == os.getpid()


def stack_hud_over_game(user, overlay, game):
    """Insert one window directly above the game, in the game's Z-order group."""
    flags = 0x0213  # NOOWNERZORDER | NOACTIVATE | NOMOVE | NOSIZE
    if not game:
        return user.SetWindowPos(overlay,-1,0,0,0,0,flags)
    game_top = bool(user.GetWindowLongW(game,-20)&0x8)
    if bool(user.GetWindowLongW(overlay,-20)&0x8)!=game_top:
        if not user.SetWindowPos(overlay,-1 if game_top else -2,0,0,0,0,flags):
            return False
    previous = user.GetWindow(game,3)  # GW_HWNDPREV
    if previous==overlay:
        return True
    if not previous or bool(user.GetWindowLongW(previous,-20)&0x8)!=game_top:
        previous = -1 if game_top else 0
    return user.SetWindowPos(overlay,previous,0,0,0,0,flags)


def window_client_rect(user, window):
    """Read a visible top-level client's rect in screen coordinates."""
    if not window or user.IsIconic(window) or not user.IsWindowVisible(window):
        return None
    area, origin = W.RECT(), W.POINT()
    if not user.GetClientRect(window, C.byref(area)) or not user.ClientToScreen(window, C.byref(origin)):
        return None
    return window, origin.x, origin.y, area.right - area.left, area.bottom - area.top


def fullscreen_client(user, rect):
    """Recognize a monitor-sized game client, including borderless fullscreen."""
    if not rect or not rect[0]:
        return False
    game, x, y, width, height = rect
    monitor = user.MonitorFromWindow(game, 2)
    info = MonitorInfo(size=C.sizeof(MonitorInfo))
    if not monitor or not user.GetMonitorInfoW(monitor, C.byref(info)):
        return False
    area = info.monitor
    return all(abs(a-b)<=2 for a,b in zip((x,y,x+width,y+height),
               (area.left,area.top,area.right,area.bottom)))


def show_without_activation(user, hwnd, raise_window=True):
    # SW_SHOWNOACTIVATE also restores a minimized window without taking focus.
    user.ShowWindow(hwnd, 4)
    user.SetWindowPos(hwnd, 0 if raise_window else None, 0, 0, 0, 0,
                      0x0013 | (0 if raise_window else 0x0004))


def game_client_cursor(user, rect, *, search_window=None, captured=False):
    if not rect or not rect[0]:
        return None
    game, x, y, width, height = rect
    point = W.POINT()
    if not user.GetCursorPos(C.byref(point)):
        return None
    px, py = point.x-x, point.y-y
    if captured:
        return px,py
    if 0<=px<width and 0<=py<height:
        target = user.WindowFromPoint(point)
        if target and (target in (game, search_window) or user.GetAncestor(target,2)==game):
            return px,py
    return None
