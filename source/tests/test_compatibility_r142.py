"""Compatibility and feedback checks using isolated data and explicit failure cases."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

import compatibility_checks as checks
from feedback import FeedbackStore
from troubleshooting import build_report


@pytest.mark.parametrize('value, expected', [(True, 'on'), (False, 'off'), ('False', 'unknown'), (None, 'unknown')])
def test_defender_requires_a_read_boolean(monkeypatch, value, expected):
    output = json.dumps({'RealTimeProtectionEnabled': value, 'AntivirusEnabled': True}).encode()
    run = Mock(return_value=SimpleNamespace(stdout=output, returncode=0))
    monkeypatch.setattr(checks.subprocess, 'run', run)
    result = checks.defender()
    assert result['status'] == expected
    assert result['evidence'].get('real_time_enabled') is (value if type(value) is bool else None)
    assert run.call_args.kwargs['timeout'] == 10
    assert '-NonInteractive' in run.call_args.args[0]


def test_defender_timeout_is_distinct_from_disabled(monkeypatch):
    monkeypatch.setattr(checks.subprocess, 'run', Mock(side_effect=subprocess.TimeoutExpired('powershell', 10)))
    result = checks.defender()
    assert result['status'] == 'unknown' and result['reason'] == 'timeout'


def test_windows_reports_real_build_and_process_bits():
    import sys
    if sys.platform != 'win32':
        pytest.skip('Windows-specific')
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion') as version:
        build = int(winreg.QueryValueEx(version, 'CurrentBuildNumber')[0])
    result = checks.windows()
    assert result['evidence']['build'] == build
    assert isinstance(result['evidence']['process_bits'], int)
    assert str(build) in result['detail']


def test_summary_and_compatibility_agree_when_kernel_build_is_older(monkeypatch):
    import sys
    from diagnostic_report import system_description
    if sys.platform != 'win32':
        pytest.skip('Windows-specific')
    monkeypatch.setattr(sys,'getwindowsversion',lambda: SimpleNamespace(
        major=10,minor=0,build=19045,platform_version=(10,0,19041),product_type=1))
    monkeypatch.setattr(checks,'_registry_values',lambda *_: dict(CurrentBuildNumber='19045',
        CurrentMajorVersionNumber=10,CurrentMinorVersionNumber=0,DisplayVersion='22H2',UBR=6466,InstallationType='Client'))
    summary=system_description('Windows-10-10.0.19045-SP0')
    row=checks.windows()
    assert summary['build']==row['evidence']['build']==19045
    assert summary['kernel_build']==row['evidence']['kernel_build']==19041
    assert summary['release']==row['evidence']['release']=='22H2'
    assert summary['source']==row['source']=='windows_current_version'


def test_unsupported_windows_build_is_reported(monkeypatch):
    import sys
    if sys.platform != 'win32':
        pytest.skip('Windows-specific')
    monkeypatch.setattr(checks, '_registry_values', lambda *args: {'CurrentBuildNumber': '9600', 'CurrentVersion': '6.3'})
    monkeypatch.setattr(checks, '_windows_architecture', lambda: 'x64')
    result = checks.windows()
    assert result['status'] == 'fail' and result['evidence']['build'] == 9600


def test_missing_and_tampered_files_are_reported_without_loading_them(tmp_path, monkeypatch):
    installation = tmp_path / 'game'
    installation.mkdir()
    (installation / 'BuildInfo.txt').write_text('Version: 2.4.3\n', encoding='utf-8')
    missing, version = checks.game_files(installation, None, tmp_path / 'cache')
    assert missing[0]['status'] == 'fail' and missing[0]['evidence']['statuses']['GameAssembly.dll'] == 'absent'
    assert missing[1]['status'] == 'pending' and version['game_version'] == '2.4.3'
    result = checks.native_core(tmp_path / 'trainer_core.dll', False)
    assert result['status'] == 'fail' and result['reason'] == 'missing_files'
    (tmp_path / 'trainer_core.dll').write_bytes(b'invalid DLL fixture')
    (tmp_path / 'core_manifest.json').write_text('{"core_sha256": "current known hash"}', encoding='utf-8')
    assert checks.native_core(tmp_path / 'trainer_core.dll', False)['reason'] == 'invalid_file'
    with monkeypatch.context() as without_steam:
        without_steam.setattr(checks, '_steam_game_directory', lambda: None)
        unavailable, report = checks.game_files(tmp_path / 'not_installed', None, tmp_path / 'cache')
    assert report is None and all(row['status'] == 'unknown' for row in unavailable)


def test_directory_probe_writes_then_removes_its_own_file(tmp_path):
    assert checks.writable_directory('temp', '窗口临时目录', tmp_path)['status'] == 'pass'
    assert list(tmp_path.iterdir()) == []
    failed = checks.writable_directory('temp', '窗口临时目录', tmp_path / 'missing')
    assert failed['status'] == 'fail' and failed['reason'] == 'write_failed'


@pytest.mark.parametrize('pid, code, connected, elevated, status, reported_code', [
    (20, 5, False, False, 'fail', 5),
    (20, 5, False, True, 'fail', 5),
    (21, 5, False, False, 'info', None),
    (20, 50, False, False, 'info', 50),
    (20, 5, True, False, 'pass', None),
])
def test_access_failure_requires_evidence_for_the_current_process(monkeypatch, tmp_path, pid, code, connected, elevated, status, reported_code):
    monkeypatch.setattr(checks, 'game_files', lambda *args: checks.missing_game('game_installation', 'game_not_found'))
    monkeypatch.setattr(checks, 'defender', lambda: checks.row('defender', 'Defender', 'unknown', 'fixture'))
    monkeypatch.setattr(checks, 'privilege', lambda: checks.row('privilege', '运行权限', 'pass' if elevated else 'info',
                                                               'current_process_token', elevated=elevated))
    snapshot, _ = checks.collect(game_dir=None, pid=20, connected=connected, access_denied=False,
        find_process=None, core_path=tmp_path / 'trainer_core.dll', core_loaded=False, data_path=tmp_path,
        attach_failure={'pid': pid, 'core_status': f'Attached=0, LastMsg=OpenProcess failed, error={code}'})
    result = next(item for item in snapshot['checks'] if item['id'] == 'game_access')
    assert result['status'] == status
    assert result['evidence']['windows_error_code'] == reported_code
    assert result['evidence']['access_denied'] == (status == 'fail')
    report = build_report({'connected': connected}, {'compatibility': snapshot})
    connection = next(item for item in report['items'] if item['id'] == 'connection')
    if status == 'fail':
        assert connection['status'] == 'fail'
        assert connection['detail'] == checks.ACCESS_DENIED_MESSAGE
        assert connection['guide'] == 'compat-access' and checks.REOPEN_GAME in connection['advice']
        assert (checks.RESTART_ADMIN in connection['advice']) == (not elevated)
    else:
        assert checks.ACCESS_DENIED_MESSAGE not in connection['detail']


def test_detected_problem_gets_a_guide_in_the_report():
    lost = checks.row('windows', 'Windows 版本与架构', 'fail', 'windows_current_version', reason='different_system')
    disabled = checks.row('defender', 'Defender 实时保护', 'off', 'defender_get_mp_computer_status', '实时保护关闭')
    result = build_report({}, {'compatibility': {'captured_at': 'test', 'checks': [lost, disabled]}})
    rows = {row['id']: row for row in result['items']}
    assert rows['windows']['guide'] == 'compat-windows'
    assert '64 位' in rows['windows']['detail'] and rows['windows']['advice']
    assert rows['defender']['status'] == 'off' and '保护历史记录' in rows['defender']['advice']


@pytest.mark.parametrize('selected', [True, False])
def test_feedback_export_uses_the_same_current_probe_even_without_logs(tmp_path, selected):
    caught = checks.row('defender', 'Defender 实时保护', 'off', 'defender_get_mp_computer_status',
                        '实时保护关闭', real_time_enabled=False)
    version = checks.row('game_build', '游戏版本与构建', 'pass', 'steam_installation_files', '2.4.3', verified=True)
    snapshot = {'schema': 1, 'captured_at': 'current-test', 'checks': [caught, version]}
    probe = Mock(return_value=(snapshot, {'game_version': '2.4.3'}))
    report = FeedbackStore(tmp_path).prepare(kind='问题反馈', category='启动与游戏连接 / 软件无法启动',
        title='Synthetic', description='Example', context={'game_version': '2.4.2', '_compatibility_probe': probe},
        include_logs=False, include_fingerprint=selected, include_claim=True)
    with ZipFile(report['zip_path']) as archive:
        context = json.loads(archive.read('运行信息.json'))
        manifest = json.loads(archive.read('附件清单.json'))
        assert manifest['selection']['compatibility'] is selected
        assert ('兼容性检查.json' in archive.namelist()) is selected
        assert '_compatibility_probe' not in context and 'claim_code' not in report
        if selected:
            assert json.loads(archive.read('兼容性检查.json')) == snapshot
            assert '实时保护关闭' in archive.read('诊断摘要.md').decode()
            assert context['game_version'] == '2.4.3' and context['game_version_source'] == 'steam_installation_files'
            probe.assert_called_once_with()
        else:
            probe.assert_not_called()
