"""Steam 27502081. Test with real on-disk files and separately verify cross-version guards."""
from hashlib import file_digest, sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pefile
import pytest

from game_compatibility import binding_profile, bindings_for, find_binding_family, matches_contract
from workshop_runtime import WorkshopUnavailable

ROOT = Path(__file__).resolve().parents[1]
BUILD = 'ktc-game255'
PROFILE = binding_profile(BUILD)
CURRENT = bindings_for(BUILD)
ASSEMBLY = '8ef2c0efa469eed69bfb4fea0372b49dad1450f047bda9804266adec8301aa2a'


@pytest.fixture(scope='module')
def stock(installed_game_image):
    with installed_game_image.open('rb') as handle:
        if file_digest(handle, 'sha256').hexdigest() != ASSEMBLY:
            pytest.skip('Requires stock Windows x64 Steam 2.5.5 (27502081)')
    with pefile.PE(str(installed_game_image), fast_load=True) as image:
        yield image


def test_distinct_binding_and_workshop_indices():
    from advisor_reader import _lock_reason
    from advisor_model import LOCKS
    from game_compatibility import workshop_type_index

    assert PROFILE['steam_build'] == '27502081' and PROFILE['exact_image_only']
    assert PROFILE['sha256']['GameAssembly.dll'] == ASSEMBLY
    assert CURRENT.classic_writes and not CURRENT.hud_only
    assert (CURRENT.native_layout, CURRENT.native_attach_layout) == (3, 7)
    assert [bindings_for('ktc-game25'+str(i)).native_attach_layout for i in range(1, 5)] == [3, 4, 5, 6]
    assert CURRENT.hud.id == 'ktc-game255-hud'
    game = SimpleNamespace(game_bindings=CURRENT)
    indices = dict(Tile=2418, Banker=181, Cabin=333, PlayerCargo=1634,
                   PersephoneCage=1910, AssembledBuildProject=3072)
    for name, index in indices.items():
        assert workshop_type_index(game, name, -1) == index
    assert LOCKS[_lock_reason(game, 21)] == '拉神岛任务未完成'
    assert LOCKS[_lock_reason(game, 22)] == '未锁定'
    with pytest.raises(WorkshopUnavailable):
        _lock_reason(game, 23)
    game.game_bindings = bindings_for('ktc-game254')
    assert workshop_type_index(game, 'Tile', -1) == 2417
    for addr in CURRENT.write.rva_map:
        assert CURRENT.original_rva(CURRENT.rva(addr)) == addr
    for addr in CURRENT.write.layout_rvas:
        assert CURRENT.layout_reference(CURRENT.layout_rva(addr)) == addr


def test_exact_file_identity_and_status(stock, installed_game_image, tmp_path):
    from game_fingerprint import FingerprintCollector
    from game_interface_status import interface_rows

    info = FingerprintCollector(tmp_path).collect(installed_game_image.parent, force=True)
    assert info['game_version'] == '2.5.5'
    assert info['compatibility']['binding_family'] == BUILD
    assert info['compatibility']['verified'] and all(info['build_checks'].values())
    rows = {entry.key: status for entry, status, _ in interface_rows(fingerprint=info)}
    for key in ('runtime:battle_observer', 'runtime:arena', 'runtime:building_editor'):
        assert rows[key] == 'matched'
    def identify(dll=ASSEMBLY, metadata=PROFILE['metadata_sha256'], unity=PROFILE['unity_sha256']):
        return find_binding_family(installed_game_image, unity, metadata, assembly_digest=dll)
    assert identify()['id'] == BUILD
    assert identify(dll='0'*64) is None
    assert identify(unity='0'*64) is None
    assert identify(metadata=binding_profile('ktc-game254')['metadata_sha256']) is None


def test_unchanged_core_slots_match_exactly_once(stock):
    signatures = json.loads((ROOT / 'game255_signatures.json').read_bytes())
    active = [entry for entry in signatures if entry['pattern']]
    assert len(signatures) == 36 and len(active) == 32
    for entry in active:
        pattern = bytes.fromhex(entry['pattern'])
        locations = []
        for section in stock.sections:
            if not section.Characteristics & 0x20000000:
                continue
            start = section.PointerToRawData
            end = start + section.SizeOfRawData
            offset = stock.__data__.find(pattern, start, end)
            if offset >= 0:
                assert stock.__data__.find(pattern, offset + 1, end) == -1
                locations.append(section.VirtualAddress + offset - start + entry['match_offset'])
        assert len(locations) == 1, entry['name']
        original = bytes.fromhex(entry['orig'])
        assert stock.get_data(locations[0], len(original)) == original


def test_hud_building_wallet_authority_and_worker(stock):
    from advisor_reader import LOCK_CONTRACTS_251
    from building_editor import GAME251_METHODS
    from diagnostic_incidents import CAPACITY_BOUND_251, CAPACITY_ENTRIES_251
    from game_native_contracts import world_authority_matches
    import worker_courage as worker

    base = stock.OPTIONAL_HEADER.ImageBase
    game = SimpleNamespace(game_bindings=CURRENT, module_base=base,
                           read_mem=lambda addr, n: stock.get_data(addr-base, n))
    assert world_authority_matches(game)
    game.read_mem = lambda addr, n: bytes(n)
    assert not world_authority_matches(game)
    assert len(CURRENT.hud.reads) == 27
    for key, (addr, n, digest) in CURRENT.hud.reads.items():
        assert sha256(stock.get_data(addr, n)).hexdigest() == digest, key
    locks = [(addr, n, digest) for addr, (n, digest) in LOCK_CONTRACTS_251.items()]
    for addr, n, digest in [*GAME251_METHODS.values(), *locks]:
        assert matches_contract(game, stock.get_data(CURRENT.layout_rva(addr), n), digest), hex(addr)
    for addr, value in (CAPACITY_BOUND_251, *CAPACITY_ENTRIES_251):
        original = bytes.fromhex(value)
        assert stock.get_data(CURRENT.layout_rva(addr), len(original)) == original
    for addr, n, digest in (worker.DECISION_251, worker.FEAR_251, worker.FACTORY_251, worker.ROUTINE_251):
        assert matches_contract(game, stock.get_data(CURRENT.rva(addr), n), digest)
    addr, n, _ = worker.DECISION_251
    start = CURRENT.rva(addr)
    fear = CURRENT.rva(worker.FEAR_251[0])
    assert worker.verified_branch(stock.get_data(start, n), start, fear, is_251=True) == worker.PATCH_OFFSET_251


def test_battle_event_contracts(stock, installed_game_image):
    from build_battle_observer import verify_image
    path = ROOT/'battle_observer_contracts_game255.json'
    body = json.loads(path.read_bytes())
    assert body['game_build'] == 27502081 and len(body['taps']) == 14
    assert verify_image(installed_game_image, path)


def test_workshop_types_and_every_registered_command(stock, installed_game_image):
    from game_adaptation_metadata import GameDeclarations, workshop_class_index, workshop_declarations
    from game_compatibility import CORE_GAME_FILES
    from game_interface_status import inventory_entries

    root = installed_game_image.parent
    assert workshop_class_index(root, PROFILE['metadata_sha256']) == 607
    assert workshop_class_index(root, '0' * 64) is None
    expected = {'DebugTools': 607, **PROFILE['workshop_classes']}
    matches = {key: [] for key in expected}
    with (root / CORE_GAME_FILES[-1]).open('rb') as stream:
        catalog = GameDeclarations(stream)
        for index, name, namespace in catalog.type_names():
            name = name.decode('utf-8')
            if name in matches:
                matches[name].append((namespace, index - catalog.start))
    for name, index in expected.items():
        namespace = b'AssembledBuildProject' if name == 'AssembledBuildProject' else b''
        assert matches[name] == [(namespace, index)], name
    keys = {row.key for row in inventory_entries()
            if row.key.startswith('DebugTools.') and '/' in row.key}
    assert len(keys) >= 65
    assert workshop_declarations(root, keys) == dict.fromkeys(keys, 'found')


@pytest.mark.parametrize('preset, capacity, scale', [('1.25×', 43, .50), ('1.5×', 52, .45), ('2×', 70, .40)])
def test_255_purse_uses_calibrated_p1_geometry(preset, capacity, scale):
    import physical_purse as purse

    engine = purse.PhysicalPurse(SimpleNamespace(game_bindings=CURRENT))
    profile = engine.profile(SimpleNamespace(name='CurrencyBag P1'), preset)
    assert profile == purse.PurseProfile(scale, capacity, ('BagCoin', 'BagGem'))
    with pytest.raises(WorkshopUnavailable):
        engine.profile(SimpleNamespace(name='CurrencyBag P2'), preset)


def test_purse_cannot_fall_back_to_previous_build():
    import physical_purse as purse

    assert purse.PURSE_BUILDS[BUILD] == '27502081'
    assert purse.PREFAB_SWAPS[BUILD] == (0xCAB3D48, 0x2BF76E0)
    assert purse.load_profiles('27444405')
    engine = purse.PhysicalPurse(SimpleNamespace(game_bindings=CURRENT))
    assert engine.profiles is purse.load_profiles('27502081')
    assert engine.profiles is not purse.load_profiles('27444405')
    with pytest.raises(WorkshopUnavailable):
        engine.profile(SimpleNamespace(name='unknown bag'), '2×')
