"""Independent R86 safety checks: temporary files, fakes, and our own process only."""
import ast
import ctypes as C
from ctypes import wintypes as W
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
import user_preferences as preferences
from connection_guard import connection_locked
from win32_bindings import configure_win32

ROOT = Path(__file__).resolve().parents[1]


def test_concurrent_preferences_writers_all_commit_complete_json(tmp_path):
    target = tmp_path / 'prefs.json'
    preferences.save_preferences(target, {'writer': -1, 'payload': 'initial'})
    def writer(number):
        for revision in range(20):
            preferences.save_preferences(target, {'writer': number, 'revision': revision,
                                                  'payload': '中文设置' * 250})
        return 20
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(writer, n) for n in range(8)]
        assert sum(future.result(timeout=30) for future in futures) == 160
    assert json.loads(target.read_text(encoding='utf8'))['revision'] == 19
    assert not list(tmp_path.glob('.crownwatch-prefs-*.tmp'))


@pytest.mark.parametrize('failure', ['fsync', 'replace'])
def test_failed_atomic_preferences_preserve_old_file_and_clean_temp(tmp_path, monkeypatch, failure):
    target = tmp_path / 'prefs.json'
    original = b'{"original": true}\n'
    target.write_bytes(original)
    monkeypatch.setattr(preferences.os, failure, Mock(side_effect=OSError('injected failure')))
    with pytest.raises(OSError, match='injected failure'):
        preferences.save_preferences(target, {'new': 'setting'})
    assert target.read_bytes() == original
    assert list(tmp_path.iterdir()) == [target]


def test_preferences_size_limit_rejects_before_creating_directory(tmp_path):
    target = tmp_path / 'absent' / 'prefs.json'
    with pytest.raises(ValueError, match='preferences_size_limit'):
        preferences.save_preferences(target, {'payload': '中' * preferences.MAX_BYTES})
    assert not target.parent.exists()


def test_exact_preferences_limit_is_measured_in_encoded_bytes(tmp_path, monkeypatch):
    target = tmp_path / 'prefs.json'
    payload = {'value': '中文'}
    size = len(json.dumps(payload, ensure_ascii=False, indent=2).encode('utf8'))
    monkeypatch.setattr(preferences, 'MAX_BYTES', size)
    assert preferences.save_preferences(target, payload)
    old = target.read_bytes()
    monkeypatch.setattr(preferences, 'MAX_BYTES', size - 1)
    with pytest.raises(ValueError):
        preferences.save_preferences(target, payload)
    assert target.read_bytes() == old


def test_connection_lock_serializes_first_use_on_same_object():
    owner = NS(active=0, peak=0, count=0)
    @connection_locked
    def operation(self):
        self.active += 1
        self.peak = max(self.peak, self.active)
        time.sleep(.0001)
        self.count += 1
        self.active -= 1
    with ThreadPoolExecutor(max_workers=12) as executor:
        futures = [executor.submit(operation, owner) for _ in range(100)]
        for future in futures:
            future.result(timeout=5)
    assert (owner.peak, owner.count, owner.active) == (1, 100, 0)


def test_connection_lock_reentrant_and_exception_releases_to_another_thread():
    owner = NS()
    @connection_locked
    def inner(self):
        return 'nested'
    @connection_locked
    def outer(self):
        assert inner(self) == 'nested'
        raise ValueError('interrupted')
    with pytest.raises(ValueError, match='interrupted'):
        outer(owner)
    with ThreadPoolExecutor(max_workers=1) as executor:
        assert executor.submit(inner, owner).result(timeout=2) == 'nested'


def test_connection_lock_does_not_block_independent_owners():
    entered, release = threading.Event(), threading.Event()
    @connection_locked
    def operation(self, wait=False):
        if wait:
            entered.set()
            assert release.wait(3)
        return True
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(operation, NS(), True)
        try:
            assert entered.wait(2)
            assert executor.submit(operation, NS()).result(timeout=1)
        finally:
            release.set()
        assert first.result(timeout=2)


def fake_api():
    return NS(**{name: Mock() for name in (
        'VirtualAllocEx', 'VirtualFreeEx', 'OpenProcess', 'CloseHandle',
        'CreateToolhelp32Snapshot', 'Process32FirstW', 'Process32NextW',
        'GetExitCodeProcess', 'QueryFullProcessImageNameW', 'GetForegroundWindow',
        'FindWindowW', 'GetWindowThreadProcessId', 'IsIconic', 'IsWindowVisible',
        'GetAncestor', 'GetClientRect', 'ClientToScreen', 'GetCursorPos',
        'GetDoubleClickTime', 'GetAsyncKeyState', 'GetWindowTextW', 'EnumWindows',
        'GetWindowLongW', 'SetWindowLongW', 'SetWindowPos', 'RedrawWindow',
        'SendMessageW', 'AddFontResourceExW')})


def test_win64_prototypes_cover_handles_and_pointer_sized_message_fields():
    kernel, user, gdi = fake_api(), fake_api(), fake_api()
    configure_win32(kernel, user, gdi)
    assert C.sizeof(C.c_void_p) == 8
    for name in ['OpenProcess', 'CreateToolhelp32Snapshot']:
        assert getattr(kernel, name).restype is W.HANDLE
    for name in ['CloseHandle', 'GetExitCodeProcess', 'QueryFullProcessImageNameW',
                 'VirtualAllocEx', 'VirtualFreeEx', 'Process32FirstW', 'Process32NextW']:
        assert getattr(kernel, name).argtypes[0] is W.HANDLE
    for name in ['GetForegroundWindow', 'FindWindowW', 'GetAncestor']:
        assert getattr(user, name).restype is W.HWND
    for name in ['GetWindowThreadProcessId', 'IsIconic', 'IsWindowVisible',
                 'GetClientRect', 'ClientToScreen', 'GetWindowTextW', 'GetWindowLongW',
                 'SetWindowLongW', 'SetWindowPos', 'RedrawWindow', 'SendMessageW']:
        assert getattr(user, name).argtypes[0] is W.HWND
    assert user.SendMessageW.argtypes[2:] == [C.c_size_t, C.c_ssize_t]
    assert user.SendMessageW.restype is C.c_ssize_t
    assert user.EnumWindows.argtypes == [C.c_void_p, W.LPARAM]
    assert kernel.VirtualAllocEx.restype is C.c_void_p
    assert kernel.VirtualFreeEx.restype is W.BOOL
    assert not any(function.called for api in (kernel, user, gdi) for function in vars(api).values())


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows own-process API check')
def test_real_high_pseudo_handle_queries_only_our_process():
    # GetCurrentProcess is a real all-bits-set pseudo HANDLE, not an invented
    # numeric handle. Its value exercises the high 32 bits without opening games.
    kernel = C.WinDLL('kernel32', use_last_error=True)
    configure_win32(kernel, C.WinDLL('user32'), C.WinDLL('gdi32'))
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = W.HANDLE
    handle = kernel.GetCurrentProcess()
    assert handle > 0xffffffff
    exit_code = W.DWORD()
    assert kernel.GetExitCodeProcess(handle, C.byref(exit_code))
    assert exit_code.value == 259
    size = W.DWORD(32768)
    buffer = C.create_unicode_buffer(size.value)
    assert kernel.QueryFullProcessImageNameW(handle, 0, buffer, C.byref(size))
    assert Path(buffer.value).name.casefold() == Path(sys.executable).name.casefold()
    # Also verify an ordinary owned query-only handle is closed exactly once.
    opened = kernel.OpenProcess(0x1000, False, os.getpid())
    assert opened
    try:
        assert kernel.GetExitCodeProcess(opened, C.byref(exit_code))
        assert exit_code.value == 259
    finally:
        assert kernel.CloseHandle(opened)


def isolated_main_method(name, environment):
    # Compile one method body only: no module imports, widgets, game attach,
    # singleton startup, threads or decorators execute from the real GUI module.
    tree = ast.parse((ROOT / 'KingdomTrainer.pyw').read_text(encoding='utf8'))
    nodes = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(nodes) == 1
    method = copy.deepcopy(nodes[0])
    method.decorator_list = []
    module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
    scope = dict(environment)
    exec(compile(module, '<isolated-main-method>', 'exec'), scope)
    return scope[name]


@pytest.mark.parametrize('first_error', [False, True])
def test_hotkey_loop_recovers_error_and_does_not_trigger_background_shortcuts(first_error):
    after, errors = Mock(), Mock()
    app = NS(running=True, hooker=NS(h_process=1, pid=123), root=NS(after=after),
             overlay=NS(hud_enabled=True, minimap_enabled=True, is_visible=True))
    keys = {0x12, 0x31, 0x70, 0x7A}  # Alt+1, Alt+F1, F11 in another app.
    calls, sleeps = [], []
    def key_state(vk):
        calls.append(vk)
        if first_error and len(calls) == 1:
            raise OSError('one transient key query failure')
        return 0x8000 if vk in keys else 0
    def foreground(window, pointer):
        C.cast(pointer, C.POINTER(W.DWORD))[0] = 0x7fffffff
        return 1
    def tick(_):
        sleeps.append(1)
        if len(sleeps) == 2:
            app.running = False
    method = isolated_main_method('hotkey_listener_loop', {
        'CHEATS': [{'id': 'test', 'vk': 0x70, 'modifiers': ['alt']}],
        'SPEED_PRESETS': [1.0], 'wintypes': W, 'ctypes': C, 'os': os,
        'user32': NS(GetAsyncKeyState=key_state, GetForegroundWindow=lambda: 1,
                     GetWindowThreadProcessId=foreground),
        'time': NS(sleep=tick), 'record_exception': errors, 'debug_logger': Mock()})
    method(app)
    assert len(sleeps) == 2 and len(calls) > 10
    assert errors.call_count == int(first_error)
    if first_error:
        assert errors.call_args.args[-1] == 'HOTKEY_LOOP_FAILED'
    assert not after.called


@pytest.mark.parametrize('launch_result', [0, 5, 32])
def test_cancelled_elevation_keeps_current_app_running(launch_result):
    app = NS(running=True, on_close=Mock())
    shell = NS(ShellExecuteW=Mock(return_value=launch_result))
    messages = NS(showwarning=Mock(), showerror=Mock())
    method = isolated_main_method('restart_as_admin', {
        'sys': sys, 'os': os, 'subprocess': subprocess, 'wintypes': W,
        'ctypes': NS(windll=NS(shell32=shell), c_int=C.c_int, c_void_p=C.c_void_p),
        'messagebox': messages, 'debug_logger': Mock()})
    method(app)
    assert app.running and not getattr(app, '_restarting', False)
    assert not app.on_close.called
    assert messages.showwarning.called and not messages.showerror.called


def test_declined_close_after_elevation_resets_restart_flag():
    app = NS(running=True, on_close=Mock(return_value=False))
    method = isolated_main_method('restart_as_admin', {
        'sys': sys, 'os': os, 'subprocess': subprocess, 'wintypes': W,
        'ctypes': NS(windll=NS(shell32=NS(ShellExecuteW=Mock(return_value=33))),
                     c_int=C.c_int, c_void_p=C.c_void_p),
        'messagebox': NS(showwarning=Mock(), showerror=Mock()), 'debug_logger': Mock()})
    method(app)
    app.on_close.assert_called_once()
    assert app.running and app._restarting is False


@pytest.mark.parametrize('cleanup_failure', [False, True])
def test_normal_close_finishes_cleanup_even_after_one_stage_fails(cleanup_failure):
    errors = Mock()
    hooker = NS(h_process=0, detach=Mock())
    runtime_stop = Mock(side_effect=OSError('runtime cleanup failure') if cleanup_failure else None)
    app = NS(running=True, hooker=hooker, cheat_states={}, exit_survey_gate=lambda: True,
             camp_rules_to_keep=lambda: (), log=Mock(), shutdown_standalone_runtime=runtime_stop,
             overlay=NS(close=Mock()), root=NS(destroy=Mock()), _native_detached=threading.Event(),
             _workshop_executor=NS(shutdown=Mock()))
    close_globals={
        'wintypes': W, 'ctypes': C, 'kernel32': NS(GetExitCodeProcess=Mock()),
        'record_diagnostic_event': Mock(), 'record_exception': errors, 'debug_logger': Mock(),
        'winmm': NS(timeEndPeriod=Mock()), 'WorkshopUnavailable': RuntimeError}
    method=isolated_main_method('on_close',close_globals)
    finish=isolated_main_method('_finish_confirmed_close',close_globals)
    from campaign_tools_ui import CampaignToolsUI
    app._finish_confirmed_close=lambda:finish(app)
    app.finish_campaign_on_close=lambda callback:CampaignToolsUI.finish_campaign_on_close(app,callback)
    assert method(app) is True
    assert app.running is False and app._native_detached.is_set()
    app._workshop_executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
    hooker.detach.assert_called_once_with(keep_rules=(), diagnostic_reason='app_closing')
    app.overlay.close.assert_called_once()
    app.root.destroy.assert_called_once()
    assert errors.call_count == int(cleanup_failure)
    if cleanup_failure:
        assert errors.call_args.args[-1] == 'CLOSE_RUNTIME'


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows non-delete-sharing reader')
def test_preferences_blocked_by_open_reader_preserve_old_file(tmp_path):
    target = tmp_path / 'prefs.json'
    target.write_bytes(b'{"original": true}')
    with target.open('rb') as reader:
        with pytest.raises(PermissionError):
            preferences.save_preferences(target, {'new': 'setting'})
        assert reader.read() == b'{"original": true}'
    assert target.read_bytes() == b'{"original": true}'
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows occupied settings file')
def test_main_records_occupied_preferences_failure_and_returns_false(tmp_path):
    target = tmp_path / 'prefs.json'
    original = b'{"original": true}'
    target.write_bytes(original)
    logger = NS(exception=Mock())
    app = NS(_get_user_preferences_path=lambda: target)
    method = isolated_main_method('_save_user_preferences', {'debug_logger': logger})
    with target.open('rb') as reader:
        assert method(app, {'new': 'setting'}) is False
        assert reader.read() == original
    logger.exception.assert_called_once_with('[PREFERENCES_SAVE_FAILED]')
    assert target.read_bytes() == original
    assert list(tmp_path.iterdir()) == [target]
