"""Compact, camera-projected building cards for the terrain band."""
from collections import OrderedDict
from dataclasses import dataclass
import building_card_crew as crew
import math

from building_card_art import draw_icon
from building_card_styles import CardAppearance, appearance_from
from hud_layout import pixel_font
from payment_hud import overlaps
from ui_language import current_language, tr
from upgrade_hud import upgrade_text


CARD_FIELDS = (
    ('title', '名称与等级'), ('durability', '耐久'), ('work', '卡内进度'),
    ('upgrade', '下级目标'), ('cost', '费用与限制'), ('hermit', '隐士改造'), ('garrison', '城墙驻军'),
)
FIELD_KEYS=frozenset(key for key,_ in CARD_FIELDS)
OPACITY_STEPS = (0, 25, 50, 75, 100)
STIPPLE = {25: 'gray25', 50: 'gray50', 75: 'gray75'}

# Surface, frame, and heading. Semantic state colors stay consistent.
PALETTES = {
    'medieval': ('#221C17', '#927752', '#F1D8AB'),
    'shogun': ('#211F17', '#95824C', '#F0D996'),
    'dead_lands': ('#221D28', '#806E92', '#E9C9B6'),
    'norse_lands': ('#1C2628', '#678D8B', '#E6D8B0'),
    'call_of_olympus': ('#222331', '#8A7EAA', '#F3D7A5'),
    'pharaoh_lands': ('#282118', '#A4864F', '#F5DEAF'),
}
STATE = {
    'ready': '#A6CB96', 'money': '#EE8E7B', 'tech': '#ACBDD1',
    'hermit': '#D9BBDD', 'time': '#E2BC78', 'region': '#C8BCA4',
    'locked': '#C2B7A8', 'pending': '#B3AFA8',
}
TAGS = {'title':'building_card_title','value':'building_card_value',
        'hermit':'building_card_hermit','work':'building_card_work'}
FARM_TITLES = frozenset(('农庄', '农田', '农舍建设点', '雅典娜任务农舍'))


@dataclass(frozen=True, slots=True)
class CardOptions:
    opacity: int = 100
    hide_on_interact: bool = False
    fields: frozenset = FIELD_KEYS-{'garrison'}
    appearance: CardAppearance = CardAppearance()

    def preference(self):
        result=dict(opacity=self.opacity,hide_on_interact=self.hide_on_interact,
                    fields=[key for key,_ in CARD_FIELDS if key in self.fields])
        if self.appearance!=CardAppearance():
            result.update(self.appearance.preference())
        return result


DEFAULT_CARD_OPTIONS = CardOptions()


def card_options(value):
    if not isinstance(value, dict):
        return DEFAULT_CARD_OPTIONS
    opacity = value.get('opacity')
    fields = value.get('fields')
    return CardOptions(
        opacity if type(opacity) is int and opacity in OPACITY_STEPS else 100,
        value.get('hide_on_interact') is True,
        FIELD_KEYS.intersection(x for x in fields if isinstance(x,str))
        if isinstance(fields, list) else DEFAULT_CARD_OPTIONS.fields,
        appearance_from(value),
    )


def terrain_band(status, height, bottom):
    ridge = status.get('_terrain_band')
    if not ridge:
        ground = status.get('ground_fraction', .562)
        ridge = (ground, ground + (.144 if status.get('_split_hud') else .072))
    ground = round(ridge[1]*height)
    depth = round((ridge[1]-ridge[0])*height)
    top = max(4, ground-depth+4)
    base = min(bottom, ground-4)
    return top, base


def _content(card, fields):
    wall = card.get('durability') if 'durability' in fields else None
    work = card.get('work') if 'work' in fields else None
    source = card.get('durability') or card.get('work') or card['anchor']
    title = source.get('name') or source.get('_title') or ''
    title = title if 'title' in fields else ''
    hp = (max(0,wall['hp']),max(1,wall['max_hp'],wall['hp']),wall['type']) if wall else None
    progress = work['percent'] if work else None
    upgrade = card.get('upgrade')
    action = ()
    if upgrade and fields.intersection(('upgrade','cost')):
        level, detail, price = upgrade_text(upgrade)
        action = (level if 'upgrade' in fields else '', detail if 'cost' in fields else '',
                  upgrade['currency'] if price else None, upgrade['state'])
    names = card['hermit']['names'] if 'hermit' in fields and 'hermit' in card else ()
    content=(title, hp, progress, action, names)
    return content+(crew.values(card['garrison']),) if 'garrison' in fields and 'garrison' in card else content


def _measure(canvas, text, face):
    # The same Canvas bbox handles fallback glyphs and DPI, including bearings.
    item = canvas.create_text(0,-500,text=text,font=face,anchor='nw')
    box = canvas.bbox(item)
    canvas.delete(item)
    return (box[2]-box[0],box[3]-box[1]) if box else (0,0)


def _layout(canvas, content, font, scale, cap):
    cache = getattr(canvas, '_building_layout_cache', None)
    if cache is None:
        cache = canvas._building_layout_cache = OrderedDict()
    key = (current_language(), font, scale, cap, content)
    known = cache.get(key)
    if known is not None:
        cache.move_to_end(key)
        return known

    pad = round(8*scale)
    gap = round(10*scale)
    face = pixel_font((font,-14),scale)
    headline = pixel_font((font,-14,'bold'),scale)
    art_size = max(14,round(17*scale))
    icon_slot = art_size + max(3,round(4*scale))
    available = cap-pad*2
    lines = []
    measurements = {}

    def measured(label, kind):
        selected = headline if kind == 'title' else face
        token = (label, selected)
        if token not in measurements:
            measurements[token] = _measure(canvas,label,selected)
        return measurements[token]

    def put(row, label, role, icon=None):
        if not label:
            return
        inset = icon_slot if icon is not None else 0
        if measured(label,role)[0]+inset <= available:
            pieces = (label,)
        else:
            pieces = []
            piece = ''
            for character in label:
                if piece and measured(piece+character,role)[0]+inset > available:
                    pieces.append(piece.rstrip())
                    piece = character.lstrip()
                else:
                    piece += character
            if piece:
                pieces.append(piece)
        for index, piece in enumerate(pieces):
            width,height = measured(piece,role)
            token = (piece,role,icon if index==0 else None,width+(inset if index==0 else 0),height)
            if row and sum(t[3] for t in row)+gap*len(row)+token[3] > available:
                lines.append(tuple(row))
                row.clear()
            row.append(token)

    title, hp, progress, action, names = content[:5]
    header = []
    meter = None
    put(header,tr(title),'title')
    if hp:
        current, maximum, kind = hp
        ratio = current/maximum
        put(header,tr('完好') if kind=='base' else f'{current}/{maximum}  {int(ratio*100)}%','value')
        meter = (ratio, '#91C083' if ratio>.6 else '#CFAB6C' if ratio>.25 else '#DC8D77')
    if header:
        lines.append(tuple(header))
    meter_after = len(lines)-1 if meter else -1

    row = []
    if progress is not None:
        put(row,tr('施工 ')+f'{progress}%','work','work')
    if action:
        level, detail, currency, state = action
        put(row,level,state,'gate' if state in ('tech','locked') else 'up')
        price = ('× '+detail) if detail and state=='money' and currency is not None else detail
        put(row,price,state,currency)
    if names:
        labels = [tr(name) for name in names]
        label = ' / '.join(labels)
        if measured(label,'hermit')[0]+icon_slot <= available:
            put(row,label,'hermit','hermit')
        else:
            for label in labels:
                put(row,label,'hermit','hermit')
    if row:
        lines.append(tuple(row))
    if len(content)>5:
        row=[]
        put(row,tr('驻军'),'crew_heading')
        for role,value in content[5]:put(row,value,role,role)
        if row:lines.append(tuple(row))
    width = max((sum(t[3] for t in line)+gap*(len(line)-1) for line in lines),default=0)+pad*2
    width = max(round(96*scale), width) if lines else 0
    y = round(4*scale)
    text = []
    meter_rect = None
    for index,line in enumerate(lines):
        height = max(max(t[4],art_size if t[2] is not None else 0) for t in line)
        x = pad
        for label,role,icon,length,_ in line:
            if role=='value':
                x=width-pad-length
            text.append((x,y+height/2,label,role,icon,headline if role=='title' else face))
            x += length+gap
        y += height+round(1*scale)
        if index==meter_after:
            meter_rect = (y,meter)
            y += max(5,round(6*scale))
    result = (width, y+round(3*scale), pad, tuple(text), meter_rect)
    cache[key] = result
    if len(cache)>128:
        cache.popitem(last=False)
    return result


def ridge_margin(pixels, span):
    return min(512, pixels//3)*span/max(1,pixels)


def _position(x, width, height, band, viewport, occupied, *, spill=False):
    top, base = band
    if height > base-top or width > viewport-12:
        return None
    target = x-width/2
    max_shift = min(max(120,width*1.25),viewport*.23)
    rows = {top,base-height}
    if spill:
        for _,y1,_,y2 in occupied:
            rows.update((y1-height-4,y2+4))
    best = None
    for y in sorted(rows):
        if not top <= y <= base-height:
            continue
        near = tuple(box for box in occupied if y < box[3]+3 and y+height > box[1]-3)
        candidates = [target]
        for left,_,right,_ in near:
            candidates.extend((left-width-4,right+4))
        for left in candidates:
            shift = abs(left-target)
            if shift > max_shift:
                continue
            probe = left,y,left+width,y+height
            if (best is None or (shift,y) < best[0]) and all(not overlaps(probe,box,3) for box in near):
                best = (shift,y),probe
                if not shift:
                    return probe
    return best[1] if best else None


def _nearby_groups(prepared):
    """Lay out the middle of each congested set before its two sides."""
    group, edge = [], -math.inf
    for item in prepared:
        x, _, layout = item
        half = layout[0]/2
        if x-half > edge and group:
            yield from _center_first(group)
            group = []
            edge = -math.inf
        edge = max(edge,x+half+4)
        group.append(item)
    if group:
        yield from _center_first(group)


def _center_first(group):
    middle = (len(group)-1)/2
    return (group[i] for i in sorted(range(len(group)),key=lambda i:abs(i-middle)))


def _paint(canvas, layout, box, scale, palette, opacity, anchor):
    w,h,pad,tokens,meter = layout
    x,y,right,bottom = box
    surface,frame,title = palette
    if opacity:
        canvas.create_polygon(x+3,y,right-3,y,right,y+3,right,bottom-3,
            right-3,bottom,x+3,bottom,x,bottom-3,x,y+3,
            fill=surface,outline=frame,width=1,stipple=STIPPLE.get(opacity,''),
            tags='building_card')
    if abs(anchor-(x+w/2)) > 18*scale:
        # One short pin keeps the displaced card tied to its actual side.
        pin = x+4 if anchor<x+w/2 else right-4
        canvas.create_line(pin,y+4,pin,y+11,fill=frame,width=max(1,round(scale)),tags='building_card_pin')
    for offset,center,label,role,icon,face in tokens:
        color = title if role=='title' else '#EEE4CF' if role=='value' else '#E3BA79' if role=='work' else crew.TONES.get(role,STATE.get(role,title))
        left,mid = x+offset,y+center
        if icon is not None:
            size = max(14,round(17*scale))
            sprite = 'coin' if icon == 0 else 'gem' if icon == 1 else icon
            if sprite in crew.ICONS:crew.draw_icon(canvas,left,mid,sprite,size)
            else:draw_icon(canvas,left,mid,sprite,size)
            left += size + max(3,round(4*scale))
        canvas.create_text(left,mid,text=label,anchor='w',font=face,fill=color,
                           tags='building_card_garrison' if role in crew.TONES else TAGS.get(role,'building_upgrade'))
    if meter:
        offset,(ratio,tint) = meter
        start,end = x+pad,right-pad
        height = max(4,round(4*scale))
        top = y+offset
        canvas.create_rectangle(start,top,end,top+height,fill='#3D332A',
                                outline='#7C6749',tags='building_card_meter')
        fill = (end-start-2)*ratio
        if fill >= 1:
            canvas.create_rectangle(start+1,top+1,start+1+fill,top+height-1,
                                    fill=tint,outline='',tags='building_card_meter')
            canvas.create_line(start+1,top+1,start+1+fill,top+1,fill='#D7D9B6',
                               tags='building_card_meter')


def _obstacles(status, cards, band, width):
    left,span = status['cam_min_x'],status['cam_w']
    px = width/span
    points = {card['anchor']['_ridge_x'] for card in cards if '_ridge_x' in card['anchor']}
    navigation = status.get('navigation') or {}
    points.update(target[2] for target in navigation.get('_targets',()) if target[1] in FARM_TITLES
                  and left-.5<=target[2]<=left+span+.5)
    # Existing farmland positions are collected in the same bounded hint pass.
    points.update(x for x in status.get('ridge_farms',()) if left-.5<=x<=left+span+.5)
    return [((x-left-.42)*px,band[0],(x-left+.42)*px,band[1]) for x in sorted(points)]


def draw_ridge_cards(canvas, status, cards, width, height, bottom, font, scale, theme, options,
                     *, fallback_top=None, occupied_boxes=()):
    """Return actual replacements and occupied rectangles for the old HUD."""
    if not cards or status.get('cam_w',0)<=0:
        return set(), ()
    band = terrain_band(status,height,bottom)
    if band[1]-band[0] < 19 and fallback_top is None:
        return set(), ()
    canvas._hud_card_transform = None
    # Keep the text at 12 px or larger when the cropped co-op camera is tight.
    scale = max(.875,min(scale,math.floor((band[1]-band[0])/40*8)/8))
    cap = min(width-12,round(304*scale))
    wide = min(width-12,round(460*scale))
    occupied = _obstacles(status,cards,band,width)
    occupied.extend(occupied_boxes)
    appearance = options.appearance
    skin = appearance.skin
    if skin.shape == 'slim':
        cap = min(width-12,round(380*scale))
    navigation = status.get('navigation') or {}
    clock = navigation.get('clock') or {}
    moon = clock.get('blood_moon') or {}
    material = appearance.campaign_material(theme,moon.get('text')=='血月中')
    if skin.family == 'native':
        from building_card_native import PALETTES as native_palettes, _layout as native_layout, _paint as native_paint
        palette = native_palettes[material]
    else:
        palette = PALETTES.get(material,PALETTES['medieval'])
    if skin.family not in ('classic','native'):
        from building_card_themes import layout_card, paint_card
    player = status.get('player')
    if player is None and status.get('views'):
        player = status['views'][0]['player']
    hidden = tuple((obj,go) for index,obj,go in status.get('building_occlusion',())
                   if options.hide_on_interact and (player is None or player==index))
    painted,boxes = set(),[]
    if not options.fields or cap < 84:
        return painted,boxes
    prepared = []

    def measure(content, factor, limit, compact=False):
        if skin.family == 'classic':
            return _layout(canvas,content,font,factor,limit)
        if skin.family == 'native':
            return native_layout(canvas,content,font,factor,limit,inline_durability=compact)
        return layout_card(content,factor,limit,skin,appearance,compact)

    for card in sorted(cards,key=lambda entry:entry['anchor']['x']):
        lead = card['anchor']
        x = width*(lead['x']-status['cam_min_x'])/status['cam_w']
        limit = getattr(canvas, 'limit_world_anchor', None)
        margin=min(512,width//3)
        if not (limit(x,width,margin) if limit else -margin<=x<width+margin):
            continue
        if hidden and any(row.get('uid')==obj or
                          (go and row.get('_building') and row['_building'][0]==go)
                          for obj,go in hidden for key,row in card.items() if key!='anchor'):
            continue
        content = _content(card,options.fields)
        if not any(content) and content[2] is None:
            continue
        layout = measure(content,scale,cap)
        if layout[1]>band[1]-band[0] and skin.family!='classic':
            compact = measure(content,scale,cap,True)
            if compact[0] and compact[1]<layout[1]:
                layout = compact
        if layout[1]>band[1]-band[0] and wide>cap:
            layout = measure(content,scale,wide)
            if layout[1]>band[1]-band[0] and skin.family!='classic':
                compact = measure(content,scale,wide,True)
                if compact[0] and compact[1]<layout[1]:
                    layout = compact
        if layout[0]:
            prepared.append((x,card,layout))

    def paint(layout, box, paint_scale, anchor, card):
        if skin.family == 'classic':
            _paint(canvas,layout,box,paint_scale,palette,options.opacity,anchor)
        elif skin.family == 'native':
            native_paint(canvas,layout,box,paint_scale,palette,options.opacity,anchor)
        else:
            lead = card['anchor']
            identity = (lead.get('uid'),lead['x'],lead.get('name'),lead.get('_title'))
            paint_card(canvas,layout,box,skin,material,options.opacity,anchor,identity)
        boxes.append(box)
        occupied.append(box)

    unplaced = []
    for x,card,layout in _nearby_groups(prepared):
        box = _position(x,*layout[:2],band,width,occupied)
        paint_scale = scale
        if box is None and scale>.875:
            # Compact only when needed. Keep real glyphs and the whole label.
            paint_scale = .875
            compact = measure(_content(card,options.fields),paint_scale,min(width-12,round(304*paint_scale)),skin.family!='classic')
            box = _position(x,*compact[:2],band,width,occupied) if compact[0] else None
            if box is not None:
                layout = compact
        if box is None:
            unplaced.append((x,card))
            continue
        paint(layout,box,paint_scale,x,card)
        painted.update(id(card[key]) for key in ('durability','work') if key in options.fields and key in card)

    if fallback_top is not None:
        # Leave durability and work with their own existing meters. Keep the
        # enabled title/action fields together whenever the terrain is too short.
        fields = options.fields - {'durability','work'}
        nearby = max(fallback_top,band[0]-116),min(bottom,band[1]+63)
        for x,card in unplaced:
            content = _content(card,fields)
            if not any(content):
                continue
            compact = measure(content,.875,min(width-12,389),skin.family!='classic')
            if not compact[0]:
                continue
            box = _position(x,*compact[:2],nearby,width,occupied,spill=True)
            if box is None and nearby != (fallback_top,bottom):
                box = _position(x,*compact[:2],(fallback_top,bottom),width,occupied,spill=True)
            if box is not None:
                paint(compact,box,.875,x,card)
    return painted,boxes
