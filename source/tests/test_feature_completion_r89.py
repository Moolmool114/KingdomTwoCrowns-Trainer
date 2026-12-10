"""Exercise profile replay and the real workshop queue with synthetic objects only."""
from concurrent.futures import Future
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from workshop_ui import WorkshopUI, _query_workshop_scope, _workshop_poll_scope, _STALE_WORKSHOP_POLL
from test_stamina_transition_r72 import memory_app
from test_user_fixes_r33 import main


@pytest.mark.parametrize('key,busy_name', [
    ('worker_courage', '_basic_job'),
    ('catapult_safe', '_rule_job'),
    ('treasury_link', '_treasury_preparing'),
    ('wallet_capacity', '_capacity_preparing'),
])
@pytest.mark.parametrize('success', [True, False])
def test_memory_waits_for_async_completion_and_checks_result(tmp_path, monkeypatch, key, busy_name, success):
    app, _, pending, step = memory_app(tmp_path, monkeypatch)
    app._feature_configs.append({'id': key})
    app.cheat_states[key] = False
    app._workshop_jobs = []
    future = Future()

    def submit(feature, **kwargs):
        setattr(app, busy_name, True)
        app._workshop_jobs.append((future, lambda result: None))
        return True

    app.toggle_cheat = Mock(side_effect=submit)
    app.restore_feature_snapshot({'cheats': {key: True}})
    step(.31)
    assert app._memory_restore_basic_pending and not app._memory_restore_failures
    step(.46)
    assert app.toggle_cheat.call_count == 1 and pending

    if success:
        future.set_result({'enabled': True})
    else:
        future.set_exception(RuntimeError('synthetic background failure'))
    # A stale UI state that happens to equal the target must not hide an error.
    app.cheat_states[key] = True
    setattr(app, busy_name, False)
    step(.61)
    assert not pending and app._memory_restore_basic_pending is None
    assert (key in app._memory_restore_failures) is not success
    assert app.hooker._runtime_diagnostics.events[-1]['complete'] is success
    assert app.toggle_cheat.call_count == 1


def test_memory_waits_for_wallet_conflict_followup_before_confirming(tmp_path, monkeypatch):
    app, _, pending, step = memory_app(tmp_path, monkeypatch)
    app._workshop_jobs = []
    close_future = Future()

    def submit(key, **kwargs):
        app._capacity_preparing = True
        app._workshop_jobs.append((close_future, lambda result: None))
        return True

    app.toggle_cheat = Mock(side_effect=submit)
    app.restore_feature_snapshot({'cheats': {'free_spend': True}})
    step(.31)
    close_future.set_result({'stored': 0})
    app._capacity_preparing = False
    app._treasury_preparing = True  # A follow-up is still running.
    step(.46)
    assert pending and app.toggle_cheat.call_count == 1
    app._treasury_preparing = False
    app.cheat_states['free_spend'] = True
    step(.61)
    assert not pending and not app._memory_restore_failures


@pytest.mark.parametrize('result', [False, (False, 'not ready'), {'enabled': False}])
def test_memory_does_not_accept_a_failed_background_result(tmp_path, monkeypatch, result):
    app, _, pending, step = memory_app(tmp_path, monkeypatch)
    app._feature_configs.append({'id': 'treasury_link'})
    app.cheat_states['treasury_link'] = False
    app._workshop_jobs = []
    future = Future()

    def submit(key, **kwargs):
        app._workshop_jobs.append((future, lambda value: None))
        return True

    app.toggle_cheat = Mock(side_effect=submit)
    app.restore_feature_snapshot({'cheats': {'treasury_link': True}})
    step(.31)
    step(.46)  # No busy flag; the queued future alone still prevents success.
    assert pending
    app.cheat_states['treasury_link'] = True
    future.set_result(result)
    step(.61)
    assert not pending and app._memory_restore_failures == ['treasury_link']
    assert app.hooker._runtime_diagnostics.events[-1]['complete'] is False


class DeferredExecutor:
    def __init__(self):
        self.tasks = []

    def submit(self, operation):
        future = Future()
        self.tasks.append((future, operation))
        return future


@pytest.mark.parametrize('success', [True, False])
def test_day_night_queue_reports_acceptance_but_memory_waits_for_result(tmp_path, monkeypatch, success):
    app, _, pending, step = memory_app(tmp_path, monkeypatch)
    app._feature_configs.append({'id': 'day_night_pause'})
    app.cheat_states['day_night_pause'] = False
    app._workshop_jobs = []
    app._workshop_states = {'DIR_DAY_NIGHT_TOGGLE': False}
    app._workshop_ack = {'workshop_ack': True, 'workshop_risk_ack': True}
    app.author_write_busy = lambda: False
    app._workshop_executor = DeferredExecutor()
    app.workshop_status_var = Mock()
    app.workshop_status_label = Mock()
    app.paint_workshop_switch = Mock()
    app.overlay = NS(notify_workshop=Mock())
    app._workshop_teleports = set()
    app.sync_general_workshop_switches = lambda: app.cheat_states.update(
        day_night_pause=bool(app._workshop_states['DIR_DAY_NIGHT_TOGGLE']))
    app.finish_workshop_action = lambda *args, **kwargs: WorkshopUI.finish_workshop_action(app, *args, **kwargs)
    app.toggle_cheat = Mock(side_effect=lambda key, **kw: WorkshopUI.workshop_action(
        app, '暂停昼夜交替', 'DIR_DAY_NIGHT_TOGGLE'))
    app.restore_feature_snapshot({'cheats': {'day_night_pause': True}})
    step(.31)
    assert app._memory_restore_basic_pending and app._workshop_pending
    step(.46)
    assert pending and not app.cheat_states['day_night_pause']
    future, callback = app._workshop_jobs.pop()
    result = (True, True, 'confirmed') if success else (False, None, 'synthetic failure')
    future.set_result(result)
    callback(result)
    step(.61)
    assert not pending and app.cheat_states['day_night_pause'] is success
    assert ('day_night_pause' in app._memory_restore_failures) is not success
    assert app.hooker._runtime_diagnostics.events[-1]['complete'] is success


def test_async_completion_never_confirms_after_scene_change(tmp_path, monkeypatch):
    app, _, pending, step = memory_app(tmp_path, monkeypatch)
    app._feature_configs.append({'id': 'treasury_link'})
    app.cheat_states['treasury_link'] = False
    app._workshop_jobs = []
    future = Future()

    def submit(key, **kwargs):
        app._treasury_preparing = True
        app._workshop_jobs.append((future, lambda result: None))
        return True

    app.toggle_cheat = Mock(side_effect=submit)
    app.restore_feature_snapshot({'cheats': {'treasury_link': True, 'free_spend': True}})
    step(.31)
    app.hooker._scene_generation += 1
    future.set_result((True, 'ok'))
    app._treasury_preparing = False
    app.cheat_states['treasury_link'] = True
    step(.46)
    assert not pending and app.toggle_cheat.call_count == 1
    assert not app._memory_restore_queue
    assert '变化' in app.log.call_args.args[0]


@pytest.mark.parametrize('tab,owned,expected', [
    ('general', False, ('DIR_DAY_NIGHT_TOGGLE', 'SYS_SHOW_FPS', 'BUILD_ALL_AUTO')),
    ('general', True, ('DIR_DAY_NIGHT_TOGGLE', 'SYS_SHOW_FPS', 'BUILD_ALL_AUTO', 'VIS_DISABLE_FOG')),
    ('campaign', False, None),
    ('campaign', True, ('VIS_DISABLE_FOG',)),
    ('devtools', True, None),  # None argument means the original full switch query.
])
def test_cloud_maintenance_reuses_existing_poll_without_losing_general_states(tab, owned, expected):
    executor = NS(submit=Mock(return_value=Future()))
    game = NS(pid=4, _workshop_runtime=NS(_cloud_visibility=NS(owned=owned)), query_workshop_switches=Mock())
    app = NS(running=True, hooker=game, root=NS(after=Mock()), current_tab=tab,
        _workshop_executor=executor, _workshop_jobs=[], _workshop_pending=set(), _workshop_polling=False,
        _workshop_refresh_due=0., _workshop_ack={'workshop_ack': True}, finish_workshop_poll=Mock(), workshop_tick=Mock())
    WorkshopUI.workshop_tick(app)
    if tab == 'campaign' and not owned:
        executor.submit.assert_not_called()
    else:
        assert executor.submit.call_args.args == (_query_workshop_scope, game, expected, (4, 0, 0))
    app.root.after.assert_called_once()


def test_cloud_poll_rechecks_existing_guard_on_new_scene():
    import threading
    guard = NS(owned=True, apply=Mock())
    runtime = NS(_cloud_visibility=guard, switch_state=Mock(return_value=True))
    game = NS(is_attached=lambda: True, is_gameplay_ready=lambda: True,
        _workshop_lock=threading.RLock(), _get_workshop_runtime=lambda: runtime)
    result = main.ProcessHooker.query_workshop_switches(game, ('VIS_DISABLE_FOG',))
    assert result == {'VIS_DISABLE_FOG': True}
    guard.apply.assert_called_once_with(True)


def test_cloud_owned_poll_respects_pending_jobs_and_one_second_deadline(monkeypatch):
    executor = NS(submit=Mock(return_value=Future()))
    game = NS(pid=4, _workshop_runtime=NS(_cloud_visibility=NS(owned=True)), query_workshop_switches=Mock())
    app = NS(running=True, hooker=game, root=NS(after=Mock()), current_tab='campaign',
        _workshop_executor=executor, _workshop_jobs=[], _workshop_pending={'DIR_SKIP_DAY'}, _workshop_polling=False,
        _workshop_refresh_due=0., _workshop_ack={'workshop_ack': True}, finish_workshop_poll=Mock(), workshop_tick=Mock())
    monkeypatch.setattr('workshop_ui.time.monotonic', lambda: 5.)
    WorkshopUI.workshop_tick(app)
    executor.submit.assert_not_called()
    app._workshop_pending.clear()
    app._workshop_refresh_due = 6.
    WorkshopUI.workshop_tick(app)
    executor.submit.assert_not_called()
    app._workshop_refresh_due = 5.
    WorkshopUI.workshop_tick(app)
    executor.submit.assert_called_once()


def test_poll_abandons_old_same_pid_scene_before_and_after_sampling():
    game = NS(pid=4, _process_generation=7, _scene_generation=11, query_workshop_switches=Mock())
    scope = _workshop_poll_scope(game)
    game._scene_generation += 1
    assert _query_workshop_scope(game, ('VIS_DISABLE_FOG',), scope) is _STALE_WORKSHOP_POLL
    game.query_workshop_switches.assert_not_called()
    game._scene_generation = 11

    def change_scene(codes):
        game._scene_generation += 1
        return {'VIS_DISABLE_FOG': True}

    game.query_workshop_switches.side_effect = change_scene
    assert _query_workshop_scope(game, ('VIS_DISABLE_FOG',), scope) is _STALE_WORKSHOP_POLL
    game.query_workshop_switches.assert_called_once_with(('VIS_DISABLE_FOG',))


@pytest.mark.parametrize('stage', ['stale_marker', 'changed_after_worker'])
def test_old_poll_callback_never_paints_same_pid_new_scene_and_releases_poll(monkeypatch, stage):
    game = NS(pid=4, _process_generation=7, _scene_generation=11)
    scope = _workshop_poll_scope(game)
    app = NS(hooker=game, _workshop_polling=True, _workshop_pending={'UNRELATED'},
        _workshop_states={'VIS_DISABLE_FOG': False}, paint_workshop_switch=Mock(),
        sync_general_workshop_switches=Mock())
    monkeypatch.setattr('workshop_ui.time.monotonic', lambda: 5.)
    values = {'VIS_DISABLE_FOG': True}
    if stage == 'stale_marker':
        values = _STALE_WORKSHOP_POLL
    else:
        game._scene_generation += 1
    WorkshopUI.finish_workshop_poll(app, 4, values, scope)
    assert app._workshop_polling is False and app._workshop_refresh_due == 6.
    assert app._workshop_pending == {'UNRELATED'}
    assert app._workshop_states == {'VIS_DISABLE_FOG': False}
    app.paint_workshop_switch.assert_not_called()
    app.sync_general_workshop_switches.assert_not_called()


def test_current_poll_result_still_updates_ui_state():
    game = NS(pid=4, _process_generation=7, _scene_generation=11,
        query_workshop_switches=Mock(return_value={'VIS_DISABLE_FOG': True}))
    scope = _workshop_poll_scope(game)
    result = _query_workshop_scope(game, ('VIS_DISABLE_FOG',), scope)
    app = NS(hooker=game, _workshop_polling=True, _workshop_pending=set(), _workshop_states={},
        paint_workshop_switch=Mock(), sync_general_workshop_switches=Mock())
    WorkshopUI.finish_workshop_poll(app, 4, result, scope)
    assert app._workshop_states == {'VIS_DISABLE_FOG': True}
    app.paint_workshop_switch.assert_called_once_with('VIS_DISABLE_FOG')
    app.sync_general_workshop_switches.assert_called_once()


def test_stale_poll_retries_on_normal_next_due_time(monkeypatch):
    clock = [5.]
    monkeypatch.setattr('workshop_ui.time.monotonic', lambda: clock[0])
    executor = NS(submit=Mock(return_value=Future()))
    game = NS(pid=4, _process_generation=7, _scene_generation=11,
        _workshop_runtime=NS(_cloud_visibility=NS(owned=True)), query_workshop_switches=Mock())
    app = NS(running=True, hooker=game, root=NS(after=Mock()), current_tab='campaign',
        _workshop_executor=executor, _workshop_jobs=[], _workshop_pending=set(), _workshop_polling=True,
        _workshop_refresh_due=0., _workshop_ack={'workshop_ack': True}, finish_workshop_poll=Mock(), workshop_tick=Mock())
    scope = _workshop_poll_scope(game)
    game._scene_generation += 1
    WorkshopUI.finish_workshop_poll(app, 4, {'VIS_DISABLE_FOG': True}, scope)
    WorkshopUI.workshop_tick(app)
    executor.submit.assert_not_called()
    clock[0] = 6.
    WorkshopUI.workshop_tick(app)
    executor.submit.assert_called_once()
