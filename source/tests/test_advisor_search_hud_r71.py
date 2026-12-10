"""Actual on-demand HUD controls, finite phonetics and identity-safe search."""
import ast
from pathlib import Path
import struct
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
import tkinter as tk

from advisor_hud import draw_search_button,detail_sections,panel_geometry
from advisor_model import filtered_locations
from advisor_reader import farm_component,farm_snapshot
from map_search import rank_locations,terms,score,normalize
from hud_support import RetainedHUDCanvas

ROOT=Path(__file__).resolve().parents[1]


def roster():
    names=('农庄','马厩','流民营','居民屋','工匠工具铺','弓箭铺','镰刀铺','隐士屋','王城','面包房／酿造塔','城墙 ·Lv.3','城墙 ·Lv.4')
    return dict(_scope=(1,2),bounds=(-100,100),player_x=0.,_targets=tuple((i+1,name,float(i*3+1),i+100) for i,name in enumerate(names)))


@pytest.mark.parametrize('query,expected',(
    ('nz','农庄'),('NZ','农庄'),('nongzhuang','农庄'),('nongzuang','农庄'),('nongzhuagn','农庄'),('农装','农庄'),
    ('mj','马厩'),('majiu','马厩'),('lmy','流民营'),('nmy','流民营'),('难民','流民营'),
    ('jmw','居民屋'),('居民室','居民屋'),('hammer','工匠工具铺'),('锤子','工匠工具铺'),
    ('gjp','弓箭铺'),('农具','镰刀铺'),('ysw','隐士屋'),('影视屋','隐士屋'),('wc','王城'),
    ('大本营','王城'),('bakery','面包房／酿造塔'),('城墙','城墙 ·Lv.3'),('ｎｚ','农庄'),('n o n g z h u a n g','农庄'),
))
def test_fuzzy_queries_rank_expected_identity_first(query,expected):
    rows=filtered_locations(roster(),{},query)
    assert rows and rows[0]['name']==expected


def test_relevance_precedes_distance_but_duplicates_keep_exact_native_identity():
    nav=roster();nav['_targets']+=((44,'农庄',90.,544),)
    rows=filtered_locations(nav,{},'农庄')
    assert [r['target'][0] for r in rows]==[1,44]
    assert rows[0]['scope']==nav['_scope']
    assert len(filtered_locations(nav,{},'zzzyxxxnonsense'))==0
    assert not filtered_locations(nav,{'map_master':False},'nz')
    assert not filtered_locations(nav,{'map_categories':('坐骑',)},'nz')
    assert not filtered_locations(dict(nav,explored_ranges=((-3,0),)),{'map_fog':True},'农庄')


def test_search_cache_is_bounded_and_build_dictionary_is_not_runtime_dependency():
    for i in range(1100):score('n'+str(i),'农庄','Farm')
    assert score.cache_info().currsize<=1024 and terms.cache_info().currsize<=512
    module=(ROOT/'map_search.py').read_text(encoding='utf-8')
    assert 'import pypinyin' not in module and 'threading' not in module
    assert normalize('ＮＺ ①')=='nz1'


def test_instance_suffix_sharing_keeps_exact_numbered_name_and_all_locations():
    nav=dict(_scope=(1,2),bounds=(-100,100),player_x=0.,
        _targets=((1,'农庄',4.,101),(2,'农庄2',2.,102),(3,'农庄20',1.,103)))
    assert [r['target'][0] for r in filtered_locations(nav,{},'农庄2')]==[2,3]
    assert filtered_locations(nav,{},'农庄')[0]['target'][0]==1
    assert {r['target'][0] for r in filtered_locations(nav,{},'nz')}=={1,2,3}


@pytest.mark.parametrize('collapsed',(False,True))
def test_search_control_uses_original_band_and_no_duplicate_hitbox(ui_root,collapsed):
    c=RetainedHUDCanvas(ui_root)
    try:
        for _ in range(60):
            c.begin_frame();draw_search_button(c,1280,720,24 if collapsed else 302,'Microsoft YaHei UI',(1,2),collapsed);c.end_frame()
            boxes=c._map_hitboxes
            assert len(boxes)==1 and boxes[0][4][4]=='search'
            assert 0<=boxes[0][0]<boxes[0][2]<=1280 and 720-(24 if collapsed else 302)-2<=boxes[0][1]
        c.begin_frame();draw_search_button(c,1280,720,0,'Microsoft YaHei UI',(1,2));c.end_frame()
        assert not c._map_hitboxes
        assert all(c.itemcget(i,'state')=='hidden' for i in c.find_all())
    finally:c.destroy()


@pytest.mark.parametrize('rect',((10,0,0,640,360),(10,-1920,20,1920,1080),(10,1920,0,2560,1440)))
def test_hud_popup_geometry_stays_in_game_monitor(rect):
    w,h,x,y=panel_geometry(rect)
    assert rect[1]<=x<x+w<=rect[1]+rect[3]
    assert rect[2]<=y<y+h<=rect[2]+rect[4]


class FarmImage:
    def __init__(self,stable=False,count=4):
        self.shapes={100:dict(isStable=0x20,maxFarmlands=0x24,stabledSteeds=0x60,
                            maxNumSteeds=0x30,**{'<farmlands>k__BackingField':0x58})}
        self.values={100+0x20:bytes([int(stable)]),100+0x24:struct.pack('<i',6),
            100+0x30:struct.pack('<i',3),100+0x58:struct.pack('<Q',300),100+0x60:struct.pack('<Q',300)}
        self.count=count
    def fields(self,obj):return self.shapes.get(obj,{})
    def read_mem(self,at,size):return self.values.get(at,b'')[:size]


@pytest.mark.parametrize('stable',(False,True))
def test_farm_and_biome_subclass_keep_real_counts_not_missing_zero(monkeypatch,stable):
    f=FarmImage(stable,2)
    monkeypatch.setattr('advisor_reader.job_collection',lambda *args:tuple(range(f.count)))
    assert farm_component(f,101,{'AthenaFarmhouse':100})==100
    value=farm_snapshot(f,f,100)
    assert value['count']==2 and value['capacity']==(3 if stable else 6)
    assert value['stable']==stable
    f.shapes[100].pop('stabledSteeds' if stable else '<farmlands>k__BackingField')
    value=farm_snapshot(f,f,100)
    assert value['count'] is None
    text='\n'.join(v for _,v in detail_sections(dict(name='马厩' if stable else '农庄',x=0.,farm=value),{}))
    assert '? / ' in text


def test_main_keeps_original_teleport_and_dormant_detail_only_activates_from_explicit_ui():
    tree=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
    methods={n.name:n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)}
    loop=ast.unparse(methods['hotkey_listener_loop'])
    # R72 queues the explicit Ctrl+I edge with its current scene identity so a
    # delayed Tk callback cannot open details after switching saves.
    assert "queue_advisor_action('details')" in loop and '0x49' not in loop # ast renders decimal key 73
    advisor=ast.parse((ROOT/'advisor_ui.py').read_text(encoding='utf-8'))
    dispatch=next(n for n in ast.walk(advisor) if isinstance(n,ast.FunctionDef) and n.name=='_advisor_dispatch')
    dispatch_source=ast.unparse(dispatch)
    assert 'scope != self._advisor_context()' in dispatch_source
    assert 'self.toggle_advisor_details()' in dispatch_source
    assert 'map_teleport_action' in loop and 'GetDoubleClickTime' in loop and "'search'" in loop
    controls=ast.unparse(ast.parse((ROOT/'advisor_ui.py').read_text(encoding='utf-8')))
    method=next(n for n in ast.walk(ast.parse(controls)) if isinstance(n,ast.FunctionDef) and n.name=='build_advisor_controls')
    assert 'open_advisor_search' not in ast.unparse(method) and 'open_advisor_details' not in ast.unparse(method)


def test_frontline_layer_has_no_read_when_off_and_reuses_visible_map(monkeypatch):
    from advisor_reader import frontline_enemy_snapshot
    game=NS();called=Mock(side_effect=AssertionError('unexpected enemy read'))
    monkeypatch.setattr('entity_hud.map_enemy_positions',called)
    assert frontline_enemy_snapshot(game,{},False)==()
    status={'navigation':dict(bounds=(-100,100),enemies=((-95.,False),))}
    assert frontline_enemy_snapshot(game,status,True)==((-95.,False),)
    assert not called.called


def test_frontline_when_map_power_off_reuses_shared_enemy_reader_at_two_hz(monkeypatch):
    from advisor_reader import frontline_enemy_snapshot
    scene=[(1,2)];game=NS(pid=9,scene_identity=lambda:scene[0],get_managers_inst=lambda:100,read_ptr=lambda _:200)
    called=Mock(return_value=((-95.,False),));monkeypatch.setattr('entity_hud.map_enemy_positions',called)
    assert frontline_enemy_snapshot(game,{},True,False,10)==((-95.,False),)
    assert frontline_enemy_snapshot(game,{},True,False,10.2)==((-95.,False),)
    assert called.call_count==1 and not hasattr(game,'_navigation')
    scene[0]=(3,4);frontline_enemy_snapshot(game,{},True,False,10.3)
    assert called.call_count==2
    frontline_enemy_snapshot(game,{},False);assert game._advisor_front_enemies is None
