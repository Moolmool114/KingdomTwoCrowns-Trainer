"""Real window crops, local input origins, confirmation and compositor lifetime."""
import tkinter as tk
from types import SimpleNamespace as NS

import pytest
import win32gui

from crownwatch_ui.section_wave import NativeWave, Region, SectionWaves, client_box, intersection
from test_window_input_r126 import pump


def window(ui_root):
    top=tk.Toplevel(ui_root)
    top.geometry('500x282+40+35')
    viewport=tk.Frame(top,bg='#121622')
    viewport.pack(fill='both',expand=True)
    frame=tk.Frame(viewport,bg='#222e42')
    frame._section_wave_tone='#7ab7a1'
    frame.place(x=23,y=-18,width=430,height=220)
    label=tk.Label(frame,text='功能状态',bg='#222e42',fg='white')
    label.place(x=16,y=60)
    top.update()
    return top,viewport,frame


def test_native_captures_clipped_section_and_releases_visual_without_a_hit_window(ui_root):
    top,viewport,frame=window(ui_root)
    switch=tk.Button(frame,text='未开启',bg='#434849',fg='#ffffff',state='normal')
    switch.place(x=214,y=98,width=103,height=35)
    top.update()
    native=NativeWave(viewport.winfo_id())
    try:
        first=native.capture(frame.winfo_id(),(0,18),430,202)
        assert first is not None and first[0]&0xffffff==0x222e42
        switch.configure(text='已开启',bg='#42785e')
        top.update_idletasks()
        second=native.capture(frame.winfo_id(),(0,18),430,202)
        assert second is not None and bytes(first)!=bytes(second)
        assert first[0]==second[0]
        def children():
            result=[]
            win32gui.EnumChildWindows(viewport.winfo_id(),lambda hwnd,_:result.append(hwnd),None)
            return set(result)
        hierarchy=children()
        if not pump(top,lambda:native.state().ready or native.state().result<0,timeout=1.6):
            pytest.fail('Window compositor did not initialize')
        if native.state().result<0:
            pytest.skip('DirectComposition hardware is unavailable on this desktop')
        assert native.show(Region(23,0,430,202,227,86,.45,.73,.60,1.),first,second)
        assert pump(top,lambda:native.state().active,timeout=1.6)
        assert children()==hierarchy
        assert pump(top,lambda:native.state().frames>4,timeout=.8)
        native.cancel()
        assert pump(top,lambda:not native.state().active,timeout=.6)
        frames=native.state().frames
        assert not pump(top,lambda:native.state().frames!=frames,timeout=.10)
    finally:
        native.close()
        top.destroy()


def test_actual_mouse_positions_and_keyboard_center_only_render_confirmed_changes(ui_root,monkeypatch):
    top,viewport,frame=window(ui_root)
    ui=NS(window=top,motion=NS(enabled=False),ready=True,preparing_main=False,viewport=viewport)
    waves=SectionWaves(ui)
    variable=tk.BooleanVar(top,value=False)
    switch=tk.Checkbutton(frame,text='验证开关',indicatoron=False,variable=variable)
    switch.place(x=92,y=96,width=128,height=35)
    top.update()
    shows=[]
    freed=[]
    renderer=NS(state=lambda:NS(result=0),capture=lambda *_:object(),
                show=lambda region,*_:(shows.append((region.source_x,region.source_y,region.enabled)) or True),
                cancel=lambda:None,close=lambda:freed.append(True))
    monkeypatch.setattr(waves,'_foreground',lambda:True)
    monkeypatch.setattr(waves,'engine',lambda:setattr(waves,'native',renderer) or renderer)
    variable.trace_add('write',lambda *_:waves.observed(switch,variable.get(),variable.get()))
    waves.attach(switch,variable.get)
    def click(x,y):
        switch.event_generate('<Enter>',x=x,y=y)
        switch.event_generate('<ButtonPress-1>',x=x,y=y)
        switch.event_generate('<ButtonRelease-1>',x=x,y=y)
        top.update()
    try:
        click(10,8)
        assert variable.get() and waves.native is None and not shows
        waves.set_enabled(True)
        click(10,8)
        click(110,25)
        assert shows==[(102.,86.,0.),(202.,103.,1.)]
        token=waves.begin(switch,variable.get)
        assert token is not None
        assert token.region.source_x==156. and token.region.source_y==95.5
        assert len(shows)==2
        waves.discard(token)
        variable.set(False)
        top.update()
        assert len(shows)==2
        token=waves.begin(switch,variable.get,scope=lambda:False)
        variable.set(True)
        top.update()
        assert token is not None and len(shows)==2
        waves.set_enabled(False)
        assert freed==[True] and waves.pending is None and waves.native is None
        click(8,10)
        assert not variable.get() and len(shows)==2
    finally:
        waves.close()
        top.destroy()


def test_region_intersects_window_and_respects_pixel_bound():
    assert intersection((100,200,450,420),(55,110,550,260)).left==45
    cropped=intersection((100,200,450,420),(55,110,550,260))
    assert (cropped.x,cropped.y,cropped.width,cropped.height,cropped.top)==(0,0,450,170,90)
    assert intersection((0,0,4000,2800),(0,0,4000,2800)) is None
