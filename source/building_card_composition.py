"""Per-pixel-alpha Windows surfaces for the two translucent card designs.

The game and Tk HUD remain on their original windows. A visible card uploads
its small bitmap once, then moves with the same integer camera displacement.
"""
from ctypes import POINTER, Structure, WinDLL, byref, c_int, c_uint, c_void_p, memmove
from ctypes import wintypes as W
from dataclasses import dataclass


class BitmapHeader(Structure):
    _fields_ = [('size',W.DWORD),('width',W.LONG),('height',W.LONG),('planes',W.WORD),
                ('bits',W.WORD),('compression',W.DWORD),('image_size',W.DWORD),('xppm',W.LONG),
                ('yppm',W.LONG),('colors',W.DWORD),('important',W.DWORD)]


class Blend(Structure):
    _fields_ = [(name,W.BYTE) for name in ('op','flags','opacity','alpha_format')]


def _bind(library, name, result, *args):
    method=getattr(library,name)
    method.argtypes=args
    method.restype=result
    return method


u = WinDLL('user32')
g = WinDLL('gdi32')
window = _bind(u,'CreateWindowExW',W.HWND,W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,
               c_int,c_int,c_int,c_int,W.HWND,W.HMENU,W.HINSTANCE,c_void_p)
show = _bind(u,'ShowWindow',W.BOOL,W.HWND,c_int)
destroy = _bind(u,'DestroyWindow',W.BOOL,W.HWND)
set_pos = _bind(u,'SetWindowPos',W.BOOL,W.HWND,W.HWND,c_int,c_int,c_int,c_int,c_uint)
set_region = _bind(u,'SetWindowRgn',c_int,W.HWND,W.HANDLE,W.BOOL)
rectangle_region = _bind(g,'CreateRectRgn',W.HANDLE,c_int,c_int,c_int,c_int)
update = _bind(u,'UpdateLayeredWindow',W.BOOL,W.HWND,W.HDC,POINTER(W.POINT),POINTER(W.SIZE),
               W.HDC,POINTER(W.POINT),W.COLORREF,POINTER(Blend),W.DWORD)
begin_move = _bind(u,'BeginDeferWindowPos',W.HANDLE,c_int)
defer_move = _bind(u,'DeferWindowPos',W.HANDLE,W.HANDLE,W.HWND,W.HWND,c_int,c_int,c_int,c_int,c_uint)
end_move = _bind(u,'EndDeferWindowPos',W.BOOL,W.HANDLE)
create_dc = _bind(g,'CreateCompatibleDC',W.HDC,W.HDC)
drop_dc = _bind(g,'DeleteDC',W.BOOL,W.HDC)
create_bitmap = _bind(g,'CreateDIBSection',W.HBITMAP,W.HDC,POINTER(BitmapHeader),
                      c_uint,POINTER(c_void_p),W.HANDLE,W.DWORD)
select = _bind(g,'SelectObject',W.HGDIOBJ,W.HDC,W.HGDIOBJ)
drop_bitmap = _bind(g,'DeleteObject',W.BOOL,W.HGDIOBJ)

LAYERED = 0x80000
TRANSPARENT = 0x20
TOOLWINDOW = 0x80
NOACTIVATE = 0x8000000
TOPMOST = 0x8
POPUP = 0x80000000
KEEP_STYLE = 0x1 | 0x4 | 0x10  # NOSIZE | NOZORDER | NOACTIVATE
MAX_CARDS = 64
MAX_VISIBLE_BYTES = 16 * 1024 * 1024


@dataclass(slots=True)
class Surface:
    hwnd: int
    key: object = None
    position: tuple = (0,0)
    size: tuple = (0,0)
    base: tuple = (0,0)
    clamp: object = None
    clip: tuple | None = None


def card_clip(origin, size, viewport, extent):
    if extent is None:
        return None
    x,y=origin
    w,h=size
    a,b=viewport
    width,height=extent
    box=max(0,a-x),max(0,b-y),min(w,a+width-x),min(h,b+height-y)
    if box==(0,0,w,h):
        return None
    if box[0]>=box[2] or box[1]>=box[3]:
        return (0,0,0,0)
    return box


def _upload(hwnd, image, origin):
    width,height=image.size
    dc=create_dc(None)
    if not dc:
        return False
    bitmap=None
    previous=None
    try:
        bits=c_void_p()
        header=BitmapHeader(40,width,-height,1,32,0,width*height*4,0,0,0,0)
        bitmap=create_bitmap(dc,byref(header),0,byref(bits),None,0)
        if not bitmap or not bits.value:
            return False
        previous=select(dc,bitmap)
        if not previous or previous==c_void_p(-1).value:
            previous=None
            return False
        pixels=image.convert('RGBa').tobytes('raw','BGRa')
        memmove(bits,pixels,len(pixels))
        return bool(update(hwnd,None,byref(W.POINT(*origin)),byref(W.SIZE(width,height)),dc,
                           byref(W.POINT(0,0)),0,byref(Blend(0,0,255,1)),2))
    finally:
        if previous:
            select(dc,previous)
        if bitmap:
            drop_bitmap(bitmap)
        drop_dc(dc)


class CardComposition:
    def __init__(self, owner, origin):
        self.owner = owner
        self.origin = origin
        self.extent = None
        self.surfaces = {}
        self.seen = set()
        self.bounds = {}
        self.bytes = 0
        self.failed = False
        self.uploads = 0

    def begin(self):
        self.seen.clear()
        self.bytes = 0

    def set_origin(self, origin):
        self.origin=origin

    def _clip(self,surface,position,size):
        box=card_clip(position,size,self.origin,self.extent)
        if box==surface.clip:
            return True
        region=rectangle_region(*box) if box is not None else None
        if box is not None and not region:
            return False
        if not set_region(surface.hwnd,region,True):
            if region:drop_bitmap(region)
            return False
        surface.clip=box
        return True

    def show(self, identity, key, image, box, clamp):
        bytes_used=image.width*image.height*4
        if (self.failed or len(self.seen)>=MAX_CARDS or
                self.bytes+bytes_used>MAX_VISIBLE_BYTES):
            return False
        current=self.surfaces.get(identity)
        new=current is None
        if new:
            if len(self.surfaces)>=MAX_CARDS:
                return False
            hwnd=window(LAYERED|TRANSPARENT|TOOLWINDOW|NOACTIVATE|TOPMOST,
                        'Static',None,POPUP,0,0,1,1,self.owner,None,None,None)
            if not hwnd:
                self.failed=True
                return False
            current=self.surfaces[identity]=Surface(hwnd)
        base=round(box[0]),round(box[1])
        origin=base[0]+self.origin[0],base[1]+self.origin[1]
        if current.key!=key:
            if not _upload(current.hwnd,image,origin):
                self.failed=True
                return False
            self.uploads+=1
        elif origin!=current.position and not set_pos(current.hwnd,None,*origin,0,0,KEEP_STYLE):
            self.failed=True
            return False
        if not self._clip(current,origin,image.size):
            self.failed=True
            return False
        if new:
            show(current.hwnd,4)  # SW_SHOWNOACTIVATE
        current.key,current.base,current.position,current.size,current.clamp=key,base,origin,image.size,clamp
        self.seen.add(identity)
        self.bytes+=bytes_used
        return True

    def end(self, bounds):
        self.bounds=bounds
        stale=self.surfaces.keys()-self.seen
        for identity in stale:
            destroy(self.surfaces.pop(identity).hwnd)

    def move(self, offset, vertical=0):
        changed=[]
        for surface in self.surfaces.values():
            clamp=self.bounds.get(surface.clamp)
            dx=min(max(offset,clamp[0]),clamp[1]) if clamp else offset
            x,y=surface.base
            origin=round(x+self.origin[0]+dx),y+self.origin[1]+vertical
            if surface.position!=origin:
                changed.append((surface,origin))
        if not changed:
            return False
        batch=begin_move(len(changed))
        for surface,origin in changed:
            if not batch:
                break
            batch=defer_move(batch,surface.hwnd,None,*origin,0,0,KEEP_STYLE)
        committed=bool(batch and end_move(batch))
        moved=False
        for surface,origin in changed:
            if (committed or set_pos(surface.hwnd,None,*origin,0,0,KEEP_STYLE)) and self._clip(surface,origin,surface.size):
                surface.position=origin
                moved=True
            else:
                self.failed=True
        return moved

    def close(self):
        for surface in self.surfaces.values():
            destroy(surface.hwnd)
        self.surfaces.clear()
        self.begin()
