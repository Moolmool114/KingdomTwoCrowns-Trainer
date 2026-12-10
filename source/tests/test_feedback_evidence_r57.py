"""Synthetic reports only. No fan attachments, game process, network or account data."""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import hashlib,json,logging,sys,threading,zipfile
import tkinter as tk
import pytest
import feedback
from feedback import FeedbackStore,FeedbackWindow,add_feedback_card,bounded_log,feedback_log_files,redact
from runtime_diagnostics import (RuntimeDiagnostics,cached_engine_report,cached_game_version,
    record_runtime_sample,record_exception,install_exception_logging)
from exit_survey import rating_prefill

def owner(clock=None):
    diary=RuntimeDiagnostics(clock=clock or (lambda:100.))
    wallet=dict(state='ready',wallets=[dict(player=1,wallet='0xSECRET_PTR',native='0xOTHER_PTR',capacity=2147483647,
        physical_display=False,auto_drop=False,currency={'Coins':40,'Gems':2})],money_cheats={'26':True})
    game=NS(h_process=1,_scene_generation=7,_process_generation=1,_hud_scan_ms=4.2,
        _wallet_audit=NS(last_valid=wallet,last_valid_at=99.,last_valid_utc='2026-01-01T00:00:00+00:00'),
        _runtime_diagnostics=diary,_npc_diagnostics={'registered':20,'displayed':12},
        fingerprint_collector=NS(last_report={'game_version':'2.4.3'}),fingerprint_report=None)
    for name in ('read_mem','read_ptr','is_gameplay_ready','get_core_status','get_managers_inst'):
        setattr(game,name,Mock(side_effect=AssertionError('new game call '+name)))
    app=NS(hooker=game,cheat_states={'wallet_capacity':True,'treasury_link':False},_hud_options={'hud':True,'rate':60},
           detected_game_version=None)
    return app,diary

def prepare(store,context=None,**kwargs):
    return store.prepare(kind='问题反馈',category='金币、宝石与国库 / 钱袋溢出与补给',title='财政官与扩容',
                         description=kwargs.pop('description','扩容后财政官没有吐币'),context=context or {},**kwargs)

def contents(report):
    with zipfile.ZipFile(report['zip_path']) as z:
        return json.loads(z.read('运行信息.json')),json.loads(z.read('附件清单.json'))

def test_last_connected_and_valid_play_survive_disconnect_and_cleanup_without_game_reads():
    app,diary=owner();diary.attached('Attached=1, Resolved=36/36','2.4.3',1)
    diary.feature(26,True,True,7)
    assert diary.sample(app,True,{'stats':{'bank_gold':90,'banker_held':5},'views':[{}]},100.)
    app.hooker.h_process=None;app.cheat_states={'wallet_capacity':False,'treasury_link':False}
    diary.feature(26,False,True,8);assert diary.sample(app,False,None,102.)
    value=diary.export(True)
    assert value['phase']=='disconnected' and value['last_connected']['game_version']=='2.4.3'
    assert value['last_gameplay']['features']['wallet_capacity'] is True
    assert value['last_gameplay']['wallet']['wallets'][0]['currency']['Coins']==40
    assert value['last_gameplay']['wallet']['age_s_at_capture']==1.
    assert 'sampled_monotonic' not in value['last_gameplay']['wallet']
    assert 'wallet' not in value['last_gameplay']['wallet']['wallets'][0]
    assert value['last_gameplay']['stats']['bank_gold']==90
    assert value['feature_history']['wallet_capacity']['last_on_at']
    assert value['feature_history']['wallet_capacity']['last_off_at']
    assert all(getattr(app.hooker,k).call_count==0 for k in ('read_mem','read_ptr','is_gameplay_ready','get_core_status'))

def test_hot_path_skips_cached_objects_until_existing_one_second_deadline():
    app,diary=owner();diary.sample(app,True,{},100.)
    app.cheat_states=Mock(side_effect=AssertionError('state copied too early'))
    for i in range(1000):assert diary.sample(app,True,{},100.1) is False

def test_events_and_exceptions_are_bounded_and_never_contain_locals():
    app,diary=owner();logger=Mock()
    for i in range(300):diary.feature(26,bool(i%2),True,1)
    assert len(diary.events)==96
    private_local='never_capture_this_local'
    try:raise ValueError('synthetic failure')
    except ValueError:
        for _ in range(50):diary.exception('TEST',sys.exc_info(),logger)
    value=diary.export(True)
    assert value['failure_counts']['TEST']==50 and logger.error.call_count==1 and len(value['failures'])==1
    assert private_local not in json.dumps(value)
    assert all('/' not in frame['file'] and '\\' not in frame['file'] for frame in value['failures'][0]['frames'])
    assert 'events' not in diary.export(False) and 'failures' not in diary.export(False)

def test_new_errors_after_rate_limit_report_suppressed_count_and_fresh_type():
    clock=[100.];app,diary=owner(lambda:clock[0]);logger=Mock()
    for i in range(3):
        try:raise RuntimeError('synthetic')
        except RuntimeError:diary.exception('SAMPLE',sys.exc_info(),logger)
    clock[0]=106.
    try:raise KeyError('later')
    except KeyError:diary.exception('SAMPLE',sys.exc_info(),logger)
    assert diary.export(True)['failures'][-1]['suppressed']==2 and logger.error.call_count==2

def test_diagnostic_collection_failure_does_not_interrupt_existing_sampler():
    app,diary=owner();diary.sample=Mock(side_effect=RuntimeError('diag only'))
    record_runtime_sample(app,True,{},100.)

def test_observed_state_unknown_and_requested_are_distinct_and_do_not_overwrite_each_other():
    _,diary=owner();diary.feature(26,True,False,1);diary.observe({'wallet_capacity':False},['infinite_stamina'])
    value=diary.export(True)
    assert value['feature_history']['wallet_capacity']['last_native_success'] is False
    assert value['feature_history']['wallet_capacity']['last_observed'] is False
    assert value['feature_history']['infinite_stamina']['last_observed'] is None

@pytest.mark.parametrize('mode,pending,status',[('external',None,'not_required'),('external','plugin','not_required'),('plugin',None,'not_required')])
def test_feedback_engine_context_never_installs_or_hashes_components(mode,pending,status):
    app,_=owner();app.engine_modes=NS(report=lambda:{'mode':mode,'pending':pending})
    app._installer=Mock(side_effect=AssertionError('unexpected installer'))
    app.engine_report=Mock(side_effect=AssertionError('synchronous full engine report'))
    app.bridge_client=NS(report=lambda:{'connected':False})
    value=cached_engine_report(app)
    assert value['unity_base_libraries']['status']==status and app._installer.call_count==0
    assert value['mode']=='external' and value['architecture']=='standalone'

@pytest.mark.parametrize('source',('ui','fingerprint','connection','missing'))
def test_game_version_can_be_reported_after_game_closed(source):
    app,diary=owner();app.hooker.h_process=None;app.hooker.fingerprint_collector.last_report=None
    if source=='ui':app.detected_game_version='2.4.3'
    if source=='fingerprint':app.hooker.fingerprint_report={'game_version':'2.4.3'}
    if source=='connection':diary.attached('good','2.4.3',1)
    version,origin=cached_game_version(app)
    assert version==('2.4.3' if source!='missing' else None)
    assert origin!='unavailable' if source!='missing' else origin=='unavailable'

def test_manifest_honestly_explains_rating_privacy_without_reading_logs_or_hashing_fingerprint(tmp_path,monkeypatch):
    app,diary=owner();diary.sample(app,True,{},100.)
    logs=Mock(side_effect=AssertionError('logs were declined'))
    monkeypatch.setattr(feedback,'file_fingerprints',Mock(side_effect=AssertionError('fingerprint declined')))
    report=prepare(FeedbackStore(tmp_path),dict(trainer_version='3.0.0',build='test-r57',_runtime_diagnostics=diary,
        _fingerprint_files=['GameAssembly.dll'],usage_rating={'stars':5,'opinion':''}),
        log_files=logs,include_logs=False,include_fingerprint=False)
    context,manifest=contents(report)
    assert manifest['selection']['logs'] is False and manifest['collection']['logs']=='not_selected'
    assert manifest['collection']['fingerprint']=='not_selected' and logs.call_count==0
    assert context['trainer_version']=='3.0.0 R57' and report['trainer_version']=='3.0.0 R57'
    assert context['usage_rating']['submitted_description']=='扩容后财政官没有吐币'
    assert context['usage_rating']['source']=='initial_rating_choice' and context['report_input']['source']=='submitted_feedback_form'
    assert not context['runtime_diagnostics']['details_included']
    assert context['runtime_diagnostics']['last_gameplay']['features']['wallet_capacity']

def test_manifest_integrity_matches_every_payload_and_missing_log_is_explicit(tmp_path):
    log=tmp_path/'session.log';log.write_text('begin\nlast\n',encoding='utf-8')
    report=prepare(FeedbackStore(tmp_path/'out'),log_files=[log,tmp_path/'missing.log'])
    _,manifest=contents(report)
    assert manifest['collection']['logs']=='included'
    assert [r['status'] for r in manifest['log_sources']]==['included','unreadable']
    with zipfile.ZipFile(report['zip_path']) as z:
        assert {r['name'] for r in manifest['entries']}==set(z.namelist())-{'附件清单.json'}
        for row in manifest['entries']:
            payload=z.read(row['name']);assert len(payload)==row['bytes'] and hashlib.sha256(payload).hexdigest()==row['sha256']

def test_log_bounds_preserve_startup_and_latest_events_without_reading_whole_file(tmp_path):
    log=tmp_path/'debug.log';log.write_bytes(b'[SESSION_BEGIN] build=R49\n'+b'x'*(2*1024*1024)+b'\nLATEST_FAILURE\n')
    data,info=bounded_log(log)
    assert data.startswith('[SESSION_BEGIN]') and data.endswith('LATEST_FAILURE\n')
    assert info['truncated'] and sum(end-start for start,end in info['segments'])==512*1024
    assert info['segments'][-1][1]==log.stat().st_size

def test_log_selection_prioritizes_own_current_rotation_and_retains_previous_session(tmp_path):
    current=tmp_path/'current.log';rot=tmp_path/'current.log.1';previous=tmp_path/'previous.log';debug=tmp_path/'debug.log'
    for p in (current,rot,previous):p.write_text('test')
    outside=tmp_path/'outside';outside.mkdir();debug=outside/'debug.log';debug.write_text('global')
    selected=feedback_log_files(current,debug)
    assert selected==(current,rot,previous,debug)

SYNTHETIC_STEAM_ID = '7656119' + '0' * 10


@pytest.mark.parametrize('text,private',[('C:\\Users\\Example\\log','Example'),
    ('Steam: Logged in as: TestAccountName','TestAccountName'),(f'SteamID: {SYNTHETIC_STEAM_ID}',SYNTHETIC_STEAM_ID),
    ('Authorization: Bearer SUPERSECRET123456','SUPERSECRET123456'),('"password": "SENSITIVE_VALUE"','SENSITIVE_VALUE'),
    ('api_key=HIDDEN_API_VALUE','HIDDEN_API_VALUE')])
def test_shared_logs_redact_account_and_credentials(text,private):
    assert private not in redact(text)

def test_exception_hooks_capture_gui_worker_and_main_without_stderr_and_restore_prior_hooks(ui_root,monkeypatch):
    app,diary=owner();logger=Mock();old=(sys.excepthook,threading.excepthook,ui_root.report_callback_exception)
    monkeypatch.setattr(sys,'stderr',None)
    restore=install_exception_logging(ui_root,app.hooker,logger)
    try:
        try:raise RuntimeError('callback failure')
        except RuntimeError:
            info=sys.exc_info();ui_root.report_callback_exception(*info);sys.excepthook(*info)
            threading.excepthook(NS(exc_type=info[0],exc_value=info[1],exc_traceback=info[2]))
        assert set(diary.failure_counts)=={'TK_CALLBACK_FAILED','UNCAUGHT_EXCEPTION','THREAD_EXCEPTION'}
        assert logger.error.call_count==3
    finally:restore()
    assert (sys.excepthook,threading.excepthook,ui_root.report_callback_exception)==old

def test_feedback_page_context_uses_cached_version_and_no_installer(ui_root,tmp_path):
    app,diary=owner();app.root=ui_root;app.feedback_store=FeedbackStore(tmp_path)
    app.game_folder=str(tmp_path);app.get_core_status=Mock();app.hooker.get_core_status=lambda:'Attached=0'
    app.engine_report=Mock(side_effect=AssertionError('old blocking context'))
    app.minimap_mode=NS(get=lambda:'像素全景');app.monarch_speed=NS(get=lambda:1.);app.npc_speed=NS(get=lambda:1.)
    frame=tk.Frame(ui_root)
    add_feedback_card(frame,app,'3.0.0','test-session',None,None,'synthetic-r57')
    window=app.open_feedback(rating_prefill(5,''));window.top.withdraw()
    try:
        value=window.context_factory()
        assert value['game_version']=='2.4.3' and value['engine']['unity_base_libraries']['status']=='not_required'
        assert not window.with_logs.get() and not window.with_fingerprint.get()
    finally:window.close();frame.destroy()


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


@pytest.mark.parametrize('stars',[1,2,3,4,5])
def test_successful_review_never_constructs_problem_categories_or_back_button(ui_root,tmp_path,stars):
    window=FeedbackWindow(ui_root,FeedbackStore(tmp_path),lambda:{},[],prefill=rating_prefill(stars,''))
    window.top.withdraw()
    try:
        widgets=list(descendants(window.top))
        labels=[widget.cget('text') for widget in widgets if 'text' in widget.keys()]
        assert window.rating_mode and not hasattr(window,'page1') and not hasattr(window,'page2')
        assert not any(isinstance(widget,tk.Radiobutton) for widget in widgets)
        assert not any(word in text for word in ('哪里有问题','描述问题','发生了什么','返回分类','更具体的情况') for text in labels)
        assert [button.cget('text') for button in window.actions]==['检查评价包','保存评价包','下一步：提交评价']
        assert window.description.get('1.0','end-1c')==''
        assert window.kind.get()=='使用评价' and window.group.get()+' / '+window.subtype.get()==feedback.RATING_CATEGORY
    finally:window.close()


@pytest.mark.parametrize('opinion',['','补充意见：运行顺利'])
def test_review_preparation_uses_current_optional_opinion_without_problem_fields(ui_root,tmp_path,monkeypatch,opinion):
    class InlineThread:
        def __init__(self,target,**kwargs):self.target=target
        def start(self):self.target()
    monkeypatch.setattr(feedback.threading,'Thread',InlineThread)
    monkeypatch.setattr(feedback,'check_anonymous',Mock(side_effect=AssertionError('preview must stay offline')))
    store=FeedbackStore(tmp_path)
    window=FeedbackWindow(ui_root,store,lambda:{'trainer_version':'3.0.0','build':'review-r57'},[],prefill=rating_prefill(5,'旧意见'))
    window.top.withdraw();window._post=Mock()
    try:
        window.description.delete('1.0','end');window.description.insert('1.0',opinion)
        window.prepare('preview')
        reports=store.history();assert len(reports)==1
        report=reports[0];context,manifest=contents(report)
        assert report['kind']=='使用评价' and report['category']==feedback.RATING_CATEGORY
        assert report['title']=='使用评价 · 5星' and '5/5' in report['description']
        assert context['usage_rating']['opinion']==opinion
        assert context['usage_rating']['source']=='review_form_at_prepare'
        assert '## 评价内容' in Path(report['folder'],'问题描述.md').read_text(encoding='utf-8')
        assert '旧意见' not in report['description']
        assert (opinion if opinion else '未填写') in report['description']
        assert not manifest['selection']['logs'] and not manifest['selection']['fingerprint']
        window._post.assert_called_once()
    finally:window.close()


def test_normal_problem_report_still_has_classification_and_description(ui_root,tmp_path):
    window=FeedbackWindow(ui_root,FeedbackStore(tmp_path),lambda:{},[]);window.top.withdraw()
    try:
        assert not window.rating_mode and hasattr(window,'page1')
        window.group.set('金币、宝石与国库');window.select_group();window.second_page()
        labels=[widget.cget('text') for widget in descendants(window.top) if 'text' in widget.keys()]
        assert '问题描述' in labels and '涉及功能' in labels and '返回分类' not in labels
        assert window.page1 is window.page2 and window.description.winfo_exists()
        assert window.kind.get()=='问题反馈' and window.with_logs.get() and window.with_fingerprint.get()
    finally:window.close()


@pytest.mark.parametrize('operation,status,expected',[('scene_check',-3,True),('process_restarted',-5,True),
    ('scene_check',-2,False),('managed_invoke',-3,False)])
def test_scene_cancellations_are_distinct_from_actual_execution_failures(caplog,operation,status,expected):
    from workshop_runtime import WorkshopRuntime
    runtime=WorkshopRuntime.__new__(WorkshopRuntime)
    runtime.game=NS(get_core_status=lambda:'synthetic core',_scene_generation=7)
    with caplog.at_level(logging.INFO,logger='KingdomTrainer'):runtime.record_failure(operation,status)
    event=runtime.game._execution_diagnostics[-1]
    assert event['expected_transition'] is expected
    assert event['classification']==('expected_cancellation' if expected else 'execution_failure')
    assert caplog.records[-1].levelno==(logging.INFO if expected else logging.WARNING)
    assert ('[EXECUTION_CANCELLED]' if expected else '[EXECUTION_FAILED]') in caplog.text
