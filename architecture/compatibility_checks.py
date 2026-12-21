"""On-demand, local compatibility evidence for the troubleshooting window and feedback."""
import ctypes
from concurrent.futures import Future
from datetime import datetime, timezone
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading

from game_fingerprint import CORE_FILES, FILES, FingerprintCollector, pe_info, process_directory


GUIDES = {
    'windows': 'compat-windows', 'privilege': 'compat-access', 'defender': 'compat-defender',
    'game_installation': 'compat-game', 'game_build': 'compat-game', 'game_access': 'compat-access',
    'native_core': 'compat-files', 'permissions': 'compat-folders', 'temp': 'compat-folders',
}
GAME_REQUIRED = (FILES[0], *CORE_FILES)
ERROR_ACCESS_DENIED = 5
ACCESS_DENIED_MESSAGE = 'Windows 拒绝访问游戏（错误 5）'
REOPEN_GAME = '保存并关闭游戏，再退出 Crownwatch。先从 Steam 打开游戏，再打开 Crownwatch。进岛后点「故障排查 → 重新检测」。'
RESTART_ADMIN = '如果仍然连不上，点「以管理员身份重启」，在 Windows 提示中确认，再重新检测。'
_file_scan_lock = threading.Lock()
_report_slots = threading.BoundedSemaphore(2)
REASONS = {
    'query_failed': '系统查询失败', 'timeout': '系统查询超时',
    'permission_denied': '当前权限无法读取', 'provider_unavailable': '系统检测接口不可用',
    'game_not_found': '未找到游戏安装位置', 'image_path_unavailable': '无法读取正在运行的游戏路径',
    'missing_files': '必需文件缺失或无法读取', 'unverified_build': '构建未匹配本版本适配规则',
    'no_version': '游戏版本文件未提供有效版本', 'invalid_file': '文件头或核心校验异常',
    'core_not_loaded': '核心组件未加载', 'game_not_connected': '尚未连接游戏',
    'not_started': '游戏当前未运行', 'disk_full': '磁盘可用空间不足',
    'write_failed': '目录写入测试失败', 'unknown_version': '未读到完整 Windows 版本',
    'different_system': '需要 64 位 Windows 10 或更新版本',
}
SOLUTIONS = {
    'windows': '在设置的「系统 → 系统信息」核对系统类型。请选择适用于 64 位 Windows 的完整软件包。',
    'privilege': '普通用户权限可以运行软件。游戏访问确实被拒绝时，先关闭游戏和软件，用同一权限重新打开。',
    'defender': '在 Windows 安全中心查看「病毒和威胁防护 → 保护历史记录」，按报错时间和文件名核对。',
    'game_installation': '在 Steam 库右键游戏，打开「属性 → 已安装文件」，先浏览安装位置，再验证游戏文件。',
    'game_build': '核对检测到的游戏版本和构建是否与私测包说明一致。版本相同但文件不匹配时，在 Steam 验证游戏文件。',
    'game_access': '从 Steam 正常启动游戏，进入地图后重新检测。',
    'native_core': '将完整私测包解压到新的普通文件夹，再运行里面的 KingdomTrainer.exe。',
    'permissions': '检查当前 Windows 账户能否在本地应用数据目录新建文件。确认有可用空间后重新检测。',
    'temp': '在资源管理器地址栏输入 %TEMP%，确认当前账户可以打开并写入这个目录，再重新检测。',
}


def row(key, title, status, source, detail=None, reason=None, **evidence):
    return dict(id=key, title=title, status=status, source=source, detail=detail,
                reason=reason, evidence=evidence, guide=GUIDES[key])


def open_process_error(status):
    match = re.search(r'\bOpenProcess failed, error=(\d{1,10})\b', status or '')
    return int(match[1]) if match else None


def missing_game(source, reason):
    return [row(key, title, 'unknown', source, reason=reason) for key, title in
            (('game_installation', '游戏必需文件'), ('game_build', '游戏版本与构建'))], None


def submit_report(work):
    """Return a Future to the existing UI polling loop without using the game action queue."""
    if not _report_slots.acquire(blocking=False):
        raise RuntimeError('diagnostic_workers_busy')
    future = Future()

    def run():
        try:
            if future.set_running_or_notify_cancel():
                future.set_result(work())
        except Exception as error:
            future.set_exception(error)
        finally:
            _report_slots.release()

    try:
        threading.Thread(target=run, name='CrownwatchManualDiagnostics', daemon=True).start()
    except Exception:
        _report_slots.release()
        raise
    return future


def _registry_values(hive, address, names, view=0):
    import winreg
    values = {}
    with winreg.OpenKey(hive, address, 0, winreg.KEY_READ | view) as handle:
        for name in names:
            try:
                values[name] = winreg.QueryValueEx(handle, name)[0]
            except FileNotFoundError:
                pass
    return values


def _windows_architecture():
    from ctypes import wintypes as W

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    try:
        current = kernel.GetCurrentProcess
        current.restype = W.HANDLE
        query = kernel.IsWow64Process2
        query.argtypes = [W.HANDLE, ctypes.POINTER(W.USHORT), ctypes.POINTER(W.USHORT)]
        query.restype = W.BOOL
        process, native = W.USHORT(), W.USHORT()
        if query(current(), ctypes.byref(process), ctypes.byref(native)):
            return {0x8664: 'x64', 0x14c: 'x86', 0xaa64: 'ARM64'}.get(native.value, hex(native.value))
    except (AttributeError, OSError):
        pass
    return {'amd64': 'x64', 'x86_64': 'x64', 'arm64': 'ARM64', 'x86': 'x86'}.get(platform.machine().lower())


def installed_windows_version():
    """Read the installed Windows release, which may be newer than its kernel file."""
    import winreg

    values = _registry_values(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion',
        ('CurrentBuildNumber', 'CurrentMajorVersionNumber', 'CurrentMinorVersionNumber',
         'CurrentVersion', 'DisplayVersion', 'UBR', 'InstallationType'), winreg.KEY_WOW64_64KEY)
    build = int(values['CurrentBuildNumber'])
    major = values.get('CurrentMajorVersionNumber')
    minor = values.get('CurrentMinorVersionNumber')
    if major is None or minor is None:
        major, minor = map(int, values['CurrentVersion'].split('.')[:2])
    major, minor = int(major), int(minor)
    if major <= 0 or minor < 0 or build <= 0:
        raise ValueError('invalid installed Windows version')
    release = values.get('DisplayVersion')
    if not isinstance(release, str) or not re.fullmatch(r'\d{2}H[12]', release):
        release = None
    revision = values.get('UBR') if type(values.get('UBR')) is int else None
    server = values.get('InstallationType') in ('Server', 'Server Core')
    return dict(major=major, minor=minor, build=build, revision=revision, release=release, server=server)


def windows():
    title, source = 'Windows 版本与架构', 'windows_current_version'
    if sys.platform != 'win32':
        return row('windows', title, 'fail', source, reason='different_system')
    from diagnostic_report import system_description

    architecture, bits = _windows_architecture(), ctypes.sizeof(ctypes.c_void_p) * 8
    system = system_description()
    build, major, minor = (system.get(key) for key in ('build', 'major', 'minor'))
    if not build or major is None or minor is None:
        return row('windows', title, 'unknown', source, reason='unknown_version',
                   architecture=architecture, process_bits=bits)
    if system['source'] != 'windows_current_version':
        source = 'windows_version_fallback'
    release, revision = system.get('release'), system.get('revision')
    server = system.get('product_type') in (2, 3)
    family = 'Windows Server' if server else 'Windows 11' if build >= 22000 else 'Windows 10' if major >= 10 else 'Windows'
    number = f'{major}.{minor}.{build}' + (f'.{revision}' if revision is not None else '')
    display = ' '.join(part for part in (family, release, number, architecture) if part)
    unsupported = major < 10 or architecture == 'x86' or bits != 64
    status = 'fail' if unsupported else 'info' if architecture != 'x64' or server else 'pass'
    return row('windows', title, status, source, display, 'different_system' if unsupported else None,
               major=major, minor=minor, build=build, revision=revision, release=release,
               architecture=architecture, process_bits=bits, kernel_build=system.get('kernel_build'))


def privilege():
    try:
        elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        elevated = None
    return row('privilege', '运行权限', 'pass' if elevated else 'info' if elevated is False else 'unknown',
               'current_process_token', '管理员权限' if elevated else '普通用户权限' if elevated is False else None,
               'query_failed' if elevated is None else None, elevated=elevated)


_DEFENDER_COMMAND = r"""
$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'
try {
  $s = Defender\Get-MpComputerStatus
  $s | Select-Object RealTimeProtectionEnabled,AntivirusEnabled,AMRunningMode | ConvertTo-Json -Compress
} catch {
  $reason = switch ($_.CategoryInfo.Category.ToString()) {
    'PermissionDenied' { 'permission_denied' }
    'SecurityError' { 'permission_denied' }
    'ObjectNotFound' { 'provider_unavailable' }
    default { 'query_failed' }
  }
  @{error=$reason} | ConvertTo-Json -Compress
}
"""


def defender():
    key, title, source = 'defender', 'Defender 实时保护', 'defender_get_mp_computer_status'
    powershell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    try:
        result = subprocess.run([str(powershell), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _DEFENDER_COMMAND],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=10, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        value = json.loads(result.stdout.decode('utf-8-sig').strip()) if result.returncode == 0 else {}
        if not isinstance(value, dict):
            value = {}
    except subprocess.TimeoutExpired:
        return row(key, title, 'unknown', source, reason='timeout')
    except FileNotFoundError:
        return row(key, title, 'unknown', source, reason='provider_unavailable')
    except PermissionError:
        return row(key, title, 'unknown', source, reason='permission_denied')
    except (OSError, ValueError):
        return row(key, title, 'unknown', source, reason='query_failed')
    enabled = value.get('RealTimeProtectionEnabled')
    if type(enabled) is not bool:
        error = value.get('error')
        return row(key, title, 'unknown', source, reason=error if isinstance(error, str) and error in REASONS else 'query_failed')
    av = value.get('AntivirusEnabled')
    mode = value.get('AMRunningMode')
    mode = mode if isinstance(mode, str) and re.fullmatch(r'[a-zA-Z0-9 ()-]{1,40}', mode) else None
    return row(key, title, 'on' if enabled else 'off', source, '实时保护开启' if enabled else '实时保护关闭',
               real_time_enabled=enabled, antivirus_enabled=av if type(av) is bool else None, running_mode=mode)


def _text_file(path, limit):
    try:
        with path.open('rb') as stream:
            return stream.read(limit).decode('utf-8-sig', errors='replace')
    except OSError:
        return ''


def _steam_game_directory():
    if sys.platform != 'win32':
        return None
    import winreg

    for hive, address, name, view in (
        (winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath', 0),
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Valve\Steam', 'InstallPath', winreg.KEY_WOW64_32KEY),
    ):
        try:
            steam = _registry_values(hive, address, (name,), view).get(name)
        except OSError:
            continue
        if not steam or not Path(steam).is_absolute():
            continue
        config = _text_file(Path(steam) / 'steamapps/libraryfolders.vdf', 256 * 1024)
        libraries = [steam, *re.findall(r'(?m)^\s*"path"\s*"([^"\r\n]+)"', config)[:48]]
        for library in dict.fromkeys(path.replace('\\\\', '\\') for path in libraries):
            if not Path(library).is_absolute():
                continue
            apps = Path(library) / 'steamapps'
            manifest = _text_file(apps / 'appmanifest_701160.acf', 32768)
            name_match = re.search(r'(?m)^\s*"installdir"\s*"([^"/\\:\r\n]+)"', manifest)
            if name_match and name_match[1] not in ('.', '..'):
                return apps / 'common' / name_match[1]
    return None


def resolve_game_installation(game_dir, pid):
    root, source, path_reason = None, 'game_installation', None
    if pid:
        try:
            root, source = process_directory(pid), 'running_game_files'
        except OSError as error:
            code = getattr(error, 'winerror', None) or error.errno
            path_reason = 'permission_denied' if code == 5 else 'image_path_unavailable'
    if root is None and game_dir and any((Path(game_dir) / name).is_file() for name in (FILES[0], FILES[1], FILES[3])):
        root, source = Path(game_dir), 'game_files_next_to_software'
    if root is None:
        root = _steam_game_directory()
        if root is not None:
            source = 'steam_installation_files'
    return root, source, path_reason


def game_files(game_dir, pid, cache_dir, profile=None):
    root, source, path_reason = resolve_game_installation(game_dir, pid)
    if root is None:
        return missing_game(source, path_reason or 'game_not_found')

    with _file_scan_lock:
        if profile is None:
            collector = FingerprintCollector(cache_dir)
        else:
            from game_adaptation import AdaptationHistory
            from official_rules import OfficialRules
            collector = FingerprintCollector(cache_dir, approval_directory=profile,
                inspection_rules=OfficialRules(profile), recovery_history=AdaptationHistory(profile))
        report = collector.collect(root)
    files = report['files']
    states = {name: files[name]['status'] for name in GAME_REQUIRED}
    bad_files = [name for name, state in states.items() if state != 'ok']
    invalid = [name for name in GAME_REQUIRED[:3] if states[name] == 'ok' and files[name].get('architecture') != 'x64']
    if states[FILES[4]] == 'ok' and report['metadata'].get('status') != 'valid_header':
        invalid.append(FILES[4])
    file_reason = 'missing_files' if bad_files else 'invalid_file' if invalid else None
    file_check = row('game_installation', '游戏必需文件', 'fail' if file_reason else 'pass', source,
                     '\n'.join((*bad_files, *invalid)) or '游戏主程序与必需文件可读取', file_reason,
                     statuses=states, invalid_files=invalid, process_path_status=path_reason)
    compatibility = report['compatibility']
    version = report['game_version']
    label = version
    if compatibility.get('base_recovery') and not label:
        from game_update_check import steam_build_id
        build_id = steam_build_id(root)
        label = f'Steam {build_id}' if build_id else compatibility['message']
    if label and compatibility.get('hud_only'):
        label += ' · 仅 HUD'
    elif label and compatibility.get('partial_write'):
        label += ' · HUD 与部分单人功能'
    build_check = row('game_build', '游戏版本与构建', 'pass' if compatibility['verified'] and label else 'pending',
                      source, label, 'no_version' if not label else 'unverified_build' if not compatibility['verified'] else None,
                      version=version, revision=report['build_info'].get('Revision'),
                      verified=compatibility['verified'], profile=compatibility['profile'], hashes_match=report['build_checks'])
    return [file_check, build_check], report


def native_core(path, loaded):
    key, title, source = 'native_core', '软件核心组件', 'crownwatch_core_manifest'
    path = Path(path)
    manifest = path.with_name('core_manifest.json')
    try:
        with manifest.open('rb') as stream:
            expected = json.loads(stream.read(32769))['core_sha256']
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    except FileNotFoundError as error:
        missing = Path(error.filename).name if error.filename else 'trainer_core.dll'
        return row(key, title, 'fail', source, missing, 'missing_files', loaded=loaded, file_status='missing')
    except (OSError, ValueError, KeyError, TypeError):
        return row(key, title, 'fail', source, reason='invalid_file', loaded=loaded, file_status='unreadable')
    architecture = pe_info(path).get('architecture')
    matches = digest == expected and architecture == 'x64'
    reason = 'invalid_file' if not matches else 'core_not_loaded' if loaded is False else None
    return row(key, title, 'fail' if reason else 'pass', source,
               '核心组件已加载且文件校验通过' if matches and loaded else '核心文件校验通过' if matches else None,
               reason, loaded=loaded, file_status='matched' if matches else 'mismatch', architecture=architecture)


def writable_directory(key, title, directory, *, create=False):
    free = None
    try:
        if create:
            Path(directory).mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(directory).free
        with tempfile.TemporaryFile(dir=directory) as stream:
            stream.write(b'Crownwatch'); stream.flush()
            os.fsync(stream.fileno())
        return row(key, title, 'pass', 'temporary_write_test', '写入测试通过', free_bytes=free)
    except (OSError, ValueError, TypeError) as error:
        code = getattr(error, 'winerror', None)
        reason = 'disk_full' if code in (39, 112) or free == 0 else 'write_failed'
        return row(key, title, 'fail', 'temporary_write_test', reason=reason,
                   free_bytes=free, error_code=code or getattr(error, 'errno', None))


def _temporary_directory():
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetTempPathW(len(buffer), buffer)
        if 0 < length < len(buffer):
            return Path(buffer.value)
    except (AttributeError, OSError):
        pass
    return Path(tempfile.gettempdir())


def collect(*, game_dir, pid, connected, access_denied, find_process, core_path, core_loaded, data_path, attach_failure=None):
    if not pid and callable(find_process):
        try:
            pid = find_process()
        except OSError:
            pass
    if data_path is None:
        from installation_profile import data_directory
        try:
            data_path = data_directory()
        except (OSError, ValueError):
            pass
    cache = Path(data_path) / 'compatibility' if data_path is not None else _temporary_directory() / 'Crownwatch-compatibility'
    try:
        game_rows, fingerprint = game_files(game_dir, pid, cache, data_path)
    except (OSError, ValueError):
        game_rows, fingerprint = missing_game('game_installation', 'query_failed')
    failure = attach_failure or {}
    error_code = open_process_error(failure.get('core_status')) if pid and failure.get('pid') == pid and not connected else None
    denied_at_attach = error_code == ERROR_ACCESS_DENIED
    path_denied = any(item['reason'] == 'permission_denied' or item['evidence'].get('process_path_status') == 'permission_denied'
                      for item in game_rows)
    access_denied = bool(access_denied or denied_at_attach or path_denied)
    access_status = 'pass' if connected else 'fail' if access_denied and pid else 'info'
    access_reason = 'permission_denied' if access_status == 'fail' else 'game_not_connected' if pid else 'not_started'
    privileges = privilege()
    elevated = privileges['evidence']['elevated']
    access = row('game_access', '游戏进程访问', access_status, 'current_game_connection',
                 '当前已连接游戏' if connected else ACCESS_DENIED_MESSAGE if denied_at_attach else None,
                 None if connected else access_reason, running=bool(pid), connected=connected,
                 access_denied=access_status == 'fail', windows_error_code=error_code, trainer_elevated=elevated)
    if access_status == 'fail':
        access['advice'] = REOPEN_GAME if elevated is True else '\n'.join((REOPEN_GAME, RESTART_ADMIN))
    checks = [windows(), privileges,
        native_core(core_path, core_loaded),
        writable_directory('permissions', '程序数据目录写入', data_path, create=True),
        writable_directory('temp', 'Windows 临时目录写入', _temporary_directory()),
        *game_rows,
        access,
        defender()]
    return dict(schema=1, captured_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), checks=checks), fingerprint


def prepare_probe(owner):
    """Snapshot plain values on the GUI thread. The returned callable runs in a worker."""
    game = getattr(owner, 'hooker', None)
    core = getattr(game, 'core', None)
    core_path = getattr(core, '_name', None) or Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'trainer_core.dll'
    data_path = getattr(getattr(owner, 'feedback_store', None), 'directory', None)
    attach_failure = None
    diary = getattr(game, '_runtime_diagnostics', None)
    if diary:
        with diary.lock:
            last_failure = diary.last_attach_failure or {}
            last_connection = diary.last_connected or {}
            generation = getattr(game, '_process_generation', 0)
            if (last_failure.get('process_generation') == generation and
                    last_failure.get('sequence', 0) > last_connection.get('sequence', 0)):
                attach_failure = dict(last_failure)
    return partial(collect, game_dir=getattr(owner, 'game_folder', None), pid=getattr(game, 'pid', None),
                   connected=bool(getattr(game, 'h_process', None)), access_denied=bool(getattr(game, 'access_denied', False)),
                   find_process=getattr(game, 'find_process', None), core_path=core_path, core_loaded=bool(getattr(core, '_handle', None)),
                   data_path=data_path, attach_failure=attach_failure)
