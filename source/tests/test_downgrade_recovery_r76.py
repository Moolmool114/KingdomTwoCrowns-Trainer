from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
import building_downgrade as d
from workshop_runtime import WorkshopUnavailable

def test_missing_core_is_preflight_chinese_and_never_leaves_pending():
    g=NS(pid=1,_process_generation=1,_scene_generation=1,_feature_epoch=0,scene_identity=lambda:123,core=NS())
    service=d.BuildingDowngrade(g)
    for _ in range(3):
        with pytest.raises(d.NotSubmitted,match='核心组件版本不匹配'):service.downgrade(dict(kind='Tower',level=4,x=20),d.scope(g))
        assert not service.inflight and not service.pending and service.command_region is None

@pytest.fixture
def service(monkeypatch):
    scene=(1,2,3,4,5,6,7)
    g=NS(pid=10,_process_generation=1,_scene_generation=2,_feature_epoch=0,scene_identity=lambda:scene,
        core=NS(Core_RunBuildingSwap=lambda *a:None),module_base=0x180000000)
    a=dict(obj=100,native=200,klass=300,kind='Tower',level=4,x=20.,damage=0,scene=1,go=400,prefab='Tower4(Clone)',name='箭塔 Lv.4')
    b=dict(a,obj=101,native=201,x=40.)
    token=d.scope(g);s=d.BuildingDowngrade(g)
    r=NS(invoke=lambda *a:1,ptr=lambda i:g.module_base+(0x6F2C60 if i==1 else 0x6F3300),fields=lambda o:{'nextPrefab':0x150})
    s._environment=lambda:(r,2,1,token);s._inspect=lambda r,o,k,scene:dict(a if o==100 else b)
    s._registries=lambda *a:{'Tower':{100,101},'Wall':set()}
    s.catalog=lambda r:[dict(go=999,id=1)]
    s.lower=lambda *a:dict(id=2,name='Tower3')
    g.read_ptr=lambda at:999 if at==916 else 900 if at in (1000+0x150,) else 300
    g.read_mem=lambda at,n:__import__('basic_actions').WORLD_AUTH_PREFIX if at==g.module_base+__import__('basic_actions').WORLD_AUTH_RVA else None
    g.get_transform_x=lambda obj:20 if obj==100 else 40
    monkeypatch.setattr(d,'verify_contract',lambda *a:None)
    monkeypatch.setattr(d,'attached_components',lambda *a:{'PayableUpgrade':1000})
    monkeypatch.setattr(d,'RuleBindings',lambda g:NS(method_info=lambda klass,name,*a,**kw:1 if name=='SetNextPrefab' else 2,managed_type=lambda k:123))
    monkeypatch.setattr(d,'native_site',lambda g,o:(400,1,'Tower4(Clone)'))
    monkeypatch.setattr(d,'number',lambda *a:4)
    return s,g,r,a,b,token

def test_known_rejection_unlocks_same_building_and_does_not_mark_breach(service):
    s,g,r,a,b,t=service;s.native_swap=Mock(side_effect=d.NotSubmitted('接口变化，未执行'))
    for _ in range(2):
        with pytest.raises(d.NotSubmitted):s.downgrade(a,t)
        assert not s.inflight and not s.pending and not g._manual_demolitions
    assert s.native_swap.call_count==2

def test_unconfirmed_one_target_never_globally_blocks_next_building_or_reuses_its_context(service):
    s,g,r,a,b,t=service
    def fail(*args):
        s._swap_attempted=True;s._swap_status=0;s.command_region=0x70000
        raise WorkshopUnavailable('超时')
    s.native_swap=fail
    with pytest.raises(WorkshopUnavailable,match='超时'):s.downgrade(a,t)
    assert not s.inflight and len(s.pending)==1 and s.command_region is None
    with pytest.raises(WorkshopUnavailable,match='这座建筑'):s.downgrade(a,t)
    s.native_swap=Mock(side_effect=d.NotSubmitted('已到达第二座建筑'))
    with pytest.raises(d.NotSubmitted,match='第二座'):s.downgrade(b,t)
    assert not s.inflight and len(s.pending)==1 and s.native_swap.call_count==1

def test_pending_result_is_reconciled_read_only_after_native_replacement_appears(service,monkeypatch):
    s,g,r,a,b,t=service;s.pending[1]=dict(scope=t,target=a,context=None,original_go=999)
    s._registries=lambda *args:{'Tower':{102},'Wall':set()}
    monkeypatch.setattr(d,'number',lambda *a:3);g.get_transform_x=lambda o:20
    s._inspect=lambda *a:dict(obj=102,level=3)
    s.reconcile(r,2,1,t);assert not s.pending

def test_max_tier_with_null_next_prefab_reaches_native_dispatch(service):
    s,g,r,a,b,t=service;read=g.read_ptr
    g.read_ptr=lambda at:0 if at==1000+0x150 else read(at)
    s.native_swap=Mock(side_effect=d.NotSubmitted('已到达原生入口'))
    with pytest.raises(d.NotSubmitted,match='原生入口'):s.downgrade(a,t)
    assert s.native_swap.call_args.args[-1]==dict(id=0,go=0)
    assert not s.inflight and not s.pending

def test_rollback_field_requires_exact_owner_offset_and_managed_type():
    import struct
    g=NS(read_ptr=lambda at:100,read_mem=lambda at,n:struct.pack('<i',0x150))
    r=NS(ptr=lambda at:200 if at==100+0x80 else 100 if at==200+0x10 else 300,
         text=lambda at:'nextPrefab')
    b=NS(game=g,runtime=r,type_identity=lambda kind:'UnityEngine.GameObject')
    assert d.next_prefab_field(b,1)==200
    b.type_identity=lambda kind:'System.String'
    with pytest.raises(d.NotSubmitted):d.next_prefab_field(b,1)
