"""A mouse-button state read and one bounded, owned-window transition image."""
import ctypes as C
from ctypes import wintypes as W
import sys

from .scroll_presenter import ScrollPresenter, BitmapHeader, SRCCOPY

MAX_BUFFER_PIXELS = 8_300_000

if sys.platform == 'win32':
    from .scroll_presenter import user, gdi
    user.GetForegroundWindow.restype = W.HWND
    user.GetAsyncKeyState.argtypes = [C.c_int]
    user.GetAsyncKeyState.restype = C.c_short
    user.GetWindowLongW.argtypes = [W.HWND, C.c_int]
    user.SetWindowLongW.argtypes = [W.HWND, C.c_int, C.c_long]
    user.RedrawWindow.argtypes = [W.HWND, C.c_void_p, W.HANDLE, W.UINT]
    user.RedrawWindow.restype = W.BOOL
    user.SendMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    user.SendMessageW.restype = W.LPARAM
    user.FillRect.argtypes = [W.HDC, C.POINTER(W.RECT), W.HBRUSH]
    gdi.StretchBlt.argtypes = [W.HDC,C.c_int,C.c_int,C.c_int,C.c_int,W.HDC,C.c_int,C.c_int,C.c_int,C.c_int,W.DWORD]
    gdi.StretchBlt.restype = W.BOOL
    gdi.SetStretchBltMode.argtypes = [W.HDC,C.c_int]
    gdi.SetBrushOrgEx.argtypes = [W.HDC,C.c_int,C.c_int,C.c_void_p]
    gdi.CreateSolidBrush.argtypes = [W.DWORD]
    gdi.CreateSolidBrush.restype = W.HBRUSH


def pointer_down():
    return sys.platform == 'win32' and bool(user.GetAsyncKeyState(1) & 0x8000)


def set_main_opacity(window, opacity):
    if (sys.platform != 'win32' or not window.winfo_ismapped()
            or window.attributes('-transparentcolor')):
        window.attributes('-alpha', opacity)
        return

    handle = int(window.tk.call('wm', 'frame', window._w), 16)
    style = user.GetWindowLongW(handle, -20)  # GWL_EXSTYLE
    layered = 0x00080000  # WS_EX_LAYERED
    if opacity < 1.0 and not style & layered:
        # Tk remembers the style used during startup and may not add it a second time.
        user.SetWindowLongW(handle, -20, style | layered)
    window.attributes('-alpha', opacity)
    if opacity == 1.0 and style & layered:
        # Tk leaves the redirection surface active even after restoring full opacity.
        user.SetWindowLongW(handle, -20, style & ~layered)
        user.RedrawWindow(handle, None, None, 0x0485)  # FRAME | ALLCHILDREN | ERASE | INVALIDATE


def resize_redraw(widget, enabled):
    if sys.platform != 'win32' or not widget.winfo_exists():
        return False
    handle = widget.winfo_id()
    user.SendMessageW(handle, 0x000B, int(enabled), 0)  # WM_SETREDRAW
    if enabled:
        invalidate_viewport(widget, flush=True)
    return True


def invalidate_viewport(viewport, *, flush=False):
    if sys.platform == 'win32' and viewport.winfo_viewable():
        flags = 0x0001 | 0x0004 | 0x0080  # INVALIDATE | ERASE | ALLCHILDREN
        if flush:
            flags |= 0x0100  # UPDATENOW
        user.RedrawWindow(viewport.winfo_id(), None, None, flags)


def foreground(window):
    if sys.platform != 'win32' or not window.winfo_viewable():return False
    if float(window.attributes('-alpha')) < .01:return False
    return user.GetForegroundWindow() == int(window.tk.call('wm','frame',window._w),16)


class Blend(C.Structure):
    _fields_ = [('operation',W.BYTE),('flags',W.BYTE),('opacity',W.BYTE),('format',W.BYTE)]


class Buffer:
    def __init__(self,width,height):
        self.dc = self.bitmap = self.original = None
        self.pixels = C.c_void_p()
        self.width,self.height = width,height
        self.dc = gdi.CreateCompatibleDC(None)
        if not self.dc:raise OSError('resize_dc')
        try:
            header = BitmapHeader(C.sizeof(BitmapHeader),width,-height,1,32)
            self.bitmap = gdi.CreateDIBSection(self.dc,C.byref(header),0,C.byref(self.pixels),None,0)
            if not self.bitmap:raise OSError('resize_bitmap')
            self.original = gdi.SelectObject(self.dc,self.bitmap)
            if not self.original:raise OSError('resize_selection')
        except Exception:
            self.close();raise

    def close(self):
        if self.original:gdi.SelectObject(self.dc,self.original);self.original=None
        if self.bitmap:gdi.DeleteObject(self.bitmap);self.bitmap=None
        if self.dc:gdi.DeleteDC(self.dc);self.dc=None


class ResizeFrame(ScrollPresenter):
    def __init__(self,window,surface,destination,background):
        width,height = destination
        source = surface.winfo_width(),surface.winfo_height()
        if min(*source,width,height)<=0 or source[0]*source[1]+width*height>MAX_BUFFER_PIXELS:
            raise ValueError('resize_buffer_limit')
        self.window,self.destination = window,(width,height)
        self.base_opacity = max(0.,min(1.,float(window.attributes('-alpha'))))
        self.output = self.brush = None
        try:
            super().__init__(window,surface)
            if not self.popup or not self.original:raise OSError('resize_source')
            color = int(background[1:3],16) | int(background[3:5],16)<<8 | int(background[5:7],16)<<16
            self.brush = gdi.CreateSolidBrush(color)
            if not self.brush:raise OSError('resize_brush')
            user.FillRect(self.dc,C.byref(W.RECT(0,0,self.size.cx,self.size.cy)),self.brush)
            # Render only this child window; never copy desktop pixels outside a shrunken client.
            if not user.PrintWindow(self.target,self.dc,2):raise OSError('resize_capture')
            self.output = Buffer(width,height)
            gdi.SetStretchBltMode(self.output.dc,4)
            gdi.SetBrushOrgEx(self.output.dc,0,0,None)
            # The brief transition consumes client clicks rather than activating old positions.
            user.SetWindowLongW(self.popup,-20,user.GetWindowLongW(self.popup,-20) & ~0x20)
            user.SetWindowLongW(self.popup,-16,user.GetWindowLongW(self.popup,-16) | 0x100)
        except Exception:
            self.close();raise

    @property
    def buffer_bytes(self):
        return (self.size.cx*self.size.cy+self.destination[0]*self.destination[1])*4

    def paint(self,width,height,opacity=255,*,publish=True):
        if not self.output or not self.output.dc:return False
        w,h = self.destination
        rect = W.RECT(0,0,w,h)
        user.FillRect(self.output.dc,C.byref(rect),self.brush)
        if not gdi.StretchBlt(self.output.dc,0,0,width,height,self.dc,0,0,self.size.cx,self.size.cy,SRCCOPY):
            return False
        if not publish:return True
        if not foreground(self.window):return False
        point = W.POINT()
        if not user.ClientToScreen(self.window.winfo_id(),C.byref(point)):return False
        blend = Blend(0,0,max(0,min(255,round(opacity*self.base_opacity))),0)
        size = W.SIZE(w,h)
        if not user.UpdateLayeredWindow(self.popup,None,C.byref(point),C.byref(size),self.output.dc,
                                        C.byref(W.POINT()),0,C.byref(blend),2):return False
        if not self.visible:
            user.ShowWindow(self.popup,4);self.visible=True
        return True

    def close(self):
        if self.output:self.output.close();self.output=None
        if self.brush:gdi.DeleteObject(self.brush);self.brush=None
        if hasattr(self,'popup'):super().close()


def make_frame(window,surface,destination,background):
    if not foreground(window):return None
    # Preserve the user's translucent window without stacking two translucent clients.
    if float(window.attributes('-alpha')) < .995:return None
    return ResizeFrame(window,surface,destination,background)
