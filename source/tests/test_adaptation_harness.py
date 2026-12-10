import hashlib
import io
import json
import struct
from urllib.error import HTTPError

import pytest

from game_adaptation import AdaptationHistory, verified_rule
import game_adaptation_discovery as discovery
import game_adaptation_harness as harness
import game_entry_search as search
from game_adaptation_metadata import metadata_names
from game_entry_evidence import CAMP_ENTRY, CORE_GAME_FILES, ENTRY_LABELS
from game_interface_status import BASE, interface_rows
from game_update_check import RUNTIME_EXPORTS
from test_game_entry_discovery import API, Evidence, prepare


def response(*items):
    return {'object': 'response', 'status': 'completed', 'output': list(items)}


def action(name, id_, **arguments):
    return {'type': 'function_call', 'call_id': id_, 'name': name, 'arguments': json.dumps(arguments)}


ADVICE = {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'I would stop here.'}]}
REASONING = {'type': 'reasoning', 'content': [{'type': 'reasoning_text', 'text': 'private provider continuity'}]}


class Responses:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.requests = []

    def open(self, request, *, timeout):
        assert 0 < timeout <= 60
        payload = json.loads(request.data)
        assert API['key'] not in request.data.decode()
        self.requests.append((request.full_url, payload))
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(json.dumps(reply).encode())


def run(game, history, previous, provider, entry=CAMP_ENTRY, *, deep=True):
    return discovery.discover_entry(history, game, None, entry=entry, active=previous, source_build='R157',
                                    provider='DeepSeek', api=API, opener=provider, deep=deep)


def test_tool_rounds_keep_reasoning_and_results_in_same_session_and_continue_after_rejection(tmp_path, monkeypatch):
    game, history, _, prev = prepare(tmp_path, monkeypatch, final_proof=False, hints=(83,))
    selected = history.selection.read_bytes()
    provider = Responses([response(ADVICE), response(REASONING, action('compare_candidate', 'compare', candidate='c1')),
                          response(action('submit_candidate', 'submit', candidate='c1')),
                          response(action('search_entry', 'references', mode='references')), response(ADVICE)])
    record = run(game, history, prev, provider)
    assert record['status'] == 'waiting_evidence' and history.selection.read_bytes() == selected
    log = record['investigation']
    assert log['requests'] == 5 and log['search']['checked_candidates'] == 2 and log['search']['protocol'] == 'responses'
    assert log['validation'] == 'rejected'
    assert 'private provider continuity' not in json.dumps(record)
    assert all(url == 'https://api.deepseek.com/responses' for url, _ in provider.requests)
    payload = provider.requests[2][1]
    assert payload['store'] is False and payload['reasoning'] == {'effort': 'high'}
    assert REASONING in payload['input']
    assert any(row.get('call_id') == 'compare' and row['type'] == 'function_call_output' for row in payload['input'])
    after_reject = provider.requests[3][1]['input']
    assert {'id': 'c1', 'verdict': 'rejected'} in [json.loads(row['output']) for row in after_reject
                                                  if row['type'] == 'function_call_output']


def test_early_answers_cannot_prevent_local_verified_repair(tmp_path, monkeypatch):
    game, history, current, prev = prepare(tmp_path, monkeypatch)
    provider = Responses([response(ADVICE)] * 3)
    record = run(game, history, prev, provider)
    assert record['status'] == 'matched' and record['investigation']['requests'] == 3
    assert record['investigation']['search']['end'] == 'local_proposal'
    assert history.entry_rule_for(current, CAMP_ENTRY) == record['result']['entry_rule']


@pytest.mark.parametrize('unauthorized', [False, True])
def test_remote_stop_cannot_skip_the_remaining_local_checks(tmp_path, monkeypatch, unauthorized):
    game, history, _, previous = prepare(tmp_path, monkeypatch, final_proof=False, hints=(83, 87))
    selected = history.selection.read_bytes()
    monkeypatch.setattr(search, 'DEEP_ROUNDS', 1)
    reply = HTTPError('https://api.deepseek.com/responses', 401, 'auth', {}, None) if unauthorized else response(ADVICE)
    record = run(game, history, previous, Responses([reply]))
    log = record['investigation']
    assert log['requests'] == 1 and log['search']['checked_candidates'] == 3
    assert log['validation'] == 'rejected' and record['status'] == 'waiting_evidence'
    assert [route['mode'] for route in log['search']['routes']] == ['exact', 'relocations', 'references']
    assert log['search']['model_end'] == ('service_error' if unauthorized else 'request_limit')
    assert ('model_error' in log['search']) == unauthorized
    assert history.selection.read_bytes() == selected


def test_structural_lead_remains_pending_without_a_verified_match(tmp_path, monkeypatch):
    game, history, _, previous = prepare(tmp_path, monkeypatch, matches=(), hints=(83,))
    provider = Responses([response(ADVICE)] * 3)
    record = run(game, history, previous, provider)
    assert record['status'] == 'waiting_evidence' and record['result'] is None
    assert record['investigation']['validation'] == 'review_only'


def test_incompatible_responses_endpoint_still_finishes_a_deep_check(tmp_path, monkeypatch):
    game, history, _, prev = prepare(tmp_path, monkeypatch)
    error = HTTPError('https://api.deepseek.com/responses', 404, 'missing', {}, None)
    chat = {'choices': [{'message': {'content': '{"action":"stop"}'}}]}
    provider = Responses([error, chat, chat, chat])
    record = run(game, history, prev, provider)
    assert record['status'] == 'matched'
    assert record['investigation']['search']['protocol'] == 'chat_fallback'
    assert len(provider.requests) == 4 and provider.requests[-1][0].endswith('/chat/completions')


def test_reasoning_output_limit_retries_with_a_larger_allowance(tmp_path, monkeypatch):
    game, history, _, prev = prepare(tmp_path, monkeypatch)
    provider = Responses([{'status': 'incomplete', 'incomplete_details': {'reason': 'max_output_tokens'}},
                          response(ADVICE), response(ADVICE), response(ADVICE)])
    record = run(game, history, prev, provider)
    assert record['status'] == 'matched'
    assert [payload['max_output_tokens'] for _, payload in provider.requests] == [4096, 8192, 8192, 8192]


def test_hud_diagnosis_checks_names_without_creating_or_choosing_a_rule(tmp_path, monkeypatch):
    path = tmp_path / CORE_GAME_FILES[-1]
    path.parent.mkdir(parents=True)
    table = b'\0Game\0Kingdom\0_mainCamera\0playerOne\0mainCameraAlias\0'
    path.write_bytes(struct.pack('<8I', 0xFAB11BAF, 31, 32, 0, 32, 0, 32, len(table)) + table)
    assert metadata_names(tmp_path, ('_mainCamera', 'CameraAlias')) == {
        'status': 'checked', 'present': ['_mainCamera'], 'missing': ['CameraAlias']}
    hashes = {}
    for name in CORE_GAME_FILES:
        item = tmp_path / name
        if not item.exists():
            item.write_bytes(b'fixture')
        hashes[name] = {'sha256': hashlib.sha256(item.read_bytes()).hexdigest()}
    report = {'files': hashes, 'compatibility': {'verified': True, 'rule_set': 'game247',
                                                'binding_family': 'ktc-game247-original'}}
    check = {'status': 'unverified', 'runtime_exports': {'il2cpp_domain_get': True, 'il2cpp_runtime_invoke': False}}
    monkeypatch.setattr(discovery, 'check_installation', lambda *_, **__: (report, check))
    monkeypatch.setattr(discovery, 'GameEntryEvidence', lambda *_: pytest.fail('Diagnosing names cannot load candidate code'))
    history = AdaptationHistory(tmp_path)
    old = history.begin(None, source_build='R157', provider='local')
    history.complete(old, 'matched', report=report)
    history.choose(old, 'result', report)
    selection = history.selection.read_bytes()
    provider = Responses([response(action('check_dependencies', 'deps')), response(action('check_rule', 'build', part='build'))])
    record = run(tmp_path, history, verified_rule(report), provider, 'hud:camera')
    deps = record['investigation']['search']['dependencies']
    assert sorted(deps['metadata']['present']) == ['Game', 'Kingdom', '_mainCamera', 'playerOne']
    assert deps['exports']['il2cpp_runtime_invoke'] is False
    assert record['status'] == 'waiting_evidence' and record['result'] is None
    assert history.selection.read_bytes() == selection
    kinds = {entry.key: method for entry, _, method in interface_rows(deep=True)}
    assert kinds['hud:camera'] == 'diagnose' and kinds['core:13'] == ''


@pytest.mark.parametrize('deep', (False, True))
def test_base_row_uses_the_whole_queue_in_either_mode(deep):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from crownwatch_ui.adaptation_page import AdaptationPage

    page = SimpleNamespace(job=None, interfaces=SimpleNamespace(deep=deep), start_batch_ai=Mock())
    AdaptationPage.start_ai_for(page, BASE)
    page.start_batch_ai.assert_called_once_with()


@pytest.mark.parametrize('deep', (False, True))
def test_base_runs_all_fixed_checks_without_spending_requests(tmp_path, monkeypatch, deep):
    game, history, original, previous = prepare(tmp_path, monkeypatch)
    report = {**original, 'compatibility': {'verified': False},
              'build_checks': dict(zip(CORE_GAME_FILES, (False, True, False)))}
    check = {'status': 'unverified', 'runtime_exports': {RUNTIME_EXPORTS[0]: True, RUNTIME_EXPORTS[1]: False},
             'entries': [{'symbol': CAMP_ENTRY, 'state': 'moved_exact'},
                         {'symbol': 'Banker.Payout', 'state': 'body_changed_or_missing'}]}
    monkeypatch.setattr(discovery, 'check_installation', lambda *_, **__: (report, check))
    selection = history.selection.read_bytes()
    stop = response(ADVICE) if deep else {'choices': [{'message': {'content': '{"action":"stop"}'}}]}
    provider = Responses([stop] * 3)
    record = run(game, history, previous, provider, BASE, deep=deep)
    log = record['investigation']
    assert record['status'] == 'waiting_evidence' and log['validation'] == 'missing_base_rules'
    assert log['search']['checked_steps'] == 3
    assert log['requests'] == 0 and not provider.requests
    assert log['search']['rule_checks']['build']['reference_matches'] == [False, True, False]
    assert log['search']['rule_checks']['coverage']['moved'] == 1
    assert len(log['search']['dependencies']['exports']) == len(RUNTIME_EXPORTS)
    assert history.selection.read_bytes() == selection
    assert dict((entry.key, action) for entry, _, action in interface_rows(record, deep=deep))[BASE] == 'diagnose'


def test_base_already_verified_locally_does_not_bill_provider(tmp_path, monkeypatch):
    game, history, report, previous = prepare(tmp_path, monkeypatch)
    provider = Responses([])
    record = run(game, history, previous, provider, BASE)
    assert record['status'] == 'matched' and history.selection_for(report)
    assert record['investigation']['search']['end'] == 'base_verified'
    assert not provider.requests


@pytest.mark.parametrize('deep', (False, True))
def test_blocked_batch_checks_hud_treasury_and_workshop_without_billing_for_fixed_checks(tmp_path, monkeypatch, deep):
    game, history, original, previous = prepare(tmp_path, monkeypatch)
    raw_names = b'\0Game\0Kingdom\0_mainCamera\0Banker\0DebugTools\0SpawnPrefab\0'
    metadata = game / CORE_GAME_FILES[-1]
    metadata.write_bytes(struct.pack('<8I', 0xFAB11BAF, 31, 32, 0, 32, 0, 32, len(raw_names)) + raw_names)
    report = {**original, 'compatibility': {'verified': False}, 'files': {**original['files'],
              CORE_GAME_FILES[-1]: {'sha256': hashlib.sha256(metadata.read_bytes()).hexdigest()}}}
    absent = {'Banker.Payout', 'DebugTools.SpawnPrefab'}
    entries = [{'symbol': key, 'state': 'moved_exact' if key in absent else 'same_address'}
               for key in ENTRY_LABELS]
    check = {'status': 'unverified', 'entries': entries, 'inspection': {'status': 'unverified'}}
    monkeypatch.setattr(discovery, 'check_installation', lambda *_, **__: (report, check))
    monkeypatch.setattr(discovery, 'GameEntryEvidence', lambda _, key: Evidence(None, symbol=key))
    monkeypatch.setattr(discovery, 'DEEP_ROUNDS' if deep else 'MAX_ROUNDS', 1)
    selection = history.selection.read_bytes()
    stop = response(ADVICE) if deep else {'choices': [{'message': {'content': '{"action":"stop"}'}}]}
    provider = Responses([stop])
    progress = []
    def official_check(folder, collector):
        assert folder == game
        if deep:
            raise OSError('offline fixture')
        return '当前游戏没有新的官方规则。'

    record = discovery.discover_batch(history, game, None, active=previous, source_build='R157', provider='DeepSeek',
                                      api=API, opener=provider, deep=deep, progress=lambda *args: progress.append(args),
                                      official_check=official_check)
    log = record['investigation']
    assert list(log['batch']['searches'])[0] == BASE
    assert set(log['batch']['searches']) == {BASE, *absent}
    assert all(log['batch']['searches'][key]['validation'] == 'needs_feature_and_base' for key in absent)
    assert log['batch']['sources']['hud:camera'][0] == 3
    assert log['batch']['sources']['runtime:treasury'][0] == 1
    assert log['batch']['sources']['runtime:workshop'][0] == 1
    assert 'core:11' in log['batch']['no_offline_check']
    states = {entry.key: state for entry, state, _ in interface_rows(record, deep=deep)}
    assert all(states[key] == 'located' for key in absent) and states['hud:camera'] == 'blocked'
    assert len(provider.requests) == log['requests'] == 0
    assert len(log['batch']['items']) == log['batch']['unconfirmed']
    assert log['batch']['items']['hud:camera'] == 'dependencies'
    assert log['batch']['items']['core:11'] == 'runtime_check'
    assert log['batch']['official_rule'] == ('暂时无法检查官方规则。' if deep else '当前游戏没有新的官方规则。')
    assert {item[-1] for item in progress} == {0, 1, 2, 3}
    assert record['status'] == 'waiting_evidence' and history.page()[0][0] == record
    assert history.selection.read_bytes() == selection


def test_known_relocation_still_validates_and_selects_missing_feature_rule(tmp_path, monkeypatch):
    game, history, report, previous = prepare(tmp_path, monkeypatch)
    entries = [{'symbol': key, 'state': 'moved_exact' if key == CAMP_ENTRY else 'same_address'} for key in ENTRY_LABELS]
    check = {'status': 'compatible', 'entries': entries,
             'inspection': {'status': 'compatible', 'expected_relocations': [CAMP_ENTRY]}}
    monkeypatch.setattr(discovery, 'check_installation', lambda *_, **__: (report, check))
    model = Responses([response(ADVICE)] * 8)
    record = discovery.discover_batch(history, game, None, active=previous, source_build='R157', provider='test',
                                      api=API, opener=model, deep=True)
    assert record['investigation']['batch']['searches'][CAMP_ENTRY]['status'] == 'matched'
    assert history.entry_rule_for(report, CAMP_ENTRY)['entry'] == CAMP_ENTRY
    second = discovery.discover_batch(history, game, None, active=history.saved_rule(), source_build='R157',
                                      provider='test', api=API, opener=Responses([]), deep=True)
    assert CAMP_ENTRY not in second['investigation']['batch']['searches']
    assert second['investigation']['requests'] == 0


def test_context_reset_reseeds_completed_evidence_without_exposing_reasoning(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, 'CONTEXT_BYTES', 1)
    provider = Responses([response(REASONING, action('check_dependencies', 'same')), response(ADVICE)])
    session = harness.ResponsesSession(provider, 'https://api.deepseek.com/responses', API['key'], API['model'])
    from time import monotonic
    deadline = monotonic() + 10
    call, _ = session.turn(deadline, {'next': 'dependencies'}, '')[0]
    session.answer(call, {'available': True})
    session.turn(deadline, {'next': 'compare', 'dependencies': {'available': True}}, 'continue')
    assert session.compactions == 1
    newer = provider.requests[-1][1]['input']
    assert newer == [{'type': 'message', 'role': 'user', 'content': '{"next": "compare", "dependencies": {"available": true}}'}]
