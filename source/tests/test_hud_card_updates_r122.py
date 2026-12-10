"""Test the fixes on the card controls and the retained motion scheduler."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
import tkinter as tk

from PIL import ImageChops

from building_card_hud import DEFAULT_CARD_OPTIONS, card_options
from building_card_styles import CardAppearance
from building_card_themes import _raster, layout_card
from context_hud import build_card_controls
from crownwatch_ui.card_styles import StylePicker
from hud_motion import content_period
from hud_support import RetainedHUDCanvas
from test_hud_motion_r40 import render_owner
from test_split_hud import m


def test_agon_left_crest_survives_fade():
    appearance=CardAppearance('agon_plaque')
    layout=layout_card(('城墙',(10,32,'wall'),None,(),()),1.,320,appearance.skin,appearance)
    images=[_raster(layout,appearance.skin,'medieval',value,0) for value in (0,25,50,75,100)]
    crop=(10,layout.height//2-5,24,layout.height//2+6)
    crest=images[0].crop(crop)
    assert min(crest.getchannel('A').getdata())==255
    assert all(ImageChops.difference(crest.convert('RGB'),im.crop(crop).convert('RGB')).getbbox() is None
               for im in images)
    assert images[0].getpixel((layout.width-6,layout.height//2))[-1]==0


def test_style_apply_commits_opacity_and_leaves_existing_controls_current(ui_root):
    stored={}
    owner=SimpleNamespace(overlay=SimpleNamespace(),building_card_options=DEFAULT_CARD_OPTIONS,
                          _load_user_preferences=lambda:dict(stored),_save_user_preferences=stored.update)
    panel=build_card_controls(owner,ui_root)
    style=replace(DEFAULT_CARD_OPTIONS.appearance,style='agon_plaque')
    top=tk.Toplevel(ui_root)
    picker=StylePicker.__new__(StylePicker)
    picker.ui=SimpleNamespace(options=lambda:owner.building_card_options,owner=owner)
    picker.top=top
    picker.draft=style
    picker.opacity=tk.StringVar(top,value='25%')
    picker.receipt=tk.StringVar(top)
    try:
        picker.apply()
        assert top.winfo_exists() and picker.receipt.get()
        saved=card_options(stored['building_card'])
        assert saved==owner.overlay.building_card_options and saved.opacity==25 and saved.appearance==style
        def walk(widget):
            for child in widget.winfo_children():
                yield child
                yield from walk(child)
        controls={w.cget('text'):w for w in walk(panel) if isinstance(w,(tk.Radiobutton,tk.Checkbutton))}
        assert int(panel.getvar(str(controls['25%'].cget('variable'))))==25
        controls['交互避让时隐藏'].invoke()
        assert card_options(stored['building_card']).opacity==25
        assert card_options(stored['building_card']).hide_on_interact
    finally:
        panel.destroy()
        top.destroy()


def test_expensive_pan_sets_bounded_content_deadline_without_submitting_twice():
    now=[100.]
    app=render_owner(now)
    events=[]
    app.overlay.viewport_needs_layout=lambda status,**opts:False
    app.overlay.follow_projection.side_effect=lambda status:events.append('move') or True
    app.overlay.present.side_effect=lambda:events.append('present')
    app.overlay.update_overlay.side_effect=lambda *a,**k:events.append('layout')
    with patch.object(m,'memory_allowed',return_value=True), \
         patch.object(m.time,'monotonic',side_effect=lambda:now[0]), \
         patch.object(m.time,'perf_counter',side_effect=lambda:now[0]), \
         patch.object(m,'refresh_projection',side_effect=lambda r,s:s):
        m.TrainerGUI._render_overlay_frame(app)
        events.clear()
        app._hud_draw_cost=.025
        now[0]+=.09
        app._latest_hud_status={'views':[{'cam_x':.20,'cam_w':20}],'stats':{'citizens':4}}
        m.TrainerGUI._render_overlay_frame(app)
    assert events==['layout','move','present']
    assert app._hud_content_due>=now[0]+content_period(60,app._hud_draw_cost,True)


def test_ordinary_layout_keeps_its_rate_and_expensive_pan_remains_bounded():
    assert content_period(30,.004,True)==content_period(30,.004,False)
    assert content_period(60,.014,True)==content_period(60,.014,False)
    assert content_period(60,.020,True)>content_period(60,.020,False)
    assert content_period(60,.060,True)==.100


def test_hidden_world_shape_rebases_on_return(ui_root):
    canvas=RetainedHUDCanvas(ui_root)
    try:
        canvas.begin_frame()
        canvas.world_group(True)
        first=canvas.create_rectangle(30,60,60,66,fill='green')
        second=canvas.create_rectangle(90,60,120,66,fill='gold')
        canvas.end_frame()
        canvas.scroll_world(18)
        canvas.begin_frame()
        canvas.world_group(True)
        assert canvas.create_rectangle(48,60,78,66,fill='green')==first
        canvas.end_frame()
        canvas.scroll_world(22)
        canvas.begin_frame()
        canvas.world_group(True)
        canvas.create_rectangle(70,60,100,66,fill='green')
        assert canvas.create_rectangle(90,60,120,66,fill='gold')==second
        canvas.end_frame()
        assert canvas.coords(second)==[90,60,120,66]
    finally:
        canvas.destroy()
