"""Focused contracts for R129's gate, presenter, and shared interaction routes."""
from pathlib import Path
import struct
import tkinter as tk
from types import SimpleNamespace as NS
from unittest.mock import Mock
import wave

from hud_compositor import (FrameTiles, HudComposition, InputTile, NativePresenter, Scene, View,
                            WARNING_WAVE, load_native)
from hud_launcher import HudLauncher
from software_sound import play_toggle
from test_window_input_r126 import pump
from warning_wave import draw_warning_waves, ribbon_pixels

SOURCE=Path(__file__).resolve().parents[1]


def test_native_warning_exports_bounded_ribbon_without_tk_timer(ui_root):
    canvas=tk.Canvas(ui_root,width=320,height=260)
    canvas.pack()
    now=[10.]
    painter=draw_warning_waves(canvas,{},(22,90,298,118),True,scope=1,now=now[0],native=True)
    painter.clock=lambda:now[0]
    waves={'左侧':dict(phase='early',waves=(('yellow',1,10.),))}
    draw_warning_waves(canvas,waves,(22,90,298,118),True,scope=1,now=now[0],native=True)
    ((x,y,w,h,pixels,bounds,age),)=painter.composition_tiles()
    assert (x+w,bounds,h,age)==(22,(22,298),10,0.)
    assert len(pixels)==w*h*4 and pixels[3]<pixels[4*w-1]
    assert painter.timer is None and not canvas.find_withtag('__crownwatch_warning_wave')
    now[0]+=1.51
    assert not painter.composition_tiles()
    draw_warning_waves(canvas,waves,(22,90,298,118),True,scope=2,now=now[0],native=True)
    assert not painter.composition_tiles()
    canvas.destroy()


def test_original_presenter_accepts_native_warning_texture(ui_root):
    presenter=NativePresenter(load_native(SOURCE/'hud_compositor.dll'),None,None,diagnostic=True)
    try:
        scene=Scene(1,1,-6000,-6000,320,240,60,1,0)
        scene.views[0]=View(0,0,0,0,320,240,-16.,32.,.50)
        w,h=48,10
        ribbon=InputTile(129,0,18-w,101,w,h,3,18.,296.,.09,ribbon_pixels('red',True,w,h))
        presenter.invalidate(1)
        presenter.publish(scene,(ribbon,))
        assert pump(ui_root,lambda:presenter.state().revision==1,timeout=1.6)
        state=presenter.state()
        assert state.result==0 and state.bytes==w*h*4
    finally:
        presenter.close()


def test_warning_ribbon_precedes_opaque_map_in_native_sibling_order(ui_root,monkeypatch):
    width,height=48,10
    painter=NS(composition_tiles=lambda:((18-width,101,width,height,
        ribbon_pixels('yellow',True,width,height),(18,296),.2),))
    canvas=NS(_map_fast_layer=True,_warning_wave_painter=painter)
    scene=Scene(1,1,-6000,-6000,320,240,60,1,0)
    scene.views[0]=View(0,0,0,0,320,240,-16.,32.,.50)
    composition=NS(players=(1,),scene=scene,backend=None,map_rasters={})

    def opaque_map(tiles,index,canvas,screen_width,screen_height,**_):
        tiles.image(index,0,85,320,42,b'\x20\x31\x43\xff'*(320*42),0,None,0.)

    monkeypatch.setattr(FrameTiles,'canvas',opaque_map)
    tiles=HudComposition._tiles(composition,NS(canvas=canvas),'map')
    assert tiles[0].moving==WARNING_WAVE
    assert all(tile.moving==0 for tile in tiles[1:])
    presenter=NativePresenter(load_native(SOURCE/'hud_compositor.dll'),None,None,diagnostic=True)
    try:
        presenter.invalidate(scene.epoch)
        presenter.publish(scene,())
        presenter.publish_map(scene,tiles)
        assert pump(ui_root,lambda:presenter.state().map_revision==scene.revision,timeout=1.6)
        assert presenter.state().result==0
    finally:
        presenter.close()


def test_launcher_creates_no_popup_when_disabled_or_game_in_background(ui_root):
    launcher=HudLauncher(ui_root,NS())
    assert launcher.window is None
    launcher.sync((44,0,0,1280,720),66,True)
    launcher.enabled=False
    launcher.sync((44,0,0,1280,720),44,True)
    assert launcher.window is None and launcher.shown is None


def test_manual_contains_in_game_and_workshop_entries():
    page=(SOURCE/'docs/使用说明书.html').read_text(encoding='utf-8')
    for text in ('游戏内唤醒按钮','城墙驻军详情','Ctrl+F10','调配弓箭手','备船并调集工匠',
                 '海港皇家灯塔','Ctrl+Shift+F6'):
        assert text in page
    assert '<input id="query"' in page and 'addEventListener' in page


def test_toggle_cues_respect_master_and_memory_restoration():
    sound=Mock()
    app=NS(_sounds=sound,sound_enabled=Mock())
    app.sound_enabled.get.return_value=True
    play_toggle(app,True,hud=True)
    play_toggle(app,False)
    assert [args.args for args in sound.play.call_args_list]==[('hud_on',),('disable',)]
    app._memory_restore_active=True
    play_toggle(app,False,hud=True)
    app._memory_restore_active=False
    app.sound_enabled.get.return_value=False
    play_toggle(app,True)
    assert sound.play.call_count==2


def test_bundled_restore_and_hud_cues_are_distinct():
    directory=SOURCE/'assets/function_cues'
    peaks=set()
    for key in ('hud_on','hud_off','window_restored','teleport'):
        with wave.open(str(directory/(key+'.wav')),'rb') as cue:
            assert (cue.getnchannels(),cue.getsampwidth(),cue.getframerate())==(2,2,24000)
            peaks.add(max(x[0] for x in struct.iter_unpack('<h',cue.readframes(cue.getnframes()))))
    assert len(peaks)==4
