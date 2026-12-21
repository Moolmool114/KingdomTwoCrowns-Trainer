"""Selection cues anchored to the actual minimap art or exact map coordinate."""
from dataclasses import dataclass
from functools import lru_cache
from math import ceil
import time
import cwmodel as tk

from PIL import Image, ImageDraw
import cwmodel as ImageTk

from map_site_catalog import site_category

LOCATOR_SECONDS = 8.
RIPPLE_SECONDS = 1.20
LOCK_SECONDS = .55
POINT_BOX_START = .84
TAG = 'advisor_focus'
ANCHOR_TAG = 'advisor_focus_anchor'
INK, LIGHT, GOLD = '#211b23', '#fff3c7', '#ffbc65'


@dataclass(frozen=True, slots=True)
class Target:
    x: int
    y: int
    rx: int = 13
    ry: int = 13
    icon: bool = False


def site_identity(target):
    return target[0],target[3]


def target_geometry(target,projection):
    _,_,_,lo,hi,left,right,axis,*art=projection
    box=art[0].get(target) if art else None
    if not box:
        return Target(round(left+(target[2]-lo)/(hi-lo)*(right-left)),round(axis),16,14)
    a,b,c,d=box
    return Target(round((a+c)/2),round((b+d)/2),
                  min(50,max(12,ceil((c-a+12)/8)*4)),
                  min(50,max(12,ceil((d-b+12)/8)*4)),True)


def gestures(rx,ry,icon):
    if icon:
        corners=tuple(((sx*(rx-8),sy*ry),(sx*rx,sy*ry),(sx*rx,sy*(ry-8)))
                      for sx,sy in ((-1,-1),(1,-1),(1,1),(-1,1)))
        return corners,((0,-ry-4),(-4,-ry-8),(0,-ry-12),(4,-ry-8))
    arrows=tuple(((sx*(rx+2),-4),(sx*(rx-2),0),(sx*(rx+2),4)) for sx in (-1,1))
    stems=(((0,-ry-1),(0,-ry+3)),((0,ry-3),(0,ry+1)))
    return arrows+stems,((0,-6),(-6,0),(0,6),(6,0))


def _ring(rx,ry):
    # A stepped curve shares the map's pixel language. It scales as one layer.
    a,b=rx+14,ry+14
    return ((-a,-b//2),(-a//2,-b),(a//2,-b),(a,-b//2),
            (a,b//2),(a//2,b),(-a//2,b),(-a,b//2),(-a,-b//2))


def _points(points,x,y,scale=1.):
    return [(round(x+u*scale),round(y+v*scale)) for u,v in points]


@lru_cache(maxsize=32)
def _art(rx,ry,icon,lock):
    pad_x,pad_y=(rx+5,ry+14) if lock else (rx+16,ry+16)
    w,h=2*pad_x+2,2*pad_y+2
    image=Image.new('RGBA',(w,h))
    pen=ImageDraw.Draw(image)
    x,y=w//2,h//2
    if lock and not icon:
        box=(x-8,y-8,x+8,y+8)
        pen.rectangle(box,outline=INK,width=3)
        pen.rectangle((x-7,y-7,x+7,y+7),outline=GOLD)
        for px,py in ((x-7,y-7),(x-7,y+7),(x+7,y-7),(x+7,y+7)):
            pen.point((px,py),fill=LIGHT)
    elif lock or not icon:
        strokes,tip=gestures(rx,ry,icon)
        for stroke in strokes:
            coords=_points(stroke,x,y)
            pen.line(coords,fill=INK,width=7,joint='curve')
            pen.line(coords,fill=GOLD,width=5,joint='curve')
            pen.line(coords,fill=LIGHT,width=2,joint='curve')
        pen.polygon(_points(tip,x,y),fill=LIGHT,outline=INK,width=2)
    if not lock:
        coords=_points(_ring(rx,ry),x,y)
        pen.line(coords,fill=(89,42,29,168),width=5,joint='curve')
        pen.line(coords,fill=(255,164,63,234),width=3,joint='curve')
        pen.line(coords,fill=(255,244,204,255),width=1,joint='curve')
    return image


@lru_cache(maxsize=32)
def _pixels(rx,ry,icon,lock):
    image=_art(rx,ry,icon,lock)
    return *image.size,image.convert('RGBa').tobytes('raw','BGRa')


def locator_pixels():
    """The default ripple payload for the native test and diagnostic fixture."""
    return _pixels(15,15,False,False)[2]


class MapFocusPainter:
    def __init__(self,canvas):
        self.canvas=canvas
        self.focus=self.target=self.timer=self.item=None
        self.native=False
        self.started=0.
        self.point_photo=None
        self.anchors=[]
        canvas.bind('<Destroy>',self._destroy,add='+')

    def _destroy(self,event):
        if event.widget is self.canvas:self.clear()

    def _cancel(self):
        if self.timer is not None:
            token,self.timer=self.timer,None
            self.canvas.after_cancel(token)

    def _remove(self):
        tk.Canvas.delete(self.canvas,TAG,ANCHOR_TAG)
        self.item=None
        self.point_photo=None
        self.anchors.clear()

    def clear(self):
        try:
            self._cancel()
            self._remove()
        except tk.TclError:
            pass
        self.focus=self.target=None

    def present(self,focus,target,native,now):
        changed=(focus,target,native)!=(self.focus,self.target,self.native)
        if changed:
            self._cancel()
            self._remove()
        if focus!=self.focus:
            requested=focus[2]-LOCATOR_SECONDS
            self.started=now if now-requested>.20 else requested
        self.focus,self.target,self.native=focus,target,native
        if not native:
            if changed or not self.anchors or not tk.Canvas.type(self.canvas,self.anchors[0]):
                self._cancel()
                self._paint(now)
            else:
                self.canvas.tag_raise(TAG)
                self.canvas.tag_raise(ANCHOR_TAG)

    def _age(self,now):
        return now-self.started

    def raise_above_map(self):
        if self.focus is not None and not self.native and self.anchors:
            self.canvas.tag_raise(TAG)
            self.canvas.tag_raise(ANCHOR_TAG)

    def _paint(self,now):
        age=max(0.,self._age(now))
        if now>=self.focus[2]:
            self.clear()
            return
        t=self.target
        if not t.icon:
            self._paint_point(age)
            return
        x,y=t.x,t.y
        lock=1+.6*(1-min(1.,age/LOCK_SECONDS))**3
        strokes,tip=gestures(t.rx,t.ry,t.icon)
        coords=[_points(piece,x,y,lock) for piece in strokes]
        tip=_points(tip,x,y,lock if t.icon else 1.)
        if self.anchors and not tk.Canvas.type(self.canvas,self.anchors[0]):
            self.anchors.clear()
        if not self.anchors:
            for points in coords:
                for color,width in ((INK,5),(LIGHT,2)):
                    self.anchors.append(tk.Canvas.create_line(self.canvas,points,fill=color,width=width,tags=ANCHOR_TAG))
            self.anchors.append(tk.Canvas.create_polygon(self.canvas,tip,fill=GOLD,outline=INK,width=2,tags=ANCHOR_TAG))
        elif age<=RIPPLE_SECONDS:
            for i,points in enumerate(coords):
                flat=tuple(v for point in points for v in point)
                tk.Canvas.coords(self.canvas,self.anchors[2*i],*flat)
                tk.Canvas.coords(self.canvas,self.anchors[2*i+1],*flat)
            tk.Canvas.coords(self.canvas,self.anchors[-1],*(v for point in tip for v in point))
        if age<RIPPLE_SECONDS:
            scale=.48+.50*(1-(1-age/RIPPLE_SECONDS)**3)
            fade=1-max(0.,(age-.10)/(RIPPLE_SECONDS-.10))
            color='#%02x%02x%02x'%tuple(round(a+(b-a)*fade)
                for a,b in zip((99,60,40),(255,238,187)))
            points=_points(_ring(t.rx,t.ry),x,y,scale)
            if self.item is None or not tk.Canvas.type(self.canvas,self.item):
                self.item=tk.Canvas.create_line(self.canvas,points,width=2,fill=color,tags=TAG)
            else:
                tk.Canvas.coords(self.canvas,self.item,*(v for point in points for v in point))
                tk.Canvas.itemconfigure(self.canvas,self.item,fill=color)
            self.canvas.tag_raise(TAG)
            self.timer=self.canvas.after(min(34,max(1,ceil((RIPPLE_SECONDS-age)*1000))),self._tick)
        elif self.item is not None:
            tk.Canvas.delete(self.canvas,TAG)
            self.item=None
        self.canvas.tag_raise(ANCHOR_TAG)

    def _paint_point(self,age):
        t=self.target
        ring=_art(t.rx,t.ry,False,False)
        box=_art(t.rx,t.ry,False,True)
        progress=min(1.,max(0.,(age-POINT_BOX_START)/(RIPPLE_SECONDS-POINT_BOX_START)))
        picture=Image.new('RGBA',ring.size)
        def layer(art, scale, opacity):
            if opacity<=0:
                return
            visible=art.resize(tuple(max(1,round(n*scale)) for n in art.size),Image.Resampling.BILINEAR)
            visible.putalpha(visible.getchannel('A').point(lambda a:round(a*opacity)))
            picture.alpha_composite(visible,((picture.width-visible.width)//2,(picture.height-visible.height)//2))
        remaining=1-min(1.,max(0.,(age-.10)/(RIPPLE_SECONDS-.10)))
        layer(ring,.48+.50*(1-(1-min(1.,age/RIPPLE_SECONDS))**3),remaining**2*(3-2*remaining))
        layer(box,1.,progress**2*(3-2*progress))
        self.point_photo=ImageTk.PhotoImage(picture,master=self.canvas)
        if not self.anchors or not tk.Canvas.type(self.canvas,self.anchors[0]):
            self.anchors=[tk.Canvas.create_image(self.canvas,t.x,t.y,image=self.point_photo,tags=ANCHOR_TAG)]
        else:
            tk.Canvas.itemconfigure(self.canvas,self.anchors[0],image=self.point_photo)
        self.canvas.tag_raise(ANCHOR_TAG)
        if age<RIPPLE_SECONDS:
            self.canvas.addtag_withtag(TAG,self.anchors[0])
            self.timer=self.canvas.after(33,self._tick)
        else:
            self.canvas.dtag(self.anchors[0],TAG)

    def _tick(self):
        self.timer=None
        if self.focus is not None and not self.native:self._paint(time.monotonic())

    def composition_tiles(self,now):
        if not self.native or self.focus is None:return ()
        if now>=self.focus[2]:return ()
        # Keep the same event on replacement map frames. The compositor
        # starts the motion when that frame actually goes live.
        t=self.target
        event=self.focus[2]
        tiles=[]
        for lock in (False,True):
            w,h,pixels=_pixels(t.rx,t.ry,t.icon,lock)
            tiles.append((t.x-w//2,t.y-h//2,w,h,pixels,event,lock))
        return tuple(tiles)


def clear_map_focus(canvas):
    painter=getattr(canvas,'_map_focus_painter',None)
    if painter is not None and painter.focus is not None:painter.clear()


def draw_map_focus(canvas,focus,projection,*,native=False):
    if focus and projection:
        now=time.monotonic()
        target,scope,until=focus
        current,targets,selected,lo,hi,*_=projection
        if now<until and scope==current and hi>lo:
            identity=site_identity(target)
            target=next((tuple(row) for row in targets if site_identity(row)==identity),None)
        else:
            target=None
        if target and lo<=target[2]<=hi and site_category(target[1]) in selected:
            painter=getattr(canvas,'_map_focus_painter',None)
            if painter is None:painter=canvas._map_focus_painter=MapFocusPainter(canvas)
            painter.present(focus,target_geometry(target,projection),native,now)
            return
    clear_map_focus(canvas)
