"""Test the restored developer actions and exact game-build recovery together."""
from types import SimpleNamespace
from unittest.mock import Mock
import struct

import pytest

from campaign_tools_ui import restore_text
from save_vault import SaveVault
from workshop_commands import COMMAND_METHODS, DLC_COMMANDS, NORSE_ITEMS
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable
from workshop_switches import HIGH_RISK_COMMANDS
import workshop_dlc as dlc


BUILD = dict(version='2.4.3', revision='23537', hashes=['a'*64, 'b'*64, 'c'*64])
NEXT = dict(version='2.4.4', revision='23600', hashes=['d'*64, 'e'*64, 'f'*64])


@pytest.mark.parametrize('build_state', ('same', 'different', 'different_files', 'unknown_old', 'unknown_now'))
@pytest.mark.parametrize('restore_state', ('confirmed', 'no_confirmation', 'install_changed', 'game_started'))
def test_recovery_checks_build_and_never_overwrites_without_current_confirmation(tmp_path, build_state, restore_state):
    source = tmp_path/'global-v35'
    source.write_bytes(b'saved earlier')
    installed = [None if build_state == 'unknown_old' else BUILD]
    running = [False]
    root = tmp_path/'vault'
    vault = SaveVault(root, source, lambda: running[0], build_provider=lambda: installed[0])
    row = vault.snapshot()
    source.write_bytes(b'current progress')
    if build_state == 'different':
        installed[0] = NEXT
    elif build_state == 'different_files':
        installed[0] = dict(BUILD, hashes=NEXT['hashes'])
    elif build_state in ('unknown_old', 'same'):
        installed[0] = BUILD
    else:
        installed[0] = None
    vault = SaveVault(root, source, lambda: running[0], build_provider=lambda: installed[0])
    check = vault.inspect_restore(row['id'])
    kind = build_state.split('_')[0]
    assert check.status == kind
    _, warning = restore_text(check, row['created'])
    assert ('损坏存档' in warning) == (kind != 'same')
    assert ('2.4.3' in warning) == (build_state != 'unknown_old' or installed[0] == BUILD)
    if restore_state == 'confirmed':
        result = vault.restore(row['id'], confirmed=check)
        assert source.read_bytes() == b'saved earlier'
        assert (root/(result['recovery']+'.save')).read_bytes() == b'current progress'
        assert vault.listing()[0]['pinned']
    else:
        if restore_state == 'install_changed':
            installed[0] = dict(NEXT, revision='999')
        if restore_state == 'game_started':
            running[0] = True
        with pytest.raises(ValueError):
            vault.restore(row['id'], confirmed=None if restore_state == 'no_confirmation' else check)
        assert source.read_bytes() == b'current progress'
        assert len(vault.listing()) == 1


def test_archive_data_from_an_old_version_keeps_unknown_on_new_snapshot(tmp_path):
    source = tmp_path/'global-v35'
    source.write_bytes(b'same content')
    vault_path = tmp_path/'vault'
    old = SaveVault(vault_path, source, lambda: False).snapshot()
    vault = SaveVault(vault_path, source, lambda: False, build_provider=lambda: BUILD)
    recent = vault.snapshot()
    assert recent['id'] != old['id']
    assert vault.inspect_restore(old['id']).status == 'unknown'
    assert vault.inspect_restore(recent['id']).status == 'same'


def test_recovery_aborts_if_build_changes_during_backup(tmp_path, monkeypatch):
    source = tmp_path/'global-v35'
    source.write_bytes(b'checkpoint')
    installed = [BUILD]
    vault = SaveVault(tmp_path/'vault', source, lambda: False, build_provider=lambda: installed[0])
    point = vault.snapshot()
    confirm = vault.inspect_restore(point['id'])
    source.write_bytes(b'progress')
    original = vault.snapshot

    def snapshot(*args, **kwargs):
        saved = original(*args, **kwargs)
        installed[0] = NEXT
        return saved

    monkeypatch.setattr(vault, 'snapshot', snapshot)
    with pytest.raises(ValueError, match='重新核对'):
        vault.restore(point['id'], confirmed=confirm)
    assert source.read_bytes() == b'progress'
    assert vault.listing()[0]['pinned']


@pytest.fixture
def game(monkeypatch):
    names = {200:'CampaignSaveData', 300:'Kingdom', 400:'Game', 600:'BoatSailPosition',
             700:'WorldEatingSerpent', 710:'PersephoneCage', 720:'Damageable', 800:'EventCrownManager'}
    states = {'biome': 5, 'land': 9, 'crown': (0, 0), 'owns_hat': True, 'cage': 0,
              'fleet': 0, 'sailing': False, 'snake': True, 'online': False, 'speed': 1.,
              'item': 1, 'site': True, 'cargo': True, 'horse': 0, 'dock': 600}
    boxed = {}
    operations = []
    members = {'<SerpentLevelTrojanHorse>k__BackingField': 'horse', 'boatSailPosition': 'dock',
               '<Serpent>k__BackingField': 700, '_fsm': 7000, '_damageable': 720, 'eventCrownManager': 800,
               '_cargoData': 9200}

    def member(_runtime, _obj, name):
        item = members[name]
        return states[item] if isinstance(item, str) else item

    def native_site(_game, obj):
        return (obj, 12, 'scene', b'components') if obj else None

    def parts(_runtime, name, index, scene):
        assert scene == 12
        if (name, index) == ('PersephoneCage', 1779):
            return [710]
        if (name, index) == ('PlayerCargo', 1544):
            return [9000] if states['cargo'] else []
        raise AssertionError(name)

    def horse(_runtime, scene):
        assert scene == 12
        if not states['site']:
            raise WorkshopUnavailable('no project')
        return 10000

    def scalar(key, fmt='<i'):
        address = 100000 + len(boxed)*32
        data = states[key]
        boxed[address+0x10] = struct.pack(fmt, *(data if isinstance(data,tuple) else (data,)))
        return address

    methods = {'get_BiomeIndex':'biome', 'GetRulerItemStatus':'item', 'get_CurrentLand':'land',
               'get_hostStartedSailAway':'sailing', 'get_IsVulnerable':'snake', 'get_Current':'cage',
               'get_FleetBoatCount':'fleet', 'IsEventCrownUnlocked':'owns_hat', 'get_CurrentCrownPair':'crown'}

    def managed(obj, method, *args):
        if method in methods:
            key = methods[method]
            if method == 'GetRulerItemStatus':
                assert obj == 200 and args[0] in NORSE_ITEMS.values()
            return scalar(key, '<?' if type(states[key]) is bool else '<ii' if key == 'crown' else '<i')
        operations.append((obj, method, *args))
        if method == 'SetRulerItemLockState':
            states['item'] = 2
        return 77 if method == 'SpawnBoatAndWorkers' else 0

    def managed_rva(obj, rva, *args):
        operations.append((obj, rva, *args))
        if rva == 0x561490:
            states['crown'] = args
        return 66

    monkeypatch.setattr(dlc, 'native_site', native_site)
    monkeypatch.setattr(dlc, 'member', member)
    monkeypatch.setattr(dlc, 'components', parts)
    monkeypatch.setattr(dlc, 'horse_project', horse)
    runtime = SimpleNamespace(
        game=SimpleNamespace(fingerprint_report={'compatibility': {'verified': True}}),
        _scene_scope=(1000, 0, 0, 500, 0, 0, 0),
        refresh_scene=Mock(), ensure_debug=Mock(return_value=100),
        invoke=lambda rva: int(states['online']) if rva==0x6A03D0 else 200,
        ptr=lambda address: {1088:300, 1128:400}.get(address, address),
        class_name=lambda obj:names.get(obj, 'unknown'), get_float=lambda _rva:states['speed'],
        managed=managed, managed_rva=managed_rva,
        field=lambda obj,name: obj if name == '_cargoType' else None,
        core=SimpleNamespace(Core_ReadInt=lambda addr:3 if addr == 9200 else -1),
        read=lambda address,size: boxed.get(address, b'')[:size],
    )
    return runtime, states, operations


@pytest.mark.parametrize('code', sorted(DLC_COMMANDS))
@pytest.mark.parametrize('scope', ('supported', 'wrong_campaign', 'online', 'unverified'))
def test_each_workshop_action_at_normal_entry(game, code, scope):
    runtime, state, calls = game
    if code in NORSE_ITEMS:
        state['biome'] = 3
    if code == 'OLY_DESCEND_OLYMPUS':
        state['land'] = 10
    if scope == 'wrong_campaign':
        state['biome'] = 1
    if scope == 'online':
        state['online'] = True
    if scope == 'unverified':
        runtime.game.fingerprint_report = {}
    mapping = {code:(0,0,0,code)}
    if scope != 'supported':
        with pytest.raises(WorkshopUnavailable):
            WorkshopRuntime.execute(runtime, code, mapping)
        assert not calls
        runtime.ensure_debug.assert_not_called()
        return
    assert code in HIGH_RISK_COMMANDS
    assert WorkshopRuntime.execute(runtime, code, mapping)[0]
    if code in NORSE_ITEMS:
        assert calls == [(200, 'SetRulerItemLockState', NORSE_ITEMS[code], 2)]
        assert WorkshopRuntime.execute(runtime, code, mapping)[0]
        assert len(calls) == 1
    elif code == 'OLY_SPAWN_BOAT_WORKERS':
        assert calls == [(100, 'SpawnBoatAndWorkers', 0), (100, 0x2E2C4A0, 77)]
    elif code == 'OLY_PARTY_HAT':
        assert calls == [(800, 0x561490, 2, 1)]
        assert WorkshopRuntime.execute(runtime, code, mapping)[0]
        assert len(calls) == 1
    else:
        assert calls == [(100, COMMAND_METHODS[code][0])]


@pytest.mark.parametrize('code,key,value', [
    ('ITEM_THOR','item',0), ('OLY_CONSTRUCT_HORSE','site',False),
    ('OLY_SUMMON_HORSE_PARTS','cargo',False), ('OLY_STUN_SNEK','snake',False),
    ('OLY_SUBMERGE_SNEK','snake',False), ('OLY_DEFEAT_SNEK','snake',False),
    ('OLY_ASCEND_OLYMPUS','land',8), ('OLY_ASCEND_OLYMPUS','sailing',True),
    ('OLY_DESCEND_OLYMPUS','land',9), ('OLY_FREE_PERSEPHONE','cage',1),
    ('OLY_SPAWN_FLEET','fleet',2), ('OLY_SPAWN_BOAT_WORKERS','dock',0),
    ('OLY_PARTY_HAT','owns_hat',False), ('OLY_CONSTRUCT_HORSE','speed',0.),
])
def test_scenario_gate_prevents_side_effect(game, code, key, value):
    runtime, state, calls = game
    if code in NORSE_ITEMS:
        state['biome'] = 3
    state[key] = value
    with pytest.raises(WorkshopUnavailable):
        WorkshopRuntime.execute(runtime, code, {code:(0,0,0,code)})
    assert not calls


@pytest.mark.parametrize('first,second', [
    ('OLY_SPAWN_BOAT_WORKERS', 'OLY_SPAWN_FLEET'),
    ('OLY_SUMMON_HORSE_PARTS', 'OLY_CONSTRUCT_HORSE'),
    ('OLY_STUN_SNEK', 'OLY_SUBMERGE_SNEK'),
    ('OLY_DEFEAT_SNEK', 'OLY_ASCEND_OLYMPUS'),
])
def test_queued_world_actions_dont_overlap_on_the_same_island(game, first, second):
    runtime, _, calls = game
    mapping = {first:(0,0,0,first), second:(0,0,0,second)}
    assert WorkshopRuntime.execute(runtime, first, mapping)[0]
    old = list(calls)
    with pytest.raises(WorkshopUnavailable, match='正在结算'):
        WorkshopRuntime.execute(runtime, second, mapping)
    assert calls == old
    runtime._scene_scope = (1000, 0, 0, 501, 0, 0, 0)
    assert WorkshopRuntime.execute(runtime, second, mapping)[0]
