"""Steam 2.5.3 (27314101) is recognized; only the HUD-only read binding is published."""
import hashlib
import json
import os
from pathlib import Path
import struct
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from game_compatibility import bindings_for, find_binding_family, binding_profile, read_hud_method, verify_hud_read
from game_fingerprint import CORE_FILES, FingerprintCollector, status_rows, HUD_ONLY_NOTICE

ROOT = Path(__file__).resolve().parents[1]
PENDING_ID = 'ktc-2.5.3-27314101-win64-pending-r165'
FAMILY_ID = 'ktc-game253-hud'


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


def test_bundled_profiles_publish_a_hud_only_253_family():
    bundled = json.loads((ROOT / 'assets/game_build_profiles.json').read_text(encoding='utf-8'))
    assert all(item.get('version') != '2.5.3' for item in bundled['profiles'])
    families = json.loads((ROOT / 'assets/game_binding_families.json').read_text(encoding='utf-8'))
    family = next(item for item in families['families'] if item['id'] == FAMILY_ID)
    assert family['version'] == '2.5.3' and family['rule_set'] == 'game251-hud'
    assert family['steam_build'] == '27314101' and family['exact_image_only'] is True
    assert 'write_profile' not in family
    bindings = bindings_for(FAMILY_ID)
    assert bindings.hud_only and not bindings.classic_writes
    assert bindings.native_attach_layout == 5
    assert bindings.hud.id == 'ktc-game253-hud'
    assert bindings.supports_write('infinite_money') is False
    profile = binding_profile(FAMILY_ID)
    assert len(profile['metadata_tables_v39']) == 31


@pytest.mark.skipif(not os.environ.get('CROWNWATCH_TEST_GAME'), reason='CROWNWATCH_TEST_GAME is not set')
def test_installed_253_selects_the_hud_only_family(tmp_path):
    game = Path(os.environ['CROWNWATCH_TEST_GAME'])
    report = FingerprintCollector(tmp_path / 'cache').collect(game, force=True)
    compatibility = report['compatibility']
    assert compatibility['recognized'] is True and compatibility['verified'] is True
    assert compatibility['automatic'] is True and compatibility['binding_family'] == FAMILY_ID
    assert compatibility['hud_only'] is True and compatibility['partial_write'] is False
    assert compatibility['rule_set'] == 'game251-hud' and compatibility['write_profile'] is None
    assert compatibility['message'] == HUD_ONLY_NOTICE
    assert report['game_version'] == '2.5.3'
    assert all(report['build_checks'].values())
    assert status_rows(report)[0] == ('当前游戏构建', '仅支持 HUD 读取', True)


@pytest.mark.skipif(not os.environ.get('CROWNWATCH_TEST_GAME'), reason='CROWNWATCH_TEST_GAME is not set')
def test_installed_253_hud_reads_match_the_real_assembly():
    game = Path(os.environ['CROWNWATCH_TEST_GAME'])
    profile = binding_profile(FAMILY_ID)
    assembly = (game / 'GameAssembly.dll').read_bytes()
    assert find_binding_family(game / 'GameAssembly.dll', profile['unity_sha256'],
                               profile['metadata_sha256'],
                               assembly_digest=hashlib.sha256(assembly).hexdigest())['id'] == FAMILY_ID
    bindings = bindings_for(FAMILY_ID)
    pe_off = struct.unpack_from('<I', assembly, 0x3C)[0]
    nsec = struct.unpack_from('<H', assembly, pe_off + 6)[0]
    opt_size = struct.unpack_from('<H', assembly, pe_off + 20)[0]
    sections = []
    for index in range(nsec):
        off = pe_off + 24 + opt_size + index * 40
        vsize, va, rawsize, rawptr = struct.unpack_from('<IIII', assembly, off + 8)
        sections.append((va, max(vsize, rawsize), rawptr))

    def rva_bytes(rva, size):
        for va, span, rawptr in sections:
            if va <= rva < va + span:
                start = rawptr + rva - va
                return assembly[start:start + size]
        return b''

    for name, (rva, size, expected) in bindings.hud.reads.items():
        body = rva_bytes(rva, size)
        assert len(body) == size and hashlib.sha256(body).hexdigest() == expected, name
    for old, new in bindings.hud.slots.items():
        assert isinstance(old, int) and isinstance(new, int) and new > old
    assert len(bindings.hud.reads) == 13
    fake = SimpleNamespace(game_bindings=bindings, module_base=0x1000,
                           read_mem=lambda address, size: rva_bytes(address - 0x1000, size))
    assert verify_hud_read(fake, 'payable_price') and verify_hud_read(fake, 'skill_ready')
    assert read_hud_method(fake, 'payable_currency')[0] == 0x1000 + 0x1D7B400
    assert not verify_hud_read(fake, 'battle_stats')  # not yet adapted: absent, never guessed
