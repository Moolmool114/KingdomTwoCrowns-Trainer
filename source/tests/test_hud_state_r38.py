"""Actual state observation, camera scroll timing, disjoint text and popup input."""
import importlib.machinery
from pathlib import Path
from types import SimpleNamespace as NS
import tkinter as tk
import pytest
from feature_status import native_stamina,native_wall_state,query_features,FeatureStatusUI
from hud_viewports import refresh_projection
from map_interaction import draw_colored_label,popup_input
from feature_memory_ui import FeatureMemoryUI

ROOT=Path(__file__).resolve().parents[1]

def game():
    values={2000:b'\1'};flags={1:False,6:True}
    r=NS(class_name=lambda obj:'Player',fields=lambda obj:{'DebugInfiniteStamina':0})
    g=NS(pid=1,module_base=100000,h_process=1,_process_generation=1,fingerprint_report=None,
        _get_workshop_runtime=lambda:r,scene_identity=lambda:(10,20,30,40,50,60,70),is_gameplay_ready=lambda:True,
        read_ptr=lambda at:{40:1000,1000+0xB8:2000}.get(at,0),read_mem=lambda at,n:values.get(at),
        write_byte=lambda at,value:values.update({at:bytes([value])}) or True)
    g.core=NS(Core_GetCheat=lambda code:int(flags.get(code,False)),Core_IsAttached=lambda:True,
        Core_SetCheat=lambda code,value:flags.update({code:bool(value)}) or 1)
    return g,values,flags

def configs():return [{'id':'infinite_stamina','cheat_id':1},{'id':'invulnerable_walls','cheat_id':6},
    {'id':'full_coins','action_currency':0}]

def test_detects_native_stamina_without_our_hooks_and_does_not_write():
    g,values,flags=game();g.write_byte=lambda *args:pytest.fail('poll wrote game memory')
    assert native_stamina(g) is True and not flags[1]
    states=query_features(g,configs())['states']
    assert states['infinite_stamina'] and states['invulnerable_walls'] and 'full_coins' not in states

def test_explicit_stamina_off_clears_both_routes_and_next_poll_reports_off():
    m=importlib.machinery.SourceFileLoader('state_r38_main',str(ROOT/'KingdomTrainer.pyw')).load_module()
    g,values,flags=game();flags[1]=True
    assert m.ProcessHooker.set_cheat(g,1,False)
    assert values[2000]==b'\0' and not flags[1]
    assert not query_features(g,configs())['states']['infinite_stamina']

def test_native_wall_export_is_a_slot_and_external_on_is_detected():
    g,values,flags=game();flags[6]=False
    old=g.read_ptr;g.core.Core_GetWallClassPtr=lambda:5000
    g.read_ptr=lambda p:{5000:6000,6000+0xB8:7000,6000+0x10:8000}.get(p,old(p))
    g._get_workshop_runtime().text=lambda p:'Wall';values[7000]=b'\1'
    assert native_wall_state(g) is True
    assert query_features(g,configs())['states']['invulnerable_walls']

def test_state_display_updates_only_on_change_and_discards_stale_results():
    g,_,_=game();paints=[]
    owner=NS(hooker=g,cheat_states={'infinite_stamina':False},update_cheat_ui=paints.append)
    result=query_features(g,configs());FeatureStatusUI.finish_feature_status(owner,result)
    assert owner.cheat_states['infinite_stamina'] and paints==['infinite_stamina']
    FeatureStatusUI.finish_feature_status(owner,result);assert len(paints)==1
    g._feature_revision=1;result['states']['infinite_stamina']=False
    FeatureStatusUI.finish_feature_status(owner,result);assert owner.cheat_states['infinite_stamina']

def test_draw_time_projection_uses_fresh_scroll_without_moving_world_or_snapshot():
    status={'_projection_process':(1,100,2),'cam_x':0,'views':(
        {'player':1,'cam_x':0,'cam_w':20,'_camera':10,'_camera_native':11},
        {'player':2,'cam_x':100,'cam_w':40,'_camera':20,'_camera_native':21}),
        'on_screen_structures':[{'x':8,'hp':100}]}
    centers={10:2,20:103};g=NS(h_process=1,pid=1,module_base=100,_process_generation=2,
        read_ptr=lambda p:{26:11,36:21}.get(p,0),get_transform_x=centers.get)
    projected=[]
    for center in (2,2.5,3,3.5):
        centers[10]=center;current=refresh_projection(g,status)
        projected.append((8-current['cam_min_x'])/20*1000)
        assert current['views'][1]['cam_x']==103 and status['cam_x']==0
    assert projected==sorted(projected,reverse=True) and len(set(projected))==4
    g._process_generation=3;assert refresh_projection(g,status) is None

@pytest.mark.parametrize('size',(12,13,14))
@pytest.mark.parametrize('wrap',(0,80,150))
def test_colored_text_draws_each_visible_character_once(ui_root,size,wrap):
    c=tk.Canvas(ui_root);caption='城墙 Lv.7 / 农庄 Lv.2'
    draw_colored_label(c,300,100,caption,'Microsoft YaHei UI',size,'white',('label',),wrap)
    items=sorted(c.find_withtag('label'),key=lambda i:(c.coords(i)[1],c.coords(i)[0]))
    painted=''.join(c.itemcget(i,'text') for i in items)
    assert ''.join(painted.split())==''.join(caption.split())
    assert len(c.find_withtag('map_colored_token'))==2
    assert all(c.bbox(i) for i in items)
    c.destroy()

def test_popup_uses_two_second_idle_not_total_lifetime_and_outside_click_closes():
    p={'_bounds':(10,10,100,100),'until':2}
    assert not popup_input(p,20,20,now=.1)
    assert p['until']==2.1
    assert not popup_input(p,20,20,now=1.9) and p['until']==2.1
    assert popup_input(p,20,20,now=2.2)
    p['until']=4
    assert not popup_input(p,21,20,now=2.5) and p['until']==4.5
    assert popup_input(p,200,20,clicked=True,now=2.6)

def test_resource_hotkeys_are_unique_and_one_shot_actions():
    m=importlib.machinery.SourceFileLoader('keys_r38_main',str(ROOT/'KingdomTrainer.pyw')).load_module()
    rows={c['id']:c for c in m.CHEATS}
    assert rows['full_coins']['hotkey_name']=='Ctrl+F7' and rows['full_gems']['hotkey_name']=='Ctrl+F8'
    assert rows['full_coins']['action_amount']==5 and rows['full_gems']['action_amount']==1
    shortcuts={(c['vk'],tuple(c.get('modifiers',())),c.get('keyboard_target',c['id']))
               for c in rows.values() if c.get('vk') and not c.get('deprecated')}
    bindings=[(vk, modifiers) for vk, modifiers, _ in shortcuts]
    assert len(bindings)==len(set(bindings))

def test_guard_has_switch_and_temporary_pointer_without_changing_saved_choice(ui_root,tmp_path):
    from test_feature_memory_r37 import owner,drain
    o=owner(tmp_path);o.root=ui_root;o._memory_dialog=None;o.cheat_states={'mouse_pointer':False}
    o._memory_guard_pending=True;o._memory_restore_for_entry=lambda:None
    FeatureMemoryUI.show_memory_transition(o);top=o._memory_dialog;top.withdraw()
    controls=[]
    def walk(parent):
        for child in parent.winfo_children():controls.append(child);walk(child)
    walk(top)
    switch=next(c for c in controls if isinstance(c,tk.Checkbutton))
    assert o._memory_pointer_override and not o.cheat_states['mouse_pointer']
    switch.invoke();drain(o);assert not o.feature_memory.data['guard']
    o.memory_setting('guard',True);drain(o);assert o._memory_dialog_guard.get()
    labels=[c.cget('text') for c in controls if isinstance(c,tk.Label)]
    assert any('右上角' in text for text in labels)
    next(c for c in controls if isinstance(c,tk.Button) and c.cget('text')=='好的').invoke()
    assert not o._memory_pointer_override and not o.cheat_states['mouse_pointer']
