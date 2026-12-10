from types import SimpleNamespace
from threading import RLock

import pytest

import calendar_rewind
from workshop_runtime import WorkshopUnavailable
from workshop_ui import WorkshopUI


@pytest.mark.parametrize(('day', 'landing', 'days', 'age', 'expected'), [
    (11, 1, '1', None, 10),
    (120, 30, 90, 90.5, 30),
    (366, 0, 365, None, 1),
])
def test_calendar_floor_and_positive_optional_clock(day, landing, days, age, expected):
    assert calendar_rewind.target_date(day, landing, days, age) == expected


@pytest.mark.parametrize(('day', 'landing', 'days', 'age'), [
    (1, 0, 1, None), (9, 9, 1, None), (100, 1, 3, 3.), (100, 1, 3, float('nan')),
])
def test_refuses_invalid_date_or_breaking_new_campaign_detection(day, landing, days, age):
    with pytest.raises(WorkshopUnavailable):
        calendar_rewind.target_date(day, landing, days, age)


@pytest.mark.parametrize(('backup', 'adjust_decay'), [(True, False), (True, True), (False, True), (False, False)])
def test_only_explicit_backup_accesses_vault(monkeypatch, backup, adjust_decay):
    calls = []
    reader = SimpleNamespace(verify_window=lambda: calls.append('verify'),
                             destination=lambda *args: calls.append(('target', *args)),
                             apply=lambda *args: calls.append(('apply', *args)))
    monkeypatch.setattr(calendar_rewind, 'CalendarRewind', lambda runtime: reader)
    monkeypatch.setattr(calendar_rewind, 'capture_calendar_point',
                        lambda *args, rewind: calls.append(('backup', rewind)))
    ok, result = calendar_rewind.execute(object(), '2', adjust_decay, backup, None, None)
    assert ok and ('没有建立回档点' in result) == (not backup)
    assert calls == ['verify', ('target', 2, adjust_decay),
                     *([('backup', True)] if backup else []), ('apply', 2, adjust_decay)]


def test_failed_backup_never_changes_date(monkeypatch):
    def fail(*args, **kwargs):
        raise WorkshopUnavailable('backup failure')

    reader = SimpleNamespace(verify_window=lambda: None, destination=lambda *args: 100,
                             apply=lambda *args: pytest.fail('date changed after backup failed'))
    monkeypatch.setattr(calendar_rewind, 'CalendarRewind', lambda runtime: reader)
    monkeypatch.setattr(calendar_rewind, 'capture_calendar_point', fail)
    with pytest.raises(WorkshopUnavailable, match='backup failure'):
        calendar_rewind.execute(object(), 2, False, True, None, None)


def test_rebuilds_future_without_replaying_elapsed_spawns(monkeypatch):
    director, queue = 20, 30
    events = [(101, 4, 10, 0.), (102, 3, 10, 5.), (103, 1, 10, 9.), (104, 4, 11, 0.)]
    calls = []
    fields = {}

    def managed(obj, method, *args):
        calls.append((obj, method, *args))
        if method == 'AddCycle':
            fields['last'] = args[0] + args[1]
        elif method == 'Execute':
            events.extend(((105, 2, 10, 7.), (106, 2, 10, 20.)))
        elif method == 'RemoveAt':
            del events[args[0]]

    monkeypatch.setattr(calendar_rewind, 'scheduled_events', lambda runtime, address: tuple(events))
    entry = SimpleNamespace(runtime=SimpleNamespace(managed=managed), director=director,
                            last='last', day=lambda: 10,
                            write=lambda key, _, value: fields.update({key: value}),
                            read=lambda key, _: fields.get(key, 10.))
    calendar_rewind.CalendarRewind.reschedule(entry, 10, 8., queue)
    assert [call for call in calls if call[1] == 'Execute'] == [(101, 'Execute', 10.)]
    assert events == [(103, 1, 10, 9.), (104, 4, 11, 0.), (106, 2, 10, 20.)]


@pytest.mark.parametrize('exception', [WorkshopUnavailable, OSError])
def test_failed_schedule_restores_the_old_queue_and_running_clock(exception):
    scene = (100, 200, 201, 202, 203, 204, 205)
    director = 300
    fields = {'playing': 1, director + 0xB8: 8., 'day': 19, 'last': 28, 'sort': 0, 'season': 16, 'queue': 51}

    def fail(target, hour, queue):
        fields.update(day=target, last=target + 9, sort=1)
        raise exception('schedule could not be rebuilt')

    def unfreeze(key, data):
        fields[key] = data[0]
        return True

    r = SimpleNamespace(check_scene=lambda: None, ptr=lambda address: director,
                        read=lambda key, size: bytes((fields[key],)),
                        managed=lambda obj, method, date: fields.update(day=date))
    game = SimpleNamespace(scene_identity=lambda: scene, write_mem=unfreeze)
    entry = SimpleNamespace(runtime=r, game=game, scene=scene, director=director, director_native=director, playing='playing',
                            last='last', sort='sort', season_start='season', check=lambda: None,
                            read=lambda key, fmt: fields[key], write=lambda key, fmt, value: fields.update({key: value}),
                            day=lambda: fields['day'], destination=lambda days, decay: fields['day'] - days,
                            replace_queue=lambda q: fields.update(queue=q), reschedule=fail)

    message = 'schedule could not be rebuilt' if exception is WorkshopUnavailable else '日历回拨已取消'
    with pytest.raises(WorkshopUnavailable, match=message):
        calendar_rewind.CalendarRewind.replace_and_commit(entry, 51, 52, 1, False)
    assert (fields['day'], fields['last'], fields['queue'], fields['sort'], fields['playing']) == (19, 28, 51, 0, 1)


def test_camera_replacement_during_rewind_resumes_the_same_director_without_retargeting():
    scene = (100, 200, 201, 202, 203, 204, 205)
    director = 300
    state = {'scene': scene, 'playing': 1}

    def read(address, _format):
        return {'playing': state['playing'], director + 0xB8: 8., 'last': 28, 'sort': 0, 'season': 16}[address]

    def resume(_, data):
        state['playing'] = data[0]
        return True

    def change_camera():
        state['scene'] = (*scene[:5], 210, 211)
        raise WorkshopUnavailable('camera changed')

    runtime = SimpleNamespace(ptr=lambda _: director, read=lambda *_: bytes((state['playing'],)))
    game = SimpleNamespace(scene_identity=lambda: state['scene'], write_mem=resume)
    entry = SimpleNamespace(runtime=runtime, game=game, scene=scene, director=director, director_native=director,
                            playing='playing', last='last', sort='sort', season_start='season', check=change_camera,
                            read=read, write=lambda key, fmt, value: state.update({key: value}),
                            day=lambda: 20, destination=lambda *_: 19)
    with pytest.raises(WorkshopUnavailable, match='camera changed'):
        calendar_rewind.CalendarRewind.replace_and_commit(entry, 51, 52, 1, False)
    assert state['playing'] == 1


@pytest.mark.parametrize(('identity', 'day', 'season', 'corrected'), [
    (('test', 1), 60, 8, True),
    (('test', 1), 60, 4, False),
    (('test', 2), 60, 8, False),
    (('another save', 1), 60, 8, False),
    (('test', 1), 1, 8, False),
    (('test', 1), 71, 8, False),
])
def test_arrival_refresh_is_once_per_scene_and_only_for_the_rewound_campaign(monkeypatch, identity, day, season, corrected):
    now = {'season': season, 'checks': 0}

    def invoke(rva, *args):
        return {0x599E30: 2, 0x6A03D0: 0, 0x531FB0: 4, 0x537350: now['season']}[rva]

    runtime = SimpleNamespace(refresh_scene=lambda: None, invoke=invoke)
    game = SimpleNamespace(is_gameplay_ready=lambda: True, scene_identity=lambda: (200,),
                           _workshop_lock=RLock(), _get_workshop_runtime=lambda: runtime,
                           _rewind_arrival=calendar_rewind.RewindArrival(('test', 1), 71, 55, (0, 0, (100,))))
    entry = SimpleNamespace(game_object=10, director=20, identity=lambda: identity, day=lambda: day,
                            check=lambda: None, read=lambda *args: 0, season_start=30,
                            refresh_season=lambda: now.update(season=4, checks=now['checks']+1))
    monkeypatch.setattr(calendar_rewind, 'CalendarRewind', lambda runtime: entry)
    assert calendar_rewind.synchronize_arrival(game) is corrected
    assert calendar_rewind.synchronize_arrival(game) is False
    assert now['checks'] == int(corrected)


def test_turning_off_prompt_returns_direct_answer_and_keeps_other_preferences(monkeypatch):
    prefs = {'some_other_setting': 23}
    toggle = SimpleNamespace(value=False)
    toggle.get = lambda: toggle.value
    ui = SimpleNamespace(_rewind_ask_point=toggle, _load_user_preferences=lambda: dict(prefs),
                         _save_user_preferences=lambda values: prefs.update(values))
    monkeypatch.setattr('workshop_ui.tk.Toplevel', lambda *args: pytest.fail('backup prompt appeared'))
    WorkshopUI._remember_rewind_prompt(ui)
    assert prefs[calendar_rewind.PROMPT_PREFERENCE] is True
    assert prefs['some_other_setting'] == 23
    assert WorkshopUI._choose_rewind_point(ui, 1, False) is False
    toggle.value = True
    WorkshopUI._remember_rewind_prompt(ui)
    assert prefs[calendar_rewind.PROMPT_PREFERENCE] is False
