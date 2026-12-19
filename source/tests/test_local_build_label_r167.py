"""R167: locally rebuilt binaries are labelled as such, never as author-signed."""
from importlib.machinery import SourceFileLoader
import json
from pathlib import Path

import pytest

import local_build
from startup_agreement import signature_snapshot


ROOT = Path(__file__).resolve().parents[1]


def write_marker(folder, **updates):
    value = {'schema': 1, 'kind': 'local-adaptation-build', 'official': False, 'author_signed': False,
             'label': local_build.LABEL, 'branch': 'adapt/new-game-version'}
    value.update(updates)
    (folder / local_build.MARKER_FILENAME).write_text(json.dumps(value), encoding='utf-8')
    return value


def test_local_marker_roundtrip_and_validation(tmp_path):
    assert local_build.read_marker(None) is None
    assert local_build.read_marker(tmp_path) is None
    value = write_marker(tmp_path)
    assert local_build.read_marker(tmp_path) == value
    for key, bad in (('schema', 2), ('kind', 'official-build'), ('official', True), ('author_signed', True)):
        write_marker(tmp_path, **{key: bad})
        assert local_build.read_marker(tmp_path) is None
    (tmp_path / local_build.MARKER_FILENAME).write_text('{not json', encoding='utf-8')
    assert local_build.read_marker(tmp_path) is None


def test_repository_marker_identifies_the_fork_maintainer():
    marker = json.loads((ROOT / 'crownwatch-local-build.json').read_text(encoding='utf-8'))
    assert marker['maintainer'] == local_build.MAINTAINER == 'ofeng486'
    assert marker['fork_url'] == local_build.FORK_URL
    assert marker['fork_url'] == 'https://github.com/ofeng486/KingdomTwoCrowns-Trainer'
    assert marker['official'] is False and marker['author_signed'] is False


def test_signature_snapshot_marks_only_local_as_local():
    local = signature_snapshot('local', compiled=True, executable='C:/build/KingdomTrainer.exe')
    assert local['status'] == 'local'
    assert '本地修改版' in local['label'] and '原作者' in local['label'] and '如言陌雨' in local['label'] and '非原作者发布' in local['label'] and '官方' not in local['label']
    assert '通过' not in local['label'] and '未通过' not in local['label']
    verified = signature_snapshot(True, compiled=True, executable='C:/build/KingdomTrainer.exe')
    assert verified['status'] == 'verified'
    failed = signature_snapshot(False, compiled=True, executable='C:/build/KingdomTrainer.exe')
    assert failed['status'] == 'failed'


@pytest.fixture(scope='module')
def main():
    return SourceFileLoader('local_build_label_r167_main', str(ROOT / 'KingdomTrainer.pyw')).load_module()


def test_runtime_integrity_local_and_official_states(main, monkeypatch):
    monkeypatch.setattr(main, '__compiled__', object(), raising=False)
    monkeypatch.setattr(main, 'verify_self_binary_integrity', lambda: False)
    monkeypatch.setattr(main, 'local_build_marker', lambda: {'kind': 'local-adaptation-build'})
    assert main.check_runtime_integrity() == 'local'
    monkeypatch.setattr(main, 'local_build_marker', lambda: None)
    assert main.check_runtime_integrity() is False
    monkeypatch.setattr(main, 'verify_self_binary_integrity', lambda: True)
    assert main.check_runtime_integrity() is True
    assert main.check_runtime_integrity() != 'local'


def test_local_state_keeps_author_signature_out_of_verified_snapshot():
    assert signature_snapshot('local', compiled=True)['method'] == 'existing_integrity_check'
    assert signature_snapshot('local', compiled=False)['status'] == 'development'
