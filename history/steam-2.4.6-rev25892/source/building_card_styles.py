"""Bundled building-card designs and the appearance portion of user preferences."""
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import sys

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'assets/building_cards'
CAMPAIGNS = ('medieval', 'shogun', 'dead_lands', 'norse_lands', 'call_of_olympus')
BLOOD_MOON = 'olympus_blood_moon'
PHARAOH_LANDS = 'pharaoh_lands'
MATERIALS = dict(zip(CAMPAIGNS, ('欧洲经典', '幕府时代', '死亡之地', '北欧深处', '奥林匹斯')))
MATERIALS[BLOOD_MOON] = '奥林匹斯 · 血月'
MATERIALS[PHARAOH_LANDS] = '法老之地'
HYDROGEN_TWO_NAMES = dict(zip(CAMPAIGNS, ('锻铁橡木', '黑漆包铜', '哥特暗石', '卢恩霜木', '青铜大理石')))
TYPEFACES = {'noto_sans': '清晰黑体', 'huangyou': '碑刻展示体', 'noto_serif': '典雅衬线体', 'kuaile': '圆润手绘体'}
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


@dataclass(frozen=True, slots=True)
class Skin:
    key: str
    family: str
    name: str
    shape: str
    blend: str = 'bayer'

    @property
    def materials(self):
        if self.family in ('classic', 'native'):
            return (*CAMPAIGNS, PHARAOH_LANDS)
        return (*CAMPAIGNS, BLOOD_MOON) if self.family == 'opus' else CAMPAIGNS


FAMILIES = {
    'classic': '王国旧绘', 'native': '铜铭手作',
    'hydrogen_one': '轻氢浮纹', 'hydrogen_two': '双氢铆刻',
    'agon': '竞技纹章', 'opus': '终章层木',
}
SKINS = {skin.key: skin for skin in (
    Skin('classic','classic',FAMILIES['classic'],'classic'),
    Skin('native_plaque','native','旧铜边薄木铭牌','plaque'),
    Skin('h1_feathered','hydrogen_one','无框羽化','feathered'),
    Skin('h1_carved','hydrogen_one','残缺木石碑','carved'),
    Skin('h1_minimal','hydrogen_one','极简微标条','minimal'),
    Skin('h2_plaque','hydrogen_two','铆钉木石铭牌','plaque','alpha'),
    Skin('h2_banner','hydrogen_two','微光横梁','banner','alpha'),
    Skin('h2_slim','hydrogen_two','田埂超窄单行槽','slim','alpha'),
    Skin('agon_plaque','agon','徽章铆钉铭牌','crest'),
    Skin('opus_planks','opus','田埂错层木牌','planks','alpha'),
)}


@dataclass(frozen=True, slots=True)
class CardAppearance:
    style: str = 'classic'
    material: str = 'auto'
    agon_face: str = 'noto_sans'
    agon_size: int = 16
    agon_stroke: str = 'thick'

    @property
    def skin(self):
        return SKINS[self.style]

    def campaign_material(self, campaign, blood_moon=False):
        if self.material != 'auto':
            return self.material
        if self.skin.family == 'opus' and campaign == 'call_of_olympus' and blood_moon:
            return BLOOD_MOON
        return campaign if campaign in self.skin.materials else CAMPAIGNS[0]

    def preference(self):
        return dict(style=self.style, material=self.material,
                    agon=dict(face=self.agon_face,size=self.agon_size,stroke=self.agon_stroke))


def appearance_from(value):
    style = value.get('style')
    skin = SKINS.get(style, SKINS['classic']) if isinstance(style,str) else SKINS['classic']
    material = value.get('material')
    agon = value.get('agon')
    agon = agon if isinstance(agon,dict) else {}
    face, size, stroke = (agon.get(name) for name in ('face','size','stroke'))
    return CardAppearance(skin.key, material if material in skin.materials else 'auto',
                          face if isinstance(face,str) and face in TYPEFACES else 'noto_sans',
                          size if type(size) is int and size in (14,16,18) else 16,
                          stroke if stroke in ('standard','thick') else 'thick')


@lru_cache(maxsize=3)
def art_data(family):
    # The build includes a fixed, reviewed resource set. Preference input never
    # supplies directories, code, filenames or arbitrary fonts.
    if family not in ('hydrogen_one','hydrogen_two','agon','opus'):
        raise ValueError(family)
    with (ROOT / family / 'art.json').open(encoding='utf-8') as stream:
        return json.load(stream)


def bundled_files():
    for family in ('hydrogen_one','hydrogen_two','agon','opus'):
        group = ROOT / family
        yield group / 'art.json'
        yield from sorted(group.glob('*.png'))
    fonts = ROOT / 'fonts'
    yield fonts / 'sources.json'
    for stem in (*TYPEFACES,'jetbrains','fusion'):
        yield fonts / (stem+'.ttf')
        yield fonts / (stem+'-OFL.txt')
