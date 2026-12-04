"""Visible map numbers, grouped links, panning and native shop routing."""
import importlib.machinery
from pathlib import Path
from types import SimpleNamespace as NS
import threading
import tkinter as tk
import pytest
from basic_actions import BasicActions
from basic_ui import configs
from map_clock_hud import draw_navigation,MAP_MODE_LABELS
from map_interaction import MapPan,GroupLabel,draw_detail_popup,LEVEL_COLORS
from shop_catalog import shop_role,shop_stock
from workshop_runtime import WorkshopRuntime

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('name,item,role',[
    ('Shop Archer(Clone)','Tool Bow','bow'),('Shop Worker(Clone)','Tool Hammer','hammer'),
    ('Shop Farmer(Clone)','Tool Scythe','scythe'),('Tower Baker(Clone)','Bread','bread'),
    ('Shop Pike(Clone)','Tool Pike',None),('Shop Shield(Clone)','Shield',None)])
def test_shop_classifier_does_not_turn_unrelated_weapons_into_bows(name,item,role):
    assert shop_role(name,item)==role

def test_stock_excludes_picked_up_destroyed_and_other_scene_items():
    g=NS(read_ptr=lambda a:123 if a not in (3+0x10,) else 0,read_byte=lambda a:int(a==2+0x40))
    r=NS(fields=lambda obj:{'_items':0x50} if obj==100 else {'pickedUp':0x40})
    identities={1:(0,9),2:(0,9),3:(0,9),4:(0,10)}
    assert shop_stock(g,r,100,lambda *args:[1,2,3,4],9,identities.get)==1

def test_map_pan_clamps_resets_on_save_and_returns_to_monarch_after_idle():
    p=MapPan();data={'bounds':(-100,100),'player_x':0,'_scope':(1,2)}
    assert not p.move(data,1,1,1)
    assert p.move(data,2,1,1) and p.value(data,2)==35
    assert p.move(data,2,1,2) and p.value(data,3)==50
    assert p.value(data,10.1) is None
    p.move(data,2,-1,11)
    assert p.value(dict(data,_scope=(3,4)),12) is None

def test_group_popup_sits_above_original_text_and_each_name_links_to_its_object(ui_root):
    c=tk.Canvas(ui_root);c._map_hitboxes=[];scope=(1,2)
    targets=((11,'城墙',10,101),(22,'居民屋',20,202),(33,'农具铺',30,303))
    detail=GroupLabel('城墙 / 居民屋 / 农具铺',targets,(500,650))
    assert detail=='城墙 / 居民屋 / 农具铺'
    draw_detail_popup(c,dict(detail.payload,scope=scope),{'_scope':scope},1000,800,'Microsoft YaHei UI')
    assert len(c._map_hitboxes)==3
    assert all(b[3]<650 and b[4][4]=='single' and b[5]==scope for b in c._map_hitboxes)
    assert [b[4][0] for b in c._map_hitboxes]==[11,22,33]
    c.destroy()

@pytest.mark.parametrize('mode',tuple(MAP_MODE_LABELS))
def test_every_map_style_draws_color_for_level_recruitment_and_tool_stock(ui_root,mode):
    c=tk.Canvas(ui_root);data={'bounds':(-100,100),'player_x':0,'markers':[
        ('城墙',-60,'#AAAABB'),('流民营',0,'#99AA66'),('农具铺',60,'#88AACC')],
        'facility_levels':(('城墙',-60,3),),'camp_counts':((0,3),),'shop_stocks':((60,'scythe',2),),'_scope':(1,2)}
    draw_navigation(c,data,1200,600,'Microsoft YaHei UI',True,False,mode=mode,zoom=1,icon_layout='framed',background=False)
    tokens={c.itemcget(item,'text'):c.itemcget(item,'fill') for item in c.find_withtag('map_colored_token')}
    totals={c.itemcget(i,'text'):c.itemcget(i,'fill') for i in c.find_withtag('map_stock_totals')}
    assert tokens['Lv.3']==LEVEL_COLORS[3] and totals['可招募 3']=='#FFF06B' and totals['农具 2']=='#B8F18A'
    c.destroy()

def test_single_click_popup_target_reuses_identity_and_scene_validation(monkeypatch):
    main=importlib.machinery.SourceFileLoader('map_link_r37',str(ROOT/'KingdomTrainer.pyw')).load_module()
    scope=(1,2,3,4,5,6,7)
    import map_site_catalog
    monkeypatch.setattr(map_site_catalog,'native_site',lambda g,obj:(obj,8,'',b''))
    moves=[];g=NS(_workshop_lock=threading.RLock(),scene_identity=lambda:scope,is_gameplay_ready=lambda:True,
        read_ptr=lambda a:101,get_transform_x=lambda obj:10,teleport_monarch_to_x=lambda x:moves.append(x) or True)
    assert main.ProcessHooker.execute_map_teleport(g,(11,'城墙',10,101,'single'),scope)[0]
    assert moves==[10]
    assert not main.ProcessHooker.execute_map_teleport(g,(11,'城墙',10,101,'single'),(3,4))[0]
    assert moves==[10]

def test_fps_normalizes_false_flag_with_visible_serialized_panel_once():
    r=WorkshopRuntime.__new__(WorkshopRuntime);r.debug=123;r._scene_scope=(1,2);r.refresh_scene=lambda:None
    r.ptr=lambda a:456;r.refresh_camera=lambda:None;calls=[]
    r.core=NS(Core_IsValidPtr=lambda _:True,Core_BindDebugTools=lambda _:1)
    r._apply_fps_visibility=lambda obj,desired:calls.append((obj,desired))
    assert r.ensure_debug()==123 and calls==[(123,False)]
    r.ensure_debug();assert len(calls)==1
    r.set_fps_panel(True);assert calls[-1]==(123,True)
    r._scene_scope=(3,4);r.ensure_debug();assert calls[-1]==(123,True)
    r.set_fps_panel(False);assert calls[-1]==(123,False)

def test_new_action_shortcuts_have_unique_exact_modifier_sets():
    rows=configs();bindings=[(row['vk'],frozenset(row['modifiers'])) for row in rows if row['vk'] is not None]
    assert len(bindings)==len(set(bindings))
    values={row['id']:row['hotkey_name'] for row in rows}
    assert values['remote_house']=='Shift+F5' and values['remote_scythe']=='Alt+F6' and values['remote_bread']=='Ctrl+Shift+F6'

def test_large_group_popup_pages_full_names_with_bounded_click_regions(ui_root):
    scope=(1,2);targets=tuple((i,'升级农具铺与居民屋'+str(i),i,100+i) for i in range(60))
    popup=dict(GroupLabel('all',targets,(220,460)).payload,scope=scope)
    seen=set();page=0
    while True:
        c=tk.Canvas(ui_root);c._map_hitboxes=[];popup['page']=page
        draw_detail_popup(c,popup,{'_scope':scope},480,500,'Microsoft YaHei UI')
        boxes=c._map_hitboxes
        assert all(0<=b[0]<b[2]<=480 and 0<=b[1]<b[3]<=500 for b in boxes)
        seen.update(b[4][0] for b in boxes if b[4][4]=='single')
        texts=[c.itemcget(i,'text') for i in c.find_withtag('map_popup_link')]
        assert all('…' not in t and '...' not in t for t in texts)
        next_page=[b[4][1] for b in boxes if b[4][4]=='page' and b[4][1]>page]
        c.destroy()
        if not next_page:break
        page=next_page[0]
    assert seen==set(range(60))

def test_shop_stock_and_recruits_do_not_hide_facility_level(ui_root):
    c=tk.Canvas(ui_root)
    data={'bounds':(-100,100),'player_x':0,'markers':[('居民屋',-60,'#AA99CC'),('箭塔',60,'#99BBCC')],
        'facility_levels':(('居民屋',-60,3),('箭塔',60,7)),'camp_counts':((-60,2),),
        'shop_stocks':((60,'bread',4),),'_scope':(1,2)}
    draw_navigation(c,data,1200,600,'Microsoft YaHei UI',True,False,mode='icons',zoom=1,icon_layout='framed',background=False)
    tokens={c.itemcget(i,'text') for i in c.find_withtag('map_colored_token')}
    assert {'Lv.3','Lv.7'}<=tokens
    totals={c.itemcget(i,'text') for i in c.find_withtag('map_stock_totals')}
    assert {'可招募 2','面包 4'}<=totals
    c.destroy()

def test_color_layout_cache_reuses_font_measurements(ui_root,monkeypatch):
    from map_interaction import draw_colored_label,label_font
    c=tk.Canvas(ui_root)
    draw_colored_label(c,50,50,'城墙 Lv.3','Microsoft YaHei UI',14,'white')
    face=label_font(c,'Microsoft YaHei UI',14)
    monkeypatch.setattr(face,'measure',lambda text:pytest.fail('repeated font measurement'))
    draw_colored_label(c,70,50,'城墙 Lv.3','Microsoft YaHei UI',14,'white')
    c.destroy()
