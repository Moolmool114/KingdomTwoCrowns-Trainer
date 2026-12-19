"""Hold a complete, owned window image during a geometry change."""
import ctypes as C
from ctypes import wintypes as W
import sys


WS_POPUP = 0x80000000
PRESENT_STYLE = 0x08080080  # NOACTIVATE | LAYERED | TOOLWINDOW
CLICK_THROUGH = 0x20
ULW_OPAQUE = 4
SW_SHOWNOACTIVATE = 4
SRCCOPY = 0x00cc0020
GW_HWNDPREV = 3


class BitmapHeader(C.Structure):
    _fields_ = [
        ('length', W.DWORD), ('width', W.LONG), ('height', W.LONG),
        ('planes', W.WORD), ('bits', W.WORD), ('compression', W.DWORD),
        ('image_size', W.DWORD), ('x_resolution', W.LONG), ('y_resolution', W.LONG),
        ('colors', W.DWORD), ('important', W.DWORD),
    ]


if sys.platform == 'win32':
    user, gdi = C.WinDLL('user32'), C.WinDLL('gdi32')
    user.CreateWindowExW.argtypes = [
        W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int,
        W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p,
    ]
    user.CreateWindowExW.restype = W.HWND
    user.GetClientRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
    user.GetWindowRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
    user.ClientToScreen.argtypes = [W.HWND, C.POINTER(W.POINT)]
    user.IsWindowVisible.argtypes = [W.HWND]
    user.GetWindow.argtypes = [W.HWND, W.UINT]
    user.GetWindow.restype = W.HWND
    user.GetDC.argtypes = [W.HWND]
    user.GetDC.restype = W.HDC
    user.ReleaseDC.argtypes = [W.HWND, W.HDC]
    user.PrintWindow.argtypes = [W.HWND, W.HDC, W.UINT]
    user.UpdateLayeredWindow.argtypes = [
        W.HWND, W.HDC, C.POINTER(W.POINT), C.POINTER(W.SIZE), W.HDC, C.POINTER(W.POINT),
        W.DWORD, C.c_void_p, W.DWORD,
    ]
    user.ShowWindow.argtypes = [W.HWND, C.c_int]
    user.DestroyWindow.argtypes = [W.HWND]
    gdi.CreateCompatibleDC.argtypes = [W.HDC]
    gdi.CreateCompatibleDC.restype = W.HDC
    gdi.CreateDIBSection.argtypes = [W.HDC, C.c_void_p, W.UINT, C.POINTER(C.c_void_p), W.HANDLE, W.DWORD]
    gdi.CreateDIBSection.restype = W.HBITMAP
    gdi.SelectObject.argtypes = [W.HDC, W.HGDIOBJ]
    gdi.SelectObject.restype = W.HGDIOBJ
    gdi.BitBlt.argtypes = [W.HDC,C.c_int,C.c_int,C.c_int,C.c_int,W.HDC,C.c_int,C.c_int,W.DWORD]
    gdi.DeleteObject.argtypes = [W.HGDIOBJ]
    gdi.DeleteDC.argtypes = [W.HDC]


def begin_presenting(window, viewport, *, crop=None, click_through=True):
    if sys.platform != 'win32' or not viewport.winfo_viewable():
        return None
    frame = ScrollPresenter(window, viewport, crop=crop, click_through=click_through)
    if frame.present():
        return frame
    frame.close()
    return None


class ScrollPresenter:
    def __init__(self, window, viewport, *, crop=None, click_through=True):
        self.target = viewport.winfo_id()
        self.owner = int(window.tk.call('wm','frame',window._w),16)
        self.popup = self.dc = self.bitmap = self.original = None
        self.pixels = None
        self.visible = False
        rect = W.RECT()
        if not user.GetClientRect(self.target, C.byref(rect)):
            return
        self.client = rect.right, rect.bottom
        self.crop = crop
        left, top, right, bottom = crop or (0, 0, *self.client)
        if not (0 <= left < right <= rect.right and 0 <= top < bottom <= rect.bottom):
            return
        self.offset = left, top
        self.size = W.SIZE(right-left, bottom-top)
        if not 0 < self.size.cx * self.size.cy <= 8_300_000:
            return
        self.dc = gdi.CreateCompatibleDC(None)
        if not self.dc:
            return
        header = BitmapHeader(C.sizeof(BitmapHeader), self.size.cx, -self.size.cy, 1, 32)
        pixels = C.c_void_p()
        self.bitmap = gdi.CreateDIBSection(self.dc, C.byref(header), 0, C.byref(pixels), None, 0)
        if not self.bitmap:
            return
        self.pixels = pixels.value
        self.original = gdi.SelectObject(self.dc, self.bitmap)
        if not self.original:
            return
        style = PRESENT_STYLE | (CLICK_THROUGH if click_through else 0)
        self.popup = user.CreateWindowExW(style, 'STATIC', '', WS_POPUP,
                                          0, 0, 0, 0, self.owner, None, None, None)

    def unobscured(self, destination):
        x,y = destination.x,destination.y
        right,bottom = x+self.size.cx,y+self.size.cy
        rect = W.RECT()
        hwnd = self.owner
        for _ in range(128):
            hwnd = user.GetWindow(hwnd,GW_HWNDPREV)
            if not hwnd:
                return True
            if hwnd==self.popup or not user.IsWindowVisible(hwnd):
                continue
            if not user.GetWindowRect(hwnd,C.byref(rect)):
                return False
            if rect.left<right and rect.right>x and rect.top<bottom and rect.bottom>y:
                return False
        return False

    def copy_viewport(self, destination):
        if self.unobscured(destination):
            client = user.GetDC(self.target)
            if client:
                try:
                    copied = gdi.BitBlt(self.dc,0,0,self.size.cx,self.size.cy,client,*self.offset,SRCCOPY)
                finally:
                    user.ReleaseDC(self.target,client)
                if copied and self.unobscured(destination):
                    return True
        # Print only our viewport when a separate window intersects it.
        return self.crop is None and bool(user.PrintWindow(self.target,self.dc,2))

    def destination(self):
        if not self.popup or not user.IsWindowVisible(self.target):
            return None
        destination = W.POINT(*self.offset)
        rect = W.RECT()
        if not user.GetClientRect(self.target, C.byref(rect)) or (rect.right,rect.bottom)!=self.client:
            return None
        if not user.ClientToScreen(self.target,C.byref(destination)):
            return None
        return destination

    def publish(self, destination):
        if not destination:
            return False
        source = W.POINT()
        if not user.UpdateLayeredWindow(self.popup,None,C.byref(destination),C.byref(self.size),
                                       self.dc,C.byref(source),0,None,ULW_OPAQUE):
            return False
        if not self.visible:
            user.ShowWindow(self.popup,SW_SHOWNOACTIVATE)
            self.visible = True
        return True

    def present(self):
        destination = self.destination()
        if destination is None or not self.copy_viewport(destination):
            return False
        return self.publish(destination)

    def frame_bytes(self):
        """Return the bytes currently in this presenter's own bitmap."""
        if not self.pixels:
            return None
        return C.string_at(self.pixels, self.size.cx*self.size.cy*4)

    def capture_current(self):
        """Copy the settled viewport without changing the visible cover.

        After a native window move, GetDC may still return a partially
        repainted client for a few frames.  Ask Windows to render the whole
        final client into our owned bitmap instead of reading that transient
        surface.  Keep the normal viewport copy as a fallback.
        """
        destination = self.destination()
        if destination is None:
            return None
        copied = False
        if self.crop is None:
            copied = bool(user.PrintWindow(self.target, self.dc, 2))
        if not copied and not self.copy_viewport(destination):
            return None
        return self.frame_bytes()

    def show_scroll(self, start_frame, end_frame, start_top, end_top, top):
        """Show a frame between two clean viewport snapshots.

        Both snapshots are 32-bit top-down DIBs.  Only vertical scrolls whose
        endpoints overlap by at least a viewport can be composed this way.
        """
        width,height = self.size.cx,self.size.cy
        stride,length = width*4,width*height*4
        if (not self.pixels or start_frame is None or end_frame is None or
                len(start_frame)!=length or len(end_frame)!=length):
            return False
        first,last,top = round(start_top),round(end_top),round(top)
        if abs(first-last)>height:
            return False
        top = max(min(first,last),min(top,max(first,last)))
        if top==last:
            # Keep the terminal frame byte-for-byte identical to the clean
            # native endpoint, including any coincidental overlapping detail.
            C.memmove(self.pixels,end_frame,length)
            return self.publish(self.destination())
        # Rows still present in the old bitmap come from first; rows outside
        # it are the clean lower/upper region in the final bitmap.
        old_start = max(0,first-top)
        old_end = min(height,first+height-top)
        if old_start:
            offset = (top-last)*stride
            C.memmove(self.pixels,end_frame[offset:offset+old_start*stride],old_start*stride)
        if old_end>old_start:
            offset = (top+old_start-first)*stride
            destination = self.pixels+old_start*stride
            size = (old_end-old_start)*stride
            C.memmove(destination,start_frame[offset:offset+size],size)
        if old_end<height:
            offset = (top+old_end-last)*stride
            destination = self.pixels+old_end*stride
            size = (height-old_end)*stride
            C.memmove(destination,end_frame[offset:offset+size],size)
        return self.publish(self.destination())

    def show_frame(self, frame):
        """Publish one already-composed viewport band directly.

        Unlike show_scroll this does not synthesize rows from two snapshots;
        the band came from owned page material, so pointer motion can update
        the cover immediately without waiting for a native repaint.
        """
        if (not self.pixels or frame is None or
                len(frame) != self.size.cx * self.size.cy * 4):
            return False
        C.memmove(self.pixels, frame, len(frame))
        return self.publish(self.destination())

    def close(self):
        if self.popup:
            user.DestroyWindow(self.popup)
            self.popup = None
        if self.original:
            gdi.SelectObject(self.dc,self.original)
            self.original = None
        if self.bitmap:
            gdi.DeleteObject(self.bitmap)
            self.bitmap = None
        if self.dc:
            gdi.DeleteDC(self.dc)
            self.dc = None
        self.pixels = None
