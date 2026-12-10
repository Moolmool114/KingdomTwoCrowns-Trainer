from types import SimpleNamespace as NS
import ast
import ctypes
from ctypes import wintypes as W
import os
from pathlib import Path
import math
import tkinter as tk

import pytest
from radial_model import (Entry,Gesture,HUD_ROWS,DEFAULT_SLOTS,HOTKEYS,assign_slot,
    build_catalog,hit_slot,normalize_config,ring_points)
from radial_ui import RadialUI
from standalone_runtime import init_ui_dispatch,drain_ui

class Owner(RadialUI):
    def __init__(self,root):
        self.root=root;self.running=True;self._protected_scene_was_ready=True
        self.hooker=NS(h_process=1,pid=123,_process_generation=1,_scene_generation=2,_feature_epoch=3)
        self._feature_configs=[dict(id=k,name=k,cheat_id=i) for i,k in enumerate(
            ('infinite_stamina','free_spend','invulnerable_walls','treasury_link','wallet_capacity'))]
        self._feature_configs.extend([dict(id=k,name=k,cheat_id=None,custom_basic=True) for k in ('worker_courage','fast_coins')])
        self.cheat_states={row['id']:False for row in self._feature_configs}
        for row in HUD_ROWS:setattr(self,row[2],tk.BooleanVar(root,value=True))
        self.advisor_vars={};self._campaign_vars={};self.calls=[];self.saved={}
        self.overlay=NS(notify_workshop=lambda *a:self.calls.append(('notice',a)))
        self._workshop_states={'VIS_DISABLE_FOG':False};self._workshop_pending=set()
        self.init_radial({});init_ui_dispatch(self)
    def toggle_cheat(self,key,**kwargs):self.calls.append(('cheat',key,kwargs));return True
    def workshop_action(self,label,key):self.calls.append(('workshop',key));return True
    def _load_user_preferences(self):return dict(self.saved,original='kept')
    def _save_user_preferences(self,prefs):self.saved=prefs;return True

@pytest.fixture
def owner(ui_root):
    value=Owner(ui_root)
    yield value
    value.finish_radial()

def test_catalog_excludes_grants_remote_legacy_and_duplicate_alias():
    configs=[dict(id='valid',name='Name [F2]',cheat_id=0),
        dict(id='remote_bow',name='Buy',cheat_id=None,custom_basic=True),
        dict(id='grant',name='Grant',cheat_id=4,action_currency=0),
        dict(id='old',name='Old',cheat_id=4,deprecated=True),
        dict(id='unlock_debug',name='Debug',cheat_id=None),
        dict(id='companion_anti_steal',name='Alias',cheat_id=7)]
    catalog=build_catalog(configs,workshop_labels=(('DIR_DAY_NIGHT_TOGGLE','duplicate'),('VIS_DISABLE_FOG','fog')))
    assert catalog['cheat:valid'].label=='Name'
    assert all('remote_' not in key and 'grant' not in key for key in catalog)
    assert not {'cheat:old','cheat:unlock_debug','cheat:companion_anti_steal'}&catalog.keys()
    assert 'workshop:DIR_DAY_NIGHT_TOGGLE' not in catalog

@pytest.mark.parametrize('raw',[None,{},[],{'slots':None},{'slots':[None,[],42,'missing']},
    {'enabled':'yes','hotkey':[]},{'hotkey':'F12'},{'slots':['a']*10}])
def test_bad_configuration_is_bounded(raw):
    value=normalize_config(raw,{'a'})
    assert len(value['slots'])==8 and len(set(x for x in value['slots'] if x))<=1
    assert value['hotkey'] in HOTKEYS and isinstance(value['enabled'],bool)

def test_empty_wheel_does_not_refill_defaults():
    assert normalize_config({'slots':['']*8},{})['slots']==['']*8

def test_swap_keeps_unique_assignment():
    config={'slots':['a','b','c','','','','','']}
    changed=assign_slot(config,0,'c')
    assert changed['slots'][:3]==['c','b','a'] and config['slots'][:3]==['a','b','c']

@pytest.mark.parametrize('index',range(8))
def test_geometry_matches_compass(index):
    angle=index*math.pi/4
    assert hit_slot(math.sin(angle)*180,-math.cos(angle)*180)==index
    assert len(ring_points(index,100,200,280))==68
    assert all(math.isfinite(v) for v in ring_points(index,100,200,280))

@pytest.mark.parametrize('point',[(0,0),(1000,0),(float('nan'),2),(2,float('inf'))])
def test_no_selection_in_center_outside_or_invalid(point):assert hit_slot(*point) is None

def test_release_is_exactly_once():
    g=Gesture();scope=(1,2)
    assert g.step(True,True,scope)[0]=='open'
    for _ in range(100):assert g.step(True,True,scope) is None
    assert g.step(False,True,scope)[0]=='release'
    for _ in range(100):assert g.step(False,True,scope) is None

@pytest.mark.parametrize('reason',['focus','scene','escape'])
def test_cancel_requires_fresh_press(reason):
    g=Gesture();g.step(True,True,(1,2))
    event=g.step(True,reason!='focus',(1,3) if reason=='scene' else (1,2),cancel=reason=='escape')
    assert event[0]=='cancel'
    assert g.step(True,True,(1,2)) is None
    assert g.step(False,True,(1,2)) is None
    assert g.step(True,True,(1,2))[0]=='open'

def test_held_before_focus_and_escape_on_start_do_not_open():
    g=Gesture();assert g.step(True,False,(1,)) is None
    assert g.step(True,True,(1,)) is None
    g.step(False,True,(1,));assert g.step(True,True,(1,),cancel=True) is None
    assert g.step(True,True,(1,)) is None

def test_dispatches_existing_cheat_and_preserves_origin(owner):
    assert owner.radial_toggle('cheat:infinite_stamina',owner._radial_context())
    assert owner.calls==[('cheat','infinite_stamina',dict(diagnostic_origin='radial_wheel'))]
    assert owner.cheat_states['infinite_stamina'] is False  # no optimistic state fabrication

@pytest.mark.parametrize('flag',['_memory_busy','_memory_guard_pending','_memory_sampling_paused','_native_closing','_restarting'])
def test_transition_never_executes(owner,flag):
    setattr(owner,flag,True)
    assert not owner.radial_toggle('cheat:infinite_stamina',owner._radial_context())
    assert not owner.calls

def test_stale_scene_never_executes(owner):
    scope=owner._radial_context();owner.hooker._scene_generation+=1
    assert not owner.radial_toggle('cheat:infinite_stamina',scope)
    assert not owner.calls

def test_changed_state_does_not_invert_newer_user_choice(owner):
    owner.cheat_states['infinite_stamina']=True
    assert not owner.radial_toggle('cheat:infinite_stamina',owner._radial_context(),'off')
    assert not owner.calls

def test_unknown_pending_entries_never_guess_or_repeat(owner):
    owner._feature_unknown={'infinite_stamina'}
    assert owner.radial_state(owner._radial_catalog['cheat:infinite_stamina'])=='unknown'
    assert not owner.radial_toggle('cheat:infinite_stamina',owner._radial_context())
    owner._capacity_preparing=True
    assert owner.radial_state(owner._radial_catalog['cheat:wallet_capacity'])=='pending'
    assert not owner.radial_toggle('cheat:wallet_capacity',owner._radial_context())
    assert not owner.calls

def test_hud_can_reenable_itself_and_map_without_scanning(owner):
    owner.boss_hud_enabled.set(False);owner.map_master_enabled.set(False)
    owner.toggle_master_hud=lambda:owner.calls.append(('hud',owner.boss_hud_enabled.get()))
    owner.toggle_map_master=lambda:owner.calls.append(('map',owner.map_master_enabled.get()))
    assert owner.radial_toggle('hud:master',owner._radial_context())
    assert owner.radial_toggle('hud:map',owner._radial_context())
    assert ('hud',True) in owner.calls and ('map',True) in owner.calls

def test_workshop_keeps_original_entry_and_masks(owner):
    assert owner.radial_toggle('workshop:VIS_DISABLE_FOG',owner._radial_context())
    assert owner.calls==[('workshop','VIS_DISABLE_FOG')]

def test_preferences_preserve_other_settings_and_no_toggle(owner):
    config=dict(owner._radial_config,hotkey='Alt+E',slots=list(reversed(DEFAULT_SLOTS)))
    assert owner.save_radial_config(config)
    assert owner.saved['original']=='kept' and owner.saved['radial_wheel']['hotkey']=='Alt+E'
    assert not owner.calls

def test_fast_tap_before_dispatch_does_not_open_or_execute(owner):
    gesture=owner._radial_gesture;scope=owner._radial_context()
    event=gesture.step(True,True,scope);release=gesture.step(False,True,scope)
    owner._radial_dispatch(*event);owner._radial_dispatch(*release)
    assert owner._radial_window is None and not owner.calls

def test_editor_cancel_save_swap_and_timer_cleanup(owner):
    from radial_editor import WheelEditor
    before=owner.root.tk.call('after','info');config=dict(owner._radial_config)
    host=tk.Frame(owner.root);editor=WheelEditor(owner,host)
    try:
        editor.selected=2;editor.remove();editor.hotkey.set('Alt+E');editor.revert()
        assert owner._radial_config==editor.draft==config
        editor.selected=0;editor.remove();editor.hotkey.set('Ctrl+Q');editor.save()
        assert owner._radial_config['slots'][0]=='' and owner._radial_config['hotkey']=='Ctrl+Q'
        assert host.winfo_exists() and not owner.calls
        editor.hotkey.set('Alt+R');editor.save()
        assert owner._radial_config['hotkey']=='Alt+R'
    finally:
        host.destroy()
    assert owner.root.tk.call('after','info')==before

def test_disabled_closed_wheel_performs_no_key_or_game_calls(owner):
    class NoCalls:
        def __getattr__(self,name):raise AssertionError(name)
    owner._radial_config['enabled']=False
    assert owner.poll_radial_keys(NoCalls(),False,False) is False

def test_idle_closed_wheel_only_polls_one_key_and_never_schedules(owner):
    calls=[]
    api=NS(GetAsyncKeyState=lambda key:calls.append(key) or 0)
    for _ in range(1000):assert not owner.poll_radial_keys(api,False,False)
    assert calls==[0x51]*1000 and owner._radial_window is None and owner._radial_timer is None
    drain_ui(owner);assert not owner.calls

def test_input_failure_is_bounded_and_does_not_stop_other_shortcuts(owner):
    class Broken:
        def GetAsyncKeyState(self,key):raise OSError('synthetic unavailable input API')
    assert owner.poll_radial_keys(Broken(),False,False) is False
    assert owner._radial_faulted
    class NoCalls:
        def __getattr__(self,key):raise AssertionError(key)
    for _ in range(100):assert owner.poll_radial_keys(NoCalls(),False,False) is False
    drain_ui(owner);assert not owner.calls

def test_editor_has_local_keyboard_and_scroll_scope(owner):
    from radial_editor import WheelEditor
    host=tk.Frame(owner.root)
    try:
        editor=WheelEditor(owner,host)
        assert editor.list.bind('<MouseWheel>') and editor.list.winfo_toplevel() is owner.root
        assert not host.bind('<MouseWheel>')
    finally:
        host.destroy()

def fake_input(owner,keys,foreground=None):
    def pid(hwnd,output):ctypes.cast(output,ctypes.POINTER(W.DWORD))[0]=owner.hooker.pid if foreground is None else foreground
    return NS(GetAsyncKeyState=lambda key:0x8000 if key in keys else 0,
        GetForegroundWindow=lambda:1,GetWindowThreadProcessId=pid,GetCursorPos=lambda output:False)

def test_modifier_added_to_already_held_key_never_opens(owner):
    assert not owner.poll_radial_keys(fake_input(owner,{0x51}),False,False)
    assert not owner.poll_radial_keys(fake_input(owner,{0x51,0x12}),True,False)
    drain_ui(owner);assert not owner._radial_gesture.active and owner._radial_window is None

def test_full_listener_suppresses_speed_cheat_and_map_edges_during_wheel(owner):
    source=Path(__file__).resolve().parents[1]/'KingdomTrainer.pyw'
    tree=ast.parse(source.read_text(encoding='utf8'))
    method=next(m for c in tree.body if isinstance(c,ast.ClassDef) and c.name in ('TrainerGUI','TrainerGUIBase')
        for m in c.body if isinstance(m,ast.FunctionDef) and m.name=='hotkey_listener_loop')
    frames=[{0x12,0x51},{0x12,0x51,0x31,0x71},{0x12,0x31,0x71},{0x12,0x31,0x71},set()]
    index=[0];seen=[];owner.overlay.hud_enabled=False;owner.overlay.minimap_enabled=False;owner.overlay.is_visible=False
    owner.set_monarch_speed=lambda *a,**k:seen.append('speed')
    owner.set_npc_speed=lambda *a,**k:seen.append('npc_speed')
    # Check real production dispatch order; leave open queued like a busy UI.
    owner._radial_rect=lambda:None
    def sleep(seconds):
        assert seconds==.01
        index[0]+=1
        if index[0]>=len(frames):owner.running=False
    def read(key):return 0x8000 if key in frames[index[0]] else 0
    api=fake_input(owner,set());api.GetAsyncKeyState=read
    def fail(*args):raise AssertionError(args)
    environment=dict(CHEATS=[dict(id='infinite_stamina',vk=0x71)],SPEED_PRESETS=(1.,),
        user32=api,time=NS(sleep=sleep),ctypes=ctypes,wintypes=W,os=os,debug_logger=None,record_exception=fail)
    exec(compile(ast.Module(body=[method],type_ignores=[]),'actual_listener','exec'),environment)
    environment['hotkey_listener_loop'](owner)
    assert not seen and not owner.calls
    owner.running=True;drain_ui(owner);assert owner._radial_window is None and not owner.calls

def test_visible_wheel_release_reads_final_pointer_and_closes_timer(owner,monkeypatch):
    import radial_view
    rect=(1,0,0,1000,900);owner._radial_rect=lambda:rect
    cursor=[500,450]
    def get_point(output):
        point=ctypes.cast(output,ctypes.POINTER(W.POINT));point[0].x,point[0].y=cursor;return True
    def set_point(x,y):cursor[:]=[x,y];return True
    owner._radial_api=lambda:NS(GetCursorPos=get_point,SetCursorPos=set_point)
    class Window:
        def __init__(self,root,size,clicked,cancel):
            self.canvas=radial_view.WheelCanvas(root,size);self.visible=False;self.position=None
        def show(self,x,y):self.position=(x,y);self.visible=True
        def hide(self):self.visible=False
        def close(self):self.canvas.destroy()
    monkeypatch.setattr(radial_view,'WheelWindow',Window)
    scope=owner._radial_context();opening=owner._radial_gesture.step(True,True,scope)
    timers=owner.root.tk.call('after','info');owner._radial_dispatch(*opening)
    assert owner._radial_window.visible and owner._radial_timer is not None
    c=owner._radial_window.canvas;cursor[:]=[500,450-int(190*c.scale)]
    owner._radial_dispatch(*owner._radial_gesture.step(False,True,scope))
    assert owner.calls==[('cheat','infinite_stamina',dict(diagnostic_origin='radial_wheel'))]
    assert not owner._radial_window.visible and owner._radial_timer is None
    assert owner.root.tk.call('after','info')==timers
    assert cursor==[500,450]

def test_feedback_and_troubleshooting_include_bounded_wheel_config(owner):
    from troubleshooting import capture_context
    context=capture_context(owner)
    assert context['radial_wheel']==owner._radial_config
    context['radial_wheel']['slots'][0]='changed'
    assert owner._radial_config['slots'][0]!='changed'

def test_wheel_entry_routes_to_the_hud_section_without_opening_a_window(owner):
    calls=[]
    editor=object()
    owner._crownwatch_ui=NS(wheel_editor=editor,switch_tab=lambda key:calls.append(key),
                          goto=lambda key:calls.append(key))
    before=tuple(owner.root.winfo_children())
    assert owner.open_radial_settings() is editor
    assert calls==['overlays','wheel'] and tuple(owner.root.winfo_children())==before

def test_icons_use_binary_png_data_instead_of_tcl_filename_loader(owner,monkeypatch):
    from radial_view import WheelCanvas
    original=tk.PhotoImage;inputs=[]
    def image(*a,**kw):
        assert 'file' not in kw
        if 'data' in kw:inputs.append(kw['data']);assert kw['format']=='png' and kw['data'].startswith(b'\x89PNG')
        return original(*a,**kw)
    monkeypatch.setattr(tk,'PhotoImage',image)
    canvas=WheelCanvas(owner.root,440,True)
    canvas.set_rows(owner.radial_rows());assert len(inputs)>=4
    canvas.destroy()

def test_completing_old_release_does_not_cancel_newer_hold(owner):
    gesture=owner._radial_gesture;scope=owner._radial_context()
    old=gesture.step(True,True,scope);gesture.step(False,True,scope)
    newer=gesture.step(True,True,scope)
    owner.close_radial(completed=old[1])
    assert gesture.token==newer[1] and gesture.active

def test_release_uses_captured_position_not_later_cursor(owner):
    from radial_view import WheelCanvas
    canvas=WheelCanvas(owner.root,560);canvas.set_rows(owner.radial_rows())
    window=NS(canvas=canvas,visible=True,position=(100,100))
    owner._radial_window=window;owner._radial_last_cursor=(380,380)
    owner._radial_api=lambda:(_ for _ in ()).throw(AssertionError('Must use release position'))
    owner._radial_cursor((380,180))
    assert canvas.selected==0
    owner._radial_cursor((580,380));assert canvas.selected==2
    owner._radial_cursor((380,180));assert canvas.selected==0
    owner._radial_window=None;canvas.destroy()
