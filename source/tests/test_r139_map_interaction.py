"""Minimap gesture, tap feedback, and retained point and hermit presentation."""
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock
import tkinter as tk

from crownwatch_ui.easter_egg import EasterEgg
from crownwatch_ui.modal_shell import Panel
from map_clock_hud import draw_navigation
from map_focus_hud import LOCATOR_SECONDS, RIPPLE_SECONDS, MapFocusPainter, Target, _art
from map_interaction import MapDrag, MapPan, map_input
from win32_bindings import fullscreen_client


def test_map_drag_uses_displayed_span_and_ignores_magnifier():
    scope=(2,3)
    target=(1,'搜索地点',0,0,'search')
    frame=NS(_map_gesture_area=(5,300,795,600,20,780,-50.,50.,2.,scope),
             _map_hitboxes=((730,300,780,330,target,scope),))
    assert MapDrag.start(frame,750,312) is None
    drag=MapDrag.start(frame,400,390)
    assert drag.update(402,390) is None and not drag.moved
    center,zoom,scope=drag.update(590,390)
    assert drag.moved and center==-25.
    pan=MapPan()
    assert not pan.drag({'bounds':(-100.,100.),'_scope':(2,4)},scope,zoom,center)
    assert pan.drag({'bounds':(-100.,100.),'_scope':scope},scope,zoom,-400.)
    assert pan.center==-50.


def test_map_hermits_share_coordinates_without_sharing_targets(ui_root):
    from hud_support import RetainedHUDCanvas
    canvas=RetainedHUDCanvas(ui_root,width=720,height=520)
    scope=(8,2)
    targets=((500,'弩炮隐士',-6.,1500),(501,'面包／酿造隐士',-6.,1501),(502,'火焰隐士',-6.,1502))
    data=dict(bounds=(-80.,80.),player_x=-4.,hermit_targets=targets,_scope=scope,explored_ranges=((-80.,-10.),))
    def draw(fog=False):
        canvas.begin_frame()
        draw_navigation(canvas,data,720,520,'Arial',True,False,fog=fog)
        canvas.end_frame()
    try:
        draw()
        regions=sorted(b for b in canvas._map_hitboxes if b[4] in targets)
        assert len(regions)==3
        for i,(a,b,c,d,target,seen) in enumerate(regions):
            assert seen==scope
            assert map_input(canvas,(a+c)/2,(b+d)/2)==((target,scope),None)
            if i:assert regions[i-1][2]+4<=a
        draw(True)
        assert not any(b[4] in targets for b in canvas._map_hitboxes)
    finally:
        canvas.destroy()


def test_bare_map_point_fades_to_clear_box_around_exact_coordinate(ui_root):
    canvas=tk.Canvas(ui_root)
    painter=MapFocusPainter(canvas)
    start=time.monotonic()
    focus=((100,'农庄',0.,110),('scene',),start+LOCATOR_SECONDS)
    target=Target(120,80,16,14,False)
    try:
        painter.present(focus,target,False,start)
        animated=painter.point_photo
        painter._cancel()
        painter._paint(start+RIPPLE_SECONDS+.05)
        assert len(painter.anchors)==1 and painter.point_photo is not animated
        assert tuple(canvas.coords(painter.anchors[0]))==(120,80)
        assert painter.timer is None
        box=_art(16,14,False,True)
        x,y=(n//2 for n in box.size)
        assert box.getpixel((x,y))[3]==0 and box.getpixel((x-7,y))[3]>0
    finally:
        canvas.destroy()


def test_monitor_sized_client_uses_monitor_coordinates():
    def geometry(_,p):
        p._obj.monitor.left=-1920
        p._obj.monitor.right=0
        p._obj.monitor.bottom=1080
        return 1
    user=NS(MonitorFromWindow=lambda hwnd,mode:8,GetMonitorInfoW=geometry)
    assert fullscreen_client(user,(4,-1920,0,1920,1080))
    assert not fullscreen_client(user,(4,-1920,0,1920,1040))


def test_launcher_restores_window_without_asking_for_fullscreen_focus(ui_root,monkeypatch):
    from hud_launcher import HudLauncher
    from test_single_screen_r127 import hwnd,m
    game,trainer=tk.Toplevel(ui_root),tk.Toplevel(ui_root)
    game.geometry('940x680+20+35')
    trainer.geometry('390x280+90+54')
    launcher=HudLauncher(trainer,m.user32)
    try:
        ui_root.update()
        trainer.iconify()
        ui_root.update()
        assert trainer.state()=='iconic'
        foreground=Mock()
        monkeypatch.setattr(m.user32,'SetForegroundWindow',foreground)
        monkeypatch.setattr('hud_launcher.fullscreen_client',lambda *_:True)
        rect=(hwnd(game),game.winfo_rootx(),game.winfo_rooty(),940,680)
        launcher.sync(rect,rect[0],True,(790,300))
        ui_root.update()
        assert launcher.activate()
        ui_root.update()
        assert trainer.winfo_viewable()
        foreground.assert_not_called()
    finally:
        launcher.close()
        trainer.destroy()
        game.destroy()


def test_current_version_click_fades_the_existing_crest_before_quiz(ui_root):
    top=tk.Toplevel(ui_root)
    panel=Panel(top,'当前版本',symbol='castle')
    panel.pack()
    top.update()
    motion=NS(can_start=lambda:True,animate=lambda key,duration,paint:paint(1.))
    egg=EasterEgg(NS(motion=motion),{})
    egg.open_quiz=Mock()
    try:
        egg.bind_version(panel)
        original=panel.header_art.cget('image')
        contents=tuple(panel.header.winfo_children())
        egg.version_click(panel)
        first=panel.header_art.cget('image')
        assert first!=original and 0<panel._version_crest<=8
        for _ in range(7):egg.version_click(panel)
        assert panel.header_art.cget('image')!=first
        assert tuple(panel.header.winfo_children())==contents
        egg.open_quiz.assert_not_called()
        egg.version_click(panel)
        egg.open_quiz.assert_called_once()
        assert panel._version_crest==0
        motion.can_start=lambda:False
        for step in range(1,9):
            egg.version_click(panel)
            assert panel._version_crest==step
    finally:
        top.destroy()
