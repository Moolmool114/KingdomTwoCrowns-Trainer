"""Steam 2.5.3 (27314101) is recognized for diagnostics only; game features stay off."""
import hashlib
import json
import os
from pathlib import Path
import struct
from unittest.mock import patch

import pytest

from game_fingerprint import CORE_FILES, FingerprintCollector, status_rows

ROOT = Path(__file__).resolve().parents[1]
PROFILE_ID = 'ktc-2.5.3-27314101-win64-pending-r165'


def _synthetic_game(tmp_path, profile_extra=None, current_rules=False):
    root = tmp_path / 'game'
    root.mkdir()
    payloads = (b'assembly', b'unity', struct.pack('<II', 0xFAB11BAF, 39))
    hashes = {}
    for name, data in zip(CORE_FILES, payloads):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    profile = dict(id='pending-test', version='2.5.3', revision='27314101',
                   current_rules=current_rules, sha256=hashes, **(profile_extra or {}))
    profiles = tmp_path / 'profiles.json'
    profiles.write_text(json.dumps(dict(profiles=[profile])), encoding='utf-8')
    return root, profiles


def test_pending_profile_is_recognized_without_claiming_gameplay(tmp_path):
    root, profiles = _synthetic_game(tmp_path, {'support_status': 'pending_adaptation'})
    with patch('game_fingerprint.pe_info', return_value={'architecture': 'x64'}), \
            patch('game_fingerprint.file_version', return_value=None):
        report = FingerprintCollector(tmp_path / 'cache', profiles).collect(root, force=True)
    compatibility = report['compatibility']
    assert compatibility['recognized'] is True
    assert compatibility['verified'] is False
    assert compatibility['automatic'] is False and compatibility['binding_family'] is None
    assert compatibility['rule_set'] is None
    assert report['game_version'] == '2.5.3' and report['build_info']['Revision'] == '27314101'
    assert '尚未完成适配' in compatibility['message'] and '27314101' in compatibility['message']
    assert all(report['build_checks'].values())
    assert status_rows(report)[0] == ('当前游戏构建', '已识别，待适配', False)


def test_bundled_profile_lists_the_local_steam_build_hashes():
    bundled = json.loads((ROOT / 'assets/game_build_profiles.json').read_text(encoding='utf-8'))
    row = next(item for item in bundled['profiles'] if item['id'] == PROFILE_ID)
    assert row['version'] == '2.5.3' and row['revision'] == '27314101'
    assert row['current_rules'] is False and row['support_status'] == 'pending_adaptation'
    assert set(row['sha256']) == set(CORE_FILES)
    families = json.loads((ROOT / 'assets/game_binding_families.json').read_text(encoding='utf-8'))
    assert all(family.get('version') != '2.5.3' for family in families['families'])


@pytest.mark.skipif(not os.environ.get('CROWNWATCH_TEST_GAME'), reason='CROWNWATCH_TEST_GAME is not set')
def test_installed_253_is_reported_as_pending_not_compatible(tmp_path):
    game = Path(os.environ['CROWNWATCH_TEST_GAME'])
    report = FingerprintCollector(tmp_path / 'cache').collect(game, force=True)
    compatibility = report['compatibility']
    assert compatibility['recognized'] is True
    assert compatibility['verified'] is False and compatibility['automatic'] is False
    assert compatibility['binding_family'] is None
    assert report['game_version'] == '2.5.3'
    assert '尚未完成适配' in compatibility['message']
    assert all(report['build_checks'].values())
