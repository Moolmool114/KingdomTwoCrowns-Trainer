"""Direct type labels: complete semantic counts, pixel geometry and bounded work."""
from collections import Counter
import copy
import tkinter as tk
from tkinter import font as tkfont
from unittest.mock import patch

import pytest

import enemy_map_hud as enemy
from hud_support import RetainedHUDCanvas
from map_clock_hud import draw_navigation, navigation_height
from test_advisor_r68 import navigation


@pytest.fixture
def canvas(ui_root):
    c=RetainedHUDCanvas(ui_root,width=2560,height=1351,bg='#17272E')
    c._map_hitboxes=[]
    yield c
    c.destroy()


def groups_for(types,left=22,right=1258):
    groups={};kinds={}
    for index,kind in enumerate(types):
        x=left+(right-left)*(index+1)/(len(types)+1);key=int((x-left)//24)
        groups.setdefault(key,[]).append((x,kind in enemy.BOSS));kinds.setdefault(key,[]).append(kind)
    return groups,kinds


@pytest.mark.parametrize('width',(640,900,1280,1920,2560))
@pytest.mark.parametrize('language',('zh','en'))
def test_all_fourteen_kinds_are_direct_or_explicit_overflow_without_any_lost_count(canvas,monkeypatch,width,language):
    monkeypatch.setattr('ui_language._locale',language)
    groups,kinds=groups_for(list(range(14)),right=width-22)
    expected=Counter(kind for values in kinds.values() for kind in values)
    plan=enemy.draw_enemy_composition(canvas,groups,kinds,22,width-22,65,'Microsoft YaHei UI',(1,2))
    assert plan['tokens'] and not plan['unplaced']
    assert Counter(kind for token in plan['tokens'] for kind in token['kinds'])==expected
    assert all('…' not in token['label'] and '...' not in token['label'] for token in plan['tokens'])
    assert all(22<=token['x']<token['right']<=width-22 for token in plan['tokens'])
    by_x=sorted(plan['tokens'],key=lambda t:t['x'])
    assert all(a['right']<b['x'] for a,b in zip(by_x,by_x[1:]))
    if width>=900:
        assert {0,4,5}<=set(token['kind'] for token in plan['tokens'])
    assert len(canvas._map_hitboxes)==len(plan['tokens'])


def test_real_text_icon_and_count_bounds_fit_compact_tokens(canvas):
    groups,kinds=groups_for((0,0,4,5,7,11))
    plan=enemy.draw_enemy_composition(canvas,groups,kinds,22,1258,65,'Microsoft YaHei UI',(1,2))
    text_items=[i for i in canvas.find_withtag('map_enemy_composition') if canvas.type(i)=='text']
    for token in plan['tokens']:
        texts=[i for i in text_items if token['x']<=canvas.coords(i)[0]<=token['right']]
        assert len(texts)==2
        bounds=[canvas.bbox(i) for i in texts]
        assert all(token['x']<=b[0]<b[2]<=token['right'] for b in bounds)
        assert max(bounds[0][0],bounds[1][0])>=min(bounds[0][2],bounds[1][2])
        assert all(int(canvas.tk.splitlist(canvas.itemcget(i,'font'))[1])<=-12 for i in texts)
        assert all(b[0]>=token['x']+11 for b in bounds)  # 8px symbol is separate


def test_occupied_real_landmark_text_bounds_are_avoided_not_covered(canvas):
    item=canvas.create_text(640,81,text='城墙 ·Lv.5 ／ 农庄',font=('Microsoft YaHei UI',-12),tags='map_landmark_label')
    blocked=canvas.bbox(item)
    groups,kinds=groups_for((0,4,5,7,11,12))
    plan=enemy.draw_enemy_composition(canvas,groups,kinds,22,1258,65,'Microsoft YaHei UI',(1,2))
    assert plan['tokens']
    assert all(token['right']<=blocked[0]-3 or token['x']>=blocked[2]+3 for token in plan['tokens'])


@pytest.mark.parametrize('mode',('panorama','icons','text','real','atlas','classic_combo'))
@pytest.mark.parametrize('zoom',(1.,1.5,3.,6.,8.))
@pytest.mark.parametrize('compact',(False,True))
def test_original_dot_positions_map_size_and_scope_actions_survive_every_view(canvas,mode,zoom,compact):
    nav=navigation();nav['_compact']=compact;before=copy.deepcopy(nav)
    draw_navigation(canvas,nav,1280,720,'Microsoft YaHei UI',True,False,mode=mode,zoom=zoom,enemy_types=False)
    dots=[canvas.coords(i) for i in canvas.find_withtag('map_enemy') if canvas.type(i)=='polygon']
    h=navigation_height(1280,mode,zoom,compact)
    canvas.delete('all')
    draw_navigation(canvas,nav,1280,720,'Microsoft YaHei UI',True,False,mode=mode,zoom=zoom,enemy_types=True)
    assert dots==[canvas.coords(i) for i in canvas.find_withtag('map_enemy') if canvas.type(i)=='polygon']
    assert h==navigation_height(1280,mode,zoom,compact) and nav==before
    direct=canvas.find_withtag('map_enemy_composition')
    if any(nav['bounds'][0]<=x<=nav['bounds'][1] for x,_,_ in nav['enemy_types']) and zoom==1:
        assert direct
    actions=[r for r in canvas._map_hitboxes if len(r[4])>4 and r[4][4]=='enemy_info']
    assert all(row[5]==nav['_scope'] for row in actions)


def test_switch_off_has_no_composition_font_timer_or_position_change(canvas):
    nav=navigation();timers=tuple(canvas.tk.call('after','info'))
    draw_navigation(canvas,nav,1280,720,'Microsoft YaHei UI',True,False,enemy_types=False)
    assert not canvas.find_withtag('map_enemy_composition')
    assert not hasattr(canvas,'_enemy_composition_font')
    assert tuple(canvas.tk.call('after','info'))==timers


def test_hidden_map_and_folded_map_create_no_composition(canvas):
    for kwargs in ({'collapsed':True},{'show_enemies':False}):
        canvas.delete('all')
        draw_navigation(canvas,navigation(),1280,720,'Microsoft YaHei UI',True,False,enemy_types=True,**kwargs)
        assert not canvas.find_withtag('map_enemy_composition')


def test_unchanged_retained_frame_keeps_font_cache_nodes_and_timers_bounded(canvas):
    nav=navigation();timers=tuple(canvas.tk.call('after','info'))
    counts=[]
    for _ in range(50):
        canvas.begin_frame()
        draw_navigation(canvas,nav,1280,720,'Microsoft YaHei UI',True,False,enemy_types=True)
        canvas.end_frame();counts.append(len(canvas.find_all()))
    assert len(set(counts))==1
    assert len(canvas._enemy_composition_font[2])<=256
    assert tuple(canvas.tk.call('after','info'))==timers


def test_unknown_future_kind_stays_counted_and_disclosed(canvas):
    groups,kinds=groups_for((0,14,99))
    plan=enemy.draw_enemy_composition(canvas,groups,kinds,22,1258,65,'Microsoft YaHei UI',(1,2))
    assert Counter(k for token in plan['tokens'] for k in token['kinds'])==Counter((0,14,99))
    assert any('#99' in token['label'] for token in plan['tokens'])


def test_semantic_color_and_symbol_roles_are_consistent():
    assert enemy.family(0)=='ordinary' and enemy.family(4)=='flying'
    assert enemy.family(7)=='stealer' and enemy.family(11)==enemy.family(12)=='mutated'
    assert all(enemy.family(kind)=='boss' for kind in enemy.BOSS)
    assert len(set(enemy.COLORS.values()))==5
