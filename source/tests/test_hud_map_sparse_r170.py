"""Map raster regions stay equivalent while signatures avoid repeated scans."""
from types import SimpleNamespace
from unittest.mock import Mock
import random

from hud_compositor import FrameTiles, _intersects, _sparse_regions


def reference_regions(members, left, top, right, bottom):
    if right-left <= 512 and bottom-top <= 96:
        return ((left, top, right, bottom),)
    bins = {}
    for row in members:
        a, b, c, d = (max(row[3][0], left), max(row[3][1], top),
                      min(row[3][2], right), min(row[3][3], bottom))
        if a >= c or b >= d:
            continue
        for iy in range(b//128, (d-1)//128+1):
            for ix in range(a//512, (c-1)//512+1):
                box = (max(a, ix*512), max(b, iy*128),
                       min(c, (ix+1)*512), min(d, (iy+1)*128))
                prior = bins.get((ix, iy))
                bins[ix, iy] = ((min(prior[0], box[0]), min(prior[1], box[1]),
                                  max(prior[2], box[2]), max(prior[3], box[3]))
                                 if prior else box)
    return tuple(bins.values())


def test_sparse_regions_match_reference_through_clipping_and_bin_updates():
    layouts = [
        [(-700, -130, 1800, 900), (-60, 20, 80, 70), (1024, 128, 1536, 256)],
        [(0, 0, 1, 1), (511, 127, 513, 129), (512, 128, 515, 130)],
        [(800, 700, 820, 720), (0, 0, 10, 10), (100, 100, 1600, 1000)],
        [(-200, 400, -100, 500), (400, -50, 500, 0), (600, 200, 700, 220)],
        [(0, 0, 0, 0), (513, 129, 513, 300), (600, 200, 800, 500)],
    ]
    for boxes in layouts:
        members = [(i, 'normal', 'map', box) for i, box in enumerate(boxes)]
        for bounds in ((-100, -80, 1900, 950), (0, 0, 1000, 800), (50, 60, 80, 70)):
            assert _sparse_regions(members, *bounds) == reference_regions(members, *bounds)


class MapCanvas:
    _pool = {}
    _item_keys = {}
    _kingdom_footer_fragment = {'key': 'v1'}
    _enemy_composition_painter = None

    def winfo_id(self):
        return 41

    def update_idletasks(self):
        pass

    class Tk:
        @staticmethod
        def call(*args):
            raise AssertionError('A committed cache hit must not touch Tcl items')

    tk = Tk()


def raster(regions):
    return {region: SimpleNamespace(raw=b'\0' * ((region[2]-region[0])*(region[3]-region[1])*4))
            for region in regions}


def test_map_cache_reuses_unchanged_regions_and_rebuilds_only_affected_ones():
    width, height = 1000, 512
    canvas = MapCanvas()
    rows = [
        (101, 'normal', 'map', (-20, 120, 30, 310), 1),
        (102, 'normal', 'map', (480, 20, 560, 170), 1),
        (103, 'normal', 'map', (780, 300, 950, 470), 1),
        (104, 'normal', 'map', (0, 0, 0, 0), 1),
    ]
    left, top = max(0, min(r[3][0] for r in rows)), max(0, min(r[3][1] for r in rows))
    right, bottom = min(width, max(r[3][2] for r in rows)), min(height, max(r[3][3] for r in rows))
    regions = reference_regions(rows, left, top, right, bottom)
    assert len(regions) > 1
    cache = {}
    first = FrameTiles(object())
    first._capture = Mock(side_effect=lambda hwnd, targets: raster(targets))
    first.canvas(0, canvas, width, height, layer='map', map_cache=cache, description=(rows, None))
    first._capture.assert_called_once_with(canvas.winfo_id(), regions)
    for region in regions:
        expected = tuple((row[0], row[1], row[3], 'v1')
                         for row in rows if _intersects(row[3], region))
        assert cache[region][0] == expected

    second = FrameTiles(object())
    second._capture = Mock(return_value={})
    second.canvas(0, canvas, width, height, layer='map', map_cache=cache, description=(rows, None))
    second._capture.assert_called_once_with(canvas.winfo_id(), ())
    assert [tile is original for tile, original in zip(
        second.tiles, first.tiles, strict=True)] and len(second.tiles) == len(regions)

    changed = list(rows)
    changed[1] = (rows[1][0], 'disabled', rows[1][2], rows[1][3], 1)
    invalid = tuple(region for region in regions if _intersects(changed[1][3], region))
    third = FrameTiles(object())
    third._capture = Mock(side_effect=lambda hwnd, targets: raster(targets))
    third.canvas(0, canvas, width, height, layer='map', map_cache=cache, description=(changed, None))
    assert invalid
    third._capture.assert_called_once_with(canvas.winfo_id(), invalid)
    assert set(cache) == set(regions)
    for region in regions:
        expected = tuple((row[0], row[1], row[3], 'v1')
                         for row in changed if _intersects(row[3], region))
        assert cache[region][0] == expected


def test_single_small_region_ignores_items_completely_outside_the_viewport():
    canvas = MapCanvas()
    rows = [
        (201, 'normal', 'map', (-50, -5, -10, 10), 1),
        (202, 'normal', 'map', (10, 10, 80, 50), 1),
    ]
    cache = {}
    tiles = FrameTiles(object())
    tiles._capture = Mock(side_effect=lambda hwnd, targets: raster(targets))
    tiles.canvas(0, canvas, 100, 100, layer='map', map_cache=cache, description=(rows, None))
    region, = cache
    assert cache[region][0] == ((202, 'normal', rows[1][3], 'v1'),)
    assert len(tiles.tiles) == 1


def test_cached_map_signatures_match_per_region_intersection_for_many_bins():
    rng = random.Random(170)
    rows = []
    for item in range(1, 49):
        x, y = rng.randrange(0, 1000), rng.randrange(0, 300)
        rows.append((item, 'normal', 'map',
                     (x, y, x + rng.randrange(1, 220), y + rng.randrange(1, 110)), 1))
    # Exercise edges, completely hidden members and rectangles spanning bins.
    rows += [
        (101, 'normal', 'map', (-80, -40, 200, 130), 1),
        (102, 'normal', 'map', (900, 240, 1200, 400), 1),
        (103, 'normal', 'map', (-120, -100, -20, -10), 1),
        (104, 'normal', 'map', (900, 200, 990, 220), 1),
    ]
    canvas = MapCanvas()
    cache = {}
    tiles = FrameTiles(object())
    tiles._capture = Mock(side_effect=lambda hwnd, targets: raster(targets))
    tiles.canvas(0, canvas, 1000, 300, layer='map', map_cache=cache, description=(rows, None))
    assert len(cache) > 1
    for region, (signature, _image) in cache.items():
        expected = tuple((row[0], row[1], row[3], 'v1')
                         for row in rows if _intersects(row[3], region))
        assert signature == expected
    assert len(tiles.tiles) == len(cache)
