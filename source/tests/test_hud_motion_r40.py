"""Real retained-canvas scroll, render cadence, late paint and lifecycle checks."""
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import copy
import ctypes
import pytest
from hud_support import RetainedHUDCanvas
from hud_motion import MotionClock, DisplayMode
from test_split_hud import m, snapshot, overlay, tk_root


def test_scroll_moves_world_only_and_rebuild_has_no_accumulated_jump(ui_root):
    c = RetainedHUDCanvas(ui_root)
    def draw():
        c.begin_frame()
        c.world_group(True)
        bar = c.create_rectangle(10, 20, 110, 30, fill='green')
        title = c.create_text(60, 12, text='城墙', tags=('custom',))
        c.world_group(False)
        fixed = c.create_text(200, 200, text='耐力 / 地图 / 时钟')
        c.end_frame()
        return bar, title, fixed
    bar, title, fixed = draw()
    for offset in (-20, -45, 5, 0, -80, 0, 100):
        c.scroll_world(offset)
        assert c.coords(bar) == [10+offset, 20, 110+offset, 30]
        assert c.coords(title) == [60+offset, 12]
        assert c.coords(fixed) == [200, 200]
    assert 'custom' in c.gettags(title)
    assert draw() == (bar, title, fixed)
    assert c.coords(bar) == [10, 20, 110, 30]
    assert c._world_dx == 0
    # Reused pool entries no longer in the world must lose their scroll tag.
    c.begin_frame(); c.create_rectangle(10, 20, 110, 30); c.end_frame()
    assert '__hud_world' not in c.gettags(bar) and not c.scroll_world(50)
    c.destroy()


def test_split_scroll_uses_independent_cameras_and_never_moves_map_or_stamina(overlay):
    data = snapshot()
    overlay.update_overlay(data, {})
    overlay.root.update_idletasks()
    a, b = [overlay._split_canvases[p] for p in (1, 2)]
    bars = [next(iter(c.find_withtag('__hud_world'))) for c in (a, b)]
    origins = [c.coords(item) for c, item in zip((a, b), bars)]
    static = [{i: c.coords(i) for i in c.find_all() if '__hud_world' not in c.gettags(i)} for c in (a, b)]
    moved = copy.deepcopy(data)
    for view, delta in zip(moved['views'], (1., -2.)):
        for key in ('cam_x', 'cam_min_x', 'cam_max_x'):
            view[key] += delta
    assert overlay.follow_projection(moved)
    for c, item, origin, dx, fixed in zip((a, b), bars, origins, (-64, 64), static):
        assert c.coords(item) == [v+(dx if i % 2 == 0 else 0) for i, v in enumerate(origin)]
        assert all(c.coords(i) == coords for i, coords in fixed.items())
    overlay.update_overlay(data, {})
    assert all(c.coords(item) == origin for c, item, origin in zip((a, b), bars, origins))


def test_fractional_camera_full_redraw_and_fast_follow_use_same_projection(overlay):
    data = snapshot()
    data['on_screen_structures'][0]['x'] = .1234567
    data['on_screen_structures'][1]['x'] = 100.7654321
    overlay.update_overlay(data, {})
    previous = [None, None]
    for frame in range(49):
        moved = copy.deepcopy(data)
        for view, direction in zip(moved['views'], (1., -1.)):
            for key in ('cam_x', 'cam_min_x', 'cam_max_x'):
                view[key] += direction * frame * .0037
        if frame % 7 == 0:
            overlay.update_overlay(moved, {})
        else:
            overlay.follow_projection(moved)
        for index, (view, structure) in enumerate(zip(moved['views'], data['on_screen_structures'])):
            c = overlay._split_canvases[view['player']]
            title = next(i for i in c.find_withtag('__hud_world')
                         if c.type(i) == 'text' and c.itemcget(i, 'text') == structure['name'])
            center = c.coords(title)[0]
            expected = 1280 * structure['x'] / view['cam_w']-round(1280*view['cam_min_x']/view['cam_w'])
            assert center == pytest.approx(expected, abs=1e-8)
            if previous[index] is not None:
                assert (center-previous[index]) * (1 if index else -1) >= -1e-8
            previous[index] = center


@pytest.mark.parametrize('kind', ('citizens', 'greeds'))
def test_merged_health_bar_keeps_fractional_center(overlay, kind):
    overlay.update_overlay(snapshot(), {})
    rows = [{'uid': i, 'x': x, 'name': '工匠', 'role': 'worker', 'hp': 1, 'max_hp': 1}
            for i, x in enumerate((.1234567, .2345678))]
    result = getattr(overlay, 'cluster_and_merge_'+kind)(rows, 1280, -9.8765, 20)
    assert len(result) == 1 and result[0]['count'] == 2
    expected = 1280 * ((.1234567+.2345678)/2+9.8765) / 20
    assert result[0]['sx'] == pytest.approx(expected, abs=1e-8)


def test_subpixel_sample_is_valid_without_moving_any_native_items(overlay):
    data = snapshot()
    overlay.update_overlay(data, {})
    for view in data['views']:
        for key in ('cam_x', 'cam_min_x', 'cam_max_x'):
            view[key] += .001
    assert overlay.follow_projection(data) is False
    assert all(c._world_dx == 0 for c in overlay._split_canvases.values())


@pytest.mark.parametrize('change', ('process', 'scene', 'camera', 'width', 'teleport'))
def test_invalid_projection_never_translates_previous_scene_bars(overlay, change):
    data = snapshot(); overlay.update_overlay(data, {})
    bad = copy.deepcopy(data)
    if change == 'process': bad['_projection_process'] = (999, 0, 2)
    if change == 'scene': bad['_projection_scene'] = 2
    if change == 'camera': bad['views'][0]['_camera_native'] = 123
    if change == 'width': bad['views'][0]['cam_w'] = 30
    if change == 'teleport': bad['views'][0]['cam_min_x'] = 1000
    before = [c._world_dx for c in overlay._split_canvases.values()]
    assert overlay.follow_projection(bad) is None
    assert [c._world_dx for c in overlay._split_canvases.values()] == before


def clock_stub():
    c = MotionClock.__new__(MotionClock)
    c.precise = False; c._due = c._rate = None
    c.timer = NS(timeBeginPeriod=Mock(return_value=0), timeEndPeriod=Mock())
    return c


def test_precise_timer_is_balanced_and_not_reacquired_per_frame():
    c = clock_stub()
    for _ in range(50): c.set_active(True)
    assert c.timer.timeBeginPeriod.call_count == 1
    c.close(); c.close()
    assert c.timer.timeEndPeriod.call_count == 1 and not c.precise
    c.set_active(True); c.set_active(False)
    assert c.timer.timeBeginPeriod.call_count == c.timer.timeEndPeriod.call_count == 2


def test_precise_timer_failure_never_creates_an_unbalanced_release():
    c = clock_stub(); c.timer.timeBeginPeriod.return_value = 97
    c.set_active(True); c.close()
    assert not c.precise and not c.timer.timeEndPeriod.called


def test_pacer_has_no_integer_millisecond_drift_or_catchup_burst():
    c = clock_stub(); now = 1.
    for _ in range(165):
        now += c.delay(165, now, now+.0001) / 1000 + .0001
    assert abs(now-2.) < .002
    assert 1 <= c.delay(165, 3., 3.04) <= 7
    assert ctypes.sizeof(DisplayMode) == 220


def render_owner(now):
    clock = NS(set_active=Mock(), monitor_rate=lambda hwnd, t: 180, delay=lambda *a: 5)
    o = NS(hotkey_deck_enabled=False, merge_bars_enabled=True, integrity_ok=True,
        test_mode_end_time=0, workshop_notice_active=lambda: False,
        motion_clock=clock, has_world_bars=lambda: True, update_overlay=Mock(),
        follow_projection=Mock(return_value=True), present=Mock())
    app = NS(running=True, overlay=o, cheat_states={}, applied_monarch_speed=1, applied_npc_speed=1,
        hooker=NS(pid=73), _hud_window_check_due=10000, _hud_perf_due=10000,
        _hud_sampling_visible=True, _hud_window_state=(1, 0, 0, 1280, 900))
    for name in ('boss_hud_enabled', 'boss_bar_enabled', 'boss_radar_enabled', 'greed_bar_enabled',
        'citizen_bar_enabled', 'structure_bar_enabled', 'stats_hud_enabled', 'stamina_bar_enabled',
        'minimap_enabled', 'clock_enabled'):
        setattr(app, name, NS(get=lambda: True))
    app.hud_refresh_rate = NS(get=lambda: 60)
    app.upgrade_cleared_only = NS(get=lambda: True)
    app._latest_hud_status = {'views': [{'cam_x': 0, 'cam_w': 20}]}
    app._hud_surface_state = lambda _: (app._hud_sampling_visible, False)
    app.overlay.suspend_display = Mock()
    return app


def test_fast_follow_does_not_raise_content_rate_or_rescan_the_world():
    now = [100.]; app = render_owner(now)
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', side_effect=lambda: now[0]), \
         patch.object(m, 'refresh_projection', side_effect=lambda r, s: s):
        for i in range(180):
            now[0] = 100+i/180
            app._latest_hud_status['views'][0]['cam_x'] = i
            m.TrainerGUI._render_overlay_frame(app)
    assert app.overlay.follow_projection.call_count == 180
    # R43: translation alone uses the retained scroll, not 60 full relayouts.
    assert app.overlay.update_overlay.call_count == 1
    assert app.overlay.present.call_count == 180


def test_final_camera_sample_and_scroll_happen_after_content_work_before_paint():
    now = [100.]; app = render_owner(now); calls = []
    def read(reader, status):
        calls.append('read')
        return dict(status, revision=len(calls))
    app.overlay.update_overlay.side_effect = lambda *a, **k: calls.append('draw')
    app.overlay.follow_projection.side_effect = lambda status: calls.append('follow') or True
    app.overlay.present.side_effect = lambda: calls.append('present')
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', return_value=100.), patch.object(m, 'refresh_projection', side_effect=read):
        m.TrainerGUI._render_overlay_frame(app)
    assert calls == ['read', 'draw', 'read', 'follow', 'present']


def test_native_pan_across_building_edge_submits_once_then_lays_out_new_edge():
    app = render_owner([100.])
    app.overlay._native_layout_active = True
    app.overlay.viewport_needs_layout = Mock(side_effect=[True, True, False])
    initial = app._latest_hud_status
    edge = {'views': [{'cam_x': 1, 'cam_w': 20}]}
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', return_value=100.), \
         patch.object(m, 'refresh_projection', side_effect=[initial, edge, edge, edge]):
        m.TrainerGUI._render_overlay_frame(app)
        assert app.overlay.update_overlay.call_count == 1
        assert app._hud_next_static_draw == 0.
        m.TrainerGUI._render_overlay_frame(app)
    assert app.overlay.update_overlay.call_count == app.overlay.present.call_count == 2


@pytest.mark.parametrize('native,draws', [(True, 1), (False, 2)])
def test_late_camera_read_loss_keeps_native_frame_or_draws_fixed_canvas(native, draws):
    app = render_owner([100.])
    app.overlay._native_layout_active = native
    initial = app._latest_hud_status
    pending = dict(initial, _projection_pending=True)
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', return_value=100.), \
         patch.object(m, 'refresh_projection', side_effect=[initial, pending]):
        m.TrainerGUI._render_overlay_frame(app)
    assert app.overlay.update_overlay.call_count == draws
    app.overlay.present.assert_called_once_with()
    app.overlay.follow_projection.assert_not_called()


def test_hide_and_close_release_motion_timer(overlay):
    clock = overlay.motion_clock
    with patch.object(clock, 'close') as release:
        overlay.hide(); overlay.close()
    assert release.call_count == 2
