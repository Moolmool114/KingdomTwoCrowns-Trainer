"""Existing Crownwatch sprites and shaded state variants for the review UI."""
from collections import OrderedDict
import os
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

from .detail_widgets import mix
from map_icon_assets import ICON_KEYS, REGISTRY


SPRITES = {
    'crown':'王冠雕像', 'castle':'王城', 'wall':'城墙', 'tower':'箭塔',
    'shield':'盾墙图腾', 'horse':'疾驰马解锁点', 'villagers':'居民屋', 'hound':'伙伴招募点',
    'guard':'骑士装备铺', 'swords':'兵器铺', 'archer':'弓箭铺', 'hammer':'雷神之锤',
    'forge':'锻造铺', 'flag':'出征旗', 'gem':'宝石箱', 'coins':'宝箱', 'treasury':'银行',
    'camp':'流民营', 'hermit':'弩炮隐士屋', 'forest':'浆果丛', 'farm':'农庄', 'bread':'面包房',
    'mount':'马厩', 'wolf':'巨狼解锁点', 'gate':'传送门', 'waypoint':'路标',
    'dock':'码头', 'boat':'船', 'clock':'沙漏', 'altar':'石材科技祭坛', 'blessing':'神像',
    'staff':'洛基法杖', 'beast':'巨蛇任务', 'bomb':'炸弹', 'peak':'悬崖洞穴',
    'harness':'木马设施', 'frost':'雪人', 'scythe':'镰刀铺', 'workshop':'投石车工坊',
    'statue':'君主解锁雕像', 'book':'神谕设施', 'signal':'海姆达尔号角', 'masks':'君主切换点',
    'sun':'太阳战车解锁点', 'moon':'月亮战车解锁点', 'drop':'火焰桶',
}

# The captions carry glyphs in R97. Use them as identifiers for our own artwork.
MARKS = {
    '👑':'crown','🏰':'castle','🧱':'wall','🛡':'shield','🐎':'horse','👥':'villagers','🐕':'hound',
    '🐾':'hound','🐺':'wolf','🧙':'hermit','🧙‍♂':'hermit','💀':'beast','👹':'beast','🐍':'beast',
    '🗡':'swords','⚔':'swords','🛠':'workshop','⚒':'hammer','🔨':'hammer','🪓':'hammer',
    '🏗':'forge','🏹':'archer','📦':'coins','💰':'coins','🪙':'coins','💎':'gem','👛':'treasury',
    '🏦':'treasury','📯':'signal','🎯':'radar','🩺':'radar','👁':'radar','📊':'bars','📉':'bars',
    '⏱':'clock','🕒':'clock','⌛':'clock','⏸':'pause','⏩':'forward','⏪':'back','◀':'back',
    '◁':'back','▶':'forward','▷':'forward','↩':'back','⬇':'down','🔄':'cycle','🎛':'controls',
    '⌨':'keyboard','ℹ':'info','▦':'panels','🌐':'map','🗺':'map','🧭':'radar','🔍':'search',
    '⌕':'search','📍':'waypoint','🚀':'gate','🔮':'gate','🔒':'lock','🔗':'link','🌲':'forest',
    '🌤':'sun','☀':'sun','🌅':'sun','🌗':'moon','🌸':'farm','❄':'frost','🌫':'frost',
    '🗿':'blessing','🏛':'altar','📜':'book','🏆':'crown','🌟':'blessing','✨':'spark','✦':'spark',
    '⚡':'spark','🪄':'staff','🧪':'gem','🎭':'masks','🎥':'panels','🎬':'panels','🦇':'beast',
    '🌋':'peak','⛰':'peak','💣':'bomb','💥':'bomb','🩸':'drop','🌊':'dock','⛵':'boat',
    '🚢':'boat','⚓':'dock','🗝':'lock','🎩':'masks','🚶':'waypoint','🧹':'scythe','📅':'clock',
    '🖱':'cursor','⚙':'controls','⛩':'altar','🇨🇳':'book','🔥':'drop','❔':'info',
}
ABSTRACT = frozenset(('radar','bars','pause','forward','back','down','cycle','controls','keyboard',
                      'info','panels','map','search','lock','link','spark','cursor','pyramid'))
KEY_TOKEN = r'(?:(?:(?:Ctrl|Alt|Shift)\+)+(?:F\d{1,2}|[A-Z0-9](?:[–~]\d)?)|F\d{1,2})'
PREFIX_KEY = re.compile(rf'^({KEY_TOKEN})\s+')
SUFFIX_KEY = re.compile(rf'\s*(?:[·:]\s*)?\[?({KEY_TOKEN})\]?\s*$')
BARE_KEY = re.compile(KEY_TOKEN)


def split_hotkey(caption):
    prefix = PREFIX_KEY.match(caption)
    if prefix and prefix.end()<len(caption):
        return caption[prefix.end():],prefix.group(1)
    suffix = SUFFIX_KEY.search(caption)
    if suffix and suffix.start()>0:
        return caption[:suffix.start()].rstrip(' [·:'),suffix.group(1)
    return caption,''


def resolve_mark(mark):
    clean = mark.replace('\ufe0f','')
    return MARKS.get(clean,clean if clean in SPRITES or clean in ABSTRACT or clean in ICON_KEYS else 'spark') if clean else ''


def _draw_symbol(name):
    art = Image.new('RGBA',(24,24))
    draw = ImageDraw.Draw(art)
    shadow,base,edge,shine = '#222839','#828ba5','#c6d1e5','#f1f7ff'
    if name == 'pyramid':
        draw.ellipse((15,2,21,8), fill=shine, outline=edge)
        draw.polygon(((2,19),(10,6),(13,6),(22,19),(22,21),(2,21)), fill=shadow)
        draw.polygon(((3,19),(12,7),(12,19)), fill=edge)
        draw.polygon(((12,7),(21,19),(12,19)), fill=base)
        draw.line((5,15,18,15), fill=shadow)
        draw.line((7,12,16,12), fill=shadow)
        draw.line((3,20,21,20), fill=shine)
        draw.rectangle((11,16,13,19), fill=shadow)
    elif name in ('radar','search'):
        draw.ellipse((2,2,18,18),fill=shadow,outline=edge,width=2)
        draw.arc((5,5,15,15),0,359,fill=base,width=1)
        if name=='search':
            draw.line((16,16,22,22),fill=shadow,width=5)
            draw.line((16,16,21,21),fill=shine,width=2)
        else:
            draw.line((10,10,18,4),fill=shine,width=2)
            draw.rectangle((9,9,11,11),fill=edge)
            draw.rectangle((2,11,4,13),fill=shine)
    elif name in ('panels','keyboard','bars','info','map','controls'):
        draw.rounded_rectangle((2,3,21,20),radius=2,fill=shadow,outline=edge,width=1)
        draw.line((4,4,18,4),fill=shine,width=1)
        if name=='bars':
            for x,top in ((5,13),(10,8),(15,10)):
                draw.rectangle((x,top,x+2,17),fill=base)
                draw.line((x,top,x+2,top),fill=shine)
        elif name=='panels':
            draw.rectangle((5,7,10,17),fill=base)
            draw.rectangle((12,7,18,10),fill=shine)
            draw.rectangle((12,12,18,17),fill=edge)
        elif name=='keyboard':
            for y in (8,11):
                for x in range(5,18,4):
                    draw.rectangle((x,y,x+1,y+1),fill=shine)
            draw.line((7,16,16,16),fill=base,width=2)
        elif name=='controls':
            for y,x in ((8,8),(12,14),(16,10)):
                draw.line((5,y,18,y),fill=base,width=1)
                draw.rectangle((x-1,y-1,x+1,y+1),fill=shine)
        elif name=='map':
            draw.line((5,15,9,8,13,15,17,8),fill=base,width=2)
            draw.rectangle((13,12,15,14),fill=shine)
        else:
            draw.rectangle((11,7,12,8),fill=shine)
            draw.rectangle((11,10,12,17),fill=edge)
    elif name=='pause':
        for x in (6,13):
            draw.rectangle((x,4,x+4,19),fill=base,outline=shadow)
            draw.line((x+1,5,x+1,17),fill=shine)
    elif name in ('forward','back','down','cursor'):
        points = ((4,3),(19,12),(4,21))
        if name=='back':
            points = tuple((23-x,y) for x,y in points)
        if name=='down':
            points = tuple((y,x) for x,y in points)
        if name=='cursor':
            points = ((4,2),(19,14),(13,15),(15,21),(11,22),(9,16),(4,20))
        draw.polygon(points,fill=base,outline=shadow)
        draw.line(points[:2],fill=shine,width=2)
    elif name=='cycle':
        draw.arc((2,3,21,22),24,320,fill=shadow,width=5)
        draw.arc((3,3,21,21),22,318,fill=base,width=4)
        draw.arc((3,3,21,21),145,275,fill=edge,width=2)
        draw.arc((3,3,21,21),183,260,fill=shine,width=1)
        draw.polygon(((23,12),(23,0),(11,9)),fill=shadow)
        draw.polygon(((21,10),(21,3),(15,8)),fill=edge)
        draw.line((16,8,21,3),fill=shine,width=1)
    elif name=='link':
        draw.arc((2,3,20,21),35,315,fill=edge,width=3)
        draw.polygon(((14,3),(22,3),(22,10)),fill=shine)
        draw.ellipse((8,9,16,16),outline=base,width=2)
    elif name=='lock':
        draw.arc((7,2,17,15),175,365,fill=shine,width=2)
        draw.rounded_rectangle((4,10,20,21),radius=2,fill=base,outline=edge)
        draw.rectangle((11,13,12,17),fill=shadow)
    else:
        draw.polygon(((12,1),(15,8),(22,9),(17,14),(18,22),(12,18),(6,22),(7,14),(2,9),(9,8)),
                     fill=base,outline=shadow)
        draw.polygon(((12,3),(10,9),(4,10),(12,12)),fill=shine)
        draw.polygon(((12,3),(14,9),(20,10),(12,12)),fill=edge)
        draw.polygon(((12,12),(8,15),(7,20),(12,17)),fill=edge)
        draw.line((12,12,12,17),fill=shadow,width=1)
    return art


class CaptionArt:
    def __init__(self,root):
        self.root = root
        self.bitmaps = OrderedDict()
        self.sources = {}
        self.faces = {}

    def _photo(self,key,render):
        factor = getattr(self.root, '_software_scale_factor', 1.)
        key = (factor, key)
        if key not in self.bitmaps:
            original = render()
            pixels = original.resize((max(1,round(original.width*factor)),max(1,round(original.height*factor))),Image.Resampling.NEAREST) if factor != 1. else original
            photo = ImageTk.PhotoImage(pixels,master=self.root)
            photo._software_base_pixels = original
            photo._software_pixels = pixels
            photo._software_factor = factor
            self.bitmaps[key] = photo
            if len(self.bitmaps)>320:
                self.bitmaps.popitem(last=False)
        self.bitmaps.move_to_end(key)
        return self.bitmaps[key]

    def _source(self,name):
        if name not in self.sources:
            sprite = None
            icon = SPRITES.get(name, name)
            if icon in ICON_KEYS:
                sprite = REGISTRY.image('style_3',icon)
            self.sources[name] = sprite if sprite is not None else _draw_symbol(name)
        return self.sources[name]

    def _icon(self,name,color,pixels,on):
        source = self._source(name)
        source = source.crop(source.getchannel('A').getbbox())
        scale = min(pixels/source.width,pixels/source.height)
        shade = ImageOps.grayscale(source)
        low = '#141528' if on else '#1a2031'
        high = mix(color,'#ffffff',.58) if on else mix(color,'#c0cde1',.28)
        tones = ImageOps.colorize(shade,low,high,mid=color,blackpoint=18,midpoint=148,whitepoint=240)
        tones.putalpha(source.getchannel('A'))
        return tones.resize((max(1,round(source.width*scale)),max(1,round(source.height*scale))),Image.Resampling.NEAREST)

    def _badge(self,caption,accent,on):
        font_home = Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
        if 'key' not in self.faces:
            try:
                self.faces['key'] = ImageFont.truetype(str(font_home/'consola.ttf'),13)
            except OSError:
                self.faces['key'] = ImageFont.load_default()
        font = self.faces['key']
        width = max(21,round(font.getlength(caption))+13)
        image = Image.new('RGBA',(width,21))
        draw = ImageDraw.Draw(image)
        fill = mix('#10162a',accent,.27 if on else .15)
        edge = mix('#10162a',accent,.79 if on else .58)
        draw.rounded_rectangle((0,0,width-1,20),radius=3,fill=fill,outline=edge)
        draw.text((width//2,10),caption,fill=mix(accent,'#ffffff',.17),font=font,anchor='mm')
        return image

    def _combine(self,name,color,pixels,on,hotkey,dot):
        mark = None
        if name:
            mark = self._icon(name,color,pixels,on)
        elif dot:
            mark = Image.new('RGBA',(12,12))
            draw = ImageDraw.Draw(mark)
            draw.ellipse((1,1,10,10),fill=color if on else None,outline=color,width=1)
            if on:
                draw.rectangle((3,3,4,4),fill=mix(color,'#ffffff',.45))
        badge = self._badge(hotkey,color,on) if hotkey else None
        mark_width = (max(pixels if name else 12,mark.width)+6) if mark else 0
        width = mark_width+(badge.width+5 if badge else 0)
        height = max(pixels,21 if badge else 0)
        image = Image.new('RGBA',(max(1,width),height))
        if mark:
            image.alpha_composite(mark,((mark_width-6-mark.width)//2,(height-mark.height)//2))
        if badge:
            image.alpha_composite(badge,(mark_width,(height-badge.height)//2))
        return image

    def icon(self,mark,pixels=17,color='#f0b429',on=True,hotkey=''):
        name = resolve_mark(mark)
        return self._photo((name,color,pixels,on,hotkey,False),lambda:self._combine(name,color,pixels,on,hotkey,False))

    def state(self,color,on,mark='',hotkey=''):
        name = resolve_mark(mark)
        return self._photo((name,color,18,on,hotkey,not name),lambda:self._combine(name,color,18,on,hotkey,not name))
