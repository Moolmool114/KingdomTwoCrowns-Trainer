"""Existing code-drawn icons retained until the new hand-drawn design is approved."""
from functools import lru_cache
from pathlib import Path
import sys
from PIL import Image, ImageDraw
from map_icon_assets import PREFRAMED_PACKS, REGISTRY

ATLAS=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'assets'/'map_landmarks_legacy.png'
SPRITES={
    '王城':0,'城墙':1,'箭塔':1,'前沿':1,'隐士屋':2,'神像':3,
    '传送门':4,'传送台':4,'裂隙':4,'宝石箱':5,
    '船':6,'码头':6,'登船点':6,'召船钟':6,'灯塔':7,
    '工具铺':8,'工坊':8,'兵器铺':9,'流民营':10,'农庄':11,
    '坐骑':12,'伙伴':13,'伙伴招募点':13,'猎犬':13,'狼崽':13,'森林':14,'沙漏':15,
}
PHARAOH_GLYPHS = frozenset(('日轮祭坛','任务雕像','石柱','冥界门','神器','投矛铺'))


@lru_cache(maxsize=30)
def pharaoh_glyph(label, pack):
    art = Image.new('RGBA', (24, 24))
    draw = ImageDraw.Draw(art)
    shadow, stone, edge, lit = '#241A21', '#9F6940', '#D6A868', '#F5DDA4'
    accent = '#A879BA' if label == '冥界门' else '#70AC9F'
    if pack in ('style_1', 'style_2'):
        shadow, stone, edge, lit, accent = '#25282F', '#7F858C', '#B2B9BF', '#E9ECED', '#9FA9B0'
    if label == '日轮祭坛':
        draw.ellipse((8,3,15,10), fill=lit, outline=stone)
        draw.polygon(((4,19),(7,11),(16,11),(19,19)), fill=stone, outline=shadow)
        draw.line((7,12,16,12), fill=lit, width=2)
        draw.rectangle((9,14,14,19), fill=shadow)
        draw.rectangle((11,15,12,18), fill=accent)
    elif label == '冥界门':
        draw.polygon(((5,19),(5,10),(8,6),(15,6),(18,10),(18,19)), fill=stone, outline=shadow)
        draw.polygon(((8,19),(8,11),(10,9),(13,9),(15,11),(15,19)), fill=shadow)
        draw.line((8,8,14,8), fill=lit)
        draw.line((11,11,11,17), fill=accent, width=2)
        draw.line((10,13,13,13), fill=accent)
    elif label == '任务雕像':
        draw.polygon(((8,6),(10,4),(15,4),(17,7),(15,11),(17,18),(7,18),(9,11)),
                     fill=stone, outline=shadow)
        draw.line((10,5,14,5), fill=lit, width=2)
        draw.line((9,9,16,9), fill=edge)
        draw.rectangle((10,12,13,16), fill=edge)
        draw.point((13,7), fill=accent)
    elif label == '石柱':
        draw.rectangle((7,7,16,19), fill=stone, outline=shadow)
        draw.rectangle((6,4,17,8), fill=edge, outline=shadow)
        draw.line((8,5,15,5), fill=lit)
        draw.line((9,9,9,17), fill=edge, width=2)
        draw.point((13,12), fill=accent)
        draw.point((13,15), fill=accent)
    elif label == '神器':
        draw.polygon(((7,5),(17,5),(19,8),(16,16),(17,18),(7,18),(5,16),(8,8)),
                     fill=edge, outline=shadow)
        draw.line((9,6,16,6), fill=lit, width=2)
        draw.line((8,16,15,16), fill=stone, width=2)
        draw.rectangle((10,10,13,13), fill=accent)
        draw.point((11,10), fill=lit)
    else:
        draw.rectangle((5,13,18,18), fill=stone, outline=shadow)
        draw.line((5,13,17,13), fill=edge)
        draw.line((6,18,16,6), fill=lit, width=2)
        draw.polygon(((19,3),(17,9),(14,7)), fill=edge, outline=shadow)
        draw.line((8,18,15,19), fill=accent)
    if label not in ('神器','投矛铺'):
        draw.rectangle((4,19,19,21), fill=stone, outline=shadow)
        draw.line((5,19,18,19), fill=edge)
    if pack in PREFRAMED_PACKS:
        draw.rectangle((0,0,23,23), outline=stone)
        draw.line((1,1,22,1),fill=edge)
        draw.line((1,22,22,22),fill=shadow)
    return art


@lru_cache(maxsize=1)
def atlas_image():
    return Image.open(ATLAS).convert('RGBA')


@lru_cache(maxsize=768)
def landmark_sprite(label,theme='classic',size=(56,36),pack='builtin'):
    from map_site_catalog import canonical_icon
    from map_icon_assets import ICON_KEYS
    label=label.split(' ·')[0]
    label=label if label in ICON_KEYS else canonical_icon(label)
    if label is None:
        sprite=Image.new('RGBA',size)
        draw=ImageDraw.Draw(sprite);x=size[0]//2;y=size[1]-10
        draw.polygon(((x,y-8),(x+8,y),(x,y+8),(x-8,y)),fill='#A3BFC9',outline='#263D44')
        return sprite
    cell=REGISTRY.image(pack,label)
    if cell is None and label in PHARAOH_GLYPHS:
        cell=pharaoh_glyph(label, pack)
    if cell is None:
        source=atlas_image();index=SPRITES.get(label,3);column,row=index%4,index//4
        cell=source.crop((round(column*source.width/4),round(row*source.height/4),
                          round((column+1)*source.width/4),round((row+1)*source.height/4)))
    bounds=cell.getbbox()
    if bounds: cell=cell.crop(bounds)
    # thumbnail only reduces images; it silently kept the old icons tiny.
    scale=min(size[0]/cell.width,size[1]/cell.height)
    if scale>=1: scale=max(1,int(scale))
    cell=cell.resize((max(1,round(cell.width*scale)),max(1,round(cell.height*scale))),Image.Resampling.NEAREST)
    sprite=Image.new('RGBA',size)
    sprite.alpha_composite(cell,((size[0]-cell.width)//2,size[1]-cell.height))
    return sprite


def make_landscape(data,width,mode='panorama',theme='classic',height=112):
    """Code-drawn island terrain, cached separately from foreground landmarks."""
    w=max(60,(width+1)//2);h=max(32,height//2)
    image=Image.new('RGB',(w,h),'#17272E');draw=ImageDraw.Draw(image)
    lo,hi=data['bounds']
    def sx(x):return round((x-lo)/(hi-lo)*w)
    desert = theme == 'pharaoh_lands'
    sky = (37,40,49) if desert else (28,44,51)
    for y in range(h):
        t=y/max(1,h-1)
        draw.line((0,y,w,y),fill=tuple(round(a+b*t) for a,b in zip(sky,(7,7,3))))
    ground=h-12
    draw.rectangle((0,ground-21,w,ground),fill='#50453B' if desert else '#31433F')
    if mode=='panorama':
        # These are forest spans read from this island, never invented POIs.
        for left,right in data.get('forests',()):
            a,b=max(0,sx(left)),min(w,sx(right))
            for x in range(a,b+1,7):
                top=ground-28+(x*7)%8
                if desert:
                    draw.line((x+1,ground-1,x+3,top+6),fill='#B68C5B',width=2)
                    draw.polygon(((x+3,top+4),(x-6,top+3),(x-8,top+8),(x+1,top+7)),fill='#45635B')
                    draw.polygon(((x+3,top+4),(x+11,top+3),(x+14,top+8),(x+5,top+7)),fill='#58736A')
                    draw.line((x+3,top+4,x+10,top+1),fill='#899875',width=1)
                    continue
                draw.rectangle((x+1,top+12,x+3,ground-2),fill='#685238')
                draw.polygon(((x-4,top+17),(x+2,top-2),(x+9,top+17)),fill='#3D5F44')
                draw.polygon(((x-2,top+10),(x+3,top-3),(x+8,top+10)),fill='#527448')
                draw.line((x+2,top,x,top+7),fill='#789064')
    draw.rectangle((0,ground,w,ground+1),fill='#BB9961' if desert else '#8B9560')
    draw.rectangle((0,ground+2,w,ground+6),fill='#7D6249' if desert else '#574D3B')
    draw.rectangle((0,ground+7,w,h),fill='#263D44' if desert else '#273E48')
    draw.line((0,ground+7,w,ground+7),fill='#527071' if desert else '#3D5A61')
    for x in range(8,w,27):
        draw.line((x,ground+4,x+9,ground+4),fill='#716447')
        draw.line((x+6,ground+9,x+20,ground+9),fill='#46626B')
    for x in range(18,w,49): draw.line((x,h-1,x+10,h-1),fill='#314F5B')
    return image.resize((width,height),Image.Resampling.NEAREST)
