"""The approved native copper-edged plaque and its original pixel styling."""
from collections import OrderedDict
import building_card_crew as crew

from building_card_native_art import draw_icon
from hud_layout import pixel_font
from ui_language import current_language, tr


STIPPLE = {25: 'gray25', 50: 'gray50', 75: 'gray75'}


PALETTES = {
    'medieval': ('#30251E', '#A18158', '#F4DFB5'),
    'shogun': ('#30281E', '#AB8B55', '#F2DEAD'),
    'dead_lands': ('#2B232D', '#8B7497', '#EFDBC9'),
    'norse_lands': ('#263031', '#779698', '#EFDEBB'),
    'call_of_olympus': ('#292838', '#9683A8', '#F5DEBD'),
    'pharaoh_lands': ('#342715', '#B08E51', '#F7E1B0'),
}


STATE = {
    'ready': '#A6CB96', 'money': '#EE8E7B', 'tech': '#ACBDD1',
    'hermit': '#D9BBDD', 'time': '#E2BC78', 'region': '#C8BCA4',
    'locked': '#C2B7A8', 'pending': '#B3AFA8',
}


TAGS = {'title':'building_card_title','value':'building_card_value',
        'hermit':'building_card_hermit','work':'building_card_work'}


METER_PALETTES = {
    'sound': ('#496347', '#8DB17A', '#BED59A'),
    'damaged': ('#715334', '#C4A16A', '#E5C894'),
    'critical': ('#743C33', '#CB7865', '#F1A494'),
    'work': ('#755332', '#DAAC68', '#F5D99E'),
}


def _measure(canvas, text, face):
    # The same Canvas bbox handles fallback glyphs and DPI, including bearings.
    item = canvas.create_text(0,-500,text=text,font=face,anchor='nw')
    box = canvas.bbox(item)
    canvas.delete(item)
    return (box[2]-box[0],box[3]-box[1]) if box else (0,0)


def _layout(canvas, content, font, scale, cap, *, inline_durability=False):
    cache = getattr(canvas, '_building_layout_cache', None)
    if cache is None:
        cache = canvas._building_layout_cache = OrderedDict()
    key = (current_language(), font, scale, cap, inline_durability, content)
    known = cache.get(key)
    if known is not None:
        cache.move_to_end(key)
        return known

    pad = round(9*scale)
    gap = round(7*scale)
    face = pixel_font((font,-14),scale)
    headline = pixel_font((font,-15,'bold'),scale)
    art_size = max(14,round(18*scale))
    icon_slot = art_size + max(3,round(4*scale))
    meter_height = max(5,round(6*scale))
    available = cap-pad*2
    lines = []
    measurements = {}

    def measured(label, kind):
        selected = headline if kind == 'title' else face
        token = (label, selected)
        if token not in measurements:
            measurements[token] = _measure(canvas,label,selected)
        return measurements[token]

    def line_width(row):
        return sum(token[3] for token in row) + gap*max(0,len(row)-1)

    def add(row, token):
        if row and line_width(row)+gap+token[3] > available:
            lines.append(tuple(row))
            row.clear()
        row.append(token)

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
            add(row,token)

    title, hp, progress, action, names = content[:5]
    header = []
    meter_values = {}
    durability_after = -1
    put(header,tr(title),'title')
    if hp:
        current, maximum, kind = hp
        ratio = current/maximum
        tone = 'sound' if ratio>.6 else 'damaged' if ratio>.25 else 'critical'
        meter_values['durability'] = ratio,tone
        put(header,tr('完好') if kind=='base' else f'{current}/{maximum}  {int(ratio*100)}%','value','shield')
        if inline_durability:
            add(header, ('','durability',None,min(available,round(51*scale)),meter_height))
        else:
            durability_after = len(lines)
    if header:
        lines.append(tuple(header))

    row = []
    if progress is not None:
        put(row,tr('施工 ')+f'{progress}%','work','work')
        meter_values['progress'] = progress/100,'work'
        add(row, ('','progress',None,min(available,round(63*scale)),meter_height))
    if action:
        level, detail, currency, state = action
        action_parts = [(level,state,'gate' if state in ('tech','locked') else 'up'),
                        (detail,state,currency)]
        if detail and state=='money' and currency in (0,1):
            warning = tr('金币不足' if currency==0 else '宝石不足')
            action_parts.append((warning,'money','shortfall'))
        action_widths = [measured(label,role)[0]+(icon_slot if icon is not None else 0)
                         for label,role,icon in action_parts if label]
        if row and action_widths and line_width(row)+sum(action_widths)+gap*len(action_widths)>available:
            lines.append(tuple(row))
            row.clear()
        for label,role,icon in action_parts:
            put(row,label,role,icon)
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
    width = max((line_width(line) for line in lines),default=0)+pad*2
    width = min(cap,max(round(96*scale),width)) if lines else 0
    cap_padding = round((4 if inline_durability else 5)*scale)
    y = cap_padding
    text = []
    meters = []
    for index,line in enumerate(lines):
        height = max(max(t[4],art_size if t[2] is not None else 0) for t in line)
        x = pad
        for pos,(label,role,icon,length,_) in enumerate(line):
            last = pos == len(line)-1
            if role=='value' and last:
                x=width-pad-length
            if role in meter_values:
                top = y+(height-meter_height)//2
                meters.append((x,top,width-pad if last else x+length,meter_height,*meter_values[role],role))
            else:
                text.append((x,y+height/2,label,role,icon,headline if role=='title' else face))
            x += length+gap
        y += height+round(1*scale)
        if index==durability_after:
            meters.append((pad,y,width-pad,meter_height,*meter_values['durability'],'durability'))
            y += meter_height+round(1*scale)
    result = (width, y+cap_padding, pad, tuple(text), tuple(meters))
    cache[key] = result
    if len(cache)>128:
        cache.popitem(last=False)
    return result


def _cut_edges(left, top, right, bottom, unit):
    step = 3*unit
    return (left+step,top, right-step,top, right-step,top+unit,
        right-unit,top+unit, right-unit,top+step, right,top+step,
        right,bottom-step, right-unit,bottom-step, right-unit,bottom-unit,
        right-step,bottom-unit, right-step,bottom, left+step,bottom,
        left+step,bottom-unit, left+unit,bottom-unit, left+unit,bottom-step,
        left,bottom-step, left,top+step, left+unit,top+step,
        left+unit,top+unit, left+step,top+unit)


def _wood_plate(canvas, box, palette, opacity, scale):
    x,y,right,bottom = box
    surface,frame,light = palette
    unit = max(1,round(scale))
    inset = 2*unit
    trim = 'building_card_trim'
    stipple = STIPPLE.get(opacity,'')
    canvas.create_polygon(*_cut_edges(x+inset,y+inset,right,bottom,unit),
        fill='#171310',outline='',stipple=stipple,tags=trim)
    right -= inset
    bottom -= inset
    canvas.create_polygon(*_cut_edges(x,y,right,bottom,unit),
        fill=surface,outline=frame,width=1,stipple=stipple,tags='building_card')
    # The upper bevel catches light; the lower lip sinks into the terrain.
    canvas.create_line(x+5*unit,y, right-5*unit,y, fill=light,width=unit,tags=trim)
    canvas.create_line(x+5*unit,bottom-unit, right-4*unit,bottom-unit,
        fill='#181413',width=unit,tags=trim)
    if opacity >= 50:
        grain = max(12,round((right-x)*.16))
        canvas.create_line(x+8*unit,y+3*unit, x+grain,y+3*unit,
            x+grain+unit,y+4*unit, x+grain+6*unit,y+4*unit,
            fill=frame,width=1,tags=trim)
        canvas.create_line(right-grain-5*unit,bottom-3*unit, right-7*unit,bottom-3*unit,
            fill='#181413',width=1,tags=trim)
        for pin in (x+4*unit,right-4*unit):
            canvas.create_line(pin,y+8*unit,pin+unit,y+9*unit,fill=frame,width=unit,tags=trim)


def _carved_meter(canvas, x, top, right, thickness, fraction, tone, role):
    tag = ('building_card_meter', 'building_card_'+role+'_track')
    canvas.create_rectangle(x,top,right,top+thickness,fill='#191611',
        outline='#796651',width=1,tags=tag)
    used = min(right-x-2,max(0,round((right-x-2)*fraction)))
    if used > 0:
        shade,fill,light = METER_PALETTES[tone]
        stop = x+1+used
        canvas.create_rectangle(x+1,top+1,stop,top+thickness,fill=shade,outline='',tags=tag)
        canvas.create_rectangle(x+1,top+1,stop,top+thickness-1,fill=fill,outline='',tags=tag)
        canvas.create_line(x+1,top+1,stop,top+1,fill=light,tags=tag)


def _paint(canvas, layout, box, scale, palette, opacity, anchor):
    w,_,_,tokens,meters = layout
    x,y,right,_ = box
    _,frame,title = palette
    if opacity:
        _wood_plate(canvas,box,palette,opacity,scale)
    if abs(anchor-(x+w/2)) > 18*scale:
        # One short pin keeps the displaced card tied to its actual side.
        pin = x+4 if anchor<x+w/2 else right-4
        canvas.create_line(pin,y+4,pin,y+11,fill=frame,width=max(1,round(scale)),tags='building_card_pin')
    durability_tone = next((tone for *_,tone,role in meters if role=='durability'),None)
    value = '#F1A494' if durability_tone=='critical' else '#EEE4CF'
    colors = {'title':title, 'value':value, 'work':'#EAC78D'}
    for offset,center,label,role,icon,face in tokens:
        color = colors.get(role,crew.TONES.get(role,STATE.get(role,title)))
        left,mid = x+offset,y+center
        if icon is not None:
            size = max(14,round(18*scale))
            sprite = 'coin' if icon == 0 else 'gem' if icon == 1 else icon
            if sprite in crew.ICONS:crew.draw_icon(canvas,left,mid,sprite,size)
            else:draw_icon(canvas,left,mid,sprite,size)
            left += size + max(3,round(4*scale))
        canvas.create_text(left,mid,text=label,anchor='w',font=face,fill=color,
                           tags='building_card_garrison' if role in crew.TONES else TAGS.get(role,'building_upgrade'))
    for left,top,end,thickness,fraction,tone,role in meters:
        _carved_meter(canvas,x+left,y+top,x+end,thickness,fraction,tone,role)
