from hashlib import sha256
from pathlib import Path
import struct
from types import SimpleNamespace

import pefile
import pytest

import game_compatibility as compat
from game_native_contracts import RELOCATED_WORLD_AUTH_PREFIX, WORLD_AUTH_PREFIX, world_authority_matches


SOURCE = Path(__file__).resolve().parents[1]


def test_mapped_game_identity_survives_wrapper_changes(tmp_path, monkeypatch):
    # Use the project's small test DLL as a PE specimen. Nothing is loaded or executed.
    fixture = SOURCE / 'hud_positions.dll'
    if not fixture.is_file():
        fixture = SOURCE / 'build/native/hud_positions.dll'
    if not fixture.is_file():
        pytest.skip("Build the local DLL fixture with python tools/build_local.py")
    binary = bytearray(fixture.read_bytes())
    specimen = tmp_path / 'sample.dll'
    specimen.write_bytes(binary)
    checkpoint = compat.runtime_image_identity(specimen)
    family = dict(id='sample', runtime_image=checkpoint, unity_sha256='same-engine', metadata_sha256='same-table')
    monkeypatch.setattr(compat, '_profiles', lambda: {'sample': family})
    with pefile.PE(data=bytes(binary), fast_load=True) as pe:
        checksum = pe.OPTIONAL_HEADER.get_field_absolute_offset('CheckSum')
        region = next(section.PointerToRawData for section in pe.sections
                      if section.Characteristics & 0x20000000)

    struct.pack_into('<I', binary, checksum, 4242)
    specimen.write_bytes(binary + b'new file overlay')
    assert compat.find_binding_family(specimen, 'same-engine', 'same-table') == family
    assert compat.find_binding_family(specimen, 'same-engine', 'other-metadata') is None
    assert compat.find_binding_family(specimen, 'other-engine', 'same-table') is None

    binary[region] ^= 1
    specimen.write_bytes(binary)
    assert compat.find_binding_family(specimen, 'same-engine', 'same-table') is None


def test_current_layout_uses_translated_entries_and_exact_contracts():
    selected = compat.bindings_for('ktc-game247-relocated')
    original_bytes, new_bytes = b'old', b'new'
    old_digest = sha256(original_bytes).hexdigest()
    write = compat.WriteBindings('test-write', selected.native_layout, selected.write.relocated_from,
                                 selected.write.relocated_until, selected.write.displacement,
                                 {old_digest: sha256(new_bytes).hexdigest()})
    bindings = compat.GameBindings('test', selected.hud, write)
    game = SimpleNamespace(game_bindings=bindings, module_base=0x400000)
    expected = game.module_base + selected.rva(0x6A0100)
    game.read_mem = lambda address, size: RELOCATED_WORLD_AUTH_PREFIX if address == expected else WORLD_AUTH_PREFIX

    assert selected.rva(selected.write.relocated_from - 1) == selected.write.relocated_from - 1
    assert selected.original_rva(expected - game.module_base) == 0x6A0100
    assert selected.rva(0x3FE1440) == 0x3FE1440  # Managed data slot, not code.
    assert world_authority_matches(game)
    assert compat.matches_contract(game, new_bytes, old_digest)
    assert not compat.matches_contract(game, original_bytes, old_digest)
    assert not compat.matches_contract(game, None, old_digest)

    game.game_bindings = compat.BASE_BINDINGS
    assert world_authority_matches(game)
    assert compat.matches_contract(game, original_bytes, old_digest)


def test_game251_keeps_read_and_write_contracts_separate(monkeypatch):
    from game_build_approval import valid_payload
    from game_native_contracts import GAME251_WORLD_AUTH_PREFIX

    full_family = compat.binding_profile('ktc-game251')
    hud_family = compat.binding_profile('ktc-game251-hud')
    assert full_family['id'] in compat.bundled_binding_families()
    assert hud_family['id'] not in compat.bundled_binding_families()
    hud_approval = dict(schema=1, steam_build='27203942', family=hud_family['id'],
                        version='2.5.1', sha256=hud_family['sha256'])
    assert not valid_payload(hud_approval)
    full_approval = dict(schema=1, steam_build='27203942', family=full_family['id'],
                         version='2.5.1', sha256=full_family['sha256'])
    assert valid_payload(full_approval)
    monkeypatch.setattr(compat, 'runtime_image_identity', lambda _: full_family['runtime_image'])
    select = lambda sha256: compat.find_binding_family('test.dll', full_family['unity_sha256'], full_family['metadata_sha256'],
                                                      assembly_digest=sha256)
    assert select('unrecognized') is None
    assert select(full_family['sha256']['GameAssembly.dll']) is full_family

    full_game = SimpleNamespace(game_bindings=compat.bindings_for(full_family['id']), module_base=0x400000)
    assert full_game.game_bindings.native_layout == 3
    assert full_game.game_bindings.classic_writes
    assert full_game.game_bindings.hud.id == 'ktc-game251-hud'
    assert full_game.game_bindings.write.id == 'ktc-game251-write'
    assert full_game.game_bindings.supports_write('BUILD_PRESERVE_FOREST')
    assert full_game.game_bindings.rva(0x6A0100) == 0x1D0E9C0
    assert full_game.game_bindings.original_rva(0x1D0E9C0) == 0x6A0100
    assert compat.hud_slot(full_game, 0x3FA34B0) == full_game.module_base + 0xCA97AC0
    assert compat.write_slot(full_game, 0x3FAB6F0) == full_game.module_base + 0xCAA0D58
    assert compat.write_slot(full_game, 0xDEAD) == 0
    expected_auth = full_game.module_base + 0x1D0E9C0
    full_game.read_mem = lambda address, size: GAME251_WORLD_AUTH_PREFIX if address == expected_auth else b''
    assert world_authority_matches(full_game)

    # Explicit fallback HUD+switches profile still isolates read and partial-write contracts.
    game = SimpleNamespace(game_bindings=compat.bindings_for(hud_family['id']), module_base=0x400000)
    assert game.game_bindings.native_layout == 2
    assert game.game_bindings.hud.id == hud_family['hud_profile']
    assert game.game_bindings.write.id == hud_family['write_profile']
    assert not game.game_bindings.classic_writes
    assert game.game_bindings.supports_write('infinite_stamina')
    assert game.game_bindings.supports_write('BUILD_ALL_AUTO')
    assert game.game_bindings.supports_write('monarch_speed')
    for control in ('day_night_pause', 'DIR_DAY_NIGHT_TOGGLE', 'RULE_AUTO_DROP_COINS', 'coins_stay_dry',
                    'fast_coins', 'workshop_clock_rate', 'mount_skill_no_cd', 'archers_no_queue', 'fast_beggars'):
        assert game.game_bindings.supports_write(control)
    assert compat.game_switch(SimpleNamespace(game_bindings=game.game_bindings,
                                             core=SimpleNamespace(Core_Game251Switch=lambda index, value:
                                                                  1 if index == 7 and value == -1 else -1)),
                              'day_night_pause') is True
    assert not game.game_bindings.supports_write('BUILD_PRESERVE_FOREST')
    assert compat.hud_slot(game, 0x3FA34B0) == game.module_base + 0xCA97AC0
    assert compat.hud_slot(game, 0xDEAD) == 0
    assert game.game_bindings.rva(0x65F860) == 0x65F860  # No write entry relocation.
    game.game_bindings = compat.GameBindings(hud_family['id'], game.game_bindings.hud, None)
    assert game.game_bindings.hud_only
    assert compat.hud_slot(game, 0x3FA34B0) == game.module_base + 0xCA97AC0
    assert not game.game_bindings.supports_write('infinite_stamina')


def test_game251_reports_mount_cooldown_without_the_legacy_cheat_status():
    from feature_status import query_features

    observations = []
    native = SimpleNamespace(Core_Game251Switch=lambda index, _value: 1 if index == 0 else -1,
                             Core_Game251MountCooldown=lambda mode: observations.append(mode) or 1)
    game = SimpleNamespace(core=native, game_bindings=compat.bindings_for('ktc-game251-hud'),
                           h_process=1, is_gameplay_ready=lambda: True, scene_identity=lambda: (1, 2, 3))
    assert query_features(game, ())['states']['mount_skill_no_cd'] is True
    native.Core_Game251MountCooldown = lambda mode: observations.append(mode) or -1
    assert 'mount_skill_no_cd' in query_features(game, ())['unknown']
    assert observations == [-1, -1]


def test_classic_hud_translation_does_not_require_the_write_profile():
    original = 0x2E37C70
    selected = compat.bindings_for('ktc-game250')
    game = SimpleNamespace(game_bindings=compat.GameBindings(selected.id, selected.hud, None))
    assert compat.hud_function(game, 0x400000, original) == 0x400000 + selected.rva(original)
    assert selected.hud.original_rva(selected.rva(original)) == original
    assert selected.hud.digests


def test_advisor_verifies_the_resolved_read_method_for_the_active_build(monkeypatch):
    from advisor_reader import verified_method
    from workshop_runtime import WorkshopUnavailable

    game = SimpleNamespace(game_bindings=compat.bindings_for('ktc-game251-hud'), module_base=0x180000000)
    code = b'new construction getter'
    proof = (0x210000, len(code), sha256(code).hexdigest())
    hud = compat.HudBindings('test', attach_layout=2, reads={'construction_more_work': proof})
    game.game_bindings = compat.GameBindings(game.game_bindings.id, hud, None)
    address = game.module_base + proof[0]
    game.read_mem = lambda at, size: code if (at, size) == (address, len(code)) else None
    method = SimpleNamespace(at=address)
    runtime = SimpleNamespace(base=game.module_base, method_info=lambda *_: method, ptr=lambda info: info.at)
    contract = {0xA5EDC0: (16, 'legacy hash')}
    assert verified_method(game, runtime, 1, 'get_NeedsMoreWork', 0, contract) is method
    method.at += 16
    with pytest.raises(WorkshopUnavailable):
        verified_method(game, runtime, 1, 'get_NeedsMoreWork', 0, contract)
    method.at = address
    code = b'new construction gettex'
    with pytest.raises(WorkshopUnavailable):
        verified_method(game, runtime, 1, 'get_NeedsMoreWork', 0, contract)
