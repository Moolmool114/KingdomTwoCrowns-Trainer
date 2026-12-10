"""R132 contracts for moving layers, settings apply, and current input routes."""
from copy import deepcopy
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import win32gui

from building_card_composition import card_clip
from building_card_styles import FAMILIES, SKINS
from crownwatch_ui.workspace_editor import Editor
from hud_compositor import InputTile, NativePresenter, Scene, View, load_native
from hud_layout_editor import LayoutEditor
from hud_support import RetainedHUDCanvas
from map_clock_hud import draw_navigation
from shortcut_deck import DEFAULT_FIELDS, NUMBER_SHORTCUTS, selected_fields, shortcut_target
from startup_agreement import agreement_document
from test_split_hud import m, overlay, snapshot, tk_root
from test_window_input_r126 import pump


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('players',(1,2))
def test_vertical_shake_keeps_world_coordinates_across_full_layout(overlay,players):
    data=snapshot()
    data['views']=data['views'][:players]
    if players==1:data['views'][0]['rect']=(0,0,1,1)
    for view in data['views']:view['_terrain_band']=(.37,.51)
    data['upgrade_cues']=(dict(uid=9,x=-5.,player=1,label='Lv.5',state='ready',price=12,currency=0),)
    overlay.update_overlay(data,{})
    canvases=tuple(overlay._split_canvases.values()) if players==2 else (overlay.canvas,)
    anchors=[]
    for canvas in canvases:
        world=next(item for item in canvas.find_withtag('__hud_world') if canvas.type(item)=='text')
        fixed=next(item for item in canvas.find_all() if canvas.type(item)=='text'
                   and '__hud_world' not in canvas.gettags(item))
        anchors.append((world,canvas.coords(world),fixed,canvas.coords(fixed)))
    moved=deepcopy(data)
    for index,view in enumerate(moved['views']):
        offset=.014*(-1 if index else 1)
        view['_terrain_band']=tuple(y+offset for y in view['_terrain_band'])
    assert not overlay.viewport_needs_layout(moved)
    assert overlay.follow_projection(moved)
    result=[]
    for canvas,(world,original,fixed,stationary),view in zip(canvases,anchors,moved['views']):
        h,base=canvas._world_terrain
        dx,dy=canvas.coords(world)
        assert dx==original[0] and dy==original[1]+round(h*view['_terrain_band'][1])-round(h*base)
        assert canvas.coords(fixed)==stationary
        result.append((dx,dy))
    overlay.update_overlay(moved,{})
    for canvas,(world,*_),expected in zip(canvases,anchors,result):
        assert canvas.coords(world)==list(expected)


@pytest.mark.parametrize(('x','expected'),((91,(9,0,36,20)),(296,(0,0,4,20)),(303,(0,0,0,0))))
def test_alpha_building_card_is_clipped_to_its_own_view(x,expected):
    assert card_clip((x,95),(36,20),(100,85),(200,144))==expected
    assert card_clip((166,150),(36,20),(100,85),(200,144)) is None


def test_native_shake_moves_retained_world_tiles_without_uploading_again(ui_root):
    game=tk.Toplevel(ui_root)
    game.overrideredirect(True)
    game.geometry('320x240+62+68')
    ui_root.update()
    hwnd=win32gui.GetAncestor(game.winfo_id(),2)
    x,y=win32gui.ClientToScreen(hwnd,(0,0))
    _,_,width,height=win32gui.GetClientRect(hwnd)
    kernel=C.WinDLL('kernel32')
    kernel.GetCurrentProcess.restype=W.HANDLE
    presenter=NativePresenter(load_native(ROOT/'hud_compositor.dll'),hwnd,kernel.GetCurrentProcess(),diagnostic=True)
    component,native,obj,components,transform,hierarchy,matrix,parents=(
        C.create_string_buffer(size) for size in (0x20,0x500,0x30,0x20,0x40,0x30,48,4))
    for buffer,offset,target in ((component,0x10,native),(native,0x20,obj),(obj,0x20,components),
                                 (components,8,transform),(transform,0x28,hierarchy),
                                 (hierarchy,0x18,matrix),(hierarchy,0x20,parents)):
        C.c_uint64.from_buffer(buffer,offset).value=C.addressof(target)
    C.c_int.from_buffer(parents).value=-1
    C.c_float.from_buffer(native,0x450).value=5.
    C.c_float.from_buffer(native,0x448+38*4).value=2.
    camera_y=C.c_float.from_buffer(native,0x448)
    try:
        scene=Scene(1,1,x,y,width,height,60,1,0.)
        scene.views[0]=View(C.addressof(component),C.addressof(native),0,0,width,height,-10.,20.,.5)
        tile=InputTile(4,0,109,100,16,16,1,0,0,float('nan'),b'\x00\x80\xff\xff'*256)
        presenter.invalidate(1)
        presenter.publish(scene,(tile,))
        assert pump(ui_root,lambda:presenter.state().revision==1,timeout=1.8)
        original=presenter.state()
        for displacement in (.25,-.20,.38,-.12,0.):
            commits=presenter.state().commits
            camera_y.value=displacement
            assert pump(ui_root,lambda:presenter.state().commits>commits,timeout=.7)
            now=presenter.state()
            assert now.visible and now.revision==1 and now.bytes==original.bytes
    finally:
        presenter.close()
        game.destroy()


def test_apply_layout_keeps_the_editor_available_for_a_second_apply(ui_root):
    saved=[]
    editor=LayoutEditor(ui_root,{},saved.append)
    editor.top.withdraw()
    try:
        editor.profile['world_size']=1.25
        editor.save()
        assert editor.top.winfo_exists() and editor.original['world_size']==1.25
        editor.profile['world_size']=1.5
        editor.save()
        assert editor.top.winfo_exists() and [row['world_size'] for row in saved]==[1.25,1.5]
    finally:
        editor.close()
    desktop=SimpleNamespace(workspace=SimpleNamespace(save=Mock()),draft={},notice=Mock(),close=Mock())
    assert Editor.save(desktop)=='break'
    assert desktop.workspace.save.called and desktop.notice.configure.called and not desktop.close.called


def test_number_hotkeys_have_unique_exact_bindings_and_old_prefs_omit_new_fields():
    keys={}
    for row in m.CHEATS:
        if row['vk'] is None or row.get('deprecated'):continue
        binding=(row['vk'],frozenset(row.get('modifiers',())))
        target=row.get('keyboard_target',row['id'])
        assert keys.setdefault(binding,target)==target
    assert {keys[(ord(cap[-1]),frozenset(('shift',)))] for _,cap,_ in NUMBER_SHORTCUTS}=={
        key for key,_,_ in NUMBER_SHORTCUTS}
    assert [shortcut_target('specialist_durability',theme) for theme in ('medieval','shogun','norse_lands')]==[
        'pike_durability','ninja_durability','berserker_durability']
    assert all(key not in DEFAULT_FIELDS for key,_,_ in NUMBER_SHORTCUTS)
    assert selected_fields(['specialist_durability','fast_coins','gone'])=={'specialist_durability','fast_coins'}


def test_agreement_describes_an_optional_automatic_summary():
    zh,en=(agreement_document(locale) for locale in ('zh','en'))
    for document,title in ((zh,'用户体验改善计划'),(en,'User Experience Improvement Program')):
        section=next(row for row in document['sections'] if row['title']==title)
        a,b=section['paragraphs']
        if document is zh:
            assert '自愿' in a and '默认关闭' in a and '后台自动发送' in b and '随时关闭' in b
        else:
            assert 'off by default' in a and 'opt in' in b and 'in the background' in b
    assert len(FAMILIES)==6 and {skin.family for skin in SKINS.values()}==set(FAMILIES)


def test_bottom_center_text_backgrounds_switch_independently_and_reuse_the_fragment(ui_root):
    canvas=RetainedHUDCanvas(ui_root,width=1000,height=562)
    nav=dict(bounds=(-40.,40.),player_x=0.,camp_counts=((0.,2),))
    facilities=({'uid':8,'x':1.,'stable':False,'count':4,'capacity':6},
                {'uid':9,'x':2.,'stable':True,'count':2,'capacity':3})
    def render(management,facility,visible=True):
        canvas.begin_frame()
        draw_navigation(canvas,nav,1000,562,'Microsoft YaHei UI',True,False,
                        background=False,information=visible,management=None,
                        information_background=False,facility_stock=facilities if visible else (),
                        management_text_background=management,facility_text_background=facility)
        canvas.end_frame()
    managed='kingdom_footer_management_background'
    stocks='kingdom_footer_facilities_background'
    try:
        render(True,True)
        footer=canvas._kingdom_footer_fragment
        assert len(canvas.find_withtag(managed))==2 and len(canvas.find_withtag(stocks))==1
        assert not canvas.find_withtag('kingdom_information_background')
        assert all(0<canvas.bbox(i)[0]<canvas.bbox(i)[2]<1000
                   for item_tag in (managed,stocks) for i in canvas.find_withtag(item_tag))
        ids=canvas.find_withtag('kingdom_information_fragment')
        for _ in range(30):render(True,True)
        assert canvas._kingdom_footer_fragment is footer
        assert canvas.find_withtag('kingdom_information_fragment')==ids
        render(False,True)
        assert not canvas.find_withtag(managed) and canvas.find_withtag(stocks)
        render(True,False)
        assert canvas.find_withtag(managed) and not canvas.find_withtag(stocks)
        render(False,False)
        assert not canvas.find_withtag(managed) and not canvas.find_withtag(stocks)
        assert len(canvas.find_withtag('kingdom_facility_count'))==2
        render(True,True,False)
        assert not canvas._kingdom_footer_fragment['visible']
    finally:
        canvas.destroy()
