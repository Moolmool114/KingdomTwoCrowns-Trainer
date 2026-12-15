"""Steam 2.5.3 (27314101): complete HUD reads, 13 native switches and 5 native controls."""
import hashlib
import json
import os
from pathlib import Path
import struct
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from game_compatibility import (bindings_for, find_binding_family, binding_profile, game_switch,
                               hud_transform_layout, read_hud_method, verify_hud_read)
from game_fingerprint import CORE_FILES, FingerprintCollector, status_rows, PARTIAL_WRITE_NOTICE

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


def test_bundled_profiles_publish_253_hud_reads_and_native_switches():
    bundled = json.loads((ROOT / 'assets/game_build_profiles.json').read_text(encoding='utf-8'))
    assert all(item.get('version') != '2.5.3' for item in bundled['profiles'])
    families = json.loads((ROOT / 'assets/game_binding_families.json').read_text(encoding='utf-8'))
    family = next(item for item in families['families'] if item['id'] == FAMILY_ID)
    assert family['version'] == '2.5.3' and family['rule_set'] == 'game251-hud'
    assert family['steam_build'] == '27314101' and family['exact_image_only'] is True
    assert family['write_profile'] == 'ktc-game253-native-controls'
    bindings = bindings_for(FAMILY_ID)
    assert not bindings.hud_only and not bindings.classic_writes
    assert bindings.native_attach_layout == 5 and bindings.native_layout == 5
    assert bindings.hud.id == 'ktc-game253-hud'
    assert bindings.write.id == 'ktc-game253-native-controls'
    assert bindings.supports_write('infinite_stamina') and bindings.supports_write('BUILD_ALL_AUTO')
    assert bindings.supports_write('infinite_money') is False
    assert bindings.supports_write('monarch_speed') is True
    assert set(bindings.write.controls) == {'monarch_speed', 'workshop_clock_rate', 'mount_skill_no_cd',
                                            'archers_no_queue', 'fast_beggars'}
    assert all(bindings.supports_write(name) for name in bindings.write.controls)
    switches = bindings.write.switches
    assert len(switches) == 13 and len(set(switches.values())) == 13
    assert switches['infinite_stamina'] == 0 and switches['workshop_replace_steed'] == 12
    seen = []
    fake = SimpleNamespace(game_bindings=bindings,
                           core=SimpleNamespace(Core_Game251Switch=lambda i, r: seen.append((i, r)) or (1 if r == -1 else r)))
    assert game_switch(fake, 'infinite_stamina', 1) is True and seen[-1] == (0, 1)
    assert game_switch(fake, 'BUILD_ALL_AUTO') is True and seen[-1] == (1, -1)
    profile = binding_profile(FAMILY_ID)
    assert len(profile['metadata_tables_v39']) == 31


@pytest.mark.skipif(not os.environ.get('CROWNWATCH_TEST_GAME'), reason='CROWNWATCH_TEST_GAME is not set')
def test_installed_253_selects_the_partial_write_family(tmp_path):
    game = Path(os.environ['CROWNWATCH_TEST_GAME'])
    report = FingerprintCollector(tmp_path / 'cache').collect(game, force=True)
    compatibility = report['compatibility']
    assert compatibility['recognized'] is True and compatibility['verified'] is True
    assert compatibility['automatic'] is True and compatibility['binding_family'] == FAMILY_ID
    assert compatibility['hud_only'] is False and compatibility['partial_write'] is True
    assert compatibility['rule_set'] == 'game251-hud'
    assert compatibility['write_profile'] == 'ktc-game253-native-controls'
    assert 'infinite_stamina' in compatibility['write_controls']
    assert {'monarch_speed', 'workshop_clock_rate', 'mount_skill_no_cd',
            'archers_no_queue', 'fast_beggars'} <= set(compatibility['write_controls'])
    assert compatibility['message'] == PARTIAL_WRITE_NOTICE
    assert report['game_version'] == '2.5.3'
    assert all(report['build_checks'].values())
    assert status_rows(report)[0] == ('当前游戏构建', 'HUD 与部分单人功能', True)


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
    assert len(bindings.hud.reads) == 27
    assert set(bindings.hud.indirect_reads) == {'skill_clock_native'}
    assert len(bindings.hud.slots) == 11
    fake = SimpleNamespace(game_bindings=bindings, module_base=0x1000,
                           read_mem=lambda address, size: rva_bytes(address - 0x1000, size))
    assert all(verify_hud_read(fake, name) for name in bindings.hud.reads)
    assert verify_hud_read(fake, 'battle_stats') and verify_hud_read(fake, 'skill_clock')
    assert read_hud_method(fake, 'payable_currency')[0] == 0x1000 + 0x1D7B400
    assert read_hud_method(fake, 'pike_get')[0] == 0x1000 + 0x1DC8340
    shape = hud_transform_layout(fake)
    assert (shape['array'], shape['count']) == (0x48, 0x58)
    assert shape['count_prologue'] == bytes.fromhex('8b4158c3')
    assert shape['child_markers'][0] == bytes.fromhex('3b5158')
