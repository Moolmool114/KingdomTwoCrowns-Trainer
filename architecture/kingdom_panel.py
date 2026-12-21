"""Read-only information in the map's original bottom 54 pixels."""
from functools import lru_cache
import cwmodel as tk
from PIL import Image,ImageDraw
import cwmodel as ImageTk
from kingdom_info import visible_roles,role_label,UNIT_COLORS,EQUIPMENT,BIOMES,CHALLENGES
from map_interaction import label_font
from shop_catalog import SHOP_NAMES,SHOP_COLORS
from ui_language import current_language, tr

LEFT='#E0BD7D';RIGHT='#8CCFD3';MUTED='#A3B8BD';HEIGHT=54
GLYPH_KEYS=('archer','bow','pikeman','pike','knight','armor','squire','ninja','berserker','catapult','camp','farmer','hammer','scythe','bread','barrel','farm','stable')


def number(value):return '—' if value is None else str(value)


def total(values):return None if None in values else sum(values)


def supply_tokens(navigation,information=None):
    stock=(navigation or {}).get('shop_stocks',())
    count=None if navigation is None else sum(max(0,int(n)) for _,n in navigation.get('camp_counts',()))
    result=[('可招募 '+number(count),'#FFF06B')]
    for role in ('bow','hammer','scythe','bread'):
        count=None if navigation is None else total([n for _,key,n in stock if key==role])
        result.append((SHOP_NAMES[role]+' '+number(count),SHOP_COLORS[role]))
    return tuple(result)


def context_caption(data):
    c=(data or {}).get('context',{})
    return ' · '.join(v for v in (BIOMES.get(c.get('biome'),''),CHALLENGES.get(c.get('challenge'),'')) if v)


def side_data(data,side):
    if not data:return (),(),None
    units=data.get('units',{}).get(side,{})
    army=tuple((key,role_label(data,key),number(units.get(key)),UNIT_COLORS[key]) for key in visible_roles(data))
    reserves=[]
    for key,(label,color) in EQUIPMENT.items():
        counts=[r[2] for r in data.get('equipment',()) if r[3]==side and r[1]==key]
        if counts:reserves.append((key,label,number(total(counts)),color))
    cats=[r for r in data.get('catapults',()) if r.get('side')==side]
    cat=None
    if cats:
        cat=dict(state='/'.join(dict.fromkeys(r.get('state','—') for r in cats)),
            incoming=number(total([r.get('incoming_oil') for r in cats])),
            waiting=number(total([r.get('oil') for r in cats])),loaded=number(total([r.get('loaded_oil') for r in cats])))
    return army,tuple(reserves),cat


@lru_cache(maxsize=128)
def glyph_image(key,size,color):
    """Weapon symbols; never replace the map's existing location artwork."""
    image=Image.new('RGBA',(20,20));d=ImageDraw.Draw(image);wood='#AC9873';light='#D5DFD7'
    if key in ('archer','bow'):
        d.arc((3,1,16,18),-80,80,fill=color,width=2);d.line((10,2,10,17),fill=wood)
        d.line((2,10,18,10),fill=light,width=2);d.line((15,7,18,10,15,13),fill=color,width=2)
    elif key in ('pikeman','pike'):
        d.line((9,7,9,19),fill=wood,width=2);d.polygon(((9,0),(5,7),(9,10),(13,7)),fill=color)
    elif key in ('javelin_thrower','javelin'):
        d.line((3,17,14,6),fill=wood,width=3)
        d.polygon(((11,7),(14,2),(18,2),(17,6),(13,9)),fill=color)
        d.line((14,3,17,3),fill=light)
        d.line((4,18,7,15),fill=light)
    elif key in ('knight','armor'):
        d.polygon(((3,3),(10,1),(17,3),(16,12),(10,18),(4,12)),fill=color)
        d.line((10,5,10,14),fill='#263E48',width=2);d.line((6,8,14,8),fill='#263E48',width=2)
    elif key=='squire':
        d.polygon(((14,1),(18,1),(16,6),(8,14),(5,11)),fill=color)
        d.line((3,10,10,17),fill=wood,width=2);d.line((4,15,2,18),fill=light,width=3)
    elif key=='ninja':
        d.polygon(((10,1),(12,7),(18,5),(14,10),(19,13),(12,13),(10,19),(8,13),(2,15),(6,10),(1,7),(8,7)),fill=color)
        d.rectangle((9,9,11,11),fill='#17272E')
    elif key=='berserker':
        d.line((4,18,14,2),fill=wood,width=2);d.line((16,18,6,2),fill=wood,width=2)
        d.polygon(((12,2),(18,3),(17,9),(12,7)),fill=color);d.polygon(((8,2),(2,3),(3,9),(8,7)),fill=color)
    elif key=='catapult':
        d.line((4,16,10,5,16,16),fill=wood,width=2);d.line((3,4,16,13),fill=color,width=2)
        d.rectangle((2,14,17,16),fill=wood);d.ellipse((3,15,7,19),fill=color);d.ellipse((13,15,17,19),fill=color)
    elif key=='camp':
        d.polygon(((1,17),(10,4),(19,17)),fill=color);d.polygon(((7,17),(10,10),(13,17)),fill='#17272E')
    elif key=='scythe':
        d.line((8,6,8,18),fill=wood,width=2);d.arc((3,1,18,12),180,300,fill=color,width=3)
    elif key=='farmer':
        d.ellipse((7,3,13,9),fill=light);d.rectangle((7,10,13,15),fill=color)
        d.line((8,14,7,19),fill=wood,width=2);d.line((12,14,13,19),fill=wood,width=2)
        d.line((4,4,16,4),fill=wood,width=2);d.rectangle((8,1,12,3),fill=wood)
    elif key=='hammer':
        d.line((4,18,13,6),fill=wood,width=3)
        d.polygon(((9,1),(18,6),(15,11),(6,6)),fill=color)
        d.line((9,2,17,6),fill=light,width=1)
    elif key=='bread':
        d.rounded_rectangle((2,7,18,17),radius=4,fill=color)
        for x in (6,10,14):d.line((x,8,x-2,11),fill='#946759',width=2)
    elif key=='barrel':
        d.rectangle((5,4,15,16),fill=wood);d.ellipse((5,2,15,6),fill=color)
        d.line((4,7,16,7),fill=color,width=2);d.line((4,13,16,13),fill=color,width=2)
    elif key=='farm':
        d.line((4,18,9,3),fill=color,width=2);d.line((10,18,15,3),fill=color,width=2)
        for y in (6,10,14):d.line((2,y,17,y),fill=wood,width=1)
    elif key=='stable':
        d.polygon(((2,9),(10,2),(18,9)),fill=wood)
        d.line((4,9,4,18,16,18,16,9),fill=color,width=2)
        d.line((8,17,8,12,12,9,14,12,11,14,11,17),fill=color,width=2)
    if not image.getbbox():d.polygon(((10,2),(18,10),(10,18),(2,10)),fill=color)
    return image.resize((size,size),Image.Resampling.NEAREST)


def panel_layout(canvas,data,navigation,width,compact=False,family='Microsoft YaHei UI',facilities=(),supplies_only=False):
    sides=tuple(side_data(data,s) for s in (-1,1));supplies=supply_tokens(navigation)
    farmers=(data or {}).get('farmers');unassigned=(data or {}).get('unassigned',0)
    other=[]
    for role,(label,color) in EQUIPMENT.items():
        values=[r[2] for r in (data or {}).get('equipment',()) if r[1]==role and r[3] not in (-1,1)]
        if values:other.append((role,number(total(values)),color))
    from facility_hud import summary_tokens
    facility_tokens=summary_tokens(facilities)
    language = current_language()
    key=(width,compact,family,sides,supplies,repr(farmers),unassigned,tuple(other),tuple(t['caption'] for t in facility_tokens),supplies_only,language)
    cached=getattr(canvas,'_kingdom_footer_layout',None)
    if cached and cached['key']==key:return cached
    font_key = (family, language)
    metrics = getattr(canvas, '_kingdom_footer_metrics', None)
    if metrics is None or metrics[0] != font_key:
        fonts = {size: label_font(canvas, family, size) for size in (12, 13, 16)}

        @lru_cache(maxsize=256)
        def measure(caption, size):
            return fonts[size].measure(caption)

        @lru_cache(maxsize=3)
        def line_height(size):
            return fonts[size].metrics('linespace')

        metrics = canvas._kingdom_footer_metrics = (font_key, measure, line_height)
    _, measure, line_height = metrics
    texts=[];icons=[];rules=[];gap=14
    def text(x,y,caption,color=MUTED,size=12,anchor='w',tag='kingdom_information_unit'):
        texts.append((x,y,caption,color,size,anchor,tag));return measure(caption,size)
    def icon(key,x,y,color,size=18):icons.append((key,x,y,size,color))
    def align_right(first_text,first_icon,first_rule,edge):
        spans=[x+measure(caption,size) for x,y,caption,color,size,anchor,tag in texts[first_text:]]
        spans.extend(x+size/2 for key,x,y,size,color in icons[first_icon:])
        if not spans:return
        delta=edge-max(spans)
        texts[first_text:]=[(x+delta,y,s,c,n,a,t) for x,y,s,c,n,a,t in texts[first_text:]]
        icons[first_icon:]=[(k,x+delta,y,n,c) for k,x,y,n,c in icons[first_icon:]]
        rules[first_rule:]=[(a+delta,b,c+delta,d,color) for a,b,c,d,color in rules[first_rule:]]
    stock_width=sum(measure(s,13)+20 for s,_ in supplies)+gap*(len(supplies)-1)
    farm_text='农夫 —' if farmers is None else '农夫 在岗'+number(farmers.get('assigned'))+' / 空闲'+number(farmers.get('unassigned'))
    if farmers and farmers.get('unknown'):farm_text+=' / 待确认'+str(farmers['unknown'])
    unassigned_text='未分防线'+str(unassigned) if unassigned else ''
    other_width=(measure('其他装备',12)+10+sum(24+measure(value,12) for _,value,_ in other)) if other else 0
    base_farm_width=measure(farm_text,12)+24
    supplement_width=(measure(unassigned_text,12)+12 if unassigned else 0)+other_width
    farm_width=base_farm_width+supplement_width
    facility_width=sum(20+measure(t['caption'],12)+16 for t in facility_tokens)
    stacked_center=bool(facility_tokens) or stock_width+12>width*.43
    if stacked_center:
        supplies_width=sum(measure(s,12)+16 for s,_ in supplies)+4*(len(supplies)-1)
        center_width=max(230,supplies_width+12,base_farm_width+12,supplement_width+12)
        if facility_tokens:center_width=max(center_width,facility_width+12,farm_width+12)
    else:center_width=max(230,stock_width+12,farm_width+12)
    side_width=(width-72-center_width)/2
    for index,(army,reserves,cat) in enumerate(sides):
        if supplies_only:continue
        left=18 if index==0 else width-18-side_width;right=left+side_width
        accent=LEFT if index==0 else RIGHT;rules.append((left,1,right,1,accent))
        title='左防线' if index==0 else '右防线'
        narrow=side_width<260
        unit_y=27 if narrow else 14;extra_y=45 if narrow else 39
        title_index=len(texts)
        text(left+7,8 if narrow else 14,title,accent,12 if narrow else 13)
        first_text,first_icon,first_rule=len(texts),len(icons),len(rules)
        x=left+7 if narrow else left+measure(title,13)+21;available=right-x
        image_size=(12 if side_width<150 else 14) if narrow else 18;value_size=12 if narrow else 16
        def army_width(names):
            return sum(image_size+4+(measure(label,12)+4 if names else 0)+measure(value,value_size)+6 for _,label,value,_ in army)-6
        names=not narrow and army_width(True)<=available;cells=army_width(names)
        spacing=max(4,min(14,(available-cells)/max(1,len(army))))
        for role,label,value,color in army:
            icon(role,x+image_size/2,unit_y,color,image_size);x+=image_size+4
            if names:x+=text(x,unit_y,label,MUTED)+4
            x+=text(x,unit_y,value,color,value_size)+spacing
        if not army:text(x,unit_y,'读取中',MUTED)
        if index==1:
            align_right(first_text,first_icon,first_rule,right-7 if narrow else right-measure(title,13)-21)
            tx,ty,caption,color,size,anchor,tag=texts[title_index]
            texts[title_index]=(right-7,ty,caption,color,size,'e',tag)
        # Matching weapon silhouettes connect spare tools to their unit type.
        x=left+7
        first_text,first_icon,first_rule=len(texts),len(icons),len(rules)
        if reserves:
            if not narrow:x+=text(x,extra_y,'备用',MUTED)+8
            for role,label,value,color in reserves:
                icon(role,x+7,extra_y,color,14);x+=18
                x+=text(x,extra_y,value,color,12 if narrow else 13)+6
        if cat:
            if reserves:x+=6
            icon('catapult',x+7,extra_y,'#DDC995',14 if narrow else 18);x+=18 if narrow else 23
            x+=text(x,extra_y,cat['state'],'#DDC995')+(4 if narrow else 10)
            if not narrow:icon('barrel',x+6,extra_y,'#F5C86A',12);x+=17
            flow=(('在途',cat['incoming']),('待装',cat['waiting']),('已装',cat['loaded']))
            short=narrow or x+sum(measure(label+value,12) for label,value in flow)+24>right
            for n,(label,value) in enumerate(flow):
                caption=value if narrow else ({'在途':'途','待装':'待','已装':'装'}[label] if short else label)+value
                x+=text(x,extra_y,caption,'#F5C86A')
                if n<2:
                    rules.extend(((x+3,extra_y,x+7,extra_y,'#758D91'),(x+5,extra_y-2,x+7,extra_y,'#758D91'),(x+5,extra_y+2,x+7,extra_y,'#758D91')));x+=10 if narrow else 15
        if index==1:align_right(first_text,first_icon,first_rule,right-7)
    # Original colored stocks appear once, between the two fronts.
    center_text,center_icon=len(texts),len(icons)
    mid_left=(width-center_width)/2
    def stock_row(tokens,keys,x,y,spacing=14,size=13,image_size=14):
        for role,(caption,color) in zip(keys,tokens):
            icon(role,x+image_size/2,y,color,image_size);x+=image_size+6 if size==13 else image_size+4
            x+=text(x,y,caption,color,size,tag='map_stock_totals')+spacing
        return x
    if stacked_center:
        stock_row(supplies,('camp','bow','hammer','scythe','bread'),width/2-supplies_width/2,9,4,12,12)
        x=width/2-(farm_width if facility_tokens else base_farm_width)/2
        if not supplies_only:
            icon('farmer',x+8,27,'#B8DFAB',14);x+=24+text(x+24,27,farm_text,'#B8DFAB')
        if not facility_tokens:x=width/2-supplement_width/2
        other_y=27 if facility_tokens else 45
    else:
        stock_row(supplies,('camp','bow','hammer','scythe','bread'),width/2-stock_width/2,14)
        x=width/2-farm_width/2
        icon('farmer',x+8,39,'#B8DFAB',16);x+=24+text(x+24,39,farm_text,'#B8DFAB')
        other_y=39
    if unassigned:x+=text(x,other_y,unassigned_text,MUTED)+12
    if other:
        x+=10+text(x+10,other_y,'其他装备',MUTED)
        for role,value,color in other:
            icon(role,x+9,other_y,color,14);x+=20
            x+=text(x,other_y,value,color)+4
    facility_text,facility_icon=len(texts),len(icons)
    if facility_tokens:
        x=width/2-facility_width/2;y=27 if supplies_only else 45
        for token in facility_tokens:
            icon(token['icon'],x+7,y,token['value_color'],14);x+=20
            x+=text(x,y,token['label'],token['label_color'],tag='kingdom_facility_label')+5
            x+=text(x,y,str(token['count']) if token['count'] is not None else '?',token['value_color'],tag='kingdom_facility_count')+2
            x+=text(x,y,'/'+(str(token['capacity']) if token['capacity'] is not None else '?'),token['capacity_color'],tag='kingdom_facility_capacity')
            if token['suffix']:x+=5+text(x+5,y,token['suffix'],token['capacity_color'],tag='kingdom_facility_label')
            x+=16
    rules.append((mid_left+8,1,mid_left+center_width-8,1,'#586D68'))
    plates=[]
    for kind,labels,pictures in (
            ('management',texts[center_text:facility_text],icons[center_icon:facility_icon]),
            ('facilities',texts[facility_text:],icons[facility_icon:])):
        rows={}
        for x,y,caption,_,size,_,_ in labels:
            rows.setdefault(y,[]).append((x,x+measure(tr(caption),size),line_height(size)))
        for _,x,y,size,_ in pictures:
            rows.setdefault(y,[]).append((x-size/2,x+size/2,size))
        for y,spans in rows.items():
            half=max(span[2] for span in spans)/2+1
            left=max(6,min(span[0] for span in spans)-4)
            right=min(width-6,max(span[1] for span in spans)+4)
            plates.append((kind,left,max(0,y-half),right,min(HEIGHT,y+half)))
    plan=dict(key=key,height=HEIGHT,texts=tuple(texts),icons=tuple(icons),rules=tuple(rules),
        sides=((18,18+side_width),(width-18-side_width,width-18)),center=(mid_left,mid_left+center_width),family=family,size=12,compact=compact,
        plates=tuple(plates))
    canvas._kingdom_footer_layout=plan;return plan


_FRAGMENT_TAG='kingdom_information_fragment'
_FRAGMENT_KEY=(_FRAGMENT_TAG,0)


def hide_panel(canvas):
    fragment=getattr(canvas,'_kingdom_footer_fragment',None)
    if fragment and fragment.get('visible'):
        tk.Canvas.itemconfigure(canvas,_FRAGMENT_TAG,state='hidden')
        fragment['visible']=False
        pool=getattr(canvas,'_pool',None)
        if pool is not None and _FRAGMENT_KEY in pool:pool[_FRAGMENT_KEY][2]['state']='hidden'


def _retain_fragment(canvas,fragment):
    """One retained group; the existing HUD owns visibility and layer order."""
    pool=getattr(canvas,'_pool',None)
    if pool is None:
        if not fragment['visible']:tk.Canvas.itemconfigure(canvas,_FRAGMENT_TAG,state='normal')
    else:
        record=pool.get(_FRAGMENT_KEY)
        if record is None:
            pool[_FRAGMENT_KEY]=[_FRAGMENT_TAG,(),{'tags':(_FRAGMENT_TAG,),'state':'normal'},{}]
        elif record[2].get('state')=='hidden':
            tk.Canvas.itemconfigure(canvas,_FRAGMENT_TAG,state='normal');record[2]['state']='normal'
        canvas._used.add(_FRAGMENT_KEY);canvas._order.append(_FRAGMENT_KEY)
    fragment['visible']=True


def draw_panel(canvas,plan,top,width,background=True,*,management_text_background=True,facility_text_background=True):
    fragment_key=(plan['key'],top,width,background,management_text_background,facility_text_background)
    fragment=getattr(canvas,'_kingdom_footer_fragment',None)
    if fragment and fragment['key']==fragment_key and canvas.find_withtag(_FRAGMENT_TAG):
        _retain_fragment(canvas,fragment)
        canvas._information_panel_bounds=(6,top,width-6,top+HEIGHT)
        return
    # Rebuild only on a data/settings/geometry change. The static namespace
    # does not consume the map/world item cursors or change their pool records.
    tk.Canvas.delete(canvas,_FRAGMENT_TAG)
    def emit(kind,coords,**options):
        tags=options.get('tags',())
        options['tags']=(tags,) if isinstance(tags,str) else tuple(tags)
        options['tags']+=(_FRAGMENT_TAG,)
        return tk.Canvas._create(canvas,kind,coords,options)
    if background:
        a,b=plan['sides'];c=plan['center']
        for x0,x1,color in ((a[0]-6,a[1]+6,'#1D2C2C'),(b[0]-6,b[1]+6,'#1B2C33'),(c[0]-4,c[1]+4,'#17272E')):
            emit('rectangle',(x0,top,x1,top+HEIGHT-6),fill=color,outline='',tags='kingdom_information_background')
    for kind,x0,y0,x1,y1 in plan['plates']:
        enabled=management_text_background if kind=='management' else facility_text_background
        if enabled and x1>x0:
            emit('rectangle',(x0,top+y0,x1,top+y1),fill='#111B22',outline='',
                 tags='kingdom_footer_'+kind+'_background')
    for x0,y0,x1,y1,color in plan['rules']:
        emit('line',(x0,top+y0,x1,top+y1),fill=color,width=1,tags='kingdom_information_relation')
    photos=getattr(canvas,'_kingdom_footer_photos',None)
    if photos is None:photos=canvas._kingdom_footer_photos={}
    for key,x,y,size,color in plan['icons']:
        token=(key,size,color)
        if token not in photos:photos[token]=ImageTk.PhotoImage(glyph_image(*token),master=canvas)
        emit('image',(x,top+y),image=photos[token],tags=('kingdom_information','kingdom_information_icon'))
    for x,y,caption,color,size,anchor,tag in plan['texts']:
        emit('text',(x,top+y),text=caption,fill=color,font=(plan['family'],-size),anchor=anchor,tags=('kingdom_information',tag))
    fragment=canvas._kingdom_footer_fragment={'key':fragment_key,'visible':True}
    _retain_fragment(canvas,fragment)
    canvas._information_panel_bounds=(6,top,width-6,top+HEIGHT)
