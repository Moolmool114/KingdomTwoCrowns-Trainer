"""Real source entry dependencies: do not replace the DLL chooser or inject re."""
import hashlib,importlib.machinery,json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]

def test_real_source_constructor_loads_matching_core_without_attaching(monkeypatch,tmp_path):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path))
    m=importlib.machinery.SourceFileLoader('source_startup_r76',str(ROOT/'KingdomTrainer.pyw')).load_module()
    assert not getattr(m.sys,'frozen',False)
    chosen=Path(m._find_trainer_core_dll())
    assert chosen.resolve()==(ROOT/f"scratch/session_r{m.BUILD_ID.rsplit('-r',1)[-1]}/native/trainer_core.dll").resolve()
    revision=int(m.BUILD_ID.rsplit('-r',1)[-1])
    manifest=(ROOT/f'scratch/session_r{revision}/native/core_manifest.json') if revision>=80 else ROOT/'scratch/session_r76/delivery_verified.json'
    expected=json.loads(manifest.read_text(encoding='utf-8'))['core_sha256']
    assert hashlib.sha256(chosen.read_bytes()).hexdigest()==expected
    hook=m.ProcessHooker()
    try:
        assert not hook.h_process and not hook.core.Core_IsAttached()
        assert callable(hook.core.Core_RunBuildingSwap)
        if revision>=80:
            assert callable(hook.core.Core_RunConvertedTowerSwap) and callable(hook.core.Core_BattleObserverConfigure)
    finally:hook.detach()

def test_complete_source_ui_uses_real_core_chooser(monkeypatch,tmp_path,ui_root):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path))
    monkeypatch.setattr('threading.Thread.start',lambda *a:None)
    monkeypatch.setattr('webbrowser.open',Mock(side_effect=AssertionError('No browser during startup test')))
    monkeypatch.setattr(ui_root,'after',Mock(return_value='no-startup-callback'))
    m=importlib.machinery.SourceFileLoader('source_ui_startup_r76',str(ROOT/'KingdomTrainer.pyw')).load_module()
    monkeypatch.setattr(m.ProcessHooker,'attach',Mock(side_effect=AssertionError('No game attachment during UI test')))
    app=m.TrainerGUI(ui_root)
    try:
        assert m.APP_DISPLAY_VERSION in ui_root.title()
        assert not app.hooker.h_process and not app.hooker.core.Core_IsAttached()
        assert 'fast_coins' in app.cheat_widgets
    finally:
        app.running=False;app.overlay.close();app.mouse_pointer.hide()
        app._workshop_executor.shutdown(wait=False,cancel_futures=True)
        app.shutdown_standalone_runtime();app.hooker.detach()
