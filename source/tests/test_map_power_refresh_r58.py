"""Map off has no map work; clock/NPCs and manual refresh selection survive."""
import copy
import ctypes as C
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import pytest
from hud_motion import MotionClock, DisplayMode, MonitorInfo
from map_power import clear_map_display, suspend_map_backend
from test_split_hud import m, snapshot, overlay, tk_root


def loop_owner(master=False, clock=False):
    status=snapshot();status.pop('navigation')
    game=NS(h_process=1,module_base=2,pid=3,is_gameplay_ready=lambda:True,
        audit_wallet=Mock(),maintain_custom_cheats=Mock(),get_boss_status=Mock(side_effect=lambda **kw:copy.deepcopy(status)),
        get_managers_inst=Mock(return_value=100),read_ptr=Mock(return_value=200),detect_game_context=Mock(return_value={}),
        _navigation=None,_kingdom_information=None)
    return NS(running=True,_memory_workers_active=True,hooker=game,overlay=NS(map_master_enabled=master),
        _hud_options=dict(hud=True,minimap=True,information=True,clock=clock,rate=60,map_mode='real'),
        cheat_states={},applied_monarch_speed=1.,applied_npc_speed=1.,sample_camp_preference=Mock(),
        root=NS(after=Mock()),_workshop_executor=NS(submit=Mock()),_hud_motion_active=True)


def run_loop(owner, iterations=120):
    frames=[]
    def pause(seconds):
        frames.append(owner._latest_hud_status)
        if len(frames)>=iterations:owner.running=False
    with patch.object(m.time,'sleep',side_effect=pause),patch.object(m,'record_runtime_sample'):
        m.TrainerGUI.radar_monitor_loop(owner)
    return frames


def test_map_off_zero_navigation_enemy_exploration_capture_layout_or_readers():
    owner=loop_owner()
    owner._scene_atlas=NS(scope=('old',),reset=Mock())
    old=NS(clear=Mock());owner.hooker._kingdom_information=old
    with patch.object(m,'MapClockSnapshot') as reader,patch.object(m,'MapExploration') as explored, \
         patch.object(m,'WorldSceneAtlas') as atlas,patch.object(m,'KingdomInfoSnapshot') as info:
        frames=run_loop(owner)
    assert len(frames)==120 and all('navigation' not in frame for frame in frames)
    assert not reader.called and not explored.called and not atlas.called and not info.called
    assert not owner.hooker.get_managers_inst.called and not owner.hooker.read_ptr.called
    old.clear.assert_called_once();owner._scene_atlas.reset.assert_called_once_with(None)
    assert owner.hooker._navigation is None and owner.hooker._kingdom_information is None
    assert owner.hooker.get_boss_status.call_count==120  # Original world HUD retained.
    assert all(c.kwargs['scan_structures'] and c.kwargs['scan_citizens'] for c in owner.hooker.get_boss_status.call_args_list)


def test_switching_off_while_entity_scan_is_running_does_not_start_map_work():
    owner=loop_owner(master=True)
    status=snapshot();status.pop('navigation')
    def scan(**kw):
        owner.overlay.map_master_enabled=False
        return copy.deepcopy(status)
    owner.hooker.get_boss_status.side_effect=scan
    with patch.object(m,'MapClockSnapshot') as reader,patch.object(m,'MapExploration') as explored, \
         patch.object(m,'KingdomInfoSnapshot') as information,patch.object(m,'WorldSceneAtlas') as atlas:
        run_loop(owner,1)
    assert not reader.called and not explored.called and not information.called and not atlas.called


def test_clock_uses_separate_reader_and_never_requests_map_or_enemies():
    owner=loop_owner(clock=True);read=Mock(return_value={'clock':{'day':3,'text':'12:00'},'bounds':None})
    with patch.object(m,'MapClockSnapshot',return_value=NS(read=read)) as factory, \
         patch.object(m,'MapExploration') as explored,patch.object(m,'WorldSceneAtlas') as atlas:
        frames=run_loop(owner,20)
    assert factory.call_count==1 and not explored.called and not atlas.called
    assert all(c.args==(100,200,False,True,False) for c in read.call_args_list)
    assert frames[-1]['navigation']['clock']['day']==3 and owner.hooker._navigation is None


@pytest.mark.parametrize('style',('panorama','icons','text','real','atlas','classic_combo'))
def test_map_off_draws_no_map_keeps_world_bars_and_original_clock_and_restores(overlay,style):
    data=snapshot();overlay.minimap_mode=style
    overlay.update_overlay(data,{})
    clear_map_display(overlay);overlay.map_master_enabled=False
    with patch.object(m,'draw_navigation') as draw_map,patch.object(m,'draw_clock',wraps=m.draw_clock) as clock:
        overlay.update_overlay(data,{})
    assert not draw_map.called and clock.call_count==1
    canvases=list(overlay._split_canvases.values())
    assert {uid for canvas in canvases for uid in canvas._npc_covered_uids}=={21,22}
    assert all(not canvas._map_hitboxes and not canvas._map_details for canvas in canvases)
    assert all(canvas._information_panel_bounds is None for canvas in canvases)
    overlay.map_master_enabled=True
    overlay.update_overlay(data,{})
    assert any(canvas._map_hitboxes for canvas in canvases)
    assert {uid for canvas in canvases for uid in canvas._npc_covered_uids}=={21,22}


def test_master_persists_only_its_own_switch_and_preserves_all_map_preferences():
    saved=[];prefs={'minimap_enabled':True,'kingdom_information':True,'minimap_zoom':3.,'minimap_mode':'atlas'}
    app=NS(map_master_enabled=NS(get=lambda:False),overlay=NS(map_master_enabled=False),
        sync_all_hud_options=Mock(),_load_user_preferences=lambda:dict(prefs),_save_user_preferences=saved.append)
    with patch.object(m,'clear_map_display') as clear:
        m.TrainerGUI.toggle_map_master(app)
    assert saved[0]==dict(prefs,map_master_enabled=False) and clear.call_count==1
    assert app._hud_content_due==0 and app._hud_next_static_draw==0


def test_queued_scene_capture_is_cancelled_before_projection_and_pixels():
    from scene_thumbnail import WorldSceneAtlas
    jobs=[];capture=Mock();projection=Mock(return_value=(('scene',),0.,20.))
    atlas=WorldSceneAtlas(capture)
    with patch('scene_thumbnail.threading.Thread',side_effect=lambda **kw:NS(start=lambda:jobs.append(kw['target']))):
        assert atlas.update(('scene',),(-100,100),0.,20.,123,projection)
        atlas.reset(None);jobs[0]()
    assert not capture.called and not projection.called and atlas.image is None and not atlas.busy


def test_capture_cancelled_between_projection_and_capture_never_reads_pixels():
    from scene_thumbnail import WorldSceneAtlas
    capture=Mock();atlas=WorldSceneAtlas(capture)
    def project():
        atlas.reset(None)
        return (('scene',),0.,20.)
    with patch('scene_thumbnail.threading.Thread',side_effect=lambda **kw:NS(start=kw['target'])):
        atlas.update(('scene',),(-100,100),0.,20.,123,project)
    assert not capture.called and atlas.image is None and not atlas.busy


def monitor_clock():
    c=MotionClock.__new__(MotionClock)
    c.refresh=60;c._monitor=None;c._monitor_due=0.;c._window=None
    windows={100:1,200:2};rates={1:165,2:144};monitor=[1]
    def info(handle,ptr):
        C.cast(ptr,C.POINTER(MonitorInfo)).contents.device=str(handle)
        return 1
    def settings(device,flags,ptr):
        C.cast(ptr,C.POINTER(DisplayMode)).contents.frequency=rates[int(device)]
        return 1
    c.user=NS(MonitorFromWindow=Mock(side_effect=lambda hwnd,flags:windows[hwnd]),
        GetMonitorInfoW=Mock(side_effect=info),EnumDisplaySettingsW=Mock(side_effect=settings))
    return c,windows,rates


def test_monitor_uses_game_window_not_trainer_window_and_reads_only_every_two_seconds():
    clock,windows,rates=monitor_clock()
    assert clock.monitor_rate(None,0.)==60 and not clock.user.MonitorFromWindow.called
    assert clock.monitor_rate(100,1.)==165
    for i in range(360):assert clock.monitor_rate(100,1.+i/180.)==165
    assert clock.user.EnumDisplaySettingsW.call_count==1
    windows[100]=2;assert clock.monitor_rate(100,3.01)==144
    rates[2]=120;assert clock.monitor_rate(100,5.02)==120  # Same monitor's setting changed.
    assert clock.monitor_rate(200,5.03)==120  # New game HWND bypasses old deadline.


@pytest.mark.parametrize('hz,expected',[(240,180),(1,60),(0,60),(25,30),(144,144),(165,165)])
def test_automatic_rate_preserves_existing_supported_ceiling(hz,expected):
    clock,_,rates=monitor_clock();rates[1]=hz
    assert clock.monitor_rate(100,1.)==expected


def test_manual_selection_turns_off_auto_and_saves_existing_rate():
    auto=Mock();auto.get.return_value=False;saved=[]
    app=NS(hud_refresh_auto=auto,hud_refresh_rate=NS(get=lambda:90),
        _load_user_preferences=lambda:{},_save_user_preferences=saved.append)
    app.toggle_hud_refresh_auto=lambda:m.TrainerGUI.toggle_hud_refresh_auto(app)
    m.TrainerGUI.set_hud_refresh_rate(app)
    auto.set.assert_called_once_with(False)
    assert saved==[dict(hud_refresh_auto=False,hud_refresh_rate=90)]


def test_auto_changes_selected_content_rate_without_changing_follow_algorithm():
    from test_hud_motion_r40 import render_owner
    app=render_owner(100.)
    app.hud_refresh_auto=NS(get=lambda:True)
    with patch.object(m,'memory_allowed',return_value=True), \
         patch.object(m.time,'monotonic',return_value=100.),patch.object(m,'refresh_projection',side_effect=lambda r,s:s):
        m.TrainerGUI._render_overlay_frame(app)
    assert app._hud_options['rate']==180 and app._hud_options['refresh_auto'] is True
    assert app.overlay.follow_projection.call_count==1 and app.overlay.present.call_count==1
