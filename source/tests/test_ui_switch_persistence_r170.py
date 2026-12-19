"""R170: user-facing session switches survive closing and reopening the trainer."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from test_split_hud import m


class _Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def _fake_owner(monkeypatch):
    prefs = {
        'ui_sdr_theme': 'system',
        'ui_scale_auto': True,
        'resource_grants': {'gold': 500},
        'unrelated_future_setting': ['keep', 'me'],
    }

    def load():
        return dict(prefs)

    def save(values):
        prefs.clear()
        prefs.update(values)
        return True

    owner = SimpleNamespace(
        _load_user_preferences=load,
        _save_user_preferences=save,
        root=SimpleNamespace(attributes=MagicMock()),
        overlay=SimpleNamespace(
            sound_enabled=False, hud_enabled=True, radar_enabled=True,
            boss_bar_enabled=True, greed_bar_enabled=True,
            citizen_bar_enabled=True, structure_bar_enabled=True,
            merge_bars_enabled=True, stamina_bar_enabled=True,
            stats_hud_enabled=True, hotkey_deck_enabled=True,
            hide=MagicMock(),
        ),
        hud_launcher=SimpleNamespace(hide=MagicMock()),
        _sounds=MagicMock(),
        log=MagicMock(),
        _hud_last_signature='old',
        _hud_next_static_draw=12,
        _hud_content_due=12,
    )
    defaults = m.load_switch_preferences({})
    for key, value in defaults.items():
        var_name = 'boss_radar_enabled' if key == 'boss_radar_enabled' else key
        setattr(owner, var_name, _Var(value))
    for method in (
        '_remember_preferences', 'apply_topmost', 'toggle_master_hud',
        'toggle_boss_bar', 'toggle_greed_bar', 'toggle_citizen_bar',
        'toggle_structure_bar', 'toggle_merge_bars', 'toggle_boss_radar',
        'toggle_stamina_bar', 'toggle_stats_hud', 'toggle_master_sound',
        'toggle_boss_sound', 'toggle_hotkey_deck', 'toggle_hotkey_deck_ui',
    ):
        setattr(owner, method, getattr(m.TrainerGUIBase, method).__get__(owner))
    monkeypatch.setattr(m, 'play_toggle', lambda *a, **k: None)
    monkeypatch.setattr(m, 'play_ui', lambda *a, **k: None)
    return owner, prefs


def test_r169_missing_or_invalid_switches_keep_existing_defaults():
    assert m.load_switch_preferences({}) == m.SWITCH_PREFERENCE_DEFAULTS
    loaded = m.load_switch_preferences({
        'sound_enabled': True, 'boss_sound_enabled': 1,
        'boss_hud_enabled': 'false', 'boss_radar_enabled': False,
        'ontop_enabled': None, 'greed_bar_enabled': 0,
        'hotkey_deck_enabled': True, 'unrelated': 'keep',
    })
    assert loaded['sound_enabled'] is True
    assert loaded['hotkey_deck_enabled'] is True
    assert loaded['boss_radar_enabled'] is False
    for key in ('boss_sound_enabled', 'boss_hud_enabled', 'ontop_enabled', 'greed_bar_enabled'):
        assert loaded[key] is m.SWITCH_PREFERENCE_DEFAULTS[key]
    assert all(type(value) is bool for value in loaded.values())
    assert 'unrelated' not in loaded


def test_all_visual_audio_and_topmost_handlers_persist_and_preserve_other_prefs(monkeypatch):
    owner, prefs = _fake_owner(monkeypatch)

    owner.ontop_enabled.set(True)
    owner.apply_topmost()
    owner.root.attributes.assert_called_once_with('-topmost', True)
    assert prefs['ontop_enabled'] is True

    owner.boss_hud_enabled.set(False)
    owner.toggle_master_hud()
    assert owner.overlay.hud_enabled is False
    assert owner.overlay.hide.called and owner.hud_launcher.hide.called
    assert prefs['boss_hud_enabled'] is False

    handlers = (
        ('boss_bar_enabled', 'toggle_boss_bar', 'boss_bar_enabled'),
        ('greed_bar_enabled', 'toggle_greed_bar', 'greed_bar_enabled'),
        ('citizen_bar_enabled', 'toggle_citizen_bar', 'citizen_bar_enabled'),
        ('structure_bar_enabled', 'toggle_structure_bar', 'structure_bar_enabled'),
        ('merge_bars_enabled', 'toggle_merge_bars', 'merge_bars_enabled'),
        ('boss_radar_enabled', 'toggle_boss_radar', 'radar_enabled'),
        ('stamina_bar_enabled', 'toggle_stamina_bar', 'stamina_bar_enabled'),
        ('stats_hud_enabled', 'toggle_stats_hud', 'stats_hud_enabled'),
    )
    for pref_key, handler, overlay_key in handlers:
        getattr(owner, pref_key).set(False)
        getattr(owner, handler)()
        assert prefs[pref_key] is False
        assert getattr(owner.overlay, overlay_key) is False

    owner.sound_enabled.set(True)
    owner.toggle_master_sound()
    assert owner.overlay.sound_enabled is False  # alert channel still off
    assert prefs['sound_enabled'] is True
    owner.boss_sound_enabled.set(True)
    owner.toggle_boss_sound()
    assert owner.overlay.sound_enabled is True
    assert prefs['boss_sound_enabled'] is True

    owner.toggle_hotkey_deck()
    assert owner.overlay.hotkey_deck_enabled is False
    assert prefs['hotkey_deck_enabled'] is False
    owner.hotkey_deck_enabled.set(True)
    owner.toggle_hotkey_deck_ui()
    assert owner.overlay.hotkey_deck_enabled is True
    assert prefs['hotkey_deck_enabled'] is True

    assert prefs['ui_sdr_theme'] == 'system'
    assert prefs['ui_scale_auto'] is True
    assert prefs['resource_grants'] == {'gold': 500}
    assert prefs['unrelated_future_setting'] == ['keep', 'me']
    restored = m.load_switch_preferences(prefs)
    assert restored == {key: prefs[key] for key in m.SWITCH_PREFERENCE_DEFAULTS}


def test_actual_gui_loads_defaults_and_writes_real_preferences(production_hud):
    app, _ui = production_hud
    for key, expected in m.SWITCH_PREFERENCE_DEFAULTS.items():
        assert getattr(app, key).get() is expected

    app.sound_enabled.set(True)
    app.toggle_master_sound()
    app.boss_sound_enabled.set(True)
    app.toggle_boss_sound()
    app.ontop_enabled.set(True)
    app.apply_topmost()
    app.boss_hud_enabled.set(False)
    app.toggle_master_hud()
    app.boss_bar_enabled.set(False)
    app.toggle_boss_bar()
    app.hotkey_deck_enabled.set(False)
    app.toggle_hotkey_deck_ui()

    persisted = app._load_user_preferences()
    assert persisted['sound_enabled'] is True
    assert persisted['boss_sound_enabled'] is True
    assert persisted['ontop_enabled'] is True
    assert persisted['boss_hud_enabled'] is False
    assert persisted['boss_bar_enabled'] is False
    assert persisted['hotkey_deck_enabled'] is False
    assert app.overlay.sound_enabled is True
    assert app.overlay.hud_enabled is False
    assert app.overlay.boss_bar_enabled is False
    assert app.overlay.hotkey_deck_enabled is False

    reloaded = m.load_switch_preferences(persisted)
    assert reloaded['sound_enabled'] is True
    assert reloaded['boss_sound_enabled'] is True
    assert reloaded['boss_hud_enabled'] is False
