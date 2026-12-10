"""Cover the memory control, disk and safe entry rather than just its widgets."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import tkinter as tk

import pytest

from crownwatch_ui.settings_pages import memory
from feature_memory import FeatureMemory, clean_snapshot
from feature_memory_ui import FeatureMemoryUI
from memory_exchange import import_file
from test_feature_memory_r37 import owner
from test_release_surface_r108 import widgets
from test_split_hud import m
from ui_language import tr


class SpeedSession(FeatureMemoryUI):
    def __init__(self, path, mode, key='a'):
        self.feature_memory = FeatureMemory(path)
        self.feature_memory.data.update(guard=False, enabled=True, mode=mode)
        self._memory_current = {'key': key, 'label': key}
        self._memory_current_key = self.feature_memory.visit(self._memory_current)
        self._memory_engine = 'external'
        self._memory_busy = self._memory_guard_pending = self._memory_sampling_paused = False
        self._memory_restore_active = False
        self._memory_restore_generation = 0
        self._memory_choice = None
        self._memory_window = None
        self._memory_cached_snapshot = None
        self._workshop_pending = set()
        self._feature_configs = [{'id': 'preserve_camps'}, {'id': 'grant_coins', 'action_currency': 'coin'}]
        self.cheat_states = {'preserve_camps': True, 'grant_coins': False}
        self._workshop_states = {}
        self.applied_monarch_speed = self.applied_npc_speed = 1.
        self._camp_speed = self.variable(4)
        self.monarch_speed, self.npc_speed = self.variable(1.), self.variable(1.)
        self.lbl_monarch_val, self.lbl_npc_val = NS(config=Mock()), NS(config=Mock())
        self.hooker = NS(pid=10, h_process=1, _process_generation=2, _scene_generation=3,
                         scene_identity=lambda: (10, 20), is_gameplay_ready=lambda: True,
                         set_monarch_speed=Mock(return_value=True), set_npc_speed=Mock(return_value=True))
        self.root = NS(after=lambda delay, callback: self.callbacks.append(callback))
        self.callbacks = []
        self.running = True
        self.log = Mock()
        self.overlay = NS(notify_workshop=Mock())
        self.sync_all_hud_options = self.toggle_master_hud = Mock()
        self.apply_monarch_speed = m.TrainerGUIBase.apply_monarch_speed.__get__(self)
        self.apply_npc_speed = m.TrainerGUIBase.apply_npc_speed.__get__(self)

    @staticmethod
    def variable(initial):
        state = [initial]
        return NS(get=lambda: state[0], set=lambda value: state.__setitem__(0, value))

    def cache_feature_memory(self):
        pass


@pytest.mark.parametrize('mode', ('save', 'global'))
def test_two_speeds_survive_close_and_new_owner_and_apply_only_when_scene_is_ready(tmp_path, monkeypatch, mode):
    path = tmp_path/'current.json'
    app = SpeedSession(path, mode)
    assert app.apply_monarch_speed(3.) and app.apply_npc_speed(2.)
    app._camp_speed.set(8)
    assert app.memory_before_close()
    reopened = SpeedSession(path, mode, 'b' if mode == 'global' else 'a')
    assert (reopened.applied_monarch_speed, reopened.applied_npc_speed) == (1., 1.)
    ready, clock = [False], [0.]
    reopened.hooker.is_gameplay_ready = lambda: ready[0]
    monkeypatch.setattr('feature_memory_ui.time.monotonic', lambda: clock[0])
    reopened._memory_restore_for_entry()
    assert reopened._memory_restore_active
    # Closing here must preserve the last known profile even if no write ran.
    assert reopened.memory_before_close()
    stored = FeatureMemory(path).recall(reopened._memory_current_key)
    assert stored['monarch_speed'] == 3. and stored['npc_speed'] == 2.
    reopened.hooker.set_monarch_speed.assert_not_called()
    reopened.hooker.set_npc_speed.assert_not_called()
    for now, status in ((.15, False), (.30, True), (.45, True), (.63, True)):
        clock[0], ready[0] = now, status
        reopened.callbacks.pop(0)()
    assert not reopened.callbacks and not reopened._memory_restore_active
    reopened.hooker.set_monarch_speed.assert_called_once_with(3.)
    reopened.hooker.set_npc_speed.assert_called_once_with(2.)
    assert (reopened.applied_monarch_speed, reopened.applied_npc_speed, reopened._camp_speed.get()) == (3., 2., 8)
    assert reopened.cheat_states == {'preserve_camps': True, 'grant_coins': False}


def test_saved_exit_only_updates_global_after_actual_close_request(tmp_path):
    app = owner(tmp_path)
    app.feature_memory.data['mode'] = 'global'
    key = app._memory_current_key
    app.feature_memory.remember(key, {'monarch_speed': 5, 'npc_speed': 5})
    app._memory_guard_pending = False
    app.memory_leave()
    assert app.feature_memory.data['global']['external']['monarch_speed'] == 5.
    assert app.feature_memory.data['profiles'][key]['snapshot']['monarch_speed'] == 2.
    app._memory_busy = False
    assert app.memory_before_close()
    assert app.feature_memory.data['global']['external']['monarch_speed'] == 2.


@pytest.mark.parametrize('source_has_snapshot', (True, False))
def test_a_new_empty_visit_cannot_replace_saved_values_or_slot_opt_out(tmp_path, source_has_snapshot):
    actual, incoming = (FeatureMemory(tmp_path/name) for name in ('active.json', 'incoming.json'))
    for store in (actual, incoming):
        store.data['enabled'] = True
        store.visit({'key': 'a', 'label': 'A'})
    empty, populated = (actual, incoming) if source_has_snapshot else (incoming, actual)
    row = populated.data['profiles']['external:a']
    row.update(snapshot=clean_snapshot({'monarch_speed': 3, 'npc_speed': 2}), updated=10., enabled=False)
    empty.data['profiles']['external:a']['updated'] = 20.
    actual.flush();incoming.flush()
    import_file(actual, incoming.path)
    merged = FeatureMemory(actual.path).data['profiles']['external:a']
    assert merged['updated'] == 20. and not merged['enabled']
    assert (merged['snapshot']['monarch_speed'], merged['snapshot']['npc_speed']) == (3., 2.)


@pytest.mark.parametrize('change_speed_after_import', (False, True))
def test_legacy_button_restores_saved_record_without_live_writes(ui_root, tmp_path, monkeypatch, change_speed_after_import):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = FeatureMemory(tmp_path/'KingdomTrainer'/'feature_memory.json')
    legacy.data['enabled'] = True
    key = legacy.visit({'key': 'a', 'label': 'A'})
    legacy.remember(key, {'monarch_speed': 3., 'npc_speed': 2.})
    legacy.flush()
    app = SpeedSession(tmp_path/'isolated'/'feature_memory.json', 'save')
    app.feature_memory.data['enabled'] = False
    app.feature_memory.flush()
    app.root = ui_root
    errors = []
    monkeypatch.setattr(ui_root, 'report_callback_exception', lambda kind, error, tb: errors.append(error))
    try:
        memory(app)
        button, = (widget for widget in widgets(app._memory_window) if isinstance(widget, tk.Button)
                   and widget.cget('text') == tr('导入旧版记忆'))
        button.invoke()
        assert app._memory_enabled_var.get()
        app.hooker.set_monarch_speed.assert_not_called()
        app.hooker.set_npc_speed.assert_not_called()
        assert app.feature_memory.path.with_suffix('.before-import.json').is_file()
        if change_speed_after_import:
            assert app.apply_npc_speed(4.)
        assert app.memory_before_close()
        record = FeatureMemory(app.feature_memory.path).recall(key)
        assert record['monarch_speed'] == 3. and record['npc_speed'] == (4. if change_speed_after_import else 2.)
        assert not errors
    finally:
        app._memory_window.destroy()


def test_npc_rejected_write_keeps_confirmed_value_and_clears_pending_native_multiplier(tmp_path):
    core = NS(Core_IsAttached=lambda: True, Core_SetNpcSpeed=Mock(side_effect=[0, 1]))
    reader = NS(core=core, pid=11, _process_generation=1, npc_speed_multiplier=1.)
    app = SpeedSession(tmp_path/'current.json', 'save')
    app.hooker.set_npc_speed = m.ProcessHooker.set_npc_speed.__get__(reader)
    app.handle_cheat_failure = Mock()
    app.npc_speed.set(2.)
    assert app.apply_npc_speed(2., play_beep=True) is False
    assert [call.args[0].value for call in core.Core_SetNpcSpeed.call_args_list] == [2., 1.]
    assert reader.npc_speed_multiplier == app.applied_npc_speed == app.npc_speed.get() == 1.
    assert not app.lbl_npc_val.config.called
    assert app.memory_before_close()
    assert FeatureMemory(app.feature_memory.path).recall(app._memory_current_key)['npc_speed'] == 1.
