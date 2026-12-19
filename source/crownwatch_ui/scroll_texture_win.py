"""Win32 capture primitive for owned off-screen page texture tiles.

The geometry/Tk scheduling lives elsewhere.  This module only paints one
mapped Tk widget into its own top-down 32-bit DIB and returns those bytes,
so a capture failure can never masquerade as transparent or stale texture
rows in :class:`scroll_texture.PageTexture`.
"""
import ctypes as C
from ctypes import wintypes as W
import sys
from time import perf_counter


if sys.platform == 'win32':
    _user = C.WinDLL('user32', use_last_error=True)
    _gdi = C.WinDLL('gdi32', use_last_error=True)

    class _BitmapInfoHeader(C.Structure):
        _fields_ = [
            ('size', W.DWORD), ('width', W.LONG), ('height', W.LONG),
            ('planes', W.WORD), ('bits', W.WORD), ('compression', W.DWORD),
            ('image_size', W.DWORD), ('x_pels', W.LONG), ('y_pels', W.LONG),
            ('colors', W.DWORD), ('important', W.DWORD),
        ]

    _user.PrintWindow.argtypes = [W.HWND, W.HDC, W.UINT]
    _user.PrintWindow.restype = W.BOOL
    _gdi.CreateCompatibleDC.argtypes = [W.HDC]
    _gdi.CreateCompatibleDC.restype = W.HDC
    _gdi.CreateDIBSection.argtypes = [
        W.HDC, C.c_void_p, W.UINT, C.POINTER(C.c_void_p), W.HANDLE, W.DWORD,
    ]
    _gdi.CreateDIBSection.restype = W.HBITMAP
    _gdi.SelectObject.argtypes = [W.HDC, W.HGDIOBJ]
    _gdi.SelectObject.restype = W.HGDIOBJ
    _gdi.DeleteObject.argtypes = [W.HGDIOBJ]
    _gdi.DeleteDC.argtypes = [W.HDC]


class WindowCapturer:
    """Reusable owned DIB for :func:`capture` calls."""

    def __init__(self, width, height):
        if sys.platform != 'win32':
            raise OSError('PrintWindow capture is only available on Windows')
        if width <= 0 or height <= 0:
            raise ValueError('capture dimensions must be positive')
        self.width, self.height = int(width), int(height)
        self.length = self.width * self.height * 4
        self.dc = self.bitmap = self.original = self.bits = None
        self._create()

    def _create(self):
        self.dc = _gdi.CreateCompatibleDC(None)
        if not self.dc:
            raise OSError('CreateCompatibleDC failed')
        header = _BitmapInfoHeader(C.sizeof(_BitmapInfoHeader), self.width,
                                   -self.height, 1, 32, 0, self.length, 0, 0, 0, 0)
        bits = C.c_void_p()
        self.bitmap = _gdi.CreateDIBSection(
            self.dc, C.byref(header), 0, C.byref(bits), None, 0)
        if not self.bitmap:
            self.close()
            raise OSError('CreateDIBSection failed')
        self.bits = bits.value
        self.original = _gdi.SelectObject(self.dc, self.bitmap)
        if not self.original:
            self.close()
            raise OSError('SelectObject failed')

    def capture(self, widget):
        """Return ``(bytes, milliseconds)`` or raise if Windows did not paint."""
        return self.capture_hwnd(widget.winfo_id())

    def capture_hwnd(self, hwnd):
        """Capture by native handle, safe to call from a worker thread."""
        if not self.dc or not self.bits:
            raise RuntimeError('capture buffer is closed')
        hwnd = int(hwnd)
        started = perf_counter()
        painted = _user.PrintWindow(hwnd, self.dc, 2)
        elapsed = (perf_counter() - started) * 1000.
        if not painted:
            raise OSError(f'PrintWindow failed for hwnd {hwnd}')
        return C.string_at(self.bits, self.length), elapsed

    def close(self):
        if self.dc and self.original and self.bitmap:
            _gdi.SelectObject(self.dc, self.original)
        self.original = None
        if self.bitmap:
            _gdi.DeleteObject(self.bitmap)
            self.bitmap = None
        if self.dc:
            _gdi.DeleteDC(self.dc)
            self.dc = None
        self.bits = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def capture_widget_band(texture, root, widget, *, x, y, width, height,
                        clip_height, place_at, capturer_factory=WindowCapturer):
    """Fill one mapped widget, including tall sections, into a page texture.

    ``place_at(offset)`` positions the widget so its local rows starting at
    ``offset`` are inside the top-level visible clip.  Tk must fully process
    that placement (``root.update()``) before Windows is asked to paint it.
    Only the visible run is committed from each tile; painting is assumed
    to have moved rows ``offset`` into the returned frame at that same row.
    Returns per-tile ``(offset, rows, milliseconds)`` measurements.
    """
    if clip_height <= 0:
        raise ValueError('capture clip height must be positive')
    timings = []
    capturer = capturer_factory(width, height)
    try:
        for offset in range(0, height, clip_height):
            rows = min(clip_height, height - offset)
            place_at(offset)
            root.update()
            raw, elapsed = capturer.capture(widget)
            if len(raw) != width * height * 4:
                raise ValueError(
                    f'captured tile length {len(raw)} != {width * height * 4}')
            texture.put_rows(x, y + offset, width, height, raw,
                             source_row=offset, row_count=rows)
            timings.append((offset, rows, elapsed))
    finally:
        capturer.close()
    return timings
