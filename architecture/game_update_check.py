"""Offline build comparison and optional review of bounded compatibility evidence."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import pefile

EXPORTS = (
    'il2cpp_domain_get', 'il2cpp_domain_assembly_open', 'il2cpp_assembly_get_image',
    'il2cpp_class_from_name', 'il2cpp_class_get_method_from_name',
    'il2cpp_class_get_field_from_name', 'il2cpp_field_get_offset',
    'il2cpp_runtime_invoke', 'il2cpp_thread_attach',
)
RUNTIME_EXPORTS = (*EXPORTS, 'il2cpp_class_from_type', 'il2cpp_class_get_type',
                   'il2cpp_domain_get_assemblies', 'il2cpp_field_set_value', 'il2cpp_image_get_class',
                   'il2cpp_image_get_name', 'il2cpp_init', 'il2cpp_string_new', 'il2cpp_type_get_object')
BASELINE = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets/game_update_baseline.json'
ENDPOINT = 'https://api.deepseek.com/chat/completions'
API_PROVIDERS = {
    'DeepSeek': ('https://api.deepseek.com', 'deepseek-flash'),
    '通义千问': ('https://dashscope.aliyuncs.com/compatible-mode/v1', ''),
    'Kimi': ('https://api.moonshot.cn/v1', ''),
    '智谱 GLM': ('https://open.bigmodel.cn/api/paas/v4', ''),
    '火山方舟': ('https://ark.cn-beijing.volces.com/api/v3', ''),
    '自定义': ('', ''),
}


def api_endpoint(address):
    address = address.strip()
    if not address or len(address) > 360 or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in address):
        raise ValueError('请输入有效的 HTTPS 接口地址')
    url = urlsplit(address)
    if (url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None
            or url.query or url.fragment or '\\' in address or '?' in address or '#' in address):
        raise ValueError('接口必须使用 HTTPS，地址中请勿填写密钥或参数')
    port = url.port  # Reject malformed ports before touching the network.
    if port == 0:
        raise ValueError('接口端口无效')
    path = url.path.rstrip('/')
    if not path.endswith('/chat/completions'):
        path += '/chat/completions'
    return urlunsplit(('https', url.netloc, path, '', ''))


def api_model(name):
    name = name.strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/@-]{0,159}', name):
        raise ValueError('请输入在服务商控制台开通的模型名称')
    return name


def _compare_entries(image, contracts):
    # Windows x64 exception entries provide function boundaries without using a
    # disassembler or attaching to the game. Exact body matches are evidence only.
    directory = image.OPTIONAL_HEADER.DATA_DIRECTORY[3]
    if not 0 < directory.Size <= 16 * 1024 * 1024 or directory.Size % 12:
        return [{'symbol': row['symbol'], 'old_rva': row['rva'], 'state': 'no_function_table',
                 'observed_rva': None} for row in contracts]
    table = image.get_data(directory.VirtualAddress, directory.Size)
    if len(table) != directory.Size:
        raise ValueError('Incomplete function table')
    spans = {}
    for start, end, _ in struct.iter_unpack('<III', table):
        if end > start:
            spans.setdefault(end - start, set()).add(start)
    result = []
    for row in contracts:
        matches = []
        for rva in sorted(spans.get(row['span'], ())):
            section = image.get_section_by_rva(rva)
            if section is None or not section.Characteristics & 0x20000000:
                continue
            data = image.get_data(rva, row['span'])
            if len(data) == row['span'] and hashlib.sha256(data).hexdigest() == row['sha256']:
                matches.append(rva)
                if len(matches) == 2:
                    break
        address = matches[0] if len(matches) == 1 else None
        state = ('same_address' if address == row['rva'] else 'moved_exact') if address is not None else (
            'ambiguous' if matches else 'body_changed_or_missing')
        result.append({'symbol': row['symbol'], 'old_rva': row['rva'], 'state': state,
                       'observed_rva': address})
    return result


def native_summary(path, contracts=()):
    with pefile.PE(str(path), fast_load=True) as image:
        if image.FILE_HEADER.Machine != 0x8664:
            raise ValueError('GameAssembly is not x64')
        image.parse_data_directories(directories=[0])
        sections = {s.Name.rstrip(b'\0').decode('ascii'): {
            'sha256': hashlib.sha256(s.get_data()).hexdigest(),
            'rva': s.VirtualAddress, 'size': s.Misc_VirtualSize,
        } for s in image.sections}
        exports = {}
        for entry in getattr(getattr(image, 'DIRECTORY_ENTRY_EXPORT', None), 'symbols', ()):
            name = (entry.name or b'').decode('ascii', errors='replace')
            if name in RUNTIME_EXPORTS and not entry.forwarder:
                section = image.get_section_by_rva(entry.address)
                if section is not None and section.Characteristics & 0x20000000:
                    exports[name] = entry.address
        result = {'sections': sections, 'exports': exports}
        if contracts:
            result['entries'] = _compare_entries(image, contracts)
        return result


def steam_build_id(root):
    manifest = Path(root).resolve().parent.parent / 'appmanifest_701160.acf'
    try:
        with manifest.open('r', encoding='utf-8-sig') as file:
            data = file.read(65536)
    except (OSError, UnicodeError):
        return None
    app = re.search(r'^\s*"appid"\s+"701160"\s*$', data, re.M)
    folder = re.search(r'^\s*"installdir"\s+"([^"]+)"\s*$', data, re.M)
    build = re.search(r'^\s*"buildid"\s+"([0-9]{1,16})"\s*$', data, re.M)
    if app and folder and folder[1].casefold() == Path(root).name.casefold() and build:
        return build[1]
    return None


def inspect_update(root, fingerprint, baseline_path=BASELINE, *, include_observations=False):
    from game_fingerprint import CORE_FILES

    baseline = json.loads(Path(baseline_path).read_text(encoding='utf-8'))
    actual = {name: fingerprint['files'][name].get('sha256') for name in CORE_FILES}
    changed = [name for name in CORE_FILES if actual[name] != baseline['sha256'][name]]
    report = {'status': 'unverified', 'baseline': baseline['build'], 'changed_files': changed,
              'steam_build': steam_build_id(root)}
    if fingerprint['compatibility']['verified']:
        compatibility = fingerprint['compatibility']
        report['status'] = ('hud_only' if compatibility.get('hud_only') else
                            'partial_write' if compatibility.get('partial_write') else
                            'compatible' if compatibility.get('automatic') else 'verified')
        report['binding_family'] = compatibility.get('binding_family')
        if report['status'] in ('hud_only', 'partial_write'):
            report['next_step'] = compatibility['message']
            report['write_controls'] = compatibility.get('write_controls', [])
        if not include_observations:
            return report
    if not all(actual.values()) or fingerprint['metadata']['status'] != 'valid_header':
        report['status'] = 'incomplete'
        return report
    assembly = Path(root) / 'GameAssembly.dll'
    current = native_summary(assembly, baseline.get('contracts', ()))
    for name, digest in actual.items():
        with (Path(root) / name).open('rb') as handle:
            if hashlib.file_digest(handle, 'sha256').hexdigest() != digest:
                return {**report, 'status': 'changed_during_check'}
    previous = baseline['native']
    report['changed_sections'] = sorted(name for name in current['sections'].keys() | previous['sections'].keys()
                                        if current['sections'].get(name) != previous['sections'].get(name))
    report['exports'] = [{'symbol': symbol, 'old_rva': previous['exports'].get(symbol),
                          'observed_rva': current['exports'].get(symbol)}
                         for symbol in EXPORTS
                         if previous['exports'].get(symbol) != current['exports'].get(symbol)]
    if include_observations:
        report['export_observations'] = {symbol: current['exports'].get(symbol) for symbol in EXPORTS}
        report['runtime_exports'] = {symbol: symbol in current['exports'] for symbol in RUNTIME_EXPORTS}
    report['entries'] = current.get('entries', [])
    report.setdefault('next_step', '入口比对只用于定位，尚未核对字段、调用语义及实机场景。')
    return report


def run_local_check(arguments):
    """Standalone offline check for repeatable release tests and local automation."""
    from game_fingerprint import FingerprintCollector

    if len(arguments) != 2:
        return 2
    root, output = map(Path, arguments)
    if output.suffix.lower() != '.json' or output.exists() or not (root / 'KingdomTwoCrowns.exe').is_file():
        return 2
    try:
        with TemporaryDirectory(dir=output.resolve().parent, prefix='crownwatch-check-') as cache:
            fingerprint = FingerprintCollector(cache).collect(root, force=True)
            report = inspect_update(root, fingerprint)
        with output.open('x', encoding='utf-8') as file:
            json.dump(report, file, ensure_ascii=False, indent=2)
    except (OSError, ValueError, pefile.PEFormatError):
        return 2
    return 0


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request_review(key, instruction, evidence, opener, *, endpoint=ENDPOINT, model='deepseek-flash'):
    endpoint, model = api_endpoint(endpoint), api_model(model)
    deepseek = urlsplit(endpoint).netloc.lower() == 'api.deepseek.com'
    if key is None and deepseek:
        key = os.environ.get('DEEPSEEK_API_KEY', '')
    key = (key or '').strip()
    if not key or len(key) > 4096 or any(ord(char) < 33 or ord(char) > 126 for char in key):
        raise ValueError('API Key 为空或格式无效')
    payload = {
        'model': model, 'max_tokens': 450,
        'messages': [
            {'role': 'system', 'content': instruction},
            {'role': 'user', 'content': json.dumps(evidence, sort_keys=True)},
        ],
    }
    if deepseek:
        payload.update(thinking={'type': 'disabled'}, response_format={'type': 'json_object'})
    request = Request(endpoint, json.dumps(payload).encode(), headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
    })
    with (opener or build_opener(_NoRedirect())).open(request, timeout=15) as response:
        raw = response.read(32769)
    if len(raw) > 32768:
        raise ValueError('响应超过大小限制。')
    content = json.loads(raw)['choices'][0]['message']['content']
    if not isinstance(content, str):
        raise ValueError('模型没有返回可解析的正文')
    fence = re.fullmatch(r'\s*```(?:json)?\s*(.*?)\s*```\s*', content, re.I | re.S)
    return json.loads(fence[1] if fence else content)


def review_exports(report, key=None, *, opener=None, endpoint=ENDPOINT, model='deepseek-flash'):
    """Request a bounded review of independently observed, public export addresses."""
    rows = report.get('exports', ())
    evidence = {row['symbol']: row['observed_rva'] for row in rows
                if row['symbol'] in EXPORTS and type(row['observed_rva']) is int and row['observed_rva'] > 0}
    if report['status'] != 'unverified' or not evidence:
        raise ValueError('没有需要复核的公开导出地址。')
    answer = _request_review(key,
        'Review only named public IL2CPP exports. Select a subset of the observed symbol/RVA pairs for manual review. '
        'Do not infer internal addresses or code. Return JSON only: {"candidates":[{"symbol":"name","rva":123}]}.',
        evidence, opener, endpoint=endpoint, model=model)
    candidates = answer.get('candidates') if isinstance(answer, dict) else None
    if not isinstance(candidates, list) or len(candidates) > len(evidence):
        raise ValueError('候选格式无效。')
    accepted = {}
    for row in candidates:
        if not isinstance(row, dict) or set(row) != {'symbol', 'rva'}:
            raise ValueError('候选格式无效。')
        symbol, rva = row['symbol'], row['rva']
        if not isinstance(symbol, str) or type(rva) is not int or evidence.get(symbol) != rva or symbol in accepted:
            raise ValueError('候选与本地公开导出表不一致。')
        accepted[symbol] = rva
    return accepted


ENTRY_STATES = {'same_address', 'moved_exact', 'ambiguous', 'body_changed_or_missing', 'no_function_table'}
NEXT_CHECKS = {'metadata_signature', 'call_targets', 'resolve_ambiguity', 'runtime_smoke'}


def review_entries(report, key=None, *, opener=None, endpoint=ENDPOINT, model='deepseek-flash'):
    """Rank local evidence and suggest the next manual check. Never enroll a build."""
    allowed = {row['symbol'] for row in json.loads(BASELINE.read_bytes()).get('contracts', ())}
    rows = [{'symbol': row['symbol'], 'state': row['state'], 'old_rva': row['old_rva'],
             'observed_rva': row['observed_rva']} for row in report.get('entries', ())
            if row['symbol'] in allowed and row['state'] in ENTRY_STATES]
    if report['status'] != 'unverified' or not rows:
        raise ValueError('没有需要复核的入口。')
    answer = _request_review(key,
        'Review local offline evidence for a game mod compatibility update. Select at most four existing '
        'symbols in priority order. Use only the observed RVA or null. Never invent a number or recommend '
        'activation. Return JSON only, with a candidates array of objects with symbol, rva, next_check. '
        'next_check must be metadata_signature, call_targets, resolve_ambiguity or runtime_smoke.',
        rows, opener, endpoint=endpoint, model=model)
    candidates = answer.get('candidates') if isinstance(answer, dict) else None
    if not isinstance(candidates, list) or len(candidates) > min(4, len(rows)):
        raise ValueError('候选格式无效。')
    originals = {row['symbol']: row for row in rows}
    seen = set()
    for row in candidates:
        if not isinstance(row, dict) or set(row) != {'symbol', 'rva', 'next_check'}:
            raise ValueError('候选格式无效。')
        symbol, rva, check = row['symbol'], row['rva'], row['next_check']
        if (not isinstance(symbol, str) or symbol not in originals or symbol in seen or
                (rva is not None and type(rva) is not int) or rva != originals[symbol]['observed_rva'] or
                not isinstance(check, str) or check not in NEXT_CHECKS or
                (rva is None and check == 'runtime_smoke')):
            raise ValueError('候选与本地证据不一致。')
        seen.add(symbol)
    return candidates
