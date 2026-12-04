"""Native canvas art for the isolated building card review."""
import math
import tkinter.font as tkfont

from building_card_art import draw_icon as icon
from building_card_hud import PALETTES, STATE, STIPPLE, _content, _layout, _paint
from pixel_map_art import landmark_sprite
from PIL import ImageTk


FONT = 'Microsoft YaHei UI'
MONO = 'Cascadia Mono'
def sample_cards():
    return (
        {'anchor': {'x': 40, 'name': '左侧防线'},
         'durability': {'name': '左侧防线 #3 · Lv.4', 'type': 'wall', 'hp': 390, 'max_hp': 450},
         'upgrade': {'title': '城墙', 'next': 'Lv.5', 'amount': 12, 'currency': 'coin', 'state': 'ready'},
         'hermit': {'names': ('号角隐士',)}},
        {'anchor': {'x': 50, 'name': '箭塔 · Lv.5'},
         'upgrade': {'title': '箭塔', 'next': 'Lv.6', 'amount': 18, 'currency': 'coin', 'state': 'money'},
         'hermit': {'names': ('弩炮隐士', '面包／酿造隐士', '军队招募隐士')}},
        {'anchor': {'x': 60, 'name': '农庄 · Lv.1'},
         'work': {'percent': 67, 'name': '农庄 · Lv.1'}},
    )


def _content_for_review(card, fields):
    # The archived painter formats the same fields. Use fixed examples for prices.
    upgrade = card.get('upgrade')
    title, hp, progress, _, names = _content({k:v for k,v in card.items() if k!='upgrade'}, fields)
    action = ()
    if upgrade and fields.intersection(('upgrade', 'cost')):
        action = (upgrade['next'] if 'upgrade' in fields else '',
                  str(upgrade['amount']) if 'cost' in fields else '',
                  upgrade['currency'], upgrade['state'])
    return title, hp, progress, action, names


def _faces(canvas):
    fonts = getattr(canvas, '_card_fonts', None)
    if fonts is None:
        fonts = {
            'head': tkfont.Font(root=canvas, family=FONT, size=-17, weight='bold'),
            'body': tkfont.Font(root=canvas, family=FONT, size=-16),
            'small': tkfont.Font(root=canvas, family=FONT, size=-15),
            'number': tkfont.Font(root=canvas, family=MONO, size=-15, weight='bold'),
        }
        canvas._card_fonts = fonts
    return fonts


def _wrap_tokens(font, tokens, width):
    lines = []
    line = ''
    for token in tokens:
        joined = f'{line} · {token}' if line else token
        if font.measure(joined) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
        line = ''
        for char in token:
            if line and font.measure(line + char) > width:
                lines.append(line)
                line = ''
            line += char
    if line:
        lines.append(line)
    return lines


def _meter(canvas, x1, x2, y, fraction, tones):
    shadow, body, top = tones
    height = 8
    canvas.create_rectangle(x1, y, x2, y+height, fill='#14151a', outline='#76644d')
    canvas.create_line(x1+1, y+height-1, x2-1, y+height-1, fill='#252720')
    fill_right = x1+1+round((x2-x1-2)*min(1, max(0, fraction)))
    if fill_right > x1+1:
        canvas.create_rectangle(x1+1, y+1, fill_right, y+height-1, fill=shadow, outline='')
        canvas.create_rectangle(x1+2, y+2, max(x1+2, fill_right-1), y+height-3, fill=body, outline='')
        canvas.create_line(x1+2, y+2, max(x1+2, fill_right-1), y+2, fill=top)
    for fraction_mark in (.25, .5, .75):
        mark = round(x1+(x2-x1)*fraction_mark)
        canvas.create_line(mark,y+5,mark,y+7,fill=shadow if mark<fill_right else '#50493a')


def draw_card(canvas, x, y, width, card, theme, options):
    """Draw complete glyph runs with a fixed floor for type size."""
    title, hp, progress, action, hermits = _content_for_review(card, options.fields)
    if not any((title, hp, progress is not None, action, hermits)):
        return y
    palette = PALETTES.get(theme, PALETTES['medieval'])
    surface, edge, heading = palette
    faces = _faces(canvas)
    pad, gap, icon_slot = 8, 10, 24
    available = width-2*pad-2
    titles = _wrap_tokens(faces['head'], (title,), available) if title else []
    line_height = max(21, faces['head'].metrics('linespace'))
    detail_height = max(22, faces['body'].metrics('linespace'))
    captions = []
    meters = []
    if hp:
        current, maximum, _ = hp
        fraction = current/maximum
        green = ('#3a624c','#7cb981','#b8df9d')
        ochre = ('#725130','#c48e4f','#f2c67d')
        red = ('#663832','#bd6959','#ed9580')
        tones = green if fraction>.60 else ochre if fraction>.25 else red
        meters.append(('耐久',f'{current}/{maximum}  {math.floor(100*fraction)}%',fraction,tones,None))
    if progress is not None:
        meters.append(('施工',f'{progress}%',progress/100,('#725130','#d7a057','#ffe2a0'),'work'))

    joined = False
    if len(titles)==1 and len(meters)==1:
        _, metric, _, _, glyph = meters[0]
        joined = faces['head'].measure(title)+gap+faces['number'].measure(metric)+(icon_slot if glyph else 0)<=available
    header_rows = len(titles)+len(meters)-int(joined)

    def token(label, color, font, glyph=None):
        return label,color,font,glyph,faces[font].measure(label)+(icon_slot if glyph else 0)

    if action:
        level, price, currency, state = action
        tone = STATE.get(state,heading)
        if level:
            symbol = 'gate' if state in ('tech','locked') else 'up'
            captions.append(token(level,tone,'body',symbol))
        if price:
            captions.append(token(price,STATE['money'] if state=='money' else '#efd094','number',currency))
        if state=='money' and price:
            captions.append(token('缺币',STATE['money'],'small'))

    rows = [captions] if captions else []
    if hermits:
        existing = sum(part[4] for part in captions)+gap*len(captions)
        first = token(' · '.join(hermits),STATE['hermit'],'small','hermit')
        if captions and existing+first[4]<=available:
            captions.append(first)
        else:
            names = _wrap_tokens(faces['small'],hermits,available-icon_slot)
            for index,name in enumerate(names):
                rows.append([token(name,STATE['hermit'],'small','hermit' if not index else 'indent')])

    cut = 5 if header_rows and rows and not meters else 2 if meters and rows else 0
    height = 2*pad+header_rows*line_height+len(meters)*12+len(rows)*detail_height+cut
    right = x+width
    if options.opacity:
        stipple = STIPPLE.get(options.opacity, '')
        canvas.create_polygon(x,y+4,x+4,y,right-4,y,right,y+4,right,y+height-4,
                              right-4,y+height,x+4,y+height,x,y+height-4,
                              fill=surface,outline=edge,stipple=stipple)
        canvas.create_line(x+4,y+1,x+22,y+1,fill=heading,width=2)
        canvas.create_line(right-22,y+1,right-4,y+1,fill=heading,width=2)

    def label(px, py, value, color, face='body', anchor='w'):
        if not value:
            return
        if options.opacity < 75:
            canvas.create_text(px+1,py+1,text=value,fill='#161318',font=faces[face],anchor=anchor)
        canvas.create_text(px,py,text=value,fill=color,font=faces[face],anchor=anchor)

    cx, rx = x+pad, right-pad
    cursor = y+pad
    for line in titles:
        label(cx,cursor+line_height/2,line,heading,'head')
        if not joined:
            cursor += line_height
    for name,metric,fraction,tones,glyph in meters:
        baseline = cursor+line_height/2
        label(rx,baseline,metric,tones[2],'number','e')
        if joined and glyph:
            icon(canvas,rx-faces['number'].measure(metric)-icon_slot,baseline,glyph)
        if not joined:
            if glyph:
                icon(canvas,cx,baseline,glyph)
            label(cx+(icon_slot if glyph else 0),baseline,name,tones[2],'small')
        _meter(canvas,cx,rx,cursor+line_height+1,fraction,tones)
        cursor += line_height+12
    if cut and not meters and options.opacity:
        canvas.create_line(cx,cursor+2,rx,cursor+2,fill=edge)
    cursor += cut
    for line in rows:
        baseline = cursor+detail_height/2
        left = cx
        for value,color,font,glyph,run_width in line:
            if glyph:
                icon(canvas,left,baseline,glyph)
            label(left+(icon_slot if glyph else 0),baseline,value,color,font)
            left += run_width+gap
        cursor += detail_height
    return y+height


def draw_r97_card(canvas,x,y,width,card,theme,options):
    """Archived card painter on the same deterministic sample."""
    title, hp, progress, action, names = _content_for_review(card, options.fields)
    if action:
        level, price, currency, state = action
        action = level, price, {'coin':0,'gem':1}.get(currency), state
    native_layout = _layout(canvas,(title,hp,progress,action,names),FONT,1,width)
    size_x,size_y = native_layout[:2]
    if not size_x:
        return
    left = x+(width-size_x)//2
    box = left,y,left+size_x,y+size_y
    _paint(canvas,native_layout,box,1,PALETTES[theme],options.opacity,left+size_x/2)


def draw_terrain(canvas, width, height, theme, structures=(), *, ground=67,scene='dusk'):
    """Pixel terrain behind the example, drawn once per preview change."""
    bg = {
        'medieval': ('#3c4a4b','#56605a','#34474a','#604736','#272b2e'),
        'shogun': ('#4f4042','#6e5950','#3f4544','#674937','#2d2e32'),
        'dead_lands': ('#43374b','#5b4b60','#3f384e','#534152','#2a2635'),
        'norse_lands': ('#364b58','#53646c','#344a55','#4a4640','#28333b'),
        'call_of_olympus': ('#51465a','#6f6073','#464657','#665146','#2e303e'),
        'pharaoh_lands': ('#65504a','#937154','#5a5641','#826040','#364848'),
    }[theme]
    if scene!='dusk':
        bg = {
            'night':('#202536','#31364b','#293342','#493630','#232333'),
            'day':('#a8bbb5','#d2c2a1','#6f8271','#a99774','#5e7e82'),
            'blood':('#42242f','#633849','#3d2c3b','#65403a','#3c2735'),
            'checker':('#353745','#3d3f4b','#383946','#464853','#3b3d47'),
        }[scene]
    if scene=='checker':
        for y in range(0,height,12):
            for x in range(0,width,12):
                canvas.create_rectangle(x,y,x+12,y+12,outline='',fill=bg[(x//12+y//12)%2])
        return
    sky, far, forest, soil, water = bg
    canvas.create_rectangle(0,0,width,height,outline='',fill=sky)
    if theme == 'pharaoh_lands':
        for fraction, rise, span in ((.21,42,57),(.71,51,75),(.88,30,40)):
            x = round(width*fraction)
            y = ground-rise
            canvas.create_polygon(x-span,ground,x-5,y,x+2,y,x+span,ground,fill=far,outline='')
            canvas.create_polygon(x-5,y,x+10,ground,x+span,ground,fill=forest,outline='')
        for x in range(10,width,67):
            y = ground-15-(x*11%16)
            canvas.create_rectangle(x-1,y,x+1,ground,fill=forest,outline='')
            canvas.create_polygon(x-14,y+5,x-7,y-2,x-2,y-1,x,y-4,x+8,y-4,
                                  x+15,y+1,x+4,y+1,x+10,y+7,x+2,y+5,
                                  x-4,y+2,fill=forest,outline='')
    else:
        for i, value in enumerate((-.09,.10,.26,.45,.67,.86,1.09)):
            x = round(width*value)
            y = (21,13,24,8,22,14,20)[i]
            canvas.create_polygon(x-70,ground,x-32,y+22,x-21,y+22,x-12,y+14,x-2,y+14,x+3,y,
                                  x+16,y,x+16,y+10,x+29,y+10,x+76,ground,fill=far,outline='')
        for x in range(-7, width+22, 23):
            y = ground-11-(x*11%19)
            canvas.create_polygon(x-12,ground,x-6,y+10,x-3,y+10,x-3,y,x+3,y,
                                  x+3,y+8,x+7,y+8,x+13,ground,fill=forest,outline='')
    canvas.create_rectangle(0,ground,width,height-14,outline='',fill=soil)
    for x in range(0,width,11):
        k = x*23%19
        canvas.create_line(x,ground+2,x+9,ground+2,fill='#a6a078' if k<7 else '#86775b',width=3)
        if height>110:
            y = ground+11+(x*17)%(height-ground-26)
            canvas.create_rectangle(x,y,x+7,y+2,fill='#9a795c' if k<7 else '#463c36',outline='')
            if k in (0,2,5,8):
                canvas.create_polygon(x,y+4,x+12,y+4,x+16,y+8,x+16,y+12,x+5,y+12,x+5,y+9,
                                      fill='#514137',outline='')
    canvas.create_rectangle(0,height-14,width,height,fill=water,outline='')
    for x in range(2,width,31):
        y = height-10+x%7
        canvas.create_line(x,y,x+12,y,fill='#67767b')
    cache = getattr(canvas,'_terrain_images',{})
    for center, name in structures:
        key = (name,theme)
        if key not in cache:
            cache[key] = ImageTk.PhotoImage(landmark_sprite(name,theme,size=(70,54)), master=canvas)
        canvas.create_image(center,ground+2,image=cache[key],anchor='s')
    canvas._terrain_images = cache


GALLERY_CASES = {
    'ready':'可升级','money':'金币不足','gem':'宝石花费','tech':'技术未解锁',
    'hermit':'隐士条件','time':'冷却中','region':'区域受限','locked':'条件未满足',
    'pending':'等待核对','healthy':'耐久充足','damaged':'耐久受损','critical':'耐久告急',
    'work':'施工进度','combined':'合并信息','hermits':'多位隐士',
}


def gallery_sample(case):
    title = '城墙' if case in ('healthy','damaged','critical','combined') else '箭塔'
    card = {'anchor': {'x':0.,'name':title,'uid':1}}
    if case in ('healthy','damaged','critical','combined'):
        hp = {'healthy':490,'damaged':260,'critical':80,'combined':390}[case]
        card['durability'] = dict(name='左侧防线 #3 · Lv.4',type='wall',hp=hp,max_hp=500,x=0.)
        card['garrison'] = dict(near_archers=6,archers=8,near_pikemen=2,pikemen=2,near_leaders=1,leaders=2)
    if case in ('work','combined'):
        card['work'] = dict(uid=1,percent=67,name=title,x=0.)
    if case in ('hermits','combined'):
        card['hermit'] = dict(names=('弩炮隐士','面包／酿造隐士','军队招募隐士'))
    if case in ('ready','money','gem','tech','hermit','time','region','locked','pending','combined'):
        reason = {'tech':6,'hermit':5,'time':1,'region':3}.get(case)
        state = 'ready' if case in ('gem','combined') else case
        card['upgrade'] = dict(uid=1,name=title,x=0.,state=state,label='Lv.5',
                               currency=int(case=='gem'),price=3 if case=='gem' else 12,reason=reason)
    return card


def draw_gallery_case(canvas,width,height,case,theme,options,*,anchor=0.,scale=1.,split=False,
                      occluded=False,card=None,ridge_farms=(),scene='dusk',small=False,ground_px=None):
    """Render the same terrain card used in the HUD."""
    from building_card_hud import draw_ridge_cards

    card = gallery_sample(case) if card is None else dict(card)
    card['anchor'] = dict(card['anchor'],x=anchor)
    if small and 'durability' in card:
        card['durability'] = dict(card['durability'],name='城墙')
    screen = width*(anchor+16)/32
    ground=ground_px if ground_px is not None else (
        min(27,max(9,height//5)) if small else min(67,max(28,height//3)))
    bottom=height-(5 if small else 12)
    draw_terrain(canvas,width,height,theme,() if small else ((screen,card['anchor']['name']),),
                 ground=ground,scene=scene)
    status = dict(cam_min_x=-16.,cam_w=32.,_terrain_band=((ground+2)/height,bottom/height),
                  _split_hud=split,player=1,ridge_farms=ridge_farms)
    if scene=='blood':
        status['navigation']={'clock':{'blood_moon':{'text':'血月中'}}}
    if occluded:
        status['building_occlusion'] = ((1,1,0),)
    return draw_ridge_cards(canvas,status,(card,),width,height,bottom,FONT,scale,theme,options)


def open_gallery(ui):
    import tkinter as tk
    from .layout import GOLD, INSET, THEMES
    from .modal_shell import Shell, action
    from .window_registry import child_page

    top = child_page(ui.window,'building_card_gallery')
    if top is not None:
        return top
    top = child_page(ui.window,'building_card_gallery',create=True)
    top.title('Crownwatch · 建筑卡预览')
    top.geometry('750x470')
    top.minsize(510,370)
    shell = Shell(top,'建筑卡预览',GOLD,'panels','田埂预览')
    state = tk.StringVar(top,value=GALLERY_CASES['ready'])
    themes = {description[0]:theme for theme,description in THEMES.items()}
    theme = tk.StringVar(top,value=THEMES[ui.theme][0])
    cases = {label:key for key,label in GALLERY_CASES.items()}
    canvas = tk.Canvas(shell.body,bg=INSET,highlightthickness=0,bd=0)
    canvas._desktop_keep_art = True
    canvas.pack(fill='both',expand=True)
    paint_job = None

    def paint():
        nonlocal paint_job
        paint_job = None
        w,h = canvas.winfo_width(),canvas.winfo_height()
        if min(w,h)<130:
            return
        canvas.delete('all')
        draw_gallery_case(canvas,w,h,cases[state.get()],themes[theme.get()],ui.options())

    def queue(_=None):
        nonlocal paint_job
        if paint_job is None:
            paint_job = top.after_idle(paint)

    def close(event):
        if event.widget is top:
            ui.card_gallery = None
            if paint_job is not None:
                top.after_cancel(paint_job)

    ui.choices(shell.navigation,state,tuple(cases),queue,accent=GOLD,width=14).pack(side='left',padx=(0,7))
    ui.choices(shell.navigation,theme,tuple(themes),queue,accent=GOLD,width=15).pack(side='left')
    action(shell.actions,'关闭',top.destroy).pack(side='right')
    canvas.bind('<Configure>',queue)
    top.bind('<Destroy>',close,add='+')
    ui.card_gallery = queue
    queue()
    return top
