"""R176: the overview is a fixed map; only actors move and new geography refits it."""
import tkinter as tk

from map_layout import content_view_bounds
from map_clock_hud import draw_navigation


RAW = (-140., 240.)
MARKERS = (
    ('悬崖洞穴', -130., '#F5C86A'), ('王城', 0., '#F5C86A'),
    ('农庄', 60., '#91C58A'), ('箭塔', 150., '#9EBAAC'),
)


def _data(player=-120., cam_x=-100., cam_w=24., structures=()):
    return {
        '_scope': (1, 2), 'bounds': RAW, 'player_x': player,
        'camera_views': ((1, cam_x, cam_w),), 'markers': MARKERS,
        '_targets': tuple((100 + i, name, x, 200 + i) for i, (name, x, _) in enumerate(MARKERS)),
        'structures': structures, 'companions': (), 'hermit_targets': (), 'camp_counts': (),
        'forests': ((-135., 140.),), 'season': 8, 'clock': None,
        'enemies': (), 'enemy_types': (), 'facility_levels': (),
    }


def _draw(canvas, width, height, data):
    canvas.delete('all')
    draw_navigation(canvas, data, width, height, 'Microsoft YaHei UI', True, False,
                    mode='panorama', theme='classic', zoom=1.0, icon_layout='classic',
                    icon_pack='builtin', background=True, show_enemies=False,
                    categories=None, show_levels=True, show_wall_health=True,
                    pan_center=None, detail_popup=None, fog=False, collapsed=False,
                    information=False, management=None, information_background=True,
                    label_background=False, show_zero_level=True, show_trees=True,
                    enemy_types=False)


def _entries(canvas):
    return [(name, x) for card in canvas._landmark_layout for name, x, _ in card['entries']]


def _ruler_centers(canvas):
    centers = []
    for item in canvas.find_all():
        if canvas.type(item) == 'polygon' and canvas.itemcget(item, 'fill').upper() == '#F5DCA7':
            pts = canvas.coords(item)
            centers.append((min(pts[::2]) + max(pts[::2])) / 2)
    return centers


def test_moving_actors_do_not_change_the_static_overview_bounds():
    data = _data()
    baseline = content_view_bounds(RAW, data)
    assert baseline == content_view_bounds(RAW, dict(data, player_x=230.))
    changed = dict(
        data, player_x=235., players=((1, 238.), (2, -139.)),
        companions=(('战马', -139., '#fff'), ('猎犬', 239., '#fff')),
        hermit_targets=((1, '隐士', -139., 9), (2, '隐士', 239., 10)),
        units=((239., 'farmer', 7),), enemies=(( -139., False, 1),),
    )
    assert content_view_bounds(RAW, changed) == baseline
    # A genuinely new fixed structure is map geography and can extend the map.
    added = dict(data, structures=((232., '城墙'),))
    new = content_view_bounds(RAW, added)
    assert new[1] > baseline[1] and new[0] <= baseline[0]


def test_map_geometry_stays_put_while_monarch_marker_tracks_on_it(ui_root):
    for width, height in ((1540, 905), (2560, 1566)):
        canvas = tk.Canvas(ui_root, width=width, height=height, bg='#17272E', highlightthickness=0)
        try:
            data = _data()
            _draw(canvas, width, height, data)
            entries = _entries(canvas)
            assert len(entries) == len(MARKERS)
            art = canvas._navigation_art
            art_key = canvas._navigation_art_key
            layout_key = canvas._landmark_layout_key
            lo, hi = content_view_bounds(RAW, data)
            left, right = 22, width - 22
            for player, cam_x, cam_w in ((0., 200., 30.), (120., -300., 40.), (230., 5., 24.)):
                moved = dict(data, player_x=player, camera_views=((1, cam_x, cam_w),),
                             companions=(('战马', player - 2., '#fff'),))
                _draw(canvas, width, height, moved)
                # The background bitmap and landmark layout were not regenerated.
                assert canvas._navigation_art is art
                assert canvas._navigation_art_key == art_key
                assert canvas._landmark_layout_key == layout_key
                # Every building/site still occupies exactly the same HUD pixel.
                assert _entries(canvas) == entries
                # Only the monarch's polygon moves, on the fixed overview axis.
                expected = left + round((min(hi, max(lo, player)) - lo) / (hi - lo) * (right - left))
                centers = _ruler_centers(canvas)
                assert len(centers) == 2
                assert all(abs(center - expected) <= .5 for center in centers)
        finally:
            canvas.destroy()


def test_new_wall_marker_appears_without_moving_the_existing_map(ui_root):
    canvas = tk.Canvas(ui_root, width=1600, height=930, bg='#17272E', highlightthickness=0)
    try:
        data = _data()
        _draw(canvas, 1600, 930, data)
        before = _entries(canvas)
        old_bounds = content_view_bounds(RAW, data)
        # A wall built inside mapped geography is added at its fixed world x;
        # all already mapped buildings keep their existing pixels.
        inside = dict(data, structures=((100., '城墙'),))
        assert content_view_bounds(RAW, inside) == old_bounds
        _draw(canvas, 1600, 930, inside)
        after = _entries(canvas)
        assert len(after) == len(before) + 1
        assert after[:-1] == before or [e for e in after if e[0] != '城墙'] == before
        walls = [x for name, x in after if name == '城墙']
        assert len(walls) == 1
        lo, hi = old_bounds
        assert walls[0] == 22 + round((100. - lo) / (hi - lo) * (1600 - 44))
        # Building at a previously unmapped edge extends the map so the new
        # wall is visible, rather than being clipped away.
        extended = dict(data, structures=((100., '城墙'), (232., '城墙')))
        assert content_view_bounds(RAW, extended)[1] > old_bounds[1]
        _draw(canvas, 1600, 930, extended)
        after2 = _entries(canvas)
        assert [name for name, _ in after2].count('城墙') == 2
        assert max(x for name, x in after2 if name == '城墙') > 1500
    finally:
        canvas.destroy()
