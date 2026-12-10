"""Use R110's saved setting shape and verify the full world/side hand-off."""
from copy import deepcopy
import tkinter as tk

import pytest

from test_construction_pipeline_r70 import construction_native_body, production_advisor_dto
from test_hud_coverage_r108 import position
from test_hud_lifecycle_r109 import loaded_app
from test_release_surface_r108 import widgets
from test_split_hud import canvas_texts, m, view
from ui_language import tr


@pytest.mark.parametrize('direction,side', ((-1, '左侧'), (1, '右侧')))
def test_existing_world_setting_restores_side_card_and_tracks_camera(loaded_app, monkeypatch, direction, side):
    prefs = {'advisor': {'construction': True}}
    monkeypatch.setattr(m.TrainerGUIBase, '_save_user_preferences', lambda owner, value: prefs.update(deepcopy(value)))
    app, _ = loaded_app(prefs)
    site = app.hooker.add_building(done=31., total=75, x=direction*9.2)
    app._advisor_pulse()
    app._advisor_pulse()
    data = dict(app._latest_hud_status)
    production_advisor_dto(app, data)
    assert prefs['advisor'] == {'construction': True, 'construction_list': True}
    assert len(data['advisor']['construction']) == len(data['advisor']['construction_list']) == 1
    monkeypatch.setattr(m.user32, 'IsIconic', lambda handle: 0)
    monkeypatch.setattr(m.user32, 'GetForegroundWindow', lambda: 0)
    app.overlay.update_overlay(data, {})
    canvas = app.overlay.canvas
    assert canvas._construction_visible_uids == {site}
    assert not getattr(getattr(canvas, '_construction_list_painter', None), 'bounds', {})

    moved = position(data, 0, -direction*4.)
    assert app.overlay.viewport_needs_layout(moved)
    app.overlay.update_overlay(moved, {})
    assert not canvas._construction_visible_uids
    painter = canvas._construction_list_painter
    assert set(painter.bounds) == {side}
    assert '41%' in canvas_texts(canvas)
    assert any('工匠' in label for label in canvas_texts(canvas))
    before = len(canvas.find_all())
    for _ in range(10):
        app.overlay.update_overlay(data, {})
        assert canvas._construction_visible_uids == {site}
        assert not painter.bounds
        app.overlay.update_overlay(moved, {})
        assert set(painter.bounds) == {side}
    assert len(canvas.find_all()) == before
    assert app._workshop_executor.submissions == 1

    split = dict(data, views=(view(1, 0), view(2, -direction*4.)))
    app.overlay.update_overlay(split, {})
    assert app.overlay._split_canvases[1]._construction_visible_uids == {site}
    assert not any(getattr(getattr(pane, '_construction_list_painter', None), 'bounds', {})
                   for pane in app.overlay._split_canvases.values())


def test_explicit_side_off_survives_and_both_control_locations_stay_linked(loaded_app, monkeypatch):
    prefs = {'advisor': {'construction': True, 'construction_list': False}}
    saved = []
    monkeypatch.setattr(m.TrainerGUIBase, '_save_user_preferences', lambda owner, value: saved.append(deepcopy(value)))
    app, _ = loaded_app(prefs)
    assert not saved and not app.advisor_vars['construction_list'].get()
    app.switch_tab('general')
    by_setting = {name: [child for child in widgets(app.root) if isinstance(child, tk.Checkbutton)
                         and str(child.cget('variable')) == str(app.advisor_vars[name])]
                  for name in ('construction', 'construction_list')}
    for name, label in (('construction', '施工进度'), ('construction_list', '左右施工清单')):
        assert len(by_setting[name]) == 2
        assert all(child.cget('text') == tr(label) for child in by_setting[name])
    for control in by_setting['construction']:
        control.invoke()
        assert not app.advisor_vars['construction_list'].get()
    by_setting['construction_list'][1].invoke()
    by_setting['construction'][0].invoke()
    assert saved[-1]['advisor']['construction_list'] and not saved[-1]['advisor']['construction']
    app.hooker.add_building(done=31., total=75, x=2.)
    app._advisor_pulse()
    app._advisor_pulse()
    data = dict(app._latest_hud_status)
    production_advisor_dto(app, data)
    assert not data['advisor'].get('construction') and len(data['advisor']['construction_list']) == 1


def test_first_world_enable_after_an_unrelated_edit_brings_back_side_cards(loaded_app, monkeypatch):
    writes = []
    monkeypatch.setattr(m.TrainerGUIBase, '_save_user_preferences', lambda owner, value: writes.append(deepcopy(value)))
    app, _ = loaded_app({})
    app.advisor_vars['enemy_types'].set(True)
    app.advisor_options_changed('enemy_types')
    assert 'construction_list' not in writes[-1]['advisor']
    app.advisor_vars['construction'].set(True)
    app.advisor_options_changed('construction')
    assert app.advisor_vars['construction_list'].get()
    assert writes[-1]['advisor']['construction_list'] is True
