"""On-demand motion, caption art and rounded surfaces for the native review."""
from dataclasses import dataclass
import math
import re
import time
import tkinter as tk

PREFIX = re.compile(r'^[\u2190-\u21ff\u2300-\u23ff\u25a0-\u27ff\u2b00-\u2bff\U0001F000-\U0001FAFF\ufe0f\u200d]+(?=\s)')


def caption_parts(caption):
    label = caption.strip()
    if label.startswith('◆ '):
        label = label[2:].lstrip()
    match = PREFIX.match(label)
    if match:
        return match.group(), label[match.end():].strip()
    return '', label


def mix(base, accent, amount):
    return '#'+''.join(f'{round(int(base[i:i+2],16)*(1-amount)+int(accent[i:i+2],16)*amount):02x}'
                       for i in (1,3,5))


def show_art(widget, image):
    widget.configure(image=image,compound='left')
    widget._review_art = image


def watch(variable, widget, callback):
    token = variable.trace_add('write',callback)
    widget.bind('<Destroy>',lambda event:variable.trace_remove('write',token) if event.widget==widget else None,add='+')


def ease_out(value):
    return 1-(1-value)**3


def ease_in_out(value):
    return value*value*(3-2*value)


@dataclass
class Transition:
    start: float
    seconds: float
    paint: object
    finish: object
    curve: object


class Motion:
    """One Tk timer for active transitions. Closed and idle views queue nothing."""

    def __init__(self, root):
        self.root = root
        self.enabled = True
        self.background_quiet = True
        self.foreground = False
        self.focus_job = None
        root.bind('<FocusIn>', self._focus_event, add='+')
        root.bind('<FocusOut>', self._focus_event, add='+')
        self.tracks = {}
        self.job = None
        self.clock = time.perf_counter
        self.ticks = 0
        self.peak = 0
        root.bind('<Destroy>',self._destroy,add='+')

    @property
    def allowed(self):
        return self.enabled and (self.foreground or not self.background_quiet)

    def set_background_quiet(self, enabled):
        self.background_quiet = bool(enabled)
        if not self.allowed:self.settle()

    def _focus_event(self, event):
        if self.focus_job is not None:self.root.after_cancel(self.focus_job)
        self.focus_job = self.root.after_idle(self._check_focus)

    def _check_focus(self):
        if self.focus_job is not None:
            self.root.after_cancel(self.focus_job)
        self.focus_job = None
        try:self.foreground = self.root.focus_displayof() is not None
        except tk.TclError:self.foreground = False
        if not self.foreground:
            import os,sys
            if sys.platform == 'win32':
                import ctypes as C
                from ctypes import wintypes as W
                user=C.windll.user32
                user.GetForegroundWindow.restype=W.HWND
                user.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)]
                pid=W.DWORD();user.GetWindowThreadProcessId(user.GetForegroundWindow(),C.byref(pid))
                self.foreground=pid.value==os.getpid()
        if not self.allowed:
            self.settle()
            ui=getattr(self.root,'_crownwatch_ui',None)
            if ui is not None:ui.cancel_thumb_drag()

    def can_start(self):
        if self.enabled and self.background_quiet and (self.focus_job is not None or not self.foreground):
            self._check_focus()
        return self.allowed

    def _destroy(self, event):
        if event.widget==self.root:
            if self.focus_job is not None:
                self.root.after_cancel(self.focus_job);self.focus_job=None
            self.tracks.clear()
            self._disarm()

    def set_enabled(self, on):
        self.enabled = bool(on)
        if not self.enabled:
            self.settle()

    def animate(self, key, duration, paint, finish=None, curve=ease_out):
        self.tracks.pop(key,None)
        if not self.can_start():
            paint(1.)
            if finish is not None:
                finish()
            return
        if len(self.tracks)>=24:
            self.cancel(next(iter(self.tracks)),finish=True)
        self.tracks[key] = Transition(self.clock(),duration/1000,paint,finish,curve)
        self.peak = max(self.peak,len(self.tracks))
        paint(0.)
        self._arm()

    def cancel(self, key, finish=False):
        item = self.tracks.pop(key,None)
        if item is not None and finish:
            self._complete(item)
        if not self.tracks:
            self._disarm()

    @staticmethod
    def _complete(item):
        item.paint(1.)
        if item.finish is not None:
            item.finish()

    def settle(self):
        running = tuple(self.tracks.values())
        self.tracks.clear()
        self._disarm()
        for item in running:
            self._complete(item)

    def _arm(self):
        if self.job is None and self.tracks:
            self.job = self.root.after(11,self._tick)

    def _disarm(self):
        if self.job is not None:
            self.root.after_cancel(self.job)
            self.job = None

    def _tick(self):
        self.job = None
        from .idle_work import input_waiting
        work = getattr(getattr(self.root, '_crownwatch_ui', None), 'idle_work', None)
        if input_waiting() or (work is not None and work.moving()):
            self._arm()
            return
        self.ticks += 1
        now = self.clock()
        for key,item in tuple(self.tracks.items()):
            if self.tracks.get(key) is not item:
                continue
            fraction = (now-item.start)/item.seconds
            if fraction>=1:
                self.tracks.pop(key,None)
                self._complete(item)
            else:
                item.paint(item.curve(fraction))
        self._arm()


def color_transition(motion, widget, destination, duration=135):
    old = widget.cget('bg')
    if old==destination:
        motion.cancel(widget)
        return

    last = old
    selectable = isinstance(widget,(tk.Checkbutton,tk.Radiobutton))
    def paint(progress):
        nonlocal last
        value = mix(old,destination,progress)
        if value != last and widget.winfo_exists():
            widget.configure(**({'bg': value, 'selectcolor': value} if selectable else {'bg': value}))
            last = value

    motion.animate(widget,duration,paint)


def border_transition(motion,widget,color,duration=135):
    start = widget.cget('highlightbackground')
    key = ('border',widget)
    if start==color:
        motion.cancel(key)
        return

    last = start
    def paint(progress):
        nonlocal last
        value = mix(start,color,progress)
        if value != last and widget.winfo_exists():
            widget.configure(highlightbackground=value)
            last = value
    motion.animate(key,duration,paint)


def control_border(motion, widget, color):
    """Set the state rim. Hover may tint it, but never owns its colour."""
    widget._control_border = color
    motion.cancel(('border', widget))
    target = mix(color, widget._control_accent, .48) if getattr(widget, '_control_hover', False) else color
    widget.configure(highlightbackground=target, highlightcolor=target)


def hover_feedback(motion,widget,accent):
    widget._control_accent = accent
    if not hasattr(widget, '_control_border'):
        widget._control_border = widget.cget('highlightbackground')

    def enter(_):
        if 'state' in widget.keys() and widget.cget('state')=='disabled':
            return
        widget._control_hover = True
        border_transition(motion,widget,mix(widget._control_border,accent,.48),118)

    def leave(_):
        if not getattr(widget, '_control_hover', False):
            return
        widget._control_hover = False
        border_transition(motion,widget,widget._control_border,144)

    widget.bind('<Enter>',enter,add='+')
    widget.bind('<Leave>',leave,add='+')
    widget.bind('<Unmap>',leave,add='+')
    widget.bind('<Destroy>',lambda event:motion.cancel(('border',event.widget)),add='+')


def corners(left,top,right,bottom,radius):
    r = min(radius,max(0,(right-left)//2),max(0,(bottom-top)//2))
    return (left+r,top,right-r,top,right-1,top+1,right,top+r,right,bottom-r,
            right-1,bottom-1,right-r,bottom,left+r,bottom,left+1,bottom-1,
            left,bottom-r,left,top+r,left+1,top+1)


class RoundedRow(tk.Canvas):
    def __init__(self,parent,fill,edge):
        super().__init__(parent,bg=parent.cget('bg'),height=56,highlightthickness=0,bd=0)
        self.surface = self.create_polygon(corners(0,0,100,56,5),fill=fill,outline=edge)
        self.indicator = self.create_line(3,7,3,50,fill=fill,width=2,state='hidden')
        self.content = tk.Frame(self,bg=fill,bd=0)
        self.inset = 9
        self.item = self.create_window(self.inset,5,window=self.content,anchor='nw')
        self._fit_size = None
        self.bind('<Configure>',self.fit)
        self.content.bind('<Configure>',self.fit)

    def fit(self,_=None):
        width = max(1,self.winfo_width()-2*self.inset)
        height = self.content.winfo_reqheight()+10
        if self._fit_size == (width,height):
            return
        self._fit_size = width,height
        if self.itemcget(self.item,'width')!=str(width):
            self.itemconfigure(self.item,width=width)
        if self.winfo_pixels(self.cget('height'))!=height:
            self.configure(height=height)
        self.coords(self.surface,*corners(1,1,max(3,self.winfo_width()-2),height-2,5))
        self.coords(self.indicator,4,7,4,max(8,height-8))


class OutlinedControl:
    """Paint a visible rim around a native Tk control on Windows."""

    _inset = 2

    def __init__(self,parent,**options):
        self._rim = tk.Canvas(parent,bg=parent.cget('bg'),width=1,height=1,
                              highlightthickness=0,bd=0)
        options['highlightthickness'] = 0
        super().__init__(self._rim,**options)
        self._rim_shape = self._rim.create_polygon(0,0,1,0,1,1,0,1,
                                                   fill=self.cget('bg'),outline=self.cget('highlightbackground'))
        self._rim_window = self._rim.create_window(self._inset,self._inset,window=self,anchor='nw')
        self._rim_request = self._rim_size = None
        self._rim.bind('<Configure>',self._fit_rim)
        self._request_rim()

    def _request_rim(self):
        size = self.winfo_reqwidth(),self.winfo_reqheight()
        if size!=self._rim_request:
            self._rim_request = size
            self._rim.configure(width=size[0],height=size[1])

    def _fit_rim(self,event):
        size = event.width,event.height
        if size==self._rim_size:
            return
        self._rim_size = size
        self._rim.coords(self._rim_shape,*corners(0,0,event.width-1,event.height-1,4))
        self._rim.itemconfigure(self._rim_window,width=max(1,event.width-self._inset*2),
                                height=max(1,event.height-self._inset*2))

    def configure(self,cnf=None,**options):
        result = super().configure(cnf,**options)
        changes = set(options)
        if isinstance(cnf,dict):
            changes.update(cnf)
        if changes.intersection(('bg','background','highlightbackground')):
            self._rim.itemconfigure(self._rim_shape,fill=self.cget('bg'),outline=self.cget('highlightbackground'))
        if changes.intersection(('text','textvariable','image','compound','font','padx','pady','width','height','wraplength')):
            self._request_rim()
        return result

    config = configure

    def pack(self,*args,**kwargs):
        return self._rim.pack(*args,**kwargs)

    def grid(self,*args,**kwargs):
        return self._rim.grid(*args,**kwargs)

    def place(self,*args,**kwargs):
        return self._rim.place(*args,**kwargs)

    def place_forget(self):
        return self._rim.place_forget()

    def winfo_reqwidth(self):
        return super().winfo_reqwidth()+self._inset*2

    def winfo_reqheight(self):
        return super().winfo_reqheight()+self._inset*2


class OutlinedButton(OutlinedControl,tk.Button):
    pass


class OutlinedCheckbutton(OutlinedControl,tk.Checkbutton):
    pass


class OutlinedRadiobutton(OutlinedControl,tk.Radiobutton):
    pass


class OutlinedMenubutton(OutlinedControl,tk.Menubutton):
    pass


def keycap(parent, caption, color, font, *, width=88, height=27):
    surface = parent.cget('bg')
    badge = tk.Canvas(parent,bg=surface,highlightthickness=0,bd=0,width=width,height=height)
    badge.create_polygon(corners(1,1,width-2,height-2,3),fill=mix(surface,color,.15),outline=mix(surface,color,.40),tags='cap')
    badge.create_text(width//2,height//2,text=caption,fill=color,font=font,tags='caption')
    return badge


def hover_tip(widget, caption, accent, font, *, wrap=300):
    """Show the control hint without taking focus."""
    pending = bubble = None

    def show():
        nonlocal pending, bubble
        pending = None
        if not widget.winfo_viewable():
            return
        from ui_language import tr
        bubble = tk.Toplevel(widget)
        bubble.overrideredirect(True)
        owner = widget.winfo_toplevel()
        bubble.transient(owner)
        label = tk.Label(bubble, text=tr(caption), bg='#151c2c', fg='#eff4fd',
                         font=font, padx=8, pady=5, highlightthickness=1, wraplength=wrap,
                         justify='left',
                         highlightbackground=accent)
        label.pack()
        # Keep the whole hint inside the trainer's own window bounds.  A long
        # caption used to start under the '?' and run past the right edge,
        # leaving half of it behind the main window or on another application.
        width, height = label.winfo_reqwidth(), label.winfo_reqheight()
        owner_left, owner_top = owner.winfo_rootx(), owner.winfo_rooty()
        owner_right = owner_left + max(1, owner.winfo_width())
        owner_bottom = owner_top + max(1, owner.winfo_height())
        x = widget.winfo_rootx() + widget.winfo_width()//2 - width//2
        x = max(owner_left+4, min(x, owner_right-width-4))
        y = widget.winfo_rooty() + widget.winfo_height() + 5
        if y + height > owner_bottom-4:
            y = widget.winfo_rooty() - height - 5
        y = max(owner_top+4, min(y, owner_bottom-height-4))
        # Owner-relative transients alone can still sit below a foreground
        # trainer.  Make the hint topmost for its short hover lifetime so the
        # entire text is readable over the trainer and over other applications.
        bubble.attributes('-topmost', True)
        bubble.geometry(f'{x:+d}{y:+d}')
        bubble.lift()

    def hide(_=None):
        nonlocal pending, bubble
        if pending is not None:
            widget.after_cancel(pending)
            pending = None
        if bubble is not None:
            if bubble.winfo_exists():
                bubble.destroy()
            bubble = None

    def enter(_):
        nonlocal pending
        hide()
        pending = widget.after(460, show)

    for event in ('<Enter>', '<FocusIn>'):
        widget.bind(event, enter, add='+')
    for event in ('<Leave>', '<FocusOut>', '<Unmap>', '<Destroy>', '<ButtonPress>'):
        widget.bind(event, hide, add='+')


class Flow(tk.Frame):
    """Place naturally sized controls in rows that wrap with the viewport."""

    def __init__(self,parent,gap=5,*,refresh_on_text_change=False):
        super().__init__(parent,bg=parent.cget('bg'),height=34,bd=0)
        self.gap = gap
        self.controls = []
        self.last_layout = None
        self._placements = {}
        self.bind('<Configure>',self.layout)
        if refresh_on_text_change:
            self._text_layout_job = None
            self.request_text_layout = self._queue_text_layout
            self.bind('<Destroy>', self._cancel_text_layout, add='+')

    def add(self, widget):
        self.controls.append(widget)

    def _queue_text_layout(self):
        if self._text_layout_job is None:
            self._text_layout_job = self.after_idle(self._refresh_text_layout)

    def _refresh_text_layout(self):
        self._text_layout_job = None
        self.layout()

    def _cancel_text_layout(self, event):
        if event.widget is self and self._text_layout_job is not None:
            self.after_cancel(self._text_layout_job)
            self._text_layout_job = None

    def layout(self,_=None):
        width = self.winfo_width()
        if width<=1:
            return
        sizes = tuple((min(width,item.winfo_reqwidth()),item.winfo_reqheight()) for item in self.controls)
        geometry = width,sizes
        if geometry==self.last_layout:
            return
        self.last_layout = geometry
        x = y = line = 0
        for widget,(w,h) in zip(self.controls,sizes):
            if x and x+w>width:
                x,y,line = 0,y+line+self.gap,0
            placement = x,y,w,h
            if self._placements.get(widget) != placement:
                widget.place(x=x,y=y,width=w,height=h)
                self._placements[widget] = placement
            x += w+self.gap
            line = max(line,h)
        if self.winfo_pixels(self.cget('height'))!=y+line:
            self.configure(height=y+line)


def caret(canvas, item, fraction):
    rotation = fraction*math.pi/2
    cosine,sine = math.cos(rotation),math.sin(rotation)
    points = []
    for x,y in ((-3,-5),(4,0),(-3,5)):
        points.extend((13+x*cosine-y*sine,13+x*sine+y*cosine))
    canvas.coords(item,*points)
