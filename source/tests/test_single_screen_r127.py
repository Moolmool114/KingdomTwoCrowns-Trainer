"""Run the actual Windows geometry and stacking paths with owned test windows."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import struct
from types import SimpleNamespace as NS
import tkinter as tk

import pytest

from hud_compositor import InputTile, NativePresenter, Scene, View, load_native
from test_hud_default_r125 import fake_camera
from test_split_hud import m
from test_window_input_r126 import pump
from win32_bindings import game_client_cursor


def hwnd(top):
    return m.user32.GetAncestor(top.winfo_id(),2)


def test_window_size_survives_production_ui_import_order(ui_root):
    game = tk.Toplevel(ui_root)
    try:
        game.title('KingdomTwoCrowns')
        game.geometry('640x440+120+96')
        ui_root.update()
        from crownwatch_ui import resize_native
        assert resize_native.user.GetClientRect.argtypes[1] is C.POINTER(W.RECT)
        process = NS(pid=os.getpid(),h_process=1)
        rect = m.ProcessHooker.get_game_window_rect(process)
        assert rect==(hwnd(game),game.winfo_rootx(),game.winfo_rooty(),640,440)
    finally:
        game.destroy()


@pytest.mark.parametrize('legacy',(False,True))
def test_hud_remains_above_game_below_overlapping_crownwatch(ui_root,monkeypatch,legacy):
    game,trainer = tk.Toplevel(ui_root),tk.Toplevel(ui_root)
    game.geometry('640x440+28+40')
    trainer.geometry('360x310+250+100')
    game.configure(bg='#132637')
    trainer.configure(bg='#39334c')
    overlay = presenter = None
    kernel = C.WinDLL('kernel32')
    kernel.GetCurrentProcess.restype = W.HANDLE
    try:
        game.lift()
        trainer.lift()
        ui_root.update()
        game_hwnd, trainer_hwnd = hwnd(game), hwnd(trainer)
        monkeypatch.setattr(m.user32,'GetForegroundWindow',lambda:trainer_hwnd)
        rect = (game_hwnd,game.winfo_rootx(),game.winfo_rooty(),game.winfo_width(),game.winfo_height())
        if legacy:
            overlay = m.BossOverlay(ui_root,NS(pid=os.getpid(),h_process=1,get_game_window_rect=lambda:rect))
            overlay.ensure_window()
            overlay.set_hud_focus(trainer_hwnd,True)
            overlay.top.geometry(f'{rect[3]}x{rect[4]}+{rect[1]}+{rect[2]}')
            overlay.apply_click_through(game_hwnd)
            overlay.top.deiconify()
            ui_root.update()
            overlay.apply_click_through(game_hwnd)
            hud_hwnd = hwnd(overlay.top)
        else:
            blocks,_,camera,native = fake_camera()
            lib = Path(__file__).resolve().parents[1]/'hud_compositor.dll'
            presenter = NativePresenter(load_native(lib),game_hwnd,kernel.GetCurrentProcess())
            presenter.set_focus(trainer_hwnd,True)
            frame = Scene(1,1,*rect[1:],60,1,0)
            frame.views[0] = View(camera,native,0,0,frame.w,frame.h,-10.,20.,.6)
            pixels=struct.pack('<I',0xfff540b0)*400
            tile = InputTile(5,0,40,40,20,20,0,0.,0.,0.,pixels)
            presenter.invalidate(1)
            presenter.publish(frame,(tile,))
            assert pump(ui_root,lambda:presenter.state().visible)
            hud_hwnd=m.user32.GetWindow(game_hwnd,3)
            assert hud_hwnd not in (None,game_hwnd,trainer_hwnd) and blocks

        assert m.user32.GetWindow(game_hwnd,3)==hud_hwnd
        def root_at(x,y):
            hit=m.user32.WindowFromPoint(W.POINT(x,y))
            return m.user32.GetAncestor(hit,2)
        assert root_at(trainer.winfo_rootx()+45,trainer.winfo_rooty()+45)==trainer_hwnd
        assert root_at(rect[1]+44,rect[2]+44)==game_hwnd

        trainer.attributes('-topmost',True)
        game.lift()
        ui_root.update()
        if overlay:
            overlay.apply_click_through(game_hwnd)
        assert pump(ui_root,lambda:m.user32.GetWindow(game_hwnd,3)==hud_hwnd)
        assert root_at(trainer.winfo_rootx()+45,trainer.winfo_rooty()+45)==trainer_hwnd
        assert root_at(rect[1]+44,rect[2]+44)==game_hwnd
    finally:
        if overlay:
            overlay.close()
        if presenter:
            presenter.close()
        trainer.destroy()
        game.destroy()


def test_game_hud_click_uses_the_visible_window_at_the_cursor():
    root = 42
    def cursor(result):
        result._obj.x=142;result._obj.y=258
        return True
    api = NS(GetCursorPos=cursor, WindowFromPoint=lambda _:73,GetAncestor=lambda *_:root)
    rect = (42,100,200,640,440)
    assert game_client_cursor(api,rect)==(42,58)
    root = 99
    assert game_client_cursor(api,rect) is None
