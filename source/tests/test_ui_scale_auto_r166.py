"""R166 local usability: optional UI type scale that follows the main window width."""
from types import SimpleNamespace

import pytest

from crownwatch_ui.ui_scale import AUTO_LABEL, UIScale, auto_scale_for_width


class FakeWindow:
    def __init__(self, width=1040):
        self.width = width
        self.jobs = {}
        self.sequence = 0
        self.bound = []

    def bind(self, event, callback, add=None):
        self.bound.append(event)

    def after(self, delay, callback):
        self.sequence += 1
        self.jobs[self.sequence] = callback
        return self.sequence

    def after_cancel(self, job):
        self.jobs.pop(job, None)

    def winfo_width(self):
        return self.width

    def winfo_exists(self):
        return True

    def winfo_children(self):
        return []

    def flush(self):
        while self.jobs:
            key = next(iter(self.jobs))
            self.jobs.pop(key)()


class Owner:
    def __init__(self, preferences):
        self.preferences = dict(preferences)
        self.saves = 0

    def _load_user_preferences(self):
        return dict(self.preferences)

    def _save_user_preferences(self, preferences):
        self.preferences = dict(preferences)
        self.saves += 1


def make_scale(width=1040, value=125, auto=True):
    owner = Owner({'ui_scale': value, 'ui_scale_auto': auto})
    window = FakeWindow(width)
    ui = SimpleNamespace(window=window, art=SimpleNamespace(bitmaps={}),
                         motion=SimpleNamespace(settle=lambda: None), owner=owner)
    return UIScale(ui, value, auto), ui, window, owner


@pytest.mark.parametrize(('width', 'expected'), [
    (400, 80), (719, 80), (720, 90), (799, 90), (800, 100), (899, 100),
    (900, 110), (999, 110), (1000, 125), (1199, 125), (1200, 150),
    (1399, 150), (1400, 175), (1639, 175), (1640, 200), (2560, 200),
])
def test_auto_scale_steps_with_window_width(width, expected):
    assert auto_scale_for_width(width) == expected
    assert auto_scale_for_width('bad') == 100


def test_auto_fit_changes_magnification_without_overwriting_the_manual_base():
    scale, ui, window, owner = make_scale(1040, 125, True)
    applied = []
    scale.apply = lambda *args, **kwargs: applied.append(scale.value)

    scale.auto_fit(width=1200)
    assert scale.value == 150 and applied == [150]
    assert ui.window._software_text_scale_factor == 1.5
    assert ui.window._software_scale_factor == 1.25
    assert owner.preferences == {'ui_scale': 125, 'ui_scale_auto': True}
    assert owner.saves == 0

    scale.auto_fit(width=1040)
    assert scale.value == 125 and applied == [150, 125]
    scale.auto_fit(width=1040)
    assert applied == [150, 125]


@pytest.mark.parametrize('value', ['100%', '175%', '80%'])
def test_choosing_a_percentage_is_an_explicit_manual_override(value):
    scale, ui, window, owner = make_scale(1040, 125, True)
    scale.apply = lambda *args, **kwargs: None
    scale.set(value)
    expected = int(value.rstrip('%'))
    assert scale.value == expected and scale.auto is False
    assert owner.preferences['ui_scale'] == expected
    assert owner.preferences['ui_scale_auto'] is False
    scale.auto_fit(width=2560)
    assert scale.value == expected


def test_choosing_auto_reapplies_the_width_scale_and_persists_the_mode(monkeypatch):
    scale, ui, window, owner = make_scale(1200, 150, False)
    scale.apply = lambda *args, **kwargs: None
    window.width = 1400
    scale.set(AUTO_LABEL)
    assert scale.auto is True and scale.value == 175
    assert owner.preferences['ui_scale'] == 150
    assert owner.preferences['ui_scale_auto'] is True
    assert ui.window._software_text_scale_factor == 1.75


def test_configure_schedules_one_deferred_scale_after_the_border_drag(monkeypatch):
    monkeypatch.setattr('crownwatch_ui.resize_native.pointer_down', lambda: False)
    scale, ui, window, owner = make_scale(1040, 125, True)
    applied = []
    scale.apply = lambda *args, **kwargs: applied.append(scale.value)
    window.jobs.clear()
    window.width = 1400
    scale._auto_configured(SimpleNamespace(widget=window, width=1400))
    assert len(window.jobs) == 1 and applied == []
    window.flush()
    assert scale.value == 175 and applied == [175]


def test_auto_mode_waits_while_the_mouse_button_is_held(monkeypatch):
    flags = [True]
    monkeypatch.setattr('crownwatch_ui.resize_native.pointer_down', lambda: flags[0])
    scale, ui, window, owner = make_scale(1040, 125, True)
    scale.apply = lambda *args, **kwargs: None
    window.jobs.clear()
    window.width = 1640
    scale._auto_configured(SimpleNamespace(widget=window, width=1640))
    job = window.jobs.pop(next(iter(window.jobs)))
    job()
    assert scale.value == 125 and window.jobs
    flags[0] = False
    window.flush()
    assert scale.value == 200


def test_auto_fit_is_inert_when_the_mode_is_off():
    scale, ui, window, owner = make_scale(1040, 125, False)
    applied = []
    scale.apply = lambda *args, **kwargs: applied.append(scale.value)
    scale.auto_fit(width=2560)
    assert scale.value == 125 and applied == []


def test_auto_fit_waits_until_the_main_ui_has_finished_building():
    scale, ui, window, owner = make_scale(1040, 125, True)
    applied = []
    scale.apply = lambda *args, **kwargs: applied.append(scale.value)
    ui.ready = False
    scale.auto_fit(width=1600)
    assert scale.value == 125 and applied == []
    ui.ready = True
    scale.auto_fit(width=1600)
    assert scale.value == 175 and applied == [175]
