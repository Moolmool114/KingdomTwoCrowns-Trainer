"""Execute exact production predicates in an isolated DLL with mocked game APIs."""
from pathlib import Path
import struct,sys
import pytest
import ctypes as C
from rule_gates_generated import CAMP_GATE,DAMAGE_GATE
_dll=Path(__file__).resolve().parents[1]/'scratch/session_r51/gate_harness.dll'
if not _dll.exists():pytest.skip('Build the isolated native harness first.',allow_module_level=True)
class Snapshot(C.Structure):
    _fields_=[('result',C.c_uint64),('rbx',C.c_uint64),('rsi',C.c_uint64),('rdi',C.c_uint64),('xmm',C.c_uint8*96)]
class Result(C.Structure):
    _fields_=[(name,C.c_uint64) for name in ('error','original','components','pools','result')]+[('query',C.c_uint64*32),('cpu',Snapshot)]
_native=C.CDLL(str(_dll));_native.RuleHarnessRun.argtypes=[C.c_uint64]*11+[C.POINTER(Result)]
_native.RuleHarnessRun.restype=C.c_int;_native.RuleHarnessSymbol.argtypes=[C.c_int];_native.RuleHarnessSymbol.restype=C.c_uint64
TYPES=[0x10010+i*0x10 for i in range(10)]
# Prove the linked native code has exactly the production template's instructions.
for _template,_symbols,_markers in ((CAMP_GATE,(0,1,2),(0x1111222233334444,0x5555666677778888)),
                                    (DAMAGE_GATE,(3,4,5),(0x9999AAAABBBBCCCC,0xDDDDEEEEFFFF1111))):
    _body=C.string_at(_native.RuleHarnessSymbol(_symbols[0]),len(_template))
    for _symbol,_marker in zip(_symbols[1:],_markers):
        _value=struct.pack('<Q',_native.RuleHarnessSymbol(_symbol));assert _body.count(_value)==1
        _body=_body.replace(_value,struct.pack('<Q',_marker))
    assert _body==_template

def execute(kind,enabled=True,source=4,enemy=False,friendly=0,fire_prefab=0x123000,allowed_prefab=0x123000,
            secondary=0,pool_found=True,count=10,camp_type=None):
    out=Result();code=_native.RuleHarnessRun({'camp':0,'stone':1,'fire':2}[kind],int(enabled),source,int(enemy),friendly,
        fire_prefab,allowed_prefab,secondary,int(pool_found),count,camp_type or 0,C.byref(out))
    assert code==0 and out.error==0,dict(error=out.error,queries=list(out.query[:out.components]))
    calls=[('component',t) for t in out.query[:min(32,out.components)]]
    if out.pools:calls=['go','pool']+calls
    if out.original:calls+=['original']
    return out.result,calls

@pytest.mark.parametrize('camp_type,kept',[(TYPES[0],True),(TYPES[1],True),(0,False)])
@pytest.mark.parametrize('enabled',[False,True])
def test_camp_gate_only_keeps_verified_two_components_and_restores_all_arguments(camp_type,kept,enabled):
    value,calls=execute('camp',camp_type=camp_type,enabled=enabled)
    assert ('original' not in calls)==bool(enabled and kept)
    if not enabled:assert calls==['original']

@pytest.mark.parametrize('kind,source',[('stone',4),('fire',512)])
@pytest.mark.parametrize('friendly',TYPES)
def test_friendly_categories_protected_in_both_projectile_paths(kind,source,friendly):
    value,calls=execute(kind,source=source,friendly=friendly)
    assert value==0 and 'original' not in calls

@pytest.mark.parametrize('kind,source',[('stone',4),('fire',512)])
def test_plague_and_enemy_components_override_character_shape(kind,source):
    value,calls=execute(kind,source=source,enemy=True,friendly=TYPES[0])
    assert value==1 and 'original' in calls

@pytest.mark.parametrize('kind,source',[('stone',8),('stone',512),('fire',4),('fire',8)])
def test_other_damage_sources_are_not_intercepted(kind,source):
    value,calls=execute(kind,source=source,friendly=TYPES[0]);assert value==1 and calls==['original']

@pytest.mark.parametrize('pool_found,fire_prefab,secondary,protected',[(False,0x123000,0,False),
    (True,0x666000,0,False),(True,0,0x123000,True),(True,0x123000,0,True)])
def test_oil_fire_origin_exactly_matches_approved_prefab(pool_found,fire_prefab,secondary,protected):
    value,calls=execute('fire',source=512,friendly=TYPES[0],pool_found=pool_found,fire_prefab=fire_prefab,secondary=secondary)
    assert ('original' not in calls)==protected

@pytest.mark.parametrize('kind,source',[('stone',4),('fire',512)])
def test_disabled_damage_gate_makes_no_queries(kind,source):
    value,calls=execute(kind,source=source,friendly=TYPES[0],enabled=False)
    assert value==1 and calls==['original']

def test_unknown_neutral_object_is_not_given_invulnerability():
    value,calls=execute('stone',friendly=0);assert value==1 and 'original' in calls

def test_corrupt_category_count_still_has_a_fixed_sixteen_type_limit():
    value,calls=execute('stone',friendly=0,count=1000)
    assert value==1 and len(calls)<=18
