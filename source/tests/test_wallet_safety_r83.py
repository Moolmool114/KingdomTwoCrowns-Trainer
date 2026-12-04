"""Native ownership recovery and real generated treasury instructions, game untouched."""
from pathlib import Path
import ctypes as C,subprocess
import pytest
from conftest import compiler_setup
from test_capacity_guard_r62 import capacity_probe

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def retained(capacity_probe):
    n=capacity_probe
    n.ProbeRetainedSetup.argtypes=[C.c_uint];n.ProbeRetainedSetup.restype=C.c_int
    n.ProbeRetainedAddress.argtypes=[C.c_int];n.ProbeRetainedAddress.restype=C.c_uint64
    try:yield n
    finally:n.ProbeRetainedCleanup()

@pytest.mark.parametrize('mask',[0,1,2,1<<12,0x1555,0x1FFF])
def test_recovers_exact_owned_or_partial_hooks_after_host_state_is_lost(retained,mask):
    assert retained.ProbeRetainedSetup(mask)
    addresses=[retained.ProbeRetainedAddress(i) for i in range(13)];remote=retained.ProbeRetainedAddress(-1)
    before=[C.string_at(p,16) for p in addresses]+[C.string_at(remote,8192)]
    assert retained.ProbeRetainedRecover()==1
    assert before==[C.string_at(p,16) for p in addresses]+[C.string_at(remote,8192)]
    assert C.string_at(retained.ProbeRetainedAddress(-1)+48,1)==b'\1'
    assert retained.ProbeRetainedRecover()==1

@pytest.mark.parametrize('mode,index',[(0,0),(0,12),(1,0),(1,12),(2,0)])
def test_foreign_entry_modified_gate_and_bad_marker_cause_zero_remote_writes(retained,mode,index):
    assert retained.ProbeRetainedSetup(0x1FFF);retained.ProbeRetainedCorrupt(mode,index)
    addresses=[retained.ProbeRetainedAddress(i) for i in range(13)];remote=retained.ProbeRetainedAddress(-1)
    before=[C.string_at(p,16) for p in addresses]+[C.string_at(remote,8192)]
    assert retained.ProbeRetainedRecover()==0
    assert before==[C.string_at(p,16) for p in addresses]+[C.string_at(remote,8192)]

@pytest.fixture(scope='session')
def treasury_probe(tmp_path_factory):
    folder=tmp_path_factory.mktemp('native_treasury_exit');dll=folder/'treasury.dll'
    bat=compiler_setup()
    command=f'call "{bat}" >nul && cl.exe /nologo /O2 /LD /EHsc "{ROOT / "tests/native_treasury_exit_r83.cpp"}" /Fo"{folder / "probe.obj"}" /Fd"{folder / "probe.pdb"}" /link /OUT:"{dll}" /IMPLIB:"{folder / "probe.lib"}"'
    p=subprocess.run(command,shell=True,capture_output=True,timeout=120);assert not p.returncode,(p.stdout+p.stderr).decode(errors='replace')
    n=C.CDLL(str(dll));n.ProbeTreasury.argtypes=[C.c_int]*6+[C.POINTER(C.c_int64)];n.ProbeTreasury.restype=C.c_int
    return n

@pytest.mark.parametrize('mode,coins,gems,bank,target,expected',[(2,1000,4,80,31,(31,1049,4,969)),(2,35,0,80,35,(35,80,0,0)),(0,25,0,80,1,(1,104,0,24)),(1,3,2,80,10,(10,73,2,7)),(1,3,2,2,10,(5,0,2,2)),(2,1000,0,99999990,35,(1000,99999990,0,0))])
def test_native_deposit_and_original_deposit_refill_conserve_coins(treasury_probe,mode,coins,gems,bank,target,expected):
    result=(C.c_int64*4)();assert treasury_probe.ProbeTreasury(mode,coins,gems,bank,target,0,result)==1
    assert tuple(result)==expected and result[0]+result[1]==coins+bank and result[2]==gems

@pytest.mark.parametrize('bad',[1,2,3,4])
def test_native_player_deposit_rechecks_owner_wallet_bank_and_coin_kind(treasury_probe,bad):
    result=(C.c_int64*4)();assert treasury_probe.ProbeTreasury(2,1000,4,80,31,bad,result)==-3
    assert tuple(result[:3])==(1000,80,4)


@pytest.mark.parametrize('mode,coins,gems,special,limit,two,status',[
    (1,5000,10,4,1000,0,1),(0,20,10,4,1000,0,1),(0,35,1,0,1000,0,-4),
    (0,10,10,20,35,0,-4),(0,10,10,20,1000,0,1),(0,10,10,0,35,30,-4),
    (0,10,5,0,35,10,1),(1,100000,0,0,1000,100000,1)])
def test_game_thread_commit_checks_both_wallets_before_any_change(capacity_probe,mode,coins,gems,special,limit,two,status):
    n=capacity_probe;n.ProbeCapacityCommit.argtypes=[C.c_int]*7+[C.POINTER(C.c_int64)];n.ProbeCapacityCommit.restype=C.c_int
    out=(C.c_int64*5)();assert n.ProbeCapacityCommit(mode,coins,gems,special,limit,0,two,out)==status
    if status!=1:assert tuple(out[:3])==(0x7fffffff,0,1)
    elif mode:assert tuple(out[:4])==(0x7fffffff,0,1,limit)
    else:assert tuple(out[:3])==(limit,1,0)
    if two and status==1:assert out[4]==(0x7fffffff if mode else limit)

@pytest.mark.parametrize('mode',[0,1])
@pytest.mark.parametrize('bad',range(1,11))
def test_game_thread_commit_rejects_changed_native_wallet_scene_and_bad_counts(capacity_probe,mode,bad):
    n=capacity_probe;n.ProbeCapacityCommit.argtypes=[C.c_int]*7+[C.POINTER(C.c_int64)]
    out=(C.c_int64*5)();assert n.ProbeCapacityCommit(mode,10,5,0,35,bad,0,out)==-3
    assert tuple(out[:3])==((35,1,0) if mode else (0x7fffffff,0,1))


def test_hidden_player_two_purse_does_not_block_solo_exit_or_lose_its_coins(capacity_probe):
    n=capacity_probe;n.ProbeCapacityCommit.argtypes=[C.c_int]*7+[C.POINTER(C.c_int64)]
    out=(C.c_int64*5)();assert n.ProbeCapacityCommit(0,20,10,0,1000,11,44,out)==1
    assert tuple(out[:3])==(1000,1,0) and out[4]==1000


@pytest.mark.parametrize('bad',[1,2,3,4])
def test_treasury_disable_leaves_foreign_entry_gate_or_callback_untouched(capacity_probe,bad):
    n=capacity_probe;n.ProbeOverflowDisable.argtypes=[C.c_int,C.c_int,C.POINTER(C.c_int64)]
    out=(C.c_int64*5)();assert n.ProbeOverflowDisable(bad,0,out)==0
    assert out[0]==1 and out[3]==1 and out[4]==1


@pytest.mark.parametrize('original',[0,1])
def test_treasury_disable_restores_only_exact_owned_entries_or_already_original(capacity_probe,original):
    n=capacity_probe;n.ProbeOverflowDisable.argtypes=[C.c_int,C.c_int,C.POINTER(C.c_int64)]
    out=(C.c_int64*5)();assert n.ProbeOverflowDisable(0,original,out)==1
    assert tuple(out[1:])==(1,1,0,0)


@pytest.mark.parametrize('condition',range(5))
def test_bridge_idle_requires_readable_no_pending_no_executing_command(capacity_probe,condition):
    assert capacity_probe.ProbeBridgeIdle(condition)==(1 if condition==0 else 0)


@pytest.mark.parametrize('mode',[0,1])
@pytest.mark.parametrize('active',[0,1])
def test_pending_transaction_is_not_overwritten_or_uninstalled(capacity_probe,mode,active):
    n=capacity_probe;n.ProbeCapacityBusy.argtypes=[C.c_int,C.c_int,C.POINTER(C.c_int64)]
    out=(C.c_int64*3)();assert n.ProbeCapacityBusy(mode,active,out)==0
    assert tuple(out)==(1,active,4)


def test_state_read_failure_keeps_mode_and_recovery_path_instead_of_reporting_off(capacity_probe):
    n=capacity_probe;n.ProbeCapacityStateReadFailure.argtypes=[C.POINTER(C.c_int64)]
    out=(C.c_int64*3)();assert n.ProbeCapacityStateReadFailure(out)==0
    assert tuple(out)==(1,1,1)
