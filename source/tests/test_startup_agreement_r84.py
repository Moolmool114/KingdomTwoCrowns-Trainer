"""Consent precedes application workers; isolated preferences and native Tk only."""
from copy import deepcopy
from pathlib import Path
import importlib.machinery
import tkinter as tk
from unittest.mock import patch
import pytest
from startup_agreement import (AgreementDialog, AGREEMENT_VERSION, SECTIONS,
    agreement_required, notice_required, signature_snapshot)
from dialog_layout import GUIDE_REVISION
from consent_records import ConsentStore,METHOD


@pytest.fixture(scope='module')
def main():
    return importlib.machinery.SourceFileLoader('agreement_r84_main',str(Path(__file__).resolve().parents[1]/'KingdomTrainer.pyw')).load_module()


def test_old_hide_choice_does_not_imply_agreement():
    old=dict(no_remind=True,release_guide_revision=GUIDE_REVISION)
    assert notice_required(old) and agreement_required(old)
    old.update(agreement_version=AGREEMENT_VERSION,agreement_accepted=True)
    assert notice_required(old)
    old.update(agreement_method=METHOD,agreement_receipt_id='AG-'+'a'*32,agreement_sha256='a'*64)
    assert not notice_required(old)
    old['agreement_version']='older'
    assert notice_required(old)


def test_signature_view_never_reverifies_or_reads_executable():
    with patch('startup_agreement.os.path.exists', return_value=False), patch('builtins.open', side_effect=AssertionError('no reads')):
        assert signature_snapshot(True,True,'C:/release/app.exe')['status']=='verified'
        assert signature_snapshot(False,True,'C:/release/app.exe')['status']=='failed'
        assert signature_snapshot(None,True,'C:/release/app.exe')['status']=='unknown'
        assert signature_snapshot(True,False)['status']=='development'
    with patch.dict('os.environ',{'KINGDOM_DEV_MODE':'1'}):
        assert signature_snapshot(True,True)['status']=='verified'


def test_user_supplied_terms_are_distinct_from_the_packaged_source_license():
    text=str(SECTIONS)
    for part in ('无偿制作并免费分享','个人使用许可','书面同意','重大过失','[联系方式]','本条不构成开发者对任何责任之承认'):
        assert part in text
    source=Path(__file__).resolve().parents[1]
    assert 'PolyForm Noncommercial License 1.0.0' in (source/'LICENSE').read_text(encoding='utf-8')
    assert '历史MIT' in (source/'LICENSE-SCOPE.md').read_text(encoding='utf-8')


@pytest.mark.parametrize('accept',(False,True))
def test_launcher_does_not_construct_app_before_explicit_consent(main,ui_root,tmp_path,accept):
    root=ui_root;root.withdraw();events=[]
    prefs={}
    class FakeGUI(main.TrainerGUI):
        _agreement_store=ConsentStore(tmp_path/'consent')
        def __init__(self,root):
            events.append('construct')
            assert root._crownwatch_agreement_checked
            assert root._crownwatch_preflight_integrity is True
        def _load_user_preferences(self):return deepcopy(prefs)
        def _save_user_preferences(self,value):prefs.update(value)
        def open_rights_protection_toolbox(self):events.append('rights')
    def choose():
        children=[w for w in root.winfo_children() if hasattr(w,'_agreement_dialog')]
        assert len(children)==1 and not events
        d=children[0]._agreement_dialog
        assert d.top.winfo_ismapped()
        d.enter.invoke()
        assert not events and not prefs
        d.no_home.set(True)
        if accept:
            d.layout._units(10000);root.update();d.confirmation.set(d.document['confirmation_phrase']);d.confirm()
        else:d.close()
    def acknowledge(_owner,load,save):
        from release_advisory import KEY, PENDING, READ
        assert not events and load()[KEY] == PENDING
        events.append('advisory')
        save(dict(load(), **{KEY: READ}))
        return True
    root.after(30,choose)
    try:
        with patch.object(main,'check_runtime_integrity',return_value=True) as check, patch.object(root,'destroy') as destroyed, patch.object(main,'queue_author_homepage') as home, patch('release_advisory.show', side_effect=acknowledge):
            result=main.launch_application(root,FakeGUI)
            assert destroyed.called is not accept
            assert home.called==accept
        check.assert_called_once_with()
        assert bool(result)==accept and events==(['advisory','construct'] if accept else [])
        assert prefs.get('agreement_accepted',False)==accept
    finally:
        root.withdraw()
        for name in ('_crownwatch_agreement_checked','_crownwatch_preflight_integrity','_crownwatch_launching','_crownwatch_home_pending'):
            if hasattr(root,name):delattr(root,name)


@pytest.mark.parametrize('scale',(1.,1.5,2.,2.5))
@pytest.mark.parametrize('screen',((800,600),(1280,720)))
def test_first_dialog_footer_stays_reachable_and_no_accept_on_close(ui_root,scale,screen):
    original=float(ui_root.tk.call('tk','scaling'));ui_root.tk.call('tk','scaling',scale*96/72)
    saved=[];done=[]
    dialog=AgreementDialog(ui_root,{},saved.append,lambda:{'other':42},lambda *v:done.append(v),lambda:None,lambda:None)
    try:
        dialog.show(screen)
        ui_root.update()
        assert dialog.layout.canvas.yview()[1]<1
        assert dialog.enter.cget('state')=='normal'
        assert not dialog.confirm()
        for panel in dialog.layout.footer.winfo_children():
            for button in panel.winfo_children():
                assert button.winfo_ismapped()
                assert button.winfo_rooty()+button.winfo_height() <= dialog.top.winfo_rooty()+dialog.top.winfo_height()
                assert button.winfo_rootx()+button.winfo_width() <= dialog.top.winfo_rootx()+dialog.top.winfo_width()
        dialog.close()
        assert not saved and done==[(False,True)]
    finally:
        if not dialog.closed:dialog.close()
        ui_root.tk.call('tk','scaling',original)


def test_accept_preserves_new_preferences_and_manual_close_does_not_revoke(ui_root,tmp_path):
    prefs={'theme':'keep','no_remind':True,'no_open_home':True};saved=[]
    state=dict(prefs,updated=5)
    def save(value):state.update(value);saved.append(value)
    store=ConsentStore(tmp_path/'consent')
    d=AgreementDialog(ui_root,prefs,save,lambda:dict(state),lambda *v:None,lambda:None,lambda:None,store=store)
    d.show();d.layout._units(10000);ui_root.update();d.no_home.set(True)
    d.confirmation.set(d.document['confirmation_phrase']);d.confirm()
    assert saved[0]['agreement_version']==AGREEMENT_VERSION and saved[0]['agreement_accepted'] is True
    assert saved[0]['theme']=='keep' and saved[0]['updated']==5 and saved[0]['no_open_home']
    second=AgreementDialog(ui_root,saved[0],saved.append,lambda:saved[0],lambda *v:None,lambda:None,lambda:None,manual=True,store=store)
    second.close()
    assert len(saved)==1
