"""Verify the actual desktop's two meanings of construction progress."""
from copy import deepcopy
from types import SimpleNamespace
import tkinter as tk

import pytest

from runtime_diagnostics import RuntimeDiagnostics
from test_hud_lifecycle_r109 import loaded_app
from test_release_surface_r108 import widgets
from test_split_hud import canvas_texts, m
from test_construction_pipeline_r70 import construction_native_body, production_advisor_dto
from ui_language import tr


@pytest.mark.parametrize('saved', (None, False, True))
def test_upgrade_from_saved_card_fields_keeps_explicit_choices(loaded_app, monkeypatch, saved):
    prefs = {'building_card': {'opacity': 0, 'fields': ['title', 'work']},
             'advisor': {'frontline': False}}
    if saved is not None:
        prefs['advisor']['construction'] = saved
    writes = []
    monkeypatch.setattr(m.TrainerGUIBase, '_save_user_preferences',
                        lambda owner, value: writes.append(deepcopy(value)))
    app, _ = loaded_app(prefs)
    expected = saved is not False
    assert app.advisor_vars['construction'].get() is expected
    assert app._advisor_options['construction'] is expected
    assert app.advisor_vars['construction_list'].get() is expected
    assert not any(app._advisor_options[key] for key in app._advisor_options
                   if key not in ('construction', 'construction_list'))
    if expected:
        assert len(writes) == 1 and writes[0]['advisor'] == {
            'frontline': False, 'construction': True, 'construction_list': True}
        assert writes[0]['building_card'] == {'opacity': 0, 'fields': ['title', 'work']}
    else:
        assert not writes


@pytest.mark.parametrize('prefs', ({}, {'building_card': {'fields': ['title']}}))
def test_fresh_and_card_without_progress_keep_the_existing_default(loaded_app, monkeypatch, prefs):
    writes = []
    monkeypatch.setattr(m.TrainerGUIBase, '_save_user_preferences',
                        lambda owner, value: writes.append(deepcopy(value)))
    app, _ = loaded_app(deepcopy(prefs))
    assert not app.advisor_vars['construction'].get()
    assert app._advisor_timer is None
    assert not writes


def test_card_and_intelligence_share_one_world_switch(loaded_app, monkeypatch):
    prefs = {'building_card': {'opacity': 0, 'fields': ['title', 'work']}}
    monkeypatch.setattr(m.TrainerGUIBase, '_save_user_preferences', lambda owner, values: prefs.update(values))
    app, _ = loaded_app(prefs)
    app.switch_tab('general')
    controls = [child for child in widgets(app.root) if isinstance(child, tk.Checkbutton)]
    variable = str(app.advisor_vars['construction'])
    world = [widget for widget in controls if str(widget.cget('variable')) == variable]
    card, = [widget for widget in controls if widget.cget('text') == tr('卡内进度')]
    assert len(world) == 2 and all(widget.cget('text') == tr('施工进度') for widget in world)
    assert str(card.cget('variable')) != variable
    assert app._advisor_options['construction']

    card.invoke()
    assert 'work' not in app.building_card_options.fields
    assert app._advisor_options['construction'] and prefs['advisor']['construction']
    world[0].invoke()
    assert not app._advisor_options['construction'] and not prefs['advisor']['construction']
    world[1].invoke()
    assert app._advisor_options['construction'] and prefs['advisor']['construction']

    site = app.hooker.add_building(done=31., total=75, x=4.)
    app._advisor_pulse()
    app._advisor_pulse()
    assert len(app._advisor_facts['facilities']) == 1
    data = dict(app._latest_hud_status)
    production_advisor_dto(app, data)
    monkeypatch.setattr(m.user32, 'IsIconic', lambda handle: 0)
    monkeypatch.setattr(m.user32, 'GetForegroundWindow', lambda: 0)
    app.overlay.update_overlay(data, {})
    assert app.overlay.canvas._construction_visible_uids == {site}
    assert any('施工 41%' in text for text in canvas_texts(app.overlay.canvas))


def test_feedback_records_only_counts_from_existing_advisor_snapshot():
    diary = RuntimeDiagnostics(clock=lambda: 1.)
    app = SimpleNamespace(hooker=SimpleNamespace(h_process=1), _hud_options={'hud': True})
    status = {'advisor': {'construction': ({'uid': 123, 'name': '墙'},),
                         'construction_list': ({'uid': 123}, {'uid': 456}),
                         'skills': {1: ({'name': 'skill'},)}}}
    assert diary.sample(app, True, status, 1.)
    assert diary.last_gameplay['frame']['advisor_rows'] == dict(
        construction=1, construction_list=2, skills=1, facility_stock=0)
    assert not diary.sample(app, True, status, 1.1)
