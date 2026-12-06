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

FILES = ('KingdomTwoCrowns.exe', 'GameAssembly.dll', 'UnityPlayer.dll', 'BuildInfo.txt',
         'KingdomTwoCrowns_Data/il2cpp_data/Metadata/global-metadata.dat',
         'KingdomTwoCrowns_Data/Managed/Assembly-CSharp.dll', 'KingdomTwoCrowns_Data/level0',
         'steam_api64.dll', 'winhttp.dll', 'version.dll', 'dinput8.dll',
         'BepInEx/core/BepInEx.dll', 'BepInEx/core/BepInEx.Core.dll',
         'MelonLoader/net6/MelonLoader.dll', 'doorstop_config.ini')
CORE_FILES = FILES[1:3] + (FILES[4],)
SUPPORTED_GAME_RULES = 'game246'
SUPPORTED_GAME_LABEL = 'Steam 2.4.6（25892）'
HOOK_FEATURES = {0: ('君主免伤', (0, 1)), 1: ('无限体力', (2, 3)),
    2: ('免费消费与撒币', (4, 5, 6, 25)), 3: ('免费消费余额检查', (6, 25)),
    6: ('城墙防护', (9, 16)), 7: ('快速建造', (10, 11)),
    10: ('子民免伤', (21, 22, 23, 26)), 12: ('伙伴防盗', (19, 20, 33)),
    13: ('隐士防盗', (33,)), 18: ('狼崽防盗', (19, 20, 33)),
    20: ('坐骑技能冷却', (35,)), 21: ('沙漏充能', (34,)), 25: ('国库互通', (32,))}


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
    def __init__(self, directory, profiles_path=None):
        self.directory = Path(directory) / 'fingerprints'
        try: self.directory.mkdir(parents=True, exist_ok=True)
        except OSError: pass  # A read-only cache must not prevent starting the UI.
        self.profiles_path = Path(profiles_path) if profiles_path else Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets/game_build_profiles.json'
        self.lock = threading.RLock()
        self.last_report = None

    def collect(self, root, force=False):
        with self.lock:
            root = Path(root).resolve()
            cache_path = self.directory / (hashlib.sha256(str(root).casefold().encode()).hexdigest() + '.json')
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
            verified = matched if matched and matched.get('current_rules') is True else None
            if verified:
                message='游戏构建指纹匹配。功能状态见各项入口检查。'
            elif matched:
                message=f'已识别旧游戏构建 {matched.get("version", "")}。请配合对应版本的 Crownwatch 使用。'
            else:
                message='当前游戏构建未匹配。可以使用说明书、档案和故障排查，游戏功能等待适配。'
            reference = max(profiles, key=lambda p: sum(items.get(n, {}).get('sha256') == h for n, h in p.get('sha256', {}).items()), default=None)
            build_checks = {name: bool(reference and items[name].get('status') == 'ok'
                and items[name].get('sha256') == reference.get('sha256', {}).get(name)) for name in CORE_FILES}
            report = {'schema': 1, 'collected_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'game_version': version,
                'runtime': runtime, 'build_info': build_info, 'unity_version': items[FILES[2]].get('file_version'), 'metadata': metadata,
                'files': items, 'build_checks': build_checks, 'compatibility': {'verified': bool(verified), 'recognized': bool(matched),
                    'profile': matched['id'] if matched else None, 'rule_set': verified.get('rule_set') if verified else None,
                    'verification_scope': verified.get('verification_scope') if verified else None, 'message': message},
                'feature_checks': {'status': 'not_connected', 'note': '方法和字段布局由已验证构建确定；入口检查不能保证所有场景均生效'},
                'privacy': '只含白名单游戏文件特征；无安装路径、硬件编号、账号、存档或文件原文。不判断正版或学习版。'}
            try:
                temp = cache_path.with_suffix('.tmp'); temp.write_text(json.dumps({'files': cache_items}, ensure_ascii=False), encoding='utf-8'); temp.replace(cache_path)
            except OSError: pass  # Diagnostics still work when cache cannot be persisted.
            self.last_report = report
            return report


def check_features(core):
    results = {}
    matcher = getattr(core, 'Core_GetHookMatchCount', None)
    all_matches = {str(hook): int(matcher(hook)) for hook in range(36)} if matcher else {}
    for cheat, (name, hooks) in HOOK_FEATURES.items():
        states = [int(core.Core_GetHookValidation(hook)) for hook in hooks]
        counts = {str(hook): all_matches[str(hook)] for hook in hooks} if matcher else {}
        results[str(cheat)] = {'name': name, 'hooks': dict(zip(map(str, hooks), states)), 'match_counts': counts,
                              'compatible': all(state in (1, 2) for state in states)}
    timing = getattr(core, 'Core_GetAttachScanMs', None)
    reads = getattr(core, 'Core_GetAttachScanReadCount', None)
    if isinstance(timing, ctypes._CFuncPtr): timing.restype = ctypes.c_double
    return {'status': 'checked', 'features': results, 'scan_ms': round(float(timing()), 3) if timing else None,
            'scan_remote_reads': int(reads()) if reads else None, 'all_match_counts': all_matches,
            'legend': {'0': '未找到入口', '1': '原始入口匹配', '2': '本软件已接管', '3': '入口字节冲突'},
            'note': '仅检查已迁移补丁入口；容量扩展、主线程调用及场景对象仍由各自运行时检查保护。方法/字段布局来自已验证构建。'}


def status_rows(report):
    """Explicit success/failure/pending; absent optional loaders are not failures."""
    if not report: return [('检测状态', '尚未检测', None)]
    verified = report.get('compatibility', {}).get('verified', False)
    historical=report.get('compatibility',{}).get('recognized',False) and not verified
    rows = [('当前游戏构建', '已匹配' if verified else ('旧游戏构建' if historical else '等待适配'), verified)]
    for name in CORE_FILES:
        ok = report.get('build_checks', {}).get(name)
        rows.append((Path(name).name, '匹配成功' if ok else ('指纹不匹配' if ok is False else '尚未检测'), ok))
    metadata = report.get('metadata', {}).get('status')
    rows.append(('元数据格式', '读取成功' if metadata == 'valid_header' else '读取失败', metadata == 'valid_header'))
    checks = report.get('feature_checks', {})
    if checks.get('status') != 'checked': rows.append(('功能入口', '等待连接检测', None))
    for value in checks.get('features', {}).values():
        ok = value['compatible']; states = value['hooks'].values()
        ambiguous = any(count >= 2 for count in value.get('match_counts', {}).values())
        message = '匹配成功' if ok else ('多处匹配（歧义）' if ambiguous else '入口冲突' if 3 in states else '未找到入口')
        rows.append((value['name'], message, ok))
    return rows


def add_fingerprint_card(parent, owner):
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from crownwatch_ui.modal_shell import Panel
    from crownwatch_ui.layout import BLUE
    workspace = Panel(parent, '游戏指纹与兼容性', BLUE, 'shield')
    workspace.pack(fill='x', pady=(0, 12))
    card = workspace.content
    status = tk.StringVar(value='等待检测')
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
    def refresh(force=False, choose=False):
        if busy[0]: return
        root = owner.game_folder
        if choose:
            root = filedialog.askdirectory(title='选择含 KingdomTwoCrowns.exe 的游戏目录', parent=owner.root)
            if not root: return
        if not (Path(root) / FILES[0]).is_file():
            messagebox.showinfo('选择游戏目录', '当前目录没有游戏本体，请点击“选择游戏目录”。', parent=owner.root); return
        busy[0] = True; status.set('正在后台只读检测…')
        def work():
            try:
                value = owner.hooker.fingerprint_collector.collect(root, force)
                value['feature_execution'] = dict(getattr(owner.hooker, '_feature_execution', {}))
                if getattr(owner.hooker, 'h_process', None) :
                    try:
                        if process_directory(owner.hooker.pid).resolve() == Path(root).resolve():
                            value['feature_checks'] = check_features(owner.hooker.core)
                            owner.hooker.fingerprint_report = value
                    except (OSError, AttributeError): pass
                pending.put(value)
            except Exception: pending.put(None)
        threading.Thread(target=work, name='GameFingerprint', daemon=True).start()
    def poll():
        if not card.winfo_exists(): return
        try:
            value = pending.get_nowait(); busy[0] = False
            status.set(('游戏 ' + (value['game_version'] or '未知版本') + ' · ' + value['compatibility']['message']) if value else '检测失败；请检查文件权限后重试。')
        except queue.Empty: pass
        render(report())
        poll_job[0] = card.after(150, poll)
    def view():
        from crownwatch_ui.window_registry import child_page
        if child_page(owner.root, 'fingerprint_report') is not None:return
        value = report()
        if not value: refresh(); return
        top = child_page(owner.root,'fingerprint_report',True); top.title('游戏指纹报告（本地）'); top.geometry('850x640'); top.configure(bg='#12131A')
        payload = json.dumps(value, ensure_ascii=False, indent=2)
        from crownwatch_ui.reading_pages import document
        shell, text = document(top, '游戏指纹报告', payload, accent=BLUE, symbol='shield')
        actions=shell.actions
        copied=tk.StringVar(value='')
        def copy_report():
            top.clipboard_clear();top.clipboard_append(payload);copied.set('报告已复制')
        desktop_button(actions,text='复制报告',command=copy_report,bg='#25293B',fg=BLUE,padx=14,pady=7).pack(side='left')
        tk.Label(shell.footer_notice,textvariable=copied,bg=shell.footer_notice.cget('bg'),fg='#4ADE80').pack(side='left')
    def export():
        value = report()
        if not value: refresh(); return
        name = filedialog.asksaveasfilename(title='导出游戏指纹', initialfile='Kingdom-游戏指纹.json', defaultextension='.json', filetypes=[('JSON 报告', '*.json')], parent=owner.root)
        if name:
            try: Path(name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
            except OSError: messagebox.showinfo('导出失败', '目标文件暂不可写，请换一个目录。', parent=owner.root)
    row = tk.Frame(card, bg='#1A1C29'); row.pack(fill='x', padx=14, pady=(0, 10))
    for title, command in (('重新检测', lambda: refresh(True)), ('查看报告', view), ('导出指纹', export), ('选择游戏目录', lambda: refresh(True, True))):
        desktop_button(row, text=title, command=command, bg='#25293B', fg='#E2E8F0', activebackground='#33415C', activeforeground='white', relief='flat', padx=10, pady=6, font=('Microsoft YaHei UI', 9)).pack(side='left', padx=(0, 8))
    poll_job = [None]
    def destroy(event):
        if event.widget is card and poll_job[0]:
            card.after_cancel(poll_job[0])
    card.bind('<Destroy>', destroy)
    poll()
    if report(): status.set(report()['compatibility']['message'])
    elif (Path(owner.game_folder) / FILES[0]).is_file(): refresh()
