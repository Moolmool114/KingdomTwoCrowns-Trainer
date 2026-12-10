import tkinter as tk
import pytest
import atexit
import logging
import os
from pathlib import Path
import shutil
import tempfile

from tools.build_environment import vcvars_path

# Keep old comparison scripts in the source tree for reference. These three
# collect against an earlier edition or external fixtures.
collect_ignore = [
    'test_legacy_backport_v263.py',
    'test_map_geometry_r35.py',
    'test_version_recovery.py',
]


# This runs before collection imports the application entry point. An explicitly
# supplied test log directory remains the caller's property and is never removed.
_owned_log_dir=None
if not os.environ.get('KINGDOM_LOG_DIR'):
    _owned_log_dir=Path(tempfile.mkdtemp(prefix='kingdom-tests-logs-'))
    os.environ['KINGDOM_LOG_DIR']=str(_owned_log_dir)
_active_test_log_dir=Path(os.environ['KINGDOM_LOG_DIR'])


def _cleanup_test_logs():
    root=os.path.normcase(os.path.abspath(_active_test_log_dir))
    for logger in (logging.getLogger(),*(value for value in logging.Logger.manager.loggerDict.values() if isinstance(value,logging.Logger))):
        for handler in list(logger.handlers):
            filename=getattr(handler,'baseFilename',None)
            if filename:
                try:inside=os.path.commonpath((root,os.path.normcase(os.path.abspath(filename))))==root
                except ValueError:inside=False
                if inside:logger.removeHandler(handler);handler.close()
    if _owned_log_dir is not None:shutil.rmtree(_owned_log_dir,ignore_errors=True)


@pytest.fixture(scope='session',autouse=True)
def isolated_application_logs():
    yield
    _cleanup_test_logs()


atexit.register(_cleanup_test_logs)


@pytest.fixture(scope='session')
def installed_game_image():
    directory = os.environ.get('CROWNWATCH_TEST_GAME')
    if not directory:
        pytest.skip('Set CROWNWATCH_TEST_GAME to the Steam game directory for this read-only test')
    game = Path(directory) / 'GameAssembly.dll'
    if not game.is_file():
        pytest.fail('CROWNWATCH_TEST_GAME does not contain GameAssembly.dll')
    return game


def compiler_setup():
    try:
        return vcvars_path()
    except (OSError, RuntimeError):
        pytest.skip('Requires Visual Studio Build Tools and an x64 C++ compiler')


@pytest.fixture(scope='session')
def ui_root():
    """One hidden Tcl/Tk interpreter for all GUI assertions in this process."""
    root=tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def isolated_gui_root():
    """Make a full application the only default root in its test interpreter."""
    previous = tk._default_root
    root = tk.Tk()
    tk._default_root = root
    root.withdraw()
    try:
        yield root
    finally:
        try:
            root.destroy()
        finally:
            tk._default_root = previous


@pytest.fixture
def production_hud(monkeypatch,tmp_path,isolated_gui_root):
    from test_split_hud import m
    from ui_language import set_language

    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path))
    monkeypatch.setattr(m,'_run_cloud_security_probe',lambda *_:None)
    monkeypatch.setattr(m.TrainerGUI,'_memory_connection_worker',lambda *_:None)
    monkeypatch.setattr(m.TrainerGUI,'radar_monitor_loop',lambda *_:None)
    monkeypatch.setattr(m.TrainerGUI,'hotkey_listener_loop',lambda *_:None)
    monkeypatch.setattr(m.TrainerGUI,'_check_first_launch_guide',lambda *_:None)
    root=isolated_gui_root
    root._crownwatch_agreement_checked=True
    app=m.TrainerGUI(root)
    ui=app._crownwatch_ui
    ui.switch_tab('overlays')
    try:
        yield app,ui
    finally:
        set_language(root,'zh')
        app.running=False
        ui.clear_search_marker()
        ui.idle_work.close()
        app.overlay.close()
        app.mouse_pointer.hide()
        app._workshop_executor.shutdown(wait=False,cancel_futures=True)
        app.shutdown_standalone_runtime()
        app.hooker.detach()


@pytest.fixture(autouse=True)
def fail_unhandled_tk_callbacks(request):
    """A GUI callback traceback must not be printed and silently pass a test."""
    name = next((name for name in ('isolated_gui_root', 'ui_root') if name in request.fixturenames), None)
    if name is None:
        yield
        return
    root=request.getfixturevalue(name)
    previous=root.report_callback_exception
    failures=[]
    root.report_callback_exception=lambda kind,value,tb:failures.append((kind,value,tb))
    try:
        yield
        if failures:pytest.fail('Unhandled Tk callback: '+repr(failures[0][1]))
    finally:root.report_callback_exception=previous
