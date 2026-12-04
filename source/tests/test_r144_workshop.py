"""Workshop transactions at the game/save boundary and the first-use reading gate."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from feature_memory import clean_snapshot
from forest_construction import COMMAND, REGION_FIELD, ForestConstruction, foundation_kind
import release_advisory
from save_vault import SaveVault, stamp
import workshop_calendar
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable


class Clock:
    def __init__(self):
        self.now = 200.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.mark.parametrize('value,result', [('1', 1), (' 12 ', 12), (365, 365)])
def test_positive_integer_days(value, result):
    assert workshop_calendar.parse_days(value) == result


@pytest.mark.parametrize('value', ['', '-1', '0', '366', '1e2', '1.5', 'a', True, 1.0, None, '9'*1000])
def test_day_controls_reject_invalid_input(value):
    with pytest.raises(ValueError):
        workshop_calendar.parse_days(value)


@pytest.mark.parametrize('days', [1, 2, 365])
@pytest.mark.parametrize('scenario', ['saved', 'unchanged', 'failed_write', 'changed_map', 'online', 'unsafe_to_save'])
def test_advance_days_against_each_save_gate(days, scenario, tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(workshop_calendar, 'time', clock)
    source = tmp_path/'global-v35'
    source.write_bytes(b'last save')
    vault = SaveVault(tmp_path/'snapshots', source=source)
    events = []
    if scenario == 'failed_write':
        monkeypatch.setattr(vault, 'snapshot', Mock(side_effect=OSError('Unavailable')))
    if scenario == 'saved':
        save = vault.snapshot
        def snapshot(*args, **kwargs):
            events.append(('checkpoint', stamp(source)))
            return save(*args, **kwargs)
        monkeypatch.setattr(vault, 'snapshot', snapshot)
    initial = 90.0
    def can_save():
        return b'\0' if scenario == 'unsafe_to_save' else b'\1'
    def managed(target, name, *args):
        if name == 'get_CanSave':
            return 123
        if name == 'TriggerSave':
            events.append(('save', None))
            if scenario != 'unchanged':
                source.write_bytes(b'newly saved world')
            return None
        assert name == 'OnButtonSkipDay'
        events.append(('advance', args[0]))
        return None
    def check_scene():
        if scenario == 'changed_map' and events and clock.now > 200.15:
            raise WorkshopUnavailable('scene changed')
    def day_result(_):
        return initial + next((number for what, number in events if what == 'advance'), 0)
    monkeypatch.setattr(workshop_calendar, 'campaign_play_days', day_result)
    runtime = SimpleNamespace(
        game=SimpleNamespace(fingerprint_report={'compatibility':{'verified':True}},
                             get_managers_inst=lambda:10),
        _calendar_ready_at=0,
        ensure_debug=lambda:20, ptr=lambda value: value, class_name=lambda _: 'Game',
        prerequisites=Mock(), check_scene=check_scene, managed=managed,
        invoke=lambda _: int(scenario=='online'), read=lambda address, size: can_save())
    mapping={'DIR_SKIP_DAY': (1, 1, 0, '推进天数')}
    if scenario=='saved':
        ok, message = WorkshopRuntime.execute(runtime,'DIR_SKIP_DAY',mapping,day_count=days,day_vault=vault)
        assert ok and str(days) in message
        row, = vault.listing()
        assert row['reason'] == f'推进 {days} 天前'
        assert (vault.directory/(row['id']+'.save')).read_bytes() == b'newly saved world'
        assert [what for what, _ in events] == ['save', 'checkpoint', 'advance']
        with pytest.raises(WorkshopUnavailable,match='正在结算'):
            WorkshopRuntime.execute(runtime,'DIR_SKIP_DAY',mapping,day_count=days,day_vault=vault)
    else:
        with pytest.raises(WorkshopUnavailable):
            WorkshopRuntime.execute(runtime,'DIR_SKIP_DAY',mapping,day_count=days,day_vault=vault)
        assert all(what != 'advance' for what, _ in events)
        assert not vault.listing()


@pytest.mark.parametrize('key,expected', [('Wall0(Clone)','wall'),('Tower0_Greek(Clone)','tower'),
    ('Tower4(Clone)',None),('KnightTower0',None),('Tower01',None),('Farmhouse0(Clone)',None)])
def test_only_plain_wall_and_archer_tower_base_names(key, expected):
    assert foundation_kind(key) == expected


@pytest.mark.parametrize('retire_scene', [False, True])
@pytest.mark.parametrize('unchanged_identity', [False, True])
def test_forest_scope_and_restore_own_only(retire_scene, unchanged_identity):
    obj = 100
    address = obj + REGION_FIELD
    native_state = {address: 1, 721: 1}
    scene = [object()]
    writes = []
    def write(where, value):
        native_state[where] = value
        writes.append((where,value))
        return True
    game=SimpleNamespace(pid=4, scene_identity=lambda: scene[0],
                         read_mem=lambda where, count: bytes([native_state[where]]))
    runtime=SimpleNamespace(pid=4,game=game,_scene_scope=scene[0],check_scene=lambda:None,
                            core=SimpleNamespace(Core_WriteByte=write))
    feature=ForestConstruction(runtime)
    feature.sites=Mock(return_value={obj: 'owned'})
    feature.same_site=Mock(return_value=True)
    assert not feature.enabled()
    feature.sites.assert_not_called()
    assert feature.apply(True)==(True,1)
    if retire_scene:
        scene[0]=runtime._scene_scope=object()
    feature.same_site.return_value=unchanged_identity
    assert feature.apply(False)==(False,0)
    assert writes==([(address,0),(address,1)] if unchanged_identity and not retire_scene else [(address,0)])
    assert native_state[721]==1
    assert clean_snapshot({'workshop':{COMMAND:True}})['workshop']=={}


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


@pytest.mark.parametrize('language', ['zh', 'en'])
@pytest.mark.parametrize('acknowledge', [False, True])
def test_advisory_timer_retains_pending_until_button_can_confirm(ui_root, monkeypatch, language, acknowledge):
    import tkinter as tk
    clock=Clock()
    monkeypatch.setattr(release_advisory,'time',clock)
    monkeypatch.setattr(release_advisory,'current_language',lambda:language)
    values={release_advisory.KEY:release_advisory.PENDING}
    measured={}
    existing=set(ui_root.winfo_children())
    def save(value):
        values.update(value)
    def check_early():
        top,=tuple(w for w in ui_root.winfo_children() if isinstance(w,tk.Toplevel) and w not in existing)
        widgets=list(descendants(top))
        reader=next(w for w in widgets if isinstance(w,tk.Text))
        button=next(w for w in widgets if isinstance(w,tk.Button) and '15' in w.cget('text'))
        assert button.cget('state')=='disabled'
        assert reader.tag_ranges('risk') and reader.tag_ranges('strong')
        button.invoke()
        measured['blocked']=values[release_advisory.KEY]==release_advisory.PENDING
        if not acknowledge:
            top.destroy()
            return
        clock.sleep(15.01)
        def check_ready():
            measured['eligible']=button.cget('state')=='normal'
            button.invoke()
            if top.winfo_exists():
                top.destroy()
        top.after(1030,check_ready)
    ui_root.after(45,check_early)
    def close_if_stuck():
        for window in ui_root.winfo_children():
            if isinstance(window,tk.Toplevel) and window not in existing:
                window.destroy()
    emergency_close=ui_root.after(2500,close_if_stuck)
    try:
        assert release_advisory.show(SimpleNamespace(root=ui_root),lambda:dict(values),save) is acknowledge
    finally:
        ui_root.after_cancel(emergency_close)
    assert measured['blocked']
    if acknowledge:
        assert measured['eligible'] and values[release_advisory.KEY]==release_advisory.READ
    else:
        assert values[release_advisory.KEY]==release_advisory.PENDING
