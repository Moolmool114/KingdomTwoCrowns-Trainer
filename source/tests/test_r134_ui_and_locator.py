"""Real desktop paths exercised with an isolated, synthetic island."""
from collections import OrderedDict
from pathlib import Path
import tkinter as tk
from types import SimpleNamespace as NS

import pytest

from advisor_hud import SearchHotspot
from advisor_ui import AdvisorUI
from hud_compositor import (HudComposition, MAP_LOCATOR, MAP_LOCATOR_LOCK,
                            NativePresenter, Scene, View, load_native)
from map_clock_hud import draw_navigation
from map_focus_hud import ANCHOR_TAG, TAG, site_identity
from test_split_hud import m, snapshot
from test_window_input_r126 import pump

SOURCE = Path(__file__).resolve().parents[1]


class Advisor(AdvisorUI):
    def _advisor_wake(self):
        self.wakes += 1


@pytest.mark.parametrize('mode,icon', (('panorama',True),('text',False)))
def test_search_focus_preserves_hud_and_reaches_both_renderers(ui_root, monkeypatch, mode, icon):
    game = tk.Toplevel(ui_root)
    game.geometry('880x570+20+35')
    ui_root.update()
    hwnd = int(game.tk.call('wm','frame',game._w),16)
    hooker = NS(h_process=1,pid=123,get_game_window_rect=lambda:(hwnd,20,35,880,570))
    overlay = m.BossOverlay(ui_root, hooker)
    overlay.integrity_ok = True
    overlay.hud_enabled = True
    overlay.minimap_enabled = True
    overlay.advisor_search_control = True
    overlay.minimap_mode = mode
    overlay.minimap_zoom = 1.
    data = snapshot()
    data.pop('views',None)
    target = (4,'农庄',-15.,104)
    data['navigation'] = dict(bounds=(-120.,120.), markers=(('农庄',target[2],'#CBE18F'),),
                              player_x=0., _targets=(target,), _scope=(2,1))
    app = Advisor()
    app.root, app.hooker, app.overlay, app.wakes = ui_root, hooker, overlay, 0
    app.running = app._protected_scene_was_ready = app._hud_sampling_visible = True
    app._advisor_search = app._advisor_window = None
    app._hud_window_state = (20,35,880,570)
    app._latest_hud_status = data
    app._hud_options = dict(hud=True,map_master=True,minimap=True)
    app.minimap_zoom = tk.DoubleVar(ui_root,value=1.)
    cues = []
    monkeypatch.setattr('software_sound.play_ui',lambda _,event:cues.append(event))
    foreground = [hwnd]
    monkeypatch.setattr(m.user32,'GetForegroundWindow',lambda:foreground[0])
    calls = []
    original = overlay.suspend_display
    def suspend():
        calls.append(foreground[0])
        original()
    monkeypatch.setattr(overlay,'suspend_display',suspend)
    top = app.prepare_advisor_search()
    hotspot = SearchHotspot(m.user32)
    try:
        assert top.state()=='withdrawn'
        overlay.update_overlay(data)
        ui_root.update()
        # The test controls focus on a hidden desktop, where the active desktop
        # retains the physical keyboard. The windows themselves are real HWNDs.
        hotspot.sync((hwnd,20,35,880,570),hwnd,overlay.canvas,(2,1))
        ui_root.update()
        assert hotspot.hwnd and m.user32.GetWindowLongW(hotspot.hwnd,-20)&0x08000000
        app.queue_advisor_action('search')
        ui_root.update()
        before = int(top.tk.call('wm','frame',top._w),16)
        foreground[0] = before
        assert app._advisor_search is top and top.state()=='normal'
        assert app._advisor_results.size()==1
        overlay.update_overlay(data)
        assert not calls
        app._advisor_results.event_generate('<<ListboxSelect>>')
        assert overlay.advisor_focus[:2]==(target,(2,1))
        assert app._map_locator_dirty and cues==['map_located']
        assert app._advisor_focus() and cues==['map_located']
        overlay.update_overlay(data)
        ui_root.update()
        painter = overlay.canvas._map_focus_painter
        assert painter.target.icon is icon
        assert site_identity(overlay.advisor_focus[0])==site_identity(target)
        marker = set(overlay.canvas.find_withtag(ANCHOR_TAG))
        assert marker and overlay.canvas.find_all()[-1] in marker
        assert overlay.canvas.find_withtag(TAG)

        overlay.canvas.begin_frame()
        draw_navigation(overlay.canvas,data['navigation'],880,570,'Arial',True,False,mode=mode,
                        focus=overlay.advisor_focus,native_focus=True)
        overlay.canvas.end_frame()
        composition = NativePresenter(load_native(SOURCE/'hud_compositor.dll'),None,None,diagnostic=True)
        try:
            scene = Scene(1,1,-6000,-6000,880,570,60,1,0.)
            scene.views[0] = View(0,0,0,0,880,570,-120.,240.,.5)
            class Inspect:
                def publish(self, frame, tiles):
                    self.effects = {item.moving for item in tiles}
                    composition.publish(frame,tiles)
            recorder = Inspect()
            bridge = NS(players=(1,),backend=composition.backend,scene=scene,presenter=recorder,
                        first_revision=None,hit_frames=OrderedDict(),focus=(None,False))
            composition.invalidate(1)
            HudComposition.publish(bridge,NS(canvas=overlay.canvas,map_popup=None))
            assert {MAP_LOCATOR,MAP_LOCATOR_LOCK} <= recorder.effects
            assert pump(ui_root,lambda:composition.state().revision==1,timeout=1.6)
            assert composition.state().result==0 and composition.state().bytes>0
        finally:
            composition.close()

        app._advisor_close_search(restore_focus=False)
        assert top.state()=='withdrawn' and app._advisor_search is None
        app.open_advisor_search()
        assert app._advisor_search is top
        foreground[0] = 0x100101
        overlay.update_overlay(data)
        assert calls==[foreground[0]]
    finally:
        if app._advisor_search is not None:app._advisor_close_search(restore_focus=False)
        hotspot.close()
        top.destroy()
        overlay.close()
        game.destroy()
