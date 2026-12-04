"""Only fake runtime dispatches here; actual game files are read, never executed."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import time
import pefile
import pytest
import building_demolition as d
from workshop_runtime import WorkshopUnavailable

@pytest.mark.parametrize('kind,name',(('Wall','Wall4_Bamboo(Clone)'),('Wall','Wall6(Clone)'),('Tower','Tower1_bamboo(Clone)')))
def test_ordinary_tier_families(kind,name):assert d.ordinary_prefab(kind,name)

@pytest.mark.parametrize('kind,name',(('Castle','Castle4(Clone)'),('Wall','Wall0(Clone)'),('Tower','Tower0(Clone)'),
    ('Wall','Wall4_Horn(Clone)'),('Tower','Tower5_Baker(Clone)'),('Tower','Tower5_fire(Clone)'),('Tower','Tower5_Knight(Clone)'),
    ('Tower','Tower5_Berserker(Clone)'),('Tower','Tower4_rubble(Clone)'),('Tower','Tower4'),('Tower','PrefixTower4(Clone)')))
def test_critical_special_unbuilt_and_ambiguous_prefabs_rejected(kind,name):assert not d.ordinary_prefab(kind,name)

def test_all_native_transition_contracts_match_current_game_file(installed_game_image):
    pe=pefile.PE(str(installed_game_image),fast_load=True)
    try:
        game=NS(module_base=0,read_mem=lambda address,size:pe.get_data(address,size))
        for rows in d.CONTRACTS.values():d.verify_contract(game,rows)
        with pytest.raises(WorkshopUnavailable):d.verify_contract(NS(module_base=0,read_mem=lambda *a:b'\xC3'*a[1]),d.CONTRACTS['Wall'])
    finally:pe.close()

@pytest.fixture
def service(monkeypatch):
    scene=(1,2,3,4,5,6,7)
    game=NS(pid=10,_process_generation=1,_scene_generation=2,_feature_epoch=3,scene_identity=lambda:scene,
            module_base=0x180000000,read_mem=lambda a,n:__import__('basic_actions').WORLD_AUTH_PREFIX)
    runtime=NS(invoke=Mock(return_value=1),ptr=lambda info:game.module_base+d.CONTRACTS['Wall'][0][0],managed_info=Mock())
    target=dict(obj=123,native=456,klass=789,kind='Wall',level=4,damage=666,x=20.,name='城墙 Lv.4',scene=1,go=80,prefab='Wall4(Clone)')
    service=d.BuildingDemolition(game);token=d.scope(game);service._environment=Mock(return_value=(runtime,2,1,token))
    service._registries=Mock(side_effect=[{'Wall':{123},'Tower':set()},{'Wall':set(),'Tower':set()}])
    service._inspect=Mock(return_value=target.copy());monkeypatch.setattr(d,'verify_contract',Mock())
    monkeypatch.setattr(d,'native_site',lambda *a:None)
    binding=NS(method_info=Mock(return_value=91));monkeypatch.setattr(d,'RuleBindings',lambda g:binding)
    return service,game,runtime,target,token,binding

def test_explicit_demolition_uses_only_native_void_interface_and_no_refund(service):
    s,g,r,t,token,b=service
    assert s.demolish(t,token)==(True,'已拆除：城墙 Lv.4；保留原生残骸／地基。')
    b.method_info.assert_called_once_with(t['klass'],d.ENTRY,1,parameters=('System.Boolean',),owner=('','Wall'),returns=('code',1))
    r.managed_info.assert_called_once_with(123,91,False)
    assert g._manual_demolitions[123]['damage']==666
    assert not hasattr(g,'write_mem')
    with pytest.raises(WorkshopUnavailable):s.demolish(t,token)
    assert r.managed_info.call_count==1

@pytest.mark.parametrize('reason',('process','scene','epoch','registry','identity','authority','last_identity'))
def test_changed_or_unowned_target_never_dispatches(service,reason):
    s,g,r,t,token,b=service
    if reason=='process':g.pid+=1
    if reason=='scene':g._scene_generation+=1
    if reason=='epoch':g._feature_epoch+=1
    if reason=='registry':s._registries.side_effect=None;s._registries.return_value={'Wall':set(),'Tower':set()}
    if reason=='identity':s._inspect.return_value=None
    if reason=='authority':r.invoke.return_value=0
    if reason=='last_identity':s._inspect.side_effect=[t,None]
    with pytest.raises(WorkshopUnavailable):s.demolish(t,token)
    assert not r.managed_info.called

def test_timeout_is_recorded_and_never_automatically_retried(service):
    s,g,r,t,token,b=service;r.managed_info.side_effect=WorkshopUnavailable('timeout')
    with pytest.raises(WorkshopUnavailable):s.demolish(t,token)
    with pytest.raises(WorkshopUnavailable):s.demolish(t,token)
    assert r.managed_info.call_count==1

def test_explicit_refresh_allows_confirmed_demolished_actor_after_native_pool_rebuild(service):
    s,g,r,t,token,b=service
    assert s.demolish(t,token)[0]
    s._registries=Mock(return_value={'Wall':{123},'Tower':set()})
    value=s.snapshot()
    assert value['rows']==(t,) and not s.attempted
    s._registries=Mock(side_effect=[{'Wall':{123},'Tower':set()},{'Wall':set(),'Tower':set()}])
    assert s.demolish(t,token)[0] and r.managed_info.call_count==2

@pytest.mark.parametrize('field',('scope','native','klass','damage','until','object'))
def test_manual_breach_suppression_is_exact_identity_and_short_lived(field):
    g=NS(pid=2,_process_generation=3,_scene_generation=4)
    p=dict(native=10,**{'class':11},damageable=12)
    record=dict(scope=(2,3,4),native=10,klass=11,damage=12,until=time.monotonic()+5)
    g._manual_demolitions={8:record}
    assert d.is_manual_wall_destruction(g,8,p)
    if field=='object':assert not d.is_manual_wall_destruction(g,9,p);return
    if field=='scope':record[field]=(2,3,5)
    elif field=='until':record[field]=time.monotonic()-1
    else:record[field]+=1
    assert not d.is_manual_wall_destruction(g,8,p)

def test_constructing_service_is_dormant():
    game=Mock();service=d.BuildingDemolition(game)
    assert not game.mock_calls and not service.attempted and service.attempt_scope is None

def test_diagnostics_separate_dispatch_from_verified_effect_without_currency_receipts(service):
    s,g,r,t,token,b=service;g._runtime_diagnostics=NS(event=Mock(),receipt=Mock())
    s.demolish(t,token)
    events=g._runtime_diagnostics.event.call_args_list
    assert [c.kwargs['stage'] for c in events]==['dispatch','confirmed']
    assert events[0].kwargs['effect_verified'] is None
    assert events[1].kwargs['effect_verified'] is True and events[1].kwargs['native_returned'] is True
    assert all(not({'obj','native','klass','damage','go'}&set(c.kwargs)) for c in events)
    assert not g._runtime_diagnostics.receipt.called

def test_timeout_diagnostic_does_not_claim_that_effect_was_false(service):
    s,g,r,t,token,b=service;g._runtime_diagnostics=NS(event=Mock())
    r.managed_info.side_effect=WorkshopUnavailable('timeout')
    with pytest.raises(WorkshopUnavailable):s.demolish(t,token)
    record=g._runtime_diagnostics.event.call_args.kwargs
    assert record['stage']=='unconfirmed' and record['effect_verified'] is None
    assert record['native_returned'] is False and record['error']=='timeout'
