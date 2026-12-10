from collections import Counter
import ctypes
from pathlib import Path
import struct
from threading import Lock
from types import SimpleNamespace
import tkinter as tk

import pytest

import developer_selfcheck as selfcheck
import workshop_play
from workshop_author_ui import CAPTIONS, PLAY_ROWS, WorkshopAuthorUI
from workshop_play import ACTIONS, CHOICES, OPTIONS, QUESTS, PlayControls, WorkshopUnavailable
import workshop_runtime as bridge
from test_startup_agreement_r84 import main


def test_every_choice_refers_to_a_visible_workshop_action():
    assert all(key in ACTIONS and group in CHOICES for key, group in OPTIONS.items())
    assert set(QUESTS) <= ACTIONS.keys()
    assert set(CAPTIONS) == {action.section for action in ACTIONS.values()}
    displayed = Counter()
    for section, rows in PLAY_ROWS.items():
        for choice, buttons in rows:
            for code, glyph in buttons:
                assert ACTIONS[code].section == section and glyph
                if code in OPTIONS:
                    assert OPTIONS[code] == choice
                displayed[code] += 1
    assert displayed == Counter(ACTIONS.keys())
    assert len(CHOICES['bookmark']) == 5
    assert len(CHOICES['unit']) == 5


def test_release_console_removes_only_its_game_start_handler():
    runtime = bridge.WorkshopRuntime.__new__(bridge.WorkshopRuntime)
    runtime.game = SimpleNamespace(get_managers_inst=lambda: 100)
    runtime.base = 0x180000000
    root, debug, event = 300, 500, 700
    entries = [901, 902, 903]
    references = {101: root, root: 0x1000, 0x10B8: 0x2000, 0x2008: event,
                  901 + 0x20: debug, 902 + 0x20: 600, 903 + 0x20: debug,
                  901 + 0x10: runtime.base + 0x51D6D0, 903 + 0x10: 10}
    runtime.class_name = lambda obj: {root: 'Game', 800: 'Delegate[]'}.get(obj, '')
    runtime.fields = lambda obj: {'OnGameStart': 8} if obj == root else {}
    runtime.field = lambda obj, key: obj + {'game': 1, 'm_target': 0x20, 'method_ptr': 0x10}[key]
    runtime.ptr = lambda address: references.get(address, 0)
    runtime.method = lambda *_: 0x51D6D0
    runtime.method_info = lambda *_: 1000
    runtime.managed = lambda *_: 800
    runtime.array = lambda _: list(entries)

    def remove(obj, info, entry):
        assert (obj, info, entry) == (0, 1000, 901)
        entries.remove(entry)

    runtime.managed_info = remove
    runtime._remove_owned_debug_start_listener(debug)
    assert entries == [902, 903]


@pytest.mark.parametrize('code, option', [('CAM_BOOKMARK_LOAD', -1), ('CAM_BOOKMARK_SAVE', 5),
                                         ('SPAWN_UNIT', 8), ('DIRECTOR_RATE', True),
                                         ('PORTALS_OPEN', 1), ('unsupported', 0)])
def test_unsupported_commands_and_values_never_enter_game(code, option):
    with pytest.raises(WorkshopUnavailable):
        PlayControls(None).use(code, option)


def test_game251_workshop_switches_keep_other_native_actions_blocked(monkeypatch):
    import feature_memory
    from game_compatibility import bindings_for

    calls = []
    game = SimpleNamespace(game_bindings=bindings_for('ktc-game251-hud'), is_gameplay_ready=lambda: True,
                           core=SimpleNamespace(Core_Game251Switch=lambda slot, state: calls.append((slot, state)) or state))
    flags = PlayControls(SimpleNamespace(game=game, refresh_scene=lambda: None, check_scene=lambda: None))
    profile = {'label': '战役1 · 经典'}
    monkeypatch.setattr(feature_memory, 'SaveIdentityReader', lambda _: SimpleNamespace(sample=lambda: profile))
    for code in ('MOVEMENT_STOP', 'MOVEMENT_RESUME', 'STEED_REPLACE', 'STEED_KEEP'):
        assert flags.use(code, 0)
    assert calls == [(11, 1), (11, 0), (12, 1), (12, 0)]
    with pytest.raises(WorkshopUnavailable):
        flags.use('SPAWN_UNIT', 0)
    profile['label'] = '挑战1 · 经典'
    with pytest.raises(WorkshopUnavailable):
        flags.use('MOVEMENT_STOP', 0)
    assert len(calls) == 4


def test_game251_clock_buttons_check_scope_and_retain_the_blood_moon_message(monkeypatch):
    import feature_memory
    from game_compatibility import bindings_for

    calls = []
    profile = {'label': '战役1 · 法老之地'}

    def clock(option, out):
        calls.append(option)
        if option == 0:
            return -2
        out._obj.value = 8 if option == 4 else 2
        return 1

    monkeypatch.setattr(feature_memory, 'SaveIdentityReader', lambda _: SimpleNamespace(sample=lambda: profile))
    game = SimpleNamespace(game_bindings=bindings_for('ktc-game251-hud'), is_gameplay_ready=lambda: True,
                           core=SimpleNamespace(Core_Game251ClockRate=clock))
    controls = PlayControls(SimpleNamespace(game=game, refresh_scene=lambda: None, check_scene=lambda: None))
    assert '2 倍' in controls.use('DIRECTOR_RATE', 1)
    assert '8 倍' in controls.use('DIRECTOR_FASTER', 0)
    with pytest.raises(WorkshopUnavailable, match='血月'):
        controls.use('DIRECTOR_RATE', 0)
    profile['label'] = '挑战1 · 经典'
    with pytest.raises(WorkshopUnavailable, match='战役地图'):
        controls.use('DIRECTOR_FASTER', 0)
    assert calls == [1, 4, 0]


def test_inspection_export_exists_but_has_no_side_effect_without_game(main):
    path = main._find_trainer_core_dll()
    assert path, 'Build the local trainer core before running native checks.'
    core = ctypes.CDLL(path)
    assert selfcheck.inspect_hooks(SimpleNamespace(core=core), (0, 100, 110, 999)) == {
        str(i): {'state': 'unreadable', 'address': '0x0', 'receipt': '0000000000000000'}
        for i in (0, 100, 110, 999)}


@pytest.mark.parametrize('spawn', [False, True])
def test_managed_marshalling_writes_every_argument_and_exception_slot(monkeypatch, spawn):
    buffer_address, info, parameters = 0x12340000, 0x1000, 0x2000
    primitive = (1, 2, 3, 4, 5, 6, 7)
    spawned = (0x9900, 0.0, bytes(16), 1, -1)
    types = (0x1C, 0x0C, 0x15, 0x02, 0x06) if spawn else (0x08,) * 7
    arguments = spawned if spawn else primitive
    offsets = tuple(0x3000 + i * 0x20 for i in range(len(types)))
    fields = {info: 0xE00000 + 0x51FE30, info + 0x30: parameters,
              **{parameters + 8 * i: offset for i, offset in enumerate(offsets)}}
    type_fields = {offset + 0xA: code for offset, code in zip(offsets, types)}
    written = []
    invoked = []

    class Buffer:
        def __enter__(self):
            return buffer_address

        def __exit__(self, *_):
            return False

    def write(address, data, count):
        assert address == buffer_address
        written.append(bytes(data[:count]))
        return True

    def invoke(_fn, bound, _obj, params, exception, result):
        assert (bound, params) == (info, buffer_address)
        invoked.append(exception)
        result._obj.value = 42
        return 1

    monkeypatch.setattr(bridge, 'configure_memory_api', lambda: None)
    monkeypatch.setattr(bridge, 'RemoteScratch', lambda *_args, **_kwargs: Buffer())
    core = SimpleNamespace(Core_GetProcessHandle=lambda: 2, Core_ReadByte=type_fields.get,
                           Core_ReadInt=lambda _at: 0, Core_IsValidPtr=lambda at: at == spawned[0],
                           Core_WriteProcessMem=write, Core_CallMainThreadMethod4=invoke)
    runtime = SimpleNamespace(game=None, core=core, base=0xE00000, ptr=lambda at: fields.get(at, 0),
                              check_scene=lambda: None, exports=lambda: {'il2cpp_runtime_invoke': 20})
    assert bridge.WorkshopRuntime.managed_info(runtime, 0xAA00, info, *arguments) == 42
    raw, = written
    stride = 16 if spawn else 8
    exception = 64 + 7 * stride
    assert invoked == [buffer_address + exception] and len(raw) == exception + 8
    for i, value in enumerate(arguments):
        pointer, = struct.unpack_from('<Q', raw, 8 * i)
        if spawn and i == 0:
            assert pointer == value
            continue
        offset = 64 + i * stride
        assert pointer == buffer_address + offset
        if isinstance(value, bytes):
            assert raw[offset:offset + len(value)] == value
        else:
            actual, = struct.unpack_from('<f' if isinstance(value, float) else '<q', raw, offset)
            assert actual == value


def test_camera_releases_at_actual_position_and_only_once(monkeypatch):
    scene, debug, camera = (10, 20, 30, 40, 41, 50, 51), 60, 50
    addresses = {'_panPin': 70, '_panning': camera + 0xFC, '_panTo': camera + 0x100}
    fields = {addresses['_panPin']: 0., addresses['_panning']: 1, addresses['_panTo']: 0.}
    calls = []
    state = {'x': -.5}
    monkeypatch.setattr(workshop_play, 'has_local_second_player', lambda *_: False)
    connection = Lock()
    game = SimpleNamespace(scene_identity=lambda: scene, get_transform_x=lambda _: state['x'],
                           _connection_lock=connection)
    runtime = SimpleNamespace(game=game, ensure_debug=lambda: debug, camera=lambda: camera,
                              field=lambda _, name: addresses[name], read=lambda address, size: struct.pack(
                                  '<B' if size == 1 else '<f', fields[address]),
                              managed=lambda *args: calls.append(args),
                              managed_rva=lambda *args: calls.append(args))
    controls = PlayControls(runtime)
    controls.scope = scene
    info = (camera, scene[1], 1)
    controls.camera_action('CAM_PIN_SET', 0, *info)
    controls.camera_action('CAM_PIN_RELEASE', 0, *info)
    controls.camera_action('CAM_PIN_PAN', 0, *info)
    controls.observe_pin_pan()
    assert calls == [(debug, 'OnButtonSetPin'), (camera, 'StopPan'), (debug, 'OnButtonPanToPin')]
    state['x'] = -.125
    with connection:
        controls.observe_pin_pan()
        assert controls.pin_release and len(calls) == 3
    controls.observe_pin_pan()
    assert calls[-1] == (camera, 0x660E10, -.125, 0)
    assert controls.pin == 0. and not controls.pin_moving and not controls.pin_release


@pytest.mark.parametrize('reason', ['scene', 'split', 'retargeted'])
def test_camera_does_not_restore_stale_pin(monkeypatch, reason):
    scene = (10, 20, 30, 40, 41, 50, 51)
    monkeypatch.setattr(workshop_play, 'has_local_second_player', lambda *_: reason == 'split')
    game = SimpleNamespace(scene_identity=lambda: None if reason == 'scene' else scene,
                           get_transform_x=lambda _: pytest.fail('unexpected stale Transform read'))
    runtime = SimpleNamespace(game=game, field=lambda obj, name: obj + {'_panning': 0xFC, '_panTo': 0x100}[name],
                              read=lambda _, size: b'\x01' if size == 1 else struct.pack('<f', 10.))
    controls = PlayControls(runtime)
    controls.scope, controls.pin = scene, 0.
    controls.pin_moving = controls.pin_release = True
    controls.observe_pin_pan()
    assert not controls.pin_moving and not controls.pin_release


def test_stale_camera_bookmark_does_not_move_or_stop_the_camera(monkeypatch):
    camera, debug, slots = 50, 60, 100
    monkeypatch.setattr(workshop_play, 'has_local_second_player', lambda *_: False)
    monkeypatch.setattr(workshop_play, 'member', lambda *_: slots)
    runtime = SimpleNamespace(
        ensure_debug=lambda: debug, camera=lambda: camera,
        read=lambda address, _size: struct.pack('<I', 5) if address == slots + 0x18 else struct.pack('<f', 20.),
        managed=lambda *_: pytest.fail('unexpected camera write'))
    controls = PlayControls(runtime)
    controls.bookmarks[0] = 15.
    with pytest.raises(WorkshopUnavailable, match='书签已变化'):
        controls.camera_action('CAM_BOOKMARK_LOAD', 0, camera, 20, 1)
    assert not controls.bookmarks


def test_closing_restores_clock_after_verify_failure_and_camera_change(monkeypatch):
    scene = (10, 20, 30, 40, 41, 50, 51)
    director, director_native = 60, 61
    state = {'scene': scene, 'speed': 1.}
    monkeypatch.setattr(workshop_play, 'value', lambda *args, **kwargs: False)
    game = SimpleNamespace(scene_identity=lambda: state['scene'])

    def managed(obj, method, speed):
        assert (obj, method) == (director, 'AdjustTime')
        state['speed'] = speed
        if speed != 1.:
            raise WorkshopUnavailable('write executed, result unavailable')

    runtime = SimpleNamespace(game=game, ptr=lambda at: {scene[0] + 0x30: director, director + 0x10: director_native}.get(at),
                              class_name=lambda _: 'Director', field=lambda *_: 80,
                              read=lambda *_: struct.pack('<f', state['speed']), managed=managed,
                              check_process=lambda: None, refresh_scene=lambda: None)
    controls = PlayControls(runtime)
    controls.scope = scene
    with pytest.raises(WorkshopUnavailable, match='write executed'):
        controls.set_clock('DIRECTOR_RATE', 1, scene[0])
    assert state['speed'] == 2.
    state['scene'] = (*scene[:5], 70, 71)
    runtime._scene_scope = state['scene']
    monkeypatch.setattr(workshop_play, 'local_campaign', lambda runtime: 100)
    controls.controlled = True
    with pytest.raises(WorkshopUnavailable, match='请先交回君主控制'):
        controls.require_ruler_control()
    controls.scene()
    assert controls.controlled
    controls.controlled = False
    assert controls.close()
    assert state['speed'] == 1. and controls.clock is None


def test_failed_spawn_location_switch_is_restored(monkeypatch):
    import workshop_spawn

    state = {'flag': 0}
    monkeypatch.setattr(workshop_spawn, 'prefab', lambda *_: 10)

    def managed(_obj, method, *_params):
        assert method == 'OnButtonSpawnOnCamera'
        state['flag'] ^= 1
        if state['flag']:
            raise WorkshopUnavailable('write executed, result unavailable')

    runtime = SimpleNamespace(field=lambda *_: 80, read=lambda *_: bytes((state['flag'],)),
                              managed=managed, check_scene=lambda: None)
    controls = PlayControls(runtime)
    controls.spawn_at_camera = True
    with pytest.raises(WorkshopUnavailable, match='write executed'):
        controls.spawn_unit(60, 0, 40, 1)
    assert state['flag'] == 0


@pytest.mark.parametrize('enable, outcome', [('active', 'passed'), ('foreign', 'failed'),
                                            ('raise', 'failed'), ('dirty_restore', 'restore_failed')])
def test_failure_still_attempts_restore_and_compares_actual_bytes(monkeypatch, tmp_path, enable, outcome):
    game = SimpleNamespace(pid=7, core=SimpleNamespace(Core_GetCheat=lambda i: game.on,
                           Core_IsAttached=lambda: True), on=False, scene_identity=lambda: (1, 2, 3, 4, 5, 6, 7))
    state = {'bytes': 'original'}
    calls = []

    def set_cheat(id_, desired):
        calls.append((id_, desired))
        game.on = desired
        state['bytes'] = ('foreign' if enable == 'foreign' else 'installed') if desired else (
            'foreign' if enable == 'dirty_restore' else 'original')
        if desired and enable == 'raise':
            raise RuntimeError('test exception after partial native activation')
        return True

    game.set_cheat = set_cheat
    monkeypatch.setattr(selfcheck, 'memory_snapshot', lambda g, scope: {'coins': 10})
    monkeypatch.setattr(selfcheck, 'inspect_hooks', lambda g, hooks: {
        str(i): {'state': state['bytes'], 'receipt': state['bytes']} for i in hooks})
    trace = []
    session = selfcheck.Session(game, tmp_path, trace.append)
    with (tmp_path / 'result.jsonl').open('w', encoding='utf-8') as session.log:
        assert session.check(selfcheck.CHECKS[0], selfcheck.game_scope(game), 1) == outcome
    assert calls == [(0, True), (0, False)]
    assert trace[-1]['result'] == outcome
    if enable == 'raise':
        assert 'RuntimeError' in next(row['stack'] for row in trace if row['event'] == 'enable_error')


def test_cancellation_or_unarmed_runner_creates_no_unexpected_game_actions(monkeypatch, tmp_path):
    session = selfcheck.Session(None, tmp_path)
    with pytest.raises(WorkshopUnavailable):
        session.execute('once')
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(session, 'run', lambda mode, backup: Counter(cancelled=1))
    path, result = session.execute('once', authorized=True)
    assert result == {'cancelled': 1}
    assert 'manual' in path.read_text(encoding='utf-8')


def test_author_ui_gate_and_native_dialog(tmp_path, ui_root):
    owner = WorkshopAuthorUI()
    root = owner.root = tk.Toplevel(ui_root)
    root.withdraw()
    try:
        owner.build_author_selfcheck(root, tmp_path)
        assert not root.winfo_children()
        root._crownwatch_can_debug = True
        owner.build_author_selfcheck(root, tmp_path)
        assert not root.winfo_children()
        root._crownwatch_author_debug = True
        owner.build_author_selfcheck(root, tmp_path)
        assert root.winfo_children()
        owner.open_author_selfcheck()
        dialog = owner._selfcheck_dialog.top
        owner.open_author_selfcheck()
        assert owner._selfcheck_dialog.top is dialog
        assert len(owner._selfcheck_buttons) == 3
        root._crownwatch_author_debug = False
        owner.sync_author_selfcheck()
        assert dialog.state() == 'withdrawn'
        assert not owner._selfcheck_launcher._rim.winfo_manager()
        root._crownwatch_author_debug = True
        owner.sync_author_selfcheck()
        assert owner._selfcheck_launcher._rim.winfo_manager()
    finally:
        root.destroy()
