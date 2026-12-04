import hashlib
import io
import json

import pytest

import game_adaptation_discovery as discovery
from game_adaptation import AdaptationHistory, verified_rule
from game_entry_evidence import CAMP_ENTRY, CORE_GAME_FILES
from game_entry_search import EntryInvestigation


STEPS = [{'action': 'context'}, {'action': 'search', 'mode': 'relocations'},
         {'action': 'compare', 'candidate': 'c1'}, {'action': 'submit', 'candidate': 'c1'}]
API = {'key': 'fixture-key', 'endpoint': 'https://api.deepseek.com', 'model': 'deepseek-flash'}


class Evidence:
    def __init__(self, proof):
        self.symbol = CAMP_ENTRY
        self.proof = proof

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def context(self, state):
        return {'entry': self.symbol, 'initial_local_check': state}

    def locations(self, entry, strategy):
        assert entry == self.symbol and strategy == 'relocations'
        return ((71, False),)

    def facts(self, address, exact):
        assert address == 71 and not exact
        return {'named_removal_call_matches': self.proof is not None}

    def camp_proof(self, address):
        return self.proof if address == 71 else None


class Replies:
    def __init__(self, commands, history, previous):
        self.commands = list(commands)
        self.history = history
        self.previous = previous
        self.calls = []

    def open(self, request, *, timeout):
        current = self.history.page()[0][0]
        assert current['status'] == 'running' and current['previous'] == self.previous
        payload = json.loads(request.data)
        assert API['key'] not in request.data.decode('utf-8')
        assert str(self.history.directory.parent) not in request.data.decode('utf-8')
        assert 0 < timeout <= 18
        self.calls.append(payload['messages'])
        message = {'content': json.dumps(self.commands.pop(0))}
        return io.BytesIO(json.dumps({'choices': [{'message': message}]}).encode())


def prepare(tmp_path, monkeypatch, *, trusted=True, final_proof=True):
    game = tmp_path / 'game'
    files = {}
    for name in CORE_GAME_FILES:
        path = game / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = f'fixture {name}'.encode()
        path.write_bytes(raw)
        files[name] = {'sha256': hashlib.sha256(raw).hexdigest()}
    compat = {'verified': True, 'rule_set': 'game247', 'binding_family': 'ktc-game247-original'}
    original = {'compatibility': compat, 'files': files}
    latest = original if trusted else {'compatibility': {'verified': False}, 'files': files}
    check = {'status': 'verified' if trusted else 'unverified',
             'entries': [{'symbol': CAMP_ENTRY, 'state': 'body_changed_or_missing'}]}
    history = AdaptationHistory(tmp_path)
    previous = verified_rule(original)
    first = history.begin(None, source_build='old', provider='local')
    history.complete(first, 'matched', report=original)
    history.choose(first, 'result', original)
    monkeypatch.setattr(discovery, 'check_installation', lambda *_, **__: (latest, check))
    proof = {'entry': CAMP_ENTRY, 'rva': 71, 'sha256': 'fixture'}
    views = iter((Evidence(proof), Evidence(proof if final_proof else None)))
    monkeypatch.setattr(discovery, 'GameEntryEvidence', lambda *_: next(views))
    return game, history, latest, previous


def run(game, history, previous, commands=STEPS):
    replies = Replies(commands, history, previous)
    record = discovery.discover_entry(history, game, None, entry=CAMP_ENTRY, active=previous,
                                      source_build='fixture', provider='DeepSeek', api=API, opener=replies)
    return record, replies.calls


def test_successful_search_reads_each_result_and_selects_only_after_local_verification(tmp_path, monkeypatch):
    game, history, new, previous = prepare(tmp_path, monkeypatch)
    record, requests = run(game, history, previous)
    assert record['status'] == 'matched' and record['previous'] == previous
    assert record['investigation']['requests'] == 4
    assert [row['action'] for row in record['investigation']['steps']] == [row['action'] for row in STEPS]
    assert 'named_removal_call_matches' in requests[-1][-1]['content']
    assert history.selection_for(new)['record_id'] == record['id']
    assert history.entry_rule_for(new, CAMP_ENTRY) == record['result']['entry_rule']
    different_file = {'files': {**new['files'], 'GameAssembly.dll': {'sha256': 'different'}},
                      'compatibility': new['compatibility']}
    assert history.entry_rule_for(different_file, CAMP_ENTRY) is None
    with pytest.raises(ValueError):
        history.choose(record['id'], 'result', different_file)


@pytest.mark.parametrize('options, status, validation', [
    ({'trusted': False}, 'reviewed', 'needs_base_rules'),
    ({'final_proof': False}, 'candidate_rejected', 'rejected'),
])
def test_failed_local_verification_keeps_original_selection_and_steps(tmp_path, monkeypatch, options, status, validation):
    game, history, _, previous = prepare(tmp_path, monkeypatch, **options)
    active = history.selection.read_bytes()
    record, requests = run(game, history, previous)
    assert len(requests) == 4 and record['status'] == status
    assert record['investigation']['validation'] == validation
    assert record['result'] is None and record['previous'] == previous
    assert AdaptationHistory(tmp_path).get(record['id']) == record
    assert history.selection.read_bytes() == active


def test_model_cannot_submit_unseen_or_unreviewed_addresses():
    work = EntryInvestigation(Evidence(None), 'body_changed_or_missing')
    assert 'error' in work.dispatch({'action': 'submit', 'candidate': 'c1'})
    assert 'error' in work.dispatch(STEPS[1])
    work.dispatch(STEPS[0])
    work.dispatch(STEPS[1])
    assert 'error' in work.dispatch({'action': 'submit', 'candidate': 'c1'})
    assert 'error' in work.dispatch({'action': 'compare', 'candidate': '../../GameAssembly.dll'})
    assert work.proposal is None and not work.finished
