"""Execute the exact banker predicate in this test process, never the game."""
import ctypes as C
import hashlib,struct
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from banker_capacity import BankerCapacity,MARKERS,adopt_banker_gate
from banker_capacity_generated import BANKER_GATE
from rule_contracts import CONTRACTS
from rule_runtime import qwords
from workshop_runtime import WorkshopUnavailable

@pytest.fixture(scope='module')
def native_gate():
    kernel=C.windll.kernel32
    kernel.VirtualAlloc.argtypes=[C.c_void_p,C.c_size_t,C.c_ulong,C.c_ulong];kernel.VirtualAlloc.restype=C.c_void_p
    kernel.VirtualFree.argtypes=[C.c_void_p,C.c_size_t,C.c_ulong]
    context=C.create_string_buffer(16);calls=[]
    @C.CFUNCTYPE(C.c_int,C.c_void_p,C.c_void_p)
    def original(player,info):calls.append((player,info));return 73
    code=BANKER_GATE.replace(qwords(MARKERS[0]),qwords(C.addressof(context))).replace(qwords(MARKERS[1]),qwords(C.cast(original,C.c_void_p).value))
    allocation=kernel.VirtualAlloc(None,4096,0x3000,0x40);assert allocation
    C.memmove(allocation,code,len(code))
    entry=C.CFUNCTYPE(C.c_int,C.c_void_p,C.c_void_p)(allocation)
    yield context,calls,entry
    assert kernel.VirtualFree(allocation,0,0x8000)

@pytest.mark.parametrize('enabled,capacity_active',[(0,0),(0,1),(1,0),(1,1)])
@pytest.mark.parametrize('local,index,capacity,owner,native',[
    (1,0,0x7fffffff,True,True),(1,1,0x7fffffff,True,True),
    (0,0,0x7fffffff,True,True),(1,-1,0x7fffffff,True,True),(1,2,0x7fffffff,True,True),
    (1,0,30,True,True),(1,0,0,True,True),(1,0,0x7fffffff,False,True),
    (1,0,0x7fffffff,True,False)])
def test_exact_native_gate_only_relaxes_owned_expanded_player_threshold(native_gate,enabled,capacity_active,local,index,capacity,owner,native):
    ctx,calls,entry=native_gate;calls.clear();C.memmove(C.addressof(ctx),qwords(enabled,capacity_active),16)
    player=C.create_string_buffer(0x300);wallet=C.create_string_buffer(0x100)
    def put(buffer,offset,fmt,value):struct.pack_into(fmt,buffer,offset,value)
    p,w=C.addressof(player),C.addressof(wallet)
    put(player,0x10,'<Q',1);put(player,0x220,'<B',local);put(player,0x2A4,'<i',index);put(player,0xF0,'<Q',w)
    put(wallet,0x10,'<Q',int(native));put(wallet,0x54,'<i',capacity);put(wallet,0x78,'<Q',p if owner else 0)
    before=bytes(player),bytes(wallet);value=entry(p,0x192837)
    relaxed=bool(enabled and capacity_active and local and index in (0,1) and capacity==0x7fffffff and owner and native)
    assert value==(0 if relaxed else 73)
    assert calls==([] if relaxed else [(p,0x192837)])
    assert before==(bytes(player),bytes(wallet))  # No balance, HP or game-state writes.

def test_null_player_always_calls_original(native_gate):
    ctx,calls,entry=native_gate;calls.clear();C.memmove(C.addressof(ctx),qwords(1,1),16)
    assert entry(None,55)==73 and calls==[(None,55)]

def fake_controller(success=True):
    core=NS(Core_SetCheat=Mock(return_value=success));g=NS(core=core)
    value=BankerCapacity(g);patch=NS(context=0x10000,enable=Mock(),disable=Mock())
    value.patch=patch;value.bindings=NS(write=Mock());value.prepare=Mock(return_value=patch)
    return value,core,patch

def test_disable_refusal_preserves_active_gate_and_does_not_truncate_balance():
    value,core,patch=fake_controller(False)
    assert value.set_enabled(False) is False
    patch.disable.assert_not_called();value.bindings.write.assert_not_called()

def test_failed_native_enable_restores_gate_without_setting_capacity_flag():
    value,core,patch=fake_controller(False);assert value.set_enabled(True) is False
    patch.disable.assert_called_once();assert all(call.args[1]!=qwords(1) for call in value.bindings.write.call_args_list)

def test_normal_enable_and_disable_own_only_the_call_site_and_two_flags():
    value,core,patch=fake_controller();assert value.set_enabled(True)
    assert value.bindings.write.call_args_list[-1].args==(patch.context+8,qwords(1))
    assert value.set_enabled(False);patch.disable.assert_called_once()
    assert core.Core_SetCheat.call_args_list[-1].args==(26,0)

def test_supplemental_contract_failure_warns_and_still_attempts_original_capacity():
    value,core,patch=fake_controller();value.game.compatibility_notice=Mock()
    value.prepare=Mock(side_effect=WorkshopUnavailable('synthetic contract mismatch'))
    assert value.set_enabled(True)
    core.Core_SetCheat.assert_called_once_with(26,1)
    value.game.compatibility_notice.assert_called_once();patch.enable.assert_not_called()

def test_supplemental_cleanup_problem_cannot_misreport_a_successful_native_disable():
    value,core,patch=fake_controller();value.close=Mock(side_effect=WorkshopUnavailable('foreign patch retained'))
    assert value.set_enabled(False) is True
    core.Core_SetCheat.assert_called_once_with(26,0)

def test_banker_factory_coroutine_and_call_are_verified_against_shipping_game(installed_game_image):
    import pefile
    pe=pefile.PE(str(installed_game_image),fast_load=True)
    binary=installed_game_image.read_bytes();c=CONTRACTS['banker_capacity']
    for rva,size,expected in ((0x733690,c['entry_size'],c['entry_sha256']),(c['body_rva'],c['size'],c['sha256'])):
        offset=pe.get_offset_from_rva(rva);body=binary[offset:offset+size]
        assert hashlib.sha256(body).hexdigest()==expected
    off=pe.get_offset_from_rva(c['body_rva'])+c['site'];call=binary[off:off+5]
    assert call[0]==0xE8 and c['body_rva']+c['site']+5+struct.unpack_from('<i',call,1)[0]==0x710530

@pytest.mark.parametrize('tamper',[None,'foreign_gate','foreign_body','invalid_context','getter'])
def test_restarting_app_adopts_only_its_exact_code_and_normalized_native_contract(tamper,installed_game_image):
    import pefile
    pe=pefile.PE(str(installed_game_image),fast_load=True)
    binary=installed_game_image.read_bytes();c=CONTRACTS['banker_capacity'];base=0x180000000
    target=base+c['body_rva'];callee=base+0x710530;factory=base+0x733690;region=base+0x7000000;ctx=region+0x1000
    read=lambda rva,n:binary[pe.get_offset_from_rva(rva):pe.get_offset_from_rva(rva)+n]
    body=bytearray(read(c['body_rva'],c['size']));body[c['site']:c['site']+5]=b'\xE8'+struct.pack('<i',region-target-c['site']-5)
    code=BANKER_GATE.replace(qwords(MARKERS[0]),qwords(ctx)).replace(qwords(MARKERS[1]),qwords(callee))
    memory={(factory,c['entry_size']):read(0x733690,c['entry_size']),
        (target,c['size']):bytes(body),(region,len(code)):code,(ctx,16):qwords(1,1),
        (callee,c['callee_size']):read(0x710530,c['callee_size'])}
    if tamper=='foreign_gate':memory[(region,len(code))]=b'\x90'*len(code)
    if tamper=='foreign_body':body[0]^=1;memory[(target,c['size'])]=bytes(body)
    if tamper=='invalid_context':memory[(ctx,16)]=qwords(2,1)
    if tamper=='getter':memory[(callee,c['callee_size'])]=b'\x90'*c['callee_size']
    b=NS(game=NS(module_base=base,read_mem=lambda at,n:memory.get((at,n))),valid=Mock(),
         klass=lambda name:name,method=lambda name,*_:factory if name=='Banker' else callee)
    if tamper:
        with pytest.raises(WorkshopUnavailable):adopt_banker_gate(b)
    else:
        patch=adopt_banker_gate(b);assert patch.region==region and patch.context==ctx and patch.enabled
