"""R86 fixes with temporary files and isolated function execution, never a game."""
import ast
import ctypes
import hashlib
import hmac
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
import permanent_file_patch as patcher
from disk_integrity import hash_file
from diagnostic_files import collect_file_hashes
from feedback import feedback_log_files,FeedbackStore

ROOT=Path(__file__).resolve().parents[1]


def extracted(name,namespace):
    tree=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf8'))
    node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
    node.decorator_list=[]
    exec(compile(ast.Module(body=[node],type_ignores=[]),'<isolated-main>','exec'),namespace)
    return namespace[name]


def fake_dll(tmp_path):
    path=tmp_path/'GameAssembly.dll';path.write_bytes(b'MZ'+bytes(126));return path


def apply_byte(path):
    raw=bytearray(path.read_bytes());raw[20]=42;path.write_bytes(raw);return 1


def test_permanent_patch_exact_backup_and_restore(tmp_path):
    path=fake_dll(tmp_path);original=path.read_bytes()
    receipt=patcher.apply_permanent_patch(path,apply_byte,lambda:False)
    assert receipt['count']==1 and path.read_bytes()[20]==42
    assert hash_file(path)==receipt['patched']
    assert (tmp_path/receipt['backup']).read_bytes()==original
    restored=patcher.restore_permanent_patch(path,lambda:False)
    assert restored['restored'] and path.read_bytes()==original
    assert not patcher._journal(path).exists()


@pytest.mark.parametrize('kind',('negative','exception','size','same','running','external'))
def test_permanent_failures_never_commit_bad_stage(tmp_path,kind):
    path=fake_dll(tmp_path);original=path.read_bytes()
    def write(stage):
        if kind=='negative':stage.write_bytes(b'changed');return -7
        if kind=='exception':raise OSError('synthetic core error')
        if kind=='size':stage.write_bytes(b'short');return 1
        if kind=='same':return 1
        if kind=='external':path.write_bytes(original[:-1]+b'X')
        return apply_byte(stage)
    with pytest.raises((ValueError,RuntimeError,OSError)):
        patcher.apply_permanent_patch(path,write,lambda:kind=='running')
    assert path.read_bytes()==(original[:-1]+b'X' if kind=='external' else original)
    assert not list(tmp_path.glob('.crownwatch-patch-*.dll'))


@pytest.mark.parametrize('kind',('backup_changed','game_changed','traversal','invalid_hash'))
def test_permanent_restore_rejects_untrusted_inputs(tmp_path,kind):
    path=fake_dll(tmp_path)
    receipt=patcher.apply_permanent_patch(path,apply_byte,lambda:False)
    if kind=='backup_changed':(tmp_path/receipt['backup']).write_bytes(b'bad')
    elif kind=='game_changed':path.write_bytes(path.read_bytes()[:-1]+b'X')
    else:
        data=json.loads(patcher._journal(path).read_text())
        data['backup' if kind=='traversal' else 'original']='../other' if kind=='traversal' else 'f'*63
        patcher._journal(path).write_text(json.dumps(data))
    current=path.read_bytes()
    with pytest.raises(ValueError):patcher.restore_permanent_patch(path,lambda:False)
    assert path.read_bytes()==current


def test_manual_hashes_keep_missing_distinct_and_use_matching_private_core(tmp_path):
    folder=tmp_path/'game';folder.mkdir()
    (folder/'trainer_core.dll').write_bytes(b'wrong-old-core')
    core=tmp_path/'private-core.dll';core.write_bytes(b'current')
    rows=collect_file_hashes(folder,core)
    assert len(rows)==6 and all(row['status']=='unavailable' for row in rows[:-1])
    assert rows[-1]['sha256']==hashlib.sha256(b'current').hexdigest()


def test_error_and_fatal_streams_are_attached_for_exact_session(tmp_path):
    current=tmp_path/'session.log';current.write_text('general')
    error=tmp_path/'session.errors.log';error.write_text('traceback')
    fatal=tmp_path/'session.fatal.log';fatal.write_text('fatal')
    assert {current,error,fatal}<=set(feedback_log_files(current,current))


def integrity_function(path,monkeypatch):
    import sys
    fake=NS(frozen=True,executable=str(path),argv=[str(path)],modules={'__main__':NS()})
    return extracted('verify_self_binary_integrity',dict(sys=fake,os=os,hashlib=hashlib,hmac=hmac,
        _HMAC_SEAL_SALT=b'public',_ECDSA_PUB_X=1,_ECDSA_PUB_Y=2,verify_ecdsa_signature=Mock(return_value=False)))


@pytest.mark.parametrize('bypass',('env','key_file','both'))
def test_compiled_unsigned_never_bypassed_by_environment_or_key_filename(tmp_path,monkeypatch,bypass):
    path=tmp_path/'not-signed.exe';path.write_bytes(b'MZ'+bytes(300))
    monkeypatch.chdir(tmp_path)
    if bypass in ('env','both'):monkeypatch.setenv('KINGDOM_DEV_MODE','1')
    if bypass in ('key_file','both'):(tmp_path/'developer_private_key.pem').write_bytes(b'FAKE filename only; not a real key')
    assert integrity_function(path,monkeypatch)() is False


def test_public_hmac_is_not_an_official_publisher_signature(tmp_path,monkeypatch):
    path=tmp_path/'hmac.exe';body=b'MZ'+bytes(300)
    path.write_bytes(body+hmac.new(b'public',body,hashlib.sha256).digest()+b'K2CSEAL\0')
    assert integrity_function(path,monkeypatch)() is False


def test_valid_asymmetric_result_uses_exact_streamed_body_hash(tmp_path):
    path=tmp_path/'fake-seal.exe';body=b'MZ'+b'A'*(2*1024*1024+17)
    path.write_bytes(body+(3).to_bytes(32,'big')+(4).to_bytes(32,'big')+b'K2CECDSA')
    verifier=Mock(return_value=True)
    fake=NS(frozen=True,executable=str(path),argv=[str(path)],modules={'__main__':NS()})
    function=extracted('verify_self_binary_integrity',dict(sys=fake,os=os,hashlib=hashlib,_ECDSA_PUB_X=1,
        _ECDSA_PUB_Y=2,verify_ecdsa_signature=verifier))
    assert function()
    verifier.assert_called_once_with(1,2,hashlib.sha256(body).digest(),3,4)


def test_disk_queue_failure_clears_busy_flag():
    owner=NS(_workshop_executor=NS(submit=Mock(side_effect=RuntimeError('closed'))),_workshop_jobs=[])
    logger=Mock();messages=Mock()
    queue=extracted('_queue_file_job',dict(debug_logger=logger,messagebox=messages))
    assert queue(owner,lambda:1,lambda result:None) is False
    assert not owner._disk_job and logger.exception.called


def test_report_hash_job_does_not_touch_tk_from_worker(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        owner=NS(game_folder=str(tmp_path),hooker=NS(core=NS(_name='absent.dll')),
            _workshop_executor=pool,_workshop_jobs=[],root=Mock())
        method=extracted('copy_diagnostic_report_to_clipboard',dict(debug_logger=Mock(),messagebox=Mock()))
        method(owner)
        assert owner._diagnostic_job
        future,callback=owner._workshop_jobs[0];future.result(timeout=10)
        assert not owner.root.method_calls


def test_future_license_text_exact_and_history_retained():
    canonical=json.loads((ROOT/'scratch/rights_review_20261029/canonical_texts.json').read_text(encoding='utf8'))
    assert (ROOT/'licenses/R86/LICENSE').read_text(encoding='utf8')==canonical['polyform_noncommercial_1_0_0']
    assert 'Permission is hereby granted' in (ROOT/'licenses/R86/history/MIT_public_repository_20261029.txt').read_text(encoding='utf8')


def test_all_shared_localizations_are_valid_utf8_and_keep_following_field():
    import struct
    from localization_terms import DEBUG_MENU_TERMS
    from disk_integrity import _localized
    for english,chinese in DEBUG_MENU_TERMS:
        en=english.encode();zh=chinese.encode()
        original=struct.pack('<I',len(en))+en+b'\0'*(-len(en)%4)
        result,records=_localized(original+b'NEXT-FIELD',[(en,zh)])
        length=struct.unpack_from('<I',result)[0]
        assert result[4:4+length].decode().rstrip()==chinese
        assert result[len(original):]==b'NEXT-FIELD'
        assert (length+3)//4*4==(len(en)+3)//4*4
        assert len(result)==len(original)+10 and len(records)==1


def test_real_main_disk_localization_uses_encoded_shared_terms(tmp_path):
    import struct
    from localization_terms import DEBUG_MENU_TERMS
    path=tmp_path/'level0';en=b'GIVE COINS'
    original=struct.pack('<I',len(en))+en+b'\0'*(-len(en)%4)
    path.write_bytes(original)
    owner=NS(level0_path=str(path),is_game_process_running=lambda:False,
        LEVEL0_LOC_TABLE=[(e.encode(),z.encode()) for e,z in DEBUG_MENU_TERMS])
    method=extracted('apply_level0_localization_file',dict(debug_logger=Mock()))
    assert method(owner,True)==1
    assert method(owner,False)==1
    assert path.read_bytes()==original


def test_debug_and_localization_switches_share_a_reversible_lifecycle(tmp_path):
    import struct
    import disk_integrity as di
    from disk_support import toggle_support
    level=tmp_path/'level0';dll=tmp_path/'GameAssembly.dll'
    raw=bytearray(0x4c447);en=b'GIVE COINS'
    original_field=struct.pack('<I',len(en))+en+b'\0'*(-len(en)%4)
    raw[0x100:0x100+len(original_field)]=original_field;level.write_bytes(raw)
    with dll.open('wb') as out:
        out.truncate(0x9ddaa5)
        for offset,original,replacement in di.DLL_PATCHES:out.seek(offset);out.write(original)
    original=(di.hash_file(level),di.hash_file(dll));terms=[(en,'给予金币'.encode())]
    assert toggle_support(level,dll,terms,True,lambda:False)['enabled']
    assert di.localize_level0(level,False,terms)==1
    assert level.read_bytes()[0x100:0x100+len(original_field)]==original_field
    assert di.localize_level0(level,True,terms)==1
    assert not toggle_support(level,dll,terms,True,lambda:False)['enabled']
    assert (di.hash_file(level),di.hash_file(dll))==original


def test_failed_disk_localization_does_not_claim_ui_enabled():
    # The command queues the operation; state is committed only by its success callback.
    source=(ROOT/'KingdomTrainer.pyw').read_text(encoding='utf8')
    block=source[source.index("        if cheat_id == 'debug_menu_localize':",source.index('    def toggle_cheat(')):]
    block=block[:block.index("        if cheat_id == 'treasury_link'")]
    assert block.index('def commit(count):')<block.index('self.cheat_states[cheat_id]=new_state')
    assert 'self._queue_file_job(' in block


def test_reconnect_clears_stale_ui_but_preserves_profile_and_camp_preference():
    snapshot={'cheats':{'god_mode':True}}
    remember=Mock();persist=Mock();refresh=Mock()
    owner=NS(hooker=NS(_process_generation=7),feature_memory=NS(remember=remember),
        _memory_current_key='old',_memory_cached_key='old',_memory_cached_snapshot=snapshot,
        _memory_persist=persist,_memory_restore_generation=9,
        _workshop_states={'cloud':True},cheat_states={'god_mode':True,'wallet_capacity':True,'preserve_camps':True,'mouse_pointer':True},
        update_cheat_ui=refresh)
    configs=[{'id':key} for key in owner.cheat_states]
    method=extracted('reconcile_new_process',dict(CHEATS=configs))
    method(owner,7)
    assert owner.cheat_states=={'god_mode':False,'wallet_capacity':False,'preserve_camps':True,'mouse_pointer':True}
    remember.assert_called_once_with('old',snapshot,'external')
    assert not owner._memory_ready and owner._memory_current is None and not owner._memory_sampling_paused
    assert owner._workshop_states=={'cloud':None} and owner._memory_restore_generation==10


def test_stale_attach_callback_cannot_reset_current_process():
    owner=NS(hooker=NS(_process_generation=8),cheat_states={'god_mode':True})
    extracted('reconcile_new_process',dict(CHEATS=[]))(owner,7)
    assert owner.cheat_states['god_mode']


def test_failed_python_cleanup_does_not_skip_core_detach():
    attached=[True]
    core=NS(Core_IsAttached=lambda:attached[0],Core_IsProcessAlive=lambda:False,
        Core_Detach=Mock(side_effect=lambda:attached.__setitem__(0,False)))
    owner=NS(core=core,pid=123,h_process=456,module_base=789,_basic_actions=NS(clear=Mock(side_effect=OSError('injected'))),
        audit_wallet=Mock(),clear_scene_caches=Mock())
    method=extracted('detach',dict(debug_logger=Mock(),record_lifecycle=Mock(),STAGE_GAME_DISCONNECTED='disconnected'))
    assert method(owner,diagnostic_reason='unit_test') is True
    core.Core_Detach.assert_called_once()
    assert owner.h_process is None and 'injected' in owner._advanced_close_errors


def test_worker_keeps_ownership_until_confirmed_detach():
    import threading
    from standalone_runtime import StandaloneRuntime
    release=Mock();event=threading.Event()
    owner=NS(process_monitor_loop=lambda:None,_native_closing=True,_native_detached=event,_native_lease=NS(release=release))
    worker=threading.Thread(target=StandaloneRuntime._memory_connection_worker,args=(owner,))
    worker.start()
    assert not release.called and worker.is_alive()
    event.set();worker.join(timeout=2)
    assert not worker.is_alive();release.assert_called_once()


def test_scratch_quota_survives_same_process_generation_changes(monkeypatch):
    import remote_scratch as rs
    monkeypatch.setattr(rs,'MAX_PAGES',2)
    monkeypatch.setattr(rs,'_process_key',lambda game,scope:(scope[0],42.))
    kernel=NS(VirtualAllocEx=Mock(side_effect=(0x10000,0x20000,0x30000)),VirtualFreeEx=Mock(return_value=1))
    owner=NS(pid=777,_process_generation=1,core=NS(Core_GetProcessHandle=lambda:888))
    for generation in (1,2):
        owner._process_generation=generation
        with rs.RemoteScratch(owner,64,'allocate',kernel=kernel):rs.tracked_call(lambda:0)
    owner._process_generation=3
    with pytest.raises(RuntimeError,match='上限'):
        with rs.RemoteScratch(owner,64,'allocate',kernel=kernel):pass
    assert kernel.VirtualAllocEx.call_count==2 and not kernel.VirtualFreeEx.called


def test_game_starting_after_disk_commit_reports_partial_without_live_rollback(tmp_path,monkeypatch):
    import disk_support as support
    checks=iter((False,True,True))
    commit=Mock(return_value={'enabled':True,'localizations':0})
    monkeypatch.setattr(support,'toggle_debug_files',commit)
    localize=Mock();monkeypatch.setattr(support,'localize_level0',localize)
    result=support.toggle_support(tmp_path/'level0',tmp_path/'GameAssembly.dll',[],True,lambda:next(checks))
    assert result['partial'] and result['enabled'] and not result['localization_applied']
    assert '汉化未完成' in result['warning']
    commit.assert_called_once();localize.assert_not_called()


def test_game_starting_after_text_restore_reports_actual_off_state(tmp_path,monkeypatch):
    import disk_support as support
    (tmp_path/'level0.crownwatch-localization.json').write_text('{}')
    running=[False]
    def restore(*args):running[0]=True;return 1
    monkeypatch.setattr(support,'localize_level0',restore)
    monkeypatch.setattr(support,'toggle_debug_files',Mock(side_effect=RuntimeError('Game running')))
    result=support.toggle_support(tmp_path/'level0',tmp_path/'GameAssembly.dll',[],True,lambda:running[0])
    assert result['partial'] and not result['localization_applied'] and result['enabled'] is None
    assert '汉化已关闭' in result['warning']


def test_close_failure_keeps_ui_process_and_lease_for_retry():
    import threading
    from ctypes import wintypes as W
    errors=Mock();messages=Mock()
    owner=NS(running=True,hooker=NS(h_process=123,detach=Mock(side_effect=OSError('failed'))),
        cheat_states={},exit_survey_gate=lambda:True,camp_rules_to_keep=lambda:(),
        log=Mock(),shutdown_standalone_runtime=Mock(),applied_monarch_speed=1.,applied_npc_speed=1.,
        overlay=NS(close=Mock()),root=NS(destroy=Mock()),_native_detached=threading.Event(),
        _workshop_executor=NS(shutdown=Mock()))
    method=extracted('on_close',dict(wintypes=W,ctypes=ctypes,kernel32=NS(GetExitCodeProcess=Mock(return_value=False)),
        record_diagnostic_event=Mock(),record_exception=errors,debug_logger=Mock(),messagebox=messages,winmm=None))
    assert method(owner) is False
    assert owner.running and not owner._native_detached.is_set()
    assert not owner.root.destroy.called and not owner.overlay.close.called
    assert not owner._workshop_executor.shutdown.called
    messages.showerror.assert_called_once()


def test_unconfirmed_stamina_cleanup_remains_visible_to_transition_guard():
    owner=NS(core=NS(Core_IsAttached=Mock(side_effect=(True,False)),Core_IsProcessAlive=lambda:False,Core_Detach=Mock()),
        _native_stamina_owned=True,set_cheat=Mock(return_value=False),audit_wallet=Mock(),
        clear_scene_caches=Mock())
    method=extracted('detach',dict(debug_logger=Mock(),record_lifecycle=Mock(),STAGE_GAME_DISCONNECTED='disconnected'))
    assert method(owner) is True
    assert owner._advanced_close_errors==['无限体力关闭尚未确认']
