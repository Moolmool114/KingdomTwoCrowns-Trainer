"""Worker-only native decision contract, ownership and dormant-cost checks.

Native execution below uses an isolated local allocation in the test process,
never a game process. Game code is read only for its exact branch/body fixture.
"""
import ctypes as C
import hashlib
from pathlib import Path
import struct
import sys
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pefile
import pytest

import worker_courage as worker
from basic_actions import BasicActions,WORLD_AUTH_RVA,WORLD_AUTH_PREFIX
from basic_ui import BASIC_FEATURES,FEATURE_LABELS,BasicUI,configs
from workshop_runtime import WorkshopUnavailable

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def code_bodies(installed_game_image):
    with pefile.PE(str(installed_game_image), fast_load=True) as pe:
        bodies = {}
        for rva, size, expected in (worker.DECISION, worker.FEAR, worker.FACTORY, worker.ROUTINE):
            body = pe.get_data(rva, size)
            if hashlib.sha256(body).hexdigest() != expected:
                pytest.skip('Requires the verified legacy Worker method bodies')
            bodies[rva] = body
        return bodies


class Game:
    def __init__(self,bodies):
        self.pid=7;self._process_generation=1;self.module_base=0x180000000;self.h_process=1
        self.scene=(10,20,30,40,50,60,70);self.ready=True;self.reads=[];self.writes=[]
        self.regions={self.module_base+rva:bytearray(raw) for rva,raw in bodies.items()}
        self.regions[self.module_base+WORLD_AUTH_RVA]=bytearray(WORLD_AUTH_PREFIX)
        self._workshop_lock=threading.RLock();self.core=NS(Core_RemoteCommerce=Mock(),Core_GetRemoteCommerceResult=Mock())
    def scene_identity(self):return self.scene
    def is_gameplay_ready(self):return self.ready
    def read_mem(self,address,size):
        self.reads.append((address,size))
        for start,data in self.regions.items():
            if start<=address and address+size<=start+len(data):return bytes(data[address-start:address-start+size])
        return None
    def write_mem(self,address,value):
        self.writes.append((address,bytes(value)))
        for start,data in self.regions.items():
            if start<=address and address+len(value)<=start+len(data):
                data[address-start:address-start+len(value)]=value;return True
        return False


class Bindings:
    def __init__(self,game):
        self.game=game;self.scope=(game.pid,game._process_generation)
        self.authority=True;self.calls=[];self.fail_flush=False
        pointers={1:game.module_base+worker.FEAR[0],2:game.module_base+worker.FACTORY[0],
            3:game.module_base+worker.DECISION[0],4:game.module_base+worker.ROUTINE[0]}
        self.runtime=NS(refresh_scene=lambda:None,invoke=lambda rva:self.authority,ptr=lambda info:pointers[info])
    def valid(self):
        if self.scope!=(self.game.pid,self.game._process_generation):raise WorkshopUnavailable('changed')
    def klass(self,name):
        assert name=='Worker';return 100
    def class_fields(self,klass):return {'<>4__this':16 if klass==200 else 32}
    def method_info(self,klass,name,count,**signature):
        self.calls.append((klass,name,count,signature))
        assert count==0 and signature['parameters']==()
        return {(100,'ShouldFlee'):1,(100,'Behaviour'):2,(200,'<Behaviour>b__0'):3,(300,'MoveNext'):4}[klass,name]
    def write(self,address,value,executable=False):
        self.valid()
        if not self.game.write_mem(address,value) or self.game.read_mem(address,len(value))!=value:raise WorkshopUnavailable('readback')
        if self.fail_flush:self.fail_flush=False;raise WorkshopUnavailable('flush')


@pytest.fixture
def fixture(monkeypatch,code_bodies):
    game=Game(code_bodies);binding=Bindings(game)
    monkeypatch.setattr(worker,'RuleBindings',lambda g:binding)
    monkeypatch.setattr(worker,'worker_nested',lambda b,k,name:200 if name.startswith('<>') else 300)
    return game,binding,worker.WorkerCourage(game)


def test_offline_native_contracts_and_exact_unique_worker_branch(code_bodies):
    for rva,size,digest in (worker.DECISION,worker.FEAR,worker.FACTORY,worker.ROUTINE):
        assert len(code_bodies[rva])==size and hashlib.sha256(code_bodies[rva]).hexdigest()==digest
    body=code_bodies[worker.DECISION[0]]
    assert body.count(worker.BRANCH)==1
    assert worker.verified_branch(body,worker.DECISION[0],worker.FEAR[0])==worker.PATCH_OFFSET
    changed=body[:worker.PATCH_OFFSET]+worker.PATCH+body[worker.PATCH_OFFSET+1:]
    assert [i for i,(a,b) in enumerate(zip(body,changed)) if a!=b]==[worker.PATCH_OFFSET]
    # All higher-priority states, job selection and idle shelter bytes survive.
    assert changed[:worker.PATCH_OFFSET]==body[:worker.PATCH_OFFSET]
    assert changed[worker.PATCH_OFFSET+1:]==body[worker.PATCH_OFFSET+1:]


@pytest.mark.parametrize('offset',(0,worker.CALL_OFFSET,worker.BRANCH_OFFSET,worker.FLEE_OFFSET))
def test_changed_native_body_is_rejected_before_any_patch_write(fixture,offset):
    game,binding,feature=fixture
    game.regions[game.module_base+worker.DECISION[0]][offset]^=1
    with pytest.raises(WorkshopUnavailable):feature.set_enabled(True)
    assert not feature.enabled and not game.writes


def test_wrong_callee_or_flee_state_is_rejected_even_with_valid_instruction_shape(code_bodies):
    body=code_bodies[worker.DECISION[0]]
    with pytest.raises(WorkshopUnavailable):worker.verified_branch(body,worker.DECISION[0],worker.FEAR[0]+16)
    value=bytearray(body);value[worker.FLEE_OFFSET+1]=4
    with pytest.raises(WorkshopUnavailable):worker.verified_branch(value,worker.DECISION[0],worker.FEAR[0])


def test_enable_off_and_repeat_touch_only_owned_displacement(fixture):
    game,binding,feature=fixture;before={at:bytes(raw) for at,raw in game.regions.items()}
    assert feature.set_enabled(True)=={'enabled':True,'count':0}
    assert feature.observed() is True
    address=game.module_base+worker.DECISION[0]+worker.PATCH_OFFSET
    assert game.writes==[(address,worker.PATCH)]
    assert feature.set_enabled(True)['enabled'] and len(game.writes)==1
    assert feature.set_enabled(False)=={'enabled':False,'count':0}
    assert game.writes==[(address,worker.PATCH),(address,worker.ORIGINAL)]
    assert all(bytes(game.regions[at])==raw for at,raw in before.items())
    game.reads.clear();assert feature.observed() is False
    assert feature.set_enabled(False)['enabled'] is False
    assert not game.reads


def test_existing_identical_foreign_patch_is_not_adopted(fixture):
    game,binding,feature=fixture
    game.regions[game.module_base+worker.DECISION[0]][worker.PATCH_OFFSET]=worker.PATCH[0]
    with pytest.raises(WorkshopUnavailable):feature.set_enabled(True)
    assert not feature.enabled and not game.writes


@pytest.mark.parametrize('change',('branch','surrounding'))
def test_external_changes_while_enabled_are_not_overwritten_or_reported_off(fixture,change):
    game,binding,feature=fixture;feature.set_enabled(True)
    body=game.regions[game.module_base+worker.DECISION[0]]
    body[worker.PATCH_OFFSET if change=='branch' else 0]=0x90
    previous=bytes(body);writes=len(game.writes)
    assert feature.observed() is None
    with pytest.raises(WorkshopUnavailable):feature.set_enabled(False)
    assert len(game.writes)==writes and bytes(body)==previous and feature.enabled


def test_external_restore_is_observed_off_without_rewriting_it(fixture):
    game,binding,feature=fixture;feature.set_enabled(True)
    game.regions[game.module_base+worker.DECISION[0]][worker.PATCH_OFFSET]=worker.ORIGINAL[0]
    writes=len(game.writes)
    assert feature.observed() is False and not feature.enabled
    assert feature.close()['enabled'] is False and len(game.writes)==writes


def test_failed_postwrite_flush_rolls_back_confirmed_owned_byte(fixture):
    game,binding,feature=fixture;binding.fail_flush=True
    with pytest.raises(WorkshopUnavailable,match='flush'):feature.set_enabled(True)
    assert [value for _,value in game.writes]==[worker.PATCH,worker.ORIGINAL]
    assert feature.observed() is False and not feature.enabled


def test_changed_process_cannot_restore_stale_address(fixture):
    game,binding,feature=fixture;feature.set_enabled(True)
    game._process_generation+=1;before=list(game.writes)
    assert feature.observed() is None
    with pytest.raises(WorkshopUnavailable):feature.close()
    assert game.writes==before


def test_new_game_process_resolves_fresh_code_without_writing_retired_game(fixture,code_bodies,monkeypatch):
    old,binding,feature=fixture;feature.set_enabled(True)
    game=Game(code_bodies);game.pid=99
    feature.game=game
    monkeypatch.setattr(worker,'RuleBindings',lambda g:Bindings(g))
    assert feature.set_enabled(True)['enabled']
    assert len(old.writes)==1 and len(game.writes)==1
    assert feature.bindings.scope==(99,1)


@pytest.mark.parametrize('ready,authority',((False,True),(True,False)))
def test_scene_not_ready_or_remote_client_never_installs_patch(fixture,ready,authority):
    game,binding,feature=fixture;game.ready=ready;binding.authority=authority
    with pytest.raises(WorkshopUnavailable):feature.set_enabled(True)
    assert not feature.enabled and not game.writes


def test_scene_changes_after_install_are_rolled_back_instead_of_silently_carried_to_new_save(fixture):
    game,binding,feature=fixture;original=game.write_mem
    def write(address,value):
        result=original(address,value)
        if value==worker.PATCH:game.scene=(80,90,100,110,120,130,140)
        return result
    game.write_mem=write
    with pytest.raises(WorkshopUnavailable,match='地图已变化'):feature.set_enabled(True)
    assert [value for _,value in game.writes]==[worker.PATCH,worker.ORIGINAL]
    assert feature.observed() is False


@pytest.mark.parametrize('contract',(worker.FEAR,worker.FACTORY,worker.ROUTINE))
def test_fear_factory_and_routine_contracts_are_checked_before_decision_patch(fixture,contract):
    game,binding,feature=fixture
    game.regions[game.module_base+contract[0]][0]^=1
    with pytest.raises(WorkshopUnavailable):feature.set_enabled(True)
    assert not game.writes


def nested_binding(names,owner=100,timeout=False):
    values=iter(range(200,200+len(names)))
    names={200+i:name for i,name in enumerate(names)};freed=[];calls=[]
    def pointer(address):
        if address%1000==16:return address-16
        return address
    def text(address):
        if address>=0x10000:return ''
        return names.get(address,'')
    def api(name,*args):
        from remote_scratch import tracked_call
        calls.append((name,args))
        if name=='il2cpp_class_get_declaring_type':return owner
        if timeout:
            tracked_call(lambda:0)
            raise WorkshopUnavailable('timeout')
        tracked_call(lambda:1)
        return next(values,0)
    r=NS(api=api,ptr=lambda address:address-0x10 if address-0x10 in names else 0x10000,
        text=text)
    k=NS(VirtualAllocEx=lambda *args:900,VirtualFreeEx=lambda *args:(freed.append(args),1)[1])
    game=NS(pid=0,_process_generation=1,core=NS(Core_GetProcessHandle=lambda:1))
    return NS(game=game,runtime=r,kernel=k,handle=1,write=lambda *a:None),freed,calls


def test_nested_worker_type_resolves_unique_direct_child_and_frees_iterator():
    binding,freed,calls=nested_binding(['Other','<>c__DisplayClass111_0'])
    assert worker.worker_nested(binding,100,'<>c__DisplayClass111_0')==201
    assert len(freed)==1 and calls[-1][0]=='il2cpp_class_get_nested_types'


@pytest.mark.parametrize('names,owner',(([],100),(['<>c__DisplayClass111_0']*2,100),
    (['<>c__DisplayClass111_0'],999),(['Other']*33,100)))
def test_nested_missing_duplicate_foreign_owner_or_unbounded_roster_is_rejected(names,owner):
    binding,freed,calls=nested_binding(names,owner)
    with pytest.raises(WorkshopUnavailable):worker.worker_nested(binding,100,'<>c__DisplayClass111_0')
    assert len(freed)==1
    assert sum(name=='il2cpp_class_get_nested_types' for name,_ in calls)<=32


def test_timed_out_native_lookup_does_not_free_iterator_still_used_by_request():
    binding,freed,calls=nested_binding(['<>c__DisplayClass111_0'],timeout=True)
    with pytest.raises(WorkshopUnavailable):worker.worker_nested(binding,100,'<>c__DisplayClass111_0')
    assert not freed


def test_basic_clear_restores_worker_without_changing_old_features_and_off_has_zero_polling(fixture):
    game,binding,feature=fixture
    service=BasicActions(game,executor=NS(submit=lambda *a:pytest.fail('worker feature scheduled polling')))
    for _ in range(1000):service.tick()
    assert not game.reads and not game.writes
    service.set_feature('worker_courage',True)
    game.reads.clear();game.writes.clear()
    for _ in range(1000):service.tick()
    assert not game.reads and not game.writes
    assert service.enabled=={'fast_beggars':False,'archers_no_queue':False,'worker_courage':True,'fast_coins':False,'coins_stay_dry':False}
    service.clear()
    assert not service.enabled['worker_courage'] and not game._basic_close_errors
    assert game.writes==[(game.module_base+worker.DECISION[0]+worker.PATCH_OFFSET,worker.ORIGINAL)]


def test_clear_conflict_preserves_foreign_code_and_reports_incomplete_cleanup(fixture):
    game,binding,feature=fixture;service=BasicActions(game)
    service.set_feature('worker_courage',True)
    game.regions[game.module_base+worker.DECISION[0]][0]^=1
    writes=len(game.writes);service.clear()
    assert len(game.writes)==writes and game._basic_close_errors


def test_status_uses_actual_owned_patch_and_old_fake_basic_stays_compatible(monkeypatch,fixture):
    from feature_status import query_features
    from test_hud_state_r38 import game as old_game,configs as old_configs
    game,binding,feature=fixture;old,_,_=old_game()
    old._basic_actions=NS(enabled={'fast_beggars':True,'archers_no_queue':False})
    assert query_features(old,old_configs())['states']['worker_courage'] is False
    old._basic_actions.worker_courage=feature
    feature.set_enabled(True)
    assert query_features(old,old_configs())['states']['worker_courage'] is True
    game.regions[game.module_base+worker.DECISION[0]][0]^=1
    result=query_features(old,old_configs())
    assert 'worker_courage' in result['unknown'] and 'worker_courage' not in result['states']


def test_config_uses_regular_reversible_basic_flow_and_no_new_hotkey():
    from feature_memory import clean_snapshot,MEMORY_EXEMPT_CHEATS
    row=next(row for row in configs() if row['id']=='worker_courage')
    assert row['custom_basic'] and row['cheat_id'] is None and row['vk'] is None
    assert row['hotkey_name']=='' and '[' not in row['name']
    assert 'worker_courage' in BASIC_FEATURES and FEATURE_LABELS['worker_courage']==worker.LABEL
    assert 'worker_courage' not in MEMORY_EXEMPT_CHEATS
    assert clean_snapshot({'cheats':{'worker_courage':True,'preserve_camps':True}})['cheats']=={'worker_courage':True}


def test_worker_button_displays_unknown_state_instead_of_last_confirmed_on():
    button=Mock();owner=NS(cheat_widgets={'worker_courage':{'button':button}},
        cheat_states={'worker_courage':True},_feature_unknown={'worker_courage'},_basic_job=False)
    BasicUI.paint_basic_button(owner,'worker_courage')
    assert button.configure.call_args.kwargs['text']=='未确认'
    owner._feature_unknown=set();BasicUI.paint_basic_button(owner,'worker_courage')
    assert button.configure.call_args.kwargs['text']=='开'


def async_memory_app(tmp_path,monkeypatch):
    from test_stamina_transition_r72 import memory_app
    app,values,pending,step=memory_app(tmp_path,monkeypatch)
    app.cheat_states['worker_courage']=False
    app._feature_configs.append(dict(id='worker_courage',custom_basic=True))
    def submit(key,**kwargs):
        if key=='worker_courage':app._basic_job=True
        else:app.cheat_states[key]=not app.cheat_states[key]
        return True
    app.toggle_cheat=Mock(side_effect=submit)
    return app,pending,step


@pytest.mark.parametrize('actual,unknown,success',((True,False,True),(False,False,False),(True,True,False)))
def test_memory_waits_for_async_result_then_checks_actual_known_state_without_replay(tmp_path,monkeypatch,actual,unknown,success):
    app,pending,step=async_memory_app(tmp_path,monkeypatch)
    app.restore_feature_snapshot({'cheats':{'worker_courage':True,'free_spend':True}})
    step(.31)
    assert app._basic_job and app._memory_restore_basic_pending
    step(.46);step(.61)
    assert app.toggle_cheat.call_count==1
    app._basic_job=False;app.cheat_states['worker_courage']=actual
    app._feature_unknown={'worker_courage'} if unknown else set()
    step(.76);step(.91)
    assert [call.args[0] for call in app.toggle_cheat.call_args_list]==['worker_courage','free_spend']
    assert not pending and app._memory_restore_basic_pending is None
    assert ('worker_courage' in app._memory_restore_failures) is not success
    assert app.hooker._runtime_diagnostics.events[-1]['complete'] is success


def test_memory_async_timeout_cancels_remainder_and_never_calls_executed_feature_twice(tmp_path,monkeypatch):
    app,pending,step=async_memory_app(tmp_path,monkeypatch)
    app.restore_feature_snapshot({'cheats':{'worker_courage':True,'free_spend':True}})
    step(.31);step(2.42)
    assert app.toggle_cheat.call_count==1 and not pending
    assert app._memory_restore_queue==[] and app._memory_restore_basic_pending is None
    assert app._memory_restore_failures==['worker_courage']
    assert '结果尚未确认' in app.log.call_args.args[0]
    app.apply_monarch_speed.assert_not_called()


def test_pending_basic_acknowledgement_is_not_blocked_by_the_next_stamina_gate(tmp_path,monkeypatch):
    from test_stamina_transition_r72 import memory_app
    app,values,pending,step=memory_app(tmp_path,monkeypatch)
    app.cheat_states['worker_courage']=False;app._feature_configs.append(dict(id='worker_courage',custom_basic=True))
    def submit(key,**kwargs):
        if key=='worker_courage':app._basic_job=True
        else:app.cheat_states[key]=not app.cheat_states[key]
        return True
    app.toggle_cheat=Mock(side_effect=submit)
    app.restore_feature_snapshot({'cheats':{'worker_courage':True,'infinite_stamina':True}})
    step(.31);values[2000]=None;step(.46)
    assert app._memory_restore_basic_pending and app.toggle_cheat.call_count==1
    app._basic_job=False;app.cheat_states['worker_courage']=True;step(.61)
    assert app._memory_restore_basic_pending is None and app.toggle_cheat.call_count==1
    values[2000]=b'\0';step(.76);step(.91)
    assert not pending and app._memory_restore_failures==[]
    assert [call.args[0] for call in app.toggle_cheat.call_args_list]==['worker_courage','infinite_stamina']


@pytest.mark.parametrize('change',('process','scope','scene_generation','save','restore_generation'))
def test_memory_async_acknowledgement_does_not_confirm_for_another_lifecycle(tmp_path,monkeypatch,change):
    app,pending,step=async_memory_app(tmp_path,monkeypatch)
    app.restore_feature_snapshot({'cheats':{'worker_courage':True,'free_spend':True}})
    step(.31)
    if change=='process':app.hooker._process_generation+=1
    elif change=='scope':
        before=app.hooker.scene_identity();app.hooker.scene_identity=lambda:(999,)+before[1:]
    elif change=='scene_generation':app.hooker._scene_generation+=1
    elif change=='save':app._memory_current_key='external:b'
    else:app._memory_restore_generation+=1
    app._basic_job=False;app.cheat_states['worker_courage']=True
    step(.46)
    assert app.toggle_cheat.call_count==1 and not pending
    app.apply_monarch_speed.assert_not_called()


@pytest.mark.skipif(sys.platform!='win32',reason='isolated x64 Windows branch execution')
def test_actual_native_comparison_preserves_non_flee_state_choices(code_bodies):
    kernel=C.windll.kernel32
    kernel.VirtualAlloc.argtypes=[C.c_void_p,C.c_size_t,C.c_ulong,C.c_ulong];kernel.VirtualAlloc.restype=C.c_void_p
    kernel.VirtualFree.argtypes=[C.c_void_p,C.c_size_t,C.c_ulong]
    kernel.FlushInstructionCache.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t]
    kernel.GetCurrentProcess.restype=C.c_void_p
    # RCX=original ShouldFlee result, RDX=following normal state (work/idle/
    # shelter). The test/test-branch bytes are the actual game instructions.
    body=code_bodies[worker.DECISION[0]]
    code=bytearray(b'\x89\xC8'+body[worker.CALL_OFFSET+5:worker.BRANCH_OFFSET+6]+b'\x89\xD0\xC3')
    jump = struct.unpack_from('<i', worker.BRANCH, 2)[0]
    code.extend(b'\xCC'*(2+2+6+jump-len(code)));code.extend(b'\xB8\x08\0\0\0\xC3')
    address=kernel.VirtualAlloc(None,4096,0x3000,0x40)
    assert address
    try:
        C.memmove(address,bytes(code),len(code));kernel.FlushInstructionCache(kernel.GetCurrentProcess(),address,len(code))
        invoke=C.CFUNCTYPE(C.c_uint32,C.c_uint32,C.c_uint32)(address)
        for following in (1,2,4,0x80,0x100,0x200,0x400,0x800):
            assert invoke(0,following)==following and invoke(1,following)==8
        C.c_ubyte.from_address(address+2).value=worker.PATCH[0]
        kernel.FlushInstructionCache(kernel.GetCurrentProcess(),address,len(code))
        for following in (1,2,4,0x80,0x100,0x200,0x400,0x800):
            assert invoke(0,following)==following and invoke(1,following)==following
        C.c_ubyte.from_address(address+2).value=worker.ORIGINAL[0]
        kernel.FlushInstructionCache(kernel.GetCurrentProcess(),address,len(code))
        assert invoke(1,2)==8
    finally:kernel.VirtualFree(address,0,0x8000)
