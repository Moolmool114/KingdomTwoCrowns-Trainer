from hashlib import sha256
import json

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

from game_adaptation import AdaptationHistory, run_attempt, use_author_approval
from game_adaptation_catalog import list_entries
from game_adaptation_exercises import CASES, run_exercise
import game_build_approval as approvals
from game_compatibility import CORE_GAME_FILES, binding_profile


@pytest.mark.parametrize('name,status', [('verified', 'matched'), ('missing', 'candidate_rejected'),
                                         ('conflict', 'candidate_rejected'), ('unapproved', 'reviewed'),
                                         ('changed', 'check_failed')])
def test_exercises_use_separate_history_and_only_switch_verified_matches(tmp_path, name, status):
    assert name in CASES
    data = tmp_path / 'exercise'
    row, switched = run_exercise(data, name)
    history = AdaptationHistory(data)
    assert row['status'] == status and switched == (status == 'matched')
    assert row['previous'] and history.page()[1] == 2
    assert AdaptationHistory(tmp_path).page()[1] == 0
    if name == 'missing':
        assert list(row['candidate_status'].values()) == ['missing', 'missing']
    if name == 'conflict':
        assert row['candidate_status']['Forest.UpdateRegion'] == 'rejected'
    if name == 'unapproved':
        assert row['candidate_status']['Forest.UpdateRegion'] == 'match' and row['result'] is None


def sign_fixture(tmp_path, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_numbers()
    monkeypatch.setattr(approvals, '_ECDSA_PUB_X', public.x)
    monkeypatch.setattr(approvals, '_ECDSA_PUB_Y', public.y)
    profile = binding_profile('ktc-game247-original')
    file_hashes = {name: sha256(name.encode()).hexdigest() for name in CORE_GAME_FILES}
    file_hashes['UnityPlayer.dll'] = profile['unity_sha256']
    payload = {'schema': 1, 'steam_build': '999999999', 'family': profile['id'], 'version': '2.4.7-test',
               'sha256': file_hashes}
    raw_signature = key.sign(approvals.payload_bytes(payload), ec.ECDSA(hashes.SHA256()))
    r, s = utils.decode_dss_signature(raw_signature)
    path = tmp_path / 'approval.json'
    path.write_text(json.dumps({'approval': payload, 'signature': f'{r:064x}{s:064x}'}), encoding='utf-8')
    approvals._decode.cache_clear()
    return path, payload, profile


def test_signed_approval_requires_both_exact_fingerprints_and_known_loaded_image(tmp_path, monkeypatch):
    path, payload, profile = sign_fixture(tmp_path, monkeypatch)
    store = approvals.BuildApprovals(tmp_path)
    assert store.install(path) == payload['steam_build']
    monkeypatch.setattr(approvals, 'runtime_image_identity', lambda _: profile['runtime_image'])
    assert store.match('assembly', payload['sha256'])['id'] == profile['id']
    assert store.match('assembly', {**payload['sha256'], 'GameAssembly.dll': 'f' * 64}) is None
    monkeypatch.setattr(approvals, 'runtime_image_identity', lambda _: 'f' * 64)
    assert store.match('assembly', payload['sha256']) is None
    value = json.loads(path.read_bytes())
    value['approval']['steam_build'] = '1'
    path.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(ValueError, match='签名'):
        store.install(path)


def test_approval_import_does_not_install_after_wrong_fingerprint(tmp_path, monkeypatch):
    path, _, _ = sign_fixture(tmp_path, monkeypatch)
    import game_adaptation
    monkeypatch.setattr(game_adaptation, 'check_installation', lambda *_: ({}, {'status': 'unverified'}))
    history = AdaptationHistory(tmp_path)
    result = use_author_approval(history, tmp_path, path, tmp_path, active=None, source_build='R154')
    assert result['status'] == 'check_failed' and history.selected() is None
    assert not approvals.BuildApprovals(tmp_path).directory.exists()


def test_registry_has_every_scanned_entry_and_legacy_records_still_render(tmp_path):
    row, _ = run_exercise(tmp_path, 'missing')
    items = list_entries(row)
    assert len(items) == 53 and len({entry['key'] for entry in items}) == len(items)
    assert sum(entry['status'] == '保留位' for entry in items) == 4
    forest = next(item for item in items if item['key'] == 'Forest.UpdateRegion')
    assert forest['status'] == '没有匹配' and forest['candidate'] == 'AI 的建议没能确认'
    legacy = {'previous': row['previous'], 'provider': 'DeepSeek'}
    assert all(item['family'] for item in list_entries(legacy, 'previous'))
