"""HUD-only physical-pixel typography and bounded, resolution-independent cards.

No process access, timers, display enumeration or per-frame file operations.
World projection and map dimensions are intentionally outside this module.
"""
from contextlib import contextmanager
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import tempfile
from functools import lru_cache

CARDS = {
    'stats': ('王国概况', (16, 12, 690, 40)),
    'clock': ('时间与血月', (1630, 48, 1908, 80)),
    'wallet': ('钱袋余额', (1620, 100, 1904, 150)),
    'stamina': ('坐骑耐力', (853, 690, 1067, 712)),
    'shortcuts': ('快捷看板', (280, 752, 1640, 774)),
    'boss': ('首领血条', (718, 28, 1202, 74)),
    'radar_left': ('左侧突袭雷达', (27, 418, 407, 496)),
    'radar_right': ('右侧突袭雷达', (1513, 418, 1893, 496)),
    'breach': ('破墙提示', (666, 28, 1254, 92)),
    'blessings': ('祝福与沙漏', (1544, 160, 1904, 300)),
    'battle': ('夜间战报', (1526, 520, 1904, 738)),
    'garrison': ('城墙驻军', (788, 560, 1132, 712)),
    'front_left': ('左侧前沿预警', (16, 180, 262, 264)),
    'front_right': ('右侧前沿预警', (1658, 180, 1904, 264)),
    'construction_left': ('左侧施工', (16, 300, 320, 500)),
    'construction_right': ('右侧施工', (1600, 300, 1904, 500)),
}


def pixel_font(font, scale=1.):
    """R78 typography at its 144-DPI reference size."""
    if scale==1. and isinstance(font,tuple) and len(font)>1 and type(font[1]) is int and font[1]<0:
        return font
    if not isinstance(font, (tuple, list)) or len(font)<2 or not isinstance(font[1], (int,float)):
        return font
    return _pixel_tuple(tuple(font),scale)


@lru_cache(maxsize=128)
def _pixel_tuple(font,scale):
    size=font[1]
    pixels=max(12,round(size*2)) if size>0 else abs(size)
    return (font[0], -max(1,round(pixels*scale)), *font[2:])


def _number(value, default, low, high):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):return default
    return min(high,max(low,float(value)))


def clean_profile(value):
    value=value if isinstance(value,dict) else {}
    result={'schema':1,'size':_number(value.get('size'),1.,1.,2.),'world_size':_number(value.get('world_size'),1.,1.,2.),'auto':value.get('auto',True) is not False,'cards':{}}
    cards=value.get('cards')
    for key,row in (cards.items() if isinstance(cards,dict) else ()):
        if key not in CARDS or not isinstance(row,dict):continue
        item={'size':_number(row.get('size'),1.,1.,2.)}
        if all(isinstance(row.get(k),(int,float)) and not isinstance(row[k],bool) and math.isfinite(row[k]) for k in ('x','y')):
            item.update(x=_number(row['x'],0,0,1),y=_number(row['y'],0,0,1))
        result['cards'][key]=item
    return result


def load_profile(path):
    try:
        p=Path(path)
        if p.stat().st_size>16384:return clean_profile(None)
        return clean_profile(json.loads(p.read_text(encoding='utf8')))
    except (OSError,ValueError,TypeError):return clean_profile(None)


def save_profile(path,profile):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='hud-layout-',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf8') as stream:
            json.dump(clean_profile(profile),stream,ensure_ascii=False,indent=2)
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def profile_path():
    from installation_profile import installation_root
    root=installation_root()
    if root is not None:return root/'Crownwatch'/'hud_layout.json'
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'Crownwatch'/'hud_layout.json'


class Layout:
    def __init__(self,profile=None):
        self.profile=clean_profile(profile);self.revision=0;self.cache={};self.bounds={};self.base_boxes={}
        self.dpi=144

    def auto_scale(self,width,height):
        from hud_style import card_scale
        return card_scale(width,height,self.dpi) if self.profile['auto'] else 1.

    def apply(self,profile):
        self.profile=clean_profile(profile);self.revision+=1;self.cache.clear();self.bounds.clear();self.base_boxes.clear()

    def transform(self,key,box,width,height,map_height=0):
        """Scale contents together; an entire card is clamped above the map."""
        token=(key,tuple(box),width,height,map_height,self.dpi)
        self.base_boxes[key]=tuple(box)
        row=self.profile['cards'].get(key,{})
        auto=self.auto_scale(width,height)
        requested=auto*self.profile['size']*row.get('size',1.)
        avoid=('x' not in row and key in ('stats','clock','wallet','boss','breach','blessings','battle'))
        if avoid:token+=(tuple((k,v) for k,v in self.bounds.items() if k!=key),)
        if token in self.cache:
            value,rect=self.cache[token];self.bounds[key]=rect;return value
        x,y,r,b=box
        scale=requested
        # Keep a readable font floor. Large cards wrap before reaching here.
        scale=max(1.,scale)
        w,h=max(1,r-x),max(1,b-y);bottom=max(40,height-map_height)
        scale=min(scale,max(1.,(width-16)/w),max(1.,(bottom-16)/h))
        sw,sh=w*scale,h*scale
        if 'x' in row:
            tx=8+row['x']*max(0,width-16-sw);ty=8+row['y']*max(0,bottom-16-sh)
        else:
            # Grow inward from the closest screen edge, preserving the old slot.
            ax=0 if x+w/2<width*.33 else 1 if x+w/2>width*.67 else .5
            ay=1 if y+h/2>height*.5 else 0
            tx=x+ax*(w-sw);ty=y+ay*(h-sh)
        tx=min(max(8,tx),max(8,width-8-sw));ty=min(max(8,ty),max(8,bottom-4-sh))
        if key == 'wallet' and 'x' not in row:
            reserve=min(width*.25,max(140.,height*.25))
            right=width-reserve-12
            if right-sw>=width*.5+136:
                tx=min(tx,right-sw)
            else:
                ty=max(ty,min(max(8,bottom-4-sh),round(height*.16)+8))
        if avoid:
            obstacles=[rect for k,rect in self.bounds.items() if k!=key and tx<rect[2]+8 and tx+sw>rect[0]-8]
            candidates={ty,*[v[3]+8 for v in obstacles],*[v[1]-sh-8 for v in obstacles]}
            for candidate in sorted(candidates,key=lambda y:(abs(y-ty),y)):
                if 8<=candidate<=bottom-4-sh and not any(candidate<v[3]+8 and candidate+sh>v[1]-8 for v in obstacles):
                    ty=candidate;break
        value=(scale,tx-x*scale,ty-y*scale)
        if len(self.cache)>=96:self.cache.clear()
        self.bounds[key]=(tx,ty,tx+sw,ty+sh)
        self.cache[token]=(value,self.bounds[key])
        return value


def map_options(kind,coords,options,transform,canvas=None):
    if transform==(1.,0.,0.):return coords,options
    scale,dx,dy=transform
    coords=tuple(v*scale+(dx if i%2==0 else dy) for i,v in enumerate(coords))
    options=dict(options)
    if kind=='text' and 'font' in options:
        font=options['font']
        # Raw painters sometimes supply Tk Font objects; preserve their family/style.
        if hasattr(font,'actual'):
            faces=getattr(canvas,'_hud_layout_faces',None)
            if faces is None:
                faces={}
                if canvas is not None:canvas._hud_layout_faces=faces
            if str(font) not in faces:
                face=font.actual();faces[str(font)]=(face['family'],int(font.cget('size')),face['weight'],face['slant'])
            font=faces[str(font)]
        options['font']=pixel_font(font,scale)
    if kind=='image' and scale!=1. and canvas is not None and options.get('image'):
        from PIL import Image
        import cwmodel as ImageTk
        image=options['image'];cache=getattr(canvas,'_hud_layout_images',None)
        if cache is None:cache=canvas._hud_layout_images={}
        token=(str(image),scale)
        if token not in cache:
            # Resizing a window can produce many fractional scales. Retained
            # items hold their own active images; obsolete variants stay bounded.
            if len(cache)>=64:cache.clear()
            original=ImageTk.getimage(image)
            cache[token]=ImageTk.PhotoImage(original.resize((max(1,round(original.width*scale)),max(1,round(original.height*scale))),Image.Resampling.NEAREST),master=canvas)
        options['image']=cache[token]
    for name in ('width','activewidth','dashoffset'):
        if name in options and isinstance(options[name],(int,float)):
            options[name]*=scale
    return coords,options


@contextmanager
def card(canvas,key,box,width,height,map_height=0):
    old=getattr(canvas,'_hud_card_transform',None)
    layout=getattr(canvas,'_hud_layout',None)
    canvas._hud_card_transform=layout.transform(key,box,width,height,map_height) if layout else None
    try:yield
    finally:canvas._hud_card_transform=old


def actual_box(canvas,box):
    value=getattr(canvas,'_hud_card_transform',None)
    if value:
        s,dx,dy=value;return tuple(v*s+(dx if i%2==0 else dy) for i,v in enumerate(box))
    return tuple(box)


def world_scale(canvas,height):
    layout=getattr(canvas,'_hud_layout',None)
    if not layout:return 1.
    reference=getattr(canvas,'_hud_style_reference_height',height)
    return layout.auto_scale(getattr(canvas,'_hud_view_width',1920),reference)*layout.profile['world_size']


def world_transform(x,y,scale):
    return None if scale==1. else (scale,x*(1-scale),y*(1-scale))


def diagnostics(layout):
    if not layout:return {'font_units':'physical_pixels','layout_schema':1}
    return {'font_units':'physical_pixels','layout_schema':1,'revision':layout.revision,
        'settings':deepcopy(layout.profile),'card_bounds':dict(layout.bounds)}


def overlay_diagnostics(overlay):
    result=diagnostics(getattr(overlay,'hud_layout',None));views=[]
    if overlay:
        canvases=[getattr(overlay,'canvas',None),*getattr(overlay,'_split_canvases',{}).values()]
        seen=set()
        for canvas in canvases:
            if canvas is None or id(canvas) in seen:continue
            seen.add(id(canvas));layout=getattr(canvas,'_hud_layout',None)
            if layout:
                views.append({'width':getattr(canvas,'_hud_view_width',None),'height':getattr(canvas,'_hud_view_height',None),
                    'map_reserved_height':getattr(canvas,'_hud_map_height',None),'card_bounds':dict(layout.bounds)})
    result['viewports']=views[:3];return result
