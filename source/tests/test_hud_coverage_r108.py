"""Exercise visibility changes through the real HUD scheduler and Tk canvas."""
from contextlib import contextmanager
from unittest.mock import patch

import pytest

from hud_viewports import refresh_projection
from test_building_cards_r96 import nearby_buildings
from test_hud_motion_r40 import render_owner
from test_split_hud import canvas_texts, m, overlay, snapshot, tk_root, view


@contextmanager
def renderer(overlay, data):
    now = [100.]
    app = render_owner(now)
    app.overlay = overlay
    app.hooker = overlay.hooker
    app._latest_hud_status = data
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', side_effect=lambda: now[0]), \
         patch.object(m.time, 'perf_counter', side_effect=lambda: now[0]):
        yield app, now


def position(source, index, x):
    views = list(source['views'])
    width = views[index]['cam_w']
    views[index] = dict(views[index], cam_x=x, cam_min_x=x-width/2, cam_max_x=x+width/2)
    return dict(source, views=tuple(views))


@pytest.mark.parametrize('direction', (-1, 1))
def test_pan_reveals_same_snapshot_citizens_greed_and_durability(overlay, direction):
    data = snapshot()
    data['views'] = data['views'][:1]
    data['_hud_snapshot_revision'] = 1
    data['on_screen_citizens'] = [dict(data['on_screen_citizens'][0], x=direction*10.8)]
    data['on_screen_greeds'] = [dict(uid=73, x=direction*11., name='边缘魔物', hp=2, max_hp=4)]
    data['on_screen_structures'] = [dict(data['on_screen_structures'][0], x=direction*11.2)]
    with renderer(overlay, data) as (app, now):
        projected = [data]
        with patch.object(m, 'refresh_projection', side_effect=lambda reader, status: projected[0]), \
             patch.object(overlay, 'update_overlay', wraps=overlay.update_overlay) as paint:
            m.TrainerGUI._render_overlay_frame(app)
            assert overlay.canvas._world_count == 0
            now[0] += .05
            projected[0] = position(data, 0, direction*.15)
            m.TrainerGUI._render_overlay_frame(app)
            assert paint.call_count == 1
            now[0] += .05
            projected[0] = position(data, 0, direction*1.6)
            m.TrainerGUI._render_overlay_frame(app)
            labels = canvas_texts(overlay.canvas)
            assert paint.call_count == 2 and app._latest_hud_status is data
            assert set(overlay.canvas._npc_covered_uids) == {21}
            assert any('边缘魔物' in label for label in labels)
            assert '王国大本营' in labels and any('岛屿导览' in label for label in labels)


def test_second_player_reveals_npc_already_sampled_for_first_player(overlay):
    data = snapshot()
    data['views'][1] = view(2, -21.8)
    data['on_screen_citizens'] = [dict(data['on_screen_citizens'][0], x=-9.8)]
    overlay.update_overlay(data, {})
    p1, p2 = (overlay._split_canvases[index] for index in (1, 2))
    assert set(p1._npc_covered_uids) == {21} and not p2._npc_covered_uids
    projected = position(data, 1, -19.7)
    assert overlay.viewport_needs_layout(projected)
    overlay.update_overlay(projected, {})
    assert set(p1._npc_covered_uids) == set(p2._npc_covered_uids) == {21}


def test_boss_switches_between_side_radar_and_world_meter_without_a_new_snapshot(overlay):
    data = snapshot()
    data['views'] = data['views'][:1]
    data['bosses_right'] = [dict(uid=1001, x=10.5, name='边缘首领', hp=4, max_hp=6)]
    overlay.update_overlay(data, {})
    assert not any('边缘首领' in label for label in world_texts(overlay.canvas))
    projected = position(data, 0, 1.2)
    assert overlay.viewport_needs_layout(projected)
    overlay.update_overlay(projected, {})
    assert '[边缘首领]' in world_texts(overlay.canvas)
    assert overlay.viewport_needs_layout(data)


def world_texts(canvas):
    return [canvas.itemcget(item, 'text') for item in canvas.find_withtag('__hud_world')
            if canvas.type(item) == 'text' and canvas.itemcget(item, 'state') != 'hidden']


def test_construction_moves_between_side_list_and_world(overlay):
    data = snapshot()
    data['views'] = data['views'][:1]
    work = dict(uid=401, x=10.7, name='边缘工地', percent=41, assigned=1)
    data['advisor'] = {'construction': (work,), 'construction_list': (work,)}
    overlay.update_overlay(data, {})
    assert not overlay.canvas._construction_visible_uids
    assert any('边缘工地' in label for label in canvas_texts(overlay.canvas))
    projected = position(data, 0, 1.1)
    assert overlay.viewport_needs_layout(projected)
    overlay.update_overlay(projected, {})
    assert overlay.canvas._construction_visible_uids == {401}
    assert any('边缘工地 · 施工 41%' == label for label in world_texts(overlay.canvas))
    assert overlay.viewport_needs_layout(data)
    overlay.update_overlay(data, {})
    assert not overlay.canvas._construction_visible_uids
    assert any('边缘工地' in label for label in canvas_texts(overlay.canvas))


@pytest.mark.parametrize('key', ('upgrade_cues', 'hermit_cues'))
def test_building_hints_alone_can_open_the_overlay(overlay, key):
    _, _, upgrade, hermit, _ = nearby_buildings()
    data = {'views': (view(1, 0),), key: ((upgrade if key == 'upgrade_cues' else hermit),)}
    overlay.update_overlay(data, {})
    assert overlay.is_visible
    assert overlay.canvas.find_withtag('building_card')


def test_native_payment_slots_alone_can_open_the_overlay(overlay):
    slots = ((0,-.4,2.,-.0875,2.3125),(1,0.,2.,.3125,2.3125),
             (2,-.4,2.4,-.0875,2.7125),(3,0.,2.4,.3125,2.7125))
    data = {'views': (view(1, 0),), 'payment_cues': (
        dict(player=1, price=4, paid=1, available=1, missing=2, currency=0, slots=slots, vertical=(2.,15.)),)}
    overlay.update_overlay(data, {})
    assert overlay.is_visible
    assert len(overlay.canvas.find_withtag('payment_missing_slot')) == 2


def test_same_scene_projection_gap_keeps_map_clock_boss_and_stamina_then_restores_world(overlay):
    data = snapshot()
    data['views'] = (dict(data['views'][0], _camera=100, _camera_native=101),)
    data['_projection_process'] = overlay.hooker.pid, 2, 0
    data['_projection_scene'] = 3
    data['_hud_snapshot_revision'] = 1
    data['bosses_right'] = [dict(uid=73, x=30, name='固定首领面板', hp=20, max_hp=50)]
    reader = overlay.hooker
    reader.module_base = 2
    reader._scene_generation = 3
    native = [101]
    reader.read_ptr = lambda address: native[0] if address == 116 else 0
    reader.get_transform_x = lambda address: 0.
    with renderer(overlay, data) as (app, now):
        m.TrainerGUI._render_overlay_frame(app)
        assert overlay.canvas._world_count and overlay.canvas._map_hitboxes
        native[0] = 102
        now[0] += .005
        m.TrainerGUI._render_overlay_frame(app)
        labels = canvas_texts(overlay.canvas)
        assert overlay.is_visible and overlay.canvas._world_count == 0
        assert overlay.canvas._map_hitboxes
        assert any('岛屿导览' in label for label in labels)
        assert any('固定首领面板' in label for label in labels)
        assert any('[*]' in label for label in labels)
        assert any('春' in label for label in labels)
        native[0] = 101
        now[0] += .005
        m.TrainerGUI._render_overlay_frame(app)
        assert overlay.canvas._world_count and set(overlay.canvas._npc_covered_uids) == {21}
        reader._scene_generation = 4
        now[0] += .005
        m.TrainerGUI._render_overlay_frame(app)
        assert not overlay.is_visible


def test_scene_change_mid_read_rejects_even_fixed_content(overlay):
    data = snapshot()
    data['views'] = (dict(data['views'][0], _camera=100, _camera_native=101),)
    reader = overlay.hooker
    reader.module_base = 2
    reader._scene_generation = 3
    reader.read_ptr = lambda address: 101
    data['_projection_process'] = reader.pid, reader.module_base, 0
    data['_projection_scene'] = 3
    def replace(address):
        reader._scene_generation = 4
        return 0.
    reader.get_transform_x = replace
    assert refresh_projection(reader, data) is None


def test_camera_replaced_after_layout_presents_fixed_layers_only(overlay):
    data = snapshot()
    data['views'] = data['views'][:1]
    pending = dict(data, _projection_pending=True)
    with renderer(overlay, data) as (app, now):
        with patch.object(m, 'refresh_projection', side_effect=(data, pending)), \
             patch.object(overlay, 'present', wraps=overlay.present) as present:
            m.TrainerGUI._render_overlay_frame(app)
            assert present.call_count == 1
            assert overlay.is_visible and not overlay.canvas._world_count
            assert overlay.canvas._map_hitboxes
