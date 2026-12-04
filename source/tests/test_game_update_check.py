import hashlib
import io
import json
import struct
from types import SimpleNamespace as NS

import pytest

import game_update_check as update
from game_fingerprint import CORE_FILES


def test_exact_verified_build_needs_no_native_scan_or_api(tmp_path, monkeypatch):
    def unexpected(*args):
        pytest.fail('verified builds reuse the existing configuration')
    monkeypatch.setattr(update, 'native_summary', unexpected)
    monkeypatch.setattr(update, 'build_opener', unexpected)
    baseline = json.loads(update.BASELINE.read_bytes())
    fingerprint = {'compatibility': {'verified': True}, 'files': {
        name: {'sha256': baseline['sha256'][name]} for name in CORE_FILES}}
    assert update.inspect_update(tmp_path, fingerprint)['status'] == 'verified'


def test_changed_image_remains_unverified_with_or_without_exports(tmp_path, monkeypatch):
    fingerprint = {'compatibility': {'verified': False}, 'metadata': {'status': 'valid_header'}, 'files': {}}
    for name in CORE_FILES:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b'fixture')
        fingerprint['files'][name] = {'sha256': hashlib.sha256(b'fixture').hexdigest()}
    native = json.loads(update.BASELINE.read_bytes())['native']
    monkeypatch.setattr(update, 'native_summary', lambda *_: native)
    result = update.inspect_update(tmp_path, fingerprint)
    assert result['status'] == 'unverified' and result['exports'] == []
    (tmp_path / CORE_FILES[0]).write_bytes(b'changed during check')
    assert update.inspect_update(tmp_path, fingerprint)['status'] == 'changed_during_check'


@pytest.mark.parametrize('candidate', [44, 45, True])
def test_api_reviews_only_locally_observed_allowlisted_exports(candidate):
    symbol = update.EXPORTS[0]
    report = {'status': 'unverified', 'exports': [{'symbol': symbol, 'observed_rva': 44}],
              'private_path': 'must not be sent'}

    class FakeService:
        def open(self, request, timeout):
            body = json.loads(request.data)
            assert request.full_url == update.ENDPOINT and timeout == 15
            assert body['max_tokens'] == 450
            assert json.loads(body['messages'][1]['content']) == {symbol: 44}
            result = {'candidates': [{'symbol': symbol, 'rva': candidate}]}
            return io.BytesIO(json.dumps({'choices': [{'message': {'content': json.dumps(result)}}]}).encode())

    if candidate == 44:
        assert update.review_exports(report, 'fixture', opener=FakeService()) == {symbol: 44}
    else:
        with pytest.raises(ValueError):
            update.review_exports(report, 'fixture', opener=FakeService())


def test_scan_only_accepts_unique_exact_executable_function_entries():
    body = b'fixture'
    row = {'symbol': 'fixture', 'rva': 40, 'span': len(body), 'sha256': hashlib.sha256(body).hexdigest()}
    starts = [44]
    directory = NS(VirtualAddress=1, Size=12)
    image = NS(OPTIONAL_HEADER=NS(DATA_DIRECTORY=[None] * 3 + [directory]),
               get_section_by_rva=lambda _: NS(Characteristics=0x20000000))
    image.get_data = lambda rva, _: (b''.join(struct.pack('<III', s, s + len(body), 0) for s in starts)
                                     if rva == 1 else body)
    result, = update._compare_entries(image, [row])
    assert result['state'] == 'moved_exact' and result['observed_rva'] == 44
    starts.append(56)
    directory.Size = 24
    result, = update._compare_entries(image, [row])
    assert result['state'] == 'ambiguous' and result['observed_rva'] is None


@pytest.mark.parametrize('guess', [None, 999])
def test_model_can_prioritize_missing_entries_but_cannot_invent_addresses(guess):
    symbol = json.loads(update.BASELINE.read_bytes())['contracts'][0]['symbol']
    record = {'symbol': symbol, 'old_rva': 40, 'observed_rva': None, 'state': 'body_changed_or_missing'}
    report = {'status': 'unverified', 'entries': [{**record, 'path': 'private fixture'}], 'save': 'private'}

    class Fake:
        def open(self, request, timeout):
            body = json.loads(request.data)
            assert json.loads(body['messages'][1]['content']) == [record]
            result = {'candidates': [{'symbol': symbol, 'rva': guess, 'next_check': 'metadata_signature'}]}
            return io.BytesIO(json.dumps({'choices': [{'message': {'content': json.dumps(result)}}]}).encode())

    if guess is None:
        assert update.review_entries(report, 'fixture', opener=Fake())[0]['rva'] is None
    else:
        with pytest.raises(ValueError):
            update.review_entries(report, 'fixture', opener=Fake())
