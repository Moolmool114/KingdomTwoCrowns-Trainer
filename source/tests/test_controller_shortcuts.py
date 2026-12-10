from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

import controller_shortcuts as controller
import gamepad_shortcuts as pad
from test_split_hud import m as trainer


def test_catalogue_covers_the_final_keyboard_table():
    cheats = trainer.CHEATS
    items = pad.build_catalog(cheats, trainer.SPEED_PRESETS, 'Ctrl+E')
    assert {key.removeprefix('cheat.') for key in items if key.startswith('cheat.')} == {
        spec[2] for spec in pad.cheat_shortcuts(cheats)}
    assert [('monarch.'+str(i) in items, 'npc.'+str(i) in items)
            for i in range(1, 10)] == [(True, True)]*9
    assert items['wheel'].keyboard == 'Ctrl+E'
    assert items['cheat.specialist_durability'].scope == 'island'
    assert items['downgrade'].scope == 'game' and items['ui.undo'].scope == 'app'
    assert items['cheat.full_coins'].keyboard == 'Ctrl+F7'
    assert items['cheat.full_gems'].keyboard == 'Ctrl+F8'
    assert {action.keyboard for action in items.values() if action.scope == 'app'} == {
        'Ctrl+K', 'Ctrl+F', 'Ctrl+Z', 'Ctrl+Y', 'Ctrl+S', 'Ctrl+Enter', 'Shift+Enter', 'Delete', 'Home', 'End'}


def test_config_handles_old_preferences_and_reserved_or_overlapping_combinations():
    assert pad.normalize(None, ()) == {'enabled': False, 'slot': 0, 'bindings': {}}
    raw = {'enabled': True, 'slot': False, 'bindings': {'coins': ['X', 'LS'], 'gems': ['LS', 'X'],
            'wheel': ['LS', 'RS'], 'hud': [None, False], 'missing': ['Y', 'RB']}}
    assert pad.normalize(raw, ('coins', 'gems', 'wheel', 'hud')) == {
        'enabled': True, 'slot': 0, 'bindings': {'coins': ['LS', 'X']}}


def test_stick_requires_new_tilt_and_releasing_an_extra_button_cannot_dispatch_twice():
    edges = pad.Edges()
    flags = pad.pair('LS', 'Y')
    assert edges.read(pad.Sample(flags)) == (0, False)
    assert edges.read(pad.Sample()) == (0, False)
    assert edges.read(pad.Sample(flags, 22000)) == (flags, True)
    assert edges.read(pad.Sample(flags | pad.BUTTONS['A'], 22000))[0] != flags
    assert edges.read(pad.Sample(flags, 22000)) == (0, False)
    assert edges.read(pad.Sample(0, 12000)) == (0, False)
    assert edges.read(pad.Sample(0, 20000)) == (0, False)
    edges.read(pad.Sample())
    assert edges.read(pad.Sample(0, -20000)) == (0, True)


class Rig:
    def __init__(self, monkeypatch, *, enabled=True):
        self.now = 0.
        self.queue = deque()
        monkeypatch.setattr(controller, 'monotonic', lambda: self.now)
        monkeypatch.setattr(controller, 'post_ui', lambda owner, call, **options: self.queue.append(call))
        self.hwnd = 100
        self.scope = (31, 2, 3, 4)
        self.owner = SimpleNamespace(hooker=SimpleNamespace(h_process=1), running=True, current_theme='default',
            _radial_context=lambda: self.scope, _radial_config={'hotkey': 'Alt+Q'}, _radial_pad_open=False,
            _protected_scene_was_ready=True, toggle_cheat=Mock(), downgrade_nearby=Mock(),
            _load_user_preferences=lambda: {'existing': True}, _save_user_preferences=Mock(return_value=True))
        self.manager = controller.ControllerShortcuts(self.owner, trainer.CHEATS, trainer.SPEED_PRESETS,
            {'controller_shortcuts': {'enabled': enabled, 'slot': 2, 'bindings': {'cheat.full_coins': ['LS','X'],
                'cheat.specialist_durability': ['RS','X'], 'downgrade': ['LS','Y'], 'ui.undo': ['LS','LB']}}})
        self.hardware = SimpleNamespace(read=True, sample=Mock())
        self.manager.hardware = self.hardware
        self.api = SimpleNamespace(GetForegroundWindow=lambda: self.hwnd)

    def input(self, sample, *, app=False, reserved=False, flush=True, delay=.6):
        self.now += delay
        self.hardware.sample.return_value = sample
        self.manager.poll(self.api, self.hwnd, app, bool(self.hwnd) and not app, reserved)
        if flush:
            while self.queue:
                self.queue.popleft()()


def test_button_hold_reconnect_and_foreign_focus_require_neutral(monkeypatch):
    rig = Rig(monkeypatch)
    chord = pad.Sample(pad.pair('LS', 'X'))
    rig.input(pad.Sample())
    rig.input(chord)
    rig.input(chord)
    rig.input(None)
    rig.input(chord)
    rig.hwnd = 0
    rig.input(chord)
    rig.hwnd = 100
    rig.input(chord)
    assert rig.owner.toggle_cheat.call_count == 1
    rig.input(pad.Sample())
    rig.input(chord)
    assert rig.owner.toggle_cheat.call_count == 2
    assert all(call.args == (2,) for call in rig.hardware.sample.call_args_list)


def test_stale_focus_and_scene_cancel_actions_already_queued(monkeypatch):
    rig = Rig(monkeypatch)
    rig.input(pad.Sample())
    rig.input(pad.Sample(pad.pair('LS','Y')), flush=False)
    rig.scope = (31, 2, 4, 4)
    rig.queue.popleft()()
    assert not rig.owner.downgrade_nearby.called
    rig.input(pad.Sample())
    rig.input(pad.Sample(pad.pair('LS','Y')), flush=False)
    rig.hwnd = 555
    rig.queue.popleft()()
    assert not rig.owner.downgrade_nearby.called


def test_civilization_alias_and_typing_guard(monkeypatch):
    rig = Rig(monkeypatch)
    rig.owner.current_theme = 'shogun'
    chord = pad.Sample(pad.pair('RS','X'))
    rig.input(pad.Sample(), app=True)
    rig.input(chord, app=True)
    assert not rig.owner.toggle_cheat.called
    rig.input(pad.Sample())
    rig.input(chord)
    rig.owner.toggle_cheat.assert_called_once_with('ninja_durability')
    rig.owner._basic_typing = True
    rig.input(pad.Sample(), app=True)
    rig.input(pad.Sample(pad.pair('LS','X')), app=True)
    assert rig.owner.toggle_cheat.call_count == 1


def test_binding_editor_capture_and_preferences_do_not_dispatch(monkeypatch):
    rig = Rig(monkeypatch)
    manager = rig.manager
    manager.editor_hwnd = rig.hwnd
    request = manager.capture_request = object()
    chord = pad.Sample(pad.pair('LS','X'))
    rig.input(chord, app=True)
    assert manager.captured_pair is None
    rig.input(pad.Sample(), app=True)
    rig.input(chord, app=True)
    assert manager.captured_pair == (request, ('LS', 'X'))
    manager.capture_request = None
    rig.input(pad.Sample(), app=True)
    rig.input(chord, app=True)
    assert not rig.owner.toggle_cheat.called
    assert manager.save(dict(manager.preferences, enabled=False))
    prefs = rig.owner._save_user_preferences.call_args.args[0]
    assert prefs['existing'] and not prefs['controller_shortcuts']['enabled']
    before = len(rig.hardware.sample.call_args_list)
    rig.input(chord)
    assert len(rig.hardware.sample.call_args_list) == before


def test_unplugged_poll_throttles_and_disabled_never_polls(monkeypatch):
    rig = Rig(monkeypatch, enabled=False)
    rig.input(None)
    assert not rig.hardware.sample.called
    rig.manager.save(dict(rig.manager.preferences, enabled=True))
    rig.input(None)
    for _ in range(30):
        rig.input(None, delay=.01)
    assert rig.hardware.sample.call_count == 1
    rig.input(None, delay=.3)
    assert rig.hardware.sample.call_count == 2
