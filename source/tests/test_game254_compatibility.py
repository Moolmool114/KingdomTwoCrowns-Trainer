"""Steam 2.5.4 (27444405): remapped HUD/write profiles and native evidence."""
import hashlib
import json
import os
from pathlib import Path
import struct
from types import SimpleNamespace

import pytest

from game_compatibility import (bindings_for, binding_profile, find_binding_family,
                                hud_transform_layout, read_hud_method, verify_hud_read,
                                matches_contract, binding)
from game_fingerprint import FingerprintCollector
import physical_purse
from wallet_modes import overflow
from workshop_runtime import WorkshopUnavailable

ROOT = Path(__file__).resolve().parents[1]
FAMILY = 'ktc-game254'
PARTIAL = 'ktc-game254-hud'


def test_bundled_254_family_and_profiles_are_published():
    families = json.loads((ROOT / 'assets/game_binding_families.json').read_text(encoding='utf-8'))
    family = next(row for row in families['families'] if row['id'] == FAMILY)
    assert family['version'] == '2.5.4' and family['steam_build'] == '27444405'
    assert family['rule_set'] == 'game247' and family['write_profile'] == 'ktc-game254-write'
    assert family['hud_profile'] == 'ktc-game254-hud' and family['exact_image_only'] is True
    current = bindings_for(FAMILY)
    assert current.native_layout == 3 and current.native_attach_layout == 6
    assert current.classic_writes and current.hud.id == PARTIAL and current.write.id == FAMILY + '-write'
    assert (len(current.write.rva_map), len(current.write.layout_rvas), len(current.write.slots),
            len(current.write.digests)) == (104, 83, 16, 48)
    assert len(current.hud.reads) == 27 and len(current.hud.slots) == 10
    assert set(current.hud.indirect_reads) == {'skill_clock_native'}
    assert current.hud.slots[0x4286A80] == 0xCD91EC0
    assert current.hud.slots[0x42884C8] == 0xCD93920
    assert current.hud.slots[0x4288518] == 0xCD93970
    assert current.hud.slots[0x428C570] == 0xCD97AD8
    assert current.rva(0x45C270) == 0x17444B0
    assert current.layout_rva(0x2118AC9) == 0x211EC89
    profile = binding_profile(FAMILY)
    assert len(profile['metadata_tables_v39']) == 31
    partial = bindings_for(PARTIAL)
    assert partial.native_layout == 6 and not partial.classic_writes
    assert partial.write.id == 'ktc-game254-native-controls'


def test_254_battle_observer_and_physical_purse_contracts():
    data = json.loads((ROOT / 'battle_observer_contracts_game254.json').read_text(encoding='utf-8'))
    assert data['game_build'] == 27444405
    assert len(data['methods']) == 11 and len(data['taps']) == 14
    assert data['capture_caller']['return_rva'] == 0x2462B9E
    assert data['capture_caller']['stack_offset'] == 856
    assert 'namespace Game254BattleObserver' in (ROOT / 'battle_observer_contracts_generated.h').read_text(encoding='ascii')
    assert physical_purse.PURSE_BUILDS[FAMILY] == '27444405'
    assert physical_purse.PREFAB_SWAPS[FAMILY] == (0xCAB3BF8, 0x2BF7330)
    profiles = physical_purse.load_profiles('27444405')
    assert set(profiles) == {('CurrencyBag P1', preset) for preset in physical_purse.PRESETS}
    assert PARTIAL not in physical_purse.PURSE_BUILDS


@pytest.mark.parametrize('preset,scale,capacity', [
    ('1.25×', .50, 43), ('1.5×', .45, 52), ('2×', .40, 70),
])
def test_254_p1_counts_crown_towards_finite_capacity(monkeypatch, preset, scale, capacity):
    purse = physical_purse.PhysicalPurse(SimpleNamespace(game_bindings=bindings_for(FAMILY)))
    monkeypatch.setattr(physical_purse, 'bag_prefabs', lambda *_: ('BagCoin', 'BagGem'))
    monkeypatch.setattr(physical_purse, 'object_caption', lambda _, obj: obj)
    monkeypatch.setattr(physical_purse, 'bag_objects', lambda *_: ())
    player = SimpleNamespace(name='CurrencyBag P1', number=1, bag=1)
    player.amounts = (10, 2, 0, 0, 0, 0, 0, 0)
    profiles, _, _ = purse.prepare(None, (player,), preset)
    assert profiles == (physical_purse.PurseProfile(scale, capacity, ('BagCoin', 'BagGem')),)
    for gems in (0, 8, capacity - 9, capacity - 1):
        coins = capacity - 1 - gems
        player.amounts = (coins, gems, 1, 0, 0, 0, 0, 0)
        assert purse.prepare(None, (player,), preset)[0] == profiles
        assert overflow((player,), (capacity,)) == ()
        player.amounts = (coins + 1, *player.amounts[1:])
        assert overflow((player,), (capacity,)) == ((1, 1, coins),)


@pytest.mark.parametrize('family,bag,coin,crowns,extra', [
    (FAMILY, 'CurrencyBag P1', 'BagCoin', 2, 0),
    (FAMILY, 'CurrencyBag P1', 'BagCoin', 1, 1),
    (FAMILY, 'CurrencyBag P1', 'BagCoin_greece', 1, 0),
    (FAMILY, 'CurrencyBag P2', 'BagCoin', 1, 0),
    ('ktc-game252', 'CurrencyBag P1', 'BagCoin_greece', 1, 0),
    ('ktc-game255', 'CurrencyBag P1', 'BagCoin', 1, 0),
])
def test_254_purse_does_not_extend_to_unverified_bags(monkeypatch, family, bag, coin, crowns, extra):
    purse = physical_purse.PhysicalPurse(SimpleNamespace(game_bindings=bindings_for(family)))
    player = SimpleNamespace(name=bag, bag=1, amounts=(10, 2, crowns, extra, 0, 0, 0, 0))
    monkeypatch.setattr(physical_purse, 'bag_prefabs', lambda *_: (coin, 'BagGem'))
    monkeypatch.setattr(physical_purse, 'object_caption', lambda _, obj: obj)
    monkeypatch.setattr(physical_purse, 'bag_objects', lambda *_: pytest.fail('unverified bag read'))
    with pytest.raises(WorkshopUnavailable):
        purse.prepare(None, (player,), '1.25×')


@pytest.mark.skipif(not os.environ.get('CROWNWATCH_TEST_GAME'), reason='CROWNWATCH_TEST_GAME is not set')
def test_installed_254_selects_the_full_write_family(tmp_path):
    game = Path(os.environ['CROWNWATCH_TEST_GAME'])
    report = FingerprintCollector(tmp_path / 'cache').collect(game, force=True)
    compatibility = report['compatibility']
    if report.get('game_version') != '2.5.4':
        pytest.skip('installed game is ' + str(report.get('game_version')) + ', not 2.5.4')
    assert compatibility['recognized'] is True and compatibility['verified'] is True
    assert compatibility['automatic'] is True and compatibility['binding_family'] == FAMILY
    assert compatibility['hud_only'] is False and compatibility['partial_write'] is False
    assert compatibility['rule_set'] == 'game247' and compatibility['write_profile'] == FAMILY + '-write'
    assert report['game_version'] == '2.5.4'
    assert binding_profile(FAMILY)['steam_build'] == '27444405'
    assert all(report['build_checks'].values())


@pytest.mark.skipif(not os.environ.get('CROWNWATCH_TEST_GAME'), reason='CROWNWATCH_TEST_GAME is not set')
def test_installed_254_hud_reads_match_the_real_assembly():
    game = Path(os.environ['CROWNWATCH_TEST_GAME'])
    profile = binding_profile(FAMILY)
    assembly = (game / 'GameAssembly.dll').read_bytes()
    if hashlib.sha256(assembly).hexdigest() != profile['sha256']['GameAssembly.dll']:
        pytest.skip('installed GameAssembly is not Steam 2.5.4 build 27444405')
    assert find_binding_family(game / 'GameAssembly.dll', profile['unity_sha256'],
                               profile['metadata_sha256'], assembly_digest=hashlib.sha256(assembly).hexdigest())['id'] == FAMILY
    bindings = bindings_for(FAMILY)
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
    fake = SimpleNamespace(game_bindings=bindings, module_base=0x1000,
                           read_mem=lambda address, size: rva_bytes(address - 0x1000, size))
    assert all(verify_hud_read(fake, name) for name in bindings.hud.reads)
    assert read_hud_method(fake, 'skill_ready')[0] == 0x1000 + 0x201B140
    assert read_hud_method(fake, 'payable_currency')[0] == 0x1000 + 0x1D7BB70
    shape = hud_transform_layout(fake)
    assert (shape['array'], shape['count']) == (0x48, 0x58)
    assert shape['count_prologue'] == bytes.fromhex('8b4158c3')
