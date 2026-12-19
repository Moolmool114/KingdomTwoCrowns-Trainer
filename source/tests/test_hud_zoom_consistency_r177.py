"""R177: every zoom multiplies the same static overview and starts following the player."""
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import SimpleNamespace
import time
import tkinter as tk

from map_layout import ZOOM_LEVELS, content_view_bounds, map_view
from map_clock_hud import draw_navigation
from map_interaction import MapPan


RAW = (-240., 212.)
MARKERS = (
    ('悬崖洞穴', -176., '#F5C86A'), ('农庄', -60., '#91C58A'),
    ('王城', -8., '#F5C86A'), ('箭塔', 18., '#9EBAAC'),
    ('工坊', 95., '#D9C18A'), ('传送台', 211., '#D6B879'),
)


def _data(player=0.):
    return {
        '_scope': (1, 2), 'bounds': RAW, 'player_x': player,
        'markers': MARKERS,
        '_targets': tuple((100 + i, name, x, 200 + i) for i, (name, x, _) in enumerate(MARKERS)),
        'structures': (), 'companions': (), 'hermit_targets': (), 'camp_counts': (),
        'forests': ((-170., 200.),), 'season': 8, 'clock': None,
        'enemies': (), 'enemy_types': (), 'facility_levels': (),
    }


def _draw(canvas, data, width, height, zoom):
    canvas.delete('all')
    draw_navigation(canvas, data, width, height, 'Microsoft YaHei UI', True, False,
                    mode='icons', theme='classic', zoom=zoom, icon_layout='ground',
                    icon_pack='builtin', background=True, show_enemies=False,
                    categories=None, show_levels=True, show_wall_health=True,
                    pan_center=None, detail_popup=None, fog=False, collapsed=False,
                    information=False, management=None, information_background=True,
                    label_background=False, show_zero_level=True, show_trees=True,
                    enemy_types=False)


def _ruler_centers(canvas):
    centers = []
    for item in canvas.find_all():
        if canvas.type(item) == 'polygon' and canvas.itemcget(item, 'fill').upper() == '#F5DCA7':
            pts = canvas.coords(item)
            centers.append((min(pts[::2]) + max(pts[::2])) / 2)
    return centers


def test_all_zoom_levels_are_true_multiples_of_the_same_static_bounds(ui_root):
    width, height, left, right = 1650, 1051, 22, 1628
    plot = right - left
    data = _data()
    lo, hi = content_view_bounds(RAW, data)
    assert (lo, hi) != RAW        # a real fitted overview, not the raw coastline
    canvas = tk.Canvas(ui_root, width=width, height=height, bg='#17272E', highlightthickness=0)
    try:
        for zoom in ZOOM_LEVELS:
            _draw(canvas, data, width, height, zoom)
            _x0, _y0, _x1, _y1, got_left, got_right, view_lo, view_hi, got_zoom, scope = canvas._map_gesture_area
            assert got_left == left and got_right == right and got_zoom == zoom and scope == data['_scope']
            expected = map_view((lo, hi), data['player_x'], zoom, plot)
            assert abs(view_lo - expected[0]) < 1e-9 and abs(view_hi - expected[1]) < 1e-9
            assert abs((view_hi - view_lo) - (hi - lo) / zoom) < 1e-9
            # 1.0,1.25,1.5,2,3,4,6,8 all use the same base bounds.  The
            # R176 bug used raw bounds at every zoom>1 (226/113 world vs
            # the displayed 196/98), producing irregular jumps between levels.
            expected_px = round(left + (data['player_x'] - view_lo) / (view_hi - view_lo) * plot)
            centers = _ruler_centers(canvas)
            assert len(centers) == 2
            assert all(center == expected_px for center in centers)
            if zoom > 1:
                assert abs(expected_px - width / 2) <= 1   # follows the monarch at the centre
        # At 1x the same static projection still keeps every building visible.
        _draw(canvas, data, width, height, 1.0)
        names = {name for card in canvas._landmark_layout for name, _, _ in card['entries']}
        assert names == {name for name, _, _ in MARKERS}
    finally:
        canvas.destroy()


def test_zoom_change_clears_stale_drag_center_at_every_level():
    module = SourceFileLoader('zoom_reset_r177_main', str(Path(__file__).resolve().parents[1] / 'KingdomTrainer.pyw')).load_module()
    gui = module.TrainerGUI
    pan = MapPan()
    variable = SimpleNamespace(value=2.0)
    variable.get = lambda: variable.value
    variable.set = lambda value: setattr(variable, 'value', value)
    fake = SimpleNamespace(
        minimap_zoom=variable, minimap_zoom_text=SimpleNamespace(set=lambda text: None),
        overlay=SimpleNamespace(map_pan=pan, map_popup={'stale': True}),
        toggle_navigation_hud=lambda: None,
    )
    # Simulate a drag/search focus at 2x, then zoom to 4x.  R176 kept this
    # center because it only cleared pan when moving to 1x; the fixed overview
    # was then drawn around an unrelated world X.  Every transition must follow.
    pan.scope = (1, 2); pan.center = 123.0; pan.until = time.monotonic() + 1000.
    gui.change_minimap_zoom(fake, 1)       # 2x -> 3x
    assert variable.value == 3.0 and pan.center is None and pan.until == 0
    pan.scope = (1, 2); pan.center = -77.0; pan.until = time.monotonic() + 1000.
    gui.change_minimap_zoom(fake, 1)       # 3x -> 4x
    assert variable.value == 4.0 and pan.center is None and pan.until == 0
    pan.scope = (1, 2); pan.center = 88.0; pan.until = time.monotonic() + 1000.
    gui.change_minimap_zoom(fake, -1)      # 4x -> 3x
    assert variable.value == 3.0 and pan.center is None and pan.until == 0
    pan.scope = (1, 2); pan.center = 42.0; pan.until = time.monotonic() + 1000.
    gui.change_minimap_zoom(fake, 0)       # full overview / 1x
    assert variable.value == 1.0 and pan.center is None and pan.until == 0


def test_pan_focus_and_drag_share_the_displayed_overview_bounds():
    data = _data()
    lo, hi = content_view_bounds(RAW, data)
    pan = MapPan()
    assert pan.focus(data, 4.0, 190.0, now=0.0)
    span = (hi - lo) / 4.0
    assert pan.center == min(hi - span / 2, max(lo + span / 2, 190.0))
    assert pan.center < 190.0        # clamped by fitted bounds, not raw [-240,212]
    pan2 = MapPan()
    assert pan2.drag(data, data['_scope'], 4.0, -170.0)
    assert pan2.center == min(hi - span / 2, max(lo + span / 2, -170.0))
    assert pan2.center > -170.0
    pan3 = MapPan()
    assert pan3.move(data, 4.0, +1, now=0.0)
    # With no manual focus the arrow key starts from the player, not raw mid.
    expected = min(hi - span / 2, max(lo + span / 2, data['player_x'] + span * .35))
    assert pan3.center == expected
