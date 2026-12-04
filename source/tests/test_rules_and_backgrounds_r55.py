"""Real bounded resolver, persistent gate ownership, preferences and unchanged map geometry."""
import concurrent.futures
import copy
import hashlib
import itertools
import json
from pathlib import Path
import struct
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock
import tkinter as tk
import pytest

from advanced_rules import AdvancedRules,LABELS
from advanced_rules_ui import AdvancedRulesUI,configs,integrate_configs
from camp_preference import CampPreference
from feature_memory import FeatureMemory,MEMORY_EXEMPT_CHEATS,clean_snapshot
from rule_gates_generated import CAMP_GATE
from rule_runtime import RuleBindings,OwnedPatch,adopt_gate,qwords
import rule_runtime
from workshop_runtime import WorkshopUnavailable
from test_npc_sources_r42 import Memory
from test_kingdom_footer_r54 import navigation,information
from test_split_hud import m
from map_clock_hud import draw_navigation,MAP_MODE_LABELS
from hud_support import RetainedHUDCanvas
from hud_viewports import viewport_status


class Metadata:
    def __init__(self):
        self.game=Memory();self.game.h_process=1;g=self.game
        self.bindings=RuleBindings.__new__(RuleBindings)
        b=self.bindings;b.game=g;b.scope=(g.pid,g._process_generation)
        b.methods={};b.method_tables={};b.parameter_types={};self.type_classes={}
        b.runtime=NS(ptr=g.read_ptr,text=lambda p:(g.read_mem(p,128) or b'').split(b'\0')[0].decode(),
                     api=lambda name,kind:self.type_classes[kind],class_name=g.runtime.class_name,fields=g.runtime.fields)
        self.initialized=[]
        b._initialize_methods=lambda klass:self.initialized.append(klass)

    def text(self,s):
        address=self.game.alloc();self.game.put(address,s.encode()+b'\0');return address

    def klass(self,name,namespace='',parent=0):
        g=self.game;k=g.alloc();g.ptr(k+0x10,self.text(name));g.ptr(k+0x18,self.text(namespace));g.ptr(k+0x58,parent)
        return k

    def kind(self,code,name=None,namespace='System',byref=False):
        g=self.game;p=g.alloc();g.integer(p+8,(code<<16)|(0x40000000 if byref else 0))
        if name:self.type_classes[p]=self.klass(name,namespace)
        return p

    def method(self,k,name,parameters=(),result=0,generic=False):
        g=self.game;p=g.alloc();g.ptr(p,0x777000);g.ptr(p+0x18,self.text(name));g.ptr(p+0x20,k)
        g.ptr(p+0x28,result);g.ptr(p+0x30,g.alloc())
        for i,kind in enumerate(parameters):g.ptr(g.read_ptr(p+0x30)+i*8,kind)
        g.put(p+0x52,bytes([len(parameters),int(generic)]));return p

    def table(self,k,rows,tail=()):
        g=self.game;t=g.alloc();g.ptr(k+0x98,t);g.put(k+0x120,struct.pack('<H',len(rows)))
        for i,row in enumerate((*rows,*tail)):g.ptr(t+i*8,row)
        return t


def test_method_enumeration_stops_at_native_count_and_cache_performs_zero_reads():
    meta=Metadata();k=meta.klass('Component','UnityEngine');p=meta.method(k,'get_gameObject')
    meta.table(k,[p],tail=[p,p,p])
    assert meta.bindings.method_info(k,'get_gameObject',0)==p
    reads=meta.game.reads
    for _ in range(100):assert meta.bindings.method_info(k,'get_gameObject',0)==p
    assert meta.game.reads==reads


def test_same_info_repeated_in_one_table_is_deduplicated_but_distinct_entries_remain_ambiguous():
    meta=Metadata();k=meta.klass('Component');p=meta.method(k,'get_gameObject')
    meta.table(k,[p,p]);assert meta.bindings.method_info(k,'get_gameObject',0)==p
    meta=Metadata();k=meta.klass('Component');p=meta.method(k,'get_gameObject');q=meta.method(k,'get_gameObject')
    meta.table(k,[p,q])
    with pytest.raises(WorkshopUnavailable,match='多个入口'):meta.bindings.method_info(k,'get_gameObject',0)


def test_lazy_component_table_is_initialized_once_and_exact_type_bool_overload_selected():
    meta=Metadata();g=meta.game;b=meta.bindings
    component=meta.klass('Component','UnityEngine');player_class=meta.klass('Player',parent=component)
    kind=meta.kind(0x12,'Type');boolean=meta.kind(0x02);wrong=meta.kind(0x12,'Transform','UnityEngine')
    good=meta.method(component,'GetComponentsInChildren',(kind,boolean))
    generic=meta.method(component,'GetComponentsInChildren',(boolean,wrong),generic=True)
    unrelated=meta.method(component,'GetComponentsInChildren',(wrong,boolean))
    g.put(component+0x120,struct.pack('<H',3))
    def initialize(k):meta.initialized.append(k);meta.table(k,[generic,unrelated,good])
    b._initialize_methods=initialize
    args=dict(parameters=('System.Type','System.Boolean'),owner=('UnityEngine','Component'))
    assert b.method_info(player_class,'GetComponentsInChildren',2,**args)==good
    assert meta.initialized==[component]
    reads=g.reads;assert b.method_info(player_class,'GetComponentsInChildren',2,**args)==good
    assert g.reads==reads


@pytest.mark.parametrize('invalid',['generic','byref','namespace','wrong_type','ambiguous'])
def test_bad_skill_overloads_never_receive_an_invocation(invalid):
    meta=Metadata();k=meta.klass('Component','UnityEngine' if invalid!='namespace' else 'Foreign')
    kind=meta.kind(0x12,'Type' if invalid!='wrong_type' else 'Object',byref=invalid=='byref')
    boolean=meta.kind(0x02);p=meta.method(k,'GetComponentsInChildren',(kind,boolean),generic=invalid=='generic')
    rows=[p]
    if invalid=='ambiguous':rows.append(meta.method(k,'GetComponentsInChildren',(kind,boolean)))
    meta.table(k,rows)
    with pytest.raises(WorkshopUnavailable):meta.bindings.method_info(k,'GetComponentsInChildren',2,
        parameters=('System.Type','System.Boolean'),owner=('UnityEngine','Component'))


def test_projectile_getter_uses_the_component_owner_and_gameobject_return_type():
    meta=Metadata();k=meta.klass('Component','UnityEngine');game_object=meta.kind(0x12,'GameObject','UnityEngine')
    p=meta.method(k,'get_gameObject',result=game_object);meta.table(k,[p],tail=[p]*8)
    assert meta.bindings.method(k,'get_gameObject',0,parameters=(),owner=('UnityEngine','Component'),
                                returns='UnityEngine.GameObject')==0x777000


def test_skill_query_calls_real_selected_overload_with_inactive_children_and_exact_type():
    meta=Metadata();g=meta.game;b=meta.bindings
    k=meta.klass('Component','UnityEngine');player=g.player;g.ptr(player,k)
    go_class=meta.klass('GameObject','UnityEngine');go=g.alloc();g.ptr(go,go_class);g.ptr(go+0x10,g.alloc())
    getter=meta.method(k,'get_gameObject',result=meta.kind(0x12,'GameObject','UnityEngine'))
    p=meta.method(go_class,'GetComponentsInChildren',(meta.kind(0x12,'Type'),meta.kind(0x02)))
    meta.table(k,[getter]);meta.table(go_class,[p]);ability=g.alloc();array=g.array([ability]);calls=[]
    b.managed_type=lambda name:0x123400
    b.runtime.managed_info=lambda *args:calls.append(args) or (go if args[1]==getter else array)
    service=AdvancedRules(g);service.bindings=b
    assert service._children(player,'RulerAbility')==(ability,)
    assert calls==[(player,getter),(go,p,0x123400,True)]


@pytest.mark.parametrize('count',[2049,65535])
def test_invalid_method_counts_fail_without_reading_an_unbounded_table(count):
    meta=Metadata();k=meta.klass('Component');meta.game.put(k+0x120,struct.pack('<H',count))
    with pytest.raises(WorkshopUnavailable,match='结构'):meta.bindings.method_info(k,'get_gameObject',0)


@pytest.fixture
def camp_gate(monkeypatch):
    g=Memory();g.writes=[]
    def write(address,data,*_):g.writes.append((address,bytes(data)));g.put(address,data)
    target=0x1000000;callee=target+0x2000;site=32;at=target+site;region=target+0x4000000;ctx=region+0x1000
    original=b'\xE8'+struct.pack('<i',callee-at-5);body=b'A'*site+original+b'Z'*123
    row={'klass':'Forest','method':'UpdateRegion','params':0,'site':site,'size':len(body),
         'sha256':hashlib.sha256(body).hexdigest(),'callee':('ForestItem','FadeAndRemove'),'callee_params':1}
    monkeypatch.setitem(rule_runtime.CONTRACTS,'camp',row)
    info=g.alloc();g.ptr(info,target)
    b=NS(game=g,runtime=NS(ptr=g.read_ptr),valid=lambda:None,klass=lambda name:name,
         method_info=lambda *args:info,method=lambda *args:callee,write=write)
    context=qwords(0,111,222,333,444)
    code=CAMP_GATE.replace(qwords(0x1111222233334444),qwords(ctx)).replace(qwords(0x5555666677778888),qwords(callee))
    g.put(target,body[:site]+b'\xE8'+struct.pack('<i',region-at-5)+body[site+5:])
    g.put(region,code);g.put(ctx,qwords(1)+context[8:])
    return g,b,target,region,ctx,context,body


def reclaim(camp_gate):
    g,b,target,region,ctx,context,body=camp_gate
    return adopt_gate(b,'camp',CAMP_GATE,(0x1111222233334444,0x5555666677778888),context)


def test_reopen_reclaims_only_verified_gate_without_writes_then_manual_off_restores_original(camp_gate):
    g,b,target,region,ctx,context,body=camp_gate
    first=reclaim(camp_gate);assert first.enabled and first.observed() is True and first.region==region
    assert not g.writes
    second=reclaim(camp_gate);assert second.observed() is True and not g.writes
    second.disable();assert g.read_mem(target,len(body))==body and g.read_mem(ctx,8)==qwords(0)


@pytest.mark.parametrize('part',['gate','types','original_body','enabled','unaligned_call'])
def test_foreign_or_modified_camp_gate_cannot_be_adopted_or_overwritten(camp_gate,part):
    g,b,target,region,ctx,context,body=camp_gate
    address={'gate':region+8,'types':ctx+8,'original_body':target+5,'enabled':ctx,'unaligned_call':target+33}[part]
    g.put(address,b'\x77')
    with pytest.raises(WorkshopUnavailable):reclaim(camp_gate)
    assert not g.writes


def test_unpatched_camp_is_not_mistaken_for_a_saved_gate(camp_gate):
    g,b,target,region,ctx,context,body=camp_gate;g.put(target,body)
    assert reclaim(camp_gate) is None and not g.writes


@pytest.mark.parametrize('value',[False,True])
@pytest.mark.parametrize('memory_mode',['global','save'])
def test_camp_preference_survives_app_restarts_and_any_profile_change(tmp_path,value,memory_mode):
    path=tmp_path/'camp_preference.json';store=CampPreference(path);assert not store.enabled and not path.exists()
    store.set_enabled(value)
    memory=FeatureMemory(tmp_path/'feature_memory.json')
    for enabled in (False,True,False):
        memory.data.update(enabled=enabled,guard=not enabled,mode=memory_mode);memory.flush()
        assert 'preserve_camps' not in clean_snapshot({'cheats':{'preserve_camps':not value}})['cheats']
        assert CampPreference(path).enabled is value
    assert set(json.loads(path.read_text()))=={'schema','enabled'}


def test_failed_preference_write_does_not_change_state_or_destroy_previous_file(tmp_path,monkeypatch):
    path=tmp_path/'camp_preference.json';store=CampPreference(path);store.set_enabled(True);before=path.read_bytes()
    monkeypatch.setattr(Path,'replace',Mock(side_effect=OSError('disk full')))
    with pytest.raises(OSError):store.set_enabled(False)
    assert store.enabled and path.read_bytes()==before and not list(tmp_path.glob('camp_*.tmp'))


def test_default_camp_poll_has_zero_game_reads_writes_files_or_queued_work():
    class Forbidden:
        def __getattr__(self,key):pytest.fail('unexpected game access: '+key)
    owner=NS(_camp_preference=NS(enabled=False),_camp_reconcile=False,hooker=Forbidden(),root=Forbidden())
    for i in range(10000):AdvancedRulesUI.sample_camp_preference(owner,True,i)


def test_pending_restore_does_not_show_enabled_until_the_native_gate_is_confirmed(ui_root,tmp_path):
    store=CampPreference(tmp_path/'camp.json');store.set_enabled(True)
    row=tk.Frame(ui_root);button=tk.Button(row)
    app=NS(cheat_states={'preserve_camps':False},cheat_widgets={'preserve_camps':{'button':button,'row':row}},
           _camp_preference=store,hooker=NS(h_process=1))
    m.TrainerGUIBase.update_cheat_ui(app,'preserve_camps');assert button.cget('text')=='等待恢复'
    app.cheat_states['preserve_camps']=True
    m.TrainerGUIBase.update_cheat_ui(app,'preserve_camps');assert '已开启' in button.cget('text')


def test_all_four_features_reuse_existing_groups_without_reordering_or_omitting_old_features():
    old=[row for row in m.CHEATS if row['id'] not in LABELS];combined=integrate_configs(old)
    assert [row for row in combined if row['id'] not in LABELS]==old
    assert len({row['id'] for row in combined})==len(combined)
    old_groups={r['category'] for r in old if r['tab']=='general'}
    assert all(row['category'] in old_groups and row['desc'] and len(row['desc'])<50 for row in configs())
    groups=[r['category'] for r in combined if r['tab']=='general' and not r.get('custom_basic')]
    for row in configs():
        indices=[i for i,g in enumerate(groups) if g==row['category']]
        assert indices==list(range(min(indices),max(indices)+1))


class PreferenceOwner(AdvancedRulesUI):
    def __init__(self,path):
        self._camp_preference=CampPreference(path);self._camp_reconcile=self._camp_preference.known
        self._camp_restore_due=0.;self._camp_restore_queued=False;self._camp_restore_error=None
        self.hooker=NS(h_process=1,pid=7,_process_generation=1,scene_identity=lambda:(7,8,9))
        self.running=True;self.callbacks=[];self.root=NS(after=lambda delay,callback:self.callbacks.append(callback))
        self.cheat_states={key:False for key in LABELS};self.cheat_widgets={};self._workshop_jobs=[]
        self.log=Mock();self.overlay=NS(notify_workshop=Mock());self.update_cheat_ui=Mock()
        self.actions=[];self.service=NS(enabled=dict(self.cheat_states),bindings=NS(scope=(7,1)))
        self.service.set_feature=self.apply
        def submit(operation):
            future=concurrent.futures.Future()
            try:future.set_result(operation())
            except Exception as error:future.set_exception(error)
            return future
        self._workshop_executor=NS(submit=submit)
    def rule_service(self):self.hooker._advanced_rules=self.service;return self.service
    def apply(self,key,on):
        self.actions.append((key,on));self.service.enabled[key]=on
        return {'enabled':on,'message':LABELS[key]+('已开启' if on else '已关闭')}
    def drain(self):
        while self.callbacks:self.callbacks.pop(0)()
        while self._workshop_jobs:
            future,callback=self._workshop_jobs.pop(0)
            try:result=future.result()
            except Exception as error:result=error
            callback(result)


def test_reopen_auto_applies_once_then_manual_off_is_independently_saved(tmp_path):
    path=tmp_path/'camp.json';CampPreference(path).set_enabled(True)
    app=PreferenceOwner(path)
    app.sample_camp_preference(True,100.);app.sample_camp_preference(True,101.)
    assert len(app.callbacks)==1 and not app.cheat_states['preserve_camps']
    app.drain();assert app.cheat_states['preserve_camps'] and app.actions==[('preserve_camps',True)]
    for i in range(1000):app.sample_camp_preference(True,102.+i)
    assert not app.callbacks and len(app.actions)==1
    app.request_advanced_rule('preserve_camps');app.drain()
    assert not app.cheat_states['preserve_camps'] and not CampPreference(path).enabled
    assert app.actions[-1]==('preserve_camps',False)


def test_camp_can_be_selected_before_game_start_without_claiming_native_state(tmp_path):
    app=PreferenceOwner(tmp_path/'camp.json');app.hooker.h_process=0
    assert app.request_advanced_rule('preserve_camps')
    assert app._camp_preference.enabled and not app.cheat_states['preserve_camps'] and not app.actions
    app.hooker.h_process=1;app.sample_camp_preference(True,1.);app.drain()
    assert app.cheat_states['preserve_camps']


def test_automatic_camp_failure_keeps_preference_and_does_not_repeat_notifications(tmp_path):
    path=tmp_path/'camp.json';CampPreference(path).set_enabled(True);app=PreferenceOwner(path)
    app.service.set_feature=Mock(side_effect=WorkshopUnavailable('foreign patch'))
    app.sample_camp_preference(True,100.);app.drain()
    assert CampPreference(path).enabled and not app.cheat_states['preserve_camps']
    app.sample_camp_preference(True,app._camp_restore_due+1.);app.drain()
    assert app.log.call_count==1 and app.overlay.notify_workshop.call_count==1


def test_app_close_retains_only_confirmed_enabled_camp_and_other_rules_are_closed():
    rules=NS(enabled={'preserve_camps':True},patches={'camp':NS(observed=lambda:True)},close=Mock())
    hooker=NS(h_process=0,_advanced_rules=rules,detach=Mock())
    app=NS(_camp_preference=NS(enabled=True),hooker=hooker,cheat_states={},running=True,
        exit_survey_gate=lambda:True,shutdown_standalone_runtime=Mock(),
        overlay=NS(close=Mock()),root=NS(withdraw=Mock(),destroy=Mock()))
    app.camp_rules_to_keep=lambda:AdvancedRulesUI.camp_rules_to_keep(app)
    from campaign_tools_ui import CampaignToolsUI
    app._finish_confirmed_close=lambda:m.TrainerGUIBase._finish_confirmed_close(app)
    app.finish_campaign_on_close=lambda callback:CampaignToolsUI.finish_campaign_on_close(app,callback)
    m.TrainerGUIBase.on_close(app)
    rules.close.assert_called_once_with(exclude=MEMORY_EXEMPT_CHEATS)
    hooker.detach.assert_called_once_with(keep_rules=MEMORY_EXEMPT_CHEATS,diagnostic_reason='app_closing')
    assert not app.running


def test_restart_cannot_reuse_stale_rule_enabled_flags(monkeypatch):
    import advanced_rules
    g=NS(pid=2,_process_generation=2)
    service=AdvancedRules(g);service.bindings=NS(scope=(1,1));service.enabled={k:True for k in LABELS}
    new_binding=NS(scope=(2,2));monkeypatch.setattr(advanced_rules,'RuleBindings',lambda game:new_binding)
    assert service._binding() is new_binding and not any(service.enabled.values())
    assert service.authority_scope is None and not service.patches


def test_disabling_unclaimed_camp_during_loading_stays_pending_instead_of_claiming_success():
    game=NS(h_process=1,is_gameplay_ready=lambda:False,_workshop_lock=threading.RLock())
    service=AdvancedRules(game)
    with pytest.raises(WorkshopUnavailable,match='载入后'):service.set_feature('preserve_camps',False)
    assert not service.patches and not service.enabled['preserve_camps']


def test_navigation_section_groups_background_controls_and_keeps_settings_independent(production_hud):
    app,ui=production_hud
    rows=ui.search_rows(ui.page)['navigation']
    controls={str(widget.cget('variable')):widget for widget,_,_ in rows if isinstance(widget,tk.Checkbutton)}
    backgrounds=(app.minimap_background,app.minimap_label_background,app.information_background)
    assert len({controls[str(var)]._rim.master for var in backgrounds})==1
    for var in (app.map_master_enabled,app.information_enabled,app.minimap_zero_level,app.minimap_trees,
                app.minimap_workers,app.minimap_farmers):
        assert str(var) in controls
    for var in backgrounds:
        var.set(True)
        control=controls[str(var)]
        state=control.cget('state'),control.cget('onvalue'),control.cget('offvalue'),control.getvar(str(var))
        control.invoke()
        assert not var.get(), (control.cget('text'),state,control.getvar(str(var)))


@pytest.mark.parametrize('mode',tuple(MAP_MODE_LABELS))
@pytest.mark.parametrize('zoom',(1.,1.5,3.,6.,8.))
def test_name_background_toggle_changes_only_its_rectangles_and_preserves_all_targets(ui_root,mode,zoom):
    canvases=[];snapshots=[]
    for enabled in (False,True):
        c=tk.Canvas(ui_root);canvases.append(c)
        draw_navigation(c,navigation(),1280,900,'Microsoft YaHei UI',True,True,mode=mode,zoom=zoom,
            icon_layout='ground',information=True,management=information(),label_background=enabled)
        snapshots.append([(c.type(i),c.coords(i),tuple(c.gettags(i)),
                          c.itemcget(i,'text') if c.type(i)=='text' else '',
                          c.itemcget(i,'fill') if c.type(i)!='image' else '')
                          for i in c.find_all() if 'map_landmark_label_background' not in c.gettags(i)])
    assert snapshots[0]==snapshots[1]
    assert canvases[0]._map_hitboxes==canvases[1]._map_hitboxes
    assert canvases[0]._map_details==canvases[1]._map_details
    assert canvases[0]._information_panel_bounds==canvases[1]._information_panel_bounds
    assert not canvases[0].find_withtag('map_landmark_label_background')
    for c in canvases:c.destroy()


@pytest.mark.parametrize('mode',tuple(MAP_MODE_LABELS))
def test_switching_all_backgrounds_on_retained_canvas_preserves_every_npc_and_world_bar(ui_root,mode):
    source=json.loads((Path(__file__).resolve().parents[3]/'scratch/session_r42/live_verified.json').read_text(encoding='utf-8'))['status']
    overlay=m.BossOverlay(ui_root,NS(h_process=0));overlay.integrity_ok=True;overlay.minimap_mode=mode
    overlay.information_enabled=True;overlay.minimap_icon_layout='ground';overlay.canvas=RetainedHUDCanvas(ui_root)
    covered=set()
    try:
        for center in sorted({round(row['x']/15)*15 for row in source['on_screen_citizens']}):
            view=dict(player=1,player_x=center,cam_x=center,cam_w=40.,cam_min_x=center-20.,cam_max_x=center+20.,rect=(0,0,1,1),steed=None)
            frame=viewport_status(source,view);frame['navigation']=navigation();frame['kingdom_information']=information()
            expected=None;targets=None
            for map_bg,label_bg,info_bg in itertools.product((True,False),repeat=3):
                overlay.minimap_background=map_bg;overlay.minimap_label_background=label_bg;overlay.information_background=info_bg
                overlay._tier_preferences={};overlay._draw_hud_frame(copy.deepcopy(frame),1280,900,{},1.,1.,False)
                canvas=overlay.canvas;covered.update(canvas._npc_covered_uids)
                world=tuple((canvas.type(i),canvas.coords(i)) for i in canvas.find_withtag('__hud_world') if canvas.itemcget(i,'state')!='hidden')
                if expected is None:expected=world;targets=list(canvas._map_hitboxes)
                assert world==expected and canvas._map_hitboxes==targets
                if not label_bg:
                    assert not any(canvas.itemcget(i,'state')!='hidden' for i in canvas.find_withtag('map_landmark_label_background'))
        assert len(covered)==107
    finally:overlay.canvas.destroy();overlay.canvas=None;overlay.close()
