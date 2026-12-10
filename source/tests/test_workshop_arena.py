from threading import Event
from types import SimpleNamespace as NS
from unittest.mock import Mock
import logging
import struct
import pytest
from game_compatibility import bindings_for
from workshop_arena_instances import ArenaInstances
from workshop_play import PlayControls, WorkshopUnavailable, WorkshopWriteUnconfirmed
import workshop_spawn as sp
import workshop_play


def test_arena_catalog_covers_affiliations_without_exposing_player_or_stale_objects(monkeypatch):
    names = ('Troll', 'Archer', 'Deer', 'Wolf P1', 'Catapult', 'Player', 'Portal', 'Missing')
    monkeypatch.setattr(sp, 'native_catalog', lambda _: {name.lower(): (name, i+1) for i, name in enumerate(names)})
    rows = sp.arena_catalog(NS(ptr=lambda ptr: ptr != 24))
    assert [(row[0], row[1]) for row in rows] == [
        ('troll', '敌方'), ('archer', '王国'), ('deer', '动物'), ('wolf p1', '坐骑'), ('catapult', '物件与其他')]


@pytest.mark.parametrize('roster', [(), (('troll', 0, False),), (('troll', True, False),),
    (('troll', 64, False), ('knight', 1, True)), (('player', 1, False),), (('troll', 1, 0),)])
def test_invalid_arena_roster_is_rejected_before_game_access(roster):
    with pytest.raises(WorkshopUnavailable):
        PlayControls(None).arena_spawn(roster, (), Event())


@pytest.fixture
def arena(monkeypatch):
    scope = (1, 2, 3, 4, 5, 6, 7)
    game = NS(_feature_epoch=9)
    runtime = NS(game=game, _scene_scope=scope, ptr=lambda _: 1,
                 ensure_debug=lambda: 900, check_scene=Mock())
    controls = PlayControls(runtime)
    controls.arena_context = lambda: scope
    controls.running_game = Mock()
    controls.spawn_asset = Mock()
    monkeypatch.setattr(sp, 'native_catalog', lambda _: {'archer': ('Archer', 10), 'troll': ('Troll', 20)})
    stop = Mock(is_set=Mock(return_value=False))
    return controls, scope, stop


def test_mixed_arena_batch_resolves_once_and_reports_confirmed_spawns(arena):
    controls, scope, stop = arena
    updates = []
    assert controls.arena_spawn((('archer', 2, False), ('troll', 1, True)), scope, stop, updates.append) == (
        True, '已确认生成 3 / 3 个。')
    assert [c.args for c in controls.spawn_asset.call_args_list] == [
        (900, 10, False), (900, 10, False), (900, 20, True)]
    assert [c.kwargs['arena_key'] for c in controls.spawn_asset.call_args_list] == ['archer', 'archer', 'troll']
    assert controls.runtime.check_scene.call_count == 3
    assert stop.wait.call_count == 2
    assert updates == [1,2,3]


def test_map_batch_validates_destinations_before_any_spawn(arena):
    controls, scope, stop = arena
    anchor = sp.ArenaPoint('left')
    pin = sp.ArenaPoint('map', 14.0)
    controls.arena_geometry = Mock(return_value=((-40., 40.), {'left':-20.}, 10))
    controls.arena_position = Mock(side_effect=WorkshopUnavailable('落点没有地面'))
    with pytest.raises(WorkshopUnavailable, match='没有地面'):
        controls.arena_spawn((('archer', 1, anchor), ('troll', 1, pin)), scope, stop)
    controls.spawn_asset.assert_not_called()
    controls.cooldowns.clear()
    controls.arena_position.side_effect = lambda point, _: ((-20. if point == anchor else 14.), .875, 0.)
    assert controls.arena_spawn((('archer', 1, anchor), ('troll', 1, pin)), scope, stop)[0]
    assert [call.kwargs for call in controls.spawn_asset.call_args_list] == [
        {'position':(-20., .875, 0.), 'arena_key':'archer'}, {'position':(14., .875, 0.), 'arena_key':'troll'}]


@pytest.mark.parametrize('family,index', [('ktc-game251',2410), ('ktc-game252',2412)])
def test_map_points_use_live_island_tiles_when_world_array_is_empty(monkeypatch, family, index):
    game = NS(game_bindings=bindings_for(family), get_transform_x=lambda tile: {21:0.,22:4.}[tile])
    runtime = NS(game=game, ptr=lambda at: at+100, class_name=lambda _: 'Tile',
                 ensure_debug=Mock(), check_scene=Mock(), field=lambda tile,_: tile,
                 read=lambda address,_: bytes([address==22]))
    play = PlayControls(runtime)
    play.scope = (1,2,3,4,5,6,7)
    monkeypatch.setattr(workshop_play, 'member', lambda *_: 0)
    monkeypatch.setattr(workshop_play, 'native_site', lambda *_: (100,200))
    tiles = Mock(return_value=[21,22])
    monkeypatch.setattr(workshop_play, 'components', tiles)
    monkeypatch.setattr(workshop_play, 'value',
                        lambda _r,tile,method,**_: game.get_transform_x(tile)+(4. if method=='GetRight' else 0.))
    geometry = ((-10.,10.), {'castle':1.}, 50)
    assert play.arena_position(sp.ArenaPoint('castle'), geometry) == (1.,.875,0.)
    with pytest.raises(WorkshopUnavailable, match='没有可用地面'):
        play.arena_position(sp.ArenaPoint('map', 5.), geometry)
    tiles.assert_called_once_with(runtime, 'Tile', index, 200)


def test_arena_cancel_and_feature_epoch_change_stop_after_confirmed_spawn(arena):
    controls, scope, stop = arena
    stop.is_set.side_effect = [False, True]
    ok, msg = controls.arena_spawn((('archer', 3, False),), scope, stop)
    assert not ok and '1 / 3' in msg
    controls.cooldowns.clear()
    stop.is_set.side_effect = None
    controls.spawn_asset.side_effect = lambda *_, **__: setattr(controls.runtime.game, '_feature_epoch', 10)
    ok, msg = controls.arena_spawn((('archer', 3, False),), scope, stop)
    assert not ok and '1 / 3' in msg


def test_arena_does_not_execute_partial_roster_when_one_asset_is_stale(arena):
    controls, scope, stop = arena
    with pytest.raises(WorkshopUnavailable, match='失效'):
        controls.arena_spawn((('archer', 1, True), ('missing', 1, False)), scope, stop)
    controls.spawn_asset.assert_not_called()


def test_arena_does_not_retry_unconfirmed_spawn(arena, caplog):
    controls, scope, stop = arena
    controls.spawn_asset.side_effect = [None, WorkshopUnavailable('游戏未确认生成')]
    with caplog.at_level(logging.INFO, logger='KingdomTrainer'):
        ok, msg = controls.arena_spawn((('troll', 3, True),), scope, stop)
    assert not ok and '1 / 3' in msg
    assert controls.spawn_asset.call_count == 2
    assert 'unit=troll placement=camera confirmed=1 requested=3 pending=False' in caplog.text


@pytest.fixture
def native_spawn(monkeypatch):
    last = [40]
    native = {40:400, 41:410, 42:420, 900:910}
    at_camera = [0]
    calls = Mock()
    scope = (1,2,3,4,5,6,7)

    def managed(_debug, method, *args):
        if method == 'OnButtonSpawnOnCamera':
            at_camera[0] = 1 - at_camera[0]
            return 0
        if method == 'get_transform':
            return 0
        assert method == 'SpawnPrefab'
        last[0] = calls(*args)
        return last[0]

    runtime = NS(game=NS(scene_identity=lambda:scope), debug=900, _scene_scope=scope,
                 check_scene=Mock(), check_process=Mock(), refresh_scene=Mock(), field=lambda *_:8,
                 ptr=lambda address:native.get(address-0x10, 0), class_name=lambda _:'GameObject', managed=managed)
    play = PlayControls(runtime)
    play.running_game = Mock()
    monkeypatch.setattr('workshop_play.member', lambda *_: last[0])
    monkeypatch.setattr('workshop_play.read_number', lambda *_:at_camera[0])
    return play, calls, last, native, at_camera


@pytest.mark.parametrize('no_new_unit', (0, 41))
def test_finished_spawn_without_new_object_does_not_lock_the_next_batch(native_spawn, no_new_unit):
    play, calls, _, _, at_camera = native_spawn
    calls.side_effect = [41, no_new_unit, 42]
    play.spawn_asset(900, 500, True)
    with pytest.raises(WorkshopUnavailable, match='本次指令已结束.*未确认新增单位'):
        play.spawn_asset(900, 500, True)
    assert play._spawn_pending is None and calls.call_count == 2 and at_camera[0] == 0
    play.spawn_asset(900, 500, True)
    assert play.spawned == (42, 420) and calls.call_count == 3 and at_camera[0] == 0


def test_spawn_timeout_waits_for_idle_bridge_and_requires_a_separate_new_click(native_spawn):
    play, calls, _, _, at_camera = native_spawn
    calls.side_effect = [WorkshopWriteUnconfirmed('timeout'), 42]
    with pytest.raises(WorkshopWriteUnconfirmed):
        play.spawn_asset(900, 500, True)
    play.running_game.side_effect = WorkshopUnavailable('未能读取当前游戏状态')
    with pytest.raises(WorkshopUnavailable, match='未能读取'):
        play.spawn_asset(900, 500, False)
    assert play._spawn_pending and calls.call_count == 1 and at_camera[0] == 1
    play.running_game.side_effect = None
    with pytest.raises(WorkshopUnavailable, match='上次指令已结束.*未确认新增单位'):
        play.spawn_asset(900, 500, False)
    assert play._spawn_pending is None and calls.call_count == 1 and at_camera[0] == 0
    play.spawn_asset(900, 500, False)
    assert play.spawned == (42,420) and calls.call_count == 2


def test_late_spawn_receipt_uses_new_identity_without_reposting(native_spawn):
    play, calls, last, _, _ = native_spawn
    calls.side_effect = WorkshopWriteUnconfirmed('timeout')
    with pytest.raises(WorkshopWriteUnconfirmed):
        play.spawn_asset(900, 500, False)
    last[0] = 41
    with pytest.raises(WorkshopUnavailable, match='上次生成对象已读回'):
        play.spawn_asset(900, 500, False)
    assert play._spawn_pending is None and play.spawned == (41,410) and calls.call_count == 1


def test_late_spawn_with_unreadable_location_still_reports_a_new_object(native_spawn):
    play, calls, last, _, _ = native_spawn
    calls.side_effect = WorkshopWriteUnconfirmed('timeout')
    with pytest.raises(WorkshopWriteUnconfirmed):
        play.spawn_asset(900, 500, False, position=(10., .875, 0.))
    last[0] = 41
    with pytest.raises(WorkshopUnavailable, match='已生成对象，落点待确认'):
        play.spawn_asset(900, 500, False)
    assert play._spawn_pending is None and play.spawned == (41, 410) and calls.call_count == 1


@pytest.mark.parametrize('same_scene', (True, False))
def test_close_restores_spawn_location_only_for_the_original_scene(native_spawn, same_scene):
    play, calls, _, _, at_camera = native_spawn
    play.scope = play.runtime._scene_scope
    calls.side_effect = WorkshopWriteUnconfirmed('timeout')
    with pytest.raises(WorkshopWriteUnconfirmed):
        play.spawn_asset(900, 500, True)
    if not same_scene:
        play.runtime.game.scene_identity = lambda: (*play.scope[:5], 80, 90)
    assert play.close()
    assert at_camera[0] == (0 if same_scene else 1) and calls.call_count == 1


def test_a_reused_wrapper_counts_only_with_a_new_native_object(native_spawn):
    play, calls, _, native, _ = native_spawn
    def replace_native(*_):
        native[40] = 401
        return 40
    calls.side_effect = replace_native
    play.spawn_asset(900, 500, False)
    assert play.spawned == (40,401)


def test_arena_scope_mismatch_rejects_queued_old_catalog(arena):
    controls, _, stop = arena
    with pytest.raises(WorkshopUnavailable, match='岛屿已切换'):
        controls.arena_spawn((('archer', 2, False),), (999,), stop)
    controls.spawn_asset.assert_not_called()


@pytest.fixture
def spawned_arena(arena, monkeypatch):
    play, scope, _ = arena
    runtime = play.runtime
    runtime.game.game_bindings = bindings_for('ktc-game251')
    runtime.game.get_managers_inst = lambda: 8600
    runtime.base = 0x180000000
    entries = {100: [500, 3000, 20], 200: [0, 0, 21], 300: [500, 3200, 22]}
    methods = dict(pool=10, destroy=20, header=30, lookup=40, postbox=6100)
    manager, postbox, static = 8700, 6300, 6200
    alive = set(entries)
    actions = []

    def pointer(address):
        fixed = {6100 + 0xB8: static, static: postbox, postbox: 6100,
                 8600 + 0x108: manager, manager + 0x10: 8701, 50: runtime.base + 0x1E52700}
        for obj, (_, header, _) in entries.items():
            if address == obj + 0x10:
                return obj + 1
            if header and address == header + 0x18:
                return obj
        return fixed.get(address, 0)

    def read(address, size):
        assert size == 4
        for _, header, id_ in entries.values():
            if address == header + 0x10:
                return struct.pack('<i', id_)
            if address == header + 0x30:
                return struct.pack('<i', 1)
        return b''

    def managed(obj, info, argument, *args):
        if info == methods['pool']:
            return entries[argument][0]
        if info == methods['header']:
            assert (obj, args) == (postbox, (1,))
            return entries[argument][1]
        if info == methods['lookup']:
            assert (obj, args) == (postbox, (1,))
            return next((entry[1] for unit, entry in entries.items()
                         if entry[2] == argument and unit in alive), 0)
        if info == methods['destroy']:
            assert obj == 0
            actions.append(('destroy', argument))
            alive.remove(argument)
        else:
            assert (obj, info) == (manager, 50)
            actions.append(('pool', argument))
            alive.remove(next(unit for unit in alive if entries[unit][2] == argument))
        return 0

    def value(_, obj, name, **kwargs):
        assert name in ('get_activeInHierarchy', 'GetInstanceID')
        return obj in alive if name == 'get_activeInHierarchy' else obj * 1000

    monkeypatch.setattr('workshop_arena_instances.value', value)
    runtime.ptr, runtime.read, runtime.managed_info = pointer, read, managed
    runtime.class_name = lambda obj: (
        'GameObject' if obj in entries else 'PoolManager' if obj == manager else 'CRPCHeader')
    runtime.method_info = lambda obj, name, count: 50 if (obj, name, count) == (
        manager, 'DespawnObjectFromNetwork', 1) else 0
    tracked = play._arena_instances = ArenaInstances(runtime)
    tracked.methods = methods
    for obj, name in ((100, 'troll'), (200, 'archer'), (300, 'troll')):
        assert tracked.remember(900, name, obj, obj + 1)
    return play, scope, tracked, entries, alive, actions


def test_arena_removes_selected_type_latest_first_through_stock_lifecycle(spawned_arena):
    play, scope, tracked, _, alive, actions = spawned_arena
    assert play.arena_remove('troll', 1, scope) == (True, '已移除 1 / 1 个。')
    assert actions == [('pool', 22)] and alive == {100, 200}
    assert play.arena_remove('archer', 1, scope) == (True, '已移除 1 / 1 个。')
    assert actions[-1] == ('destroy', 200) and alive == {100}
    assert set(tracked.instances) == {100}


def test_arena_skips_reused_pool_identity_even_with_same_native_and_id(spawned_arena):
    play, scope, tracked, entries, alive, actions = spawned_arena
    entries[300][1] = 3400
    assert play.arena_remove('troll', 2, scope) == (True, '已移除 1 / 2 个。其余单位已离场或无可核验记录。')
    assert actions == [('pool', 20)] and alive == {200, 300}
    assert set(tracked.instances) == {200}


def test_pending_arena_removal_blocks_spawn_and_reconciles_without_reposting(spawned_arena, monkeypatch):
    play, scope, tracked, _, alive, actions = spawned_arena
    entered = []

    def timeout(methods, unit):
        entered.append(unit.obj)
        raise WorkshopWriteUnconfirmed('回执超时')

    monkeypatch.setattr(tracked, 'despawn', timeout)
    ok, message = play.arena_remove('troll', 2, scope)
    assert not ok and '0 / 2' in message and tracked.pending.obj == 300
    with pytest.raises(WorkshopUnavailable, match='上次移除待确认'):
        play.arena_spawn((('troll', 1, False),), scope, Event())
    alive.remove(300)
    assert play.arena_remove('troll', 2, scope) == (True, '已确认上次移除。')
    assert tracked.pending is None and alive == {100, 200}
    assert entered == [300] and not actions


def test_arena_removal_rejects_stale_scene(spawned_arena):
    play, _, _, _, _, actions = spawned_arena
    with pytest.raises(WorkshopUnavailable, match='岛屿已切换'):
        play.arena_remove('troll', 2, (999,))
    assert not actions


def test_arena_reads_fresh_identity_when_spawn_reuses_latest_removed_object(spawned_arena, monkeypatch):
    play, scope, tracked, entries, alive, _ = spawned_arena
    play.spawned = (300, 301)
    assert play.arena_remove('troll', 2, scope)[0]
    retired = tracked.last_removed
    assert retired.obj == 300
    entries[300][1:] = [3400, 25]
    alive.add(300)
    monkeypatch.setattr('workshop_play.value', lambda *_a, **_kw: True)
    play.read_spawned_asset(300, (300, 301, retired), None, arena_key='troll', debug=900)
    assert tracked.instances[300].identity == (3400, 25)


def test_arena_widgets_send_filtered_single_and_mixed_group_via_workshop_queue(ui_root, monkeypatch):
    from concurrent.futures import Future
    import tkinter as tk
    import workshop_arena_ui as ui

    monkeypatch.setattr(ui, 'memory_allowed', lambda owner: True)
    scope = (1, 2, 3, 4, 5, 6, 7)
    rows = (('troll', '敌方', '小魔物', 'Troll'), ('archer', '王国', '弓箭手', 'Archer'),
            ('wolf bamboo p2', '坐骑', '巨狼（幕府 · 玩家 2）', 'Wolf Bamboo P2'))
    execute = Mock(side_effect=lambda *args: (True, '生成完成') if args else (scope, rows))
    remove = Mock(return_value=(True, '已移除 3 / 3 个。'))

    class Owner(ui.WorkshopArenaUI):
        def author_write_busy(self):
            return False

        def finish_workshop_action(self, pid, name, code, switch, result):
            assert pid == 33 and code in ('ARENA_SPAWN', 'ARENA_REMOVE')
            self.workshop_status_var.set(result[1])

    def submit(job):
        future = Future()
        try:
            future.set_result(job())
        except WorkshopUnavailable as error:
            future.set_exception(error)
        return future

    owner = Owner()
    owner.root = ui_root
    owner.devtool_sections = {}
    owner._workshop_ack = {'workshop_ack': True, 'workshop_risk_ack': True}
    owner._workshop_jobs = []
    owner._workshop_pending = set()
    owner._play_pending = None
    owner._workshop_executor = NS(submit=submit)
    owner.workshop_status_var = tk.StringVar(ui_root)
    owner.hooker = NS(pid=33, scene_identity=lambda: scope, execute_workshop_arena=execute,
                      remove_workshop_arena_instances=remove)
    owner.build_arena_section(ui_root)

    def complete():
        future, finish = owner._workshop_jobs.pop(0)
        finish(future.exception() or future.result())

    try:
        owner._arena_refresh_button.invoke()
        complete()
        owner._arena_search.set('wolf bamboo')
        assert owner._arena_library.selected() == 'wolf bamboo p2'
        assert owner._arena_name.get() == '巨狼（幕府 · 玩家 2）'
        assert owner._arena_library.tree.exists('troll')
        assert 'troll' not in owner._arena_library.tree.get_children()
        owner._arena_search.set('')
        owner._arena_group.set('敌方')
        owner._arena_count.set('3')
        owner._arena_position.set('镜头中央')
        owner._arena_spawn_button.invoke()
        complete()
        assert execute.call_args.args[:2] == ((('troll', 3, True),), scope)
        owner._arena_despawn_button.invoke()
        complete()
        remove.assert_called_once_with('troll', 3, scope)
        assert owner._arena_status.get() == '已移除 3 / 3 个。'

        owner._arena_add_button.invoke()
        owner._arena_count.set('2')
        owner._arena_add_button.invoke()
        assert owner._arena_roster == [('troll', 5, True)]
        owner._arena_less.invoke()
        owner._arena_less.invoke()
        owner._arena_group.set('王国')
        owner._arena_count.set('12')
        owner._arena_position.set('君主身边')
        owner._arena_add_button.invoke()
        owner._arena_batch_button.invoke()
        assert owner._arena_run is not None and owner._arena_stop_button.cget('state') == 'normal'
        complete()
        assert execute.call_args.args[:2] == ((('troll', 3, True), ('archer', 12, False)), scope)
        assert [place[1].get() for place in owner._arena_placements] == ['12 个', '3 个']
        owner._arena_position.set('镜头中央')
        owner._arena_move.invoke()
        assert owner._arena_roster == [('troll', 3, True), ('archer', 12, True)]
        assert [place[1].get() for place in owner._arena_placements] == ['0 个', '15 个']

        def check_point(point, expected):
            assert expected == scope
            if point.kind == 'map':
                raise WorkshopUnavailable('选点下方没有可用地面。')
            return point

        owner.hooker.read_workshop_arena_map = lambda:(scope, (-50., 50.), {'castle':0.})
        owner.hooker.check_workshop_arena_point = check_point
        owner.toggle_arena_map()
        complete()
        owner.select_arena_point('castle')
        complete()
        owner._arena_add_button.invoke()
        assert owner._arena_roster[-1] == ('archer', 12, sp.ArenaPoint('castle'))
        owner.select_arena_point('map', 40.)
        complete()
        assert owner._arena_map_message.get() == '选点下方没有可用地面。'
        assert owner._arena_spawn_button.cget('state') == 'disabled'
        assert owner._arena_move.cget('state') == 'disabled'
        assert owner._arena_batch_button.cget('state') == 'normal'

        owner.hooker._scene_generation = 1
        owner._arena_batch_button.invoke()
        assert not owner._workshop_jobs and owner._arena_catalog == () and owner._arena_roster == []
        assert not owner._arena_library.tree.exists('troll')
    finally:
        owner.devtool_sections['arena'].destroy()


def test_arena_fails_closed_with_hud_only_binding():
    from game_compatibility import bindings_for
    controls = PlayControls(NS(game=NS(game_bindings=bindings_for('ktc-game251-hud'))))
    controls.scene = Mock()
    with pytest.raises(WorkshopUnavailable):
        controls.arena_context()
    controls.scene.assert_not_called()
