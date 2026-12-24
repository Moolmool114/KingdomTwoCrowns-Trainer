"""Read-only, bounded game build diagnostics. No hardware identity or uploads."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
import ctypes
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import struct
import sys
import threading
import time
import pefile

from game_compatibility import (BASE_BINDINGS, CORE_GAME_FILES, HUD_ONLY_NOTICE, PARTIAL_WRITE_NOTICE,
                                bindings_for, find_binding_family)
from game_build_approval import BuildApprovals

FILES = ('KingdomTwoCrowns.exe', 'GameAssembly.dll', 'UnityPlayer.dll', 'BuildInfo.txt',
         'KingdomTwoCrowns_Data/il2cpp_data/Metadata/global-metadata.dat',
         'KingdomTwoCrowns_Data/Managed/Assembly-CSharp.dll', 'KingdomTwoCrowns_Data/level0',
         'steam_api64.dll', 'winhttp.dll', 'version.dll', 'dinput8.dll',
         'BepInEx/core/BepInEx.dll', 'BepInEx/core/BepInEx.Core.dll',
         'MelonLoader/net6/MelonLoader.dll', 'doorstop_config.ini')
CORE_FILES = CORE_GAME_FILES
SUPPORTED_GAME_RULES = 'game247'
STEAM_25_BATTLE_NOTE = 'Steam 2.5.5（27502081）/ 2.5.4（27444405）/ 2.5.3（27314101）和 2.5.2（27257709）开启「战斗简报记录」后采集逐事件数据。Steam 2.5.1 的逐事件栏显示为「—」。'
SUPPORTED_GAME_LABEL = 'Steam 2.5.5（27502081）/ 2.5.4（27444405）/ 2.5.3（27314101）/ 2.5.2（27257709）/ 2.5.1（27203942）/ 2.5.0（27149263）/ 2.4.8（27119675）/ 2.4.7（27089399）'
CORE_ENTRY_SLOTS = 36
# These IDs have empty patterns in both native tables and reserve old IDs.
RESERVED_CORE_ENTRIES = frozenset((13, 27, 28, 30))
HOOK_FEATURES = {0: ('君主免伤', (0, 1)), 1: ('无限体力', (2, 3)),
    2: ('免费消费与撒币', (4, 5, 6, 25)), 3: ('免费消费余额检查', (6, 25)),
    6: ('城墙防护', (9, 16)), 7: ('快速建造 / 一击砍树', (10, 11)),
    10: ('子民免伤', (21, 22, 23, 26)), 12: ('伙伴防盗', (19, 20, 33)),
    13: ('隐士防盗', (33,)), 18: ('狼崽防盗', (19, 20, 33)),
    20: ('坐骑技能冷却', (35,)), 21: ('沙漏充能', (34,)), 25: ('国库互通', (32,))}


def core_entry_counts(status):
    """Count active entries when the current core confirms all of its reserved IDs."""
    match = re.search(r'\bResolved=(\d+)/(\d+)\b', str(status))
    if not match:
        return None, None, 0
    resolved, total = map(int, match.groups())
    if 0 <= resolved <= total and total == CORE_ENTRY_SLOTS:
        unresolved = re.search(r'\bUnresolved=\[([\d\s]*)\]', str(status))
        missing = {int(value) for value in unresolved[1].split()} if unresolved else set()
        if (len(missing) == total - resolved and all(0 <= slot < total for slot in missing)
                and RESERVED_CORE_ENTRIES <= missing):
            return resolved, total - len(RESERVED_CORE_ENTRIES), len(RESERVED_CORE_ENTRIES)
    return resolved, total, 0


def process_directory(pid):
    """Query image path with minimum rights; never attach or write."""
    from ctypes import wintypes
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    api.OpenProcess.restype = wintypes.HANDLE
    api.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = api.OpenProcess(0x1000, False, pid)
    if not handle:
        raise OSError(ctypes.get_last_error(), '无法查询游戏进程路径')
    try:
        buf = ctypes.create_unicode_buffer(32768); size = wintypes.DWORD(len(buf))
        if not api.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            raise OSError(ctypes.get_last_error(), '无法查询游戏进程路径')
        return Path(buf.value).parent
    finally:
        api.CloseHandle(handle)


def installation_key(root):
    """Identify the selected folder in receipts without saving its path."""
    normalized = os.path.normcase(os.path.abspath(os.fspath(root))).casefold()
    return hashlib.sha256(normalized.encode()).hexdigest()


def pe_info(path):
    try:
        with path.open('rb') as handle:
            header = handle.read(64)
            if len(header) != 64 or header[:2] != b'MZ': return {}
            offset = struct.unpack_from('<I', header, 60)[0]
            if offset > 16 * 1024 * 1024: return {}
            handle.seek(offset); header = handle.read(84)
            if len(header) != 84 or header[:4] != b'PE\0\0': return {}
            machine = struct.unpack_from('<H', header, 4)[0]
            return {'architecture': {0x8664: 'x64', 0x14c: 'x86', 0xaa64: 'arm64'}.get(machine, hex(machine)),
                    'image_size': struct.unpack_from('<I', header, 80)[0]}
    except OSError: return {}


def file_version(path):
    if os.name != 'nt': return None
    try:
        from ctypes import wintypes
        api = ctypes.WinDLL('version', use_last_error=True)
        api.GetFileVersionInfoSizeW.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD))
        api.GetFileVersionInfoW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
        api.VerQueryValueW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT))
        size = api.GetFileVersionInfoSizeW(str(path), None)
        if not 0 < size <= 1024 * 1024: return None
        buf = ctypes.create_string_buffer(size)
        if not api.GetFileVersionInfoW(str(path), 0, size, buf): return None
        ptr = ctypes.c_void_p(); length = wintypes.UINT()
        if not api.VerQueryValueW(buf, '\\', ctypes.byref(ptr), ctypes.byref(length)) or length.value < 52: return None
        data = ctypes.string_at(ptr, 52)
        if struct.unpack_from('<I', data)[0] != 0xFEEF04BD: return None
        ms, ls = struct.unpack_from('<II', data, 8)
        return '.'.join(map(str, (ms >> 16, ms & 65535, ls >> 16, ls & 65535)))
    except (OSError, ValueError): return None


class FingerprintCollector:
    def __init__(self, directory, profiles_path=None, *, approval_directory=None, inspection_rules=None, recovery_history=None):
        self.directory = Path(directory) / 'fingerprints'
        self.approvals = BuildApprovals(directory if approval_directory is None else approval_directory)
        self.inspection_rules = inspection_rules
        self.recovery_history = recovery_history
        self._recovery_check = None
        try: self.directory.mkdir(parents=True, exist_ok=True)
        except OSError: pass  # A read-only cache must not prevent starting the UI.
        self.profiles_path = Path(profiles_path) if profiles_path else Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets/game_build_profiles.json'
        self.lock = threading.RLock()
        self.last_report = None
        self._family_check = None

    def collect(self, root, force=False):
        with self.lock:
            root = Path(root).resolve()
            identity = installation_key(root)
            cache_path = self.directory / (identity + '.json')
            try: cached = json.loads(cache_path.read_text(encoding='utf-8'))
            except (OSError, ValueError): cached = {}
            items = {}; cache_items = {}
            for relative in FILES:
                path = root / relative
                try:
                    stat = path.stat(); stamp = [stat.st_size, stat.st_mtime_ns]
                    old = cached.get('files', {}).get(relative, {})
                    if not force and old.get('stamp') == stamp and old.get('result', {}).get('status') == 'ok':
                        value = old['result']
                    else:
                        digest = hashlib.sha256()
                        with path.open('rb') as handle:
                            for block in iter(lambda: handle.read(1024 * 1024), b''): digest.update(block)
                        after = path.stat()
                        if stamp != [after.st_size, after.st_mtime_ns]:
                            value = {'status': 'changed_during_read'}
                        else:
                            value = {'status': 'ok', 'size': stat.st_size, 'sha256': digest.hexdigest()}
                            if path.suffix.lower() in ('.exe', '.dll'):
                                value.update(pe_info(path)); value['file_version'] = file_version(path)
                    cache_items[relative] = {'stamp': stamp, 'result': value}
                except FileNotFoundError: value = {'status': 'absent'}
                except OSError as error: value = {'status': 'unreadable', 'error_code': error.winerror if hasattr(error, 'winerror') else error.errno}
                items[relative] = value
            version = None; build_info = {}
            try:
                with (root / 'BuildInfo.txt').open('rb') as handle: build = handle.read(16384).decode('utf-8', errors='replace')
                match = re.search(r'^Version:\s*([0-9][0-9A-Za-z.+_-]{0,63})\s*$', build, re.M)
                if match: version = match[1]
                for key in ('Revision', 'Build Target', 'Development Build', 'Debug Tools Enabled'):
                    value = re.search(r'^' + re.escape(key) + r':\s*([0-9A-Za-z._-]{1,64})\s*$', build, re.M)
                    if value: build_info[key] = value[1]
            except OSError: pass
            metadata = {'status': 'absent'}
            try:
                with (root / FILES[4]).open('rb') as handle: data = handle.read(8)
                magic, layout = struct.unpack('<II', data)
                metadata = {'status': 'valid_header' if magic == 0xFAB11BAF else 'invalid_header', 'format_version': layout}
            except (OSError, struct.error): pass
            il2cpp = items[FILES[1]]['status'] == 'ok' and metadata['status'] == 'valid_header'
            mono = items[FILES[5]]['status'] == 'ok'
            runtime = 'IL2CPP + Mono files' if il2cpp and mono else ('IL2CPP' if il2cpp else ('Mono' if mono else 'unknown'))
            try: profiles = json.loads(self.profiles_path.read_text(encoding='utf-8'))['profiles']
            except (OSError, ValueError, KeyError): profiles = []
            matched = next((profile for profile in profiles if il2cpp and items[FILES[1]].get('architecture') == 'x64'
                and all(items.get(name, {}).get('status') == 'ok' and items[name].get('sha256') == digest
                        for name, digest in profile.get('sha256', {}).items())
                and set(profile.get('sha256', {})) == set(CORE_FILES)), None)
            if matched:
                # BuildInfo.txt can be absent or left over from the preceding installation.
                version = matched.get('version') or version
                if matched.get('revision'):
                    build_info['Revision'] = matched['revision']
            verified = matched if matched and matched.get('current_rules') is True else None
            family = BASE_BINDINGS.id if verified else None
            selected = None
            if not matched and il2cpp and items[FILES[1]].get('architecture') == 'x64':
                try:
                    key = root, tuple(items[name].get('sha256') for name in CORE_FILES)
                    if not force and self._family_check and self._family_check[0] == key:
                        selected = self._family_check[1]
                    else:
                        selected = find_binding_family(root / FILES[1], items[FILES[2]].get('sha256'),
                                                       items[FILES[4]].get('sha256'),
                                                       assembly_digest=items[FILES[1]].get('sha256'))
                        for name in CORE_FILES:
                            stat = (root / name).stat()
                            if cache_items.get(name, {}).get('stamp') != [stat.st_size, stat.st_mtime_ns]:
                                raise OSError('Game files changed during compatibility check')
                        self._family_check = key, selected
                    if selected is None:
                        selected = self.approvals.match(root / FILES[1], {name: items[name].get('sha256') for name in CORE_FILES})
                        if selected:
                            for name in CORE_FILES:
                                info = (root / name).stat()
                                if cache_items[name]['stamp'] != [info.st_size, info.st_mtime_ns]:
                                    raise OSError('Game files changed during compatibility check')
                except (OSError, ValueError, KeyError, pefile.PEFormatError):
                    selected = None
                if selected:
                    matched = verified = selected
                    family = selected['id']
                    version = selected['version']
            binding = bindings_for(family) if family else None
            hud_only = bool(binding and binding.hud_only)
            partial_write = bool(binding and binding.write and not binding.classic_writes)
            pending = pending_build(root, matched, verified,
                                    il2cpp and items[FILES[1]].get('architecture')=='x64' and
                                    all(items[name].get('status')=='ok' for name in CORE_FILES))
            if hud_only:
                message = HUD_ONLY_NOTICE
            elif partial_write:
                message = PARTIAL_WRITE_NOTICE
            elif selected and selected.get('approval'):
                message = '作者提供的规则能用。进入地图后软件会自动连接。'
            elif selected:
                message = '本地兼容规则已匹配。进入地图后软件会自动连接。'
            elif verified:
                message='游戏构建指纹匹配。功能状态见各项入口检查。'
            elif pending is not None:
                build_label = f'（Steam {pending}）' if pending else ''
                message=f'已识别游戏版本{build_label}，待适配。游戏功能暂不可用，仍可查看说明书、档案和故障排查。'
            elif matched:
                message=f'已识别旧游戏构建 {matched.get("version", "")}。请配合对应版本的 Crownwatch 使用。'
            else:
                message='当前游戏构建未匹配。可以使用说明书、档案和故障排查，游戏功能等待适配。'
            reference = selected or max(profiles, key=lambda p: sum(items.get(n, {}).get('sha256') == h for n, h in p.get('sha256', {}).items()), default=None)
            build_checks = {name: bool(reference and items[name].get('status') == 'ok'
                and items[name].get('sha256') == reference.get('sha256', {}).get(name)) for name in CORE_FILES}
            report = {'schema': 1, 'installation': identity, 'collected_ns': time.time_ns(),
                'collected_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'game_version': version,
                'runtime': runtime, 'build_info': build_info, 'unity_version': items[FILES[2]].get('file_version'), 'metadata': metadata,
                'files': items, 'build_checks': build_checks, 'compatibility': {'verified': bool(verified), 'recognized': bool(matched),
                    'profile': matched['id'] if matched else None, 'rule_set': verified.get('rule_set') if verified else None,
                    'binding_family': family, 'automatic': bool(selected), 'hud_only': hud_only,
                    'partial_write': partial_write,
                    'hud_profile': binding.hud.id if binding else None,
                    'write_profile': binding.write.id if binding and binding.write else None,
                    'write_controls': sorted(binding.write.controls.union(binding.write.switches)) if partial_write else [],
                    'approval': selected.get('approval') if selected else None,
                    'verification_scope': verified.get('verification_scope') if verified else None, 'message': message},
                'feature_checks': {'status': 'not_connected', 'note': '方法和字段布局由已验证构建确定；入口检查不能保证所有场景均生效'},
                'privacy': '只含白名单游戏文件特征；无安装路径、硬件编号、账号、存档或文件原文。不判断正版或学习版。'}
            try:
                temp = cache_path.with_suffix('.tmp'); temp.write_text(json.dumps({'files': cache_items}, ensure_ascii=False), encoding='utf-8'); temp.replace(cache_path)
            except OSError: pass  # Diagnostics still work when cache cannot be persisted.
            if self.inspection_rules is not None:
                report = self.inspection_rules.inspection_report(root, report)
            if self.recovery_history is not None and not report['compatibility']['verified']:
                rule = self.recovery_history.saved_rule()
                if rule and rule.get('base_recovery') and rule.get('files') == {n: items[n].get('sha256') for n in CORE_FILES}:
                    from game_base_recovery import confirm_base
                    family = (rule.get('interfaces') or {}).get('family')
                    cache_key = root, family, tuple(tuple(cache_items[n]['stamp']) for n in CORE_FILES)
                    if not force and self._recovery_check and self._recovery_check[0] == cache_key:
                        report['compatibility'] = dict(self._recovery_check[1])
                    else:
                        recovered = confirm_base(root, report, family)
                        if recovered:
                            report = recovered
                            self._recovery_check = cache_key, dict(report['compatibility'])
            if pending is not None and not report['compatibility'].get('verified'):
                report['compatibility']['support_status'] = 'pending_adaptation'
            self.last_report = report
            return report


def check_features(core):
    results = {}
    matcher = getattr(core, 'Core_GetHookMatchCount', None)
    all_matches = {str(hook): int(matcher(hook)) for hook in range(CORE_ENTRY_SLOTS)} if matcher else {}
    all_states = {str(hook): int(core.Core_GetHookValidation(hook)) for hook in range(CORE_ENTRY_SLOTS)
                  if hook not in RESERVED_CORE_ENTRIES}
    for cheat, (name, hooks) in HOOK_FEATURES.items():
        states = {str(hook): all_states[str(hook)] for hook in hooks}
        counts = {str(hook): all_matches[str(hook)] for hook in hooks} if matcher else {}
        results[str(cheat)] = {'name': name, 'hooks': states, 'match_counts': counts,
                              'compatible': all(state in (1, 2) for state in states.values())}
    timing = getattr(core, 'Core_GetAttachScanMs', None)
    reads = getattr(core, 'Core_GetAttachScanReadCount', None)
    if isinstance(timing, ctypes._CFuncPtr): timing.restype = ctypes.c_double
    return {'status': 'checked', 'features': results, 'scan_ms': round(float(timing()), 3) if timing else None,
            'scan_remote_reads': int(reads()) if reads else None, 'all_match_counts': all_matches, 'all_states': all_states,
            'legend': {'0': '未找到入口', '1': '原始入口匹配', '2': '本软件已接管', '3': '入口字节冲突'},
            'note': '仅检查已迁移补丁入口；容量扩展、主线程调用及场景对象仍由各自运行时检查保护。方法/字段布局来自已验证构建。'}


def pending_build(root, matched, verified, files_ready):
    """Describe why a rule is missing. Never authorize a connection by build number."""
    if verified or not files_ready:
        return None
    if matched:
        if matched.get('support_status') != 'pending_adaptation':
            return None
        return str(matched.get('steam_build') or matched.get('revision') or '')
    from game_update_check import steam_build_id
    installed = steam_build_id(root)
    from game_compatibility import latest_steam_build
    try:
        latest = latest_steam_build()
    except (OSError, ValueError, KeyError):
        return None
    if installed and latest and int(installed)>latest:
        return installed
    return None


def status_rows(report):
    """Explicit success/failure/pending; absent optional loaders are not failures."""
    if not report: return [('检测状态', '尚未检测', None)]
    compatibility = report.get('compatibility', {})
    verified = compatibility.get('verified', False)
    automatic = compatibility.get('automatic', False)
    hud_only = compatibility.get('hud_only', False)
    partial_write = compatibility.get('partial_write', False)
    pending = compatibility.get('support_status') == 'pending_adaptation' and not verified
    historical = compatibility.get('recognized', False) and not verified and not pending
    status = ('仅支持 HUD 读取' if hud_only else 'HUD 与部分单人功能' if partial_write else
              '本地已自动适配' if automatic else '已匹配' if verified else '已识别，待适配' if pending else '旧游戏构建' if historical else '等待适配')
    rows = [('当前游戏构建', status, verified)]
    if compatibility.get('hud_profile'):
        rows.append(('HUD 读取规则', compatibility['hud_profile'], True))
        write_profile = compatibility.get('write_profile')
        rows.append(('游戏修改规则', write_profile or '待适配', True if write_profile else None))
    if compatibility.get('rule_selection'):
        rows.append(('适配记录', '已使用历史记录的规则', True))
    for name in CORE_FILES:
        ok = report.get('build_checks', {}).get(name)
        if name == FILES[1] and automatic and ok is False:
            rows.append((Path(name).name, '运行时内容匹配', True))
            continue
        rows.append((Path(name).name, '匹配成功' if ok else ('指纹不匹配' if ok is False else '尚未检测'), ok))
    metadata = report.get('metadata', {}).get('status')
    rows.append(('元数据格式', '读取成功' if metadata == 'valid_header' else '读取失败', metadata == 'valid_header'))
    checks = report.get('feature_checks', {})
    if hud_only:
        rows.append(('修改游戏的功能', '待适配', None))
    elif partial_write:
        from workshop_switches import SWITCH_LABELS
        labels = {'infinite_stamina': '坐骑无限体力', 'monarch_speed': '君主移动速度', **SWITCH_LABELS}
        rows.extend((labels[code], '单人可用', True) for code in compatibility.get('write_controls', ())
                    if code in labels)
    elif checks.get('status') != 'checked':
        rows.append(('功能入口', '等待连接检测', None))
    for value in checks.get('features', {}).values():
        ok = value['compatible']; states = value['hooks'].values()
        ambiguous = any(count >= 2 for count in value.get('match_counts', {}).values())
        message = '匹配成功' if ok else ('多处匹配（歧义）' if ambiguous else '入口冲突' if 3 in states else '未找到入口')
        rows.append((value['name'], message, ok))
    return rows


def open_steam_rollback(parent):
    from crownwatch_ui.compatibility_guide import open_manual_reader
    return open_manual_reader(parent, 'how-steam-rollback', window_key='steam_rollback_guide')


def add_fingerprint_card(parent, owner):
    import cwmodel as tk
    from cwmodel import filedialog, messagebox
    from crownwatch_ui.detail_widgets import Flow
    from crownwatch_ui.modal_shell import Panel
    from crownwatch_ui.layout import BLUE
    from ui_language import tr
    workspace = Panel(parent, '游戏指纹与兼容性', BLUE, 'shield')
    workspace.pack(fill='x', pady=(0, 12))
    card = workspace.content
    status = tk.StringVar(value='等待检测')
    tk.Label(card,text=f'{tr("本版适配")} · {SUPPORTED_GAME_LABEL}',bg=card.cget('bg'),fg='#8FB4D9',
             font=('Microsoft YaHei UI',10),anchor='w').pack(fill='x',pady=(0,7))
    tk.Label(card,textvariable=status,bg=card.cget('bg'),fg=BLUE,font=('Microsoft YaHei UI',11),anchor='w',justify='left',wraplength=820).pack(fill='x',pady=(0,8))
    results = tk.Frame(card, bg='#1A1C29'); results.pack(fill='x', padx=14, pady=(0, 8))
    for column in range(2): results.grid_columnconfigure(column, weight=1)
    rendered = [None]
    def render(value):
        rows = status_rows(value)
        if rows == rendered[0]: return
        rendered[0] = rows
        for child in results.winfo_children(): child.destroy()
        for index, (name, message, success) in enumerate(rows):
            color = '#4ADE80' if success is True else '#F87171' if success is False else '#94A3B8'
            mark = '✓' if success is True else '✕' if success is False else '·'
            tk.Label(results, text=f'{mark} {name}：{message}', bg='#1A1C29', fg=color,
                anchor='w', font=('Microsoft YaHei UI', 9)).grid(row=index//2, column=index%2, sticky='ew', padx=(0, 12), pady=3)
    pending = queue.SimpleQueue(); busy = [False]
    def report(): return owner.hooker.fingerprint_collector.last_report or getattr(owner.hooker, 'fingerprint_report', None)
    checked = [None]
    checked_report = [None]
    chosen_root = [None]
    def refresh(force=False, choose=False, update=False):
        if busy[0]: return
        root = chosen_root[0] or owner.game_folder
        if choose:
            root = filedialog.askdirectory(title='选择含 KingdomTwoCrowns.exe 的游戏目录', parent=owner.root)
            if not root: return
        if (choose or not update) and not (Path(root) / FILES[0]).is_file():
            messagebox.showinfo('选择游戏目录', '当前目录没有游戏本体，请点击“选择游戏目录”。', parent=owner.root); return
        if choose:
            chosen_root[0] = root
        busy[0] = True; status.set('正在后台只读检测…')
        use_auto_path = update and not chosen_root[0]
        def work():
            try:
                scan_root = root
                if use_auto_path:
                    from compatibility_checks import resolve_game_installation
                    scan_root, _, _ = resolve_game_installation(root, getattr(owner.hooker, 'pid', None))
                if scan_root is None or not (Path(scan_root) / FILES[0]).is_file():
                    pending.put(('missing', None, None))
                    return
                value = owner.hooker.fingerprint_collector.collect(scan_root, force)
                value['feature_execution'] = dict(getattr(owner.hooker, '_feature_execution', {}))
                if getattr(owner.hooker, 'h_process', None) :
                    try:
                        if process_directory(owner.hooker.pid).resolve() == Path(scan_root).resolve():
                            value['feature_checks'] = check_features(owner.hooker.core)
                            owner.hooker.fingerprint_report = value
                    except (OSError, AttributeError): pass
                if update:
                    from game_update_check import inspect_update
                    checked_value = inspect_update(scan_root, value)
                else:
                    checked_value = None
                pending.put(('check', value, checked_value))
            except Exception: pending.put(('check', None, None))
        threading.Thread(target=work, name='GameFingerprint', daemon=True).start()
    def poll():
        if not card.winfo_exists(): return
        try:
            kind, value, detail = pending.get_nowait(); busy[0] = False
            if kind == 'ai':
                if value is not None and checked[0] is not None:
                    checked[0]['deepseek_candidates'] = value
                    status.set(f'DeepSeek 返回 {len(value)} 项复核建议。请查看报告。')
                else:
                    status.set('DeepSeek 请求失败。请检查密钥、网络或账户余额。本地报告仍可查看。')
            elif kind == 'missing':
                checked[0], checked_report[0] = None, None
                status.set('没有找到游戏，请点击「选择游戏目录」。')
            else:
                checked[0], checked_report[0] = detail, value if detail is not None else None
                status.set(('游戏 ' + (value['game_version'] or '未知版本') + ' · ' + value['compatibility']['message']) if value else '检测失败；请检查文件权限后重试。')
                if detail:
                    summaries = {'verified': '本地通过，软件会自动使用匹配的规则。',
                                 'compatible': '本地适配成功，游戏运行时会自动连接。',
                                 'unverified': '需复核，当前构建的游戏功能仍受兼容性保护。',
                                 'incomplete': '缺少可验证文件，请检查游戏安装。',
                                 'changed_during_check': '文件正在更新，请等 Steam 更新完成后重试。'}
                    count = len(detail.get('exports', ()))
                    entries = detail.get('entries', ())
                    changed_entries = sum(row['state'] != 'same_address' for row in entries)
                    context = []
                    if value and value.get('game_version'):
                        context.append(tr('游戏版本 {}').format(value['game_version']))
                    if detail.get('steam_build'):
                        context.append(tr('Steam 构建 {}').format(detail['steam_build']))
                    status.set(' · '.join(('一键更新检查', *context, summaries[detail['status']])) +
                               (f' {len(detail["changed_files"])} 个核心文件变化，公开导出变化 {count} 项，'
                                f'抽查 {len(entries)} 个内部入口，{changed_entries} 项需复核。'
                                if detail['status'] == 'unverified' else ''))
        except queue.Empty: pass
        render(report())
        poll_job[0] = card.after(150, poll)
    def report_to_share():
        if checked_report[0] is not None:
            return {**checked_report[0], 'update_check': checked[0]}
        return report()
    def view():
        from crownwatch_ui.window_registry import child_page
        value = report_to_share()
        if not value: refresh(); return
        existing = child_page(owner.root, 'fingerprint_report')
        payload = json.dumps(value, ensure_ascii=False, indent=2)
        if existing is not None:
            if getattr(existing, '_fingerprint_payload', None) == payload: return
            existing.destroy()
        top = child_page(owner.root,'fingerprint_report',True); top.title('游戏指纹报告（本地）'); top.geometry('850x640'); top.configure(bg='#12131A')
        top._fingerprint_payload = payload
        from crownwatch_ui.reading_pages import document
        shell, text = document(top, '游戏指纹报告', payload, accent=BLUE, symbol='shield')
        actions=shell.actions
        copied=tk.StringVar(value='')
        def copy_report():
            top.clipboard_clear();top.clipboard_append(payload);copied.set('报告已复制')
        desktop_button(actions,text='复制报告',command=copy_report,bg='#25293B',fg=BLUE,padx=14,pady=7).pack(side='left')
        tk.Label(shell.footer_notice,textvariable=copied,bg=shell.footer_notice.cget('bg'),fg='#4ADE80').pack(side='left')
    def export():
        value = report_to_share()
        if not value: refresh(); return
        name = filedialog.asksaveasfilename(title='导出游戏指纹', initialfile='Kingdom-游戏指纹.json', defaultextension='.json', filetypes=[('JSON 报告', '*.json')], parent=owner.root)
        if name:
            try: Path(name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
            except OSError: messagebox.showinfo('导出失败', '目标文件暂不可写，请换一个目录。', parent=owner.root)
    row = Flow(card, gap=7, refresh_on_text_change=True)
    row.pack(fill='x', padx=14, pady=(0, 10))
    def review_with_ai():
        if busy[0]: return
        value = checked[0]
        if not value or value['status'] != 'unverified' or not (
                value.get('entries') or any(row['observed_rva'] for row in value.get('exports', ()))):
            status.set('当前没有可提交的入口证据，请先执行一键更新检查。')
            return
        if not os.environ.get('DEEPSEEK_API_KEY', '').strip():
            status.set('请为 Crownwatch 进程配置 DEEPSEEK_API_KEY 后重新启动软件。')
            return
        if not messagebox.askyesno('DeepSeek 候选复核', '向 DeepSeek 发送本次比对的入口名称、状态和地址？只发送这些字段。调用一次 API，可能产生费用。', parent=card.winfo_toplevel()):
            return
        busy[0] = True
        status.set('正在请求 DeepSeek 候选复核…')
        def work():
            try:
                from game_update_check import review_entries, review_exports
                review = review_entries if value.get('entries') else review_exports
                pending.put(('ai', review(value), None))
            except Exception:
                pending.put(('ai', None, None))
        threading.Thread(target=work, name='UpdateExportReview', daemon=True).start()
    def show_adaptation():
        from crownwatch_ui.adaptation_page import open_adaptation
        return open_adaptation(owner, chosen_root[0])

    for title, command in (('一键更新检查', lambda: refresh(True, update=True)), ('游戏适配', show_adaptation),
                           ('查看报告', view), ('导出指纹', export),
                           ('选择游戏目录', lambda: refresh(True, True, True)),
                           ('Steam 退版本图解', lambda: open_steam_rollback(owner.root))):
        row.add(desktop_button(row, text=title, command=command, bg='#25293B', fg='#E2E8F0',
                               activebackground='#33415C', activeforeground='white', relief='flat',
                               padx=10, pady=6, font=('Microsoft YaHei UI', 9)))
    if getattr(owner.root, '_crownwatch_author_debug', False):
        row.add(desktop_button(row, text='DeepSeek 候选复核', command=review_with_ai))
    poll_job = [None]
    def destroy(event):
        if event.widget is card and poll_job[0]:
            card.after_cancel(poll_job[0])
    card.bind('<Destroy>', destroy)
    poll()
    if report(): status.set(report()['compatibility']['message'])
    elif (Path(owner.game_folder) / FILES[0]).is_file(): refresh()
