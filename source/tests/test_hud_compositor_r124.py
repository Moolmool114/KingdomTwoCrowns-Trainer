"""Exact Tk artwork export and independent DirectComposition tests."""
import ctypes as C
import math
from pathlib import Path
import time
import tkinter as tk
import pytest
from types import SimpleNamespace

from PIL import Image

from hud_compositor import (PIXEL_LIMIT, CardCollector, FrameTiles, InputTile, NativePresenter, Scene, View,
                            EMPTY_INPUT, HudComposition, _canvas_hits, calibration, load_native)
from hud_support import RetainedHUDCanvas


ART = Path(__file__).resolve().parents[1]


def test_brief_camera_read_gap_keeps_only_the_current_native_presenter(monkeypatch):
    now = [20.]
    monkeypatch.setattr('hud_compositor.perf_counter', lambda: now[0])
    process, scene = (5, 10000, 1), 2
    rect = (9, 0, 0, 1040, 790)
    views = ((100, 200, (0, 0, 1, 1)),)
    game = SimpleNamespace(h_process=400, pid=5, module_base=10000, _process_generation=1, _scene_generation=scene)
    status = dict(_projection_pending=True, _projection_process=process, _projection_scene=scene,
                  views=({'_camera':100, '_camera_native':200, 'rect':views[0][2]},))
    composition = HudComposition.__new__(HudComposition)
    composition.presenter = object()
    composition.scope = ((rect[0], game.pid, process), scene, rect, 60, 'display', views)
    composition._reset_first_frame()
    assert not composition.retain_during_camera_gap(game, status, rect)
    composition.first_presented = True
    assert composition.retain_during_camera_gap(game, status, rect)
    now[0] += .2
    assert composition.retain_during_camera_gap(game, status, rect)
    assert not composition.retain_during_camera_gap(game, status, (9, 5, 0, 1040, 790))
    assert not composition.retain_during_camera_gap(game, dict(status, views=()), rect)
    game._scene_generation += 1
    assert not composition.retain_during_camera_gap(game, status, rect)
    game._scene_generation = scene
    now[0] += .05
    assert not composition.retain_during_camera_gap(game, status, rect)


def corpus(parent):
    root = tk.Toplevel(parent)
    root.overrideredirect(True)
    root.attributes('-alpha',0.)
    root.geometry('320x240-5000-5000')
    canvas = RetainedHUDCanvas(root,bg='#010101',highlightthickness=0)
    canvas.pack(fill='both',expand=True)
    root.update()
    return root, canvas


def pixel(tile, x, y):
    data = C.string_at(C.cast(C.byref(tile, type(tile).pixels.offset),C.POINTER(C.c_void_p))[0],
                       tile.w*tile.h*4)
    start = 4*((y-tile.y)*tile.w+x-tile.x)
    return tuple(data[start:start+4])


def test_raster_keeps_keying_order_alpha_and_extended_art(ui_root):
    native = load_native(ART/'hud_compositor.dll')
    root, canvas = corpus(ui_root)
    try:
        canvas._native_card_render = True
        canvas.configure_card_composition(True)
        assert isinstance(canvas._card_composition,CardCollector)
        canvas.begin_frame()
        canvas._world_origin = 1,0.,20.,320
        canvas.create_rectangle(16,24,51,51,fill='#aa3322',outline='')
        canvas.world_group(True)
        canvas.create_rectangle(-16,100,22,127,fill='#23ea29',outline='')
        canvas.create_rectangle(307,110,339,133,fill='#ffa823',outline='')
        with canvas.keep_world_box_in_view((22,78,40,98),320):
            canvas.native_card_anchor(8.)
            canvas._card_composition.show(12,'test',Image.new('RGBA',(18,20),(100,50,20,128)),
                                          (22,78),canvas._world_box_tag)
        canvas.world_group(False)
        canvas.create_rectangle(280,176,313,197,fill='#aaccee',outline='')
        canvas.end_frame()
        root.update_idletasks()
        original = tuple((i,canvas.itemcget(i,'state')) for i in canvas.find_all())
        capture = FrameTiles(native)
        capture.canvas(0,canvas,320,240)
        assert tuple((i,canvas.itemcget(i,'state')) for i in canvas.find_all()) == original
        assert canvas.canvasx(0)==0
        assert [tile.moving for tile in capture.tiles]==[0,1,1,0,2]
        assert pixel(capture.tiles[0],20,28)==(34,51,170,255)
        assert pixel(capture.tiles[0],capture.tiles[0].x,capture.tiles[0].y)==(0,0,0,0)
        assert pixel(capture.tiles[1],-8,112)==(41,234,35,255)
        assert pixel(capture.tiles[2],329,122)==(35,168,255,255)
        assert pixel(capture.tiles[3],286,184)==(238,204,170,255)
        assert pixel(capture.tiles[4],25,80)==(10,25,50,128)
        assert capture.tiles[4].world_anchor==8.
    finally:
        root.destroy()


def test_raster_only_repaints_groups_that_overlap(ui_root,monkeypatch):
    from unittest.mock import Mock

    native = load_native(ART/'hud_compositor.dll')
    root, canvas = corpus(ui_root)
    try:
        canvas.begin_frame()
        fixed = canvas.create_rectangle(30,40,70,70,fill='#aa3322',outline='')
        canvas.world_group(True)
        world = canvas.create_rectangle(60,50,100,90,fill='#23ea29',outline='')
        canvas.world_group(False)
        remote_label = canvas.create_rectangle(140,190,196,216,fill='#aaccee',outline='')
        canvas.world_group(True)
        remote_world = canvas.create_rectangle(275,190,304,217,fill='#ff8625',outline='')
        canvas.world_group(False)
        canvas.end_frame()
        root.update_idletasks()
        flush = Mock(wraps=canvas.update_idletasks)
        monkeypatch.setattr(canvas,'update_idletasks',flush)
        capture = FrameTiles(native)
        capture.canvas(0,canvas,320,240)
        assert flush.call_count == 2
        assert [tile.moving for tile in capture.tiles] == [0,1,0,1]
        assert pixel(capture.tiles[0],64,57) == (34,51,170,255)
        assert pixel(capture.tiles[1],64,57) == (41,234,35,255)
        assert pixel(capture.tiles[2],155,200) == (238,204,170,255)
        assert pixel(capture.tiles[3],283,200) == (37,134,255,255)
        assert all(canvas.itemcget(item,'state') == 'normal'
                   for item in (fixed,world,remote_label,remote_world))
    finally:
        root.destroy()


def test_offscreen_raster_groups_vertical_pieces_without_changing_pixels(ui_root,monkeypatch):
    from unittest.mock import Mock

    native = load_native(ART/'hud_compositor.dll')
    root,canvas = corpus(ui_root)
    try:
        canvas.begin_frame()
        canvas.world_group(True)
        cases = ((-23,16,'#aa3322'), (-43,146,'#23ea29'),
                 (311,16,'#aaccee'), (325,146,'#ff8625'))
        for x,y,color in cases:
            canvas.create_rectangle(x,y,x+18,y+36,fill=color,outline='')
        canvas.world_group(False)
        canvas.end_frame()
        root.update_idletasks()
        flush=Mock(wraps=canvas.update_idletasks)
        monkeypatch.setattr(canvas,'update_idletasks',flush)
        tiles=FrameTiles(native)
        tiles.canvas(0,canvas,320,240)
        assert flush.call_count==2 and canvas.canvasx(0)==0
        for x,y,color in cases:
            px,py=x+4,y+4
            tile,=tuple(t for t in tiles.tiles if t.x<=px<t.x+t.w and t.y<=py<t.y+t.h)
            rgb=bytes.fromhex(color[1:])
            assert tile.moving==1 and pixel(tile,px,py)==(*reversed(rgb),255)
    finally:
        root.destroy()


def test_in_window_groups_with_the_same_mask_share_one_tk_paint(ui_root,monkeypatch):
    from unittest.mock import Mock

    native = load_native(ART/'hud_compositor.dll')
    root,canvas = corpus(ui_root)
    try:
        canvas.begin_frame()
        canvas._world_origin = 1,0.,20.,320
        canvas.create_rectangle(20,34,230,82,fill='#aa3322',outline='')
        canvas.world_group(True)
        canvas.create_rectangle(38,42,68,69,fill='#23ea29',outline='')
        with canvas.keep_world_box_in_view((155,39,208,70),320):
            canvas.native_card_anchor(8.)
            canvas.create_rectangle(155,42,204,69,fill='#ffa823',outline='')
        canvas.world_group(False)
        canvas.end_frame()
        root.update_idletasks()
        flush = Mock(wraps=canvas.update_idletasks)
        monkeypatch.setattr(canvas,'update_idletasks',flush)
        capture = FrameTiles(native)
        capture.canvas(0,canvas,320,240)
        fixed,world,ridge = capture.tiles
        assert flush.call_count == 2
        assert [tile.moving for tile in capture.tiles] == [0,1,2]
        assert pixel(fixed,44,57) == pixel(fixed,160,57) == (34,51,170,255)
        assert pixel(world,44,57) == (41,234,35,255)
        assert pixel(ridge,160,57) == (35,168,255,255)
        assert ridge.world_anchor == 8.
        assert all(canvas.itemcget(item,'state')=='normal' for item in canvas.find_all())
        assert canvas.canvasx(0) == 0
    finally:
        root.destroy()


def test_native_worker_commits_while_layout_owner_is_busy():
    native = load_native(ART/'hud_compositor.dll')
    presenter = NativePresenter(native,None,None,diagnostic=True)
    try:
        views = (View*2)(View(0,0,0,0,320,240,0.,20.,.5))
        frame = Scene(1,41,-6000,-6000,320,240,180,1,0.,views)
        tiles = FrameTiles(native)
        tiles.image(0,160,100,16,16,b'\x00\x80\xff\xff'*256,1,None,math.nan)
        presenter.invalidate(1)
        presenter.publish(frame,tiles.tiles)
        deadline = time.perf_counter()+2
        while presenter.state().revision!=41 and time.perf_counter()<deadline:
            time.sleep(.006)
        assert presenter.state().revision==41, hex(presenter.state().result&0xffffffff)
        initial = presenter.state().commits
        end = time.perf_counter()+.65
        while time.perf_counter()<end:
            sum(range(18000))
        assert presenter.state().commits-initial > 10
        assert len(presenter.take_trace())>10
        presenter.invalidate(2)
        end=time.perf_counter()+.8
        while presenter.state().visible and time.perf_counter()<end:
            time.sleep(.006)
        assert not presenter.state().visible
    finally:
        presenter.close()


def test_split_capture_batches_tk_flush_without_sharing_two_viewports(ui_root,monkeypatch):
    from unittest.mock import Mock

    native = load_native(ART/'hud_compositor.dll')
    root, first = corpus(ui_root)
    child = tk.Toplevel(root)
    child.overrideredirect(True)
    child.attributes('-alpha',0.)
    child.geometry('320x240-5500-5000')
    second = RetainedHUDCanvas(child,bg='#010101',highlightthickness=0)
    second.pack(fill='both',expand=True)
    try:
        for canvas,colors in ((first,('#aa3322','#23ea29')),(second,('#aaccee','#ff8625'))):
            canvas.begin_frame()
            canvas.create_rectangle(30,40,70,70,fill=colors[0],outline='')
            canvas.world_group(True)
            canvas.create_rectangle(60,50,100,90,fill=colors[1],outline='')
            canvas.world_group(False)
            canvas.end_frame()
        root.update()
        flush=Mock(wraps=first.update_idletasks)
        monkeypatch.setattr(first,'update_idletasks',flush)
        capture=FrameTiles(native)
        capture.split_canvases([(0,first,320,240,None,None),(1,second,320,240,None,None)])
        assert flush.call_count==2
        assert {(tile.view,tile.moving):pixel(tile,64,57) for tile in capture.tiles} == {
            (0,0):(34,51,170,255), (0,1):(41,234,35,255),
            (1,0):(238,204,170,255), (1,1):(37,134,255,255),
        }
    finally:
        root.destroy()


def test_only_matching_bounded_local_timing_profile_is_used(tmp_path):
    file = tmp_path/'calibration.json'
    file.write_text('{"profiles":{"same":0.005,"too_big":0.025,"invalid":"NaN"}}',encoding='utf-8')
    assert calibration(file,'same',180)==.005
    assert calibration(file,'other',180)==0.
    assert calibration(file,'too_big',180)==0.
    assert calibration(file,'invalid',180)==0.


def test_native_hit_regions_follow_presented_revision():
    from map_interaction import GroupLabel,map_input
    from campaign_hud import battle_hit
    first=['gate', '城墙', 3, 4]
    canvas=SimpleNamespace(_map_hitboxes=[(0,0,20,20,first,'island')],
                           _map_details=[(0,0,20,20,GroupLabel('地点组合',(first,),5),'island')],
                           _campaign_battle_hit=dict(bounds=(30,30,100,100),token='night'),
                           _campaign_battle_pages=[dict(bounds=(50,50,60,70),section='soldiers')])
    shown=SimpleNamespace(canvas=_canvas_hits(canvas),_split_canvases={})
    assert map_input(shown.canvas,5,5)[1][0].payload['anchor']==5
    assert battle_hit(shown,52,52)['action']=='page'
    canvas._map_hitboxes.clear()
    canvas._campaign_battle_pages.clear()
    assert map_input(shown.canvas,5,5)[0]==(first,'island')
    assert battle_hit(shown,52,52)['action']=='page'
    status=SimpleNamespace(result=0,visible=1,revision=4)
    compositor=HudComposition.__new__(HudComposition)
    compositor.presenter=SimpleNamespace(state=lambda:status)
    compositor.hit_frames={4:shown,5:EMPTY_INPUT}
    compositor.active_hit=(0,EMPTY_INPUT)
    assert compositor.shown_inputs() is shown
    status.revision=6
    assert compositor.shown_inputs() is EMPTY_INPUT
    status.revision=4
    status.visible=0
    assert compositor.shown_inputs() is EMPTY_INPUT


def test_native_export_preserves_dense_original_pixels(ui_root):
    from test_hud_pressure_r108 import pressure_snapshot
    from test_split_hud import m
    from hud_viewports import viewport_status
    native=load_native(ART/'hud_compositor.dll')
    overlay=m.BossOverlay(ui_root,SimpleNamespace(pid=0,h_process=1))
    try:
        w,h=2560,1351
        overlay.ensure_window()
        overlay.top.attributes('-alpha',0.)
        overlay.top.attributes('-transparentcolor','')
        overlay.top.geometry(f'{w}x{h}-5000-5000')
        overlay.top.deiconify()
        ui_root.update()
        status,_,_=pressure_snapshot(1,6)
        viewport=viewport_status(status,status['views'][0],
                    track_world={'on_screen_greeds','on_screen_citizens','on_screen_structures','bosses'})
        overlay._draw_hud_frame(viewport,w,h,{},1.,1.,False)
        ui_root.update_idletasks()
        capture=FrameTiles(native)
        whole=capture._capture(overlay.canvas.winfo_id(),((0,0,w,h),))[(0,0,w,h)]
        capture.canvas(0,overlay.canvas,w,h)
        expected=Image.frombytes('RGBA',(w,h),whole.raw,'raw','BGRA')
        actual=Image.new('RGBA',(w,h))
        for tile in capture.tiles:
            pixels=C.cast(C.byref(tile, type(tile).pixels.offset),C.POINTER(C.c_void_p))[0]
            image=Image.frombytes('RGBA',(tile.w,tile.h),C.string_at(pixels,tile.w*tile.h*4),'raw','BGRA')
            actual.alpha_composite(image,(tile.x,tile.y))
        assert expected.getbbox() and actual.tobytes()==expected.tobytes()
        assert overlay.canvas._world_count>=700
    finally:
        overlay.close()


def test_identical_native_map_frame_reuses_revision_but_preserves_clicks_and_locator(monkeypatch):
    from unittest.mock import Mock

    compositor=HudComposition.__new__(HudComposition)
    compositor.scene=Scene()
    compositor.scene.epoch=8
    compositor.presenter=SimpleNamespace(publish_map=Mock())
    compositor.map_revision=0
    compositor.map_signature=None
    compositor.map_frames={}
    compositor.map_rasters={}
    canvas=SimpleNamespace(_map_hitboxes=((4,5,20,24,'raft'),))
    overlay=SimpleNamespace(canvas=canvas,map_popup=None)
    frames=FrameTiles(None)
    frames.image(0,4,5,1,1,b'\x00\x20\x40\xff',4,(100.,0.),float('nan'))
    monkeypatch.setattr(HudComposition,'_tiles',lambda *args,**kwargs: frames.tiles)

    compositor.publish_map(overlay)
    compositor.publish_map(overlay)
    assert compositor.presenter.publish_map.call_count==compositor.map_revision==1
    # Repeated clicks may reuse the same pixels with a new locator start.
    frames.tiles[0].clamp_low=101.
    compositor.publish_map(overlay)
    canvas._map_hitboxes=((4,5,20,24,'tower'),)
    compositor.publish_map(overlay)
    assert compositor.map_revision==3
    assert compositor.map_frames[3][0]._map_hitboxes==canvas._map_hitboxes
    compositor.scene.epoch+=1
    compositor.publish_map(overlay)
    compositor.publish_map(overlay,False)
    assert compositor.presenter.publish_map.call_count==compositor.map_revision==5
    assert compositor.map_frames[5] is None
@pytest.mark.parametrize('diagnostic', [False, True])
def test_actor_pose_uses_native_commit_between_content_frames(ui_root, diagnostic):
    from ctypes import wintypes as W

    from test_hud_default_r125 import fake_camera
    from test_single_screen_r127 import hwnd, pump

    game = tk.Toplevel(ui_root)
    game.geometry('1024x664+74+60')
    game.deiconify()
    # The presenter deliberately pauses while another process owns the
    # foreground. This actor-pose assertion needs this owned game window to be
    # active, just like the other real-window native presenter tests. Tk's
    # focus_force is not sufficient when tests run from a background runner
    # that owns no foreground window: Windows then refuses the foreground
    # request and the presenter correctly keeps the frame withheld.
    game.lift()
    game.focus_force()
    ui_root.update()
    handle = hwnd(game)
    origin, bounds = W.POINT(), W.RECT()
    user = C.windll.user32
    kernel = C.windll.kernel32
    kernel.GetCurrentProcess.restype = W.HANDLE
    kernel.GetCurrentProcessId.restype = W.DWORD
    kernel.GetCurrentThreadId.restype = W.DWORD
    user.GetForegroundWindow.restype = W.HWND
    user.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
    user.GetWindowThreadProcessId.restype = W.DWORD
    for name, args, result in (
            ('AttachThreadInput', [W.DWORD, W.DWORD, W.BOOL], W.BOOL),
            ('BringWindowToTop', [W.HWND], W.BOOL),
            ('SetForegroundWindow', [W.HWND], W.BOOL),
            ('SetFocus', [W.HWND], W.HWND),
            ('ShowWindow', [W.HWND, C.c_int], W.BOOL)):
        function = getattr(user, name)
        function.argtypes, function.restype = args, result
    handle_w = W.HWND(handle)
    foreground = user.GetForegroundWindow()
    foreground_pid = W.DWORD()
    foreground_thread = user.GetWindowThreadProcessId(foreground, C.byref(foreground_pid))
    if foreground_pid.value != kernel.GetCurrentProcessId():
        current_thread = kernel.GetCurrentThreadId()
        attached = user.AttachThreadInput(current_thread, foreground_thread, True)
        try:
            user.ShowWindow(handle_w, 5)
            user.BringWindowToTop(handle_w)
            user.SetForegroundWindow(handle_w)
            user.SetFocus(handle_w)
        finally:
            if attached:
                user.AttachThreadInput(current_thread, foreground_thread, False)
        ui_root.update()
    assert user.GetClientRect(handle_w,C.byref(bounds)) and user.ClientToScreen(handle_w,C.byref(origin))
    base, view_position, camera, camera_native = fake_camera()
    actor_blocks, actor_position, actor, actor_native = fake_camera()
    # The fixture's ordinary camera GO has no active flag. Make a separate
    # managed/native fixture for an active, independently moving entity.
    actor_go = C.create_string_buffer(0x60)
    C.memmove(actor_go, actor_blocks[2], C.sizeof(actor_blocks[2]))
    C.c_void_p.from_buffer(actor_blocks[0],0x20).value=C.addressof(actor_go)
    actor_go[0x47]=b'\x01'
    lib = load_native(ART/'hud_compositor.dll')
    presenter = NativePresenter(lib,handle,kernel.GetCurrentProcess(),diagnostic=diagnostic)
    try:
        frame = Scene(1,1,origin.x,origin.y,bounds.right,bounds.bottom,165,1,0)
        frame.views[0] = View(camera,camera_native,0,0,frame.w,frame.h,-10.,20.,.5)
        pixels=b'\xff\x80\x50\xff'*400
        tile=InputTile(301,0,frame.w//2,frame.h//2,20,20,1,0.,0.,math.nan,pixels,actor,actor_native,0.)
        presenter.invalidate(1)
        presenter.publish(frame,(tile,))
        assert pump(ui_root,lambda:presenter.state().revision==1)
        first = presenter.state().commits
        actor_position[0]=.5
        assert pump(ui_root,lambda:presenter.state().commits>first)
        assert presenter.state().revision==1
        moved=presenter.state().commits
        actor_go[0x47]=b'\0'
        assert pump(ui_root,lambda:presenter.state().commits>moved)
        assert presenter.state().revision==1
        assert view_position[0]==0 and base
        # A second content upload keeps the same visual tree. Invalidation
        # clears that tree, so the next upload must work after a rebuild too.
        for epoch, revision in ((1, 2), (2, 3), (2, 4)):
            if epoch != frame.epoch:
                presenter.invalidate(epoch)
            frame.epoch, frame.revision = epoch, revision
            presenter.publish(frame, (tile,))
            assert pump(ui_root, lambda: presenter.state().revision == revision)
            assert presenter.state().visible
    finally:
        presenter.close()
        game.destroy()


def test_native_actor_raster_tracks_separate_bar_and_keeps_overlap_in_base_layer(ui_root):
    native=load_native(ART/'hud_compositor.dll')
    root,canvas=corpus(ui_root)
    try:
        canvas.begin_frame()
        canvas._native_card_render=True
        canvas.create_rectangle(20,20,90,50,fill='#335577',outline='')
        canvas.world_group(True)
        with canvas.world_actor({'_actor_pose':(100000,200000,6.)}):
            canvas.create_rectangle(120,120,170,140,fill='#50c060',outline='')
        with canvas.world_actor({'_actor_pose':(300000,400000,8.)}):
            canvas.create_rectangle(50,35,95,57,fill='#d09040',outline='')
        canvas.world_group(False)
        canvas.end_frame()
        root.update_idletasks()
        tile=FrameTiles(native)
        tile.canvas(0,canvas,320,240)
        assert [(t.actor,t.actor_native,t.actor_x) for t in tile.tiles if t.actor]==[(100000,200000,6.)]
        assert any(t.moving==1 and not t.actor for t in tile.tiles)
    finally:
        root.destroy()


def test_sparse_capture_keeps_pixels_and_uses_one_native_call(ui_root, monkeypatch):
    tiles = FrameTiles(load_native(ART/'hud_compositor.dll'))
    root, canvas = corpus(ui_root)
    try:
        root.geometry('320x900-5000-5000')
        regions = [(x, y, x+32, y+18) for x,y in
                   [(240,800), (15,5), (32,8), (72,150), (204,320), (98,580)]]
        canvas.begin_frame()
        for x,y,r,b in regions:
            canvas.create_rectangle(x+1,y+1,r-2,b-2,fill='#aa3322',outline='')
        canvas.end_frame()
        root.update()
        batch = tiles._capture_batch
        hwnd = canvas.winfo_id()
        reference = batch(hwnd, regions)
        calls = []
        def record(window, group):
            calls.append(group)
            return batch(window, group)
        monkeypatch.setattr(tiles, '_capture_batch', record)
        result = tiles._capture(hwnd, regions)
        assert len(calls) == 1
        assert result.keys() == reference.keys()
        assert all(result[r].raw == reference[r].raw for r in regions)
        assert any(result[regions[0]].raw)
        calls.clear()
        tiles._capture(hwnd, regions[1:3])
        assert len(calls) == 1
        calls.clear()
        tiles.bytes = PIXEL_LIMIT - 32*18*4
        with pytest.raises(MemoryError):
            tiles._capture(hwnd, regions)
        assert len(calls) == 0
    finally:
        root.destroy()
