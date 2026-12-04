"""Prove the ordinary entry presents frames, with a local test window and memory."""
import ctypes as C
from ctypes import wintypes as W
import os
import sys
import time
from types import SimpleNamespace
import tkinter as tk

from test_split_hud import m, snapshot


def fake_camera():
    native = C.create_string_buffer(0x500)
    component, obj, slots, transform, hierarchy = (C.create_string_buffer(64) for _ in range(5))
    matrices = (C.c_float*12)()
    parents = C.c_int(-1)
    blocks = native, component, obj, slots, transform, hierarchy, matrices, parents
    for owner,offset,target in ((component,0x10,native),(native,0x20,obj),
                                (obj,0x20,slots),(slots,8,transform),(transform,0x28,hierarchy),
                                (hierarchy,0x18,matrices),(hierarchy,0x20,parents)):
        C.c_void_p.from_buffer(owner,offset).value = C.addressof(target)
    layout=(C.c_float*39).from_buffer(native,0x448)
    layout[2]=10.0
    layout[38]=1.0
    return blocks, matrices, C.addressof(component), C.addressof(native)


def test_normal_startup_presents_native_hud_then_compatibility_is_available(ui_root, monkeypatch, caplog):
    monkeypatch.setattr(sys,'argv',['KingdomTrainer.exe'])
    game_window = tk.Toplevel(ui_root)
    game_window.overrideredirect(True)
    game_window.geometry('960x620+10+20')
    game_window.focus_force()
    game_window.update()
    hwnd = m.user32.GetAncestor(game_window.winfo_id(),2) or game_window.winfo_id()
    origin, area = W.POINT(0,0), W.RECT()
    assert m.user32.GetClientRect(hwnd,C.byref(area))
    assert m.user32.ClientToScreen(hwnd,C.byref(origin))
    rect = hwnd,origin.x,origin.y,area.right,area.bottom
    blocks, positions, camera, native = fake_camera()
    kernel=C.windll.kernel32
    kernel.GetCurrentProcess.restype=W.HANDLE
    reader=SimpleNamespace(pid=os.getpid(), h_process=kernel.GetCurrentProcess(),
                           _camera_layout_key=(os.getpid(),1), get_game_window_rect=lambda: rect)
    status=snapshot()
    status['_projection_process']=(os.getpid(),1,0)
    status['_projection_scene']=1
    status['views']=(dict(status['views'][0],rect=(0,0,1,1),_camera=camera,_camera_native=native,
                          _terrain_band=(.45,.50)),)
    hud=m.BossOverlay(ui_root,reader)
    hud.hud_enabled=hud.integrity_ok=True
    try:
        hud.update_overlay(status,{})
        hud.present()
        assert not hasattr(hud,'_hud_composition_factory')
        assert hud._native_layout_active
        presenter=hud._hud_composition.presenter
        deadline=time.perf_counter()+2.
        while not presenter.state().revision and time.perf_counter()<deadline:
            ui_root.update_idletasks()
            time.sleep(.007)
        hud.follow_projection(status)
        assert hud._hud_backend==('native','frame_presented')
        first=presenter.state().commits
        positions[0]=.35
        deadline=time.perf_counter()+.6
        while presenter.state().commits<=first and time.perf_counter()<deadline:
            time.sleep(.009)
        assert presenter.state().commits>first and len(blocks)==8
        assert hud.top.attributes('-alpha')==0.
        assert any('[HUD_BACKEND] mode=native reason=frame_presented' in x.message for x in caplog.records)
        hud.hide()
        assert hud._hud_composition is None and hud._hud_backend[0]=='off'

        monkeypatch.setattr(sys,'argv',['KingdomTrainer.exe','--legacy-hud'])
        hud.update_overlay(status,{})
        assert hud._hud_composition is None and hud._hud_backend==('legacy','explicit_compatibility')
        assert hud.canvas.winfo_manager()=='pack'
    finally:
        hud.close()
        game_window.destroy()


def test_waiting_camera_has_a_reason_without_loading_the_native_dll():
    from hud_compositor import camera_unavailable_reason
    reader=SimpleNamespace(h_process=1)
    assert camera_unavailable_reason(reader,{},(1,0,0,960,620))=='waiting_for_camera'
    assert camera_unavailable_reason(reader,{'views':[{}],'_projection_process':(7,2,0)},
                                     (1,0,0,960,620))=='camera_layout_unverified'
