"""Native card appearance coverage without a connected game."""
from dataclasses import replace
import ctypes as C
from ctypes import wintypes as W
from itertools import product
import tkinter as tk

import pytest
from PIL import Image

from building_card_composition import CardComposition
from building_card_hud import DEFAULT_CARD_OPTIONS, card_options, draw_ridge_cards
from building_card_styles import BLOOD_MOON, PHARAOH_LANDS, CardAppearance, SKINS, TYPEFACES
from building_card_themes import ART_BUDGET, TILES, _raster, layout_card
from crownwatch_ui.building_preview import FONT, draw_gallery_case, gallery_sample
from hud_support import RetainedHUDCanvas
from ui_language import set_language


@pytest.fixture(scope='module')
def root(ui_root):
    return ui_root


@pytest.mark.parametrize('style,material',[(s.key,v) for s in SKINS.values() for v in s.materials])
def test_every_style_and_material_uses_shared_painter(root,style,material):
    canvas=tk.Canvas(root,width=900,height=310)
    try:
        options=replace(DEFAULT_CARD_OPTIONS,appearance=CardAppearance(style,material))
        sample=gallery_sample('combined')
        status=dict(cam_min_x=-16.,cam_w=32.,_terrain_band=(.15,.90), player=1)
        replaced,boxes=draw_ridge_cards(canvas,status,(sample,),900,310,290,FONT,1.,'medieval',options)
        assert replaced=={id(sample['durability']),id(sample['work'])}
        assert len(boxes)==1
        assert 0<=boxes[0][0]<boxes[0][2]<=900
        assert card_options(options.preference())==options
    finally:
        canvas.destroy()


@pytest.mark.parametrize('face,size,stroke',list(product(TYPEFACES,(14,16,18),('standard','thick'))))
def test_agon_type_options_redraw_without_text_overflow(face,size,stroke):
    appearance=CardAppearance('agon_plaque','auto',face,size,stroke)
    sample=('Left front wall #12 · Lv. 4',(1293,1800,'wall'),0,
            ('Lv. 5','14',0,'money'),
            ('Archery Tower Hermit','饥荒后农舍变换工程长文字','Bread / Brewery Hermit'))
    layout=layout_card(sample,1.25,285,appearance.skin,appearance)
    assert 0<layout.width<=285 and layout.height>24
    image=_raster(layout,appearance.skin,'medieval',50,0)
    assert image.size==layout[:2]
    text=''.join(token.text for row,_ in layout.rows for token,_ in row)
    assert sample[-1][1] in text and '0%' in text and 'Lv. 5' in text


@pytest.mark.parametrize('selected',('h2_slim','opus_planks','native_plaque','classic'))
def test_zero_progress_and_hiding_keep_the_list_contract(root,selected):
    canvas=RetainedHUDCanvas(root)
    try:
        status=dict(cam_min_x=-16.,cam_w=32.,_terrain_band=(.35,.70),player=1)
        example=gallery_sample('work')
        example['work']['percent']=0
        settings=replace(DEFAULT_CARD_OPTIONS,fields=frozenset(('work',)),appearance=CardAppearance(selected))
        canvas.begin_frame()
        painted,_=draw_ridge_cards(canvas,status,(example,),900,310,270,FONT,1.,'medieval',settings)
        canvas.end_frame()
        assert painted=={id(example['work'])}
        canvas.begin_frame()
        painted,boxes=draw_ridge_cards(canvas,dict(status,building_occlusion=((1,1,None),)),
            (example,),900,310,270,FONT,1.,'medieval',replace(settings,hide_on_interact=True))
        canvas.end_frame()
        assert not painted and not boxes
    finally:
        canvas.destroy()


def test_preference_fallback_and_blood_moon():
    legacy=dict(opacity=25,fields=['title'],hide_on_interact=True)
    settings=card_options(legacy)
    assert settings.preference()==legacy
    assert card_options(dict(legacy,style=['invalid'],material=BLOOD_MOON))==settings
    opus=CardAppearance('opus_planks')
    assert opus.campaign_material('call_of_olympus',True)==BLOOD_MOON
    assert opus.campaign_material('call_of_olympus',False)=='call_of_olympus'
    assert opus.campaign_material('norse_lands',True)=='norse_lands'
    assert replace(opus,material=BLOOD_MOON).campaign_material('norse_lands')==BLOOD_MOON


@pytest.mark.parametrize('style',tuple(SKINS))
def test_pharaoh_auto_material_uses_actual_terrain_preview(root,style):
    canvas=tk.Canvas(root,width=630,height=180)
    try:
        options=replace(DEFAULT_CARD_OPTIONS,appearance=CardAppearance(style))
        assert options.appearance.campaign_material(PHARAOH_LANDS)==PHARAOH_LANDS
        _,boxes=draw_gallery_case(canvas,630,180,'healthy',PHARAOH_LANDS,options)
        assert len(boxes)==1 and len(canvas.find_all())>10
    finally:
        canvas.destroy()


def test_native_alpha_surfaces_are_retained_and_click_through(root):
    user=C.WinDLL('user32')
    user.GetAncestor.argtypes=(W.HWND,W.UINT)
    user.GetAncestor.restype=W.HWND
    user.GetWindowLongW.argtypes=(W.HWND,C.c_int)
    user.IsWindow.argtypes=(W.HWND,)
    user.GetWindowRect.argtypes=(W.HWND,C.POINTER(W.RECT))
    hwnd=user.GetAncestor(root.winfo_id(),2)
    layer=CardComposition(hwnd,(40,35))
    im=Image.new('RGBA',(64,32),(180,120,80,128))
    try:
        assert layer.show('a','surface',im,(50.,30.),'box')
        layer.end({'box':[-44,67,0]})
        surface=layer.surfaces['a']
        assert surface.position==(90,65)
        assert user.GetWindowLongW(surface.hwnd,-20)&0x80020==0x80020
        assert layer.move(20) and layer.move(222)
        rect=W.RECT()
        assert user.GetWindowRect(surface.hwnd,C.byref(rect))
        assert rect.left==157 and rect.top==65
        assert layer.uploads==1
        layer.begin()
        layer.end({})
        assert not user.IsWindow(surface.hwnd)
    finally:
        layer.close()


@pytest.mark.parametrize('style',('h2_plaque','opus_planks'))
def test_alpha_body_and_five_opacities(style):
    appearance=CardAppearance(style)
    sample=('箭塔',None,None,('Lv.6', '18', 0, 'money'),())
    layout=layout_card(sample,1.,310,appearance.skin,appearance)
    alpha_steps=[]
    for opacity in (0,25,50,75,100):
        image=_raster(layout,appearance.skin,'medieval',opacity,0)
        alpha_steps.append(max(value for value in image.getchannel('A').getdata()
                              if value<=opacity*255//100))
    assert alpha_steps[0]==0 and alpha_steps[-1]==255
    assert all(a<b for a,b in zip(alpha_steps,alpha_steps[1:]))


def test_short_preview_and_tile_budget(root):
    canvas=tk.Canvas(root,width=190,height=80)
    try:
        settings=replace(DEFAULT_CARD_OPTIONS,fields=frozenset(('title',)),
                         appearance=CardAppearance('h2_slim'))
        _,boxes=draw_gallery_case(canvas,190,80,'healthy','medieval',settings,small=True)
        assert len(boxes)==1 and TILES.bytes<=ART_BUDGET
    finally:
        canvas.destroy()
