"""Focused R126 checks on a separate desktop, with zero game/save access."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import struct
import time
import tkinter as tk
from types import SimpleNamespace as NS
from unittest.mock import Mock

from crownwatch_ui.layout import Layout
from crownwatch_ui.search_highlight import SearchHighlight, matching_pattern
from crownwatch_ui.text_entry import EditFocus, clear_affordance
from hud_compositor import NativePresenter, Scene, View, load_native
from mouse_pointer import PixelMousePointer
from npc_hud import BankerHudReader
from radial_view import KEY, WheelWindow
from standalone_runtime import drain_ui, init_ui_dispatch
from test_hud_default_r125 import fake_camera
from test_split_hud import m

HERE = Path(__file__).resolve().parents[1]


def pump(root, predicate, timeout=1.):
    deadline = time.monotonic()+timeout
    while time.monotonic()<deadline:
        root.update()
        if predicate():
            return True
        time.sleep(.006)
    return False


def test_native_layer_stays_out_of_hit_testing_and_pauses_without_destroying(ui_root):
    user = C.WinDLL('user32')
    user.GetForegroundWindow.restype = W.HWND
    user.WindowFromPoint.argtypes = [W.POINT]
    user.WindowFromPoint.restype = W.HWND
    user.IsWindowEnabled.argtypes = [W.HWND]
    user.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
    user.FindWindowW.restype = W.HWND
    kernel = C.WinDLL('kernel32')
    kernel.GetCurrentProcess.restype = W.HANDLE
    game = tk.Toplevel(ui_root)
    trainer = tk.Toplevel(ui_root)
    game.geometry('640x440+40+40')
    trainer.geometry('480x340+140+115')
    trainer.title('Crownwatch Kingdom Trainer')

    def hwnd(top):
        return m.user32.GetAncestor(top.winfo_id(),2)

    presenter = None
    try:
        game.lift()
        game.focus_force()
        ui_root.update()
        handle = hwnd(game)
        origin, client = W.POINT(), W.RECT()
        assert m.user32.ClientToScreen(handle,C.byref(origin))
        assert m.user32.GetClientRect(handle,C.byref(client))
        point = W.POINT(origin.x+34,origin.y+34)
        target_before = user.WindowFromPoint(point)
        blocks, _, camera, native = fake_camera()
        frame = Scene(epoch=1,revision=1,x=origin.x,y=origin.y,w=client.right,h=client.bottom,rate=60,view_count=1)
        frame.views[0] = View(camera,native,0,0,frame.w,frame.h,-10.,20.,.5)
        backend = load_native(HERE/'hud_compositor.dll')
        presenter = NativePresenter(backend,handle,kernel.GetCurrentProcess())
        presenter.invalidate(1)
        presenter.publish(frame,())
        assert pump(ui_root, lambda: presenter.state().visible)
        overlay = user.FindWindowW('CrownwatchHudCompositionR124',None)
        assert overlay and user.IsWindowVisible(W.HWND(overlay)) and not user.IsWindowEnabled(overlay)
        target = user.WindowFromPoint(point)
        assert target==target_before and target!=overlay, (target, target_before, handle, overlay)
        assert blocks
        presenter.set_focus(None,False)
        assert pump(ui_root,lambda: not presenter.state().visible)
        presenter.set_focus(None,True)
        assert pump(ui_root,lambda: presenter.state().visible)
    finally:
        if presenter:
            presenter.close()
        trainer.destroy()
        game.destroy()


def test_first_wheel_has_keyed_client_and_does_not_activate(ui_root):
    owner = tk.Toplevel(ui_root)
    wheel = None
    try:
        owner.geometry('720x480+20+20')
        owner.focus_force()
        ui_root.update()
        expected = m.user32.GetForegroundWindow()
        wheel = WheelWindow(owner,306,Mock(),Mock())
        for _ in range(2):
            wheel.show(130,110)
            ui_root.update()
            assert wheel.top.cget('bg')==wheel.canvas.cget('bg')==KEY
            assert wheel.top.attributes('-transparentcolor')==KEY
            assert wheel.top.attributes('-alpha')==1.
            assert (wheel.canvas.winfo_width(), wheel.canvas.winfo_height())==(306,306)
            assert m.user32.GetForegroundWindow()==expected
            wheel.hide()
    finally:
        if wheel:
            wheel.close()
        owner.destroy()


def test_pointer_window_exists_only_on_opt_in_and_is_released(ui_root):
    user = C.WinDLL('user32')
    user.FindWindowW.argtypes = [W.LPCWSTR,W.LPCWSTR]
    user.FindWindowW.restype = W.HWND
    user.IsWindowEnabled.argtypes = [W.HWND]
    game = tk.Toplevel(ui_root)
    pointer = PixelMousePointer(game)
    try:
        game.update()
        hwnd = m.user32.GetAncestor(game.winfo_id(),2)
        sprite = lambda: user.FindWindowW('CrownwatchPointerR126',None)
        pointer.configure(False,hwnd)
        assert not sprite()
        pointer.configure(True,hwnd)
        assert pump(ui_root,sprite)
        assert not user.IsWindowEnabled(sprite())
        first = pointer.handle
        pointer.configure(True,hwnd)
        assert pointer.handle==first
        pointer.configure(False,hwnd)
        assert not pointer.handle and not sprite()
    finally:
        pointer.hide()
        game.destroy()


def test_search_focus_clear_and_original_glyph_highlights(ui_root):
    top = tk.Toplevel(ui_root)
    owner = NS(root=top)
    top.geometry('430x220+10+10')
    value = tk.StringVar(top)
    box = tk.Frame(top)
    box.pack(fill='x')
    entry = tk.Entry(box,textvariable=value)
    entry.pack(side='left')
    clear = clear_affordance(box,entry,value,background='#1b2440',foreground='#eac371',font=('Segoe UI',-16))
    label = tk.Label(top,text='钱袋容量无限  Wallet Capacity',anchor='w',font=('Microsoft YaHei',-17))
    label.pack(fill='x',pady=20)
    focus = EditFocus(owner)
    highlight = None
    try:
        entry.focus_force()
        assert pump(top,lambda: owner._basic_typing)
        assert not focus.detached
        value.set('Capacity')
        top.update()
        assert clear.winfo_ismapped()
        clear.invoke()
        assert not value.get() and not clear.winfo_manager()
        value.set('容量 Capacity')
        highlight = SearchHighlight(label,matching_pattern(value.get()),True)
        assert [child.cget('text') for child,_,_ in highlight.labels]==['容量','Capacity']
        assert pump(top,lambda: highlight.blinks==4)
        assert all(child.winfo_ismapped() for child,_,_ in highlight.labels)
        label.event_generate('<Button-1>',x=1,y=1)
        assert pump(top,lambda: not owner._basic_typing)
        assert top.focus_get() is top and focus.detached
        entry.focus_set()
        assert pump(top,lambda: owner._basic_typing)
        assert not focus.detached
        assert label.cget('text')=='钱袋容量无限  Wallet Capacity'
    finally:
        if highlight:
            highlight.close()
        focus.destroyed(NS(widget=top))
        top.unbind_all('<Button-1>')
        top.unbind_all('<FocusIn>')
        top.unbind_all('<FocusOut>')
        top.destroy()


def test_hud_surface_accepts_game_and_crownwatch_but_excludes_other_programs(monkeypatch):
    import os
    foreground = 56
    overlay = NS(set_hud_focus=Mock())
    owner = NS(overlay=overlay,hooker=NS(get_game_window_rect=lambda:(45,0,0,800,500)))
    api = NS(GetForegroundWindow=lambda:foreground,
             GetWindowThreadProcessId=lambda hwnd,pid:setattr(pid._obj,'value',os.getpid() if hwnd==67 else 99999))
    monkeypatch.setattr(m,'user32',api)
    state = m.TrainerGUIBase._hud_surface_state
    assert state(owner,0)==(False,True)
    foreground = 45
    assert state(owner,1)==(True,True)
    foreground = 67
    assert state(owner,2)==(True,False)
    overlay.set_hud_focus.assert_called_with(67,True)
    foreground = 56
    assert state(owner,3)==(False,True)


def test_thumb_only_commits_latest_position_and_never_reads_old_pixels():
    layout = Layout()
    layout.window = NS(after=Mock(return_value='frame'), after_cancel=Mock())
    layout.motion = NS(cancel=Mock())
    layout.page = NS(scroll_repaint=False)
    layout.queue_view = Mock()
    layout.dragging_thumb, layout.thumb_job, layout.scroll_extent = True,None,2000
    layout.update_thumb, layout.scroll_to = Mock(),Mock()
    for i in range(100):
        layout.scroll_bar('moveto',i/100)
    assert layout.window.after.call_count==1 and not layout.scroll_to.called
    layout.finish_thumb_drag()
    layout.window.after_cancel.assert_called_once_with('frame')
    layout.scroll_to.assert_called_once_with(1980)
    layout.queue_view.assert_called_once_with(interactive=True)
    assert layout.thumb_job is None and layout.page.scroll_repaint
    layout.commit_thumb()
    layout.scroll_to.assert_called_once_with(1980)


class BankFixture:
    pid = 834
    _scene_generation = 1
    _scene_banker = 0
    bank = 0

    def _get_workshop_runtime(self):
        return NS(fields=lambda obj: {'banker':0x3c0} if obj==1000 else {'_wallet':0x58,'_stashedCoins':0x90})

    def read_ptr(self, address):
        return {2016:3000,2088:4000}.get(address,0)

    def read_mem(self, address, size):
        return {1960:struct.pack('<Q',self.bank),2144:struct.pack('<i',19)}.get(address)

    def wallet_currency(self, address):
        return 4 if address==4000 else None


def test_banker_becomes_known_on_initial_load_and_scene_change(monkeypatch):
    monkeypatch.setattr('npc_hud.native_site',lambda *_,**__: (55,7,'Banker',()))
    game = BankFixture()
    reader = BankerHudReader()
    unknown = (None,None,None)
    assert reader.read(game,1000,False,0)==unknown
    assert reader.read(game,1000,True,1)==unknown
    game.bank = 2000
    assert reader.read(game,1000,True,2)==(4,19,True)
    game._scene_generation += 1
    game.bank = 0
    assert reader.read(game,1000,True,3)==unknown
    assert reader.read(game,1000,True,4)==unknown
    game._scene_generation += 1
    game._npc_snapshot = NS(scope=(game.pid,0,game._scene_generation,1000),roles=(),
                            bankers={88:2000},scene=7,index_complete=True)
    assert reader.read(game,1000,True,5)==(4,19,True)
    game._npc_snapshot.scene = 8
    assert reader.read(game,1000,True,6)==unknown
    game._npc_snapshot.bankers.clear()
    assert reader.read(game,1000,True,7)==unknown
    assert reader.read(game,1000,True,8)==(None,None,False)


def test_zoom_does_not_lose_input_after_f11_and_other_shortcuts_stay_scoped(monkeypatch):
    events = []
    overlay = NS(hud_enabled=False,minimap_enabled=True,map_master_enabled=True)
    owner = NS(running=True, hooker=NS(pid=12,h_process=1), overlay=overlay, _basic_typing=True)
    owner.toggle_master_hud_hotkey = lambda: setattr(overlay,'hud_enabled',True)
    owner.toggle_hotkey_deck = lambda: events.append('deck')
    owner.change_minimap_zoom = lambda direction: events.append(direction)
    owner._map_zoom_shortcut = lambda d: m.TrainerGUIBase._map_zoom_shortcut(owner,d)
    owner._advisor_context = lambda: m.AdvisorUI._advisor_context(owner)
    owner._advisor_dispatch = lambda action, scope: events.append(action)
    owner.queue_advisor_action = lambda action: m.AdvisorUI.queue_advisor_action(owner,action)
    owner.pan_minimap = lambda direction: events.append(('pan',direction))
    owner.downgrade_nearby = lambda: events.append('downgrade')
    owner.toggle_cheat = events.append
    owner.set_npc_speed = lambda *_args, **_opts: events.append('npc')
    owner.set_monarch_speed = lambda *_args, **_opts: events.append('monarch')
    init_ui_dispatch(owner)
    windows = [12]*16+[33,33]
    keys = [{0x7a},{0xbb,0x10},set(),{0x6d},set(),{0x11,0x7a},set(),{0x11,0x49},set(),
            {0x11,0x5a},set(),{0x12,0x31},set(),{0x11,0x31},set(),{0x71},{0xbb},{0x6b}]
    state = 0
    api = NS(GetForegroundWindow=lambda:1, GetAsyncKeyState=lambda vk:0x8000 if vk in keys[state] else 0,
             GetWindowThreadProcessId=lambda hwnd, out:setattr(out._obj,'value',windows[state]))
    def sleep(_):
        nonlocal state
        state+=1
        if state==len(keys):
            drain_ui(owner)
            owner.running=False
    monkeypatch.setattr(m,'user32',api)
    monkeypatch.setattr(m,'time',NS(sleep=sleep))
    m.TrainerGUIBase.hotkey_listener_loop(owner)
    assert events[:7]==[1,-1,'deck','details','downgrade','monarch','npc']
    assert len(events)==8
