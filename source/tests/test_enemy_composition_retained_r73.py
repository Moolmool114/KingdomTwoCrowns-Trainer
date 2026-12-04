"""Same composition pixels/interaction, less CPU, and complete hide lifecycle."""
from collections import Counter
import importlib.util
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from unittest.mock import patch

import pytest

import enemy_map_hud as view
from hud_support import RetainedHUDCanvas
from map_clock_hud import draw_navigation
from map_power import clear_map_display
from test_advisor_r68 import navigation


@pytest.fixture(scope='module')
def old():
    path=Path(__file__).resolve().parents[1]/'scratch/session_r73/enemy_before_optimization.py'
    if not path.exists():pytest.skip('local optimization reference not included in source release')
    spec=importlib.util.spec_from_file_location('enemy_composition_before_cpu_optimization',path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


@pytest.fixture
def canvas(ui_root):
    c=RetainedHUDCanvas(ui_root,width=1280,height=720);c._map_hitboxes=[]
    yield c
    c.destroy()


def sample(n=512,left=22,right=1258):
    groups={};types={}
    for i in range(n):
        px=round(left+(right-left)*(i+.5)/n);key=int((px-left)//24)
        groups.setdefault(key,[]).append((px,i%14 in view.BOSS));types.setdefault(key,[]).append(i%14)
    return groups,types


@pytest.mark.parametrize('width',(640,1280,2560))
@pytest.mark.parametrize('number',(4,14,64,512))
@pytest.mark.parametrize('blocked',((),((180,300),),((300,480),(610,790))))
def test_cpu_optimization_keeps_exact_old_plan_and_every_type_count(canvas,old,width,number,blocked):
    groups,types=sample(number,right=width-22);font=tkfont.Font(root=canvas,font=('Microsoft YaHei UI',-12))
    assert view.composition_layout(groups,types,22,width-22,font.measure,blocked)==old.composition_layout(
        groups,types,22,width-22,font.measure,blocked)


def commands(c):
    result=[]
    for item in c.find_withtag('map_enemy_composition'):
        if c.itemcget(item,'state')=='hidden':continue
        fields=c.itemconfigure(item)
        result.append((c.type(item),c.coords(item),tuple((key,c.itemcget(item,key))
            for key in ('fill','outline','width','text','anchor','font') if key in fields)))
    return result


def test_native_fragment_keeps_exact_visible_shapes_fonts_colors_and_hitboxes(ui_root,old):
    a=RetainedHUDCanvas(ui_root);b=RetainedHUDCanvas(ui_root);a._map_hitboxes=[];b._map_hitboxes=[]
    groups,types=sample()
    try:
        a.begin_frame();old.draw_enemy_composition(a,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2));a.end_frame()
        b.begin_frame();view.draw_enemy_composition(b,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2));b.end_frame()
        assert commands(a)==commands(b)
        assert a._map_hitboxes==b._map_hitboxes
        assert len(b._pool)==1 and len(a._pool)>40
    finally:a.destroy();b.destroy()


def test_unchanged_plan_reuses_native_fragment_with_zero_create_coords_style_or_restack(canvas,monkeypatch):
    groups,types=sample()
    canvas.begin_frame();view.draw_enemy_composition(canvas,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2));canvas.end_frame()
    painter=canvas._enemy_composition_painter;paints=painter.metrics['paints'];layouts=painter.metrics['layouts']
    changes=[]
    for name in ('_create','coords','itemconfigure','tag_raise','tag_lower'):
        original=getattr(tk.Canvas,name)
        def recorded(self,*args,_old=original,_name=name,**kwargs):
            if self is canvas:changes.append(_name)
            return _old(self,*args,**kwargs)
        monkeypatch.setattr(tk.Canvas,name,recorded)
    for _ in range(20):
        canvas.begin_frame();canvas._map_hitboxes=[]
        view.draw_enemy_composition(canvas,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2));canvas.end_frame()
    assert changes==[]
    assert painter.metrics['paints']==paints and painter.metrics['layouts']==layouts
    assert painter.metrics['layout_hits']>=20


def test_map_cache_restores_only_active_symbols_after_fewer_types_then_hide_and_reopen(canvas):
    many=sample();few=sample(4)
    for groups,types in (many,few):
        canvas.begin_frame();canvas._map_hitboxes=[]
        view.draw_enemy_composition(canvas,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2));canvas.end_frame()
    active=commands(canvas);painter=canvas._enemy_composition_painter
    assert len(painter.active)<len(painter.items)
    canvas.begin_frame();canvas.end_frame()
    assert not commands(canvas)
    canvas.begin_frame();canvas._map_hitboxes=[]
    view.draw_enemy_composition(canvas,*few,22,1258,65,'Microsoft YaHei UI',(1,2));canvas.end_frame()
    assert commands(canvas)==active
    assert len(canvas._pool)==1


def test_source_scene_change_refreshes_every_hitbox_even_when_pixels_stay_identical(canvas):
    groups,types=sample(14)
    for scope in ((1,2),(7,8)):
        canvas.begin_frame();canvas._map_hitboxes=[]
        view.draw_enemy_composition(canvas,groups,types,22,1258,65,'Microsoft YaHei UI',scope);canvas.end_frame()
        assert all(hit[5]==scope for hit in canvas._map_hitboxes)


def test_geometry_cache_is_bounded_and_rechecks_changed_real_label_bounds(canvas):
    groups,types=sample(14)
    item=canvas.create_text(500,81,text='农庄',font=('Microsoft YaHei UI',-12),tags='map_landmark_label')
    first=view.draw_enemy_composition(canvas,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2))
    canvas.coords(item,800,81)
    second=view.draw_enemy_composition(canvas,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2))
    assert first!=second
    for i in range(150):
        shifted={k:[(x+i,b) for x,b in group] for k,group in groups.items()}
        view.draw_enemy_composition(canvas,shifted,types,22,1258,65,'Microsoft YaHei UI',(1,2))
    assert len(canvas._enemy_composition_painter.layout_cache)<=128


def test_layout_cache_has_a_separate_byte_budget_for_large_enemy_rosters(canvas,monkeypatch):
    monkeypatch.setattr(view.CompositionPainter,'CACHE_BYTE_BUDGET',96*1024)
    groups,types=sample(8192)
    for i in range(8):
        shifted={key:[(x+i,boss) for x,boss in values] for key,values in groups.items()}
        plan=view.draw_enemy_composition(canvas,shifted,types,22,1258,65,'Microsoft YaHei UI',(1,2))
        assert sum(len(t['kinds']) for t in plan['tokens'])==8192
    painter=canvas._enemy_composition_painter
    assert painter.cache_bytes<=96*1024
    assert painter.cache_bytes==sum(painter.layout_weights.values())


def test_clear_all_rebuild_and_explicit_map_shutdown_leave_world_and_npc_nodes_untouched(canvas):
    groups,types=sample()
    canvas.begin_frame();npc=canvas.create_text(200,300,text='弓箭手',tags='npc_original')
    view.draw_enemy_composition(canvas,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2));canvas.end_frame()
    view.clear_enemy_composition(canvas)
    assert not canvas.find_withtag('map_enemy_composition') and canvas.type(npc)=='text'
    assert not canvas._map_hitboxes or all(hit[4][4]=='enemy_info' for hit in canvas._map_hitboxes)
    canvas.delete('all');canvas.begin_frame();canvas._map_hitboxes=[]
    view.draw_enemy_composition(canvas,groups,types,22,1258,65,'Microsoft YaHei UI',(1,2));canvas.end_frame()
    assert commands(canvas)


def test_two_viewport_painters_are_independent_and_f11_style_hide_releases_both(ui_root):
    a=RetainedHUDCanvas(ui_root);b=RetainedHUDCanvas(ui_root);groups,types=sample(14)
    try:
        for c,scope in ((a,(1,2)),(b,(3,4))):
            c._map_hitboxes=[];c.begin_frame();view.draw_enemy_composition(c,groups,types,22,1258,65,'Microsoft YaHei UI',scope);c.end_frame()
        assert a._enemy_composition_painter is not b._enemy_composition_painter
        original=commands(b);view.clear_enemy_composition(a)
        assert commands(b)==original
        b.begin_frame();b.end_frame();assert not commands(b)
    finally:a.destroy();b.destroy()


def test_batched_text_is_a_literal_tcl_argument_not_executable_source(canvas):
    painter=view.CompositionPainter(canvas)
    def plan(label):
        return dict(groups=(),tokens=(dict(x=22,right=400,label=label,number='1',family='ordinary',
            color='#FF8B90',kinds=(0,)),),unplaced=())
    painter.paint(b'first',plan('贪婪小怪'),65,'Microsoft YaHei UI')
    literal='[set ::enemy_injection 1]; {literal} \\ $variable\nnext line'
    painter.paint(b'second',plan(literal),65,'Microsoft YaHei UI')
    assert literal in [canvas.itemcget(i,'text') for i in canvas.find_withtag('map_enemy_composition') if canvas.type(i)=='text']
    reference=tk.Canvas(canvas.master)
    try:
        original=reference.create_text(37,81,text=literal,anchor='w',fill='#FF8B90',font=('Microsoft YaHei UI',-12))
        actual=next(i for i in canvas.find_withtag('map_enemy_composition') if canvas.type(i)=='text' and canvas.itemcget(i,'text')==literal)
        assert canvas.coords(actual)==reference.coords(original)
        assert all(canvas.itemcget(actual,key)==reference.itemcget(original,key) for key in ('text','font','anchor','fill'))
    finally:reference.destroy()
    assert not canvas.tk.call('info','exists','::enemy_injection')
