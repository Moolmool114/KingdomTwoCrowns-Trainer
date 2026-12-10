"""Construction-only HUD: original Canvas bars and bounded edge lists.

No sampler, timer, thread, process read or scene query lives in this module.
The caller supplies the existing immutable advisor snapshot and viewport bounds.
"""
import math
from contextlib import nullcontext
import tkinter as tk
from tkinter import font as tkfont

from ui_language import current_language, tr

GOLD='#E7C57D';TEXT='#E7E1D2';MUTED='#A7ACAA';GREEN='#ADD6AF';AMBER='#E8B88B'


def finite(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def construction_uid(uid):
    """Use the source building ID, not the world's avoidance-tier namespace."""
    if isinstance(uid,tuple) and len(uid)==2 and uid[0]=='construction':return uid[1]
    return uid


def list_only_rows(rows,visible_uids=()):
    """Only an actually painted world bar suppresses a side-list entry.

    The caller unions the IDs returned by every viewport in this frame. An
    empty set is also correct when the world bars are disabled; camera bounds
    alone cannot establish that a bar was painted.
    """
    visible=frozenset(construction_uid(uid) for uid in visible_uids)
    return tuple(row for row in rows if construction_uid(row.get('uid')) not in visible)


def construction_caption(row):
    label = tr(row['name']+' · 施工 '+str(row['percent'])+'%')
    state = row.get('state')
    if state in ('已暂停','待工匠','暂未推进'):
        label += ' · '+tr(state)
    return label


def draw_construction(canvas,rows,tiers,bar_y,font,viewport=None):
    """Paint 104 x 8 meters and return the source IDs actually visible.

    ``viewport`` is (left, top, right, bottom) in this canvas's coordinates.
    Suppress the side list only when the full caption and meter fit.
    """
    visible=set()
    from hud_layout import pixel_font, world_transform
    scale=getattr(canvas,'_hud_world_scale',1.)
    face=(font,-12)
    retain=getattr(canvas,'keep_world_box_in_view',None)
    label_font=None
    for row,tier in zip(rows,tiers):
        if tier is None:
            continue
        x=row['sx'];y=bar_y(tier);ratio=max(0,min(1,row['percent']/100))
        label=row.get('label') or construction_caption(row)
        box=None
        if viewport is not None:
            left,top,right,bottom=viewport
            if label_font is None:
                label_font=tkfont.Font(root=canvas,font=pixel_font(face,scale))
                label_half=(label_font.metrics('linespace')+1)/2
            text_width=getattr(canvas,'text_width',label_font.measure)
            label_width=text_width(label,pixel_font(face,scale)) if hasattr(canvas,'text_width') else text_width(label)
            half=max(54*scale,(label_width+4)/2)
            y1,y2=y-10*scale-label_half-1,y+8*scale+2
            if y1<top or y2>bottom or half*2>right-left-12:
                continue
            x=min(max(x,left+6+half),right-6-half)
            box=(x-half,y1,x+half,y2)
        canvas._hud_card_transform=world_transform(x,y,scale)
        with retain(box,viewport[2]) if box is not None and retain else nullcontext():
            canvas.create_text(x,y-10,text=label,fill='#F4D28C',font=face,tags='advisor_construction')
            canvas.create_rectangle(x-52,y,x+52,y+8,fill='#302B24',outline='#9A8253',tags='advisor_construction')
            canvas.create_rectangle(x-51,y+1,x-51+102*ratio,y+7,fill='#E1BD72',outline='',tags='advisor_construction')
        uid=construction_uid(row.get('uid'))
        if uid is not None:visible.add(uid)
    canvas._hud_card_transform=None
    return frozenset(visible)


def assignment_caption(row):
    """Unknown is never a fabricated zero or an inferred lack of workers."""
    assigned=row.get('assigned')
    if not isinstance(assigned,int) or isinstance(assigned,bool) or assigned<0:
        return ('工匠未识别' if current_language()=='zh' else 'Workers unknown'),MUTED
    if assigned==0:return ('待分配工匠' if current_language()=='zh' else 'Awaiting workers'),AMBER
    queued=row.get('queued_workers')
    if current_language()=='zh':
        text=f'工匠 {assigned}'
        if isinstance(queued,int) and queued>0:text+=f' · 排定 {queued}'
    else:
        text=f'Workers {assigned}'
        if isinstance(queued,int) and queued>0:text+=f' · queued {queued}'
    return text,GREEN


def work_caption(row):
    assignment,tone = assignment_caption(row)
    state = row.get('state')
    if state in ('待工匠','暂未推进') and row.get('assigned')==0:
        return assignment,AMBER
    if state in ('已暂停','待工匠','暂未推进','施工中'):
        tone = MUTED if state=='已暂停' else AMBER if state in ('待工匠','暂未推进') else tone
        return tr(state)+' · '+assignment,tone
    return assignment,tone


class ConstructionListPainter:
    TAG='advisor_construction_lists'
    SIDES=('左侧','右侧')

    def __init__(self,canvas):
        self.canvas=canvas;self.items={};self.styles={};self.pages={side:0 for side in self.SIDES}
        self.rows={};self.hits=();self.bounds={};self.signature=None;self.top_item=None
        self._fonts={};self._measure_cache={};self.metrics={'paints':0,'max_items':0}

    def _clear_if_deleted(self):
        if self.top_item is not None and not tk.Canvas.type(self.canvas,self.top_item):
            self.items.clear();self.styles.clear();self.top_item=None;self.signature=None

    def _ensure_top(self):
        if self.top_item is not None and tk.Canvas.find_above(self.canvas,self.top_item):
            tk.Canvas.tag_raise(self.canvas,self.TAG)

    def _item(self,side,key,kind,coords,**options):
        transform=getattr(self,'_layout_transforms',{}).get(side)
        if transform is not None:
            from hud_layout import map_options
            coords,options=map_options(kind,coords,options,transform,self.canvas)
        identity=(side,key);coords=tuple(coords);options=dict(options,state='normal')
        item=self.items.get(identity)
        if item is None:
            item=tk.Canvas._create(self.canvas,kind,coords,
                dict(options,tags=(self.TAG,self.TAG+'_'+side)))
            self.items[identity]=self.top_item=item
        else:
            old_coords,old_options=self.styles[identity]
            if old_coords!=coords:tk.Canvas.coords(self.canvas,item,*coords)
            changed={key:value for key,value in options.items() if old_options.get(key)!=value}
            if changed:tk.Canvas.itemconfigure(self.canvas,item,**changed)
        self.styles[identity]=(coords,options)
        self._used.add(identity)
        return item

    def _wrap(self,text,width,font):
        key=text,width,font
        if key in self._measure_cache:return self._measure_cache[key]
        if font not in self._fonts:self._fonts[font]=tkfont.Font(root=self.canvas,font=(font,-12))
        measured=self._fonts[font]
        lines=[];line=''
        for char in text:
            if line and measured.measure(line+char)>width:lines.append(line);line=char
            else:line+=char
        if line:lines.append(line)
        result='\n'.join(lines) or text
        if len(self._measure_cache)>128:self._measure_cache.clear()
        self._measure_cache[key]=result
        return result

    def update(self,rows,width,height,font,player_x=None,top=100,blocked=()):
        self._clear_if_deleted()
        valid=tuple({key:row.get(key) for key in ('uid','name','x','percent','state','assigned','queued_workers')}
            for row in rows if finite(row.get('x')) and finite(row.get('percent')) and 0<=row['percent']<100)
        if not finite(player_x):player_x=0.
        groups={side:tuple(sorted((r for r in valid if (r['x']<player_x)==(side=='左侧')),
            key=lambda r:(abs(r['x']-player_x),r['x'],str(r.get('uid'))))) for side in self.SIDES}
        # Player motion changes only the displayed integer distances. The list
        # does not request or depend on the world HUD's per-frame camera tick.
        origin=round(player_x)
        signature=(groups,width,height,font,origin,top,tuple(blocked),current_language(),dict(self.pages),getattr(self.canvas,'_hud_layout_revision',0))
        if signature==self.signature:
            if valid:self._ensure_top()
            return
        self.signature=signature;self.rows=groups;self.width=width;self.height=height
        self.font=font;self.origin=origin;self.top=top;self.blocked=tuple(blocked)
        self.paint()

    def paint(self):
        self._used=set();hits=[];self.bounds={};unplaced=[];self.metrics['paints']+=1
        self._layout_transforms={}
        for side,rows in self.rows.items():
            if not rows:continue
            left=side=='左侧'
            w=min(304,max(232,self.width*.22),max(160,self.width/2-24))
            x=16 if left else self.width-w-16
            rendered_all=[]
            for row in rows:
                name=self._wrap(tr(str(row.get('name') or '设施')),w-82,self.font)
                caption,tone=work_caption(row)
                caption=self._wrap(caption,w-76,self.font)
                row_h=43+(name.count('\n')+caption.count('\n'))*14
                rendered_all.append((row,name,row_h,caption,tone))
            minimum=36+max(row[2] for row in rendered_all)
            placement=None
            # Prefer the outer edge. If a tall side warning fills that strip,
            # search inward within the same half, preserving left/right meaning.
            inward=self.width/2-w-12 if left else self.width/2+12
            candidates=(x,inward) if (left and inward>x or not left and inward<x) else (x,)
            for candidate in candidates:
                # Choose a whole free vertical segment rather than checking only
                # the header: a tall list cannot grow through a warning below it.
                cursor=max(12,self.top);segments=[];bottom=self.height-12
                for rect in sorted(self.blocked,key=lambda r:r[1]):
                    if rect[0]>=candidate+w or rect[2]<=candidate or rect[3]+10<=cursor:continue
                    if rect[1]-10>cursor:segments.append((cursor,min(bottom,rect[1]-10)))
                    cursor=max(cursor,rect[3]+10)
                if cursor<bottom:segments.append((cursor,bottom))
                usable=[segment for segment in segments if segment[1]-segment[0]>=minimum]
                if usable:
                    x=candidate;y,end=usable[0];placement=True;break
            if not placement:
                unplaced.append(side);continue
            available=end-y;page_rows=[];part=[];used=36
            # Pack by true wrapped row heights so paging cannot skip a long name
            # when another page happens to fit a different number of rows.
            for row in rendered_all:
                if part and (len(part)>=6 or used+row[2]>available):
                    page_rows.append(part);part=[];used=36
                part.append(row);used+=row[2]
            if part:page_rows.append(part)
            pages=len(page_rows);page=min(self.pages[side],pages-1);self.pages[side]=page
            rendered=page_rows[page];h=36+sum(row[2] for row in rendered)
            box=(x,y,x+w,y+h);layout=getattr(self.canvas,'_hud_layout',None)
            if layout:
                key='construction_left' if left else 'construction_right'
                self._layout_transforms[side]=layout.transform(key,box,self.width,self.height,getattr(self.canvas,'_hud_map_height',0))
                self.bounds[side]=layout.bounds[key]
            else:self.bounds[side]=box
            self._item(side,'body','polygon',(x,y,x+w-6,y,x+w,y+6,x+w,y+h,x+6,y+h,x,y+h-6),
                fill='#1D2226',outline='#5B5849',width=1)
            self._item(side,'accent','rectangle',(x,y+6,x+2,y+h-6) if left else (x+w-2,y+6,x+w,y+h-6),
                fill=GOLD,outline='')
            title=(('左侧施工' if left else '右侧施工') if current_language()=='zh' else
                   ('Left works' if left else 'Right works'))
            title+=f'  {len(rows)}'
            self._item(side,'title','text',(x+12 if left else x+w-12,y+14),text=title,
                anchor='w' if left else 'e',fill=GOLD,font=(self.font,-12,'bold'))
            cy=y+31
            for index,(row,name,row_h,caption,color) in enumerate(rendered):
                name_y=cy+max(0,name.count('\n'))*7
                self._item(side,(index,'name'),'text',(x+12 if left else x+w-12,name_y),text=name,
                    anchor='w' if left else 'e',justify='left' if left else 'right',fill=TEXT,font=(self.font,-12))
                self._item(side,(index,'percent'),'text',(x+w-12 if left else x+12,cy+1),
                    text=f"{int(row['percent'])}%",anchor='e' if left else 'w',fill=GOLD,font=(self.font,-15,'bold'))
                distance=f"{abs(row['x']-self.origin):.0f}m"
                caption_y=cy+18+name.count('\n')*14
                self._item(side,(index,'workers'),'text',(x+12 if left else x+w-12,caption_y+caption.count('\n')*7),
                    text=caption,anchor='w' if left else 'e',justify='left' if left else 'right',fill=color,font=(self.font,-12))
                self._item(side,(index,'distance'),'text',(x+w-12 if left else x+12,cy+18+name.count('\n')*14),
                    text=distance,anchor='e' if left else 'w',fill=MUTED,font=(self.font,-12))
                by=cy+32+(name.count('\n')+caption.count('\n'))*14
                self._item(side,(index,'track'),'rectangle',(x+12,by,x+w-12,by+3),fill='#3C403A',outline='')
                ratio=max(0,min(1,row['percent']/100));start=x+12 if left else x+w-12-(w-24)*ratio
                self._item(side,(index,'fill'),'rectangle',(start,by,start+(w-24)*ratio,by+3),fill='#CFAC62',outline='')
                cy+=row_h
            if pages>1:
                text=f'‹ {page+1}/{pages} ›';px=x+w-12 if left else x+12
                self._item(side,'pages','text',(px,y+14),text=text,anchor='e' if left else 'w',
                    fill=GOLD,font=(self.font,-12,'bold'))
                cx=px-30 if left else px+30
                hits.extend(((cx-34,y+2,cx,y+27,side,-1),(cx,y+2,cx+34,y+27,side,1)))
        for identity in self.items.keys()-self._used:
            coords,options=self.styles[identity]
            if options.get('state')!='hidden':
                tk.Canvas.itemconfigure(self.canvas,self.items[identity],state='hidden')
                self.styles[identity]=(coords,dict(options,state='hidden'))
        transformed=[]
        for x1,y1,x2,y2,side,delta in hits:
            value=self._layout_transforms.get(side)
            if value:
                scale,dx,dy=value;x1=x1*scale+dx;x2=x2*scale+dx;y1=y1*scale+dy;y2=y2*scale+dy
            transformed.append((x1,y1,x2,y2,side,delta))
        self.hits=tuple(transformed);self.canvas._construction_list_hits=self.hits
        self.canvas._construction_list_unplaced=tuple(unplaced)
        self.metrics['max_items']=max(self.metrics['max_items'],len(self.items))
        if self._used:self._ensure_top()

    def click(self,x,y,visible_hits=None):
        for x1,y1,x2,y2,side,delta in self.hits if visible_hits is None else visible_hits:
            if x1<=x<=x2 and y1<=y<=y2:
                self.pages[side]=max(0,self.pages[side]+delta)
                self.signature=None;self.paint();return True
        return False


def draw_construction_lists(canvas,rows,width,height,font,player_x=None,top=100,blocked=(),visible_uids=()):
    rows=list_only_rows(rows,visible_uids)
    painter=getattr(canvas,'_construction_list_painter',None)
    if painter is None:
        if not rows:return
        painter=canvas._construction_list_painter=ConstructionListPainter(canvas)
    painter.update(rows,width,height,font,player_x,top,blocked)


def construction_list_click(canvas,x,y,visible_hits=None):
    painter=getattr(canvas,'_construction_list_painter',None)
    if not painter:return False
    return painter.click(x,y) if visible_hits is None else painter.click(x,y,visible_hits)
