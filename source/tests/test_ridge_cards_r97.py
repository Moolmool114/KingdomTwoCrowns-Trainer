from dataclasses import replace
import tkinter as tk
from types import SimpleNamespace

import pytest

from building_card_hud import DEFAULT_CARD_OPTIONS, PALETTES, card_options, draw_ridge_cards, terrain_band
from context_hud import ContextCues, build_card_controls, building_cards
from hud_support import RetainedHUDCanvas
from payment_hud import overlaps
from test_building_cards_r96 import nearby_buildings
from test_context_cues_r92 import fake_game, payable, view_status


def render(canvas,status,walls=(),jobs=(),theme='medieval',options=DEFAULT_CARD_OPTIONS,scale=1.,width=1150,height=900):
    canvas.begin_frame()
    result=draw_ridge_cards(canvas,status,building_cards(status,walls,jobs),width,height,height-30,
                            'Microsoft YaHei UI',scale,theme,options)
    canvas.end_frame()
    return result


@pytest.mark.parametrize('language',['zh','en'])
@pytest.mark.parametrize('scale',[1.,1.5,2.])
def test_long_hermit_names_and_health_fit_the_same_card_at_real_font_bounds(ui_root,monkeypatch,language,scale):
    monkeypatch.setattr('ui_language._locale',language)
    wall,_,upgrade,hermit,_ = nearby_buildings()
    hermit = dict(hermit,names=('弩炮隐士','面包隐士','军队隐士'))
    state = dict(cam_w=32,cam_min_x=-16,_terrain_band=(.53,.70),
                 upgrade_cues=(upgrade,),hermit_cues=(hermit,))
    canvas=RetainedHUDCanvas(ui_root,width=1150,height=900)
    try:
        painted,(card,) = render(canvas,state,(wall,),scale=scale)
        assert painted=={id(wall)}
        top,base=terrain_band(state,900,870)
        assert top<=card[1] and card[3]<=base
        labels = []
        for tag in ('building_card_title','building_card_value','building_upgrade','building_card_hermit'):
            for item in canvas.find_withtag(tag):
                bbox=canvas.bbox(item)
                assert all(a<=b for a,b in zip((card[0],card[1],bbox[2],bbox[3]),
                                               (bbox[0],bbox[1],card[2],card[3])))
                if tag=='building_card_hermit':labels.append(canvas.itemcget(item,'text'))
        from ui_language import tr
        assert all(tr(name) in ' '.join(labels) for name in hermit['names'])
    finally:canvas.destroy()


def test_card_moves_along_ridge_to_avoid_actual_farm_plots_even_with_map_off(ui_root):
    state = dict(cam_w=24,cam_min_x=-12,_terrain_band=(.56,.65),ridge_farms=(-.4,.55),
                 upgrade_cues=(dict(uid=42,x=0.,_ridge_x=0.,_title='农舍建设点',label='Lv.1',
                                    state='ready',price=3,currency=0),))
    canvas=RetainedHUDCanvas(ui_root)
    try:
        _,(box,)=render(canvas,state,width=960,height=900)
        top,base=terrain_band(state,900,870)
        assert top<=box[1]<box[3]<=base
        assert not overlaps(box,((12-.82)*40,top,(12+.97)*40,base))
        assert canvas.find_withtag('building_card_pin')
    finally:canvas.destroy()


def test_opacity_fields_themes_and_selected_player_are_independent(ui_root):
    wall,_,upgrade,hermit,job=nearby_buildings()
    state = dict(cam_w=24,cam_min_x=-12,_terrain_band=(.55,.69),player=1,
                 upgrade_cues=(upgrade,),hermit_cues=(hermit,),building_occlusion=((2,upgrade['uid'],5001),))
    canvas=RetainedHUDCanvas(ui_root)
    try:
        opt=replace(DEFAULT_CARD_OPTIONS,hide_on_interact=True,opacity=50)
        painted,boxes=render(canvas,state,(wall,),(job,),theme='shogun',options=opt)
        background,=canvas.find_withtag('building_card')
        assert canvas.itemcget(background,'fill')==PALETTES['shogun'][0]
        assert canvas.itemcget(background,'stipple')=='gray50'
        assert painted=={id(wall),id(job)} and len(boxes)==1
        assert render(canvas,dict(state,player=2),(wall,),(job,),options=opt)==(set(),[])
        opt=replace(opt,opacity=0,hide_on_interact=False,fields=frozenset(('hermit',)))
        painted,boxes=render(canvas,dict(state,player=2),(wall,),(job,),options=opt)
        assert not painted and len(boxes)==1 and not canvas.bbox('building_card')
        assert canvas.bbox('building_card_hermit') and not canvas.bbox('building_card_value')
        assert not canvas.bbox('building_upgrade') and not canvas.bbox('building_card_work')
    finally:canvas.destroy()


def test_interaction_probe_is_opt_in_and_drops_old_targets_on_scene_change(monkeypatch):
    game=fake_game()
    obj=payable(game)
    native=game.read_ptr(obj+0x10)
    game.ptr(native+0x20,10024)
    s=ContextCues()
    assert s.read(game,view_status(),hide=False,now=1.)=={}
    assert s.read(game,view_status(),hide=True,now=1.)['building_occlusion']==((1,obj,10024),)
    game._scene_generation+=1
    game.ptr(game.player+0x278,0)
    assert s.read(game,view_status(),hide=True,now=1.01)['building_occlusion']==()
    assert s.read(game,view_status(),hide=False,now=1.02)=={}


def test_settings_keep_existing_preferences_and_allow_an_empty_selection(ui_root):
    stored={'theme':'shogun'}
    owner=SimpleNamespace(overlay=SimpleNamespace(),building_card_options=card_options(None),
        _load_user_preferences=lambda:dict(stored),_save_user_preferences=stored.update)
    pane=build_card_controls(owner,ui_root)
    try:
        def descend(widget):
            for child in widget.winfo_children():
                yield child
                yield from descend(child)
        items={widget.cget('text'):widget for widget in descend(pane)
               if isinstance(widget,(tk.Radiobutton,tk.Checkbutton))}
        assert not owner.building_card_options.hide_on_interact
        items['0%'].invoke()
        items['交互避让时隐藏'].invoke()
        for label in ('名称与等级','耐久','卡内进度','下级目标','费用与限制','隐士改造'):
            items[label].invoke()
        assert stored['theme']=='shogun'
        assert owner.overlay.building_card_options==card_options(stored['building_card'])
        assert stored['building_card']==dict(opacity=0,hide_on_interact=True,fields=[])
    finally:pane.destroy()
