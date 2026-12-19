"""Check restored HUD switches through the real application, sampler and canvas."""
from concurrent.futures import Future
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_construction_pipeline_r70 import ConstructionImage, construction_native_body, production_advisor_dto
from hud_support import visual_signature
from test_split_hud import canvas_texts, m, overlay, snapshot, tk_root


class InlineReaderQueue:
    def __init__(self):
        self.submissions = 0

    def submit(self, read):
        self.submissions += 1
        future = Future()
        try:
            future.set_result(read())
        except Exception as error:
            future.set_exception(error)
        return future


@pytest.fixture
def loaded_app(isolated_gui_root, monkeypatch, construction_native_body, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    root = isolated_gui_root
    timers = []

    def after(delay, callback=None, *args):
        if getattr(callback, '__name__', '') == '_advisor_pulse':
            timers.append(callback)
            return f'advisor-{len(timers)}'
        return None

    monkeypatch.setattr('threading.Thread.start', lambda thread: None)
    monkeypatch.setattr(m.ProcessHooker, 'attach', Mock(side_effect=AssertionError('isolated game fixture')))
    monkeypatch.setattr(root, 'after', after)
    monkeypatch.setattr(root, '_crownwatch_agreement_checked', True, raising=False)
    app = None

    def create(prefs):
        nonlocal app
        monkeypatch.setattr(m.TrainerGUIBase, '_load_user_preferences', lambda owner: prefs)
        def save_preferences(owner, values):
            prefs.clear()
            prefs.update(values)
            return True
        monkeypatch.setattr(m.TrainerGUIBase, '_save_user_preferences', save_preferences)
        app = m.TrainerGUI(root)
        app.is_minimized = True  # Skip desktop labels after the real radar callback.
        original = app.hooker
        image = ConstructionImage(construction_native_body)
        image.h_process = 1
        image._workshop_lock = nullcontext()
        image.get_game_window_rect = lambda: (999, 100, 100, 1280, 901)
        monkeypatch.setattr(m.user32, 'GetForegroundWindow', lambda: 999)
        app.hooker = app.overlay.hooker = image
        app._protected_scene_was_ready = True
        app._hud_sampling_visible = True
        app._hud_options = {'hud': True, 'stamina': True, 'upgrade_hint': bool(prefs.get('upgrade_hint'))}
        data = snapshot()
        data['views'] = (dict(data['views'][0], rect=(0, 0, 1, 1)),)
        app._latest_hud_status = data
        app.campaign_tick = lambda status: None  # Campaign archive I/O is tested separately.
        app._advisor_position_windows = Mock()
        native_executor = app._workshop_executor
        app._workshop_executor = InlineReaderQueue()
        app._test_resources = original, native_executor
        return app, timers

    yield create
    if app:
        app.running = False
        app.overlay.close()
        app.mouse_pointer.hide()
        original, executor = app._test_resources
        executor.shutdown(wait=False, cancel_futures=True)
        app.shutdown_standalone_runtime()
        original.detach()


@pytest.mark.parametrize('interruption', ('focus', 'master', 'map_loading', 'new_scene', 'menu'))
def test_saved_construction_survives_hud_lifecycle(loaded_app, interruption, monkeypatch):
    app, timers = loaded_app({'advisor': {'construction': True, 'construction_list': True}})
    world = app.hooker.add_building(done=42., x=4.)
    distant = app.hooker.add_building(done=70., x=40.)
    assert app.advisor_vars['construction'].get() and app._advisor_timer
    app.update_boss_radar_ui(app._latest_hud_status)
    app._advisor_pulse()
    assert app._workshop_executor.submissions == 1

    if interruption == 'focus':
        app._hud_sampling_visible = False
    elif interruption == 'master':
        app.boss_hud_enabled.set(False)
        app.toggle_master_hud()
        app._hud_options['hud'] = False
    elif interruption == 'menu':
        app._hud_pause_hidden = True
    else:
        app._protected_scene_was_ready = False
        if interruption == 'new_scene':
            app.hooker._scene_generation += 1
            app.hooker.set_jobs(())
            world = app.hooker.add_building(done=47., x=4.)
            distant = app.hooker.add_building(done=73., x=40.)
    app._advisor_pulse()
    before = app._workshop_executor.submissions
    assert before == 1
    # Verify that a collector can really go idle with no active HUD.
    if interruption in ('focus', 'master'):
        assert app._advisor_timer is None
    if interruption == 'focus':
        app._hud_sampling_visible = True
    elif interruption == 'master':
        app.boss_hud_enabled.set(True)
        app.toggle_master_hud()
        app._hud_options['hud'] = True
    elif interruption == 'menu':
        app._hud_pause_hidden = False
    else:
        app._protected_scene_was_ready = True

    app.update_boss_radar_ui(app._latest_hud_status)
    assert app._advisor_timer is not None and timers
    app._advisor_due = 0.
    app._advisor_pulse()
    assert app._workshop_executor.submissions == before + 1
    app._advisor_pulse()
    facts = app._advisor_facts
    assert facts['scope'][:3] == app._advisor_context()[:3]
    assert {row['target'][0] for row in facts['facilities']} == {world, distant}

    data = dict(app._latest_hud_status)
    production_advisor_dto(app, data)
    monkeypatch.setattr(m.user32, 'IsIconic', lambda handle: 0)
    monkeypatch.setattr(m.user32, 'GetForegroundWindow', lambda: 0)
    app.overlay.update_overlay(data, {})
    canvas = app.overlay.canvas
    assert canvas._construction_visible_uids == {world}
    assert canvas._construction_list_painter.bounds
    assert any(f'施工 {47 if interruption == "new_scene" else 42}%' in label for label in canvas_texts(canvas))
    assert any(f'{73 if interruption == "new_scene" else 70}%' in label for label in canvas_texts(canvas))


@pytest.mark.parametrize('key', ('staff', 'skills', 'facilities', 'upgrade_hint', 'frontline', 'enemy_types', None))
def test_only_hud_readers_resume_without_a_new_worker(loaded_app, key):
    prefs = {key: True} if key == 'upgrade_hint' else {'advisor': {key: True}} if key else {}
    app, timers = loaded_app(prefs)
    app._advisor_timer = None
    app.overlay.minimap_enabled = False
    app._hud_sampling_visible = False
    start = len(timers)
    app.update_boss_radar_ui(app._latest_hud_status)
    assert len(timers) == start
    app._hud_sampling_visible = True
    app.update_boss_radar_ui(app._latest_hud_status)
    app.update_boss_radar_ui(app._latest_hud_status)
    expect = int(key in ('staff', 'skills', 'upgrade_hint', 'frontline'))
    assert len(timers) == start + expect
    app.overlay.minimap_enabled = True
    app.update_boss_radar_ui(app._latest_hud_status)
    app.update_boss_radar_ui(app._latest_hud_status)
    assert len(timers) == start + expect + int(key == 'facilities')
    assert app._workshop_executor.submissions == 0


def test_management_strip_works_with_only_its_own_switch(overlay):
    overlay.minimap_enabled = overlay.clock_enabled = False
    overlay.stats_hud_enabled = overlay.stamina_bar_enabled = False
    overlay.information_enabled = True
    data = {'navigation': snapshot()['navigation']}
    overlay.update_overlay(data, {})
    assert overlay.is_visible
    assert overlay.canvas._information_panel_bounds
    assert not overlay.canvas._map_hitboxes
    overlay.map_master_enabled = False
    overlay.update_overlay(data, {})
    assert not overlay.is_visible


def test_construction_observation_times_do_not_force_new_layout():
    first = dict(uid=17, name='城墙', x=5., percent=42, assigned=1,
                 observed=100., changed=99., assignment_observed=98.)
    second = dict(first, observed=102., changed=101., assignment_observed=101.)

    def signature(row):
        return visual_signature({'advisor': {'construction': (row,), 'construction_list': (row,)}})

    assert signature(first) == signature(second)
    assert signature(first) != signature(dict(second, percent=43))
    assert signature(first) != signature(dict(second, assigned=0))
