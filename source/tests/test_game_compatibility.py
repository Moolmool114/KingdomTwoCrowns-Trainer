from hashlib import sha256
from pathlib import Path
import struct
from types import SimpleNamespace

import pefile

import game_compatibility as compat
from game_native_contracts import RELOCATED_WORLD_AUTH_PREFIX, WORLD_AUTH_PREFIX, world_authority_matches


SOURCE = Path(__file__).resolve().parents[1]


def test_mapped_game_identity_survives_wrapper_changes(tmp_path, monkeypatch):
    # Use the project's small test DLL as a PE specimen. Nothing is loaded or executed.
    fixture = SOURCE / 'hud_positions.dll'
    if not fixture.is_file():
        fixture = SOURCE / 'build/native/hud_positions.dll'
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
    bindings = compat.GameBindings('test', selected.native_layout, selected.relocated_from,
                                  selected.relocated_until, selected.displacement,
                                  {old_digest: sha256(new_bytes).hexdigest()})
    game = SimpleNamespace(game_bindings=bindings, module_base=0x400000)
    expected = game.module_base + selected.rva(0x6A0100)
    game.read_mem = lambda address, size: RELOCATED_WORLD_AUTH_PREFIX if address == expected else WORLD_AUTH_PREFIX

    assert selected.rva(selected.relocated_from - 1) == selected.relocated_from - 1
    assert selected.original_rva(expected - game.module_base) == 0x6A0100
    assert selected.rva(0x3FE1440) == 0x3FE1440  # Managed data slot, not code.
    assert world_authority_matches(game)
    assert compat.matches_contract(game, new_bytes, old_digest)
    assert not compat.matches_contract(game, original_bytes, old_digest)
    assert not compat.matches_contract(game, None, old_digest)

    game.game_bindings = compat.BASE_BINDINGS
    assert world_authority_matches(game)
    assert compat.matches_contract(game, original_bytes, old_digest)
