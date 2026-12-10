from pathlib import Path
from types import SimpleNamespace as NS
import math,struct
import pefile,pytest
import quick_pay as q
from workshop_runtime import WorkshopUnavailable

@pytest.fixture
def env(monkeypatch):
    p=pefile.PE(str(Path(__file__).resolve().parents[1]/'GameAssembly.dll'),fast_load=True)
    body=p.get_data(q.PAYMENT[0],q.PAYMENT[1]);p.close()
    class Game:
        pid=10;_process_generation=1;module_base=0x180000000
        def __init__(self):
            self.memory={};self.pointers={0x2080:0x3000,0x2088:0x4000,0x3000:0x5000,0x3010:0x6000,0x4000:0x5000,0x4010:0x7000}
            self.local={0x3000:1,0x4000:0};self.scope=(0x1000,0x2000,3,0x3000,5,6,7);self.writes=[];self.reads=0
            for at,v in ((0x3040,.4),(0x4040,.8),(0x3038,.25),(0x3048,.5),(0x304c,.2)):self.memory[at]=struct.pack('<f',v)
        def scene_identity(self):return self.scope
        def is_gameplay_ready(self):return True
        def read_ptr(self,at):self.reads+=1;return self.pointers.get(at,0)
        def read_byte(self,at):self.reads+=1;return self.local.get(at-0x220,0)
        def read_mem(self,at,n):self.reads+=1;return body if at==self.module_base+q.PAYMENT[0] else self.memory.get(at)
        def write_mem(self,at,value):self.writes.append((at,value));self.memory[at]=value;return True
        def _get_workshop_runtime(self):return runtime
    g=Game();runtime=NS(refresh_scene=lambda:None,class_name=lambda o:'Player',fields=lambda o:{'timeBetweenCoins':0x40},ptr=lambda info:g.module_base+q.PAYMENT[0])
    def method_info(*args,**signature):
        assert args==(0x5000,'UpdatePayState',3)
        assert signature==dict(parameters=('System.Boolean',)*3,owner=('','Player'),returns=('code',1))
        return 123
    monkeypatch.setattr(q,'RuleBindings',lambda g:NS(method_info=method_info))
    monkeypatch.setattr(q,'native_site',lambda g,o:(100,1,'Player'))
    return q.QuickPay(g),g

def test_only_local_continuous_payment_interval_changes_and_restores_exact_bytes(env):
    s,g=env;before=dict(g.memory);assert s.set_enabled(True)['enabled']
    assert [a for a,_ in g.writes]==[0x3040]
    assert math.isclose(struct.unpack('<f',g.memory[0x3040])[0],.1,rel_tol=1e-6)
    assert all(g.memory[k]==v for k,v in before.items() if k!=0x3040)
    assert s.observed() is True;s.close();assert g.memory==before and s.observed() is False

def test_two_local_players_and_idempotent_refresh(env):
    s,g=env;g.local[0x4000]=1;before=dict(g.memory);s.set_enabled(True);writes=len(g.writes)
    g.reads=0
    for _ in range(100):s.refresh()
    assert len(g.writes)==writes==2 and g.reads<4000
    s.close();assert g.memory==before

def test_unknown_foreign_value_is_not_overwritten_or_restored(env):
    s,g=env;s.set_enabled(True);foreign=struct.pack('<f',.7);g.memory[0x3040]=foreign;writes=len(g.writes)
    assert s.observed() is None
    with pytest.raises(WorkshopUnavailable):s.refresh()
    s.close();assert g.memory[0x3040]==foreign and len(g.writes)==writes

@pytest.mark.parametrize('value',(float('nan'),float('inf'),-1.,0.,10.))
def test_invalid_intervals_do_not_enable_or_write(env,value):
    s,g=env;g.memory[0x3040]=struct.pack('<f',value)
    with pytest.raises(WorkshopUnavailable):s.set_enabled(True)
    assert not s.enabled and not g.writes

def test_new_process_never_restores_old_addresses(env):
    s,g=env;s.set_enabled(True);writes=len(g.writes);g._process_generation=2
    assert s.observed() is False;s.close();assert len(g.writes)==writes

def test_disabled_path_has_no_memory_io_or_background_jobs():
    class NoGame:
        def __getattr__(self,key):raise AssertionError(key)
    s=q.QuickPay(NoGame())
    for _ in range(10000):s.refresh();assert s.observed() is False
    assert not s.records

def test_only_payment_interval_is_used_at_verified_native_comparison(env):
    _,g=env;body=g.read_mem(g.module_base+q.PAYMENT[0],q.PAYMENT[1])
    assert body[0x95A:0x95E]==bytes.fromhex('0f2f4740') # comiss xmm0,[rdi+40h]
