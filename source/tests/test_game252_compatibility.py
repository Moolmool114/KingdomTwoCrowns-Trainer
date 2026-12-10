"""The 2.5.2 assembly has layout-3 fields and its own native image gate."""
from hashlib import file_digest, sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pefile
import pytest

from advisor_reader import LOCK_CONTRACTS_251
from battle_events import BattleObserverReader
from building_editor import GAME251_METHODS
from build_battle_observer import verify_image
from diagnostic_incidents import CAPACITY_BOUND_251, CAPACITY_ENTRIES_251
from game_compatibility import binding_profile, bindings_for, find_binding_family, matches_contract
from game_native_contracts import world_authority_matches
import worker_courage as worker


ROOT = Path(__file__).resolve().parents[1]
BUILD = 'ktc-game252'


def test_game252_uses_a_distinct_native_attach_gate():
    old, current = bindings_for('ktc-game251'), bindings_for(BUILD)
    assert (old.native_layout, old.native_attach_layout) == (3, 3)
    assert (current.native_layout, current.native_attach_layout) == (3, 4)
    assert current.classic_writes and current.hud.id == 'ktc-game252-hud'
    assert current.rva(0x65F860) != old.rva(0x65F860)
    assert current.layout_reference(current.layout_rva(0x1E56580)) == 0x1E56580
    assert len(current.write.layout_rvas) == len(current.write.reverse_layout_rvas)


@pytest.fixture(scope='module')
def game252_pe(installed_game_image):
    profile = binding_profile(BUILD)
    with installed_game_image.open('rb') as stream:
        digest = file_digest(stream, 'sha256').hexdigest()
    if digest != profile['sha256']['GameAssembly.dll']:
        pytest.skip('Requires the exact installed Steam 2.5.2 build 27257709')
    with pefile.PE(str(installed_game_image), fast_load=True) as image:
        yield image


def test_game252_profile_matches_the_installed_fingerprint(game252_pe, installed_game_image):
    row = binding_profile(BUILD)
    assert find_binding_family(installed_game_image, row['unity_sha256'], row['metadata_sha256'],
                               assembly_digest=row['sha256']['GameAssembly.dll'])['id'] == BUILD
    assert find_binding_family(installed_game_image, row['unity_sha256'], row['metadata_sha256'],
                               assembly_digest='0' * 64) is None


def test_game252_all_core_entries_are_unique(game252_pe):
    signatures = json.loads((ROOT / 'game252_signatures.json').read_text(encoding='utf-8'))
    sections = [(section.VirtualAddress, section.get_data()) for section in game252_pe.sections
                if section.Characteristics & 0x20000000]
    active = [row for row in signatures if row['pattern']]
    assert len(signatures) == 36 and len(active) == 32
    for row in active:
        pattern = bytes.fromhex(row['pattern'])
        hits = []
        for base, section in sections:
            start = section.find(pattern)
            if start >= 0:
                assert section.find(pattern, start + 1) < 0, row['name']
                hits.append(base + start + row['match_offset'])
        assert len(hits) == 1, row['name']
        original = bytes.fromhex(row['orig'])
        assert game252_pe.get_data(hits[0], len(original)) == original


def test_game252_relocated_hud_building_wallet_and_authority_contracts(game252_pe):
    current = bindings_for(BUILD)
    base = game252_pe.OPTIONAL_HEADER.ImageBase
    game = SimpleNamespace(game_bindings=current, module_base=base,
                           read_mem=lambda address, size: game252_pe.get_data(address - base, size))
    assert world_authority_matches(game)
    assert not world_authority_matches(SimpleNamespace(game_bindings=current, module_base=base,
                                                        read_mem=lambda _address, size: bytes(size)))
    for key, (rva, size, expected) in current.hud.reads.items():
        assert sha256(game252_pe.get_data(rva, size)).hexdigest() == expected, key
    locks = [(rva, size, digest) for rva, (size, digest) in LOCK_CONTRACTS_251.items()]
    for rva, size, expected in [*GAME251_METHODS.values(), *locks]:
        assert matches_contract(game, game252_pe.get_data(current.layout_rva(rva), size), expected), hex(rva)
    for rva, entry in (CAPACITY_BOUND_251, *CAPACITY_ENTRIES_251):
        original = bytes.fromhex(entry)
        assert game252_pe.get_data(current.layout_rva(rva), len(original)) == original, hex(rva)


def test_game252_worker_branch_uses_the_verified_fear_callee(game252_pe):
    current = bindings_for(BUILD)
    game = SimpleNamespace(game_bindings=current)
    for rva, size, expected in (worker.DECISION_251, worker.FEAR_251, worker.FACTORY_251, worker.ROUTINE_251):
        body = game252_pe.get_data(current.rva(rva), size)
        assert matches_contract(game, body, expected), hex(rva)
    rva, size, _ = worker.DECISION_251
    target = current.rva(rva)
    fear = current.rva(worker.FEAR_251[0])
    assert worker.verified_branch(game252_pe.get_data(target, size), target, fear, is_251=True) == worker.PATCH_OFFSET_251


def test_game252_observer_uses_pinned_instruction_boundaries(game252_pe, installed_game_image):
    assert verify_image(installed_game_image, ROOT / 'battle_observer_contracts_game252.json')


@pytest.mark.parametrize('family', ['ktc-game251-hud', 'ktc-game251', BUILD])
def test_only_the_game252_attach_layout_reopens_the_modern_observer(family, monkeypatch):
    monkeypatch.setattr('battle_events.time.monotonic_ns', lambda: 123456)
    configured = []

    def configure(enabled, epoch):
        configured.append((enabled, epoch))
        return 1

    def drain(_batch, _capacity, info, _count):
        info[0], info[1], info[7] = 1, configured[-1][1], 1
        return 0

    core = SimpleNamespace(Core_BattleObserverConfigure=configure, Core_BattleObserverDrain=drain)
    game = SimpleNamespace(game_bindings=bindings_for(family), core=core,
                           _battle_observation_requested=True, _scene_generation=1)
    reader = BattleObserverReader()
    first = reader.read(game, now=1.)
    if family != BUILD:
        assert first is None and not configured and reader.metrics['state'] == 'unavailable'
        return
    assert first and first['verified'] and configured == [(1, first['epoch'])]
    assert reader.read(game, now=1.2) is first
    game._scene_generation = 2
    second = reader.read(game, now=1.3)
    assert second['epoch'] != first['epoch']
    assert configured[-2:] == [(0, first['epoch']), (1, second['epoch'])]
    game._battle_observation_requested = False
    assert reader.read(game, now=1.4) is None and configured[-1] == (0, second['epoch'])
    requests = len(configured)
    assert reader.read(game, now=2.) is None and len(configured) == requests
