"""Anchor a short GPU transition to a confirmed control change on the main window."""
import ctypes as C
from ctypes import wintypes as W
from dataclasses import dataclass
from hashlib import sha256
import json
import logging
from pathlib import Path
import sys
import tkinter as tk

MAX_PIXELS = 2_000_000
LOGGER = logging.getLogger('KingdomTrainer')


class Region(C.Structure):
    _fields_ = [('x',C.c_int),('y',C.c_int),('w',C.c_int),('h',C.c_int),
                ('source_x',C.c_float),('source_y',C.c_float),
                ('red',C.c_float),('green',C.c_float),('blue',C.c_float),('enabled',C.c_float),
                ('overlay',C.c_float)]


class State(C.Structure):
    _fields_ = [(name,W.LONG) for name in ('result','ready','active','frames','effects')]


class NativeWave:
    def __init__(self, viewport):
        base = Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))
        binary = base/'ui_wave.dll'
        manifest_path = base/'assets/ui_wave.json'
        local = base/'build/ui_wave'
        if not getattr(sys,'frozen',False) and (local/'ui_wave.dll').is_file():
            binary, manifest_path = local/'ui_wave.dll', local/'ui_wave.json'
        manifest = json.loads(manifest_path.read_bytes())
        if manifest.get('schema')!=1 or sha256(binary.read_bytes()).hexdigest()!=manifest.get('sha256'):
            raise OSError('Window motion component has an invalid build')
        self.dll = dll = C.CDLL(str(binary))
        for name,result,args in (
            ('WaveVersion',C.c_uint,()),
            ('WaveCapture',C.c_int,(W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,C.c_void_p)),
            ('WaveCreate',C.c_void_p,(W.HWND,)),
            ('WaveStart',C.c_int,(C.c_void_p,C.POINTER(Region),C.c_void_p,C.c_void_p)),
            ('WaveCancel',None,(C.c_void_p,)),
            ('WaveReadState',None,(C.c_void_p,C.POINTER(State))),
            ('WaveDestroy',None,(C.c_void_p,))):
            method = getattr(dll,name)
            method.restype,method.argtypes = result,args
        if dll.WaveVersion()!=2:
            raise OSError('Window motion component has an incompatible version')
        self.handle = dll.WaveCreate(viewport)
        if not self.handle:
            raise OSError('Window motion player could not be created')

    def capture(self, hwnd, crop, width, height):
        data = (C.c_uint32*(width*height))()
        if self.dll.WaveCapture(hwnd,*crop,width,height,data):
            return data
        return None

    def state(self):
        state = State()
        self.dll.WaveReadState(self.handle,C.byref(state))
        return state

    def show(self, target, before, after):
        return bool(self.dll.WaveStart(self.handle,C.byref(target),before,after))

    def cancel(self):
        self.dll.WaveCancel(self.handle)

    def close(self):
        if self.handle:
            self.dll.WaveDestroy(self.handle)
            self.handle=None


@dataclass(frozen=True,slots=True)
class Crop:
    x: int
    y: int
    width: int
    height: int
    left: int
    top: int


def intersection(view, section):
    vx,vy,vw,vh = view
    sx,sy,sw,sh = section
    left,top = max(vx,sx),max(vy,sy)
    width,height = min(vx+vw,sx+sw)-left,min(vy+vh,sy+sh)-top
    if min(width,height)<16 or width*height>MAX_PIXELS:
        return None
    return Crop(left-vx,top-vy,width,height,left-sx,top-sy)


def client_box(window):
    import win32gui
    hwnd = window.winfo_id()
    x,y = win32gui.ClientToScreen(hwnd,(0,0))
    _,_,width,height = win32gui.GetClientRect(hwnd)
    return x,y,width,height


@dataclass(slots=True)
class Request:
    widget: object
    section: object
    crop: Crop
    region: Region
    previous: object
    read: object
    before: object
    scope: object
    expires: str | None = None
    paint: str | None = None


class SectionWaves:
    def __init__(self, ui, *, enabled=False):
        self.ui,self.root = ui,ui.window
        self.native = self.pending = self.pointer = None
        self.failed = False
        self.submitted = False
        self.enabled = enabled and sys.platform=='win32'

    def _foreground(self):
        import win32gui
        frame = int(self.root.tk.call('wm','frame',self.root._w),16)
        return win32gui.GetForegroundWindow()==frame

    def eligible(self):
        return (self.enabled and self.ui.ready and not self.failed
                and not self.ui.preparing_main and self._foreground())

    def attach(self, widget, read=None, *, choice=None):
        section=widget.master
        while section is not None and not hasattr(section,'_section_wave_tone'):
            section=section.master
        if section is None:
            return
        widget._wave_section=section

        def click(event):
            if not self.enabled or not (0<=event.x<widget.winfo_width() and 0<=event.y<widget.winfo_height()):
                return
            if str(widget.cget('state'))=='disabled':
                return
            point=event.x,event.y
            if read is not None:
                if choice is None or read()!=choice:
                    self.begin(widget,read,point=point)
            else:
                token=self.pointer=(widget,point)
                def clear():
                    if self.pointer is token:self.pointer=None
                self.root.after_idle(clear)
        widget.bind('<ButtonRelease-1>',click,add='+')
        if read is not None:
            def key(_event):
                if self.enabled and str(widget.cget('state'))!='disabled' and (choice is None or read()!=choice):
                    self.begin(widget,read)
            widget.bind('<KeyPress-space>',key,add='+')

    def engine(self):
        if self.native is None:
            try:
                self.native=NativeWave(self.ui.viewport.winfo_id())
            except (OSError,ValueError,KeyError,AttributeError):
                self.failed=True
                LOGGER.warning('[UI_WAVE] Native renderer unavailable',exc_info=True)
        return self.native

    def begin(self,widget,read,*,point=None,scope=None):
        if self.pointer is not None and self.pointer[0] is widget:
            if point is None:point=self.pointer[1]
            self.pointer=None
        section=getattr(widget,'_wave_section',None)
        if section is None or not self.eligible() or not widget.winfo_viewable():
            return None
        self.cancel()
        from pywintypes import error as WinError
        try:
            view = client_box(self.ui.viewport)
            frame = client_box(section)
            crop = intersection(view,frame)
            if crop is None:
                return None
            wx,wy,ww,wh = client_box(widget)
            px,py = point if point is not None else (widget.winfo_width()/2,widget.winfo_height()/2)
            x = wx+px*ww/max(1,widget.winfo_width())-view[0]-crop.x
            y = wy+py*wh/max(1,widget.winfo_height())-view[1]-crop.y
            if not (0<=x<crop.width and 0<=y<crop.height):
                return None
            native=self.engine()
            if native is None or native.state().result<0:
                return None
            # Keep native icon and colour motion visible when both settings are on.
            overlay = bool(self.ui.motion.enabled)
            before = None if overlay else native.capture(section.winfo_id(), (crop.left,crop.top), crop.width,crop.height)
            if not overlay and before is None:
                return None
            color=section._section_wave_tone
            tint=[int(color[pos:pos+2],16)/255 for pos in (1,3,5)]
            region=Region(crop.x,crop.y,crop.width,crop.height,x,y,*tint,0.,overlay)
            request=self.pending=Request(widget,section,crop,region,read(),read,before,scope)
            request.expires=self.root.after(3000,lambda:self.discard(request))
            return request
        except (tk.TclError,WinError):
            return None

    def observed(self,widget,value,selected):
        request=self.pending
        if request is None or request.widget is not widget or request.previous==value:
            return False
        if request.paint is None:
            request.region.enabled=float(bool(selected))
            def painted():
                # Tk's queued control paint runs before the second idle turn.
                request.paint = self.root.after_idle(lambda: self.present(request, value))
            request.paint = self.root.after_idle(painted)
        return True

    def present(self,request,value):
        request.paint=None
        if self.pending is not request:
            return
        self.discard(request)
        from pywintypes import error as WinError
        try:
            if (not self.eligible() or not request.widget.winfo_viewable() or request.read()!=value
                or (request.scope is not None and not request.scope())):
                return
            crop=intersection(client_box(self.ui.viewport),client_box(request.section))
            if crop!=request.crop:
                return
            after=self.native.capture(request.section.winfo_id(),(crop.left,crop.top),crop.width,crop.height)
            if after is not None:
                self.submitted=self.native.show(request.region,request.before,after)
        except (tk.TclError,WinError):
            return

    def discard(self,request):
        if request is None or self.pending is not request:
            return
        self.pending=None
        for name in ('expires','paint'):
            schedule=getattr(request,name)
            if schedule:
                self.root.after_cancel(schedule)
                setattr(request,name,None)

    def cancel(self,_event=None):
        self.pointer=None
        self.discard(self.pending)
        if self.native is not None and self.submitted:
            self.native.cancel()
            self.submitted=False

    def set_enabled(self,enabled):
        self.enabled=bool(enabled) and sys.platform=='win32'
        if not self.enabled:
            self.close()
        self.failed=False

    def close(self):
        self.cancel()
        if self.native is not None:
            self.native.close()
            self.native=None
