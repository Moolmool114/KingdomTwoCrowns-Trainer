from types import SimpleNamespace as NS
from unittest.mock import Mock
import tkinter as tk
import pytest
from garrison_hud import GarrisonUI,wall_target,draw_garrison,card_hit
from hud_support import RetainedHUDCanvas
from hud_layout import Layout

def owner():
    ui=GarrisonUI();target=(100,'城墙 Lv.4',20.,'wall')
    ui.overlay=NS(hud_enabled=True,map_master_enabled=True,minimap_enabled=True,garrison_card=None)
    ui._campaign_options={'garrison':True};ui._advisor_context=lambda:(1,2,3,4)
    ui._latest_hud_status={'navigation':{'_scope':(1,2,3),'_targets':(target,)}}
    ui._advisor_epoch=0;ui._advisor_facts={'battle_counts':{'sample':1},'detail':{'old':1}}
    ui._advisor_alive=lambda top:False;ui._advisor_wake=Mock()
    return ui,target

def test_only_current_visible_wall_opens_and_close_preserves_battle():
    ui,t=owner();assert not ui.open_wall_garrison(t,(9,9,9))
    assert ui.open_wall_garrison(t,(1,2,3),50)
    assert ui.garrison_active() and ui.overlay.garrison_card['loading']
    ui.sync_garrison_card({'detail':{'target':t,'garrison':{'archers':9,'near_archers':4}}},True)
    assert ui.overlay.garrison_card['counts']['archers']==9
    ui.close_garrison();assert ui._advisor_facts=={'battle_counts':{'sample':1}}
    assert ui.overlay.garrison_card is None

@pytest.mark.parametrize('reason',('option','map','scene','removed'))
def test_scope_and_switches_clear_wall_card(reason):
    ui,t=owner();ui.open_wall_garrison(t,(1,2,3))
    if reason=='option':ui._campaign_options['garrison']=False
    elif reason=='map':ui.overlay.map_master_enabled=False
    elif reason=='scene':ui._advisor_context=lambda:(1,2,4,4)
    else:ui._latest_hud_status['navigation']['_targets']=()
    ui.sync_garrison_card({},True)
    assert ui.overlay.garrison_card is None and not ui.garrison_active()

def test_wall_filter_does_not_accept_towers():
    for name in ('城墙 Lv.6','Wall Lv.6','Left Wall'):assert wall_target((1,name,0,0))
    for name in ('箭塔 Lv.6','Tower','农庄'):assert not wall_target((1,name,0,0))

def test_selected_wall_has_one_card_and_split_hit_uses_viewport_origin(ui_root):
    c=RetainedHUDCanvas(ui_root,width=1280,height=720);c._hud_layout=Layout();c._viewport_geometry=(0,720,1280,720)
    data=dict(name='城墙 Lv.6',anchor_x=200,counts=dict(archers=12,near_archers=4,pikemen=2,near_pikemen=1,leaders=1,near_leaders=1))
    c.begin_frame();draw_garrison(c,data,1280,720,'Microsoft YaHei UI',map_height=200);c.end_frame()
    hit=c._garrison_card_hit;assert hit and hit['bounds'][3]<=520
    a,b,r,d=hit['close'];o=NS(canvas=None,_split_canvases={2:c})
    assert card_hit(o,(a+r)/2,(b+d)/2+720)=='close'
    ids=c.find_all();c.begin_frame();draw_garrison(c,data,1280,720,'Microsoft YaHei UI',200);c.end_frame()
    assert c.find_all()==ids
    c.begin_frame();draw_garrison(c,None,1280,720,'Microsoft YaHei UI',200);c.end_frame()
    assert c._garrison_card_hit is None
    c.destroy()
