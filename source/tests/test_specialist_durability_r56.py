"""Actual native instructions, scoped ownership, unknown state and role toggles."""
from pathlib import Path
import ctypes as C
import struct
from types import SimpleNamespace as NS
import pytest
from rule_gates_generated import SPECIALIST_GATE
from rule_runtime import OwnedPatch,qwords
from specialist_rules import SpecialistRules
from workshop_runtime import WorkshopUnavailable
from test_advanced_rules_r51 import env

class CPU(C.Structure):
    _fields_=[(k,C.c_uint64) for k in ('result','rbx','rsi','rdi')]+[('xmm',C.c_uint8*96)]
class Result(C.Structure):
    _fields_=[(k,C.c_uint64) for k in ('error','queries','original','after','target','method')]+[('types',C.c_uint64*8),('cpu',CPU)]
DLL=Path(__file__).resolve().parents[1]/'scratch/session_r56/gate_harness.dll'
if not DLL.is_file():
    pytest.skip('Historical specialist harness is not included', allow_module_level=True)
native=C.CDLL(str(DLL))
native.SpecialistRun.argtypes=[C.c_uint64]*6+[C.c_int,C.c_int,C.c_uint64,C.c_uint64,C.POINTER(Result)]
native.SpecialistRun.restype=C.c_int
native.SpecialistSymbol.argtypes=[C.c_int];native.SpecialistSymbol.restype=C.c_uint64
body=C.string_at(native.SpecialistSymbol(0),len(SPECIALIST_GATE))
for symbol,marker in ((1,0x13579BDF2468ACE0),(2,0x2468ACE013579BDF)):
    pointer=qwords(native.SpecialistSymbol(symbol));assert body.count(pointer)==1
    body=body.replace(pointer,qwords(marker))
assert body==SPECIALIST_GATE

def run(enabled=1,ninja_on=1,berserker_on=1,enemy=0,ninja=0,berserker=0,hp=10,target=3,use_hp=1,dead=0):
    out=Result()
    assert native.SpecialistRun(enabled,ninja_on,berserker_on,enemy,ninja,berserker,hp,target,use_hp,dead,C.byref(out))==0,out.error
    assert out.error==0 and out.original==1 and out.method==0xBAFE
    return out

@pytest.mark.parametrize('ninja_on,berserker_on',[(0,0),(0,1),(1,0),(1,1)])
@pytest.mark.parametrize('ninja,berserker',[(0,0),(0,1),(1,0),(1,1)])
@pytest.mark.parametrize('enemy',[0,1])
def test_exact_role_selection_and_plague_override(ninja_on,berserker_on,ninja,berserker,enemy):
    out=run(ninja_on=ninja_on,berserker_on=berserker_on,enemy=enemy,ninja=ninja,berserker=berserker)
    expected=10 if not enemy and (ninja_on and ninja or berserker_on and berserker) else 3
    assert out.after==expected
    assert out.queries<=3

@pytest.mark.parametrize('hp,target',[(1,0),(10,0),(30,1),(10,10),(10,12),(10,-1),(0,0),(0,5)])
@pytest.mark.parametrize('role',['ninja','berserker'])
def test_damage_clamped_but_healing_and_dead_zero_hp_unchanged(hp,target,role):
    out=run(hp=hp,target=target,**{role:1})
    expected=hp if hp>0 and target<hp else target
    assert out.after==expected&0xFFFFFFFF

@pytest.mark.parametrize('enabled,use_hp,dead',[(0,1,0),(1,0,0),(1,1,1)])
def test_off_dead_and_non_hp_damage_preserve_original_and_make_no_queries(enabled,use_hp,dead):
    out=run(enabled=enabled,use_hp=use_hp,dead=dead,ninja=1,berserker=1)
    assert out.after==3 and out.queries==0

@pytest.fixture
def service(env):
    s,g,b=env;at=0x910000;ctx=0x920000
    g.put(at,b'ABCDE');g.put(ctx,qwords(0,0,0))
    specialist=SpecialistRules(b,lambda:None)
    specialist.patch=OwnedPatch(b,at,b'ABCDE',b'FGHIJ',ctx)
    s.specialists=specialist;s._world_auth=lambda:None
    return s,specialist,g,b

def test_two_switches_and_f4_are_independent_and_last_off_restores_call(service):
    rules,s,g,b=service;g.put(0x930000,b'F4_state')
    for key in ('ninja_durability','berserker_durability'):rules.set_feature(key,True)
    assert rules.observe()['ninja_durability'] and rules.observe()['berserker_durability']
    rules.set_feature('ninja_durability',False)
    assert not rules.observe()['ninja_durability'] and rules.observe()['berserker_durability']
    assert g.read_mem(0x910000,5)==b'FGHIJ'
    rules.set_feature('berserker_durability',False)
    assert g.read_mem(0x910000,5)==b'ABCDE' and g.read_mem(0x930000,8)==b'F4_state'

def test_no_interruption_or_code_rewrite_when_enabling_second_role(service):
    rules,s,g,b=service;rules.set_feature('ninja_durability',True);start=len(g.writes)
    rules.set_feature('berserker_durability',True)
    assert g.writes[start:]==[(s.patch.context+16,qwords(1))]

def test_shared_status_validated_once_and_unreadable_flags_are_unknown(service):
    rules,s,g,b=service;rules.set_feature('ninja_durability',True)
    original=s.patch.observed;calls=[]
    s.patch.observed=lambda:(calls.append(1),original())[1]
    assert rules.observe()['ninja_durability'] and len(calls)==1
    read=g.read_mem;g.read_mem=lambda p,n:None if p==s.patch.context+8 and n==16 else read(p,n)
    assert all(v is None for v in s.observe().values())

def test_close_preserves_only_camp_exemption_and_closes_both_new_rules(service):
    rules,s,g,b=service
    rules.enabled['preserve_camps']=True
    for key in ('ninja_durability','berserker_durability'):rules.set_feature(key,True)
    rules.close(exclude={'preserve_camps'})
    assert rules.enabled['preserve_camps'] and not any(s.observe().values())

def test_foreign_code_is_never_overwritten_on_close(service):
    rules,s,g,b=service;rules.set_feature('ninja_durability',True);g.put(0x910000,b'OTHER')
    with pytest.raises(WorkshopUnavailable):rules.set_feature('ninja_durability',False)
    assert g.read_mem(0x910000,5)==b'OTHER'

def test_process_restart_discards_old_specialist_bindings_without_writing_old_addresses(service,monkeypatch):
    import advanced_rules
    rules,s,g,b=service;rules.set_feature('ninja_durability',True)
    g._process_generation+=1
    fresh=NS(scope=(g.pid,g._process_generation))
    monkeypatch.setattr(advanced_rules,'RuleBindings',lambda game:fresh)
    writes=len(g.writes)
    assert rules._binding() is fresh and rules.specialists is None
    assert not any(rules.enabled.values()) and len(g.writes)==writes

def test_initial_install_failure_restores_disabled_role_flag(service):
    rules,s,g,b=service
    def failure():raise WorkshopUnavailable('simulated failed installation')
    s.patch.enable=failure
    with pytest.raises(WorkshopUnavailable):rules.set_feature('ninja_durability',True)
    assert g.read_mem(s.patch.context,24)==qwords(0,0,0)
    assert g.read_mem(0x910000,5)==b'ABCDE' and not rules.enabled['ninja_durability']

def test_both_rules_are_normal_memory_features_and_remain_in_original_category():
    from advanced_rules_ui import configs
    from feature_memory import clean_snapshot,MEMORY_EXEMPT_CHEATS
    keys=('ninja_durability','berserker_durability')
    rows={r['id']:r for r in configs()}
    assert all(rows[k]['category']==rows['pike_durability']['category'] and rows[k]['vk'] is None for k in keys)
    assert not set(keys)&set(MEMORY_EXEMPT_CHEATS)
    assert all(clean_snapshot({'cheats':{k:True}})['cheats'][k] for k in keys)
