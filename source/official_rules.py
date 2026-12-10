"""Keep authenticated rule versions and switch them only on a new connection."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from threading import RLock

from pefile import PEFormatError

from game_adaptation import _read_json, _utc, _write_json
from game_build_approval import _file_id, match_approval
from game_compatibility import binding_profile
from game_entry_evidence import CAMP_CALLEE, CAMP_ENTRY, GameEntryEvidence, game_files, recipes
from official_rule_feed import canonical, decode, fetch_latest
from rule_contracts import CONTRACTS


READ_ERRORS = (OSError, ValueError, KeyError, PEFormatError)
NO_MATCH = '这份规则与当前游戏文件不匹配。'
LIVE_MISMATCH = '已运行的游戏与规则不一致。'


@dataclass(frozen=True)
class RuleOffer:
    envelope: dict
    row: dict
    sources: tuple

    @property
    def revision(self):
        return self.row['revision']


@dataclass(frozen=True)
class RuleCheck:
    message: str
    offer: RuleOffer | None = None


@dataclass(frozen=True)
class RuleConnection:
    key: str
    revision: int
    pending: bool
    report: dict
    camp: dict | None = None


def target_key(report):
    files = game_files(report)
    return _file_id(files) if all(files.values()) else None


def target_row(envelope, report):
    return next((row for row in envelope['feed']['rules'] if row['build']['sha256'] == game_files(report)), None)


def verified_report(directory, report, row):
    """Validate from installed files using the same native layout check as a manual import."""
    if not directory or report.get('metadata', {}).get('status') != 'valid_header':
        raise ValueError(NO_MATCH)
    path = Path(directory)
    found = match_approval(row['build'], path / 'GameAssembly.dll', game_files(report))
    if not found:
        raise ValueError(NO_MATCH)
    if 'camp' in row:
        with GameEntryEvidence(path, CAMP_ENTRY) as image:
            if image.camp_proof(row['camp']['rva']) != row['camp']:
                raise ValueError('本机校验未通过。')
    compatible = {**report['compatibility'], 'recognized': True, 'verified': True,
                  'binding_family': found['id'], 'profile': found['id'], 'automatic': True,
                  'rule_set': found['rule_set'], 'verification_scope': found['verification_scope'],
                  'approval': found['approval'], 'official_revision': row['revision'],
                  'message': '已匹配官方规则。'}
    bundled = binding_profile(found['id'])
    version = bundled['version'] if bundled and bundled['sha256'] == found['sha256'] else found['version']
    return {**report, 'compatibility': compatible, 'game_version': version,
            'build_checks': dict.fromkeys(found['sha256'], True)}


def validate_live_camp(plan, base, read):
    if plan is None or plan.camp is None:
        return True
    proof = plan.camp
    for position, count, digest in ((proof['rva'], CONTRACTS['camp']['size'], proof['sha256']),
                                    (proof['callee_rva'], recipes()[CAMP_CALLEE]['span'], proof['callee_sha256'])):
        data = read(base + position, count) if base else None
        if not data or len(data) != count or sha256(data).hexdigest() != digest:
            return False
    return True


def _edition(envelope):
    feed = envelope['feed']
    return feed['edition'], sha256(canonical(feed)).hexdigest()


def _authenticate(envelope):
    return decode(json.dumps(envelope, ensure_ascii=True, separators=(',', ':')).encode('ascii'))


class OfficialRules:
    def __init__(self, data_directory):
        self.profile = Path(data_directory)
        self.path = self.profile / 'game-adaptation' / 'official-rules.json'
        self.lock = RLock()

    def _read(self):
        saved = _read_json(self.path, 5 * 1024 * 1024) or {}
        if (saved.get('schema') == 1 and isinstance(saved.get('builds'), dict)
                and isinstance(saved.get('events'), list)):
            return saved
        return {'schema': 1, 'edition': 0, 'catalog_digest': '', 'builds': {}, 'events': []}

    def _save(self, state):
        _write_json(self.path, state)

    @staticmethod
    def _log(state, status, detail, revision=None, build=None):
        results = state['events']
        row = {'status': status, 'detail': detail, 'revision': revision, 'build': build}
        if results and all(results[-1].get(k) == v for k, v in row.items()):
            return False
        results.append({**row, 'at': _utc()})
        del results[:-32]
        return True

    def note(self, status, detail, revision=None, build=None):
        with self.lock:
            saved = self._read()
            if self._log(saved, status, detail, revision, build):
                self._save(saved)

    def check(self, directory, collector, *, download=fetch_latest):
        envelope, sources, errors = download()
        if envelope is None:
            detail = ' · '.join(f'{name} {error}' for name, error in errors.items())
            self.note('failed', detail)
            return RuleCheck('暂时无法检查官方规则。')
        edition, digest = _edition(envelope)
        with self.lock:
            state = self._read()
            if (edition < state['edition']
                    or (edition == state['edition'] and digest != state['catalog_digest'])):
                note = '来源仍在返回旧规则，或者同版规则不一致。'
                if self._log(state, 'failed', note, edition):
                    self._save(state)
                return RuleCheck(note)
            if edition > state['edition']:
                state.update(edition=edition, catalog_digest=digest)
                self._save(state)
        if not directory:
            return RuleCheck('请先在游戏适配里选好游戏目录。')
        try:
            report = collector.collect(directory)
            row = target_row(envelope, report)
            if row is None:
                return RuleCheck('当前游戏没有新的官方规则。')
            key = target_key(report)
            with self.lock:
                slot = self._read()['builds'].get(key, {})
                if row['revision'] <= slot.get('accepted', 0):
                    return RuleCheck('当前游戏没有新的官方规则。')
            verified_report(directory, report, row)
        except READ_ERRORS as error:
            self.note('failed', str(error) if type(error) is ValueError else NO_MATCH, edition)
            return RuleCheck('官方规则未能通过本机校验。')
        return RuleCheck('找到了适合当前游戏的新规则。', RuleOffer(envelope, row, sources))

    def queue(self, offer, directory, collector):
        # Wait until consent, and check again in case Steam updated while the prompt was open.
        envelope = _authenticate(offer.envelope)
        try:
            report = collector.collect(directory, force=True)
            row = target_row(envelope, report)
            if row != offer.row:
                raise ValueError(NO_MATCH)
            verified_report(directory, report, row)
        except READ_ERRORS as error:
            self.note('failed', NO_MATCH, offer.revision, offer.row['build']['steam_build'])
            raise ValueError(NO_MATCH) from error
        key = target_key(report)
        with self.lock:
            state = self._read()
            edition, digest = _edition(envelope)
            if edition != state['edition'] or digest != state['catalog_digest']:
                raise ValueError('规则已更新。请再检查一次。')
            builds = state['builds']
            slot = builds.pop(key, {'active': 0, 'accepted': 0, 'versions': {},
                                    'build': row['build']['steam_build']})
            if row['revision'] <= slot['accepted']:
                raise ValueError('这份规则已经保存。')
            slot['versions'][str(row['revision'])] = envelope
            slot.update(pending=row['revision'], accepted=row['revision'])
            # Keep the current and previous choices when trimming the rollback list.
            keep = {str(slot.get(part)) for part in ('active', 'previous', 'pending')}
            for version in sorted(slot['versions'], key=int)[:-6]:
                if version not in keep:
                    del slot['versions'][version]
            builds[key] = slot
            while len(builds) > 8:
                oldest = next(iter(builds))
                del builds[oldest]
            self._log(state, 'queued', '下次连接游戏时使用。', row['revision'], slot['build'])
            self._save(state)

    def summary(self):
        with self.lock:
            state = self._read()
        return tuple(state['builds'].items()), tuple(reversed(state['events']))

    def restore(self, key, revision):
        with self.lock:
            state = self._read()
            slot = state['builds'].get(key)
            if not slot or (revision and str(revision) not in slot['versions']):
                raise ValueError('找不到这份规则。')
            slot['pending'] = revision
            self._log(state, 'queued', '下次连接游戏时切换规则。', revision, slot['build'])
            self._save(state)

    def _verified_selection(self, slot, revision, directory, report):
        envelope = _authenticate(slot['versions'][str(revision)])
        row = target_row(envelope, report)
        if row is None or row['revision'] != revision:
            raise ValueError(NO_MATCH)
        return verified_report(directory, report, row), row.get('camp')

    def inspection_report(self, directory, report):
        """Read the player's selection without committing a pending switch or rollback."""
        if report.get('compatibility', {}).get('verified') or not self.path.is_file():
            return report
        key = target_key(report)
        with self.lock:
            slot = self._read()['builds'].get(key)
        if slot and (revision := slot.get('pending', slot['active'])):
            try:
                checked, _ = self._verified_selection(slot, revision, directory, report)
                return checked
            except READ_ERRORS:
                pass
        return report

    def prepare_connection(self, directory, report):
        key = target_key(report)
        if key is None or not self.path.is_file():
            return None
        # The only fallbacks are the active choice and its predecessor.
        for _ in range(3):
            with self.lock:
                slot = self._read()['builds'].get(key)
            if not slot:
                return None
            use_pending = 'pending' in slot
            revision = slot['pending'] if use_pending else slot['active']
            if not revision:
                return RuleConnection(key, revision, True, report) if use_pending else None
            try:
                verified, camp = self._verified_selection(slot, revision, directory, report)
            except READ_ERRORS:
                self.settle(RuleConnection(key, revision, use_pending, report), False, NO_MATCH)
            else:
                return RuleConnection(key, revision, use_pending, verified, camp)
        return None

    def settle(self, plan, okay, detail=''):
        if plan is None or (okay and not plan.pending):
            return
        with self.lock:
            state = self._read()
            slot = state['builds'].get(plan.key)
            flag = 'pending' if plan.pending else 'active'
            if slot is None or slot.get(flag) != plan.revision:
                return
            if plan.pending:
                del slot['pending']
                if okay and slot['active'] != plan.revision:
                    slot['previous'], slot['active'] = slot['active'], plan.revision
            elif not okay:
                slot['active'] = slot.pop('previous', 0)
            self._log(state, 'applied' if okay else 'failed',
                      detail or '已在本次连接中切换规则。', plan.revision, slot['build'])
            self._save(state)
