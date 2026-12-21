"""Render the supplied pixel-art themes from the live card data."""
from collections import OrderedDict
from functools import lru_cache
import building_card_crew as crew
from math import ceil
from typing import NamedTuple

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont
import cwmodel as ImageTk

from building_card_native_art import ACCENTS, ICON_PALETTES, ICONS
from building_card_styles import BAYER, BLOOD_MOON, PHARAOH_LANDS, ROOT, art_data
from ui_language import current_language, tr


ART_BUDGET = 12 * 1024 * 1024
IMAGE_BUDGET = 8 * 1024 * 1024
STATUS = {'ready':'#c0dda0', 'money':'#ff9c86', 'tech':'#bac7d7',
          'hermit':'#dbc3ef', 'time':'#f2cf8b', 'region':'#d7cbb2',
          'locked':'#dcceb8', 'pending':'#c7c6c3'}
METER = {'sound':('#729e69','#c6e4a5'), 'damaged':('#c39248','#edc378'),
         'critical':('#b34b3a','#fb9b84'), 'work':('#b87a31','#fad590')}
OLD_ICON = {'work':'hammer','shield_critical':'shield_crack','shortfall':'cross'}
H2_ICONS = {'work':'hammer','shield':'shield_ok','shield_critical':'shield_low',
            'up':'upgrade','shortfall':'cross'}
AGON_ICONS = {'work':'icon_hammer','shield':'icon_shield','shield_critical':'icon_shield_cracked',
              'coin':'icon_coin','gem':'icon_gem','shortfall':'icon_red_cross'}
HERMIT_ICONS = (('弩炮','hermit_ballista'), ('面包','hermit_baker'), ('酿造','hermit_baker'),
                ('军队','hermit_knight'))


class Token(NamedTuple):
    text: str
    tone: str
    icon: str = ''
    ratio: float = -1.


class Layout(NamedTuple):
    width: int
    height: int
    rows: tuple
    size: int
    icon: int
    row_height: int
    pad: int
    gap: int
    face: str
    stroke: int
    crest: str


class TileCache:
    def __init__(self):
        self.entries = OrderedDict()
        self.bytes = 0

    def get(self, key, make):
        image = self.entries.get(key)
        if image is not None:
            self.entries.move_to_end(key)
            return image
        image = make()
        size = image.width*image.height*4
        if size <= ART_BUDGET:
            while self.bytes + size > ART_BUDGET:
                _, old = self.entries.popitem(last=False)
                self.bytes -= old.width*old.height*4
            self.entries[key] = image
            self.bytes += size
        return image


TILES = TileCache()


@lru_cache(maxsize=6)
def face_font(face, size):
    font = ImageFont.truetype(str(ROOT/'fonts'/(face+'.ttf')), size)
    if face in ('noto_sans','noto_serif','jetbrains'):
        font.set_variation_by_axes([700])
    return font


def text_face(face, text, tone):
    if face in ('noto_sans','noto_serif') and tone in (*METER,'price') and text.isascii():
        return 'jetbrains'
    return face


@lru_cache(maxsize=1536)
def text_width(face, size, text):
    if not text:
        return 0
    font = face_font(face,size)
    left,_,right,_ = font.getbbox(text)
    return ceil(max(font.getlength(text),right)-min(left,0))


def token_width(token, face, size, icon, stroke):
    if token.ratio >= 0 and not token.text:
        return max(42,size*3)
    ft = text_face(face,token.text,token.tone)
    return (text_width(ft,size,token.text) + (stroke*2+2 if token.text else 0) +
            (icon+3 if token.icon else 0))


def _hermit_icon(name):
    return next((icon for substring,icon in HERMIT_ICONS if substring in name),'hermit')


def _semantic_rows(content, prefer_inline):
    title,hp,progress,action,hermits = content[:5]
    head,work,upgrade,hermit = [],[],[],[]
    crest = 'watchtower'
    if title:
        if any(name in title for name in ('防线','城墙','Wall')):
            crest = 'wall_intact'
        elif any(name in title for name in ('农','Farm')):
            crest = 'farm_site'
        head.append(Token(tr(title),'title'))
    if hp:
        current,maximum,kind = hp
        ratio=current/maximum
        tone='sound' if ratio>.6 else ('damaged' if ratio>.30 else 'critical')
        crest='wall_damaged' if tone=='critical' else 'wall_intact'
        head.append(Token(tr('完好') if kind=='base' else f'{current}/{maximum}  {int(ratio*100)}%',
                          tone, 'shield_critical' if tone=='critical' else 'shield'))
        head.append(Token('',tone,ratio=ratio))
    if progress is not None:
        work = [Token(tr('施工 ')+f'{progress}%','work','work'),Token('','work',ratio=progress/100)]
        if not hp:
            crest='farm_site' if '农' in title or not title else crest
    if action:
        level, detail, currency, state = action
        if level:
            upgrade.append(Token(level,state,'gate' if state in ('tech','locked') else 'up'))
        if detail:
            upgrade.append(Token(detail,state if state!='ready' else 'price',{0:'coin',1:'gem'}.get(currency,'')))
        if detail and currency in (0,1) and state=='money':
            upgrade.append(Token(tr('金币不足' if currency==0 else '宝石不足'),'money','shortfall'))
    for name in hermits:
        hermit.append(Token(tr(name),'hermit',_hermit_icon(name)))
    groups = (head,work,upgrade,hermit)
    rows=tuple((sum(groups,[]),)) if prefer_inline else groups
    if len(content)>5:
        rows=(*rows,(Token(tr('驻军'),'crew_heading'),*(Token(value,role,role) for role,value in content[5])))
        crest='wall_intact' if not hp else crest
    return rows,crest


def _fit_tokens(group, cap, face, size, icon, stroke, gap):
    row, used = [],0
    measure = lambda token: token_width(token,face,size,icon,stroke)
    for token in group:
        width = measure(token)
        if width > cap and token.text:
            # Long names keep every glyph. Preserve the icon on the first line.
            parts = []
            remaining = token.text
            glyph = token.icon
            while remaining:
                end = 1
                while end < len(remaining) and measure(token._replace(text=remaining[:end+1],icon=glyph)) <= cap:
                    end += 1
                parts.append(token._replace(text=remaining[:end],icon=glyph))
                remaining = remaining[end:]
                glyph = ''
        else:
            parts = (token,)
        for part in parts:
            width = min(cap,measure(part))
            if row and used+gap+width>cap:
                previous, previous_width = row[-1]
                if (len(row)>1 and part.ratio>=0 and previous.tone==part.tone and
                        previous.text and previous_width+gap+width<=cap):
                    yield tuple(row[:-1]), used-gap-previous_width
                    row,used=[(previous,previous_width)],previous_width
                else:
                    yield tuple(row), used
                    row,used = [],0
            used += width + (gap if row else 0)
            row.append((part,width))
    if row:
        yield tuple(row),used


@lru_cache(maxsize=192)
def _layout(skin, appearance, content, scale, cap, language, compact):
    if skin.family == 'agon':
        face, wanted = appearance.agon_face, appearance.agon_size
        stroke=2 if appearance.agon_stroke=='thick' else 1
    else:
        face, wanted, stroke = 'fusion', (14 if skin.family=='hydrogen_two' else 13), 1
    size = max(12,round(wanted*scale))
    if compact:
        size = min(size,14)
    icon = max(13,size)
    pad = max(6,round(8*scale))
    gap = max(4,round(6*scale))
    row_height = max(size+6,icon+5)
    groups, crest = _semantic_rows(content,skin.shape in ('minimal','slim') or compact)
    if skin.shape!='crest' or compact or not content[0]:
        crest=''
    crest_room = icon+18 if crest else 0
    # The stepped wood strips alternate by 3 px without moving their text.
    extra = 6 if skin.shape=='planks' else 0
    room = cap-pad*2-crest_room-extra
    if room < 35:
        return Layout(0,0,(),size,icon,row_height,pad,gap,face,stroke,'')
    rows = tuple(pair for group in groups for pair in _fit_tokens(group,room,face,size,icon,stroke,gap))
    if not rows:
        return Layout(0,0,(),size,icon,row_height,pad,gap,face,stroke,'')
    width = max(length for _,length in rows)+pad*2+crest_room+extra
    height = max(len(rows)*row_height, icon+12 if crest else 0)+6
    return Layout(width,height,rows,size,icon,row_height,pad,gap,face,stroke,crest)


def layout_card(content, scale, cap, skin, appearance, compact=False):
    return _layout(skin,appearance,content,scale,cap,current_language(),compact)


def _matrix(payload):
    rows,palette=payload['rows'],payload['palette']
    image=Image.new('RGBA',(max(map(len,rows)),len(rows)))
    pixels=image.load()
    for y,row in enumerate(rows):
        for x,key in enumerate(row):
            color=palette.get(key)
            if color is not None:
                pixels[x,y]=ImageColor.getcolor(color,'RGBA')
    return image


@lru_cache(maxsize=120)
def _sprite(family, name, size):
    if name in crew.ICONS:return crew.sprite(name,size)
    directory=ROOT/family
    art=art_data(family)['icons']
    if family == 'hydrogen_two':
        key = H2_ICONS.get(name,name)
        file = directory/('icon_'+key+'_1x.png')
    elif family=='opus':
        key=OLD_ICON.get(name,name)
        key='hermit' if key.startswith('hermit') else key
        file=directory/(key+'.png')
    else:
        file=None
    if file and file.is_file():
        with Image.open(file) as source:
            image=source.convert('RGBA')
    else:
        key = (AGON_ICONS.get(name,name) if family=='agon' else
               {'work':'hammer','up':'upgrade'}.get(name,name))
        payload=art.get(key)
        if payload:
            image=_matrix(payload)
        else:
            fallback={'shield_critical':'shield'}.get(name,name)
            fallback='hermit' if fallback.startswith('hermit') else fallback
            if fallback not in ICONS:
                return None
            colors=dict(zip('ohdl',ICON_PALETTES[fallback]))
            colors.update(ACCENTS.get(fallback,{}))
            image=_matrix(dict(rows=ICONS[fallback],palette=colors))
    ratio=size/max(image.size)
    return image.resize(tuple(max(1,round(s*ratio)) for s in image.size),Image.Resampling.NEAREST)


@lru_cache(maxsize=6)
def _panel_slice(material):
    if material == PHARAOH_LANDS:
        palette = art_data('hydrogen_two')['palettes'][material]
        image = Image.new('RGBA',(64,36))
        draw = ImageDraw.Draw(image)
        draw.polygon((0,5,5,0,58,0,63,5,63,30,58,35,5,35,0,30),
                     fill=_color(palette['bgMid']),outline=_color(palette['cornerDark']))
        draw.line((2,5,6,1,57,1,61,5),fill=_color(palette['topEdge']))
        draw.line((2,30,6,34,57,34,61,30),fill=_color(palette['botShadow']))
        draw.rectangle((3,4,60,31),outline=_color(palette['innerRim']))
        for x in (5,58):
            for y in (5,30):
                draw.rectangle((x-1,y-1,x+1,y+1),fill=_color(palette['cornerMetal']))
                draw.point((x,y),fill=_color(palette['accent']))
        return image
    suffix={'medieval':'medieval','shogun':'shogun','dead_lands':'deadlands',
            'norse_lands':'norse','call_of_olympus':'olympus'}[material]
    source=ROOT/'hydrogen_two'/f'9slice_plaque_{suffix}_64x36_1x.png'
    with Image.open(source) as image:
        return image.convert('RGBA')


def _nine_slice(size,material):
    source=_panel_slice(material)
    w,h=size
    tile=Image.new('RGBA',size)
    sx=(0,8,56,64)
    sy=(0,6,30,36)
    xs=(0,8,w-8,w)
    ys=(0,6,h-6,h)
    for i in range(3):
        for j in range(3):
            rect=xs[i],ys[j],xs[i+1],ys[j+1]
            piece=source.crop((sx[i],sy[j],sx[i+1],sy[j+1])).resize(
                (rect[2]-rect[0],rect[3]-rect[1]),Image.Resampling.NEAREST)
            tile.paste(piece,rect[:2])
    return tile


def _alpha_layer(image, opacity, mode, fade=0):
    if not fade and opacity==100:
        return
    if mode=='alpha':
        image.putalpha(image.getchannel('A').point(lambda a:a*opacity//100))
        return
    mask=_thresholds(image.size).point(lambda a:255 if a*16/255<opacity*.16 else 0)
    if fade:
        width,height=image.size
        matrix=mask.load()
        for y in range(height):
            cols=range(width) if y<fade or y>=height-fade else (*range(fade),*range(width-fade,width))
            for x in cols:
                feather=min(x+1,y+1,width-x,height-y,fade)/fade
                matrix[x,y]=255 if BAYER[y&3][x&3]<opacity*.16*feather else 0
    image.putalpha(ImageChops.multiply(mask,image.getchannel('A')))


def _color(value):
    return tuple(value) if isinstance(value,list) else value


def _bloody(color):
    rgb=ImageColor.getrgb(color)
    mix=(176,80,60)
    return tuple(round(channel*(.55+.45*tint/255)) for channel,tint in zip(rgb,mix))


def _planks(image, layout, material, palette):
    draw=ImageDraw.Draw(image)
    w,h=image.size
    for index, (row,length) in enumerate(layout.rows):
        x=3*(index%3)
        y=1+index*layout.row_height
        r=min(w-1,max(x+40,length+2*layout.pad+4+x))
        b=min(h-2,y+layout.row_height+1)
        tone=lambda field: _bloody(palette[field]) if material==BLOOD_MOON else palette[field]
        draw.polygon((x,y+2,x+3,y,r-3,y,r,y+3,r-1,b,r-4,b+1,x+2,b+1,x,b-2),
                     fill=tone('base'),outline=tone('outline'))
        draw.line((x+3,y+1,r-4,y+1),fill=tone('hl'))
        draw.line((x+3,b-1,r-3,b-1),fill=tone('edge'))
        for k in range(x+8,r-10,19):
            yy=y+3+(k*7+index*3)%max(4,b-y-6)
            draw.line((k,yy,min(r-3,k+5+k%8),yy),fill=tone('g1' if k%2 else 'g2'))
        for left in (x+3,r-4):
            draw.rectangle((left,y+5,left+1,y+6),fill=tone('nail'))
            draw.point((left,y+5),fill=tone('nail_hl'))
        motif=palette['ends']
        if motif=='lacquer':
            draw.line((x+1,y+3,x+1,b-3),fill=tone('cap'),width=2)
            draw.point((x+2,y+4),fill=tone('cap_hl'))
        elif motif=='norse':
            draw.line((r-3,y+6,r-5,y+9,r-3,y+12),fill=tone('stripe2'))
            draw.point((r-5,y+9),fill=tone('stripe'))
        elif motif=='moss':
            for i in range(3):
                draw.point((r-2-i,b-i%2-2),fill=tone('moss_hl' if i==2 else 'moss'))
        elif motif in ('stone','blood_stone'):
            draw.line((r-7,y+2,r-11,y+7,r-13,y+7,r-15,y+10),fill=tone('g1'))


def _backdrop(layout,skin,material,opacity,p):
    w,h=layout[:2]
    if not opacity:
        return Image.new('RGBA',(w,h))
    if skin.family=='hydrogen_two' and skin.shape=='plaque':
        background=_nine_slice((w,h),material)
    else:
        background=Image.new('RGBA',(w,h))
        d=ImageDraw.Draw(background)
        if skin.shape=='planks':
            _planks(background,layout,material,p)
        elif skin.shape=='crest':
            d.polygon((0,7,7,0,w-6,0,w-1,5,w-1,h-6,w-6,h-1,5,h-1,0,h-5),
                      fill=_color(p['panelPrimary']),outline=p['frameDark'])
            d.line((7,1,w-7,1,w-2,5),fill=p['frameLight'],width=2)
            d.line((6,h-3,w-7,h-3,w-3,h-6),fill=p['frameMid'])
            for y in range(7,h-6,layout.row_height):
                d.line((4,y,w-6,y),fill=p['seamColor'])
            for x in (5,w-7):
                for y in (5,h-7):
                    d.rectangle((x-1,y-1,x+1,y+1),fill=p['rivetDark'])
                    d.point((x,y),fill=p['rivetLight'])
        elif skin.shape=='carved':
            d.polygon((0,7,2,2,12,2,14,1,w-9,1,w-7,4,w-1,4,w-1,h-8,w-5,h-6,
                       w-6,h-2,13,h-2,10,h-4,0,h-4),fill=p['scrim'],outline=p['edgeBot'])
            d.line((3,3,12,3,14,2,w-10,2),fill=p['edgeTop'])
            d.line((2,8,2,h-7),fill=p['notch'])
            d.line((w-6,h-7,w-7,h-4,w-13,h-4),fill=p['notch'])
        elif skin.shape=='feathered':
            d.rectangle((0,0,w-1,h-1),fill=p['scrim'])
        else:
            if skin.family=='hydrogen_one':
                deep,light,rim=p['scrim'],p['notch'],p['edgeBot']
            else:
                deep,light,rim=_color(p['bgMid']),_color(p['topEdge']),_color(p['botShadow'])
            d.polygon((1,4,5,1,w-5,1,w-2,4,w-2,h-4,w-5,h-2,4,h-2,1,h-4),
                      fill=deep,outline=rim)
            d.line((5,1,w-6,1),fill=light)
            if skin.shape=='banner':
                d.line((5,h-3,w-6,h-3),fill=light)
                d.line((9,3,w-10,3),fill=_color(p['innerRim']))
            elif skin.family=='hydrogen_two':
                d.line((4,3,4,h-5),fill=_color(p['rivet']))
                d.line((w-5,3,w-5,h-5),fill=_color(p['rivet']))
    _alpha_layer(background,opacity,skin.blend,5 if skin.shape=='feathered' else 0)
    return background


def _meter(draw,left,top,k,token,height,skin):
    t=max(5,min(7,height//3))
    y=top+(height-t)//2
    right=left+k-2
    shade,tint=METER[token.tone]
    draw.rectangle((left,y,right,y+t),fill='#211d17',outline='#8d7357')
    filled=min(right-1,left+round((k-3)*max(0,min(1,token.ratio))))
    if filled>left:
        draw.rectangle((left+1,y+1,filled,y+t-1),fill=shade)
        draw.line((left+1,y+1,filled,y+1),fill=tint)
    marks=10 if skin.family=='opus' else 4
    for i in range(1,marks):
        x=left+round((right-left)*i/marks)
        draw.point((x,y+t-1),fill='#463a2e')


def _ink(p,skin,material,tone,opacity):
    if tone in crew.TONES:
        return (crew.PARCHMENT if skin.family=='opus' and material=='call_of_olympus' and opacity>=75 else crew.TONES)[tone]
    if skin.family=='opus' and material=='call_of_olympus' and opacity>=75:
        table={'title':'title','price':'lv','money':'warn','hermit':'hermit',
               'critical':'warn','sound':'good','work':'lv','ready':'good'}
        return p['text'][table.get(tone,'body')]
    if tone=='title':
        return p.get('titleColor') or p.get('title') or '#f6e6c2'
    if tone in METER:
        return METER[tone][1]
    return STATUS.get(tone,'#f3d28c')


def _glyph(label, family, size, height, stroke, ink, shadow):
    key='glyph',label,family,size,height,stroke,ink,shadow
    def draw_glyph():
        font=face_font(family,size)
        left,top,_,bottom=font.getbbox(label)
        width=text_width(family,size,label)+stroke*2+2
        image=Image.new('RGBA',(width,height))
        ImageDraw.Draw(image).text((stroke-min(0,left),(height-(bottom-top))//2-top),
            label,font=font,fill=ink,stroke_width=stroke,stroke_fill=shadow)
        return image
    return TILES.get(key,draw_glyph)


def _raster(layout,skin,material,opacity,anchor_side):
    p=art_data(skin.family)['palettes'][material]
    # Texture is shared by identical dimensions/rows even when a pixel moves.
    tile=_backdrop(layout,skin,material,opacity,p)
    draw=ImageDraw.Draw(tile)
    if layout.crest:
        right=layout.pad+layout.icon+10
        h=layout.height
        draw.polygon((4,8,10,3,right-5,3,right,9,right,h-7,right-5,h-4,7,h-4,4,h-9),
                     fill=p['crestBg'],outline=p['crestTrimMid'])
        draw.line((10,4,right-6,4,right-2,9),fill=p['crestTrimLight'])
        sprite=_sprite('agon',layout.crest,layout.icon+8)
        if sprite:
            tile.alpha_composite(sprite,(7,(h-sprite.height)//2))
    if anchor_side and opacity:
        x=3 if anchor_side<0 else layout.width-4
        draw.line((x,5,x,12),fill='#cbac7b')
    for index,(row,_) in enumerate(layout.rows):
        x=layout.pad+(layout.icon+18 if layout.crest else 0)
        if skin.shape=='planks':
            x+=3*(index%3)
        y=2+index*layout.row_height
        for token,width in row:
            if token.ratio>=0 and not token.text:
                _meter(draw,x,y,width,token,layout.row_height,skin)
            else:
                text_x=x
                if token.icon:
                    sprite=_sprite(skin.family,token.icon,layout.icon)
                    if sprite:
                        tile.alpha_composite(sprite,(x,y+(layout.row_height-sprite.height)//2))
                    text_x+=layout.icon+3
                light_stone=skin.family=='opus' and material=='call_of_olympus' and opacity>=75
                shadow='#f6f0dc' if light_stone else '#0e0c10'
                stroke=layout.stroke if opacity<100 or skin.family=='agon' else 1
                family=text_face(layout.face,token.text,token.tone)
                glyph=_glyph(token.text,family,layout.size,layout.row_height,stroke,
                             _ink(p,skin,material,token.tone,opacity),shadow)
                tile.alpha_composite(glyph,(text_x,y))
            x+=width+layout.gap
    return tile


@lru_cache(maxsize=48)
def _thresholds(size):
    width,height=size
    rows=[(bytes(v*255//16 for v in row)*((width+3)//4))[:width] for row in BAYER]
    return Image.frombytes('L',size,b''.join(rows[y&3] for y in range(height)))


def _keyed(tile):
    """Adapt an RGBA card to Tk's color-key overlay without a black scrim."""
    result=tile.copy()
    alpha=ImageChops.subtract(result.getchannel('A'),_thresholds(result.size)).point([0]+[255]*255)
    result.putalpha(alpha)
    return result


def paint_card(canvas, layout, box, skin, material, opacity, anchor, identity):
    x,y,right,_=box
    side=0 if abs(anchor-(x+right)/2)<=18 else (-1 if anchor<x else 1)
    key=layout,skin,material,opacity,side
    tile=TILES.get(key,lambda:_raster(layout,skin,material,opacity,side))
    layer=getattr(canvas,'_card_composition',None)
    if skin.blend=='alpha' and layer is not None:
        align=canvas._world_alignment or 0.
        if layer.show(identity,key,tile,(x+align,y),canvas._world_box_tag):
            return
    live=hasattr(canvas,'keep_world_box_in_view')
    images=getattr(canvas,'_themed_card_images',None)
    if images is None:
        images=canvas._themed_card_images=OrderedDict()
    slot=images.get(key)
    if slot is None:
        image=ImageTk.PhotoImage(_keyed(tile) if live else tile,master=canvas)
        images[key]=(image,tile.width*tile.height*4)
    else:
        image=slot[0]
    images.move_to_end(key)
    canvas.create_image(x,y,anchor='nw',image=image,tags=('building_card','building_card_theme'))


def end_images(canvas):
    images=getattr(canvas,'_themed_card_images',None)
    if images:
        # Drop the old images after the canvas has hidden last frame's items.
        occupied=sum(size for _,size in images.values())
        while (occupied>IMAGE_BUDGET or len(images)>128) and len(images)>64:
            _,(_,size)=images.popitem(last=False)
            occupied-=size
