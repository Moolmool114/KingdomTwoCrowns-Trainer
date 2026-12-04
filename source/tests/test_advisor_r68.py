"""Information, ABI cancellation and old map/HUD preservation. No game attach."""
import copy
import ctypes as C
import hashlib
import importlib.machinery
import json
from pathlib import Path
import struct
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import tkinter as tk

import pytest
import advisor_model as model
import advisor_reader as reader
from map_clock_hud import draw_navigation,navigation_height
from map_interaction import MapPan
from map_discovery import disclose_navigation
from map_site_catalog import MAP_CATEGORIES
from workshop_runtime import WorkshopUnavailable

ROOT=Path(__file__).resolve().parents[1]

def navigation():
    targets=((101,'城墙地基',-30.,501),(102,'城墙',-10.,502),(103,'流民营',20.,503),(104,'流民营',60.,504))
    return dict(_scope=(1,2),bounds=(-100.,100.),player_x=0.,_targets=targets,
        markers=tuple((r[1],r[2],'#C7B681') for r in targets),facility_levels=(('城墙地基',-30.,0),('城墙',-10.,3)),
        explored_ranges=((-20.,30.),),enemies=((25.,False),(65.,True)),enemy_types=((25.,False,4),(65.,True,5)))

@pytest.mark.parametrize('fog,zero,categories,expected',[
    (False,True,MAP_CATEGORIES,{101,102,103,104}),(True,True,MAP_CATEGORIES,{102,103}),
    (False,False,MAP_CATEGORIES,{102,103,104}),(False,True,(),set()),
    (False,True,('人口与补给',),set())])
def test_search_filters_exact_same_sources_as_map_without_mutation(fog,zero,categories,expected):
    nav=navigation();before=copy.deepcopy(nav)
    rows=model.filtered_locations(nav,dict(map_fog=fog,map_zero_level=zero,map_categories=categories))
    assert {r['target'][0] for r in rows}==expected
    assert nav==before

@pytest.mark.parametrize('key',('map_master','minimap'))
def test_search_has_no_results_after_either_map_switch_off(key):
    assert not model.filtered_locations(navigation(),{key:False})

def test_same_name_locations_keep_identity_direction_distance_and_scope():
    rows=model.filtered_locations(navigation(),{},'流民营')
    assert [r['distance'] for r in rows]==[20.,60.]
    assert rows[0]['target']!=rows[1]['target'] and rows[0]['scope']==(1,2)

@pytest.mark.parametrize('bad',[-1,float('nan'),float('inf'),101])
def test_construction_invalid_values_are_not_reported_as_progress(bad):
    assert model.construction_state(bad,100) is None

def test_construction_pause_progress_and_no_progress_are_distinct():
    row=model.construction_state(40.,100.,now=10,workers=0)
    assert row['percent']==40 and row['state']=='施工中'
    assert model.construction_state(40.,100.,row,20,True,0)['state']=='已暂停'
    assert model.construction_state(40.,100.,row,20,False,0)['state']=='待工匠'
    assert model.construction_state(40.,100.,row,20,False,2)['state']=='暂未推进'
    assert model.construction_state(45.,100.,row,20,False,0)['state']=='施工中'
    assert model.construction_state(100.,100.,row,20)['state']=='已完成'

def test_facility_progress_uses_integer_total_and_float_current_not_two_floats(monkeypatch):
    memory={0x1050:struct.pack('<Q',0x2000),0x2030:struct.pack('<i',100),0x2064:struct.pack('<f',60.)}
    game=NS(read_ptr=lambda at:501 if at==101+0x10 else 0,read_mem=lambda at,n:memory.get(at,b'')[:n])
    runtime=NS(fields=lambda obj:{0x1000:{'_constructionBuilding':0x50},0x2000:{'_buildPoints':0x30,'_currentBuildPoints':0x64}}.get(obj,{}),
        class_name=lambda obj:'ConstructionBuildingComponent' if obj==0x2000 else '')
    monkeypatch.setattr(reader,'native_site',lambda *a:(999,2,'Wall',b''))
    monkeypatch.setattr(reader,'attached_components',lambda *a:{'WorkableBuilding':0x1000})
    monkeypatch.setattr(reader,'verified_method',lambda *a:123)
    service=reader.AdvisorReader();row=service.facility(game,runtime,(101,'城墙',3.,501),2,10,full=False)
    assert row['construction']['percent']==60 and row['identity'][0]!=row['target'][3]

def test_staff_requires_known_empty_shops_and_actual_recruits_not_missing_shops():
    facts={'facilities':({'construction':{'percent':30}},)}
    status={'stats':{'workers':0},'navigation':{'camp_counts':((20,2),),'shop_stocks':((3,'bow',0),(5,'hammer',None))}}
    assert [key for key,_ in model.staff_suggestions(status,facts)]==['staff_work','staff_bow']
    status['navigation']['shop_stocks']=();status['stats']['workers']=None
    assert not model.staff_suggestions(status,facts)

def wall_status(x=-20,hp=40,level=3,scope=(1,2)):
    return dict(_projection_process=(7,1),front_walls={'左侧':dict(x=x,hp=hp,peak_max_hp=100,lvl=level)},
        navigation=dict(_scope=scope,enemies=((x-10,False),)))

def test_frontline_needs_stability_is_outward_only_and_no_repeat_spam():
    alert=model.AdvisorAlerts();status=wall_status();opts={'frontline':True}
    assert not alert.update(status,{},opts,0)
    assert len(alert.update(status,{},opts,1))==2
    assert not alert.update(status,{},opts,2)
    assert not alert.update(wall_status(level=4),{},opts,3)
    assert not alert.update(wall_status(level=4),{},opts,4) # cooldown retained
    # A different island does not inherit the old wall's stability.
    assert not alert.update(wall_status(scope=(8,9)),{},opts,40)
    assert len(alert.update(wall_status(scope=(8,9)),{},opts,41))==2

def test_same_level_replacement_requires_new_stable_identity_and_unknown_wall_is_silent():
    alert=model.AdvisorAlerts();status=wall_status();status['_advisor_wall_identity']={'左侧':(101,200)}
    options={'frontline':True};alert.update(status,{},options,0)
    status['_advisor_wall_identity']['左侧']=(102,200)
    assert not alert.update(status,{},options,1)
    status['_advisor_wall_identity']['左侧']=None
    assert not alert.update(status,{},options,2)

def test_enemy_composition_reuses_snapshot_without_additional_memory_reads(monkeypatch):
    import entity_hud
    rows=[dict(obj=1,native=11,estimate=-100.,boss=False,kind=4,damage=1),dict(obj=2,native=12,estimate=100.,boss=True,kind=5,damage=2)]
    monkeypatch.setattr(entity_hud,'enemy_snapshot',lambda *a:{'records':rows,'scope':(1,2),'time':1.})
    calls=[];monkeypatch.setattr(entity_hud,'damage_info',lambda *a:calls.append(a[2]['damage']) or True)
    game=NS(_get_workshop_runtime=lambda:None,get_transform_x=Mock(side_effect=lambda obj:{1:2.,2:8.}[obj]))
    base=entity_hud.map_enemy_positions(game,1,2,(0,10));first=list(calls);calls.clear();typed=[]
    result=entity_hud.map_enemy_positions(game,1,2,(0,10),typed)
    assert result==base and calls==first and typed==[(2.,False,4),(8.,True,5)]
    assert game.get_transform_x.call_count==2  # cached actual positions; typed view adds no I/O

@pytest.mark.parametrize('change',('inside','dead','paused','healthy'))
def test_no_early_warning_for_non_threat_or_pause(change):
    alert=model.AdvisorAlerts();status=wall_status(hp=100);opts={'frontline':True}
    if change=='inside':status['navigation']['enemies']=((-10,False),)
    elif change=='dead':status['front_walls']['左侧']['hp']=0
    elif change=='healthy':status['navigation']['enemies']=()
    alert.update(status,{},opts,0,paused=change=='paused')
    assert not alert.update(status,{},opts,1,paused=change=='paused')

def test_breach_notice_does_not_suppress_warning_for_live_front_wall():
    # R72 keeps the old breach notice while independently evaluating the
    # current intact front wall. A notice about an old wall must not silence a
    # new threat; a dead current wall still cannot produce a warning.
    alert=model.AdvisorAlerts();status=wall_status(hp=100);opts={'frontline':True}
    status['breach']={'x':-40}
    assert not alert.update(status,{},opts,0)
    assert alert.update(status,{},opts,1)
    assert alert.panels['左侧']['phase']=='urgent'
    status['front_walls']['左侧']['hp']=0
    assert not alert.update(status,{},opts,2)
    assert not alert.panels

def test_map_focus_clamps_and_returns_to_follow_without_any_teleport():
    nav=navigation();pan=MapPan()
    assert pan.focus(nav,3,60.,now=10)
    assert pan.value(nav,11)==pytest.approx(60.)
    assert pan.value(nav,19) is None
    assert not pan.focus(nav,3,120.)
    assert pan.focus(nav,1,-30.,now=10) and pan.value(nav,11)==0
    assert pan.value(dict(nav,_scope=(5,6)),11) is None

def test_enemy_composition_uses_actual_game_kinds_and_fog_hides_all_data():
    assert '飞行幽魂 2' in model.enemy_group_caption((4,4,7))
    assert '偷冠狂徒 1' in model.enemy_group_caption((4,4,7))
    assert disclose_navigation(navigation(),True)['enemy_types']==((25.,False,4),)

class Memory:
    def __init__(self):self.data={};self.writes=[];self.allocs=0;self.frees=[]
    def put(self,at,raw):
        for i,b in enumerate(raw):self.data[at+i]=b
    def read(self,at,size):
        try:return bytes(self.data[at+i] for i in range(size))
        except KeyError:return b''
    def ptr(self,at):
        raw=self.read(at,8);return struct.unpack('<Q',raw)[0] if raw else 0
    def integer(self,at):
        raw=self.read(at,4);return struct.unpack('<i',raw)[0] if raw else 0

def query_fixture(monkeypatch,state=1,exception=False):
    mem=Memory();alloc=Mock(side_effect=lambda *a:setattr(mem,'allocs',mem.allocs+1) or 0x5000)
    free=Mock(side_effect=lambda *a:mem.frees.append(a[1]) or 1)
    kernel=NS(VirtualAllocEx=alloc,VirtualFreeEx=free)
    monkeypatch.setattr(C.windll,'kernel32',kernel)
    def write(at,buf,size):mem.put(at,C.string_at(buf,size));mem.writes.append(at);return 1
    def invoke(rva,info,obj,args,exc,result):
        assert mem.ptr(args)==0x3000 and mem.ptr(args+8)==0x5040
        mem.put(0x5040,struct.pack('<i',7));mem.put(exc,struct.pack('<Q',0x7000 if exception else 0))
        mem.put(0x6010,b'\1');C.cast(result,C.POINTER(C.c_uint64))[0]=0x6000
        return state
    core=NS(Core_GetProcessHandle=lambda:5,Core_WriteProcessMem=write,Core_CallMainThreadMethod4=invoke)
    runtime=NS(core=core,read=mem.read,ptr=mem.ptr,check_scene=Mock(),exports=lambda:{'il2cpp_runtime_invoke':0x100},record_failure=Mock())
    game=NS(pid=7,_process_generation=1)
    monkeypatch.setattr(reader,'verified_method',lambda *a:0x2000)
    monkeypatch.setattr(reader,'validate_lock_types',lambda *a:None)
    monkeypatch.setattr(reader,'native_site',lambda *a:(1,2))
    return game,runtime,mem

def test_out_enum_query_uses_return_bool_and_out_reason_and_frees_storage(monkeypatch):
    game,r,mem=query_fixture(monkeypatch)
    assert reader.locked_query(game,r,0x4000,0x3000)==(True,7)
    assert mem.frees==[0x5000] and mem.allocs==1 and r.check_scene.call_count==2

def test_timeout_cannot_free_inflight_data_or_allocate_again(monkeypatch):
    game,r,mem=query_fixture(monkeypatch,state=-2)
    with pytest.raises(WorkshopUnavailable):reader.locked_query(game,r,0x4000,0x3000)
    with pytest.raises(WorkshopUnavailable):reader.locked_query(game,r,0x4000,0x3000)
    assert not mem.frees and mem.allocs==1

def test_managed_exception_is_not_reported_as_unlocked(monkeypatch):
    game,r,mem=query_fixture(monkeypatch,exception=True)
    with pytest.raises(WorkshopUnavailable):reader.locked_query(game,r,0x4000,0x3000)
    assert mem.frees==[0x5000]

def test_new_parameter_validator_uses_verified_unity6_byref_bit_and_resolved_class():
    # Current 2.4.3 metadata: ref enum has 0x20000000. Old generic helpers are not modified.
    ints={0x4108:0x20110002};ptrs={0x2028:0x3000,0x2030:0x4000,0x4000:0x4200,0x4008:0x4100,0x5010:0x7000,0x6010:0x8000}
    core=NS(Core_ReadByte=lambda at:{0x300A:2,0x420A:18,0x410A:17}.get(at,0),Core_ReadInt=lambda at:ints.get(at,0))
    r=NS(core=core,ptr=lambda at:ptrs.get(at,0),api=lambda name,t:0x5000 if t==0x4200 else 0x6000,
         text=lambda at:{0x7000:'Player',0x8000:'LockReason'}.get(at,''))
    reader.validate_lock_types(r,0x2000)
    ints[0x4108]=0x40110002
    with pytest.raises(WorkshopUnavailable):reader.validate_lock_types(r,0x2000)

@pytest.mark.parametrize('modified',[False,True])
def test_verified_native_query_rejects_changed_entry_before_any_game_call(modified):
    body=b'abcdef';raw=b'xbcdef' if modified else body
    r=NS(base=0x1000,method_info=lambda *a:0x2000,ptr=lambda at:0x1100,read=lambda at,n:raw)
    contracts={0x100:(6,hashlib.sha256(body).hexdigest())}
    if modified:
        with pytest.raises(WorkshopUnavailable):reader.verified_method(None,r,1,'IsLocked',2,contracts)
    else:assert reader.verified_method(None,r,1,'IsLocked',2,contracts)==0x2000

@pytest.mark.parametrize('raw,expected',[(b'\1',True),(b'\0',False),(b'\2',None),(b'',None)])
def test_skill_result_is_verified_bool_and_never_changes_infinite_cheat(monkeypatch,raw,expected):
    game=NS(pid=7,_process_generation=1);r=NS(managed_info=Mock(return_value=0x6000),read=lambda *a:raw)
    monkeypatch.setattr(reader,'verified_method',lambda *a:123)
    assert reader.ability_query(game,r,0x3000) is expected
    assert r.managed_info.call_args.args==(0x3000,123)

def test_split_skill_badge_uses_each_local_player_not_p1_for_both():
    canvas=NS(create_text=Mock());status=dict(player=2,advisor={'skills':{1:({'ready':True},),2:({'ready':False},{'ready':True})}})
    model.draw_skill_status(canvas,status,1200,100,'font')
    assert '1/2' in canvas.create_text.call_args.kwargs['text']

@pytest.fixture(scope='module')
def root(ui_root):
    return ui_root

@pytest.mark.parametrize('mode',('panorama','icons','text','real','atlas','classic_combo'))
@pytest.mark.parametrize('zoom',(1.,1.5,3.,6.,8.))
def test_enemy_type_badges_focus_and_switch_off_preserve_original_geometry(root,mode,zoom):
    nav=navigation();canvas=tk.Canvas(root);h=navigation_height(nav,True,mode,zoom)
    try:
        draw_navigation(canvas,nav,1200,700,'Microsoft YaHei UI',True,False,mode=mode,zoom=zoom)
        original=[canvas.coords(i) for i in canvas.find_withtag('map_enemy')]
        canvas.delete('all')
        draw_navigation(canvas,nav,1200,700,'Microsoft YaHei UI',True,False,mode=mode,zoom=zoom,
            enemy_types=True,focus=(nav['_targets'][1],nav['_scope'],float('inf')))
        assert original==[canvas.coords(i) for i in canvas.find_withtag('map_enemy')]
        assert h==navigation_height(nav,True,mode,zoom)
        actions=[row[4] for row in canvas._map_hitboxes if len(row[4])>4 and row[4][4]=='enemy_info']
        if actions:assert all(row[0]=='enemy' and isinstance(row[1],tuple) for row in actions)
    finally:canvas.destroy()

def test_continuous_search_focus_uses_retained_drawing_without_canvas_growth(root):
    from hud_support import RetainedHUDCanvas
    nav=navigation();canvas=RetainedHUDCanvas(root);counts=[]
    try:
        for _ in range(100):
            canvas.begin_frame()
            draw_navigation(canvas,nav,1200,700,'Microsoft YaHei UI',True,False,enemy_types=True,
                focus=(nav['_targets'][1],nav['_scope'],float('inf')))
            canvas.end_frame();counts.append(len(canvas.find_all()))
        assert max(counts[3:])==min(counts[3:])
    finally:canvas.destroy()

def test_off_state_has_no_timer_no_executor_job_and_no_process_reads():
    from advisor_ui import AdvisorUI
    app=AdvisorUI();app._advisor_options=dict.fromkeys(model.OPTIONS,False);app.running=True
    app._advisor_window=app._advisor_search=None;app._advisor_future=None;app._advisor_facts={}
    app.hooker=NS(h_process=0);app.root=NS(after=Mock(side_effect=AssertionError('off timer')))
    app._advisor_alerts=model.AdvisorAlerts();app._workshop_executor=NS(submit=Mock(side_effect=AssertionError('off job')))
    for _ in range(1000):app._advisor_pulse()
    assert app._advisor_timer is None

def test_shutdown_waits_for_inflight_query_without_blocking_or_repeating_survey():
    from advisor_ui import advisor_close_guard
    from concurrent.futures import Future
    pending=Future();pending.set_running_or_notify_cancel();callbacks=[];calls=[]
    owner=NS(_advisor_future=pending,root=NS(after=lambda ms,fn:callbacks.append(fn)),running=True,_advisor_wake=Mock())
    close=advisor_close_guard(lambda obj:calls.append('original'))
    close(owner);close(owner)
    assert not calls and len(callbacks)==1 and owner._advisor_draining
    pending.set_result(None);callbacks.pop()()
    assert calls==['original'] and not owner._advisor_draining and owner._advisor_wake.call_count==1

def test_old_native_and_gameplay_modules_preserved_except_explicit_r72_r73_additions():
    before=json.loads((ROOT/'scratch/session_r68/before_manifest.json').read_text(encoding='utf-8'))
    # R75 reviews the native F3 gem gates and dedicated building callback
    # separately in test_building_downgrade_r75; these modules stay identical.
    from native_wallet_contract_r83 import python_before_wallet, BASE
    treasury=(ROOT/'treasury_link.py').read_text(encoding='utf8')
    python_before_wallet(treasury,'treasury_link.py','TreasuryLink',('transfer',))
    assert hashlib.sha256((BASE/'treasury_link.py').read_bytes()).hexdigest()==before['treasury_link.py']
    for name in ('workshop_runtime.py','wall_status.py',
        'npc_hud.py','entity_health.py','hud_viewports.py','feature_memory.py'):
        raw=(ROOT/name).read_bytes()
        if name=='entity_health.py':
            import ast
            baseline=(ROOT/'tests/r91_entity_health_before.py').read_bytes()
            current=ast.parse(raw);old_health=ast.parse(baseline)
            body=next(n for n in current.body if isinstance(n,ast.FunctionDef) and n.name=='cluster_health').body
            assert ast.dump(body[0],include_attributes=False)==ast.dump(ast.parse("cluster['tax_due']=any(item.get('tax_due',False) for item in items)").body[0],include_attributes=False)
            del body[0]
            assert ast.dump(current,include_attributes=False)==ast.dump(old_health,include_attributes=False)
            raw=baseline
        if name=='hud_viewports.py':
            # R92 only routes the two new optional cue tuples into each viewport.
            for line in ("    result['payment_cues'] = tuple(b for b in result.get('payment_cues',()) if b.get('player')==view['player'])\n",
                         "    result['hermit_cues'] = tuple(b for b in result.get('hermit_cues',()) if lo<=b['x']<=hi)\n"):
                encoded=line.replace('\n','\r\n').encode() if b'\r\n' in raw else line.encode()
                assert raw.count(encoded)==1
                raw=raw.replace(encoded,b'',1)
        if name=='workshop_runtime.py':
            from native_audit_contract_r86 import workshop_before_audit_bytes
            raw=workshop_before_audit_bytes(raw)
        if name=='feature_memory.py':
            # R89 adds only the final-result verifier; old classes/functions stay exact.
            import ast
            old_raw=(ROOT/'scratch/session_r89/before/feature_memory.py').read_bytes()
            assert hashlib.sha256(old_raw).hexdigest()==before[name]
            current=ast.parse(raw);old=ast.parse(old_raw)
            new=next(n for n in current.body if isinstance(n,ast.FunctionDef) and n.name=='restoration_mismatches')
            assert hashlib.sha256(ast.dump(new,include_attributes=False).encode()).hexdigest()=='f480a6980fff1ba0207c60a7adc60c58dac9aaa6bdc500242a971f1eaf0e3b59'
            current.body.remove(new)
            assert ast.dump(current,include_attributes=False)==ast.dump(old,include_attributes=False)
            raw=old_raw
        assert hashlib.sha256(raw).hexdigest()==before[name]
    # R73 changes only four BasicActions methods to route/clean the new worker
    # feature; the previous camp/archer/commerce bodies must remain identical.
    import ast
    old_basic=ast.parse((ROOT/'scratch/session_r73/before/basic_actions.py').read_text(encoding='utf-8'))
    new_basic=ast.parse((ROOT/'basic_actions.py').read_text(encoding='utf-8'))
    methods=lambda t:{n.name:ast.dump(n) for c in t.body if isinstance(c,ast.ClassDef) and c.name=='BasicActions'
        for n in c.body if isinstance(n,ast.FunctionDef)}
    a,b=methods(old_basic),methods(new_basic)
    assert b.keys()-a.keys()=={'_read_owned_value'} and a.keys()<=b.keys()
    assert {k for k in a if a[k]!=b[k]}=={'__init__','set_feature','tick','clear','_maintain','_apply','_restore'}
    # R76 only adds a QuickPay refresh and an idle return; the old camp and
    # archer maintenance remains identical after removing those two nodes.
    old_method=next(n for c in old_basic.body if isinstance(c,ast.ClassDef) and c.name=='BasicActions' for n in c.body if isinstance(n,ast.FunctionDef) and n.name=='_maintain')
    new_method=next(n for c in new_basic.body if isinstance(c,ast.ClassDef) and c.name=='BasicActions' for n in c.body if isinstance(n,ast.FunctionDef) and n.name=='_maintain')
    del new_method.body[3:5]
    assert ast.dump(old_method)==ast.dump(new_method)
    # R72 F2 operation remains byte-for-byte AST identical. R73 only adds the
    # owned worker-patch observation to the existing status queue.
    old=ast.parse((ROOT/'scratch/session_r73/before/feature_status.py').read_text(encoding='utf-8'))
    current=ast.parse((ROOT/'feature_status.py').read_text(encoding='utf-8'))
    query=next(n for n in current.body if isinstance(n,ast.FunctionDef) and n.name=='query_features')
    mount_index=next(i for i,n in enumerate(query.body) if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='mount')
    expected=ast.parse("mount=getattr(game,'_mount_cooldown',None)\nif mount and mount.enabled and getattr(mount,'error',None):\n states.pop('mount_skill_no_cd',None);unknown.append('mount_skill_no_cd')").body
    assert [ast.dump(n) for n in query.body[mount_index:mount_index+2]]==[ast.dump(n) for n in expected]
    del query.body[mount_index:mount_index+2]
    index=next(i for i,n in enumerate(query.body) if isinstance(n,ast.Assign) and
        isinstance(n.targets[0],ast.Name) and n.targets[0].id=='courage')
    assert ast.unparse(query.body[index+1]).startswith('value = courage.observed()')
    assert isinstance(query.body[index+2],ast.If) and "unknown.append('worker_courage')" in ast.unparse(query.body[index+2])
    del query.body[index:index+3]
    dry_index=next(i for i,n in enumerate(query.body) if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='dry')
    expected=ast.parse("dry=getattr(basic,'coins_stay_dry',None)\nvalue=dry.observed() if dry is not None else False\nif value is None:unknown.append('coins_stay_dry')\nelse:\n states['coins_stay_dry']=value\n if basic and 'coins_stay_dry' in basic.enabled:basic.enabled['coins_stay_dry']=value").body
    assert [ast.dump(n) for n in query.body[dry_index:dry_index+3]]==[ast.dump(n) for n in expected]
    del query.body[dry_index:dry_index+3]
    index=next(i for i,n in enumerate(query.body) if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='quick')
    assert "quick.observed()" in ast.unparse(query.body[index+1])
    assert "unknown.append('fast_coins')" in ast.unparse(query.body[index+2])
    del query.body[index:index+3]
    assert ast.dump(current)==ast.dump(old)

@pytest.mark.parametrize('language',('zh','en'))
def test_actual_ui_new_windows_search_focus_preferences_and_original_features(monkeypatch,tmp_path,language,ui_root):
    import ui_language
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path))
    monkeypatch.setattr('threading.Thread.start',lambda *a:None)
    monkeypatch.setattr('webbrowser.open',Mock(side_effect=AssertionError('unexpected browser')))
    main=importlib.machinery.SourceFileLoader('advisor_actual_ui_'+language,str(ROOT/'KingdomTrainer.pyw')).load_module()
    main._find_trainer_core_dll=lambda:str(ROOT/'scratch/session_r68/native/trainer_core.dll')
    root=ui_root;root.withdraw();existing=set(root.winfo_children());monkeypatch.setattr(root,'after',lambda *args:'timer')
    app=None
    try:
        app=main.TrainerGUI(root);ui_language.set_language(root,language)
        original=dict(app.cheat_states);assert not any(v.get() for v in app.advisor_vars.values())
        app.open_advisor_details();app.open_advisor_search()
        app._hud_options={'hud':True,'map_master':True,'minimap':True,'map_categories':MAP_CATEGORIES}
        app._latest_hud_status={'navigation':navigation()}
        app._advisor_update_search(app._latest_hud_status)
        assert app._advisor_results.size()==4
        app._advisor_results.selection_set(0);app._advisor_focus()
        assert app.overlay.advisor_focus[0]==navigation()['_targets'][1]
        app._advisor_facts={'detail':dict(name='农庄',x=16,price=8,currency=0,locked=True,lock_reason=10,
            farm=dict(stable=False,count=6,capacity=6),construction=dict(percent=60,state='施工中'),upgrades=((0,'马厩'),))}
        app._advisor_update_details(app._latest_hud_status)
        text=app._advisor_detail_text.get('1.0','end')
        if language=='en':assert not ui_language.CJK.search(text),text
        else:assert '6 / 6' in text and '60%' in text and '马厩隐士' in text
        app.advisor_vars['staff'].set(True);app.advisor_options_changed()
        assert app._load_user_preferences()['advisor']['staff']
        assert app.cheat_states==original and not app.hooker.h_process
        app._advisor_close_details();app._advisor_search.destroy()
    finally:
        ui_language.set_language(root,'zh')
        if app:
            app.running=False;app._workshop_executor.shutdown(wait=False,cancel_futures=True);app.overlay.close();app.mouse_pointer.hide()
        for child in set(root.winfo_children())-existing:child.destroy()
