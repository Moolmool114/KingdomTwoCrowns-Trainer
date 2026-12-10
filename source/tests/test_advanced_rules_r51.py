"""Ownership, scoped writes, partial failure and lifecycle contracts for new rules."""
from types import SimpleNamespace as NS
import hashlib,struct,threading
import pytest
import advanced_rules
from advanced_rules import AdvancedRules,LABELS
from rule_runtime import OwnedPatch
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable, bind_scene_task
from test_npc_sources_r42 import Memory

@pytest.fixture
def env(monkeypatch):
    g=Memory();g.writes=[];g._workshop_lock=threading.RLock()
    g.scene_identity=lambda:(g.managers,g.kingdom,55,66,77,88,99)
    g.is_gameplay_ready=lambda:True
    def write(address,data):g.writes.append((address,bytes(data)));g.put(address,data);return True
    g.write_mem=write;g.write_float=lambda p,v:write(p,struct.pack('<f',v));g.write_byte=lambda p,v:write(p,bytes([v]))
    g.runtime.refresh_scene=lambda:g.scene_identity();g.runtime.invalidate_scene=lambda:None
    b=NS(game=g,runtime=g.runtime,scope=(g.pid,g._process_generation),write=lambda p,d,*args:write(p,d))
    s=AdvancedRules(g);s.bindings=b
    monkeypatch.setattr(advanced_rules,'native_site',lambda game,obj:game.identity(obj))
    return s,g,b

def skill(g,kind='RulerAbility'):
    obj,_,_,_=g.actor(kind,0)
    g.ptr(obj,g.alloc())  # A live IL2CPP object has a class pointer before its native handle.
    fields={'cooldown':0x40,'nextActivationTime':0x44,'isCooldownAnimationOver':0x48,'<player>k__BackingField':0x50}
    if kind=='HermesStaff':fields={'_itemCooldown':0x40,'_nextActivationTime':0x44,'_player':0x50,'_cooldownAddPerTroll':0x58}
    g.schemas[kind]=fields;g.put(obj+0x40,struct.pack('<ff',20.,100.));g.put(obj+0x48,b'\0');g.ptr(obj+0x50,g.player)
    if kind=='HermesStaff':g.put(obj+0x58,struct.pack('<f',3.))
    return obj

def test_disabled_rules_have_zero_io_no_tasks_and_no_auto_binding(env):
    s,g,b=env;s.executor=NS(submit=lambda *a:pytest.fail('disabled worker'))
    reads=g.reads
    for _ in range(1000):s.tick();assert not any(s.observe().values())
    s.close();assert g.reads==reads and not g.writes

def test_scene_invalidation_remains_cache_only(env):
    s,g,b=env;s.patches['fire']=NS(region=0x800000,context=0x801000)
    reads=g.reads;s.clear_scene();assert g.reads==reads and not g.writes and s._invalidate_fire

@pytest.mark.parametrize('key',['maxBeggars','maxResidents','maxNumSteeds','disableDaySpawns'])
def test_excluded_requests_are_not_accepted_or_written(env,key):
    s,g,b=env
    with pytest.raises(WorkshopUnavailable):s.set_feature(key,True)
    assert not g.writes and not any(s.enabled.values())

def test_owned_call_changes_only_operand_and_restores_without_touching_neighbor(env):
    s,g,b=env;address=0x910000;original=b'\xE8\1\2\3\4';patched=b'\xE8\5\6\7\10'
    g.put(address,b'PRE'+original+b'POST');p=OwnedPatch(b,address+3,original,patched,operand_only=True)
    p.enable();assert p.observed();assert g.read_mem(address,12)==b'PRE'+patched+b'POST'
    p.disable();assert g.read_mem(address,12)==b'PRE'+original+b'POST'
    assert all(a==address+4 and len(data)==4 for a,data in g.writes)

def test_external_opcode_change_is_preserved_and_disables_our_gate(env):
    s,g,b=env;at=0x910000;ctx=0x920000;original=b'\xE8\1\2\3\4';patched=b'\xE8\5\6\7\10'
    g.put(at,original);g.put(ctx,b'\0'*8);p=OwnedPatch(b,at,original,patched,ctx,True);p.enable()
    foreign=b'\xE9\5\6\7\10';g.put(at,foreign)
    with pytest.raises(WorkshopUnavailable):p.disable()
    assert g.read_mem(at,5)==foreign and g.read_mem(ctx,8)==b'\0'*8
    assert not p.enabled

def test_reenable_checks_whole_function_with_owned_bytes_normalized(env):
    s,g,b=env;at=0x910000;original=b'\xE8\1\2\3\4';patched=b'\xE8\5\6\7\10';body=b'prefix'+original+b'suffix'
    g.put(at,body);p=OwnedPatch(b,at+6,original,patched,operand_only=True,guard=(at,len(body),hashlib.sha256(body).hexdigest(),6))
    p.enable();assert p.validate();p.disable();g.put(at,b'changed')
    writes=len(g.writes)
    with pytest.raises(WorkshopUnavailable):p.enable()
    assert len(g.writes)==writes

def test_unreadable_status_is_unknown_instead_of_false(env):
    s,g,b=env;p=OwnedPatch(b,0x910000,b'A',b'B');p.enabled=True
    assert p.observed() is None
    s.enabled['pike_durability']=True;s.patches['pike']=p
    assert s.observe()['pike_durability'] is None

def test_unreadable_function_body_does_not_report_a_confirmed_conflict(env):
    s,g,b=env;at=0x910000;g.put(at,b'B')
    read=g.read_mem;g.read_mem=lambda address,size:None if size==100 else read(address,size)
    p=OwnedPatch(b,at,b'A',b'B',guard=(at,100,'unknown',0));p.enabled=True
    assert p.observed() is None

def test_failed_cleanup_with_unknown_readback_keeps_unconfirmed_state(env):
    s,g,b=env;s.enabled['pike_durability']=True
    def fail():raise WorkshopUnavailable('unconfirmed')
    s.patches['pike']=NS(disable=fail,observed=lambda:None)
    with pytest.raises(WorkshopUnavailable):s.set_feature('pike_durability',False)
    assert s.enabled['pike_durability'] and s.observe()['pike_durability'] is None

@pytest.mark.parametrize('failure',['exception','zero'])
def test_failed_type_root_is_never_reused_as_a_valid_type(failure):
    from rule_runtime import RuleBindings
    calls=[]
    def api(name,*args):
        calls.append(name)
        if name=='il2cpp_gchandle_new':
            if failure=='exception':raise WorkshopUnavailable('timeout')
            return 0
        return 0x1234
    b=NS(types={},type_roots={},runtime=NS(api=api),klass=lambda name:0x5678)
    for _ in range(2):
        with pytest.raises(WorkshopUnavailable):RuleBindings.managed_type(b,'Character')
        assert not b.types and not b.type_roots
    assert calls.count('il2cpp_gchandle_new')==2

def test_failed_pike_restoration_keeps_real_on_state(env):
    s,g,b=env;g.put(0x910000,b'A');p=OwnedPatch(b,0x910000,b'A',b'B');p.enable()
    s.enabled['pike_durability']=True;s.patches['pike']=p
    b.write=lambda *args:(_ for _ in ()).throw(WorkshopUnavailable('write failed'))
    with pytest.raises(WorkshopUnavailable):s.set_feature('pike_durability',False)
    assert s.enabled['pike_durability'] and s.observe()['pike_durability']

def test_cooldown_restore_keeps_external_edits_and_rejects_stale_object(env):
    s,g,b=env;obj=skill(g);s._zero_config(obj,'cooldown');g.put(obj+0x40,struct.pack('<f',7.));s._restore_skills()
    assert g.read_mem(obj+0x40,4)==struct.pack('<f',7.)
    s._zero_config(obj,'cooldown');g.ptr(obj+0x10,0xDEAD);writes=len(g.writes);s._restore_skills()
    assert len(g.writes)==writes and not s.records

@pytest.mark.parametrize('value',[float('nan'),float('inf'),-1.,999999.])
def test_bad_cooldown_values_never_get_written(env,value):
    s,g,b=env;obj=skill(g);g.put(obj+0x40,struct.pack('<f',value));writes=len(g.writes)
    with pytest.raises(WorkshopUnavailable):s._zero_config(obj,'cooldown')
    assert len(g.writes)==writes

def test_cooldown_writer_cannot_change_health_money_capacity_or_spawn_fields(env):
    s,g,b=env;obj=skill(g)
    for field in ('hitPoints','Coins','maxBeggars','spawnInterval','spawnWhenDestroyed','_steed'):
        with pytest.raises(WorkshopUnavailable):s._zero_config(obj,field)
    assert not g.writes

@pytest.mark.parametrize('kind',['RulerAbility','HermesStaff'])
def test_skill_only_changes_its_cooldown_and_never_restores_stale_animation_flags(env,kind):
    s,g,b=env;obj=skill(g,kind);g.schemas['Player']={'hasLocalAuthority':0x70,'_activeRider':0x80}
    g.put(g.player+0x70,b'\1');g.ptr(g.player+0x80,0x556677)
    s._children=lambda player,name:(obj,) if (name=='ItemOfPower')==(kind=='HermesStaff') else ()
    s._refresh_skills(force=True);fields=g.schemas[kind]
    assert g.read_mem(obj+0x40,4)==b'\0'*4 and g.read_mem(obj+0x44,4)==b'\0'*4
    # A later discovery must not reset the native action/indicator again.
    g.put(obj+0x44,struct.pack('<f',15.));g.put(obj+0x48,b'\0')
    s._refresh_skills(force=True);assert g.read_mem(obj+0x44,4)==struct.pack('<f',15.)
    writes=len(g.writes);s._restore_skills()
    assert g.read_mem(obj+0x40,4)==struct.pack('<f',20.) and g.read_mem(obj+0x48,1)==b'\0'
    assert all(a not in (obj+0x44,obj+0x48) for a,_ in g.writes[writes:])
    if kind=='HermesStaff':assert g.read_mem(obj+0x58,4)==struct.pack('<f',3.)

def test_client_authority_failure_cannot_install_any_patch(env):
    s,g,b=env;s._world_auth=lambda:(_ for _ in ()).throw(WorkshopUnavailable('not host'))
    with pytest.raises(WorkshopUnavailable):s.set_feature('pike_durability',True)
    assert not g.writes and not any(s.enabled.values())

def test_two_projectile_paths_roll_back_together_if_second_install_fails(env):
    s,g,b=env;s._world_auth=lambda:None;s._refresh_fire=lambda:None;events=[]
    p1=NS(enable=lambda:events.append('stone on'),disable=lambda:events.append('stone off'))
    p2=NS(enable=lambda:(_ for _ in ()).throw(WorkshopUnavailable('fire failed')),disable=lambda:events.append('fire off'))
    s.patches.update(stone=p1,fire=p2);s._prepare_damage=lambda:(p1,p2)
    with pytest.raises(WorkshopUnavailable):s.set_feature('catapult_safe',True)
    assert events==['stone on','stone off','fire off'] and not s.enabled['catapult_safe']

def test_full_function_entry_mismatch_only_stops_requested_rule(env):
    s,g,b=env;s.enabled['preserve_camps']=True;s._world_auth=lambda:None
    s._prepare_pike=lambda:(_ for _ in ()).throw(WorkshopUnavailable('unverified'))
    with pytest.raises(WorkshopUnavailable):s.set_feature('pike_durability',True)
    assert s.enabled['preserve_camps'] and not s.enabled['pike_durability'] and not g.writes

def test_ui_configs_add_no_shortcut_conflicts_or_excluded_features():
    from advanced_rules_ui import configs
    rows=configs();assert {r['id'] for r in rows}==set(LABELS)
    assert all(r['vk'] is None and not r['recommended'] and r['desc'] for r in rows)

@pytest.mark.parametrize('kind',['list','sided'])
def test_oil_prefab_snapshot_is_exact_double_buffered_and_unchanged_snapshot_does_not_write(env,kind):
    s,g,b=env;cat,_,_,_=g.actor('Catapult',0);oil,_,oil_go,_=g.actor('OilBarrel',0)
    oil_asset=g.alloc('GameObject');g.ptr(oil_asset+0x10,oil_go)
    fire_asset=g.alloc('GameObject');g.ptr(fire_asset+0x10,g.alloc())
    g.schemas['Catapult']={'barrelPrefab':0x70};g.ptr(cat+0x70,oil_asset)
    g.schemas['OilBarrel']={'damagingAreaPrefab':0x80};g.ptr(oil+0x80,fire_asset)
    g.schemas['Kingdom']['catapults']=0x90
    if kind=='list':g.ptr(g.kingdom+0x90,g.listing([cat]))
    else:
        sided=g.alloc('Sided`1');g.schemas['Sided`1']={'left':0x10,'right':0x18}
        g.ptr(sided+0x10,cat);g.ptr(g.kingdom+0x90,sided)
    gate=NS(region=0x1000000,context=0x1001000);s.patches['fire']=gate
    s._refresh_fire();pointer=g.read_ptr(gate.context+0x60)
    assert pointer==gate.region+0x1600 and g.read_ptr(pointer)==1 and g.read_ptr(pointer+8)==fire_asset
    count=len(g.writes);s._refresh_fire();assert len(g.writes)==count
    next_asset=g.alloc('GameObject');g.ptr(next_asset+0x10,g.alloc());g.ptr(oil+0x80,next_asset)
    s._refresh_fire();assert g.read_ptr(gate.context+0x60)==gate.region+0x1400
    assert g.writes[-1][0]==gate.context+0x60

def test_persistent_player_cooldown_restores_original_after_scene_invalidation(env):
    s,g,b=env;obj=skill(g);s._zero_config(obj,'cooldown');s.clear_scene();s._zero_config(obj,'cooldown')
    s._restore_skills();assert g.read_mem(obj+0x40,4)==struct.pack('<f',20.)


@pytest.mark.parametrize('kind', ['RulerAbility', 'HermesStaff'])
def test_active_skill_resumes_after_island_loading_with_fresh_scene_confirmation(env, monkeypatch, kind):
    rules, game, bindings = env
    old_scene = game.scene_identity()
    scene = old_scene
    game.scene_identity = lambda: scene
    runtime = WorkshopRuntime.__new__(WorkshopRuntime)
    runtime.game = game
    runtime.core = NS(Core_SetBridgeContext=lambda *_: None)
    runtime._process_scope = game._process_generation
    runtime._scene_scope = old_scene
    runtime._switch_fields = {}
    runtime.fields = bindings.runtime.fields
    bindings.runtime = runtime
    checks = []

    def authorize(runtime, _):
        runtime.check_scene()
        checks.append(runtime._scene_scope)
        return True

    monkeypatch.setattr(advanced_rules, 'world_authority_matches', lambda _: True)
    monkeypatch.setattr(advanced_rules, 'invoke_game', authorize)
    game.schemas['Player'] = {'hasLocalAuthority': 0x70}
    game.put(game.player + 0x70, b'\1')
    old_skill = skill(game, kind)
    active_skill = old_skill
    family = 'ItemOfPower' if kind == 'HermesStaff' else 'RulerAbility'
    rules._children = lambda player, name: (active_skill,) if name == family else ()

    assert rules.set_feature('ruler_no_cooldown', True)['enabled']
    assert game.read_mem(old_skill + 0x40, 4) == b'\0' * 4
    old_request = bind_scene_task(game, lambda: pytest.fail('old island command ran on new map'))
    scene = None
    rules.clear_scene()
    writes = len(game.writes)
    # The ready check can race with scene destruction.
    rules._maintain()
    assert rules.enabled['ruler_no_cooldown'] and len(game.writes) == writes
    assert rules.observe()['ruler_no_cooldown'] is None

    scene = (*old_scene[:2], old_scene[2] + 8, *old_scene[3:])
    game.ptr(old_skill + 0x10, 0)
    active_skill = skill(game, kind)
    with pytest.raises(WorkshopUnavailable):
        old_request()
    rules._maintain()
    assert rules.observe()['ruler_no_cooldown'] is True
    assert game.read_mem(active_skill + 0x40, 4) == b'\0' * 4
    assert all(row['obj'] != old_skill for row in rules.records.values())
    assert checks == [old_scene, scene]
    assert bind_scene_task(game, lambda: 'fresh request')() == 'fresh request'
    rules.set_feature('ruler_no_cooldown', False)
    assert game.read_mem(active_skill + 0x40, 4) == struct.pack('<f', 20.)


def test_ruler_skill_restore_can_wait_for_components_on_the_loaded_island(env, monkeypatch):
    rules, game, _ = env
    monkeypatch.setattr(rules, '_world_auth', game.scene_identity)
    shape = game.schemas['Player'] = {'hasLocalAuthority': 0x70}
    game.put(game.player + shape['hasLocalAuthority'], b'\1')
    obj = skill(game)
    rules._children = lambda player, name: (obj,) if name == 'RulerAbility' else ()
    native = game.read_ptr(game.player + 0x10)
    game_object = game.read_ptr(native + 0x20)
    game.ptr(native + 0x20, 0)

    result = rules.set_feature('ruler_no_cooldown', True)
    assert result['enabled'] and '等待技能载入' in result['message']
    assert rules.observe()['ruler_no_cooldown'] is None and not game.writes
    game.ptr(native + 0x20, game_object)
    rules._maintain()
    assert rules.observe()['ruler_no_cooldown'] is True and game.read_mem(obj + 0x40, 4) == b'\0' * 4


def test_persistent_skill_accepts_the_original_cooldown_reset_once_on_arrival(env):
    rules, game, _ = env
    first_scene = game.scene_identity()
    second_scene = (*first_scene[:2], first_scene[2] + 8, *first_scene[3:])
    obj = skill(game)
    rules._zero_config(obj, 'cooldown', first_scene)
    game.scene_identity = lambda: second_scene
    game.put(obj + 0x40, struct.pack('<f', 20.))
    rules._zero_config(obj, 'cooldown', second_scene)
    assert game.read_mem(obj + 0x40, 4) == b'\0' * 4
    game.put(obj + 0x40, struct.pack('<f', 7.))
    with pytest.raises(WorkshopUnavailable):
        rules._zero_config(obj, 'cooldown', second_scene)
    assert game.read_mem(obj + 0x40, 4) == struct.pack('<f', 7.)

@pytest.mark.parametrize('owner',[0,123456])
def test_inactive_templates_and_other_players_skills_never_receive_writes(env,owner):
    s,g,b=env;obj=skill(g);g.ptr(obj+0x50,owner)
    g.schemas['Player']={'hasLocalAuthority':0x70};g.put(g.player+0x70,b'\1')
    s._children=lambda player,name:(obj,) if name=='RulerAbility' else ()
    s._refresh_skills(force=True);assert not g.writes and not s.records

def test_recycled_component_captures_new_original_instead_of_old_save_value(env):
    s,g,b=env;obj=skill(g);s._zero_config(obj,'cooldown')
    g.ptr(obj+0x10,g.alloc());g.put(obj+0x40,struct.pack('<f',30.));s._zero_config(obj,'cooldown')
    s._restore_skills();assert g.read_mem(obj+0x40,4)==struct.pack('<f',30.)

def test_bulk_disable_can_queue_all_four_controls_and_each_confirms_result():
    import concurrent.futures
    from advanced_rules_ui import AdvancedRulesUI
    messages=[];state={key:True for key in LABELS};actions=[]
    def submit(operation):
        value=concurrent.futures.Future()
        try:value.set_result(operation())
        except Exception as error:value.set_exception(error)
        return value
    def apply(key,on):state[key]=on;actions.append((key,on));return {'enabled':on,'message':LABELS[key]+'已关闭'}
    service=NS(enabled=state,set_feature=apply)
    g=NS(pid=1,h_process=1,_process_generation=1,scene_identity=lambda:(1,2,3))
    owner=NS(hooker=g,cheat_states={key:True for key in LABELS},cheat_widgets={},_workshop_jobs=[],
        _workshop_executor=NS(submit=submit),rule_service=lambda:service,update_cheat_ui=lambda key:None,
        log=messages.append,overlay=NS(notify_workshop=lambda *args:None))
    for key in LABELS:assert AdvancedRulesUI.request_advanced_rule(owner,key)
    assert len(owner._workshop_jobs)==len(LABELS) and all(not on for _,on in actions)
    for future,finish in owner._workshop_jobs:finish(future.result())
    assert not owner._rule_job and not any(owner.cheat_states.values()) and len(messages)==len(LABELS)

def test_existing_status_poller_reads_new_actual_states_and_retains_unknowns():
    from test_hud_state_r38 import game,configs
    from feature_status import query_features
    g,_,_=game();g._advanced_rules=NS(observe=lambda:dict(pike_durability=True,preserve_camps=None,catapult_safe=False,ruler_no_cooldown=False))
    result=query_features(g,configs())
    assert result['states']['pike_durability'] is True
    assert 'preserve_camps' in result['unknown'] and 'preserve_camps' not in result['states']
