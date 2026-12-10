"""Local records and real Tk input gating; no game, upload or external browser."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib,json,zipfile
import tkinter as tk
from unittest.mock import Mock
import pytest
import startup_agreement as agreement
from consent_records import ConsentStore,METHOD,digest,export_bundle


def presentation():return dict(end_reached=True,opened_at_utc='2026-10-29T10:00:00Z',elapsed_ms=2500)


def preferences(envelope):
    p=envelope['payload']
    return dict(agreement_version=p['agreement']['version'],agreement_accepted=True,agreement_method=METHOD,
        agreement_receipt_id=p['record_id'],agreement_sha256=p['agreement_sha256'],agreement_language=p['agreement']['language'],
        no_remind=True,release_guide_revision=agreement.GUIDE_REVISION)


def test_receipt_contains_exact_terms_and_confirmation_without_personal_identity(tmp_path):
    store=ConsentStore(tmp_path);doc=agreement.agreement_document('zh');entered=' '+agreement.PHRASES['zh']+' '
    record=store.record(doc,entered,dict(version='3.0.0 R85'),presentation())
    payload=record['payload'];assert payload['agreement']==doc
    assert payload['confirmation']['entered_text']==entered
    assert payload['agreement_sha256']==digest(doc) and record['payload_sha256']==digest(payload)
    assert store.load(payload['record_id'])==record
    assert payload['automatic_upload'] is False
    assert payload['time_source']=='local_system_clock_not_independent_timestamp'
    assert not {'ip','username','email','real_name','mac','hardware_id'} & set(payload)
    assert len(payload['installation_id'])==32 and agreement.AUTHOR_NAME in str(doc)


@pytest.mark.parametrize('entered,seen',[(agreement.PHRASES['zh'],False),('我同意',True),('',True)])
def test_incomplete_input_writes_nothing(tmp_path,entered,seen):
    with pytest.raises(ValueError):ConsentStore(tmp_path).record(agreement.agreement_document('zh'),entered,{},dict(end_reached=seen))
    assert not list(tmp_path.iterdir())


def test_tampering_and_invalid_filename_are_rejected(tmp_path):
    store=ConsentStore(tmp_path);doc=agreement.agreement_document('zh');record=store.record(doc,doc['confirmation_phrase'],{},presentation())
    path=tmp_path/(record['payload']['record_id']+'.json')
    changed=deepcopy(record);changed['payload']['confirmation']['entered_text']='not agreed';path.write_text(json.dumps(changed),encoding='utf8')
    with pytest.raises(ValueError):store.load(record['payload']['record_id'])
    assert store.current(preferences(record),doc) is None
    with pytest.raises(ValueError):store.load('../outside')


def test_missing_record_reprompts_and_export_keeps_original_text(tmp_path):
    store=ConsentStore(tmp_path/'receipts');doc=agreement.agreement_document('zh')
    envelope=store.record(doc,doc['confirmation_phrase'],{},presentation());prefs=preferences(envelope)
    assert not agreement.notice_required(prefs,store)
    target=tmp_path/'export.zip';export_bundle(target,doc,envelope)
    with zipfile.ZipFile(target) as z:
        assert set(z.namelist())=={'agreement.txt','agreement.json','consent.json'}
        assert json.loads(z.read('consent.json'))==envelope
        assert doc['confirmation_phrase'] in z.read('agreement.txt').decode('utf8')
        assert z.testzip() is None
    (store.directory/(envelope['payload']['record_id']+'.json')).unlink()
    assert agreement.notice_required(prefs,store)


def test_installation_identifier_is_consistent_across_concurrent_confirmation(tmp_path):
    doc=agreement.agreement_document('zh')
    def write(_):return ConsentStore(tmp_path).record(doc,doc['confirmation_phrase'],{},presentation())
    with ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(write,range(12)))
    assert len({r['payload']['installation_id'] for r in rows})==1
    assert len({r['payload']['record_id'] for r in rows})==12


def test_browser_uses_verified_author_space_and_fallback(monkeypatch):
    browser=Mock(return_value=True);fallback=Mock()
    monkeypatch.setattr(agreement.webbrowser,'open',browser);monkeypatch.setattr(agreement.os,'startfile',fallback)
    assert agreement.open_author_homepage()
    browser.assert_called_once_with('https://space.bilibili.com/310615592',new=2);fallback.assert_not_called()
    browser.return_value=False
    assert agreement.open_author_homepage();fallback.assert_called_once_with(agreement.AUTHOR_HOME)


def dialog(root,tmp_path,prefs=None,save_ok=True):
    state=dict(prefs or {});events=[]
    def save(value):
        if save_ok:state.update(value)
    d=agreement.AgreementDialog(root,state,save,lambda:dict(state),lambda *a:events.append(a),lambda:None,lambda:None,
        store=ConsentStore(tmp_path/'receipts'),software={'version':'3.0.0 R85'})
    d.show((800,600));root.update()
    return d,state,events


def test_text_match_and_end_of_document_are_both_required(ui_root,tmp_path):
    d,state,events=dialog(ui_root,tmp_path)
    try:
        assert d.entry.get()=='' and d.enter.cget('state')=='normal' and not d.read_end
        d.confirmation.set(agreement.PHRASES['zh']);assert not d.confirm()
        assert not state and not (tmp_path/'receipts').exists()
        d.layout._units(10000);ui_root.update();assert d.read_end
        d.confirmation.set('已阅读');assert not d.confirm()
        d.confirmation.set(agreement.PHRASES['zh']);assert d.enter.cget('state')=='normal'
        assert d.confirm() and events==[(True,True)]
        assert not agreement.agreement_required(state)
        assert d.store.current(state,d.document) is not None
    finally:
        if not d.closed:d.close()


def test_old_no_home_setting_does_not_suppress_first_homepage_and_failed_save_does_not_enter(ui_root,tmp_path):
    d,state,events=dialog(ui_root,tmp_path,{'no_open_home':True},save_ok=False)
    try:
        assert d.no_home.get() and d.no_remind.get()
        d.layout._units(10000);ui_root.update();d.confirmation.set(d.document['confirmation_phrase'])
        assert d.confirm() is False and not events and not d.accepted
        assert '未保存' in d.message.get() and d.status.winfo_manager()=='pack'
    finally:d.close()


def test_export_cancel_does_not_create_receipt_or_accept(ui_root,tmp_path,monkeypatch):
    d,state,events=dialog(ui_root,tmp_path)
    monkeypatch.setattr(agreement.filedialog,'asksaveasfilename',lambda **kw:'')
    try:
        d.export();assert not state and not events and not (tmp_path/'receipts').exists()
    finally:d.close()


def test_reconfirmation_preserves_post_r85_homepage_choice(ui_root,tmp_path):
    d,state,events=dialog(ui_root,tmp_path,{'author_home_policy_version':1,'no_open_home':True})
    try:
        assert d.required and not d.first_home and d.no_home.get()
        d.layout._units(10000);ui_root.update();d.confirmation.set(d.document['confirmation_phrase'])
        assert d.confirm() and events==[(True,False)]
    finally:
        if not d.closed:d.close()


def test_existing_consent_preference_write_failure_does_not_silently_close(ui_root,tmp_path):
    d,state,events=dialog(ui_root,tmp_path)
    d.layout._units(10000);ui_root.update();d.confirmation.set(d.document['confirmation_phrase']);assert d.confirm()
    old=dict(state);window=agreement.AgreementDialog(ui_root,state,lambda data:None,lambda:dict(old),lambda *a:None,
        lambda:None,lambda:None,manual=True,store=d.store)
    try:
        assert not window.required
        window.no_home.set(not old['no_open_home'])
        assert window.confirm() is False and not window.closed and '未保存' in window.message.get()
    finally:window.close()


def test_first_home_pending_survives_confirm_until_queued_callback(tmp_path):
    from importlib.machinery import SourceFileLoader
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import patch
    main=SourceFileLoader('home_pending_r85',str(Path(__file__).resolve().parents[1]/'KingdomTrainer.pyw')).load_module()
    state={'author_home_first_request_pending':True,'no_open_home':True};jobs=[];started=[]
    root=SimpleNamespace(after=lambda delay,work:jobs.append(work))
    owner=SimpleNamespace(_load_user_preferences=lambda:dict(state),_save_user_preferences=lambda value:state.update(value))
    class Thread:
        def __init__(self,**kwargs):self.target=kwargs['target']
        def start(self):started.append(self.target)
    with patch.object(main.threading,'Thread',Thread):
        main.queue_author_homepage(root,owner)
        assert state['author_home_first_request_pending'] is True and not started
        jobs.pop()()
    assert len(started)==1 and state['author_home_first_request_pending'] is False
    assert state['no_open_home'] is True


def test_successful_start_retries_pending_first_home_after_constructor_error(ui_root,tmp_path):
    from importlib.machinery import SourceFileLoader
    from pathlib import Path
    from unittest.mock import patch
    main=SourceFileLoader('home_resume_r85',str(Path(__file__).resolve().parents[1]/'KingdomTrainer.pyw')).load_module()
    doc=agreement.agreement_document();store=ConsentStore(tmp_path/'receipts')
    envelope=store.record(doc,doc['confirmation_phrase'],{},presentation())
    prefs=preferences(envelope);prefs.update(author_home_policy_version=1,author_home_first_request_pending=True,no_open_home=True)
    class Broken(main.TrainerGUI):
        _agreement_store=store
        def _load_user_preferences(self):return dict(prefs)
        def __init__(self,root):raise RuntimeError('isolated startup failure')
    class Ready(Broken):
        def __init__(self,root):pass
    with patch.object(main,'check_runtime_integrity',return_value=True),patch.object(main,'queue_author_homepage') as home:
        try:
            with pytest.raises(RuntimeError):main.launch_application(ui_root,Broken)
            home.assert_not_called()
            result=main.launch_application(ui_root,Ready)
            home.assert_called_once_with(ui_root,result)
        finally:
            ui_root.withdraw()
            for name in ('_crownwatch_agreement_checked','_crownwatch_preflight_integrity','_crownwatch_launching','_crownwatch_home_pending'):
                if hasattr(ui_root,name):delattr(ui_root,name)


def test_english_confirmation_is_localized_but_never_prefilled(ui_root,tmp_path):
    from ui_language import set_language
    set_language(ui_root,'en')
    d,state,events=dialog(ui_root,tmp_path)
    try:
        assert d.document['confirmation_phrase']==agreement.PHRASES['en'] and d.entry.get()==''
        d.layout._units(10000);ui_root.update();d.confirmation.set(agreement.PHRASES['zh'])
        assert not d.confirm()
        d.confirmation.set(agreement.PHRASES['en']);assert d.confirm()
        record=d.store.load(state['agreement_receipt_id'])
        assert record['payload']['agreement']['language']=='en'
    finally:
        if not d.closed:d.close()
        set_language(ui_root,'zh')


@pytest.mark.parametrize('scale',(1.,1.5,2.,2.5))
def test_english_small_screen_keeps_input_and_action_visible(ui_root,tmp_path,scale):
    from ui_language import set_language
    original=float(ui_root.tk.call('tk','scaling'));set_language(ui_root,'en')
    ui_root.tk.call('tk','scaling',scale*96/72)
    d,state,events=dialog(ui_root,tmp_path)
    try:
        assert d.layout.canvas.winfo_height()>=70
        for widget in (d.entry,d.enter):
            assert widget.winfo_ismapped()
            assert widget.winfo_rooty()+widget.winfo_height()<=d.top.winfo_rooty()+d.top.winfo_height()
            assert widget.winfo_rootx()+widget.winfo_width()<=d.top.winfo_rootx()+d.top.winfo_width()
        d.layout._units(10000);ui_root.update();assert d.read_end
    finally:
        d.close();set_language(ui_root,'zh');ui_root.tk.call('tk','scaling',original)
