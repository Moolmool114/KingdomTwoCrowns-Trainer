"""Direct, compact enemy composition in the minimap's existing threat band.

Uses only the original map positions and type snapshot. It creates no sampler,
timer, image, thread or game call; dense labels can merge without moving dots.
"""
from collections import Counter, OrderedDict
import cwmodel as tk
from cwmodel import font as tkfont

from entity_catalog import MAP_STORY_TYPES, enemy_name
from ui_language import current_language, tr

BOSS=frozenset((5,6,8,9,10, MAP_STORY_TYPES['BataBull'][0], MAP_STORY_TYPES['Apesh'][0]))
COLORS={'boss':'#F5C86A','flying':'#83D4F3','stealer':'#D7A3F4','mutated':'#ACE190','ordinary':'#FF8B90'}
GAP=4
_FRAGMENT_TAG='enemy_composition_fragment'
_FRAGMENT_KEY=(_FRAGMENT_TAG,0)


def family(kind):
    if kind in BOSS:return 'boss'
    if kind==4:return 'flying'
    if kind==7:return 'stealer'
    if kind in (11,12):return 'mutated'
    return 'ordinary'


def _priority(kind,count):
    # Keep the common ground/air/heavy threats directly readable in dense views.
    return ({0:0,4:1,5:2,7:3,11:4,12:5}.get(kind,6),-count,kind)


def _token(kind,count,measure):
    label=tr(enemy_name(kind))
    number=str(count)
    return dict(kind=kind,kinds=(kind,)*count,label=label,count=count,number=number,
        family=family(kind),color=COLORS[family(kind)],width=26+measure(label)+measure(number))


def _overflow(hidden,measure):
    count=sum(hidden.values());n=len(hidden)
    label=f'另{n}型' if current_language()=='zh' else f'{n} other types'
    number=str(count)
    return dict(kind=None,kinds=tuple(kind for kind,n in hidden.items() for _ in range(n)),
        label=label,count=count,number=number,family='ordinary',color='#D5B4AE',
        width=26+measure(label)+measure(number),overflow=True)


def _free_segments(left,right,blocked):
    segments=[(float(left),float(right))]
    for a,b in sorted(blocked):
        if b<=a:continue
        next_segments=[]
        for start,end in segments:
            if b<=start or a>=end:next_segments.append((start,end));continue
            if start<a:next_segments.append((start,a))
            if b<end:next_segments.append((b,end))
        segments=next_segments
    return tuple((a,b) for a,b in segments if b-a>=24)


def _place(tokens,anchor,free):
    """Place complete tokens in actual free spans, retaining a relation anchor."""
    free=list(free);placed=[]
    for token in tokens:
        candidates=[];w=token['width']
        for index,(left,right) in enumerate(free):
            if right-left<w:continue
            x=max(left,min(right-w,anchor-w/2))
            candidates.append((abs(x+w/2-anchor),x,index))
        if not candidates:return None
        _,x,index=min(candidates)
        left,right=free.pop(index)
        if x-GAP>left:free.append((left,x-GAP))
        if x+w+GAP<right:free.append((x+w+GAP,right))
        free.sort();placed.append(dict(token,x=x,right=x+w,anchor=anchor))
    return tuple(placed),tuple(free)


def composition_layout(groups,type_groups,left,right,measure,blocked=()):
    """Pure geometry; every type is direct or in an explicit overflow token.

    Adjacent groups are combined only when all their complete type tokens do
    not fit. Original threat diamonds and their aggregate counts are untouched.
    """
    free=_free_segments(left,right,blocked);clusters=[]
    for key,group in sorted(groups.items()):
        kinds=tuple(kind for kind in type_groups.get(key,()) if isinstance(kind,int) and not isinstance(kind,bool))
        if not group or not kinds:continue
        # The existing renderer paints one diamond per 24px group. A leader
        # attaches to that exact diamond, not once to every enemy in the group.
        points=(round(sum(row[0] for row in group)/len(group)),)
        clusters.append(dict(points=points,counter=Counter(kinds),keys=(key,)))
    if not clusters or not free:return dict(tokens=(),groups=(),unplaced=tuple(type_groups))
    # Merge colliding natural-width neighbours in one linear pass before doing
    # actual placement. Hundreds of close red points must not cause hundreds
    # of repeated layout attempts on a HUD repaint.
    merged=[];fixed_widths={}
    def fixed_width(kind):
        if kind not in fixed_widths:fixed_widths[kind]=26+measure(tr(enemy_name(kind)))
        return fixed_widths[kind]
    for cluster in clusters:
        cluster['width']=sum(fixed_width(kind)+measure(str(count))+GAP
            for kind,count in cluster['counter'].items())-GAP
    def extent(cluster):
        center=sum(cluster['points'])/len(cluster['points'])
        return center-cluster['width']/2,center+cluster['width']/2
    for cluster in clusters:
        if merged and extent(merged[-1])[1]+GAP>=extent(cluster)[0]:
            previous=merged.pop()
            counter=previous['counter'].copy();width=previous['width']
            for kind,count in cluster['counter'].items():
                old=counter.get(kind,0);counter[kind]=old+count
                width+=(measure(str(old+count))-measure(str(old))) if old else (GAP+fixed_width(kind)+measure(str(count)))
            cluster=dict(points=previous['points']+cluster['points'],counter=counter,width=width,
                keys=previous['keys']+cluster['keys'])
        merged.append(cluster)
    clusters=merged
    def attempt(values):
        available=free;tokens=[];relations=[]
        for cluster in values:
            anchor=sum(cluster['points'])/len(cluster['points'])
            counter=cluster['counter']
            row_tokens=tuple(_token(kind,count,measure) for kind,count in sorted(counter.items(),key=lambda pair:_priority(*pair)))
            result=_place(row_tokens,anchor,available)
            if result is None:return None
            placed,available=result;tokens.extend(placed)
            relations.append(dict(points=cluster['points'],keys=cluster['keys'],tokens=placed,anchor=anchor))
        return dict(tokens=tuple(tokens),groups=tuple(relations),unplaced=())
    while True:
        result=attempt(clusters)
        if result is not None:return result
        if len(clusters)==1:break
        index=min(range(len(clusters)-1),key=lambda i:
            min(clusters[i+1]['points'])-max(clusters[i]['points']))
        a,b=clusters[index:index+2]
        clusters[index:index+2]=[dict(points=a['points']+b['points'],counter=a['counter']+b['counter'],keys=a['keys']+b['keys'])]
    cluster=clusters[0];counter=cluster['counter'];anchor=sum(cluster['points'])/len(cluster['points'])
    ordered=sorted(counter.items(),key=lambda pair:_priority(*pair))
    # An explicit overflow has the full uncommon roster; frequent threats stay
    # direct instead of requiring a click on an otherwise anonymous red dot.
    for direct_count in range(len(ordered)-1,-1,-1):
        direct=tuple(_token(kind,count,measure) for kind,count in ordered[:direct_count])
        hidden=Counter(dict(ordered[direct_count:]));tail=(_overflow(hidden,measure),) if hidden else ()
        result=_place(direct+tail,anchor,free)
        if result is None:continue
        placed,_=result
        return dict(tokens=placed,groups=(dict(points=cluster['points'],keys=cluster['keys'],tokens=placed,anchor=anchor),),unplaced=())
    return dict(tokens=(),groups=(),unplaced=tuple(counter))


def _measure(canvas,font):
    state=getattr(canvas,'_enemy_composition_font',None)
    if state is None or state[0]!=font:
        state=canvas._enemy_composition_font=(font,tkfont.Font(root=canvas,font=(font,-12)),OrderedDict())
    def width(text):
        cache=state[2]
        value=cache.get(text)
        if value is not None:return value
        value=cache[text]=state[1].measure(text)
        if len(cache)>256:cache.popitem(last=False)
        return value
    return width


def _symbol(canvas,x,y,kind,color):
    tag='map_enemy_composition'
    if kind=='boss':
        canvas.create_polygon(x-4,y+3,x-4,y-3,x-1,y,x,y-4,x+1,y,x+4,y-3,x+4,y+3,
            fill=color,outline='',tags=tag)
    elif kind=='flying':
        canvas.create_line(x-5,y-2,x-2,y+1,x,y-1,x+2,y+1,x+5,y-2,fill=color,width=2,tags=tag)
    elif kind=='mutated':
        canvas.create_line(x-4,y,x+4,y,fill=color,width=2,tags=tag)
        canvas.create_line(x,y-4,x,y+4,fill=color,width=2,tags=tag)
    elif kind=='stealer':
        canvas.create_polygon(x-4,y+3,x,y-4,x+4,y+3,fill=color,outline='',tags=tag)
    else:canvas.create_polygon(x-4,y,x,y-4,x+4,y,x,y+4,fill=color,outline='',tags=tag)


class CompositionPainter:
    """One native retained group; the original HUD still owns its frame order.

    Geometry and style change independently. Stable redraws neither replay all
    shapes through the world/map item pool nor query their styles from Tcl.
    Only currently active nodes carry the owner's tag, so a hidden cached map
    cannot revive unused glyphs when it restores this fragment.
    """
    CACHE_LIMIT=128
    CACHE_BYTE_BUDGET=4*1024*1024

    def __init__(self,canvas):
        self.canvas=canvas;self.items={};self.styles={};self.active=set();self.order=()
        self.layout_cache=OrderedDict();self.layout_weights={};self.cache_bytes=0
        self.bbox_cache={};self.signature=None;self.visible=False
        self.metrics=dict(layouts=0,layout_hits=0,paints=0,created=0,updated=0)

    def _alive(self):
        if self.items and not tk.Canvas.type(self.canvas,next(iter(self.items.values()))):
            self.items.clear();self.styles.clear();self.active.clear();self.order=();self.signature=None
            self.bbox_cache.clear();self.visible=False

    def _retain(self):
        canvas=self.canvas;pool=getattr(canvas,'_pool',None)
        if pool is None:
            if not self.visible:tk.Canvas.itemconfigure(canvas,_FRAGMENT_TAG,state='normal')
            tk.Canvas.tag_raise(canvas,_FRAGMENT_TAG)
        else:
            record=pool.get(_FRAGMENT_KEY)
            if record is None:pool[_FRAGMENT_KEY]=[_FRAGMENT_TAG,(),{'state':'normal','tags':(_FRAGMENT_TAG,)},{}]
            elif record[2].get('state')=='hidden':
                tk.Canvas.itemconfigure(canvas,_FRAGMENT_TAG,state='normal');record[2]['state']='normal'
            canvas._used.add(_FRAGMENT_KEY);canvas._order.append(_FRAGMENT_KEY)
        self.visible=True

    def hide(self):
        if self.visible:tk.Canvas.itemconfigure(self.canvas,_FRAGMENT_TAG,state='hidden')
        record=getattr(self.canvas,'_pool',{}).get(_FRAGMENT_KEY)
        if record is not None:record[2]['state']='hidden'
        self.visible=False

    def blockers(self,left,right,top,bottom):
        canvas=self.canvas;blocked=[];own=set(self.items.values())
        pool=getattr(canvas,'_pool',{});owners=getattr(canvas,'_item_keys',{})
        for item in tk.Canvas.find_overlapping(canvas,left,top,right,bottom):
            if item in own:continue
            record=pool.get(owners.get(item))
            if record is not None:
                options=record[2];tags=options.get('tags',())
                if isinstance(tags,str):tags=canvas.tk.splitlist(tags)
                key=owners[item];kind=key[-2] if len(key)>1 else None
            else:
                options=None;tags=tk.Canvas.gettags(canvas,item);kind=tk.Canvas.type(canvas,item)
            obstacle=(kind=='text' and not any(tag.startswith('map_enemy') for tag in tags)) or any(
                tag in ('map_landmark_icon','map_units') for tag in tags)
            if not obstacle:continue
            # A body label with identical coordinates/style has the same native
            # bbox. Keep collision checks exact when anything actually changes.
            visual=(record[1],tuple((k,options.get(k)) for k in ('text','font','anchor','width','justify','angle','image')),
                current_language()) if options is not None and getattr(canvas,'_in_frame',False) else None
            old=self.bbox_cache.get(item)
            if visual is not None and old and old[0]==visual:box=old[1]
            else:
                box=tk.Canvas.bbox(canvas,item)
                if visual is not None:self.bbox_cache[item]=(visual,box)
            if box:blocked.append((box[0]-3,box[2]+3))
        if len(self.bbox_cache)>512:self.bbox_cache.clear()
        return tuple(sorted(set(blocked)))

    def layout(self,groups,type_groups,left,right,font,blocked):
        from hud_support import snapshot_signature
        # Y and scene are deliberately not part of pure horizontal geometry.
        # Styles and zooms with the same threat positions reuse a complete plan.
        key=snapshot_signature((groups,type_groups,left,right,font,current_language(),blocked))
        plan=self.layout_cache.get(key)
        if plan is None:
            plan=composition_layout(groups,type_groups,left,right,_measure(self.canvas,font),blocked)
            self.metrics['layouts']+=1
            # Account for repeated enemy references, native point tuples and
            # token dictionaries as well as the serialized key. A very large
            # army must not multiply its history by the item-count limit.
            weight=len(key)+128+sum(1024+8*len(t['kinds']) for t in plan['tokens'])+sum(
                512+40*len(g['points'])+8*len(g['keys'])+8*len(g['tokens']) for g in plan['groups'])
            if weight<=self.CACHE_BYTE_BUDGET:
                self.layout_cache[key]=plan;self.layout_weights[key]=weight;self.cache_bytes+=weight
                while len(self.layout_cache)>self.CACHE_LIMIT or self.cache_bytes>self.CACHE_BYTE_BUDGET:
                    oldest,_=self.layout_cache.popitem(last=False);self.cache_bytes-=self.layout_weights.pop(oldest)
        else:self.metrics['layout_hits']+=1;self.layout_cache.move_to_end(key)
        return key,plan

    def _item(self,kind,coords,options):
        index=self.cursors.get(kind,0);self.cursors[kind]=index+1;key=(kind,index)
        coords=tuple(coords);options=dict(options,state='normal',tags=('map_enemy_composition',_FRAGMENT_TAG))
        item=self.items.get(key)
        if item is None:
            item=self.items[key]=tk.Canvas._create(self.canvas,kind,coords,options)
            self.metrics['created']+=1
        else:
            old_coords,old_options=self.styles[key]
            if old_coords!=coords:self.pending.append(('coords',item,*coords));self.metrics['updated']+=1
            changed={k:v for k,v in options.items() if old_options.get(k)!=v}
            if changed:
                self.pending.append(('itemconfigure',item,*tuple(v for k,value in changed.items() for v in ('-'+k,value))))
                # Match the existing language wrapper's source bookkeeping;
                # the label was already translated before layout/measurement.
                if 'text' in changed and hasattr(self.canvas,'_i18n_canvas'):
                    self.canvas._i18n_canvas[item]=changed['text']
                self.metrics['updated']+=1
        self.styles[key]=(coords,options);self.used.add(key);self.new_order.append(item)
        return item

    def create_line(self,*coords,**options):return self._item('line',coords,options)
    def create_polygon(self,*coords,**options):return self._item('polygon',coords,options)
    def create_rectangle(self,*coords,**options):return self._item('rectangle',coords,options)
    def create_text(self,*coords,**options):return self._item('text',coords,options)

    def _apply_pending(self):
        if not self.pending:return
        root=self.canvas._root()
        name='::crownwatch_enemy_apply'
        if not getattr(root,'_enemy_batch_installed',False):
            self.canvas.tk.call('proc',name,'widget operations','foreach op $operations { $widget {*}$op }')
            root._enemy_batch_installed=True
        # Tcl receives nested list arguments from cwmodel's native converter.
        # Names/text/fonts are never interpolated into executable Tcl source.
        self.canvas.tk.call(name,self.canvas._w,tuple(self.pending))
        self.pending=[]

    def paint(self,key,plan,lane,font):
        signature=(key,lane,font);self._alive()
        if signature==self.signature:
            if plan['tokens']:self._retain()
            return
        self._retain();self.cursors={};self.used=set();self.new_order=[];self.pending=[];self.metrics['paints']+=1
        center=lane+16;top=center-9;bottom=center+9
        for group in plan['groups']:
            if not group['tokens']:continue
            center_x=(min(t['x'] for t in group['tokens'])+max(t['right'] for t in group['tokens']))/2
            for px in dict.fromkeys(group['points']):
                self.create_line(px,lane+6,px,lane+8,center_x,lane+8,center_x,top,fill='#6B4C51')
        for token in plan['tokens']:
            x=token['x'];end=token['right'];color=token['color']
            self.create_rectangle(x,top,end,bottom,fill='#1C252B',outline='#4D3E43',width=1)
            _symbol(self,x+7,center,token['family'],color)
            self.create_text(x+15,center,text=token['label'],anchor='w',fill=color,font=(font,-12))
            self.create_text(end-4,center,text=token['number'],anchor='e',fill='#F3E6DA',font=(font,-12,'bold'))
        for item_key in self.active-self.used:
            item=self.items[item_key];self.pending.extend((('itemconfigure',item,'-state','hidden'),('dtag',item,_FRAGMENT_TAG)))
            coords,options=self.styles[item_key];self.styles[item_key]=(coords,dict(options,state='hidden',tags=('map_enemy_composition',)))
        self._apply_pending()
        order=tuple(self.new_order)
        if order!=self.order and tuple(tk.Canvas.find_withtag(self.canvas,_FRAGMENT_TAG))!=order:
            for below,item in zip(order,order[1:]):tk.Canvas.tag_raise(self.canvas,item,below)
        self.order=order;self.active=self.used;self.signature=signature
        if not plan['tokens']:self.hide()


def hide_enemy_composition(canvas):
    painter=getattr(canvas,'_enemy_composition_painter',None)
    if painter is not None:painter.hide()
    canvas._enemy_composition_plan=None


def clear_enemy_composition(canvas):
    """Explicit one-transition map shutdown; world/NPC items are untouched."""
    painter=getattr(canvas,'_enemy_composition_painter',None)
    if painter is None:return
    tk.Canvas.delete(canvas,'map_enemy_composition')
    getattr(canvas,'_pool',{}).pop(_FRAGMENT_KEY,None)
    canvas._enemy_composition_painter=None;canvas._enemy_composition_plan=None
    canvas._map_hitboxes=[hit for hit in getattr(canvas,'_map_hitboxes',())
        if not (len(hit)>4 and len(hit[4])>4 and hit[4][4]=='enemy_info')]


def draw_enemy_composition(canvas,groups,type_groups,left,right,lane,font,scope):
    """Paint in the original threat strip; reuse full layouts and native nodes."""
    painter=getattr(canvas,'_enemy_composition_painter',None)
    if painter is None:painter=canvas._enemy_composition_painter=CompositionPainter(canvas)
    painter._alive();blocked=painter.blockers(left,right,lane+7,lane+25)
    key,plan=painter.layout(groups,type_groups,left,right,font,blocked)
    painter.paint(key,plan,lane,font);canvas._enemy_composition_plan=plan
    for token in plan['tokens']:
        canvas._map_hitboxes.append((token['x'],lane+7,token['right'],lane+25,
            ('enemy',token['kinds'],0,0,'enemy_info'),scope))
    return plan
