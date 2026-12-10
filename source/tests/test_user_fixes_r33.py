import ast
import importlib.machinery
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import pytest
import tkinter as tk
from entity_catalog import component_role, enemy_name, ENEMY_TYPES
from entity_hud import scan_enemies
from wall_status import breach_transition, frontline_walls
from map_clock_hud import draw_navigation, MAP_MODE_LABELS
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable
from workshop_ui import WorkshopUI,WORKSHOP_NOTICE_VERSION

ROOT=Path(__file__).resolve().parents[1]
main=importlib.machinery.SourceFileLoader('userfix_tests',str(ROOT/'KingdomTrainer.pyw')).load_module()


def wall(**changes):
    return dict(side='右侧',name='LV5 右侧外墙',x=40,lvl=5,hp=40,peak_max_hp=600,intact=True,**changes)


def test_native_breach_does_not_require_zero_hp_or_a_second_scan():
    alert=breach_transition(wall(),dict(destroyed=True,hp=40,lvl=5),now=123)
    assert alert['side']=='右侧' and alert['time']==123
    assert breach_transition(wall(),dict(destroyed=False,hp=0,lvl=5)) is None
    assert breach_transition(wall(),dict(destroyed=True,hp=0,lvl=6)) is None
    assert breach_transition({},dict(destroyed=True,hp=0,lvl=5)) is None


def test_frontline_is_spatial_surviving_wall_not_the_last_array_entry():
    records=[wall(),dict(wall(),x=10,hp=600),dict(wall(),x=50,hp=0,intact=False),
             dict(wall(),side='左侧',x=-20),dict(wall(),side='左侧',x=-35)]
    fronts=frontline_walls(records)
    assert fronts['右侧']['x']==40 and fronts['右侧']['hp']==40
    assert fronts['左侧']['x']==-35


def test_plague_conversion_precedes_old_profession_and_every_enemy_enum_has_a_label():
    assert component_role(['Worker','Character','GreedKnight'])=='greed_knight'
    assert component_role(['Archer','GreedArcher'])=='greed_archer'
    assert component_role(['NpcShieldUser','Archer'])=='archer'
    assert component_role(['WarriorGhost','WarriorGhostLeader'])=='warrior_ghost_leader'
    evidence=json.loads((ROOT/'scratch/user_fixes_r33/game_types.json').read_text(encoding='utf-8'))
    values={f['default']:f['name'] for f in evidence['EnemyType']['fields'] if f['default'] is not None}
    assert values=={key:value[0] for key,value in ENEMY_TYPES.items()}
    assert '未知' in enemy_name(99)


def test_converted_enemy_in_kingdom_only_has_real_position_and_health():
    ptr={1000+0x38:2000,3000+0x230:4000,4000+0x18:5000,6000:6100,6000+0x10:1,6000+0x40:7000}
    ints={4000+0x24:1,5000+0x18:1,6000+0x48:12,7000+0x104:3,7000+0x5C:4}
    runtime=NS(field=lambda obj,key:obj+0xD0,fields=lambda obj:{'_type':0x48,'damageable':0x40},class_name=lambda obj:'GreedArcher')
    reader=NS(read_ptr=lambda p:ptr.get(p,0),read_int=lambda p:ints.get(p,0),read_byte=lambda p:0,
        read_mem=lambda p,n:(struct.pack('<iiQ',1,0,6000) if p==5000+0x20 else
                            struct.pack('<Q',7000) if p==6000+0x40 else
                            struct.pack('<i',12) if p==6000+0x48 else None),get_transform_x=lambda obj:100,
        _get_workshop_runtime=lambda:runtime)
    views=[dict(cam_x=100,cam_w=20,cam_min_x=90,cam_max_x=110)]
    _,_,_,rows=scan_enemies(reader,1000,3000,views,True,True,{})
    assert [(row['name'],row['x'],row['hp'],row['max_hp']) for row in rows]==[('变异弓手',100,3,4)]


@pytest.fixture(scope='module')
def root(ui_root):
    return ui_root


@pytest.mark.parametrize('mode',tuple(MAP_MODE_LABELS))
@pytest.mark.parametrize('compact',(False,True))
def test_wall_health_visible_in_all_map_modes_with_persisted_switch(root,mode,compact):
    c=tk.Canvas(root,width=640,height=450)
    data=dict(bounds=(-100,100),markers=(),player_x=0,front_walls={'右侧':dict(hp=40,peak_max_hp=600)},_compact=compact)
    draw_navigation(c,data,640,450,'Microsoft YaHei UI',True,False,mode=mode,background=False)
    labels=[c.itemcget(i,'text') for i in c.find_withtag('map_front_wall_health')]
    assert labels==['左侧前沿  无城墙','右侧前沿  40/600']
    for item in c.find_withtag('map_front_wall_health'):
        x0,y0,x1,y1=c.bbox(item)
        assert 0<=x0<x1<=640 and 0<=y0<y1<=450
    c.delete('all')
    draw_navigation(c,data,640,450,'Microsoft YaHei UI',True,False,mode=mode,background=False,show_wall_health=False)
    assert not c.find_withtag('map_front_wall_health')
    c.destroy()


def test_repeated_calendar_advances_are_rejected_before_invoking_native_events():
    r=object.__new__(WorkshopRuntime);r._calendar_ready_at=0
    r.core=NS(Core_GetCheat=lambda _:0);r.ensure_debug=Mock(return_value=1)
    r.prerequisites=Mock();r.managed=Mock()
    mapping={'DIR_SKIP_DAY':(1,1,0,'推进一天'),'DIR_SKIP_HOUR':(2,1,0,'推进一小时')}
    with patch('workshop_runtime.time.monotonic',return_value=10):
        assert r.execute('DIR_SKIP_DAY',mapping)[0]
        for code in ('DIR_SKIP_DAY','DIR_SKIP_HOUR'):
            with pytest.raises(WorkshopUnavailable,match='不会累计跳日'):r.execute(code,mapping)
    assert r.managed.call_count==1


def test_endless_night_uses_native_stop_and_clears_only_its_own_darkness():
    r=object.__new__(WorkshopRuntime);r._scene_scope=(1,2);r._endless_origin=None
    r.game=NS(get_managers_inst=lambda:1000);r.core=NS(Core_ReadByte=lambda _:0)
    r.ptr=lambda _:2000;r.field=lambda obj,name:obj+1
    r.refresh_scene=Mock();r.ensure_debug=Mock();r.managed=Mock()
    r.switch_state=Mock(side_effect=[False,True])
    assert r.set_switch('DIR_ENDLESS_NIGHT',True)[0]
    r.managed.assert_called_once_with(2000,'StartEndlessNight')
    r.switch_state=Mock(side_effect=[True,False]);r.managed.reset_mock()
    assert r.set_switch('DIR_ENDLESS_NIGHT',False)[0] is False
    assert [c.args[1] for c in r.managed.call_args_list]==['StopEndlessNight','ClearDarkness']


@pytest.mark.parametrize('cave_class,state_key', [('BombablePortal','portalState'),('UnreachableCavePortal','_portalState')])
def test_cliff_action_accepts_both_cave_interfaces_and_confirms_portal_state(cave_class,state_key):
    r=object.__new__(WorkshopRuntime)
    r.game=NS(get_managers_inst=lambda:1000)
    fields={2000:{'sidedCaveData':0x30},4000:{'cavePortal':0x10,'state':0x20},
            5000:{state_key:0xE0},6000:{'_portal':0x98},7000:{'<state>k__BackingField':0x1A0}}
    pointers={1000+0x28:2000,2000+0x30:3000,3000+0x10:4000,4000+0x10:5000,
              4000+0x20:6000,5000+0xE0:6000,6000+0x98:7000,1000+0x58:8000,8000+0x80:9000}
    r.ptr=lambda p:pointers.get(p,0);r.fields=lambda obj:fields.get(obj,{})
    r.field=lambda obj,key:obj+fields[obj][key]
    r.class_name=lambda obj:{5000:cave_class,6000:'CliffPortalState',7000:'Portal'}.get(obj,'')
    r.position=lambda obj:(80 if obj==5000 else 0,0,0)
    r.core=NS(Core_ReadInt=Mock(side_effect=[1,2]));r.managed=Mock()
    assert '坍塌' in r.destroy_closest_cave()
    r.managed.assert_called_once_with(6000,'DestroyCave')


def test_failed_cliff_action_does_not_report_success_or_retry():
    r=object.__new__(WorkshopRuntime);r.cave_targets=Mock(return_value=[(1,2,10)])
    r.game=NS(get_managers_inst=lambda:1000);r.ptr=lambda _:3;r.position=lambda _:(0,0,0)
    r.field=lambda obj,key:obj;r.core=NS(Core_ReadInt=lambda _:1);r.managed=Mock()
    with pytest.raises(WorkshopUnavailable,match='尚未确认'):r.destroy_closest_cave()
    assert r.managed.call_count==1


def test_diagnostics_builds_report_when_disconnected():
    fake=NS(hooker=NS(h_process=None,pid=None,get_core_status=lambda:'未连接',fingerprint_report=None,
                    fingerprint_collector=NS(last_report=None)),
            inspect_game_assembly=lambda:dict(found=False,size=0),detect_antivirus_software=lambda:[])
    result=main.TrainerGUI.run_diagnostics(fake)
    assert result['dll_info']['found'] is False and result['results']


def test_workshop_notice_migrates_old_ack_and_persists_remaining_risk_warning(root):
    saved=[]
    prefs=dict(workshop_ack=True,workshop_risk_ack=True,workshop_notice_version=1)
    app=WorkshopUI();app.root=root
    app._workshop_buttons={};app._workshop_states={};app._workshop_pending=set()
    app._load_user_preferences=lambda:dict(prefs)
    app._save_user_preferences=lambda value:saved.append(value)
    app.devtool_sections={name:tk.Frame(root) for name in ('unlocks','director','decay')}
    outer=tk.Frame(root)
    try:
        with patch.object(root,'after'):
            app.init_workshop_controls(outer)
        assert not app._workshop_ack['workshop_ack']
        texts=[]
        def visit(w):
            if isinstance(w,tk.Label):texts.append(w.cget('text'))
            for child in w.winfo_children():visit(child)
        visit(outer)
        assert any('不要使用自己的旧档' in t and '坏档' in t for t in texts)
        app.accept_workshop_mask('workshop_ack',True)
        assert saved[-1]['workshop_notice_version']==WORKSHOP_NOTICE_VERSION
        assert saved[-1]['workshop_risk_ack'] is False
    finally:
        app._workshop_executor.shutdown(wait=False,cancel_futures=True)
        outer.destroy()
        for frame in app.devtool_sections.values():frame.destroy()
