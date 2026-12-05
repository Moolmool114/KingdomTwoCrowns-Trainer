import io
import json
import os
from hashlib import file_digest
from pathlib import Path
from time import monotonic

import pytest

from game_adaptation import AdaptationHistory
from game_base_recovery import compare_base, confirm_base, eligible, propose_base
from game_compatibility import CORE_GAME_FILES
from game_entry_evidence import game_files
from game_entry_search import SearchBudget
from game_fingerprint import FingerprintCollector
from game_hud_investigation import investigate_hud


def test_family_must_cover_every_component():
    original = {'components': {'game_code': 'changed', 'metadata': 'same', 'engine': 'same'}}
    other = {'components': {'game_code': 'same', 'metadata': 'changed', 'engine': 'same'}}
    assert not eligible({'a': original, 'b': other})
    assert not eligible({'partial': {'components': {'engine': 'same', 'metadata': 'same'}}})


@pytest.mark.parametrize('content,expected', [('{"family":null}', None), ('```json\n{"family":"existing"}\n```', 'existing')])
def test_nomination_only_accepts_a_family(content, expected):
    class Transport:
        def open(self, req, timeout):
            assert req.full_url == 'https://example.invalid/chat/completions'
            return io.BytesIO(json.dumps({'choices': [{'message': {'content': content}}]}).encode())
    assert propose_base({}, {'endpoint': 'https://example.invalid', 'key': 'test-key', 'model': 'test'}, Transport()) == expected


def test_verified_archive_restores_only_its_own_family(tmp_path):
    family = 'ktc-game247-original'
    archive = os.getenv('CROWNWATCH_ARCHIVE_ORIGINAL')
    if not archive:
        pytest.skip('requires an actual archived game build')
    history = AdaptationHistory(tmp_path)
    collector = FingerprintCollector(tmp_path, recovery_history=history)
    root = Path(archive)
    report = collector.collect(root, force=True)
    assert eligible(compare_base(root, game_files(report))) == [family]
    recovered = confirm_base(root, report, family)
    assert recovered and recovered['compatibility']['base_recovery']
    assert confirm_base(root, report, 'unrecognized') is None
    wrong = dict(report['files'])
    name = CORE_GAME_FILES[0]
    wrong[name] = {**wrong[name], 'sha256': '0' * 64}
    assert confirm_base(root, {**report, 'files': wrong}, family) is None
    ticket = history.begin(None, source_build='source', provider='local')
    receipt = history.complete(ticket, 'matched', report=recovered)
    assert history.choose_if_unchanged(receipt, recovered)
    assert history.selection_for(collector.collect(root, force=True))['family'] == family


def test_historical_altered_assembly_does_not_inherit_metadata_approval(tmp_path):
    # An existing archived negative control has genuine 2.4.8 tables and altered game code.
    archive = os.getenv('CROWNWATCH_ARCHIVE_ALTERED')
    if not archive:
        pytest.skip('requires the archived negative control')
    root = Path(archive)
    report = FingerprintCollector(tmp_path).collect(root, force=True)
    rows = compare_base(root, game_files(report))
    assert rows['ktc-game247-relocated']['components'] == {'game_code': 'changed', 'engine': 'same', 'metadata': 'same'}
    assert not eligible(rows) and confirm_base(root, report, 'ktc-game247-relocated') is None


def test_model_can_follow_hud_declarations_and_cannot_claim_the_wrong_owner():
    archive = os.getenv('CROWNWATCH_ARCHIVE_ORIGINAL')
    if not archive:
        pytest.skip('requires an actual archived game build')
    game = Path(archive)
    with (game / CORE_GAME_FILES[-1]).open('rb') as metadata:
        digest = file_digest(metadata, 'sha256').hexdigest()
    proof = {'role': 'camera', 'type': 'Game', 'member': '_mainCamera'}
    answers = iter([
        {'sources': [proof], 'queries': [{'type': 'Game', 'contains': 'start'}]},
        {'sources': [], 'queries': [{'type': 'Kingdom', 'contains': 'extents'}]},
        {'queries': [], 'sources': [{**proof, 'type': 'Kingdom'}, {**proof, 'offset': 42}]},
    ])
    calls = []
    read_budget = SearchBudget(3, monotonic() + 12)

    class Transport:
        def open(self, req, timeout):
            packet = json.loads(json.loads(req.data)['messages'][1]['content'])
            assert str(game) not in json.dumps(packet)
            if len(calls) == 2:
                assert proof in packet['accepted_sources']
                assert 'OnGameStart' in packet['previous_lookups'][-1]['fields']
            return io.BytesIO(json.dumps({'choices': [{'message': {'content': json.dumps(next(answers))}}]}).encode())

    receipt = {}
    investigate_hud(game, digest, {}, {'endpoint': 'https://example.invalid', 'key': 'test-key', 'model': 'test'},
                    read_budget, receipt, before_request=lambda: calls.append(1),
                    check_cancelled=lambda: None, opener=Transport())
    assert len(calls) == 3 and receipt['checked'] == 5 and receipt['rejected'] == 2
    assert receipt['state'] == 'declarations_found' and proof in receipt['sources']
    assert {row['role'] for row in receipt['sources']} == {'scene', 'camera', 'player'}
