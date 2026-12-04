"""Repaints never rewind physical bars; camera-only updates stay cheap."""
from unittest.mock import patch
import tkinter as tk
from hud_support import RetainedHUDCanvas
from test_hud_motion_r40 import render_owner
from test_split_hud import m


def test_begin_content_frame_does_not_move_any_presented_world_item_backwards(ui_root):
    c=RetainedHUDCanvas(ui_root)
    try:
        c.begin_frame();c.world_group(True)
        item=c.create_rectangle(100,80,170,88,fill='green');c.world_group(False)
        fixed=c.create_text(600,400,text='地图 / 耐力');c.end_frame()
        c.scroll_world(-18.5);actual=c.coords(item)
        with patch.object(tk.Canvas,'move',wraps=tk.Canvas.move) as move:
            c.begin_frame()
            assert not move.called and c.coords(item)==actual
        c.world_group(True);same=c.create_rectangle(81.5,80,151.5,88,fill='green')
        c.world_group(False);c.create_text(600,400,text='地图 / 耐力');c.end_frame()
        assert same==item and c.coords(item)==actual and c.coords(fixed)==[600,400]
    finally:c.destroy()


def test_camera_teleport_rebuilds_immediately_even_with_unchanged_health_and_future_deadline():
    now=[10.];app=render_owner(now)
    with patch.object(m,'memory_allowed',return_value=True),patch.object(m.time,'monotonic',side_effect=lambda:now[0]), \
         patch.object(m.time,'perf_counter',side_effect=lambda:now[0]), \
         patch.object(m,'refresh_projection',side_effect=lambda r,s:s):
        m.TrainerGUI._render_overlay_frame(app);before=app.overlay.update_overlay.call_count
        app._hud_content_due=1000;now[0]=10.001;app._latest_hud_status['views'][0]['cam_x']=100
        m.TrainerGUI._render_overlay_frame(app)
        assert app.overlay.update_overlay.call_count==before+1


def test_fast_follow_exhausting_an_origin_rebases_instead_of_leaving_bars_behind():
    now=[10.];app=render_owner(now)
    with patch.object(m,'memory_allowed',return_value=True),patch.object(m.time,'monotonic',side_effect=lambda:now[0]), \
         patch.object(m.time,'perf_counter',side_effect=lambda:now[0]), \
         patch.object(m,'refresh_projection',side_effect=lambda r,s:s):
        m.TrainerGUI._render_overlay_frame(app);before=app.overlay.update_overlay.call_count
        now[0]=10.001;app._hud_content_due=1000;app._latest_hud_status['views'][0]['cam_x']=1
        app.overlay.follow_projection.side_effect=[None,True]
        m.TrainerGUI._render_overlay_frame(app)
        assert app.overlay.update_overlay.call_count==before+1


def test_subpixel_no_op_does_not_rebase_world_bars():
    now = [10.]
    app = render_owner(now)
    app.overlay.follow_projection.return_value = False
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', side_effect=lambda: now[0]), \
         patch.object(m.time, 'perf_counter', side_effect=lambda: now[0]), \
         patch.object(m, 'refresh_projection', side_effect=lambda reader, status: status):
        for frame in range(90):
            now[0] = 10 + frame / 180
            app._latest_hud_status['views'][0]['cam_x'] = frame / 1000
            m.TrainerGUI._render_overlay_frame(app)
    assert app.overlay.update_overlay.call_count == app.overlay.present.call_count == 1
    assert app.overlay.follow_projection.call_count == 90


def test_real_scene_map_keeps_camera_viewport_refresh_at_content_limit():
    now=[100.];app=render_owner(now);app.overlay.minimap_mode='real'
    app._latest_hud_status['navigation']={'bounds':(-100,100),'player_x':0}
    with patch.object(m,'memory_allowed',return_value=True),patch.object(m.time,'monotonic',side_effect=lambda:now[0]), \
         patch.object(m.time,'perf_counter',side_effect=lambda:now[0]), \
         patch.object(m,'refresh_projection',side_effect=lambda r,s:s):
        for i in range(180):
            now[0]=100+i/180;app._latest_hud_status['views'][0]['cam_x']=i*.01
            m.TrainerGUI._render_overlay_frame(app)
    assert 59<=app.overlay.update_overlay.call_count<=60
    assert app.overlay.follow_projection.call_count==180


def test_heavy_layout_cedes_time_to_camera_follow_and_keeps_controls_immediate():
    now = [100.]
    app = render_owner(now)
    app.hud_refresh_rate.get = lambda: 180
    app.overlay.update_overlay.side_effect = lambda *a, **k: now.__setitem__(0, now[0] + .014)
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', side_effect=lambda: now[0]), \
         patch.object(m.time, 'perf_counter', side_effect=lambda: now[0]), \
         patch.object(m, 'refresh_projection', side_effect=lambda reader, status: status):
        for frame in range(180):
            now[0] = 100 + frame / 180
            app._latest_hud_status = {'views': [{'cam_x': frame * .03, 'cam_w': 20}],
                                      'on_screen_structures': [{'x': 5, 'hp': 300 - frame}]}
            m.TrainerGUI._render_overlay_frame(app)
        content_draws = app.overlay.update_overlay.call_count
        assert 20 <= content_draws <= 25
        assert app.overlay.follow_projection.call_count == 180
        assert app._diagnostic_last_render[1:3] == (180, 24)
        app._hud_content_due = 1000.
        app.overlay.hotkey_deck_enabled = True
        m.TrainerGUI._render_overlay_frame(app)
        assert app.overlay.update_overlay.call_count == content_draws + 1


def test_same_world_snapshot_is_signed_once_while_camera_changes():
    now = [100.]
    app = render_owner(now)
    app._latest_hud_status['_hud_snapshot_revision'] = 1
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', side_effect=lambda: now[0]), \
         patch.object(m.time, 'perf_counter', side_effect=lambda: now[0]), \
         patch.object(m, 'visual_signature', wraps=m.visual_signature) as sign, \
         patch.object(m, 'refresh_projection', side_effect=lambda reader, status: status):
        for frame in range(90):
            now[0] = 100 + frame / 180
            app._latest_hud_status['views'][0]['cam_x'] = frame / 30
            m.TrainerGUI._render_overlay_frame(app)
        assert sign.call_count == 1
        app._latest_hud_status = {'views': [{'cam_x': 3, 'cam_w': 20}], 'stats': {'bank': 10},
                                  '_hud_snapshot_revision': 2}
        now[0] += .05
        m.TrainerGUI._render_overlay_frame(app)
        assert sign.call_count == 2
    assert app.overlay.update_overlay.call_count == 2


def test_content_frame_invalidated_during_layout_is_not_presented():
    now = [100.]
    app = render_owner(now)
    app.overlay.hide = lambda: None
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', return_value=now[0]), \
         patch.object(m, 'refresh_projection', side_effect=[app._latest_hud_status, None]):
        m.TrainerGUI._render_overlay_frame(app)
    assert app.overlay.update_overlay.call_count == 1
    assert not app.overlay.present.called
    assert app._hud_last_signature is None and app._hud_next_static_draw == 0
