"""DPI reproducibility, physical projection, saved profiles and actual native editor."""
import copy
import json
import math
from pathlib import Path
import tkinter as tk
import pytest
from hud_layout import Layout, card, actual_box, pixel_font, clean_profile, load_profile, save_profile
from hud_support import RetainedHUDCanvas
from hud_palette import draw_stats
from hud_cards import draw_shortcuts


@pytest.fixture
def native(ui_root):
    root=ui_root;old=float(root.tk.call('tk','scaling'));c=RetainedHUDCanvas(root,width=1920,height=1080)
    yield root,c
    c.destroy();root.tk.call('tk','scaling',old)


@pytest.mark.parametrize('dpi',[96,120,144,192,240,336])
def test_same_physical_layout_at_every_windows_scaling(native,dpi):
    root,c=native;root.tk.call('tk','scaling',dpi/72)
    c._hud_layout=Layout();c._hud_view_height=1080;c._hud_map_height=302
    c.begin_frame();draw_stats(c,dict(archers=127,workers=16,farmers=20,citizens=80,beggars=9,knights=18),1920,'Microsoft YaHei UI');c.end_frame()
    for item in c.find_all():
        if c.type(item)=='text':
            font=root.tk.splitlist(c.itemcget(item,'font'));assert int(font[1])==-18
            x1,y1,x2,y2=c.bbox(item)
            assert 0<=y1<y2<=c._stats_panel_bottom
    assert c._hud_layout.bounds['stats'][2]<1920*.7


@pytest.mark.parametrize('viewport',[(1280,720,302),(1920,1080,302),(4096,2160,302),(2560,675,272)])
def test_custom_cards_remain_above_map_when_resolution_changes(viewport):
    w,h,m=viewport;model=Layout({'cards':{'clock':{'x':1,'y':1,'size':2}}})
    s,dx,dy=model.transform('clock',(w-298,48,w-12,80),w,h,m)
    x,y,r,b=model.bounds['clock']
    assert x>=8 and y>=8 and r<=w-8+.01 and b<=h-m-4+.01
    assert s>=1


def test_world_follow_and_map_geometry_are_not_scaled(native):
    root,c=native;c._hud_layout=Layout({'size':2})
    c.begin_frame();c.world_group(True)
    world=c.create_rectangle(97.25,300,207.25,310)
    c.world_group(False)
    with card(c,'clock',(1200,40,1486,72),1920,1080,302):
        text=c.create_text(1250,56,text='12日 秋',font=('Arial',9))
    map_item=c.create_rectangle(0,778,1920,1080)
    c.end_frame();c.scroll_world(11.5)
    assert c.coords(world)==[108.75,300.,218.75,310.]
    assert c.coords(map_item)==[0.,778.,1920.,1080.]
    before=c.coords(text);c.scroll_world(20.5);assert c.coords(text)==before


def test_profiles_are_bounded_and_atomic(tmp_path):
    p=tmp_path/'layout.json';raw={'size':float('nan'),'cards':{'clock':{'x':99,'y':-1,'size':999},'unknown':{'x':.5,'y':.5}}}
    save_profile(p,raw);result=load_profile(p)
    assert result==clean_profile(raw)
    assert result['cards']=={'clock':{'x':1.,'y':0.,'size':2.}}
    p.write_text('x'*17000);assert load_profile(p)==clean_profile(None)
    assert not list(tmp_path.glob('*.tmp'))


def test_high_resolution_default_cards_avoid_existing_card_and_cache_can_replay():
    model=Layout()
    model.transform('clock',(3798,80,4084,112),4096,2160,302)
    model.transform('wallet',(3800,130,4080,180),4096,2160,302)
    a=model.bounds['clock'];b=model.bounds['wallet']
    assert a[3]+8<=b[1] or b[3]+8<=a[1]
    model.bounds.clear()
    model.transform('clock',(3798,80,4084,112),4096,2160,302)
    model.transform('wallet',(3800,130,4080,180),4096,2160,302)
    assert model.bounds['clock']==a and model.bounds['wallet']==b


def test_whole_shortcut_tokens_remain_visible_on_small_viewport(native):
    root,c=native;c._hud_layout=Layout();measured=[('long-key-'+str(i),'white',100) for i in range(18)]
    c.begin_frame();draw_shortcuts(c,measured,640,720,302,'Arial');c.end_frame()
    texts=[n for n in c.find_all() if c.type(n)=='text']
    assert len(texts)==18
    assert len({c.coords(n)[1] for n in texts})>1
    assert all(c.bbox(n)[3]<720-302 for n in texts)


def test_editor_cancel_does_not_modify_owner_and_apply_works(native):
    from hud_layout_editor import LayoutEditor
    root,c=native;original=clean_profile(None);commits=[]
    editor=LayoutEditor(root,original,commits.append);root.update_idletasks()
    editor.selected='clock';editor.position(350,220);editor.size.set(150);editor.resize('150')
    assert editor.profile!=original
    editor.close();assert not commits and original==clean_profile(None)
    editor=LayoutEditor(root,original,commits.append);root.update_idletasks()
    editor.selected='clock';editor.position(350,220);editor.save()
    assert commits[0]['cards']['clock']['x']>0


def test_measurement_probes_are_unscaled_and_not_retained(native):
    root,c=native;c._hud_layout=Layout({'size':2});c.begin_frame()
    probe=c.create_text(0,-500,text='12345',font=('Arial',9));base=c.bbox(probe)
    with card(c,'clock',(100,40,386,72),1920,1080):
        p=c.create_text(0,-500,text='12345',font=('Arial',9));assert c.bbox(p)==base
        item=c.create_text(150,56,text='12345',font=('Arial',9));box=c.bbox(item)
        # Native font hinting is not linear at 12 vs 24 px; geometry must
        # remain in base coordinates, rather than returning a double width.
        assert .8<(box[2]-box[0])/(base[2]-base[0])<1.2
    c.end_frame();assert len(c._pool)==1
