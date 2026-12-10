"""Real Canvas motion at increasingly dense NPC populations on the test desktop."""
import gc
import json
import os
from pathlib import Path
import time

import psutil
import pytest

from test_hud_coverage_r108 import position
from test_split_hud import overlay, snapshot, tk_root, view


ROLES = ('archer', 'worker', 'knight', 'ninja', 'farmer', 'citizen', 'beggar', 'merchant')
NAMES = ('弓箭手', '工匠', '骑士', '忍者', '农夫', '平民', '流民', '商人')


def pressure_snapshot(players, members):
    data = snapshot()
    data['views'] = tuple(view(player, (player-1)*200, width=64.) for player in range(1, players+1))
    civilians, greeds, structures = [], [], []
    expected = {}
    anchors = {}
    for camera in data['views']:
        player, center = camera['player'], camera['cam_x']
        expected[player] = set()
        for column in range(16):
            x = center - 29.5 + column * 3.9
            greeds.append(dict(uid=10000+len(greeds), x=x+.3, hp=5, max_hp=10, name='魔物'))
            for role, name in zip(ROLES, NAMES):
                for member in range(members):
                    uid = 100+len(civilians)
                    expected[player].add(uid)
                    civilians.append(dict(uid=uid, role=role, name=name, x=x+member*.003, hp=1, max_hp=1, coins=0))
        label = f'压力城墙 P{player}'
        anchors[player] = (label, center+1.1875)
        structures.append(dict(uid=20000+player, x=center+1.1875, name=label, hp=500, max_hp=600, type='wall'))
    data.update(on_screen_citizens=civilians, on_screen_greeds=greeds, on_screen_structures=structures)
    return data, expected, anchors


def text_anchor(canvas, label):
    return next(item for item in canvas.find_withtag('__hud_world') if canvas.type(item) == 'text'
                and canvas.itemcget(item, 'state') != 'hidden' and canvas.itemcget(item, 'text') == label)


def geometry(canvas):
    return {item: canvas.coords(item) for item in canvas.find_withtag('__hud_world')
            if canvas.itemcget(item, 'state') != 'hidden'}


def percentile(values, pct):
    return sorted(values)[min(len(values)-1, int(len(values)*pct))]


def measure(overlay, players, members, merge):
    data, expected, anchors = pressure_snapshot(players, members)
    overlay.merge_bars_enabled = merge
    overlay.hooker.get_game_window_rect = lambda: (999, 100, 100, 2560, 1351)
    overlay.update_overlay(data, {})
    overlay.present()
    process = psutil.Process()
    initial_memory = None
    follow_ms, layout_ms = [], []
    max_error = 0.
    canvas_counts = []
    reference = {}
    for index in range(81):
        movement = index*.004 + max(0, index-12)*.02
        projected = data
        for camera in data['views']:
            player = camera['player']
            projected = position(projected, player-1, camera['cam_x'] + movement*(1 if player == 1 else -1))
        rebuild = index % 8 == 0
        started = time.perf_counter()
        if rebuild:
            overlay.update_overlay(projected, {})
        else:
            assert overlay.follow_projection(projected) is not None
        overlay.present()
        elapsed = (time.perf_counter() - started)*1000
        if index >= 9:
            (layout_ms if rebuild else follow_ms).append(elapsed)
        counts = []
        for camera in projected['views']:
            player = camera['player']
            canvas = overlay._split_canvases[player] if players == 2 else overlay.canvas
            label, world_x = anchors[player]
            target_x = 2560*world_x/camera['cam_w'] - round(2560*camera['cam_min_x']/camera['cam_w'])
            error = abs(canvas.coords(text_anchor(canvas, label))[0] - target_x)
            max_error = max(max_error, error)
            if rebuild:
                missing = expected[player] - set(canvas._npc_covered_uids)
                assert not missing, (players, members, player, len(missing))
                counts.append((canvas._world_count, len(canvas.find_all())))
            if index % 8 in (0, 1, 7):
                pixels = round(2560*camera['cam_min_x']/camera['cam_w'])
                current = geometry(canvas)
                initial_pixels, original = reference.setdefault(player, (pixels, current))
                assert current.keys() == original.keys()
                for item, coords in current.items():
                    wanted = original[item]
                    for i, value in enumerate(coords):
                        aligned = wanted[i] + (initial_pixels - pixels if i % 2 == 0 else 0)
                        max_error = max(max_error, abs(value - aligned))
        if index == 8:
            gc.collect()
            initial_memory = process.memory_info().private
        if index >= 8 and rebuild:
            canvas_counts.append(counts)
    assert max_error < .001
    assert all(counts == canvas_counts[0] for counts in canvas_counts), canvas_counts
    private_growth = process.memory_info().private - initial_memory
    assert private_growth < 8*1024*1024
    counts = canvas_counts[0]
    canvases = overlay._split_canvases.values() if players == 2 else (overlay.canvas,)
    labels = sum(1 for canvas in canvases for item in canvas.find_withtag('__hud_world')
                 if canvas.type(item) == 'text' and canvas.itemcget(item, 'state') != 'hidden'
                 and canvas.itemcget(item, 'text').startswith(tuple('['+name for name in NAMES)))
    return {'views': players, 'merged': merge, 'npc_inputs': sum(map(len, expected.values())),
            'visible_npc_bars': labels,
            'retained_world_primitives': sum(count[0] for count in counts),
            'max_projection_error_px': round(max_error, 8), 'follow_p95_ms': round(percentile(follow_ms, .95), 3),
            'layout_p95_ms': round(percentile(layout_ms, .95), 3), 'private_growth_bytes': private_growth}


def test_dense_health_bars_keep_their_coverage_and_alignment_while_panning(overlay):
    results = [measure(overlay, 1, 1, False), measure(overlay, 1, 6, True), measure(overlay, 2, 16, True)]
    assert [row['npc_inputs'] for row in results] == [128, 768, 4096]
    assert results[-1]['retained_world_primitives'] >= 1200
    report = os.environ.get('CROWNWATCH_HUD_PRESSURE_METRICS')
    if report:
        Path(report).write_text(json.dumps(results, indent=2), encoding='utf-8')
