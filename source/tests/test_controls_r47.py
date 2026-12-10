from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import struct
import tkinter as tk
import pytest
from test_user_fixes_r33 import main
from test_hud_state_r38 import game,configs
from feature_status import set_native_stamina,query_features
from hud_pause import CANVAS_ALPHA_GETTER,CANVAS_ALPHA_GETTER_SLOT,MenuVisibility,MENU_TYPE_SLOT
from workshop_state import read_controls,CloudVisibility
from workshop_ui import WorkshopUI

@pytest.mark.parametrize('value',[True,False])
def test_native_stamina_rule_matches_explicit_choice(value):
    g,values,flags=game()
    assert set_native_stamina(g,value)
    assert values[2000]==(b'\1' if value else b'\0')

def test_native_stamina_primary_succeeds_without_an_optional_hook():
    g,values,flags=game();g.core.Core_SetCheat=lambda *args:0
    assert main.ProcessHooker.set_cheat(g,1,True)
    assert values[2000]==b'\1' and g._native_stamina_owned
    assert query_features(g,configs())['states']['infinite_stamina']
    assert main.ProcessHooker.set_cheat(g,1,False)
    assert values[2000]==b'\0' and not g._native_stamina_owned

@pytest.mark.parametrize('owned,requested',[(True,True),(False,False)])
def test_old_ui_maintenance_never_refills_after_off_or_with_native_primary(owned,requested):
    g=NS(_native_stamina_owned=owned,_stamina_requested=requested,is_gameplay_ready=lambda:True,get_managers_inst=lambda:100,
        read_ptr=lambda p:{100+0x58:200,100+0x38:300}.get(p,0),core=NS(Core_GetCheat=lambda c:1),
        is_valid_ptr=lambda p:True,write_float=lambda *args:pytest.fail('stale UI wrote stamina'))
    main.ProcessHooker.maintain_custom_cheats(g,{'infinite_stamina':True})

def test_enable_wakes_both_local_mounts_and_skips_remote_player_without_removing_food():
    pointers={100+0x58:200,200+0x80:300,200+0x88:400,300+0x1B8:500,400+0x1B8:600}
    writes=[];locals={300:True,400:True}
    g=NS(is_gameplay_ready=lambda:True,get_managers_inst=lambda:100,read_ptr=lambda at:pointers.get(at,0),
        is_valid_ptr=lambda p:bool(p),read_byte=lambda at:locals.get(at-0x220,False),write_float=lambda *args:writes.append(args))
    assert main.ProcessHooker.reset_steed_stamina(g,True)
    assert {at for at,v in writes}=={p+offset for p in (500,600) for offset in (0x44C,0x3F8)}
    locals[400]=False;writes.clear();main.ProcessHooker.reset_steed_stamina(g,True)
    assert all(at<600+0x3F8 for at,v in writes)

def menu_game(depth=0):
    pointers={100000+MENU_TYPE_SLOT:1000,1000+0x10:2000,1000+0x58:3000,3000+0xB8:4000,4000:5000,
        5000+0x10:6000,5000+1208:7000}
    value=[depth];reads=[]
    r=NS(text=lambda at:'Menu',class_name=lambda obj:'Menu',fields=lambda obj:{'targetDepth':1208} if obj==5000 else {'_value':128})
    g=NS(h_process=1,pid=1,module_base=100000,_process_generation=1,
        read_ptr=lambda at:reads.append(at) or pointers.get(at,0),read_int=lambda at:reads.append(at) or value[0],_get_workshop_runtime=lambda:r)
    return g,pointers,value,reads

def test_pause_option_disabled_has_zero_game_reads():
    g,p,v,reads=menu_game(1);reader=MenuVisibility()
    for i in range(10000):assert not reader.read(g,False,now=i/1000)
    assert reads==[]

def test_pause_uses_menu_depth_and_cached_read_budget():
    g,p,v,reads=menu_game();reader=MenuVisibility();assert not reader.read(g,now=0)
    reads.clear();v[0]=1
    for i in range(1,50):assert not reader.read(g,now=i/1000)
    assert reads==[]
    assert reader.read(g,now=.051);assert len(reads)==3
    v[0]=0;assert not reader.read(g,now=.11)
    p[5000+0x10]=8000;assert not reader.read(g,now=.2) and reader.layout is None

def test_pause_does_not_treat_game_speed_zero_as_a_menu():
    g,p,v,reads=menu_game(0);assert not MenuVisibility().read(g,now=0)

def test_split_selection_can_leave_depth_positive_with_a_transparent_menu():
    g,p,v,reads=menu_game(1)
    p.update({g.module_base+CANVAS_ALPHA_GETTER_SLOT:400,
              5000+0x4A0:8000,8000+0x10:9000})
    runtime=g._get_workshop_runtime()
    runtime.fields=lambda obj:{'targetDepth':1208,'_canvasGroup':0x4A0} if obj==5000 else {'_value':128}
    runtime.class_name=lambda obj:'Menu' if obj==5000 else 'CanvasGroup'
    g._get_workshop_runtime=lambda:runtime
    g.fingerprint_report={'compatibility':{'verified':True,'rule_set':'game247'}}
    pixels={400:CANVAS_ALPHA_GETTER,9000+0x30:struct.pack('<f',0.)}
    g.read_mem=lambda at,size:pixels.get(at)
    reader=MenuVisibility()
    assert not reader.read(g,now=0.)
    pixels[9000+0x30]=struct.pack('<f',1.)
    assert reader.read(g,now=.06)
    pixels[9000+0x30]=None
    assert reader.read(g,now=.12)
    pixels[9000+0x30]=struct.pack('<f',0.)
    assert not reader.read(g,now=.18)
    pixels[400]=b'unknown getter'
    assert MenuVisibility().read(g,now=.20)


@pytest.mark.parametrize('age',[0,1,2,3])
def test_technology_reads_existing_save_without_executing_a_command(age):
    g=NS(scene_identity=lambda:(1,2),_save_identity_reader=NS(sample=lambda:None,campaign=1000),read_int=lambda at:age)
    r=NS(game=g,_status_speed_cache=1.5,class_name=lambda p:'CampaignSaveData',fields=lambda p:{'furthestUnlockedTech':248},
        get_float=lambda *args:pytest.fail('duplicate native speed call'))
    result=read_controls(r);assert result['speed']==1.5 and result['age']==age

def test_control_labels_update_only_when_values_change(ui_root):
    o=WorkshopUI();o.workshop_controls_var=tk.StringVar(master=ui_root);o._workshop_control_buttons={}
    for code in ('TECH_NONE','TECH_STONE','TECH_IRON','TIME_INCREMENT','TIME_DECREMENT','TIME_RESET_NORMAL'):
        button=tk.Button(ui_root,text=code,bg='#222222',fg='white');o.register_workshop_switch(button,code)
    values=dict(scope=(1,2),speed=2.,age=3,age_label='铁器');o.paint_workshop_controls(values)
    assert '2×' in o.workshop_controls_var.get()
    assert '当前' in o._workshop_control_buttons['TECH_IRON'][0][0].cget('text')
    assert '当前' not in o._workshop_control_buttons['TECH_STONE'][0][0].cget('text')
    assert '2×' in o._workshop_control_buttons['TIME_INCREMENT'][0][0].cget('text')
    for rows in o._workshop_control_buttons.values():
        for button,*_ in rows:button.destroy()

def test_cloud_restore_respects_native_identity_and_foreign_changes():
    values={101:1,201:1};native={100+0x10:9,200+0x10:8}
    g=NS(read_ptr=lambda p:native.get(p),read_byte=lambda p:values.get(p),write_byte=lambda p,v:values.update({p:v}) or True)
    guard=CloudVisibility(NS(game=g));guard.records={100:(9,1,0),200:(7,1,0)}
    assert guard.restore()==1 and values[101]==0 and values[201]==1

def test_one_shot_workshop_actions_also_notify_the_game():
    o=WorkshopUI();o._workshop_pending=set();o.hooker=NS(pid=1);o._workshop_teleports=set()
    o.overlay=NS(notify_workshop=Mock());o.workshop_status_var=NS(set=Mock());o.workshop_status_label=NS(configure=Mock());o.log=Mock()
    o.finish_workshop_action(1,'快进','TIME_INCREMENT',False,(True,'当前游戏速度：2 倍'))
    o.overlay.notify_workshop.assert_called_once_with('当前游戏速度：2 倍',True)


def test_pause_hides_all_layers_and_resume_rebuilds_original_content():
    from test_hud_motion_r40 import render_owner
    from test_split_hud import m
    app=render_owner([100.]);visible=[False]
    app.hud_hide_on_menu=NS(get=lambda:True)
    app._hud_menu_visibility=NS(read=lambda *args:visible[0])
    app.hooker.get_game_window_rect=lambda:app._hud_window_state
    app.overlay.hide=Mock()
    app._latest_hud_status['on_screen_citizens']=[{'uid':100,'name':'弓箭手'}]
    snapshot=app._latest_hud_status
    with patch.object(m,'memory_allowed',return_value=True),patch.object(m.time,'monotonic',return_value=100.), \
         patch.object(m,'refresh_projection',side_effect=lambda g,s:s):
        m.TrainerGUI._render_overlay_frame(app);draws=app.overlay.update_overlay.call_count
        visible[0]=True
        assert m.TrainerGUI._render_overlay_frame(app)==50
        app.overlay.hide.assert_called_once();assert app._hud_pause_hidden
        assert app.overlay.update_overlay.call_count==draws
        visible[0]=False;m.TrainerGUI._render_overlay_frame(app)
        assert not app._hud_pause_hidden and app.overlay.update_overlay.call_count==draws+1
    assert app._latest_hud_status is snapshot
    assert snapshot['on_screen_citizens']==[{'uid':100,'name':'弓箭手'}]


def test_status_query_shares_one_native_speed_read_and_always_clears_cache():
    import threading
    from workshop_switches import SWITCH_LABELS
    calls=Mock()
    calls.get_float.return_value=1.5
    runtime=NS(refresh_scene=calls.refresh_scene,get_float=calls.get_float,switch_state=lambda code:None)
    g=NS(is_attached=lambda:True,is_gameplay_ready=lambda:True,_workshop_lock=threading.RLock(),_get_workshop_runtime=lambda:runtime)
    with patch('workshop_state.read_controls',return_value={'scope':None}):
        result=main.ProcessHooker.query_workshop_switches(g)
    assert set(SWITCH_LABELS)<=set(result)
    assert [record[0] for record in calls.mock_calls] == ['refresh_scene', 'get_float']
    assert not hasattr(runtime,'_status_speed_cache')
    runtime.switch_state=lambda code:(_ for _ in ()).throw(RuntimeError('lost scene'))
    with pytest.raises(RuntimeError):main.ProcessHooker.query_workshop_switches(g)
    assert not hasattr(runtime,'_status_speed_cache')


def test_cancelled_workshop_action_shows_the_current_island_message():
    from workshop_runtime import SCENE_CHANGED, WorkshopSceneChanged

    owner = WorkshopUI()
    owner.hooker = NS(pid=1)
    owner._workshop_pending = {'DIR_SKIP_DAY'}
    owner.workshop_status_var = Mock()
    owner.workshop_status_label = Mock()
    owner.overlay = NS(notify_workshop=Mock())
    owner.log = Mock()

    owner.finish_workshop_action(1, '快进', 'DIR_SKIP_DAY', False, WorkshopSceneChanged(SCENE_CHANGED), audible=False)
    owner.workshop_status_var.set.assert_called_once_with(SCENE_CHANGED)
    owner.overlay.notify_workshop.assert_called_once_with(SCENE_CHANGED, False)
    assert not owner._workshop_pending
