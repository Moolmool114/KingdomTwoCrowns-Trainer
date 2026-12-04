"""Reproduce delayed native locator submission and a fast search confirmation."""
from pathlib import Path
import math
from types import SimpleNamespace as NS

from advisor_ui import AdvisorUI
from hud_compositor import MAP_LOCATOR, MAP_LOCATOR_LOCK, InputTile, NativePresenter, Scene, View, load_native
from map_focus_hud import RIPPLE_SECONDS, _pixels
from test_window_input_r126 import pump


def test_expired_effect_does_not_stall_the_first_native_frame(ui_root):
    path = Path(__file__).resolve().parents[1] / 'hud_compositor.dll'
    presenter = NativePresenter(load_native(path), None, None, diagnostic=True)
    try:
        scene = Scene(1, 1, -6500, -6500, 640, 420, 60, 1, 0.)
        scene.views[0] = View(0, 0, 0, 0, 640, 420, -120., 240., .5)
        wave_w, wave_h, wave = _pixels(16, 14, False, False)
        mark_w, mark_h, mark = _pixels(16, 14, False, True)
        presenter.invalidate(1)
        presenter.publish(scene, [
            InputTile(11, 0, 120, 250, wave_w, wave_h, MAP_LOCATOR, 0., 0.,
                      math.nextafter(RIPPLE_SECONDS, 0.), wave),
            InputTile(12, 0, 120, 250, mark_w, mark_h, MAP_LOCATOR_LOCK, 0., 0., 0., mark),
            InputTile(13, 0, 4, 4, 8, 8, 0, 0., 0., 0., b'\xff' * 256),
        ])
        assert pump(ui_root, lambda: presenter.state().revision == 1, timeout=2.)
        state = presenter.state()
        assert state.visible and state.result == 0
        assert state.bytes == len(mark) + 256
    finally:
        presenter.close()


def test_enter_consumes_the_newest_query_before_locating():
    order = []
    owner = NS(root=NS(after_cancel=lambda job: order.append(('cancel', job))),
               _advisor_search_due='pending', _latest_hud_status={'navigation': 'current'},
               _advisor_update_search=lambda status: order.append(('update', status['navigation'])),
               _advisor_focus=lambda: (order.append(('focus', 'current')) or True),
               _advisor_close_search=lambda: order.append(('close',)))
    AdvisorUI._advisor_activate_result(owner)
    assert order == [('cancel', 'pending'), ('update', 'current'), ('focus', 'current'), ('close',)]
    assert owner._advisor_search_due is None
