"""Rule confirmation, retry and rollback at the connection boundary."""

from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
import pytest

from game_entry_evidence import CAMP_ENTRY
from official_rule_feed import canonical, decode, fetch_latest, GITHUB, GITEE, GITEE_RAW, MirrorRedirect
from official_rules import OfficialRules, validate_live_camp
from rule_contracts import CONTRACTS


@pytest.fixture
def make_feed(monkeypatch):
    import official_rule_feed as feed
    from game_compatibility import CORE_GAME_FILES

    key = ec.generate_private_key(ec.SECP256R1())
    numbers = key.public_key().public_numbers()
    monkeypatch.setattr(feed, '_ECDSA_PUB_X', numbers.x)
    monkeypatch.setattr(feed, '_ECDSA_PUB_Y', numbers.y)
    files = {name: '1' * 64 for name in CORE_GAME_FILES}
    build = {'schema': 1, 'family': 'ktc-game247-relocated', 'steam_build': '27119675', 'version': '2.4.7',
             'sha256': files}
    proof = {'entry': CAMP_ENTRY, 'rva': 4000, 'callee_rva': 8000,
             'sha256': sha256(b'a' * CONTRACTS['camp']['size']).hexdigest(), 'callee_sha256': '2' * 64}

    def create(edition, *, camp=False):
        row = {'revision': edition, 'build': build}
        if camp:
            row['camp'] = proof
        body = {'schema': 1, 'edition': edition, 'rules': [row]}
        r, s = utils.decode_dss_signature(key.sign(canonical(body), ec.ECDSA(hashes.SHA256())))
        data = {'feed': body, 'signature': f'{r:064x}{s:064x}'}
        return decode(json.dumps(data).encode())

    return create, build


def test_mirrors_choose_newest_signed_catalog_and_reject_redirects(make_feed):
    create, _ = make_feed
    editions = {'GitHub': create(1), 'Gitee': create(2, camp=True)}
    selected, mirrors, errors = fetch_latest(download=lambda name, _url: (name, editions[name], None))
    assert selected == editions['Gitee'] and mirrors == ('Gitee',) and not errors
    editions['GitHub'] = create(2)
    assert fetch_latest(download=lambda name, _url: (name, editions[name], None))[0] is None
    changed = deepcopy(selected)
    changed['feed']['edition'] += 1
    with pytest.raises(ValueError, match='签名'):
        decode(json.dumps(changed).encode())
    with pytest.raises(ValueError, match='来源'):
        MirrorRedirect().redirect_request(SimpleNamespace(full_url=GITHUB), None, 302, '', {}, 'https://other.example')
    from urllib.request import Request
    cdn = GITEE_RAW + '?signature=temporary_token'
    assert MirrorRedirect().redirect_request(Request(GITEE), None, 302, '', {}, cdn).full_url == cdn
    with pytest.raises(ValueError, match='来源'):
        MirrorRedirect().redirect_request(Request(GITEE), None, 302, '', {}, cdn + '&other=1')


def test_queue_next_connection_failure_history_and_manual_rollback(tmp_path, monkeypatch, make_feed):
    import official_rules as module
    create, build = make_feed
    monkeypatch.setattr(module, 'match_approval', lambda payload, _path, files: {
        'id': payload['family'], 'version': payload['version'], 'rule_set': 'game247',
        'verification_scope': 'test', 'approval': {}, 'sha256': files})
    camp = create(2, camp=True)

    class Evidence:
        def __init__(self, *_):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def camp_proof(self, _):
            return camp['feed']['rules'][0]['camp']

    monkeypatch.setattr(module, 'GameEntryEvidence', Evidence)
    report = {'compatibility': {'verified': False}, 'metadata': {'status': 'valid_header'},
              'files': {name: {'sha256': value} for name, value in build['sha256'].items()}}
    collector = SimpleNamespace(collect=lambda *_a, **_k: report)
    store = OfficialRules(tmp_path)
    fresh = lambda env: store.check(tmp_path, collector, download=lambda: (env, ('Gitee',), {}))
    previous = create(1)
    offer = fresh(previous).offer
    assert offer and store.prepare_connection(tmp_path, report) is None
    store.queue(offer, tmp_path, collector)
    before = store.path.read_bytes()
    assert store.inspection_report(tmp_path, report)['compatibility']['official_revision'] == 1
    assert store.path.read_bytes() == before
    plan = store.prepare_connection(tmp_path, report)
    assert plan.pending and plan.report['compatibility']['verified']
    store.settle(plan, True)
    assert not OfficialRules(tmp_path).prepare_connection(tmp_path, report).pending
    store.queue(fresh(camp).offer, tmp_path, collector)
    trial = store.prepare_connection(tmp_path, report)
    assert trial.camp and not validate_live_camp(trial, 100, lambda *_: None)
    store.settle(trial, False, module.LIVE_MISMATCH)
    assert store.prepare_connection(tmp_path, report).revision == 1
    assert 'failed' in {event['status'] for event in store.summary()[1]}
    assert fresh(previous).offer is None and fresh(camp).offer is None
    store.restore(plan.key, 2)
    store.settle(store.prepare_connection(tmp_path, report), True)
    store.restore(plan.key, 1)
    rollback = store.prepare_connection(tmp_path, report)
    assert rollback.pending and rollback.revision == 1 and rollback.camp is None
    store.settle(rollback, True)
    assert not store.prepare_connection(tmp_path, report).pending
    assert fresh(camp).offer is None
    store.restore(plan.key, 0)
    assert store.inspection_report(tmp_path, report) is report
    store.settle(store.prepare_connection(tmp_path, report), True)
    assert store.prepare_connection(tmp_path, report) is None
