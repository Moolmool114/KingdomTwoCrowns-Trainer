"""R87: real Tk consent switching, first-use layers and failing queue lifecycle."""
from concurrent.futures import Future
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import logging
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tkinter as tk
import pytest
from startup_agreement import AgreementDialog,PHRASES,agreement_document
from consent_records import ConsentStore
from workshop_ui import WorkshopUI,WORKSHOP_NOTICE_VERSION
from workshop_runtime import WorkshopUnavailable
from ui_language import set_language,current_language


@pytest.fixture
def dialog(ui_root,tmp_path):
    state={};saved=[];done=[]
    def save(data):state.clear();state.update(deepcopy(data));saved.append(deepcopy(data));return True
    set_language(ui_root,'zh')
    d=AgreementDialog(ui_root,{},save,lambda:deepcopy(state),lambda *args:done.append(args),
        lambda:None,lambda:None,store=ConsentStore(tmp_path/'agreements'))
    yield d,state,saved,done
    d.close();set_language(ui_root,'zh')


@pytest.mark.parametrize('scale,screen',((1.,(1280,900)),(1.5,(800,600)),(2.,(1280,720)),(2.5,(800,600))))
def test_language_selector_stays_visible_and_does_not_finish_consent(dialog,ui_root,scale,screen):
    d,state,saved,done=dialog
    old=float(ui_root.tk.call('tk','scaling'));ui_root.tk.call('tk','scaling',scale*96/72)
    try:
        d.show(screen);ui_root.update();top=d.top
        assert set(d.language_buttons)=={'zh','en'}
        for button in d.language_buttons.values():
            assert button.winfo_ismapped()
            assert top.winfo_rooty()<=button.winfo_rooty()<top.winfo_rooty()+top.winfo_height()
            assert button.winfo_rooty()+button.winfo_height()<=top.winfo_rooty()+top.winfo_height()
        d.layout._units(10000);ui_root.update()
        d.confirmation.set(PHRASES['zh']);assert d.enter.cget('state')=='normal'
        original_top=d.top
        d.language_buttons['en'].invoke();ui_root.update()
        assert current_language()==d.document['language']==d.language=='en'
        assert d.top is original_top and d.top.winfo_exists() and not done
        assert not d.accepted and not state.get('agreement_accepted')
        assert d.confirmation.get()=='' and not d.read_end
        d.enter.invoke()
        assert not done and not d.accepted and d._prompt_errors=={'read','phrase'}
        assert d.phrase_label.cget('text')==PHRASES['en']
        assert state['ui_language']=='en'
        assert d.language_buttons['zh'].tk.call(d.language_buttons['zh']._w,'cget','-text')=='中文'
        assert d.language_buttons['en'].tk.call(d.language_buttons['en']._w,'cget','-text')=='English'
        d.language_buttons['zh'].invoke();ui_root.update()
        assert d.phrase_label.cget('text')==PHRASES['zh'] and state['ui_language']=='zh'
        assert d.top is original_top and not done
    finally:ui_root.tk.call('tk','scaling',old)


def test_english_choice_saves_the_document_actually_confirmed(dialog,ui_root):
    d,state,saved,done=dialog
    d.show();d.change_language('en');ui_root.update()
    d.layout._units(10000);ui_root.update()
    d.confirmation.set(PHRASES['zh']);assert not d.confirm()
    d.confirmation.set(PHRASES['en']);assert d.confirm()
    assert state['agreement_accepted'] and state['agreement_language']==state['ui_language']=='en'
    receipt=d.store.load(state['agreement_receipt_id'])
    assert receipt['payload']['agreement']==agreement_document('en')
    assert receipt['payload']['confirmation']['entered_text']==PHRASES['en']
    assert done and done[0][0] is True


def queue_owner(ui_root):
    owner=WorkshopUI();owner.root=ui_root;owner.running=True;owner.current_tab=None
    owner._workshop_jobs=[];owner._workshop_polling=False
    owner._workshop_executor=NS(shutdown=Mock())
    return owner


@pytest.mark.parametrize('failure',(WorkshopUnavailable('地图正在切换，旧指令已取消'),RuntimeError('synthetic worker failure')))
def test_worker_failure_does_not_stop_next_job_or_transition_callback(ui_root,caplog,failure):
    from test_window_input_r126 import pump

    owner=queue_owner(ui_root);owner._memory_busy=True;owner._memory_sampling_paused=True
    bad=Future();bad.set_exception(failure);good=Future();good.set_result('done');seen=[]
    def transition(result):
        assert result is failure
        owner._memory_busy=False;owner._memory_sampling_paused=False;seen.append('released')
    owner._workshop_jobs=[(bad,transition),(good,lambda result:seen.append(result))]
    with caplog.at_level(logging.INFO,logger='KingdomTrainer'):
        owner.workshop_tick()
        assert pump(ui_root, lambda: not owner._workshop_jobs)
    assert seen==['released','done'] and not owner._workshop_jobs
    assert not owner._memory_busy and not owner._memory_sampling_paused
    assert owner._workshop_tick_after
    assert not any('WORKSHOP_TICK_FAILED' in row.message for row in caplog.records)
    ui_root.after_cancel(owner._workshop_tick_after)


def test_polling_failure_and_callback_failure_keep_the_existing_timer_alive(ui_root,caplog):
    owner=queue_owner(ui_root);events=[]
    future=Future();future.set_result(1)
    owner._workshop_jobs=[(future,Mock(side_effect=RuntimeError('callback failed')))]
    owner.poll_feature_status=Mock(side_effect=RuntimeError('poll failed'))
    owner.workshop_tick();first=owner._workshop_tick_after
    assert first
    assert 'WORKSHOP_CALLBACK_FAILED' in caplog.text and 'WORKSHOP_TICK_FAILED' in caplog.text
    owner.poll_feature_status=lambda:events.append('resumed')
    ui_root.after_cancel(first);owner.workshop_tick()
    assert events==['resumed'] and owner._workshop_tick_after
    ui_root.after_cancel(owner._workshop_tick_after)


def test_pause_keeps_draining_completed_jobs_and_shutdown_stops_timer(ui_root):
    owner=queue_owner(ui_root);owner._memory_workers_active=False
    future=Future();future.set_result(1);seen=[]
    owner._workshop_jobs=[(future,seen.append)];owner.workshop_tick()
    assert seen==[1] and owner._workshop_tick_after
    ui_root.after_cancel(owner._workshop_tick_after);owner.running=False;owner.workshop_tick()
    assert owner._workshop_tick_after is None
    owner._workshop_executor.shutdown.assert_called_once()


@pytest.mark.parametrize('old_version',(0,1,2))
def test_both_workshop_layers_are_restored_and_acknowledged_independently(ui_root,old_version):
    owner=WorkshopUI();owner.root=ui_root
    state=dict(workshop_notice_version=old_version,workshop_ack=True,workshop_risk_ack=True,unrelated='keep')
    owner._load_user_preferences=lambda:dict(state)
    def save(data):state.clear();state.update(data);return True
    owner._save_user_preferences=save
    outer=tk.Frame(ui_root);owner.devtool_sections={key:tk.Frame(outer) for key in ('unlocks','director','decay')}
    try:
        with patch.object(ui_root,'after'):owner.init_workshop_controls(outer)
        assert len(owner._workshop_masks['workshop_ack'])==1
        assert len(owner._workshop_masks['workshop_risk_ack'])==3
        owner.accept_workshop_mask('workshop_ack',True)
        assert owner._workshop_ack['workshop_ack'] and not owner._workshop_ack['workshop_risk_ack']
        assert state['workshop_notice_version']==WORKSHOP_NOTICE_VERSION
        assert not state['workshop_risk_ack'] and state['unrelated']=='keep'
        assert all(mask.winfo_exists() for mask in owner._workshop_masks['workshop_risk_ack'])
        owner.accept_workshop_mask('workshop_risk_ack',True)
        assert state['workshop_ack'] and state['workshop_risk_ack'] and not owner._workshop_masks
    finally:
        owner._workshop_executor.shutdown(wait=False,cancel_futures=True);outer.destroy()


def test_mask_does_not_disappear_when_persistence_fails(ui_root):
    owner=WorkshopUI();owner.root=ui_root
    owner._workshop_ack={};owner._workshop_masks={};owner._load_user_preferences=lambda:{}
    owner._save_user_preferences=lambda value:False
    outer=tk.Frame(ui_root);owner.add_workshop_mask(outer,'workshop_ack','使用前须知','测试正文')
    try:
        assert owner.accept_workshop_mask('workshop_ack',True) is False
        assert not owner._workshop_ack.get('workshop_ack')
        assert owner._workshop_masks['workshop_ack'][0].winfo_exists()
    finally:outer.destroy()


@pytest.mark.parametrize('level',(logging.INFO,logging.DEBUG))
def test_balance_changes_keep_the_hud_audit_alive_at_both_log_levels(monkeypatch,level):
    import wallet_audit as module
    now=[0.];coins=[10];records=[]
    logger=logging.Logger('r87-wallet-audit',level=level)
    class Collector(logging.Handler):
        def emit(self,record):records.append(record)
    logger.addHandler(Collector())
    def snapshot(*args):
        return dict(pid=1,state='ready',scene=[1,2],save_context=None,
            wallets=[dict(player=1,wallet='0x100',native='0x200',currency={'Coins':coins[0]})])
    monkeypatch.setattr(module,'read_snapshot',snapshot)
    audit=module.WalletAudit(NS(pid=1),logger,clock=lambda:now[0])
    for amount in range(10,30):
        now[0]+=1.;coins[0]=amount
        assert audit.sample()['wallets'][0]['currency']['Coins']==amount
    assert audit.last_valid['wallets'][0]['currency']['Coins']==29
    assert len(records)==(1 if level==logging.INFO else 20)
    assert audit.sample('manual',force=True)['state']=='ready'
    assert records[-1].levelno==logging.INFO


def test_all_runtime_modules_have_no_undefined_names():
    if importlib.util.find_spec('ruff') is None:pytest.skip('Developer lint tool not installed')
    root=Path(__file__).resolve().parents[1]
    candidates=(root/'SOURCE_MANIFEST.json',root/'source_packages/Crownwatch_v3.0.0_R86_Source_20261029/SOURCE_MANIFEST.json')
    manifest=next((path for path in candidates if path.is_file()),None)
    if manifest is None:pytest.skip('Source manifest not available')
    names=json.loads(manifest.read_text(encoding='utf8'))['owned_python_modules']
    paths=['KingdomTrainer.pyw',*(name+'.py' for name in names)]
    result=subprocess.run([sys.executable,'-m','ruff','check','--isolated','--no-cache','--select','F821',*paths],
        cwd=root,capture_output=True,encoding='utf-8',timeout=30)
    assert result.returncode==0,result.stdout+result.stderr
