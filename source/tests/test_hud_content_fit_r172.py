"""R172: the 1x panorama frames the currently mapped island, not empty coast."""
from map_layout import content_view_bounds, map_view


def live_extent_data():
    # Values read from the live Steam 2.5.5 navigation snapshot; the same
    # bounds/content produced the reported right-hand blank band.
    return {
        'bounds': (-216.0, 237.0),
        'player_x': 110.6,
        'markers': [('灯塔', -215.25), ('悬崖洞穴', 170.9375)],
        'forests': [(-203.89578247070312, -176.6615753173828),
                    (78.2164535522461, 157.52259826660156)],
    }


def test_mapped_content_fills_the_1x_panorama_width():
    data = live_extent_data()
    lo, hi = content_view_bounds(data['bounds'], data)
    assert lo == -216.0
    assert 170.9375 < hi < 176.0
    assert hi - lo < 400.0
    left, right = 22, 2538
    screen = lambda x: round(left + (x - lo) / (hi - lo) * (right - left))
    assert screen(-215.25) < 40
    assert right - screen(170.9375) <= 32
    assert screen(data['player_x']) == 2125
    # The view is still one uniform linear world projection; no marker is
    # stretched separately from the terrain or from the live ruler.
    assert map_view((lo, hi), data['player_x'], 1, right - left) == (lo, hi)
    assert screen(110.6) - screen(-215.25) > 0


def test_sparse_or_missing_content_keeps_the_real_level_bounds():
    bounds = (-216.0, 237.0)
    assert content_view_bounds(bounds, {'bounds': bounds}) == bounds
    assert content_view_bounds(bounds, {'player_x': 0.0, 'markers': [('王城', 1.0)]}) == bounds
    assert content_view_bounds(bounds, {'markers': [('箭塔地基', -1.0), ('王城', 1.0)]}) == bounds


def test_unmapped_right_coast_is_the_only_trimmed_region():
    data = {'bounds': (-216.0, 237.0), 'markers': [('灯塔', -215.25), ('王城', 0.0)],
            'forests': [(-200.0, 170.9375)], 'structures': [(169.5, '城墙')],
            'companions': [('伙伴', 162.0, '#fff')],
            'hermit_targets': [('弩炮隐士', 160.0, 166.0, 123)]}
    lo, hi = content_view_bounds(data['bounds'], data)
    assert hi > 170.9375 and hi < 175.0
    assert lo <= -200.0
