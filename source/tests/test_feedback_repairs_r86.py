"""Synthetic privacy, diary, and request-lease regressions; all writes use tmp_path."""
import json
import logging
import multiprocessing
import sys
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
import feedback
import feedback_form_ui as form
from building_demolition import record_demolition
from feedback import FeedbackStore, FeedbackWindow, redact
from request_guard import RequestGuard
from runtime_diagnostics import RuntimeDiagnostics


@pytest.mark.parametrize('depth', [1, 2, 4, 8])
def test_escaped_account_and_private_directories(depth):
    sep='\\'*depth
    path=sep.join(('C:', 'Users', 'SyntheticAccount', 'PrivateGame', 'trainer_core.dll'))
    result=redact('OSError: '+repr(path)+' error=5', (r'C:\Users\SyntheticAccount\PrivateGame',))
    assert 'SyntheticAccount' not in result and 'PrivateGame' not in result
    assert 'trainer_core.dll' in result and 'error=5' in result
    assert 'SyntheticAccount' not in redact(path)


@pytest.mark.parametrize('depth',[0,1,2,3])
def test_nested_json_credentials_are_hidden(depth):
    value=json.dumps({'password':'SyntheticCredential','authorization':'Bearer SyntheticToken123456','error':'technical-context'})
    for _ in range(depth):value=json.dumps(value)
    result=redact(value)
    assert 'SyntheticCredential' not in result and 'SyntheticToken123456' not in result
    assert 'technical-context' in result


def test_demolition_uses_real_diary_and_keeps_both_sinks_independent(caplog):
    diary=RuntimeDiagnostics()
    game=NS(_runtime_diagnostics=diary, _scene_generation=7)
    target=dict(kind='Wall', level=4, x=30.)
    with caplog.at_level(logging.INFO, logger='KingdomTrainer'):
        record_demolition(game, 'confirmed', target, effect_verified=True)
        assert diary.export(True)['events'][-1]['kind']=='building_demolition'
        assert diary.export(True)['events'][-1]['data']['kind']=='Wall'
        assert 'BUILDING_DEMOLITION' in caplog.text
        caplog.clear();game._runtime_diagnostics=NS(event=Mock(side_effect=RuntimeError('diary failed')))
        record_demolition(game, 'confirmed', target)
        assert 'BUILDING_DEMOLITION' in caplog.text


def test_demolition_logger_failure_does_not_hide_diary(monkeypatch):
    diary=RuntimeDiagnostics()
    monkeypatch.setattr('building_demolition.logging',NS(getLogger=lambda *args:NS(info=Mock(side_effect=OSError('log failed')))))
    record_demolition(NS(_runtime_diagnostics=diary),'dispatch',dict(kind='Tower',level=3,x=2.))
    assert diary.export(True)['events'][-1]['kind']=='building_demolition'


def test_event_reserved_fields_are_payload_without_overwriting_envelope():
    diary=RuntimeDiagnostics(clock=lambda:5.)
    row=diary.event('custom', kind='Wall', sequence=-1, time='untrusted', elapsed_s=999)
    assert (row['kind'],row['sequence'],row['elapsed_s'])==('custom',1,0.)
    assert row['time']!='untrusted'
    assert row['data']==dict(kind='Wall',sequence=-1,time='untrusted',elapsed_s=999)


def test_pending_suppressed_exception_counts_export_without_mutating():
    diary=RuntimeDiagnostics(clock=lambda:5.);logger=Mock()
    try:raise RuntimeError('synthetic')
    except RuntimeError:
        for _ in range(4):diary.exception('REPEAT',sys.exc_info(),logger)
    exported=diary.export(True)
    assert exported['error_suppressed']=={'REPEAT':3}
    exported['error_suppressed']['REPEAT']=90
    assert diary.export()['error_suppressed']=={'REPEAT':3}
    assert len(exported['failures'])==1


@pytest.fixture
def window(ui_root,tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path))
    value=FeedbackWindow(ui_root,FeedbackStore(tmp_path/'feedback'),lambda:{},[],
                         (r'C:\Users\SyntheticAccount\PrivateGame',))
    value.title.set('Synthetic');value.description.insert('1.0','Synthetic description')
    yield value
    if not value.closed:value.close()


def test_subtype_callback_reports_no_tk_exception(window,ui_root,monkeypatch):
    errors=[]
    monkeypatch.setattr(ui_root,'report_callback_exception',lambda *args:errors.append(args))
    # Toplevel uses the root's exception reporter.
    window.sub_choices.menu.invoke(1)
    assert window.subtype.get()==feedback.CATEGORIES[window.group.get()][1]
    assert not errors


def test_general_clipboard_redacts_paths_and_claims_but_explicit_claim_copy_works(window, monkeypatch):
    from test_feedback_ui_r82 import descendants
    import feedback
    monkeypatch.setattr(feedback, 'CLAIM_CODES_PAUSED', False)
    code='KTF-'+'-'.join(['ABCD']*9)
    window.copy(r'C:\Users\SyntheticAccount\PrivateGame\trainer_core.dll '+code+' password=synthetic-secret')
    copied=window.top.clipboard_get()
    assert all(s not in copied for s in ('SyntheticAccount','PrivateGame',code,'synthetic-secret'))
    assert 'trainer_core.dll' in copied
    report={'report_id':'test-report','claim_code':code}
    form.receipt(window,report)
    buttons=[c for c in descendants(window.receipt) if isinstance(c,window.tk.Button)]
    buttons[-1].invoke()
    assert window.top.clipboard_get()==code


def test_troubleshooting_clipboard_uses_owner_private_paths(monkeypatch):
    import troubleshooting_ui as ui
    report=r'OSError C:\Users\SyntheticAccount\PrivateGame\GameAssembly.dll password=synthetic-secret'
    monkeypatch.setattr(ui,'report_text',lambda value:report)
    top=Mock()
    window=NS(report={'synthetic':True},top=top,toast=Mock(),
              owner=NS(game_folder=r'C:\Users\SyntheticAccount\PrivateGame'))
    ui.TroubleshootingWindow.copy(window)
    copied=top.clipboard_append.call_args.args[0]
    assert all(s not in copied for s in ('SyntheticAccount','PrivateGame','synthetic-secret'))
    assert 'GameAssembly.dll' in copied and 'OSError' in copied


def test_context_and_cache_failure_release_only_own_lease(window,monkeypatch):
    window.context_factory=Mock(side_effect=RuntimeError('synthetic'))
    window.prepare('online')
    state=json.loads(window.guard.path.read_text())['feedback']
    assert state['busy_until']==0 and window.request_token is None
    # An offline operation cannot release a newer lease owned by another window.
    other=RequestGuard(window.guard.directory,clock=lambda:time.time()+70)
    token,_=other.begin('feedback','other')
    assert token
    window.prepare('preview')
    assert json.loads(window.guard.path.read_text())['feedback']['token']==token
    assert json.loads(window.guard.path.read_text())['feedback']['busy_until']>0
    other.finish('feedback',token)
    window.guard.clock=lambda:time.time()+140
    window.context_factory=lambda:{}
    monkeypatch.setattr(feedback,'context_cache_key',Mock(side_effect=RuntimeError('cache failed')))
    window.prepare('online')
    assert json.loads(window.guard.path.read_text())['feedback']['busy_until']==0
    assert not window.busy and window.request_token is None


def _hold_guard(directory, ready, release):
    with RequestGuard(directory).state():
        ready.set();release.wait(15)


def test_cross_process_lock_contention_is_friendly_and_fast(tmp_path):
    ctx=multiprocessing.get_context('spawn');ready=ctx.Event();release=ctx.Event()
    process=ctx.Process(target=_hold_guard,args=(str(tmp_path),ready,release));process.start()
    try:
        assert ready.wait(10)
        guard=RequestGuard(tmp_path);started=time.monotonic()
        token,message=guard.begin('feedback','synthetic')
        assert token is None and message
        assert time.monotonic()-started<1.
        assert guard.finish('feedback','not-owner') is False
    finally:
        release.set();process.join(10)
        if process.is_alive():process.terminate();process.join()
    assert process.exitcode==0
    token,message=RequestGuard(tmp_path).begin('feedback','synthetic')
    assert token and not message
    other=RequestGuard(tmp_path)
    assert other.begin('feedback','different')[0] is None
    other.finish('feedback','wrong-token')
    assert json.loads(other.path.read_text())['feedback']['busy_until']>0
    other.finish('feedback',token)
    assert other.begin('feedback','different')[0] is None  # cooldown persists
