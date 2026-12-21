"""User-facing offline examples for the actual decision and history pipeline."""

from game_adaptation import AdaptationHistory, run_attempt, verified_rule
from game_fingerprint import CORE_FILES, SUPPORTED_GAME_RULES


CASES = {
    'verified': '找到能用的新规则',
    'missing': '找不到两个接口',
    'conflict': '电脑查到的和 AI 说的不一样',
    'unapproved': '接口对得上，但缺整套规则',
    'changed': '检查到一半，游戏更新了',
}


def _sample(known, fingerprint):
    compatibility = {'verified': known}
    if known:
        compatibility.update(rule_set=SUPPORTED_GAME_RULES, binding_family='ktc-game247-relocated')
    return {'game_version': '2.4.7', 'compatibility': compatibility,
            'files': {name: {'sha256': fingerprint * 64} for name in CORE_FILES}}


def run_exercise(directory, case):
    history = AdaptationHistory(directory)
    previous = _sample(True, '1')
    setup = history.begin(None, source_build='试一试', provider='练习数据')
    history.complete(setup, 'matched', report=previous)
    history.choose(setup, 'result', previous)
    old_selection = history.selected()
    entries = [dict(symbol='Forest.UpdateRegion', state='moved_exact', observed_rva=12),
               dict(symbol='Banker.Payout', state='same_address', observed_rva=24)]
    if case == 'missing':
        entries[0].update(state='body_changed_or_missing', observed_rva=None)
        entries[1].update(state='ambiguous', observed_rva=None)

    def probe(*, observations=False):
        verified = case == 'verified' and observations
        fingerprint = '3' if case == 'changed' and observations else '2'
        rows = [row.copy() for row in entries]
        if case == 'conflict' and observations:
            rows[0]['observed_rva'] = 18
        return _sample(verified, fingerprint), {'status': 'verified' if verified else 'unverified', 'entries': rows}

    def request(check):
        return [{'symbol': row['symbol'], 'rva': row['observed_rva'], 'next_check': 'metadata_signature'}
                for row in check['entries']]

    record = run_attempt(history, probe, active=verified_rule(previous), source_build='试一试',
                         provider='练习数据', request=request)
    return record, history.selected() != old_selection
