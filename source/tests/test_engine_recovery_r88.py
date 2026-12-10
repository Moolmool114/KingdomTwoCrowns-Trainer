"""Failure paths against synthetic memory and the self-process native harness."""
from pathlib import Path
from types import SimpleNamespace as NS
import subprocess,sys,threading
import pytest
from conftest import compiler_setup
from basic_actions import BasicActions
from workshop_runtime import WorkshopUnavailable
from worker_courage import worker_nested
from remote_scratch import tracked_call,MAX_PAGES


def actions(write_mode):
    obj=0x100000;value=[.5];writes=[]
    def write(at,desired):
        writes.append((at,desired))
        if write_mode[0]=='good':value[0]=desired;return True
        if write_mode[0]=='changed_but_false':value[0]=desired;return False
        return write_mode[0]!='false'
    game=NS(_workshop_lock=threading.RLock(),h_process=1,read_ptr=lambda at:123,
        read_float=lambda at:value[0],write_float=write)
    a=BasicActions.__new__(BasicActions);a.game=game;a.lock=threading.RLock()
    a.records={(obj,'spawnInterval'):dict(obj=obj,native=123,offset=36,original=120.,last=.5,key='fast_beggars')}
    a.enabled=dict(fast_beggars=True,archers_no_queue=False)
    return a,value,writes


@pytest.mark.parametrize('mode',('false','unconfirmed','changed_but_false'))
def test_failed_restore_keeps_receipt_and_can_retry(mode):
    compiler_setup()
    mode=[mode];a,value,writes=actions(mode)
    with pytest.raises(WorkshopUnavailable):a.set_feature('fast_beggars',False)
    assert a.enabled['fast_beggars'] and a.records
    mode[0]='good';assert a.set_feature('fast_beggars',False)['enabled'] is False
    assert not a.records and value[0]==120.


def test_clear_failure_does_not_discard_remaining_owned_values():
    mode=['false'];a,value,writes=actions(mode)
    with pytest.raises(WorkshopUnavailable):a.clear()
    assert a.records and a.enabled['fast_beggars']
    mode[0]='good';a.clear();assert not a.records and not a.enabled['fast_beggars']


@pytest.mark.parametrize('bad',('identity','value','zero_value'))
def test_failed_raw_reads_are_not_mistaken_for_destroyed_object_or_zero(bad):
    import struct
    a,value,writes=actions(['good']);record=next(iter(a.records.values()))
    if bad=='zero_value':record['last']=0.;record['original']=0.;value[0]=0.
    def read(at,size):
        if at==record['obj']+0x10:return None if bad=='identity' else struct.pack('<Q',123)
        return None
    a.game.read_mem=read
    with pytest.raises(WorkshopUnavailable):a.set_feature('fast_beggars',False)
    assert a.enabled['fast_beggars'] and a.records and not writes


def test_nested_metadata_timeouts_share_the_existing_process_quota():
    allocated=[];freed=[]
    def allocate(*args):
        at=0x100000+len(allocated)*0x1000;allocated.append(at);return at
    def api(*args):
        tracked_call(lambda:0);raise WorkshopUnavailable('synthetic unconfirmed request')
    kernel=NS(VirtualAllocEx=allocate,VirtualFreeEx=lambda *args:(freed.append(args),1)[1])
    game=NS(pid=0,_process_generation=1,core=NS(Core_GetProcessHandle=lambda:1))
    binding=NS(game=game,runtime=NS(api=api),kernel=kernel,handle=1,write=lambda *args:None)
    for _ in range(MAX_PAGES+8):
        with pytest.raises(WorkshopUnavailable):worker_nested(binding,100,'NestedWorker')
    assert len(allocated)==MAX_PAGES and len(game._remote_scratch['pages'])==MAX_PAGES
    assert not freed


def test_native_failure_injection_on_self_process_only():
    root=Path(__file__).resolve().parents[1];script=root/'scratch/session_r88/run_native_recovery.py'
    if not script.is_file():pytest.skip('Run tests/native_recovery_r88.cpp with MSVC')
    result=subprocess.run([sys.executable,str(script)],cwd=root,capture_output=True,text=True,timeout=120)
    assert result.returncode==0,result.stdout+result.stderr
    assert 'self-process only' in result.stdout
