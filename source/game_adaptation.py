"""Persist compatibility attempts and select only rules confirmed by the local build check."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import RLock
from time import time_ns
from urllib.error import HTTPError, URLError
from uuid import uuid4

from pefile import PEFormatError

from game_compatibility import bindings_for, bundled_binding_families
from game_build_approval import BuildApprovals
from game_fingerprint import CORE_FILES, SUPPORTED_GAME_RULES, FingerprintCollector, installation_key
from game_update_check import EXPORTS, ENTRY_STATES, NEXT_CHECKS, inspect_update, review_entries, review_exports


RECORD_ID = re.compile(r'[0-9]{20}-[a-f0-9]{32}')
OUTCOMES = {'matched', 'reviewed', 'needs_review', 'waiting_evidence', 'api_failed', 'check_failed', 'hud_only', 'partial_write',
            'candidate_rejected', 'cancelled', 'batch_checked'}


def _interfaces(family):
    bindings = bindings_for(family)
    write = bindings.write
    return {
        'family': bindings.id,
        'native_layout': write.native_layout,
        'relocation': [write.relocated_from, write.relocated_until, write.displacement],
        'contract_digests': dict(write.digests),
        'rule_set': SUPPORTED_GAME_RULES,
    }


def verified_rule(report):
    report = report or {}
    compatibility = report.get('compatibility') or {}
    family = compatibility.get('binding_family')
    if not compatibility.get('verified') or compatibility.get('rule_set') != SUPPORTED_GAME_RULES or not family:
        return None
    interfaces = _interfaces(family)
    identity = sha256(json.dumps(interfaces, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()
    files = report.get('files') or {}
    return {'identity': identity, 'interfaces': interfaces,
            'profile': compatibility.get('profile'), 'version': report.get('game_version'),
            'approval': compatibility.get('approval'),
            **({'base_recovery': True} if compatibility.get('base_recovery') else {}),
            'files': {name: files.get(name, {}).get('sha256') for name in CORE_FILES}}


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _read_json(path, limit):
    try:
        with path.open('rb') as handle:
            raw = handle.read(limit + 1)
        value = json.loads(raw) if len(raw) <= limit else None
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, RecursionError):
        return None


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = None
    try:
        with NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, prefix='.write-', delete=False) as handle:
            pending = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


class AdaptationHistory:
    def __init__(self, directory):
        self.directory = Path(directory) / 'game-adaptation'
        self.selection = self.directory / 'selection.json'
        self._selection_lock = RLock()

    def _record_path(self, record_id):
        if not isinstance(record_id, str) or RECORD_ID.fullmatch(record_id) is None:
            raise ValueError('无效的适配记录')
        return self.directory / 'records' / f'{record_id}.json'

    def begin(self, active, *, source_build, provider, model=None, started_at=None):
        record_id = f'{time_ns():020d}-{uuid4().hex}'
        record = {'schema': 1, 'id': record_id, 'started_at': started_at or _utc(), 'status': 'running',
                  'previous': active, 'source_build': source_build, 'provider': provider,
                  'model': model, 'previous_selection': self.selected(),
                  'bundled_interfaces': [_interfaces(family) for family in bundled_binding_families()]}
        _write_json(self._record_path(record_id), record)
        return record_id

    def complete(self, record_id, status, *, report=None, check=None, suggestions=None, error=None,
                 candidate_status=None, ai_called=False, investigation=None, entry_rule=None):
        record = self.get(record_id)
        if record is None or record.get('status') != 'running' or status not in OUTCOMES:
            raise ValueError('适配记录无法更新')
        rule = verified_rule(report) if status == 'matched' else None
        if status == 'matched' and rule is None:
            raise ValueError('当前游戏规则尚未验证')
        if rule is not None and entry_rule:
            rule['entry_rule'] = entry_rule
        check = check or {}
        record.update(status=status, finished_at=_utc(), result=rule,
                      steam_build=check.get('steam_build'), changed_files=check.get('changed_files', []),
                      suggestions=suggestions or [], candidate_status=candidate_status, ai_called=ai_called,
                      observations=observed_entries(check))
        if check.get('exercise_case'):
            record['exercise_case'] = check['exercise_case']
        if investigation is not None:
            record['investigation'] = investigation
        if check.get('inspection'):
            record['inspection'] = check['inspection']
        if error:
            record['error'] = error
        _write_json(self._record_path(record_id), record)
        return record

    def get(self, record_id):
        record = _read_json(self._record_path(record_id), 256 * 1024)
        if record and record.get('schema') == 1 and record.get('id') == record_id:
            return record
        return None

    def page(self, number=0, size=12):
        paths = sorted(self.directory.glob('records/*.json'), reverse=True)
        start = number * size
        rows = [self.get(path.stem) for path in paths[start:start + size] if RECORD_ID.fullmatch(path.stem)]
        return [row for row in rows if row], len(paths)

    def page_containing(self, record_id, size=12):
        path = self._record_path(record_id)
        paths = sorted(self.directory.glob('records/*.json'), reverse=True)
        try:
            return paths.index(path) // size
        except ValueError:
            return 0

    def selected(self):
        record = _read_json(self.selection, 4096)
        return record if record and record.get('schema') == 1 else None

    def saved_rule(self, current=None):
        current = current if current is not None else self.selected()
        key = current.get('part') if current else None
        record_id = current.get('id') if current else None
        if key not in ('previous', 'result') or not isinstance(record_id, str) or not RECORD_ID.fullmatch(record_id):
            return None
        record = self.get(record_id)
        rule = record.get(key) if record else None
        return rule if isinstance(rule, dict) and rule.get('identity') == current.get('identity') else None

    def choose(self, record_id, part, fingerprint):
        if part not in ('previous', 'result'):
            raise ValueError('无效的适配选择')
        record = self.get(record_id)
        saved = record.get(part) if record else None
        if not isinstance(saved, dict):
            raise ValueError('这条记录没有可切换的规则')
        current = verified_rule(fingerprint)
        if not current or not self._matches_selection(saved, current):
            raise ValueError('这套规则和你装的游戏版本对不上')
        with self._selection_lock:
            _write_json(self.selection, {'schema': 1, 'id': record_id, 'part': part,
                                        'identity': current['identity'], 'selected_at': _utc()})

    def choose_if_unchanged(self, record, fingerprint):
        with self._selection_lock:
            if self.selected() != record.get('previous_selection'):
                return False
            self.choose(record['id'], 'result', fingerprint)
            return True

    def use_automatic(self):
        with self._selection_lock:
            self.selection.unlink(missing_ok=True)

    def selection_for(self, fingerprint):
        selected = self.selected()
        if selected is None:
            return None
        rule = self.saved_rule(selected)
        trusted = verified_rule(fingerprint)
        if rule and trusted and self._matches_selection(rule, trusted):
            return {'record_id': selected['id'], 'part': selected['part'],
                    'family': trusted['interfaces']['family']}
        return None

    @staticmethod
    def _matches_selection(saved, current):
        return saved.get('identity') == current['identity'] and (
            not (saved.get('entry_rule') or saved.get('base_recovery')) or saved.get('files') == current['files'])

    def entry_rule_for(self, fingerprint, entry):
        selected = self.selected()
        rule = self.saved_rule(selected) if selected is not None else None
        trusted = verified_rule(fingerprint)
        if not rule or not trusted or not self._matches_selection(rule, trusted):
            return None
        proof = rule.get('entry_rule')
        return proof if isinstance(proof, dict) and proof.get('entry') == entry else None


def observed_entries(check):
    entries = {row['symbol']: row['state'] for row in check.get('entries', ())
               if row['state'] in ENTRY_STATES}
    if 'export_observations' in check:
        changed = {row['symbol'] for row in check.get('exports', ())}
        entries.update({name: ('body_changed_or_missing' if address is None else
                              'moved_exact' if name in changed else 'same_address')
                        for name, address in check['export_observations'].items() if name in EXPORTS})
    return entries


def check_installation(root, collector, *, observations=False):
    if not root:
        from compatibility_checks import resolve_game_installation
        root, _, _ = resolve_game_installation(None, None)
    if not root or not (Path(root) / 'KingdomTwoCrowns.exe').is_file():
        raise ValueError('请选择含 KingdomTwoCrowns.exe 的游戏目录')
    root = Path(root).resolve()
    fingerprint = collector.collect(root, force=True)
    check = inspect_update(root, fingerprint, include_observations=observations)
    if observations:
        family = check.get('binding_family')
        expected = bindings_for(family) if family else None
        relocated = [row['symbol'] for row in check.get('entries', ()) if expected and row['state'] == 'moved_exact'
                     and row['observed_rva'] == expected.rva(row['old_rva'])]
        check['inspection'] = {'installation': installation_key(root), 'status': check['status'],
                               'collected_ns': fingerprint.get('collected_ns'),
                               'files': {name: fingerprint.get('files', {}).get(name, {}).get('sha256')
                                         for name in CORE_FILES},
                               'exports': check.get('runtime_exports', {}), 'expected_relocations': relocated,
                               'write_controls': check.get('write_controls', [])}
    return fingerprint, check


def compare_candidates(suggestions, check):
    """Check every candidate against an independent, fresh, offline observation."""
    if isinstance(suggestions, dict):
        exports = check.get('export_observations', {})
        return {name: 'missing' if address is None else
                'match' if type(address) is int and address > 0 and exports.get(name) == address else 'rejected'
                for name, address in suggestions.items()}
    entries = {row['symbol']: row for row in check.get('entries', ())}
    result = {}
    for item in suggestions:
        name, address = item['symbol'], item['rva']
        row = entries.get(name)
        if (row is None or item.get('next_check') not in NEXT_CHECKS or row['observed_rva'] != address
                or (address is not None and (type(address) is not int or address <= 0))):
            result[name] = 'rejected'
        elif address is None or row['state'] not in ('same_address', 'moved_exact'):
            result[name] = 'missing'
        else:
            result[name] = 'match'
    return result


def run_adaptation(history, root, collector, *, active, source_build, provider, api=None, inventory=False):
    def probe(*, observations=False):
        if observations or inventory:
            return check_installation(root, collector, observations=True)
        return check_installation(root, collector)

    def request(check):
        review = review_entries if check.get('entries') else review_exports
        return review(check, **api)

    return run_attempt(history, probe, active=active, source_build=source_build, provider=provider,
                       request=request if api else None, model=api.get('model') if api else None)


def use_author_approval(history, root, path, data_directory, *, active, source_build):
    """Verify a signed receipt against the actual installation before making it available to attach."""
    record_id = history.begin(active, source_build=source_build, provider='作者签发')
    try:
        with TemporaryDirectory(dir=history.directory, prefix='.approval-') as staging:
            staged = BuildApprovals(staging)
            build = staged.install(path)
            fingerprint, check = check_installation(root, FingerprintCollector(staging))
            approval = (fingerprint.get('compatibility') or {}).get('approval') or {}
            if approval.get('steam_build') != build or not verified_rule(fingerprint):
                return history.complete(record_id, 'check_failed', check=check,
                                        error='这份规则和你装的游戏版本对不上。原来的规则还在。')
            BuildApprovals(data_directory).install(staged.directory / (approval['id'] + '.json'))
    except (OSError, ValueError, PEFormatError) as error:
        message = str(error) if type(error) is ValueError else '无法读取或保存签发规则'
        return history.complete(record_id, 'check_failed', error=message)
    record = history.complete(record_id, 'matched', report=fingerprint, check=check)
    history.choose_if_unchanged(record, fingerprint)
    return record


def run_attempt(history, probe, *, active, source_build, provider, request=None, model=None):
    # A successful backup on disk is the prerequisite for scanning and requesting.
    record_id = history.begin(active, source_build=source_build, provider=provider, model=model)

    def commit(fingerprint, check, **extra):
        record = history.complete(record_id, 'matched', report=fingerprint, check=check, **extra)
        if history.selected() == record.get('previous_selection'):
            selected = history.saved_rule()
            if not (selected and selected.get('entry_rule') and history.selection_for(fingerprint)):
                history.choose_if_unchanged(record, fingerprint)
        return record

    try:
        fingerprint, check = probe()
    except (ValueError, OSError, PEFormatError) as error:
        message = str(error) if type(error) is ValueError and str(error).startswith('请选择') else '读取游戏安装文件失败'
        return history.complete(record_id, 'check_failed', error=message)
    if check['status'] in ('verified', 'compatible') and verified_rule(fingerprint):
        return commit(fingerprint, check)
    if check['status'] in ('hud_only', 'partial_write'):
        return history.complete(record_id, check['status'], check=check)
    if check['status'] in ('incomplete', 'changed_during_check'):
        message = '请等 Steam 更新完再试。' if check['status'] == 'changed_during_check' else '找不到需要检查的游戏文件。'
        return history.complete(record_id, 'check_failed', check=check, error=message)
    if not request or not (check.get('entries') or check.get('exports')):
        return history.complete(record_id, 'needs_review', check=check)

    try:
        suggestions = request(check)
    except HTTPError as error:
        detail = {401: '密钥未通过认证', 403: '当前密钥无权调用此模型', 404: '接口地址或模型不存在',
                  429: '请求受限，请检查服务额度'}.get(error.code, f'服务返回 HTTP {error.code}')
        return history.complete(record_id, 'api_failed', check=check, error=detail, ai_called=True)
    except (TimeoutError, URLError, OSError):
        return history.complete(record_id, 'api_failed', check=check, ai_called=True,
                                error='连不上 AI 服务，请检查网络后再试。')
    except (ValueError, TypeError, KeyError, IndexError, RecursionError):
        return history.complete(record_id, 'api_failed', check=check, ai_called=True,
                                error='AI 的回答无法使用。原来的规则还在。')

    try:
        current, observed = probe(observations=True)
    except (OSError, ValueError, PEFormatError):
        return history.complete(record_id, 'check_failed', check=check, suggestions=suggestions, ai_called=True,
                                error='再查一次时读不到游戏文件。原来的规则还在。')
    before = {name: fingerprint.get('files', {}).get(name, {}).get('sha256') for name in CORE_FILES}
    after = {name: current.get('files', {}).get(name, {}).get('sha256') for name in CORE_FILES}
    if before != after or observed['status'] in ('changed_during_check', 'incomplete'):
        return history.complete(record_id, 'check_failed', check=observed, suggestions=suggestions, ai_called=True,
                                error='检查时游戏更新了。等更新完成再试，原来的规则还在。')
    result = compare_candidates(suggestions, observed)
    details = dict(suggestions=suggestions, candidate_status=result, ai_called=True)
    if not result or any(state != 'match' for state in result.values()):
        return history.complete(record_id, 'candidate_rejected', check=observed, **details,
                                error='有接口没找到，或者对不上。原来的规则还在。')
    if all(after.values()) and observed['status'] in ('verified', 'compatible') and verified_rule(current):
        return commit(current, observed, **details)
    return history.complete(record_id, 'reviewed', check=observed, **details,
                            error='AI 查到的接口对得上。要启用，还需要这版游戏的整套规则。')
