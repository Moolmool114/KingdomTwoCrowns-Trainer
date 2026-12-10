"""Verify the explicit local enable flow and ordinary release boundaries."""
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import patch

from consent_records import ConsentStore
import developer_debug as debug
from exit_survey import ExitSurveyUI
from test_startup_agreement_r84 import main


def fake_owner(root,path):
    state={}
    def save(prefs):
        state.clear()
        state.update(prefs)
        return True
    return SimpleNamespace(root=root,_get_user_preferences_path=lambda:path,
                           _load_user_preferences=lambda:dict(state),_save_user_preferences=save)


def allow_fixture_pin(monkeypatch):
    pin='8430'
    monkeypatch.setenv(debug.LOCAL_PIN, pin)
    return pin


def test_four_digits_required_and_token_is_local(tmp_path,monkeypatch):
    pin=allow_fixture_pin(monkeypatch)
    owner=fake_owner(SimpleNamespace(_crownwatch_can_debug=True),tmp_path/'settings.json')
    for rejected in ('', '843', '84301', ' 8430 ', '８４３０', '1234'):
        assert not debug.enable(owner,rejected) and not owner._load_user_preferences()
    assert debug.enable(owner,pin) and owner.root._crownwatch_author_debug
    stored=owner._load_user_preferences()
    assert set(stored)=={debug.PROFILE_KEY}
    path=owner._get_user_preferences_path()
    assert debug.enabled(stored,path)
    assert not debug.enabled(stored,tmp_path/'other.json')
    assert not debug.enabled({debug.PROFILE_KEY:'无效'},path)
    assert not debug.enabled({debug.PROFILE_KEY:True},path)
    debug.disable(owner)
    assert not owner._load_user_preferences() and not owner.root._crownwatch_author_debug


def test_unverified_or_public_frozen_build_cannot_activate(tmp_path,monkeypatch):
    root=SimpleNamespace(_crownwatch_can_debug=False)
    pin=allow_fixture_pin(monkeypatch)
    owner=fake_owner(root,tmp_path/'settings.json')
    monkeypatch.setattr(debug.sys,'frozen',True,raising=False)
    monkeypatch.setattr(debug.sys,'_MEIPASS',str(tmp_path),raising=False)
    assert not debug.available(True)
    assert not debug.enable(owner,pin)
    marker=tmp_path/debug.BUILD_MARKER
    marker.parent.mkdir()
    marker.write_text('test fixture')
    assert debug.available(True) and not debug.available(False)


def test_launch_local_mode_with_no_agreement_or_survey_record(main,ui_root,tmp_path,monkeypatch):
    pin=allow_fixture_pin(monkeypatch)
    root=ui_root
    path=tmp_path/'prefs.json'
    owner=fake_owner(root,path)
    owner.root._crownwatch_can_debug=True
    assert debug.enable(owner,pin)
    store=ConsentStore(tmp_path/'consent')

    class FakeGUI:
        _agreement_store=store

        def __init__(self,window):
            assert window is root and root._crownwatch_author_debug
            self.root=window

        def _get_user_preferences_path(self):
            return path

        def _load_user_preferences(self):
            return owner._load_user_preferences()

        def show_anti_scalper_notice(self,**_):
            raise AssertionError('Explicitly unlocked test mode opened consent')

    try:
        with patch.object(main,'check_runtime_integrity',return_value=True) as check:
            with patch.object(debug,'available',return_value=True), patch.object(main,'queue_author_homepage') as homepage:
                app=main.launch_application(root,FakeGUI)
                assert app and not homepage.called
                assert ExitSurveyUI.exit_survey_gate(app)
        check.assert_called_once()
        assert set(owner._load_user_preferences())=={debug.PROFILE_KEY}
        assert not list((tmp_path/'consent').glob('AG-*.json'))
    finally:
        root.withdraw()
        for key in ('_crownwatch_author_debug','_crownwatch_can_debug',
                    '_crownwatch_launching','_crownwatch_home_pending',
                    '_crownwatch_agreement_checked','_crownwatch_preflight_integrity'):
            if hasattr(root,key):
                delattr(root,key)


def test_save_failure_cannot_turn_on_mode(tmp_path,monkeypatch):
    import pytest
    pin=allow_fixture_pin(monkeypatch)
    root=SimpleNamespace(_crownwatch_can_debug=True)
    owner=fake_owner(root,tmp_path/'settings.json')
    owner._save_user_preferences=lambda _:False
    with pytest.raises(OSError):
        debug.enable(owner,pin)
    assert not getattr(root,'_crownwatch_author_debug',False)


def test_first_launch_button_unlocks_without_confirming_the_agreement(main,ui_root,tmp_path,monkeypatch):
    root=ui_root
    owner=fake_owner(root,tmp_path/'prefs.json')
    pin=allow_fixture_pin(monkeypatch)
    store=ConsentStore(tmp_path/'consent')
    clicks=[]

    class FakeGUI(main.TrainerGUI):
        _agreement_store=store

        def __init__(self,window):
            assert window._crownwatch_author_debug

        def _get_user_preferences_path(self):
            return owner._get_user_preferences_path()

        def _load_user_preferences(self):
            return owner._load_user_preferences()

        def _save_user_preferences(self,prefs):
            return owner._save_user_preferences(prefs)

    def all_children(w):
        for child in w.winfo_children():
            yield child
            yield from all_children(child)

    def click():
        agreement=next(w for w in root.winfo_children() if hasattr(w,'_agreement_dialog'))
        try:
            button=next(w for w in all_children(agreement) if isinstance(w,tk.Button) and
                        w.cget('text')=='开发者调试模式')
            button.invoke()
            dialog=next(w for w in agreement.winfo_children() if hasattr(w,'_author_debug_submit'))
            entry=next(w for w in all_children(dialog) if isinstance(w,tk.Entry))
            entry.insert(0,'1111')
            dialog._author_debug_submit()
            clicks.append(dialog.winfo_exists() and not root._crownwatch_author_debug)
            entry.insert(0,pin)
            dialog._author_debug_submit()
        finally:
            if agreement.winfo_exists():
                agreement._agreement_dialog.close()

    try:
        root.after(60,click)
        with (patch.object(main,'check_runtime_integrity',return_value=True),
              patch.object(debug,'available',return_value=True),
              patch.object(root,'destroy') as destroy):
            assert main.launch_application(root,FakeGUI)
            assert not destroy.called
        assert clicks==[True]
        assert set(owner._load_user_preferences())=={debug.PROFILE_KEY}
    finally:
        root.withdraw()
        for key in ('_crownwatch_author_debug','_crownwatch_can_debug',
                    '_crownwatch_launching','_crownwatch_home_pending',
                    '_crownwatch_agreement_checked','_crownwatch_preflight_integrity'):
            if hasattr(root,key):
                delattr(root,key)
