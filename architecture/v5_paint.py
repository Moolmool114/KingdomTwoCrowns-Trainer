"""Render V5 display lists to premultiplied BGRA tiles or a Win32 fallback."""
import math
from functools import lru_cache
from types import SimpleNamespace
from PIL import Image, ImageDraw, ImageWin,ImageColor
from cwmodel import Font,typeface,Canvas
import win32gui as gui,win32con as win
from ctypes import windll

@lru_cache(maxsize=768)
def _label(text,size,bold,fill,family=''):
    ft=typeface(size,bold,family)
    left,top,r,b=ft.getbbox(text)
    tile=Image.new('RGBA',(min(4096,max(1,r-left+2)),max(1,min(320,b-top+2))))
    ImageDraw.Draw(tile).text((1-left,-top),text,font=ft,fill=fill)
    return tile

def scene(canvas,box,background=None,items=None,boxes=None):
    x0,y0,x1,y1=box
    w,h=x1-x0,y1-y0
    if not (0<w<=16384 and 0<h<=16384 and w*h<=32_000_000):raise ValueError('HUD geometry')
    img=Image.new('RGBA',(w,h),background)
    draw=ImageDraw.Draw(img)
    for i,(kind,xy,p) in (canvas._scene.items() if items is None else items):
        if p.get('state')=='hidden' or kind=='window' or len(xy)<2:continue
        b=canvas._box(i) if boxes is None else boxes.get(i)
        if not b or b[2]<x0 or b[0]>x1 or b[3]<y0 or b[1]>y1:continue
        xy=[math.floor(v+.5)-(y0 if j%2 else x0) for j,v in enumerate(xy)]
        fill=p.get('fill','black' if kind in ('text','line','polygon') else None) or None
        edge=p.get('outline',None) or None
        width=max(1,round(float(p.get('width') or 1)))
        if kind=='text':
            f=Font(font=p.get('font'))
            for n,t in enumerate(str(p.get('text','')).splitlines()):
                if not t:continue
                tile=_label(t,f.px,f.weight=='bold',fill or 'white',f.family)
                y=b[1]-y0+n*f.metrics('linespace')+(f.metrics('linespace')-tile.height)//2
                extra=max(0,b[2]-b[0]-tile.width)
                justify=p.get('justify','left')
                x=b[0]-x0+(extra if justify=='right' else extra//2 if justify=='center' else 0)
                img.alpha_composite(tile,(x,y))
        elif kind=='image':
            photo=canvas.tk.photos.get(str(p.get('image','')))
            if photo:img.alpha_composite(photo.im,(b[0]-x0,b[1]-y0))
        elif kind=='line' and len(xy)>=4:draw.line(xy,fill=fill,width=width,joint='curve')
        elif kind=='polygon' and len(xy)>=4:draw.polygon(xy,fill,edge,width=width)
        elif kind in ('rectangle','oval','arc') and len(xy)==4:
            l,t,r,b=xy
            q=(min(l,r),min(t,b),max(l,r),max(t,b))
            if kind=='arc':
                start=-float(p.get('start',0));stop=start-float(p.get('extent',90))
                draw.arc(q,min(start,stop),max(start,stop),edge or fill,width)
            elif kind=='oval':draw.ellipse(q,fill,edge,width=width)
            else:draw.rectangle(q,fill,edge,width=width)
    return img

def capture(canvas,regions,limit,remaining,members=None):
    if not regions:return {}
    if len(regions)>limit or sum((r-x)*(b-y)*4 for x,y,r,b in regions)>remaining:
        raise MemoryError('HUD raster size limit reached')
    # FrameTiles supplies scene-space boxes for every layer, including those
    # entirely outside the camera. The UI scroll origin has no role here.
    # Disjoint fixed bars don't need a window-sized image of the empty world.
    # Keep z order intact, and reuse bounds only inside this exact mask pass.
    groups=list(strips(regions,regions,0))
    items=None
    if members is not None:
        # The current layout already identifies every member in paint order.
        # Isolate by membership, never by hiding other actors on the live canvas.
        items=[(row[0],canvas._scene[row[0]]) for row in members]
        boxes={row[0]:row[3] for row in members}
    else:
        key, boxes = getattr(canvas, '_raster_bounds', (None, None))
        if key is None or key != canvas.raster_key():
            boxes={i:canvas._box(i) for i in canvas._scene} if len(groups)>1 else None
    result={}
    for l,t,r,b,parts in groups:
        picture=scene(canvas,(l,t,r,b),items=items,boxes=boxes).convert('RGBa')
        for q in parts:
            pixels=picture if q==(l,t,r,b) else picture.crop((q[0]-l,q[1]-t,q[2]-l,q[3]-t))
            result[q]=SimpleNamespace(raw=pixels.tobytes('raw','BGRa'))
    return result

def strips(items,boxes,margin):
    # Do not allocate the space between the status bar and the minimap.
    intervals=[]
    for i,rect in sorted(enumerate(boxes),key=lambda pair:pair[1][1]):
        top,bottom=rect[1]-margin,rect[3]+margin
        if intervals and top<=intervals[-1][1]+8:
            last=intervals[-1]
            last[1]=max(last[1],bottom)
            last[2].append(i)
        else:intervals.append([top,bottom,[i]])
    for top,bottom,order in intervals:
        bounds=[boxes[i] for i in order]
        yield (min(b[0] for b in bounds)-margin,top,max(b[2] for b in bounds)+margin,bottom,
               [items[i] for i in sorted(order)])

class PanLayer:
    """Cache the unclipped moving strip between content updates, in paint order."""
    def __init__(self,c,w,h,color,prior=None):
        self.key=(c._version,w,h,color,getattr(c.tk,'photo_version',0))
        self.stamps=[]
        self.origin=self.last=c._shift
        self.layers=[]
        self.w,self.h,self.color=w,h,color
        groups=[]
        pixels=0
        for i,record in c._scene.items():
            box=c._box(i)
            if not box:continue
            moving='__hud_world' in Canvas.gettags(c,i)
            if not groups or groups[-1][0]!=moving:groups.append((moving,[],[]))
            groups[-1][1].append((i,record))
            groups[-1][2].append(box)
        for moving,items,boxes in groups:
            margin=max([4]+[int(float(row[2].get('width') or 1))+2 for _,row in items if row[0] not in ('text','image')])
            for left,top,right,bottom,batch in strips(items,boxes,margin):
                left=max(-w//2,left);right=min(w+w//2,right)
                top=max(-h//2,top);bottom=min(h+h//2,bottom)
                if left>=right or top>=bottom:continue
                pixels+=(right-left)*(bottom-top)
                if pixels>min(12_000_000,w*h*3) or len(self.layers)>=96:raise OverflowError
                # Reuse a raster only when its local geometry, paint attributes,
                # image revisions, and the exact stacking order all agree.
                stamp=(right-left,bottom-top,tuple(
                    (i,kind,tuple(round(n-(top if j%2 else left),7) for j,n in enumerate(xy)),
                     dict(p),getattr(c.tk.photos.get(str(p.get('image'))),'revision',0) if kind=='image' else None)
                    for i,(kind,xy,p) in batch))
                idx=len(self.layers)
                self.stamps.append(stamp)
                if prior and prior.color==color and idx<len(prior.stamps) and stamp==prior.stamps[idx]:
                    self.layers.append((moving,left,top,*prior.layers[idx][3:]))
                    continue
                layer=scene(c,(left,top,right,bottom),items=batch)
                # Keep a transparent source for overlapping strips. Flat runs are
                # already blended with the window key and move by a plain copy.
                flat=Image.new('RGB',layer.size,color)
                flat.paste(layer,(0,0),layer)
                self.layers.append((moving,left,top,layer,flat))
    def compose(self,offset,full):
        dx,dy=offset[0]-self.origin[0],offset[1]-self.origin[1]
        if abs(dx)>self.w//2 or abs(dy)>self.h//2:raise OverflowError
        if full:y0,y1=0,self.h
        else:
            if offset==self.last:return None
            old_y=self.last[1]-self.origin[1]
            spans=[(y+min(dy,old_y),y+img.height+max(dy,old_y)) for moving,x,y,img,_ in self.layers if moving]
            if not spans:return None
            y0=max(0,min(a for a,b in spans))
            y1=min(self.h,max(b for a,b in spans))
            if y1<=y0:return None
        out=Image.new('RGB',(self.w,y1-y0),self.color)
        placed=[]
        for moving,x,y,img,flat in self.layers:
            if moving:x+=dx;y+=dy
            if y>=y1 or y+img.height<=y0:continue
            # The moving strip can span a whole viewport, but typically touches
            # only a few rows of the fixed counters. Blend just the overlap.
            left,top=max(0,x),max(y0,y)
            right,bottom=min(self.w,x+img.width),min(y1,y+img.height)
            if left>=right or top>=bottom:continue
            hits=[(max(left,l),max(top,t),min(right,r),min(bottom,b))
                  for l,t,r,b in placed if left<r and right>l and top<b and bottom>t]
            placed.append((left,top,right,bottom))
            if not hits:
                out.paste(flat,(x,y-y0))
                continue
            xs,ys,xe,ye=zip(*hits)
            l,t,r,b=min(xs),min(ys),max(xe),max(ye)
            if (r-l)*(b-t)*4>=(right-left)*(bottom-top):
                out.paste(img,(x,y-y0),img)
                continue
            # One bounding box preserves z-order, even across several overlaps.
            patch=img.crop((l-x,t-y,r-x,b-y))
            under=out.crop((l,t-y0,r,b-y0))
            under.paste(patch,(0,0),patch)
            out.paste(flat,(x,y-y0))
            out.paste(under,(l,t-y0))
        self.last=offset
        return y0,out

class Surface:
    """Only actual overlays own an HWND. Never create an application widget window."""
    def __init__(self,top):
        self.top=top
        cls=gui.WNDCLASS()
        cls.hInstance=gui.GetModuleHandle(None)
        cls.lpszClassName='CWV5Layer'+str(id(self))
        cls.lpfnWndProc=self.event
        self.cls=cls
        self.name=gui.RegisterClass(cls)
        self.hwnd=gui.CreateWindowEx(0x8080080,self.name,'',win.WS_POPUP,0,0,1,1,0,0,cls.hInstance,None)
        self.image=None
        self.cache={}
        self.layout=None
        self.refresh()
    def refresh(self):
        color=ImageColor.getrgb(self.top._attrs.get('-transparentcolor') or '#010101')
        self.color=color
        alpha=round(255*float(self.top._attrs.get('-alpha',1)))
        gui.SetLayeredWindowAttributes(self.hwnd,sum(c<<(8*i) for i,c in enumerate(color)),alpha,3)
    def event(self,h,msg,w,l):
        if msg==win.WM_ERASEBKGND:return 1
        if msg==win.WM_PAINT:
            dc,ps=gui.BeginPaint(h)
            try:
                if getattr(self,'image',None):
                    # The paint DC already clips to the invalid region.
                    self.image.expose(dc)
            finally:gui.EndPaint(h,ps)
            return 0
        name={win.WM_MOUSEMOVE:'Motion',win.WM_LBUTTONDOWN:'Button-1',win.WM_LBUTTONUP:'ButtonRelease-1',win.WM_RBUTTONDOWN:'Button-3'}.get(msg)
        if name:
            for v in tuple(self.top.children.values()):
                if isinstance(v,Canvas):v.event_generate('<'+name+'>',x=l&65535,y=(l>>16)&65535)
            return 0
        return gui.DefWindowProc(h,msg,w,l)
    def menu(self,menu,w,h):
        panel=Image.new("RGB",(w,h),"#121b28")
        draw=ImageDraw.Draw(panel)
        draw.rounded_rectangle((0,0,w-1,h-1),10,fill="#172332",outline="#bf995b")
        def label(x,y,text,px,color,anchor='lm',limit=None):
            ft=typeface(px,False)
            if limit and ft.getlength(text)>limit:
                while text and ft.getlength(text+'…')>limit:text=text[:-1]
                text+='…'
            draw.text((x,y),text,font=ft,fill=color,anchor=anchor)
        label(18,23,menu.top.title(),17,'#f4e6ce')
        label(w-18,23,menu.page_caption.cget('text'),14,'#e7bd73','rm',w-165)
        step=(h-110)/len(menu.rows)
        for i,(line,caption,detail) in enumerate(menu.rows):
            y=47+i*step
            draw.rounded_rectangle((12,y, w-12,y+step-3),5,fill=line.cget('bg'))
            label(24,y+step/2,caption.cget('text'),14,'#faf4df',limit=w-155)
            label(w-23,y+step/2,detail.cget('text'),12,detail.cget('fg'),'rm',105)
        label(20,h-44,menu.reason.cget('text'),13,'#eac181',limit=w-40)
        label(20,h-20,'↑ ↓ 选择     ← → 换组     RS 执行     LS 返回',12,'#bac8d8',limit=w-40)
        return panel
    def draw(self):
        if not self.top._shown or not self.top._attrs.get('-alpha',1):return
        w,h=self.top._geo[:2]
        if w*h>32_000_000:return
        canvases=[c for c in self.top.children.values() if c._manager]
        if canvases and all(isinstance(c,Canvas) and hasattr(c,'_world_count') and not c.children
                            and not c.canvasx(0) and not c.canvasy(0) for c in canvases):
            boxes=[(c.winfo_x(),c.winfo_y(),c.winfo_width(),c.winfo_height()) for c in canvases]
            if all(x>=0 and y>=0 and x+cw<=w and y+ch<=h for x,y,cw,ch in boxes) and not any(
                x<a+u and a<x+cw and y<b+v and b<y+ch
                for i,(x,y,cw,ch) in enumerate(boxes) for a,b,u,v in boxes[:i]):
                try:
                    self.draw_layers(w,h,canvases,boxes)
                    return
                except OverflowError:pass
        self.layout=None
        self.cache.clear()
        img=Image.new('RGB',(w,h),self.color)
        def paint(parent,x,y):
            for c in parent.children.values():
                if not c._manager:continue
                ox,oy=x+c.winfo_x(),y+c.winfo_y()
                if isinstance(c,Canvas):
                    l,t=round(c.canvasx(0)),round(c.canvasy(0))
                    layer=scene(c,(l,t,l+c.winfo_width(),t+c.winfo_height()))
                    img.paste(layer,(ox,oy),layer)
                if c.children:paint(c,ox,oy)
        if hasattr(self.top,'_controller_menu'):
            img=self.menu(self.top._controller_menu,w,h)
        else:paint(self.top,0,0)
        self.image=ImageWin.Dib(img)
        gui.InvalidateRect(self.hwnd,None,False)
        gui.UpdateWindow(self.hwnd)
    def draw_layers(self,w,h,canvases,boxes):
        layout=(w,h,self.color,tuple(zip(canvases,boxes)))
        reset=layout!=self.layout
        if reset:
            self.cache.clear()
            self.layout=layout
            self.image=ImageWin.Dib(Image.new('RGB',(w,h),self.color))
            gui.InvalidateRect(self.hwnd,None,False)
        for c,(x,y,cw,ch) in zip(canvases,boxes):
            layer=self.cache.get(c)
            fresh=not layer or layer.key!=(c._version,cw,ch,self.color,getattr(c.tk,'photo_version',0))
            if fresh:layer=self.cache[c]=PanLayer(c,cw,ch,self.color,layer)
            patch=layer.compose(c._shift,fresh)
            if patch:
                start,pixels=patch
                box=(x,y+start,x+cw,y+start+pixels.height)
                self.image.paste(pixels,box)
                gui.InvalidateRect(self.hwnd,box,False)
        gui.UpdateWindow(self.hwnd)
    def show(self):
        w,h,x,y=self.top._geo
        gui.SetWindowPos(self.hwnd,win.HWND_TOPMOST if self.top._attrs.get('-topmost') else 0,x,y,w,h,
            win.SWP_NOACTIVATE|win.SWP_SHOWWINDOW|(0 if self.top._attrs.get('-topmost') else win.SWP_NOZORDER))
        self.draw()
    def hide(self):
        gui.ShowWindow(self.hwnd,win.SW_HIDE)
        self.cache.clear()
        self.layout=None
        self.image=None
    def close(self):
        gui.DestroyWindow(self.hwnd)
        gui.UnregisterClass(self.cls.lpszClassName,self.cls.hInstance)
