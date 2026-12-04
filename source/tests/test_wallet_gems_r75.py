"""Execute production-emitted x64 gates, with every game API mocked."""
from pathlib import Path
import struct,json,ctypes as C
import pytest

ROOT=Path(__file__).resolve().parents[1]
_probe=ROOT/'scratch/session_r75/wallet_harness.dll'
if not _probe.is_file():
    pytest.skip('Historical game-build harness is not included', allow_module_level=True)
DLL=C.CDLL(str(_probe))
DLL.Setup.restype=C.c_uint64;DLL.Emit.argtypes=[C.c_int];DLL.Emit.restype=C.c_uint64
DLL.Gem.argtypes=[C.c_int];DLL.Gem.restype=C.c_int
DLL.Run.argtypes=[C.c_int,C.c_int,C.c_uint64,C.c_int,C.c_int,C.c_int,C.c_int];DLL.Run.restype=C.c_int
BASE=DLL.Setup()
for ident in (4,5,6,25):assert DLL.Emit(ident)
assert DLL.Gem(1)

def run(id,currency,wallet=0x12340000,enabled=1,amount=0,policy=0,early=False):
 result=DLL.Run(id,currency,wallet,enabled,amount,policy,int(early))
 return BASE+(0x811943 if result else 0x811C35),result,result

@pytest.mark.parametrize('id',(4,5,6))
@pytest.mark.parametrize('wallet',(0x12340000,0x56780000,0x99990000))
@pytest.mark.parametrize('currency',(0,1,2,-1))
@pytest.mark.parametrize('enabled',(0,1))
def test_affordability_and_remove_scoped_to_both_rulers_and_known_currency(id,wallet,currency,enabled):
 _,result,_=run(id,currency,wallet,enabled)
 free=wallet in (0x12340000,0x56780000) and (currency==0 or currency==1 and enabled)
 assert result==(1 if id==6 else 0) if free else result==0x33

@pytest.mark.parametrize('wallet',(0x12340000,0x56780000,0x99990000))
@pytest.mark.parametrize('currency',(0,1,2))
@pytest.mark.parametrize('enabled',(0,1))
@pytest.mark.parametrize('policy',(0,3,4,5))
def test_drop_keeps_amount_only_for_free_ruler_and_never_overflow(wallet,currency,enabled,policy):
 _,_,result=run(25,currency,wallet,enabled,amount=7,policy=policy)
 free=wallet in (0x12340000,0x56780000) and (currency==0 or currency==1 and enabled) and policy<4
 assert result==(7 if free else 6)

@pytest.mark.parametrize('wallet',(0x12340000,0x56780000,0x99990000))
@pytest.mark.parametrize('currency',(0,1,2))
@pytest.mark.parametrize('enabled',(0,1))
@pytest.mark.parametrize('amount',(0,1,5))
@pytest.mark.parametrize('policy',(0,3,4,5,-1))
def test_zero_gem_drop_gate_has_no_npc_or_other_currency_effect(wallet,currency,enabled,amount,policy):
 destination,_,_=run(6,currency,wallet,enabled,amount,policy=policy,early=True)
 allowed=amount>0 or wallet in (0x12340000,0x56780000) and currency==1 and enabled and 0<=policy<4
 assert destination==BASE+(0x811943 if allowed else 0x811C35)

def test_owned_gem_site_restores_and_foreign_bytes_are_never_overwritten():
 assert DLL.Gem(0)
 original=bytes.fromhex('85c00f8ef2020000');assert C.string_at(BASE+0x81193B,8)==original
 C.memmove(BASE+0x81193B,b'FOREIGN!',8)
 assert not DLL.Gem(1) and C.string_at(BASE+0x81193B,8)==b'FOREIGN!'
 C.memmove(BASE+0x81193B,original,8)
