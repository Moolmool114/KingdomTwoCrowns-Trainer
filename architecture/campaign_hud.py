"""Event-only battle sheet, known blessings, and in-map front assignments.

This module draws published facts only. It owns no game reads or timers.
"""
import cwmodel as tk
from cwmodel import font as tkfont
import cwmodel as ImageTk
from ui_language import current_language,tr
from kingdom_panel import glyph_image
from battle_report import sections as report_sections,label as report_label,figure as report_figure

BG='#17272E';INK='#E9E1CE';GOLD='#E8C680';MUTED='#A3B8BD';GREEN='#9DD7AB';AMBER='#F0C477';RED='#FF9B8E'
ROLES=(('archers','archer','弓箭手','#9ACFE4'),('pikemen','pikeman','长矛兵','#B8D7AC'),('leaders','knight','护卫','#D5C5F0'))
PHARAOH_ROLES=(ROLES[0],('javelin_throwers','javelin','投矛手','#F6D690'),ROLES[2])


def garrison_columns(row):
    return PHARAOH_ROLES if 'javelin_throwers' in row else ROLES


def _photo(canvas,key,color,size=16):
    cache=getattr(canvas,'_campaign_glyphs',None)
    if cache is None:cache=canvas._campaign_glyphs={}
    token=(key,color,size)
    if token not in cache:
        if key=='hourglass':
            from pixel_map_art import landmark_sprite
            img=landmark_sprite('沙漏',size=(size,size))
        else:img=glyph_image(key,size,color)
        cache[token]=ImageTk.PhotoImage(img,master=canvas)
    return cache[token]


def _fonts(canvas,family):
    cache=getattr(canvas,'_campaign_fonts',None)
    if cache is None:cache=canvas._campaign_fonts={}
    for size,bold in ((12,False),(13,True),(15,True),(24,True)):
        key=(family,size,bold)
        pixels={12:14,13:15,15:18,24:28}[size]
        if key not in cache:cache[key]=tkfont.Font(canvas,family=family,size=-pixels,weight='bold' if bold else 'normal')
    return cache


def _measure(canvas,face,text):
    cache=getattr(canvas,'_campaign_text_widths',None)
    if cache is None:cache=canvas._campaign_text_widths={}
    key=str(face),text
    if key not in cache:
        if len(cache)>=256:cache.clear()
        cache[key]=face.measure(text)
    return cache[key]


def front_row(canvas,row,x,y,anchor,family,available):
    """One original header lane, aligned under its own front durability."""
    face=_fonts(canvas,family)[family,12,False]
    measure=lambda value:_measure(canvas,face,value)
    tag='campaign_front_garrison';header=tr('到位/分配')
    if row.get('loading'):
        text=tr('驻军读取中');canvas.create_text(x,y,text=text,anchor=anchor,fill=MUTED,font=face,tags=tag)
        return measure(text)
    pair=lambda near,count:('?' if near is None else str(near))+'/'+('?' if count is None else str(count))
    roles=garrison_columns(row)
    parts=[(glyph,pair(row.get('near_'+role),row.get(role)),color) for role,glyph,_,color in roles]
    width=measure(header)+10+sum(20+measure(value)+10 for glyph,value,color in parts)
    if width>available:
        values=[row.get(r) for r,_,_,_ in roles];near=[row.get('near_'+r) for r,_,_,_ in roles]
        total=lambda v:None if None in v else sum(v)
        text=tr('驻军')+' '+header+'  '+pair(total(near),total(values))
        canvas.create_text(x,y,text=text,anchor=anchor,fill=INK,font=face,tags=tag)
        return measure(text)
    cursor=x-width if anchor=='e' else x
    canvas.create_text(cursor,y,text=header,anchor='w',fill=MUTED,font=face,tags=tag)
    cursor+=measure(header)+10
    for glyph,value,color in parts:
        canvas.create_image(cursor+7,y,image=_photo(canvas,glyph,color,14),tags=tag);cursor+=20
        canvas.create_text(cursor,y,text=value,anchor='w',fill=color,font=face,tags=tag)
        cursor+=measure(value)+10
    return width


def overlap(a,b):
    return a[0]<b[2]+8 and a[2]+8>b[0] and a[1]<b[3]+8 and a[3]+8>b[1]


def place_box(width,height,w,h,top,bottom,blocked,*,lower=False):
    """Bounded free segments: prefer the right edge, then move inward."""
    if w>width-24 or h>bottom-top:return None
    xs=tuple(dict.fromkeys((width-w-16,max(16,width/2-w/2),16)))
    for x in xs:
        candidates=[bottom-h if lower else top,top,bottom-h]
        for box in blocked:
            if x<box[2]+8 and x+w+8>box[0]:candidates.extend((box[3]+8,box[1]-h-8))
        good=[y for y in candidates if top<=y and y+h<=bottom and
              not any(overlap((x,y,x+w,y+h),b) for b in blocked)]
        if good:
            y=max(good) if lower else min(good)
            return (x,y,x+w,y+h)
    return None


def blessing_hit(overlay,x,y):
    for canvas in (getattr(overlay,'canvas',None),*getattr(overlay,'_split_canvases',{}).values()):
        if canvas is None:continue
        hit=getattr(canvas,'_campaign_blessings_hit',None)
        if hit:
            dx,dy,_,_=getattr(canvas,'_viewport_geometry',(0,0,0,0));a,b,c,d=hit
            if a<=x-dx<=c and b<=y-dy<=d:return True
    return False


def battle_hit(overlay,x,y):
    for canvas in (getattr(overlay,'canvas',None),*getattr(overlay,'_split_canvases',{}).values()):
        if canvas is None:continue
        hit=getattr(canvas,'_campaign_battle_hit',None)
        if not hit:continue
        dx,dy,_,_=getattr(canvas,'_viewport_geometry',(0,0,0,0));a,b,c,d=hit['bounds']
        if a<=x-dx<=c and b<=y-dy<=d:
            for page in getattr(canvas,'_campaign_battle_pages',()):
                left,top,right,bottom=page['bounds']
                if left<=x-dx<=right and top<=y-dy<=bottom:return dict(hit,**page,action='page')
            return hit
    return None


class CampaignPainter:
    TAG='campaign_hud'
    FRAGMENT=('campaign_hud_fragment',0)
    def __init__(self,canvas):
        self.canvas=canvas;self.items={};self.styles={};self.signature=None;self.top_item=None;self.bounds=()
        self.visible=False
        self.metrics=dict(paints=0,max_items=0)

    def item(self,key,kind,coords,**options):
        transform=getattr(self,'_layout_transform',None)
        if transform is not None:
            from hud_layout import map_options
            coords,options=map_options(kind,coords,options,transform,self.canvas)
        coords=tuple(coords);options=dict(options,state='normal');item=self.items.get(key)
        if item is None:
            item=tk.Canvas._create(self.canvas,kind,coords,dict(options,tags=(self.TAG,)))
            self.items[key]=self.top_item=item
            if hasattr(self.canvas,'_stack_pending'):self.canvas._stack_pending=True
        else:
            previous,style=self.styles[key]
            if previous!=coords:self.mutate('coords',item,*coords)
            changed={k:v for k,v in options.items() if style.get(k)!=v}
            if changed:self.mutate('itemconfigure',item,*self.canvas._options(changed))
        self.styles[key]=(coords,options);self.used.add(key)

    def mutate(self,op,*arguments):
        # Reuse the established structured Tcl batch, without touching its
        # world/map pools or translating data into an executable script.
        if hasattr(self.canvas,'_mutations'):
            self.canvas._mutations.append((op,*arguments))
        else:self.canvas.tk.call(self.canvas._w,op,*arguments)

    def retain(self):
        canvas=self.canvas;pool=getattr(canvas,'_pool',None)
        if pool is None or not getattr(canvas,'_in_frame',False):return
        record=pool.get(self.FRAGMENT)
        if record is None:pool[self.FRAGMENT]=[self.TAG,(),dict(tags=(self.TAG,),state='normal'),{}]
        else:record[2]['state']='normal'
        canvas._used.add(self.FRAGMENT);canvas._order.append(self.FRAGMENT)

    def text(self,key,x,y,text,size=12,color=INK,anchor='nw',bold=False,width=None):
        options=dict(text=tr(str(text)),font=self.fonts[self.family,size,bold],fill=color,anchor=anchor)
        if width is not None:options['width']=width
        self.item(key,'text',(x,y),**options)

    def shell(self,key,box,color=GOLD):
        x,y,r,b=box
        self.item((key,'body'),'polygon',(x,y,r-7,y,r,y+7,r,b,x+7,b,x,b-7),fill=BG,outline='#516464',width=1)
        self.item((key,'edge'),'rectangle',(x,y+8,x+2,b-8),fill=color,outline='')

    def report(self,battle,box):
        """Four relationships in one sheet, with bounded detail pages."""
        canvas=self.canvas;x,y,r,b=box;w=r-x;h=b-y;language=current_language()
        tone={'neutral':INK,'muted':MUTED,'result':GOLD,'loss':RED,'spent':AMBER,'gain':GREEN}
        row=battle['row'];compact=h<=180
        self.text('battle_head',x+37,y+9,report_label('夜间战报',language),15,GOLD,bold=True)
        result=report_label(row.get('result','交战结束'),language)
        self.text('battle_result',r-40,y+12,result,12,GREEN if '撤退' in row.get('result','') else INK,'ne')
        island=report_figure(row.get('island'));day=report_figure(row.get('day'));seconds=report_figure(row.get('seconds'))
        subtitle=f'第{island}岛 · {day}日 · {seconds}秒' if language=='zh' else f'Island {island} · Day {day} · {seconds}s'
        self.text('battle_scope',x+16,y+33,subtitle,12,MUTED)
        first=y+(54 if compact else 64);gap=10 if compact else 14;pad=16
        cell_w=(w-pad*2-gap)/2;cell_h=(b-first-12-gap)/2
        body_h=max(18,cell_h-24);face=self.fonts[self.family,12,False]
        sections=report_sections(row,language)
        canvas._campaign_battle_pages=[]
        for index,section in enumerate(sections):
            sx=x+pad+(index%2)*(cell_w+gap);sy=first+(index//2)*(cell_h+gap);edge=sx+cell_w
            key=section['key'];prefix=('battle_section',key)
            self.text((*prefix,'heading'),sx,sy,section['title'],13,MUTED,bold=True)
            self.item((*prefix,'rule'),'line',(sx,sy+20,edge,sy+20),fill='#425853',width=1)
            lines=[]
            for entry in section['rows']:
                name=tr(entry.label);value=tr(entry.value)
                value_size=24 if entry.strong and key=='outcome' and not compact else 15 if entry.strong else 12
                value_face=self.fonts[self.family,value_size,entry.strong]
                value_w=_measure(canvas,value_face,value);label_w=_measure(canvas,face,name)
                row_height=max(22,value_face.metrics('linespace')+2)
                if label_w+value_w+10<=cell_w:
                    lines.append((entry,((name,0),),row_height,value_size))
                else:
                    # Wrap the complete identity while keeping the figure's right edge.
                    available=max(42,cell_w-value_w-10);parts=[];line=''
                    for char in name:
                        if line and _measure(canvas,face,line+char)>available:parts.append(line);line=''
                        line+=char
                    if line:parts.append(line)
                    lines.append((entry,tuple((part,n*18) for n,part in enumerate(parts)),max(row_height,len(parts)*18+2),value_size))
            pages=[];page=[];used=0
            for entry in lines:
                rh=entry[2]
                if page and used+rh>body_h:pages.append(page);page=[];used=0
                page.append(entry);used+=rh
            if page:pages.append(page)
            count=max(1,len(pages));page_index=int((battle.get('pages') or {}).get(key,0))%count
            if count>1:
                controls=((edge-69,-1),(edge-17,1))
                self.text((*prefix,'page'),edge-29,sy+2,f'{page_index+1}/{count}',12,MUTED,'ne')
                for cx,delta in controls:
                    self.item((*prefix,'arrow',delta),'line',(cx+(3 if delta<0 else -3),sy+5,cx+(0 if delta<0 else 0),sy+9,cx+(3 if delta<0 else -3),sy+13),fill=INK,width=1)
                    hitbox=(cx-11,sy-3,cx+12,sy+20)
                    transform=getattr(self,'_layout_transform',None)
                    if transform is not None:
                        scale,ox,oy=transform;hitbox=tuple(value*scale+(ox if i%2==0 else oy) for i,value in enumerate(hitbox))
                    canvas._campaign_battle_pages.append(dict(bounds=hitbox,section=key,delta=delta,limit=count))
            yy=sy+24
            for number,(entry,parts,rh,value_size) in enumerate(pages[page_index] if pages else ()):
                color=tone.get(entry.tone,INK)
                for line,(text,offset) in enumerate(parts):
                    self.text((*prefix,'row',number,'name',line),sx,yy+offset,text,12,INK)
                self.text((*prefix,'row',number,'value'),edge,yy,entry.value,value_size,color,'ne',bold=entry.strong)
                yy+=rh

    def update(self,battle,blessings,width,height,family,*,map_height=0,blocked=(),top=48,blessings_expanded=True):
        canvas=self.canvas
        pool=getattr(canvas,'_pool',None);retained=pool is not None and getattr(canvas,'_in_frame',False)
        deleted=(self.FRAGMENT not in pool) if retained else self.top_item is not None and not tk.Canvas.type(canvas,self.top_item)
        if self.top_item is not None and deleted:
            self.items.clear();self.styles.clear();self.top_item=None;self.signature=None
        if retained and self.FRAGMENT in pool and pool[self.FRAGMENT][2].get('state')=='hidden':
            for _,style in self.styles.values():style['state']='hidden'
            self.signature=None
        blessings=tuple(blessings[:8])
        battle_signature=(battle.get('row'),battle.get('expanded'),battle.get('token'),battle.get('scope'),
                          tuple(sorted((battle.get('pages') or {}).items()))) if battle else None
        signature=(battle_signature,blessings,blessings_expanded,width,height,family,map_height,tuple(blocked),top,current_language(),getattr(canvas,'_hud_layout_revision',0))
        if signature==self.signature:
            if self.visible:self.retain()
            if not retained and self.top_item is not None and tk.Canvas.find_above(canvas,self.top_item):tk.Canvas.tag_raise(canvas,self.TAG)
            return self.bounds
        self.signature=signature;self.used=set();self.family=family;self.fonts=_fonts(canvas,family)
        self.metrics['paints']+=1;bounds=[];canvas._campaign_battle_hit=None;canvas._campaign_battle_pages=[];canvas._campaign_blessings_hit=None
        bottom=height-map_height-32 if map_height else height-40
        # The clock itself stays above this strip; wallet and warnings are explicit obstacles.
        if blessings and not blessings_expanded:
            w=min(360,width-32);face=self.fonts[family,12,False];lines=[[]];used=0
            for row in blessings:
                name=row.get('name','神像');short=name[:-2] if name.endswith('祝福') else name
                active=row.get('status') in ('已激活','运转中');days=row.get('days')
                state=tr('生效') if active else tr(row.get('status','未识别'))
                if days is not None:state=str(days)+('天' if current_language()=='zh' else 'd')
                color=GREEN if active else RED if row.get('status')=='破裂' else AMBER if row.get('status')=='待献币' else MUTED
                if active and days is not None and days<=1:color=AMBER
                text=tr(short)+' '+state
                item_w=_measure(canvas,face,text)+30
                if used and used+item_w>w-18:lines.append([]);used=0
                lines[-1].append((row,text,color,item_w));used+=item_w
            h=26*len(lines);box=place_box(width,height,w,h,top,bottom,blocked)
            if box:
                layout=getattr(canvas,'_hud_layout',None)
                self._layout_transform=layout.transform('blessings',box,width,height,map_height) if layout else None
                actual=layout.bounds['blessings'] if layout else box
                x,y,r,b=box;bounds.append(actual);canvas._campaign_blessings_hit=actual
                for line,items in enumerate(lines):
                    xx=x+4;yy=y+line*26+12
                    for i,(row,text,color,item_w) in enumerate(items):
                        name=row.get('name','');glyph='hourglass' if '沙漏' in name else 'hammer' if '工匠' in name else 'archer' if '弓手' in name else 'knight' if '骑士' in name else 'farmer' if '农夫' in name else 'pikeman'
                        self.item(('blessing_strip',line,i,'icon'),'image',(xx+7,yy),image=_photo(canvas,glyph,color,14))
                        self.text(('blessing_strip',line,i,'text'),xx+20,yy,text,12,color,'w');xx+=item_w
                self.item('blessing_expand','line',(r-12,y+8,r-8,y+12,r-4,y+8),fill=MUTED,width=1)
        if blessings and blessings_expanded:
            w=min(360,max(270,width*.25),width-32);rows=[];h=32;columns=1
            for row in blessings:
                title=tr(row.get('name','神像'));state=tr(row.get('status','未识别'))
                if row.get('days') is not None:state+=' · '+str(row['days'])+('天' if current_language()=='zh' else 'd')
                wrap=_measure(canvas,self.fonts[family,13,True],title)+_measure(canvas,self.fonts[family,12,False],state)>w-62
                rh=48 if wrap else 32;rows.append((row,title,state,wrap,rh));h+=rh
            if h>bottom-top and len(rows)>1:
                columns=2;w=min(720,width-32)
                h=32+sum(max(row[-1] for row in rows[i:i+2]) for i in range(0,len(rows),2))
            box=place_box(width,height,w,h,top,bottom,blocked)
            if box:
                layout=getattr(canvas,'_hud_layout',None)
                self._layout_transform=layout.transform('blessings',box,width,height,map_height) if layout else None
                actual=layout.bounds['blessings'] if layout else box
                self.shell('blessings',box,color='#8BB8B7');x,y,r,b=box;bounds.append(actual);canvas._campaign_blessings_hit=actual
                self.text('blessing_head',x+14,y+8,'祝福与沙漏',12,MUTED)
                self.item('blessing_collapse','line',(r-20,y+17,r-16,y+13,r-12,y+17),fill=MUTED,width=1)
                yy=y+32
                for i,(row,title,state,wrap,rh) in enumerate(rows):
                    left=x+(i%columns)*w/columns;right=left+w/columns
                    name=row.get('name','');glyph='hourglass' if '沙漏' in name else 'hammer' if '工匠' in name else 'archer' if '弓手' in name else 'knight' if '骑士' in name else 'farmer' if '农夫' in name else 'pikeman'
                    active=row.get('status') in ('已激活','运转中')
                    color=GREEN if active else RED if row.get('status')=='破裂' else AMBER if row.get('status') in ('待献币','待解锁','未激活') else MUTED
                    if row.get('days') is not None and row['days']<=1:color=AMBER if active else color
                    self.item(('blessing',i,'icon'),'image',(left+21,yy+9),image=_photo(canvas,glyph,color,16))
                    self.text(('blessing',i,'name'),left+36,yy+1,title,13,INK,bold=True)
                    self.text(('blessing',i,'state'),left+36 if wrap else right-14,yy+20 if wrap else yy+2,state,12,color,'nw' if wrap else 'ne')
                    if i%columns==columns-1 or i==len(rows)-1:yy+=max(v[-1] for v in rows[i-i%columns:i-i%columns+columns])
        if battle:
            expanded=bool(battle.get('expanded'));row=battle['row'];w=min(width-32,680 if current_language()=='en' else 560) if expanded else 204;h=48
            top_limit=max(84,top);box=None
            widths=tuple(dict.fromkeys((w,min(w,max(378,width*.6))))) if expanded else (w,)
            for candidate in widths:
                for h in ((364,300,238,156) if expanded else (48,)):
                    box=place_box(width,height,candidate,h,top_limit,bottom,(*blocked,*bounds),lower=True)
                    if box:w=candidate;break
                if box:break
            if not box and expanded:
                # Explicitly opened results remain usable on short viewports.
                # This last fallback overlays existing content without resizing it.
                box=place_box(width,height,w,h,32,height-16,(),lower=True)
            if box:
                layout=getattr(canvas,'_hud_layout',None)
                self._layout_transform=layout.transform('battle',box,width,height,map_height) if layout else None
                actual=layout.bounds['battle'] if layout else box
                self.shell('battle',box);x,y,r,b=box;bounds.append(actual)
                # A small folded page belongs to the report, not an enemy warning.
                self.item('report_mark','line',(x+14,y+11,x+24,y+11,x+28,y+15,x+28,y+29,x+14,y+29,x+14,y+11),fill=GOLD,width=1)
                self.item('report_lines','line',(x+18,y+18,x+24,y+18,x+18,y+23,x+24,y+23),fill=GOLD,width=1)
                cy=y+18;dy=3 if expanded else -3
                self.item('battle_toggle','line',(r-24,cy-dy,r-20,cy+dy,r-16,cy-dy),fill=MUTED,width=1)
                if expanded:
                    self.report(battle,box)
                else:
                    self.text('battle_head',x+37,y+9,report_label('夜间战报',current_language()),15,GOLD,bold=True)
                    self.text('battle_hint',x+37,y+28,report_label('展开',current_language()),12,MUTED)
                canvas._campaign_battle_hit=dict(bounds=actual,token=battle['token'],scope=battle['scope'])
        self._layout_transform=None
        for key in self.items.keys()-self.used:
            if self.styles[key][1].get('state')!='hidden':
                self.mutate('itemconfigure',self.items[key],'-state','hidden');self.styles[key][1]['state']='hidden'
        if self.used:self.retain()
        if not retained:
            if hasattr(canvas,'_flush_mutations'):canvas._flush_mutations()
            if self.used and tk.Canvas.find_above(canvas,self.top_item):tk.Canvas.tag_raise(canvas,self.TAG)
        self.bounds=tuple(bounds);canvas._campaign_hud_bounds=self.bounds
        self.visible=bool(bounds)
        self.metrics['max_items']=max(self.metrics['max_items'],len(self.items))
        return self.bounds


def draw_campaign(canvas,battle,blessings,width,height,family,**options):
    painter=getattr(canvas,'_campaign_painter',None)
    if painter is not None and not battle and not blessings and not painter.visible:return ()
    if painter is None:
        if not battle and not blessings:
            canvas._campaign_battle_hit=None;canvas._campaign_battle_pages=[];canvas._campaign_blessings_hit=None;canvas._campaign_hud_bounds=();return ()
        painter=canvas._campaign_painter=CampaignPainter(canvas)
    return painter.update(battle,blessings,width,height,family,**options)
