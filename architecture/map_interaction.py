"""Map-only interaction and colored labels; no game reads or writes."""
import math
import re
import time
from cwmodel import font as tkfont
from collections import OrderedDict
from shop_catalog import SHOP_COLORS
from ui_language import tr

LEVEL_COLORS=('#A6ADB8','#B8E87C','#72D6F5','#B9A0FF','#F5CF63','#FFAB79','#FF83B2','#77E8C1')
TOKEN=re.compile(r'Lv\.\d+|\d+人|\d+ recruits|(?:弓|锤|农具|面包)\d+|(?:Bows|Hammers|Scythes|Bread)\s*\d+')

def token_color(text,default):
    if text.startswith('Lv.'):
        return LEVEL_COLORS[min(int(text[3:]),len(LEVEL_COLORS)-1)]
    if text.endswith(('人',' recruits')):return '#FFF06B'
    for role,label in (('bow','弓'),('hammer','锤'),('scythe','农具'),('bread','面包')):
        if text.startswith((label,{'bow':'Bows','hammer':'Hammers','scythe':'Scythes','bread':'Bread'}[role])):return SHOP_COLORS[role]
    return default

def label_font(canvas,family,size,bold=False):
    cache=getattr(canvas,'_map_rich_fonts',None)
    if cache is None:cache=canvas._map_rich_fonts={}
    key=(family,size,bold)
    if key not in cache:cache[key]=tkfont.Font(root=canvas,family=family,size=-size,weight='bold' if bold else 'normal')
    return cache[key]

def draw_colored_label(canvas,x,y,text,family,size,color,tags=(),wrap=0,shadow=False,highlights=()):
    # Visible spans are disjoint: no complete white copy of a colored number
    # is painted underneath it. Their actual Canvas bounds remain measurable.
    text=tr(text)
    cache=getattr(canvas,'_map_rich_runs',None)
    if cache is None:cache=canvas._map_rich_runs=OrderedDict()
    highlights=tuple((tr(name),tint) for name,tint in highlights)
    key=(family,size,text,wrap,highlights)
    cached=cache.get(key)
    if cached is None:
        font=label_font(canvas,family,size)
        if wrap:
            from map_layout import wrap_label
            text=wrap_label(text,wrap,font.measure)
        lines=text.split('\n');line_height=font.metrics('linespace');runs=[]
        flat=''.join(lines);matches=[(m.start(),m.end(),m.group()) for m in TOKEN.finditer(flat)]
        for name,tint in highlights:
            matches.extend((m.start(),m.end(),tint) for m in re.finditer(re.escape(name),flat))
        matches.sort(key=lambda row:row[0]);line_start=0
        for row,line in enumerate(lines):
            xx=-font.measure(line)/2;yy=(row-(len(lines)-1)/2)*line_height
            previous=0
            for begin,finish,token in matches:
                start=max(0,begin-line_start);end=min(len(line),finish-line_start)
                if start>=end:continue
                if start>previous:runs.append((xx+font.measure(line[:previous]),yy,line[previous:start],None))
                runs.append((xx+font.measure(line[:start]),yy,line[start:end],token));previous=end
            if previous<len(line):runs.append((xx+font.measure(line[:previous]),yy,line[previous:],None))
            line_start+=len(line)
        cached=cache[key]=(text,runs)
        if len(cache)>2048:cache.popitem(last=False)
    cache.move_to_end(key);text,runs=cached
    if shadow:canvas.create_text(x+1,y+1,text=text,font=(family,-size),fill='#081117')
    if not any(run[3] for run in runs):
        return canvas.create_text(x,y,text=text,font=(family,-size),fill=color,tags=tags)
    item=None
    for xx,yy,chunk,colored in runs:
        span_tags=(tags,) if isinstance(tags,str) else tuple(tags)
        current=canvas.create_text(x+xx,y+yy,text=chunk,anchor='w',font=(family,-size),
            fill=(colored if colored.startswith('#') else token_color(colored,color)) if colored else color,
            tags=span_tags+('map_camp_recruitable' if colored and colored.startswith('#') else 'map_colored_token' if colored else 'map_label_span',))
        if item is None:item=current
    return item

def draw_map_totals(canvas,data,x,y,family,size=13):
    values=[('可招募 ',sum(max(0,int(n)) for _,n in data.get('camp_counts',())),'#FFF06B')]
    stocks=data.get('shop_stocks',());totals={role:0 for role in SHOP_COLORS};unknown=set()
    for _,role,count in stocks:
        if role not in totals:continue
        if count is None:unknown.add(role)
        else:totals[role]+=max(0,int(count))
    from shop_catalog import SHOP_NAMES
    values.extend((SHOP_NAMES[role]+' ','?' if role in unknown else totals[role],SHOP_COLORS[role]) for role in ('bow','hammer','scythe','bread'))
    font=label_font(canvas,family,size)
    widths=getattr(canvas,'_map_totals_widths',None)
    if widths is None:widths=canvas._map_totals_widths={}
    for label,value,color in values:
        caption=label+str(value)
        if caption not in widths:widths[caption]=font.measure(caption)
        canvas.create_text(x,y,text=caption,anchor='w',fill=color,font=(family,-size),tags='map_stock_totals')
        x+=widths[caption]+22
    if len(widths)>512:widths.clear()

def popup_input(popup,x,y,clicked=False,now=None,*,bounds=None):
    """Only real pointer movement/clicks extend the two-second idle deadline."""
    if not popup:return False
    now=time.monotonic() if now is None else now
    if bounds is None:bounds=popup.get('_input_bounds',popup.get('_bounds'))
    inside=bool(bounds and bounds[0]<=x<=bounds[2] and bounds[1]<=y<=bounds[3])
    if clicked and not inside:return True
    position=(x,y)
    if inside and (clicked or position!=popup.get('_pointer')):popup['until']=now+2.
    popup['_pointer']=position
    return now>=popup.get('until',now+2.)

class GroupLabel(str):
    def __new__(cls,text,targets,anchor):
        value=super().__new__(cls,text);value.payload={'text':text,'targets':tuple(targets),'anchor':anchor}
        return value


def map_input(canvas,x,y):
    """Resolve explicit controls before a label shared by several sites."""
    hit = next(((target,scope) for a,b,c,d,target,scope in getattr(canvas,'_map_hitboxes',())
                if a<=x<=c and b<=y<=d),None)
    if hit and len(hit[0])>4:
        return hit,None
    group = next(((label,scope) for a,b,c,d,label,scope in getattr(canvas,'_map_details',())
                  if a<=x<=c and b<=y<=d and (not hit or hit[1]==scope)),None)
    return hit,group


class MapDrag:
    """Keep a drag anchored to the map shown on the first mouse-down."""
    def __init__(self, area, x, y):
        self.area=area
        self.x,self.y=x,y
        self.moved=False

    @classmethod
    def start(cls,canvas,x,y):
        area=getattr(canvas,'_map_gesture_area',None)
        hit,_=map_input(canvas,x,y)
        if area and area[0]<=x<=area[2] and area[1]<=y<=area[3] and not (hit and len(hit[0])>4):
            return cls(area,x,y)
        return None

    def update(self,x,y):
        self.moved=self.moved or abs(x-self.x)>=5 or abs(y-self.y)>=5
        if not self.moved:
            return None
        _,_,_,_,left,right,lo,hi,zoom,scope=self.area
        if zoom>1 and right>left:
            return (lo+hi)/2-(x-self.x)*(hi-lo)/(right-left),zoom,scope
        return None


class MapPan:
    def __init__(self):
        self.reset()
        self.visibility=(True,True)
        self.fog=False

    def reset(self):
        self.center=self.scope=None
        self.until=0.

    def _bounds(self, navigation):
        from map_layout import overview_bounds
        if self.visibility!=(True, True):
            from map_visibility import MapVisibility
            navigation=MapVisibility().select(navigation,*self.visibility)
        if self.fog:
            from map_discovery import disclose_navigation
            navigation=disclose_navigation(navigation,True)
        return overview_bounds(navigation)

    def focus(self,navigation,zoom,x,now=None):
        if not navigation or not navigation.get('bounds') or not isinstance(x,(int,float)) or not math.isfinite(x):return False
        lo,hi=self._bounds(navigation)
        if not lo<=x<=hi:return False
        span=(hi-lo)/max(1.,zoom)
        self.center=min(hi-span/2,max(lo+span/2,x))
        self.scope=navigation.get('_scope');self.until=(time.monotonic() if now is None else now)+8.
        return True
    def move(self,navigation,zoom,direction,now=None):
        if not navigation or zoom<=1:return False
        bounds=navigation.get('bounds')
        if not bounds:return False
        now=time.monotonic() if now is None else now
        current=self.value(navigation,now)
        lo,hi=self._bounds(navigation);span=(hi-lo)/zoom
        center=current if current is not None else navigation.get('player_x',(lo+hi)/2)
        if not isinstance(center,(float,int)) or not math.isfinite(center):center=(lo+hi)/2
        self.center=min(hi-span/2,max(lo+span/2,center+direction*span*.35))
        self.scope=navigation.get('_scope');self.until=now+8.;return True
    def value(self,navigation,now=None):
        now=time.monotonic() if now is None else now
        if not navigation or navigation.get('_scope')!=self.scope or now>=self.until:
            self.center=None
        return self.center

    def drag(self,navigation,scope,zoom,center):
        if not navigation or navigation.get('_scope')!=scope or not navigation.get('bounds') or zoom<=1:
            return False
        if not isinstance(center,(float,int)) or not math.isfinite(center):return False
        lo,hi=self._bounds(navigation)
        return self.focus(navigation,zoom,min(hi,max(lo,center)))

def draw_detail_popup(canvas,popup,data,width,height,family):
    if not popup or popup.get('scope')!=data.get('_scope'):return
    targets=popup.get('targets',())
    if not targets:return
    from kingdom_info import camp_target_caption
    captions={tuple(target):camp_target_caption(target,data) if data.get('_information') else target[1] for target in targets}
    font=label_font(canvas,family,14)
    # Wrap complete names and paginate dense groups; never shrink to illegible
    # text, truncate names, or let a hit region cover another row.
    from map_layout import wrap_label
    cx,anchor_y=popup['anchor'];line_height=font.metrics('linespace')
    max_width=max(80,min(width-24,1100));max_height=max(50,min(height-20,anchor_y-16,360))
    preferred=max(150,min(420,max(font.measure(captions[tuple(t)]) for t in targets)+26))
    columns=max(1,min(3,int(max_width//preferred)))
    col_width=min(preferred,max_width/columns);content_height=max(28,max_height-56)
    pages=[];page=[];column=0;row_y=0
    from garrison_hud import wall_target
    for target in targets:
        extra=28 if data.get('_garrison_details') and wall_target(target) else 0
        text=wrap_label(captions[tuple(target)],col_width-20-extra,font.measure)
        row_height=max(24,len(text.split('\n'))*line_height+8)
        if row_y and row_y+row_height>content_height:
            column+=1;row_y=0
        if column>=columns:
            pages.append(page);page=[];column=0;row_y=0
        page.append((target,text,column,row_y,row_height));row_y+=row_height
    if page:pages.append(page)
    page_index=max(0,min(int(popup.get('page',0)),len(pages)-1));page=pages[page_index]
    used_columns=max(item[2] for item in page)+1
    box_width=col_width*used_columns
    box_height=max(item[3]+item[4] for item in page)+28+(28 if len(pages)>1 else 0)
    left=max(8,min(width-box_width-8,cx-box_width/2));top=max(6,anchor_y-box_height-10)
    popup['_bounds']=(left,top,left+box_width,top+box_height)
    popup['_input_bounds']=popup['_bounds']
    canvas.create_rectangle(left,top,left+box_width,top+box_height,fill='#14232D',outline='#D2AF69',width=2,tags='map_popup')
    canvas.create_text(left+10,top+13,text='点击地点名称瞬移',fill='#F5CF63',font=(family,-12),anchor='w',tags='map_popup')
    links=[]
    for target,text,column,row_y,row_height in page:
        x=left+column*col_width;y=top+26+row_y
        if data.get('_information') and captions[tuple(target)]!=target[1]:
            middle=max(font.measure(line) for line in text.split('\n'))/2
            draw_colored_label(canvas,x+10+middle,y+row_height/2,text,family,14,'#9BDDF5',tags='map_popup_link')
        else:
            canvas.create_text(x+10,y+row_height/2,text=text,fill='#9BDDF5',font=font,anchor='w',tags='map_popup_link')
        extra=28 if data.get('_garrison_details') and wall_target(target) else 0
        links.append((x,y,x+col_width-extra,y+row_height,tuple(target[:4])+('single',),data.get('_scope')))
        if extra:
            sx=x+col_width-14;sy=y+row_height/2
            canvas.create_polygon(sx-7,sy-8,sx+7,sy-8,sx+6,sy+2,sx,sy+8,sx-6,sy+2,
                fill='#34494A',outline='#D6B879',width=1,tags='map_garrison_link')
            canvas.create_line(sx,sy-4,sx,sy+4,fill='#D6B879',tags='map_garrison_link')
            links.append((x+col_width-28,y,x+col_width,y+row_height,tuple(target[:4])+('garrison',),data.get('_scope')))
    if len(pages)>1:
        y=top+box_height-25
        canvas.create_text(left+box_width/2,y+12,text=f'{page_index+1}/{len(pages)}',fill='#F5CF63',font=(family,-12),tags='map_popup')
        for label,delta,x in (('上一页',-1,left+8),('下一页',1,left+box_width-66)):
            if 0<=page_index+delta<len(pages):
                canvas.create_text(x,y+12,text=label,anchor='w',fill='#9BDDF5',font=(family,-12),tags='map_popup')
                links.append((x,y,x+58,y+24,('page',page_index+delta,0,0,'page'),data.get('_scope')))
    canvas._map_hitboxes[0:0]=links
