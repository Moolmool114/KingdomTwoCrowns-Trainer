"""Standalone upgrade, legacy data isolation and exclusive native ownership."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import threading

import pytest

from standalone_runtime import StandaloneRuntime, NativeLease, memory_allowed
from feature_memory import FeatureMemory
from feature_memory_ui import FeatureMemoryUI
from runtime_diagnostics import cached_engine_report

ROOT = Path(__file__).resolve().parents[1]


def test_startup_ignores_old_plugin_selection_and_pending_restart(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    directory = tmp_path / 'KingdomTrainer'
    directory.mkdir()
    path = directory / 'engine_mode.json'
    original = b'{"schema":1,"mode":"plugin","pending":"external"}'
    path.write_bytes(original)
    owner = NS(hooker=NS())
    owner._claim_native = lambda pid: True
    with patch.object(Path, 'read_text', side_effect=AssertionError('Legacy mode must not be read')):
        StandaloneRuntime.init_standalone_runtime(owner)
        assert memory_allowed(owner) and owner.hooker.engine_allowed()
        assert owner.hooker.engine_claim(123)
        assert cached_engine_report(owner)['architecture'] == 'standalone'
    assert path.read_bytes() == original
    assert not hasattr(owner, 'bridge_client') and not hasattr(owner, '_engine_executor')
    StandaloneRuntime.shutdown_standalone_runtime(owner)
    assert not memory_allowed(owner) and owner.hooker.engine_allowed()


def test_stopping_workers_does_not_block_actual_stamina_cleanup():
    from test_split_hud import m
    from test_hud_state_r38 import game
    hooker, values, flags = game()
    hooker._native_stamina_owned = True
    runtime = StandaloneRuntime()
    runtime.hooker = hooker
    runtime.init_standalone_runtime()
    runtime.shutdown_standalone_runtime()
    assert not memory_allowed(runtime)
    assert not runtime._claim_native(2147483646)
    assert m.ProcessHooker.set_cheat(hooker, 1, False)
    assert values[2000] == b'\0' and not flags[1]
    assert hooker._native_stamina_owned is False


def test_native_lease_still_excludes_another_trainer_and_releases():
    first, second = NativeLease(), NativeLease()
    # A deliberately separate mutex id, never the real game's process id.
    pid = 2147483646
    assert first.acquire(pid) and first.acquire(pid)
    result = []
    def other_thread():
        try:
            result.append(second.acquire(pid))
        finally:
            second.release()
    thread = threading.Thread(target=other_thread)
    thread.start(); thread.join(2)
    assert not thread.is_alive() and result == [False]
    first.release()
    thread = threading.Thread(target=other_thread)
    thread.start(); thread.join(2)
    assert not thread.is_alive() and result == [False, True]


def test_monitor_releases_ownership_on_exception():
    owner = NS(process_monitor_loop=Mock(side_effect=RuntimeError('test failure')),
               _native_lease=NS(release=Mock()))
    with pytest.raises(RuntimeError, match='test failure'):
        StandaloneRuntime._memory_connection_worker(owner)
    owner._native_lease.release.assert_called_once_with()


def test_old_profiles_are_preserved_but_plugin_profiles_cannot_enter(tmp_path, ui_root):
    path = tmp_path / 'memory.json'
    store = FeatureMemory(path)
    store.data.update(enabled=True, mode='global')
    external = store.visit({'key':'same', 'label':'Standalone save'})
    old_plugin = store.visit({'key':'same', 'label':'Retired plugin save'}, 'plugin')
    store.remember(external, {'cheats':{'free_spend':True}})
    store.remember(old_plugin, {'cheats':{'plugin_stamina':True}}, 'plugin')
    store.flush()
    loaded = FeatureMemory(path)
    assert loaded.recall(external)['cheats'] == {'free_spend':True}
    owner = NS(_memory_busy=False)
    FeatureMemoryUI.memory_enter(owner, {'key':'same'}, 'plugin')
    assert not hasattr(owner, '_memory_current')
    import tkinter as tk
    frame = tk.Frame(ui_root)
    owner = NS(_memory_rows=frame, feature_memory=loaded, _memory_current_key=external)
    FeatureMemoryUI.refresh_memory_rows(owner)
    texts = [child.cget('text') for child in frame.winfo_children()]
    assert len(texts) == 1 and 'Standalone save' in texts[0]
    assert 'Retired' not in texts[0]
    frame.destroy()
    loaded.flush()
    assert json.loads(path.read_text(encoding='utf-8'))['profiles'][old_plugin]['snapshot']['cheats'] == {'plugin_stamina':True}


def test_active_application_has_no_plugin_page_installer_or_transport():
    tree = ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
    trainer = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'TrainerGUI')
    assert 'StandaloneRuntime' in [n.id for n in trainer.bases if isinstance(n, ast.Name)]
    names = {n.attr for n in ast.walk(trainer) if isinstance(n, ast.Attribute)}
    assert not names.intersection({'engine_modes','bridge_client','build_engine_selector',
        'build_plugin_page','toggle_plugin_stamina','close_plugin_first','_engine_executor'})
    spec = (ROOT/'KingdomTrainer.spec').read_text(encoding='utf-8')
    assert 'assets/bridge' not in spec and 'KingdomBridge' not in spec
    for name in ('engine_ui.py','engine_client.py','engine_modes.py','engine_install.py'):
        assert not (ROOT/name).exists()


def test_legacy_diagnostic_reader_still_understands_old_feedback():
    from diagnostic_report import feedback_summary
    result = feedback_summary({'connected':False,'engine':{'mode':'plugin','bridge':{'connected':True}}})
    assert result['scope'] == 'cached_evidence_interpretation_not_automatic_bug_verdict'
