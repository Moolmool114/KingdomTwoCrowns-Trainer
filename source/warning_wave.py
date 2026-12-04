"""Brief minimap warning ribbons over cached events, with no idle work.

Raw Tk items deliberately stay outside RetainedHUDCanvas's frame pool. A wave
updates only its narrow, explicitly supplied minimap band, never the map/hitboxes.
The owner must pass enabled=False or bounds=None when HUD/map is hidden/paused.
"""
import math
from functools import lru_cache
import time
import tkinter as tk

TAG='__crownwatch_warning_wave'
DURATION=1.50
INTERVAL_MS=33
STRIPS=12
SIDES=('左侧','右侧')
# Keep the event key for R74 compatibility; breach is the highest severity.
COLORS={'yellow':'#DCC074','red':'#FF9B42','black':'#FF354A'}
_EMPTY=object()


def _finite(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def _bounds(value):
    if not isinstance(value,(tuple,list)) or len(value)!=4 or not all(_finite(v) for v in value):return None
    left,top,right,bottom=value
    return tuple(map(float,value)) if right>left and bottom>top else None


def _events(row):
    if not isinstance(row,dict):return ()
    values=row.get('waves')
    if not isinstance(values,(tuple,list)):return ()
    result=[]
    for event in values[-16:]:
        if (isinstance(event,(tuple,list)) and len(event)==3 and event[0] in COLORS and
            isinstance(event[1],int) and not isinstance(event[1],bool) and _finite(event[2])):
            result.append(tuple(event))
    return tuple(result)


class WarningWavePainter:
    def __init__(self,canvas):
        self.canvas=canvas;self.enabled=False;self.scope=_EMPTY;self.bounds=None
        self.seen={};self.active={};self.items={};self.timer=None;self.disposed=False
        self.clock=lambda:time.monotonic()
        self.native=False
        canvas.bind('<Destroy>',self._destroy,add='+')

    def _destroy(self,event):
        if event.widget is self.canvas:
            self.disposed=True;self.stop(disable=True)

    def _cancel_timer(self):
        if self.timer is not None:
            token=self.timer;self.timer=None
            try:self.canvas.after_cancel(token)
            except tk.TclError:pass

    def _clear_items(self):
        try:tk.Canvas.delete(self.canvas,TAG)
        except tk.TclError:pass
        self.items={}

    def stop(self,disable=False):
        self._cancel_timer();self.active={}
        if self.items:self._clear_items()
        if disable:self.enabled=False;self.scope=_EMPTY;self.bounds=None;self.seen={}

    def present(self,panels,bounds,scope,now,native=False):
        if self.disposed:return
        self.native=native
        panels=panels if isinstance(panels,dict) else {}
        events={side:_events(panels.get(side)) for side in SIDES}
        if not self.enabled or scope!=self.scope:
            # Enabling/resuming/changing save establishes a baseline. Existing
            # monsters are not a new spawn and must not replay old warning waves.
            self.stop();self.enabled=True;self.scope=scope;self.bounds=bounds;self.seen={}
            for side,values in events.items():
                for color,serial,_ in values:self.seen[side,color]=max(serial,self.seen.get((side,color),-1))
            return
        self.bounds=bounds
        for side,values in events.items():
            row=panels.get(side)
            phase_ok=isinstance(row,dict) and row.get('phase') in ('early','urgent','breach')
            if not phase_ok:
                self.active.pop(side,None)
            candidates=[]
            for color,serial,when in values:
                key=(side,color)
                if serial<=self.seen.get(key,-1):continue
                self.seen[key]=serial
                if phase_ok and 0<=now-when<DURATION:
                    candidates.append((color,serial,when))
            if candidates:self.active[side]=max(candidates,key=lambda e:(e[2],{'yellow':0,'red':1,'black':2}[e[0]],e[1]))
        if native:
            self._expire(now)
            self._cancel_timer()
            if self.items:self._clear_items()
            return
        self._paint(now)
        if self.active and self.timer is None:self.timer=self.canvas.after(INTERVAL_MS,self._tick)
        elif not self.active:self._cancel_timer()

    def _ensure_items(self):
        # A normal full Canvas clear may happen between callbacks. It is safe to
        # recreate this private group without entering the retained frame pool.
        existing=tk.Canvas.find_withtag(self.canvas,TAG)
        expected=sum(len(ids) for ids in self.items.values())
        if len(existing)!=expected:
            self._clear_items()
        for side in self.active:
            if side not in self.items:
                self.items[side]=tuple(tk.Canvas.create_rectangle(self.canvas,0,0,0,0,
                    fill=COLORS[self.active[side][0]],outline='',state='hidden',tags=TAG) for _ in range(STRIPS))
        for side in tuple(self.items):
            if side not in self.active:
                for item in self.items.pop(side):tk.Canvas.delete(self.canvas,item)

    def _expire(self,now):
        self.active={side:event for side,event in self.active.items() if 0<=now-event[2]<DURATION}

    def _paint(self,now):
        self._expire(now)
        if not self.active:
            if self.items:self._clear_items()
            return
        try:
            self._ensure_items()
            left,top,right,bottom=self.bounds;width=right-left
            length=max(24.,min(width*.23,300.));step=length/STRIPS
            for side,(color,serial,when) in self.active.items():
                height=min(10.,bottom-top)
                y0=top+(bottom-top-height)/2;y1=y0+height
                progress=(now-when)/DURATION
                head=(left if side=='左侧' else right)+(1 if side=='左侧' else -1)*(width+length)*progress
                fade=min(1.,max(0.,(1-progress)*5))
                for index,item in enumerate(self.items[side]):
                    start=head-step*(index+1) if side=='左侧' else head+step*index
                    end=start+step;x0=max(left,start);x1=min(right,end)
                    if x1<=x0:
                        tk.Canvas.itemconfigure(self.canvas,item,state='hidden');continue
                    # Stippling lets the original map show through. Density
                    # falls across the tail, creating a short transparent fade.
                    alpha=(1-index/STRIPS)*fade
                    stipple='' if alpha>.8 else 'gray75' if alpha>.6 else 'gray50' if alpha>.35 else 'gray25' if alpha>.15 else 'gray12'
                    tk.Canvas.coords(self.canvas,item,x0,y0,x1,y1)
                    tk.Canvas.itemconfigure(self.canvas,item,fill=COLORS[color],stipple=stipple,state='normal')
            tk.Canvas.tag_raise(self.canvas,TAG)
            anchors=tk.Canvas.find_withtag(self.canvas,'map_enemy || map_enemy_composition')
            if anchors:tk.Canvas.tag_lower(self.canvas,TAG,anchors[0])
        except tk.TclError:
            self.stop(disable=True)

    def _tick(self):
        self.timer=None
        if self.disposed or not self.enabled or self.native:return
        try:
            if not self.canvas.winfo_ismapped():self.stop(disable=True);return
        except tk.TclError:self.stop(disable=True);return
        self._paint(self.clock())
        if self.active:self.timer=self.canvas.after(INTERVAL_MS,self._tick)

    def composition_tiles(self):
        if not self.native or not self.enabled or not self.active or not self.bounds:
            return ()
        now=self.clock()
        left,top,right,bottom=map(round,self.bounds)
        if right<=left or bottom<=top:return ()
        width=round(max(24.,min((right-left)*.23,300.)))
        height=min(10,bottom-top)
        y=(top+bottom-height)//2
        tiles=[]
        for side,(color,_,when) in self.active.items():
            age=now-when
            if 0<=age<DURATION:
                from_left=side==SIDES[0]
                tiles.append((left-width if from_left else right,y,width,height,
                    ribbon_pixels(color,from_left,width,height),(left,right),age))
        return tuple(tiles)


@lru_cache(maxsize=18)
def ribbon_pixels(color,from_left,width,height):
    """Premultiplied BGRA. Only the small moving band needs a texture."""
    r,g,b=bytes.fromhex(COLORS[color][1:])
    row=bytearray()
    for x in range(width):
        tail=(x+1)/width if from_left else (width-x)/width
        alpha=round(210*tail**1.6)
        row.extend((b*alpha//255,g*alpha//255,r*alpha//255,alpha))
    return bytes(row)*height


def draw_warning_waves(canvas,panels,bounds,enabled,*,scope=None,now=None,native=False):
    """Observe cached wave events and animate only genuinely new, fresh ones.

    `bounds` is an unoccupied map band (left, top, right, bottom). Scope changes
    cancel in-flight animation. First enabled observation consumes its baseline.
    Passing False/None handles HUD hide, pause, map-off and split-view teardown.
    """
    valid=_bounds(bounds) if enabled else None
    painter=getattr(canvas,'_warning_wave_painter',None)
    if valid is None:
        if painter is not None:painter.stop(disable=True)
        return painter
    if painter is None:
        painter=canvas._warning_wave_painter=WarningWavePainter(canvas)
    painter.present(panels,valid,scope,time.monotonic() if now is None else now,native)
    return painter


def clear_warning_waves(canvas):
    return draw_warning_waves(canvas,{},None,False)
