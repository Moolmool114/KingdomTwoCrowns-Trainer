import hashlib
import io
import json
import struct
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

import game_adaptation_discovery as discovery
import game_entry_evidence as local_evidence
import game_entry_search as search_planner
from game_adaptation import AdaptationHistory, verified_rule
from game_entry_evidence import CAMP_ENTRY, CORE_GAME_FILES
from game_entry_search import EntryInvestigation


CONTEXT = {'action': 'context'}
RELOCATIONS = {'action': 'search', 'mode': 'relocations'}
REFERENCES = {'action': 'search', 'mode': 'references'}
DEPENDENCIES = {'action': 'dependencies'}
CHECK_BUILD = {'action': 'diagnostic', 'part': 'build'}
COMPARE = {'action': 'compare', 'candidate': 'c1'}
SUBMIT = {'action': 'submit', 'candidate': 'c1'}
STOP = {'action': 'stop'}
STEPS = [DEPENDENCIES, COMPARE, SUBMIT]
LOCAL_PREP = ['context', 'search', 'search']
API = {'key': 'fixture-key', 'endpoint': 'https://api.deepseek.com', 'model': 'deepseek-flash'}


class Evidence:
    def __init__(self, proof, matches=(71,), hints=(), symbol=CAMP_ENTRY):
        self.symbol = symbol
        self.proof = proof
        self.matches = matches
        self.hints = hints

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def context(self, state):
        return {'entry': self.symbol, 'initial_local_check': state}

    def locations(self, entry, strategy):
        assert entry == self.symbol and strategy in ('exact', 'relocations')
        return () if strategy == 'exact' else tuple((address, False) for address in self.matches)

    def reference_candidates(self, cancelled=None):
        return tuple((address, False) for address in self.hints), False

    def reference_facts(self, address):
        assert address in self.hints
        return {'evidence': 'reference_layout_only'}

    def facts(self, address, exact):
        assert address in self.matches and not exact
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
        command = self.commands.pop(0)
        if isinstance(command, Exception):
            raise command
        message = {'content': json.dumps(command)}
        return io.BytesIO(json.dumps({'choices': [{'message': message}]}).encode())


def prepare(tmp_path, monkeypatch, *, trusted=True, final_proof=True, matches=(71,), hints=(), entry=CAMP_ENTRY):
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
             'entries': [{'symbol': entry, 'state': 'body_changed_or_missing'}]}
    history = AdaptationHistory(tmp_path)
    previous = verified_rule(original)
    first = history.begin(None, source_build='old', provider='local')
    history.complete(first, 'matched', report=original)
    history.choose(first, 'result', original)
    monkeypatch.setattr(discovery, 'check_installation', lambda *_, **__: (latest, check))
    proof = {'entry': CAMP_ENTRY, 'rva': 71, 'sha256': 'fixture'}
    views = iter((Evidence(proof, matches, hints, entry), Evidence(proof if final_proof else None, matches, hints, entry)))
    monkeypatch.setattr(discovery, 'GameEntryEvidence', lambda *_: next(views))
    return game, history, latest, previous


def run(game, history, previous, commands=STEPS, *, entry=CAMP_ENTRY):
    replies = Replies(commands, history, previous)
    record = discovery.discover_entry(history, game, None, entry=entry, active=previous,
                                      source_build='fixture', provider='DeepSeek', api=API, opener=replies)
    return record, replies.calls


def test_successful_search_reads_each_result_and_selects_only_after_local_verification(tmp_path, monkeypatch):
    game, history, new, previous = prepare(tmp_path, monkeypatch)
    record, requests = run(game, history, previous)
    assert record['status'] == 'matched' and record['previous'] == previous
    assert record['investigation']['requests'] == 3
    assert [row['action'] for row in record['investigation']['steps']] == [
        *LOCAL_PREP, 'dependencies', 'compare', 'validation', 'submit']
    assert 'named_removal_call_matches' in requests[-1][-1]['content']
    assert record['investigation']['search']['end'] == 'model_proposal'
    assert history.selection_for(new)['record_id'] == record['id']
    assert history.entry_rule_for(new, CAMP_ENTRY) == record['result']['entry_rule']
    different_file = {'files': {**new['files'], 'GameAssembly.dll': {'sha256': 'different'}},
                      'compatibility': new['compatibility']}
    assert history.entry_rule_for(different_file, CAMP_ENTRY) is None
    with pytest.raises(ValueError):
        history.choose(record['id'], 'result', different_file)


@pytest.mark.parametrize('options, extra_checks, validation', [
    ({'trusted': False}, [CHECK_BUILD], 'needs_base_rules'),
    ({'final_proof': False}, [], 'rejected'),
])
def test_failed_local_verification_keeps_original_selection_and_steps(tmp_path, monkeypatch, options, extra_checks, validation):
    game, history, _, previous = prepare(tmp_path, monkeypatch, **options)
    active = history.selection.read_bytes()
    commands = [DEPENDENCIES, *extra_checks, COMPARE, SUBMIT, REFERENCES]
    record, requests = run(game, history, previous, commands)
    assert len(requests) == len(commands) and record['status'] == 'waiting_evidence'
    assert record['investigation']['validation'] == validation
    assert record['investigation']['search']['routes'][-1]['mode'] == 'references'
    assert record['result'] is None and record['previous'] == previous
    assert AdaptationHistory(tmp_path).get(record['id']) == record
    assert history.selection.read_bytes() == active


def test_model_cannot_submit_unseen_or_unreviewed_addresses():
    work = EntryInvestigation(Evidence(None), 'body_changed_or_missing')
    assert 'error' in work.dispatch({'action': 'submit', 'candidate': 'c1'})
    assert 'error' in work.dispatch(RELOCATIONS)
    work.dispatch(CONTEXT)
    work.dispatch(RELOCATIONS)
    assert 'error' in work.dispatch({'action': 'submit', 'candidate': 'c1'})
    assert 'error' in work.dispatch({'action': 'compare', 'candidate': '../../GameAssembly.dll'})
    assert work.proposal is None and work.end is None


def test_invalid_model_reply_does_not_interrupt_local_verification(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch)
    record, requests = run(game, history, previous, ({'action': 'shell', 'program': 'forbidden'}, COMPARE, SUBMIT))
    assert len(requests) == 3 and record['status'] == 'matched'
    assert [row['action'] for row in record['investigation']['steps']] == [
        *LOCAL_PREP, 'dependencies', 'compare', 'validation', 'submit']


def test_a_model_stop_cannot_skip_candidate_review_and_local_validation(tmp_path, monkeypatch):
    game, history, current, previous = prepare(tmp_path, monkeypatch)
    record, requests = run(game, history, previous, [STOP] * 3)
    assert len(requests) == 3 and 'named_removal_call_matches' in requests[-1][-1]['content']
    assert [row['action'] for row in record['investigation']['steps']] == [
        *LOCAL_PREP, 'stop', 'dependencies', 'stop', 'compare', 'stop', 'validation', 'submit']
    assert record['investigation']['search']['end'] == 'local_proposal'
    assert history.entry_rule_for(current, CAMP_ENTRY) == record['result']['entry_rule']


def test_repeating_the_same_check_works_through_all_available_candidates(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch, matches=(71, 72), hints=(71, 74))
    selection = history.selection.read_bytes()
    record, requests = run(game, history, previous, [RELOCATIONS] * 4)
    assert len(requests) == 4 and record['status'] == 'waiting_evidence'
    search = record['investigation']['search']
    assert record['investigation']['validation'] == 'ambiguous' and search['checked_candidates'] == 3
    assert [route['mode'] for route in search['routes']] == ['exact', 'relocations', 'references']
    assert record['result'] is None and history.selection.read_bytes() == selection


def test_structure_only_leads_are_recorded_but_cannot_install_rules(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch, matches=(), hints=(74,))
    selection = history.selection.read_bytes()
    record, requests = run(game, history, previous, [DEPENDENCIES, COMPARE])
    assert len(requests) == 2 and record['status'] == 'waiting_evidence'
    assert record['investigation']['validation'] == 'review_only' and record['suggestions'] == []
    assert record['result'] is None and history.selection.read_bytes() == selection


def test_search_without_candidates_checks_all_routes_without_billing_the_provider(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch, matches=())
    record, requests = run(game, history, previous, [])
    assert not requests and not record['ai_called'] and record['status'] == 'waiting_evidence'
    assert record['investigation']['validation'] == 'no_candidate'
    assert record['investigation']['search']['model_end'] == 'no_candidates'


def test_transient_service_failure_retries_once(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch)
    record, requests = run(game, history, previous, (TimeoutError(), *STEPS))
    assert len(requests) == 4 and record['status'] == 'matched'


def test_invalid_credentials_still_finish_local_checks_without_replacing_rules(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch, final_proof=False)
    selection = history.selection.read_bytes()
    record, requests = run(game, history, previous, [HTTPError(API['endpoint'], 401, 'failure', {}, None)])
    search = record['investigation']['search']
    assert len(requests) == 1 and record['status'] == 'waiting_evidence'
    assert search['model_end'] == 'service_error' and search['model_error']
    assert search['checked_candidates'] == 1
    assert search['verification'] == [{'id': 'c1', 'verdict': 'rejected'}]
    assert history.selection.read_bytes() == selection


def test_request_budget_finishes_local_checks_and_keeps_the_actual_end_reason(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch, final_proof=False)
    active = history.selection.read_bytes()
    monkeypatch.setattr(search_planner, 'MAX_ROUNDS', 2)
    record, requests = run(game, history, previous, STEPS[:2])
    assert len(requests) == 2 and record['status'] == 'waiting_evidence'
    search = record['investigation']['search']
    assert search['model_end'] == 'request_limit' and search['checked_candidates'] == 1
    assert history.selection.read_bytes() == active


def test_pikeman_quick_search_continues_after_the_candidate_fails_to_supply_a_rule(tmp_path, monkeypatch):
    entry = 'Pikeman.DecrementPikeUses'
    game, history, _, previous = prepare(tmp_path, monkeypatch, trusted=False, hints=(83,), entry=entry)
    selected = history.selection.read_bytes()
    record, requests = run(game, history, previous, [COMPARE, SUBMIT, SUBMIT, SUBMIT, STOP, STOP], entry=entry)
    assert len(requests) == 6 and record['status'] == 'waiting_evidence'
    log = record['investigation']
    assert log['validation'] == 'needs_feature_and_base' and record['candidate_status'] == {entry: 'match'}
    assert log['search']['checked_candidates'] == 2 and log['search']['routes'][-1]['mode'] == 'references'
    assert record['result'] is None and history.selection.read_bytes() == selected


@pytest.mark.parametrize('size', (32, 37))
def test_reference_route_can_find_changed_code_without_making_it_an_exact_match(tmp_path, monkeypatch, size):
    expected = b'\x00' * 32
    moved = b'\x00' * 20 + b'\xff' * 12
    references = [(offset, 4, offset + 4, '.text') for offset in (0, 4, 8, 12)]
    recipe = {'span': 32, 'rva': 10, 'tail_size': 0, 'tail_sha256': hashlib.sha256(b'').hexdigest(),
              'normalized': hashlib.sha256(expected).hexdigest(), 'sha256': hashlib.sha256(expected).hexdigest(),
              'references': references}
    monkeypatch.setattr(local_evidence, 'recipes', lambda: {CAMP_ENTRY: recipe})
    section = SimpleNamespace(Characteristics=0x20000000, Name=b'.text\0\0\0')
    evidence = local_evidence.GameEntryEvidence(tmp_path, CAMP_ENTRY)
    table = struct.pack('<III', 100, 100 + size, 300)
    evidence.function_table = (300, len(table))
    evidence.image = SimpleNamespace(get_section_by_rva=lambda rva: section if 100 <= rva <= 132 else None,
                                    get_data=lambda rva, length: (table if rva == 300 else moved)[:length])
    evidence.index = {32: {100} if size == 32 else set()}
    assert evidence.locations(CAMP_ENTRY, 'exact') == evidence.locations(CAMP_ENTRY, 'relocations') == ()
    assert evidence.reference_candidates() == (((100, False),), False)


def test_stopping_a_search_preserves_the_rules_and_writes_a_history_record(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch)
    selection = history.selection.read_bytes()
    replies = Replies(STEPS, history, previous)
    record = discovery.discover_entry(history, game, None, entry=CAMP_ENTRY, active=previous,
                                      source_build='fixture', provider='DeepSeek', api=API, opener=replies,
                                      cancelled=lambda: len(replies.calls) == 1)
    assert record['status'] == 'cancelled' and record['result'] is None
    assert history.selection.read_bytes() == selection
    assert record['investigation']['requests'] == 1


def test_verified_result_does_not_replace_a_rule_selected_during_the_search(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch)
    record = discovery.discover_entry(history, game, None, entry=CAMP_ENTRY, active=previous,
                                      source_build='fixture', provider='DeepSeek', api=API,
                                      opener=Replies(STEPS, history, previous),
                                      progress=lambda stage, _: history.use_automatic() if stage == 'validate' else None)
    assert record['status'] == 'matched' and history.selected() is None
