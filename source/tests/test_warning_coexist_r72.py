"""R72: existing Boss/breach notices must not discard a live wall warning."""
import copy
import time
import tkinter as tk
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

from advisor_model import AdvisorAlerts
import advisor_overlay as overlay
from test_warning_stages_r71 import rows, status, stable


@pytest.mark.parametrize('side',('左侧','右侧',None))
def test_breach_of_previous_wall_does_not_silence_either_current_intact_front(side):
    data=status();before=copy.deepcopy(data);alerts=AdvisorAlerts()
    stable(alerts,data)
    data['breach']=dict(side=side,x=-35.,time=time.time())
    alerts.update(data,{}, {'frontline':True},2.)
    assert set(alerts.panels)=={'左侧','右侧'}
    assert all(row['phase']=='early' for row in alerts.panels.values())
    assert data['front_walls']==before['front_walls']
    # A destroyed current wall is still rejected; only the old broad notice
    # suppression was removed.
    data['front_walls']['左侧']['hp']=0.
    alerts.update(data,{}, {'frontline':True},3.)
    assert set(alerts.panels)=={'右侧'}


@pytest.mark.parametrize('phase,height',(('early',52),('urgent',84)))
@pytest.mark.parametrize('width,viewport_height',((640,360),(1280,360),(1280,450),(1280,901),(2560,675),(2560,1351)))
def test_boss_boxes_keep_both_directional_cards_complete_and_separate(ui_root,phase,height,width,viewport_height):
    canvas=tk.Canvas(ui_root,width=width,height=viewport_height)
    cy=int(viewport_height*.42)
    # Same dimensions and screen-relative origin as the original Boss radars.
    bw=max(280,min(330,int(width*.38)))
    boxes=((27,cy-39,33+bw,cy+39),(width-bw-33,cy-39,width-27,cy+39))
    try:
        overlay.draw_frontline(canvas,rows(phase),width,viewport_height,'Microsoft YaHei UI',boxes)
        painter=canvas._advisor_frontline_painter
        painter.paint(max(painter.entered.values())+1.)
        assert set(painter.rows)=={'左侧','右侧'}
        assert len(canvas.find_all())==18
        for bounds in canvas._advisor_frontline_bounds.values():
            assert bounds[3]-bounds[1]==height
            assert 0<=bounds[0]<bounds[2]<=width and 0<=bounds[1]<bounds[3]<=viewport_height
            assert all(not overlay._overlap(bounds,box) for box in boxes)
        assert canvas._advisor_frontline_bounds['左侧'][0]==16
        assert canvas._advisor_frontline_bounds['右侧'][2]==width-16
    finally:canvas.destroy()


def test_only_conflicting_edge_moves_and_boss_disappearance_restores_original_position(ui_root,monkeypatch):
    canvas=tk.Canvas(ui_root,width=1280,height=450)
    try:
        monkeypatch.setattr(overlay.time,'monotonic',lambda:10.)
        overlay.draw_frontline(canvas,rows('urgent'),1280,450,'Microsoft YaHei UI')
        painter=canvas._advisor_frontline_painter
        painter.paint(max(painter.entered.values())+1.)
        monkeypatch.setattr(overlay.time,'monotonic',lambda:12.)
        original=dict(canvas._advisor_frontline_bounds);identities=dict(painter.items)
        blocker=(27,150,363,225)
        overlay.draw_frontline(canvas,rows('urgent'),1280,450,'Microsoft YaHei UI',(blocker,))
        assert canvas._advisor_frontline_bounds['右侧']==original['右侧']
        assert canvas._advisor_frontline_bounds['左侧']!=original['左侧']
        assert not overlay._overlap(canvas._advisor_frontline_bounds['左侧'],blocker)
        overlay.draw_frontline(canvas,rows('urgent'),1280,450,'Microsoft YaHei UI')
        assert canvas._advisor_frontline_bounds==original
        assert painter.items==identities and painter.timer is None
    finally:canvas.destroy()


def test_coexisting_static_warning_does_not_mutate_canvas_or_restart_animation(ui_root,monkeypatch):
    canvas=tk.Canvas(ui_root,width=1280,height=450)
    try:
        blocked=((27,150,363,225),)
        values=rows('urgent')
        overlay.draw_frontline(canvas,values,1280,450,'Microsoft YaHei UI',blocked)
        painter=canvas._advisor_frontline_painter
        painter.paint(max(painter.entered.values())+1.)
        calls=[]
        for name in ('coords','itemconfigure','tag_raise','_create'):
            original=getattr(tk.Canvas,name)
            def record(self,*args,_name=name,_original=original,**kwargs):
                if self is canvas:calls.append(_name)
                return _original(self,*args,**kwargs)
            monkeypatch.setattr(tk.Canvas,name,record)
        for _ in range(1000):
            overlay.draw_frontline(canvas,values,1280,450,'Microsoft YaHei UI',blocked)
        assert calls==[] and painter.timer is None
        overlay.draw_frontline(canvas,{},1280,450,'Microsoft YaHei UI',blocked)
        assert not canvas._advisor_frontline_bounds
        assert all(canvas.itemcget(item,'state')=='hidden' for item in painter.items.values())
        assert painter.timer is None
    finally:canvas.destroy()


@pytest.mark.parametrize('split',(False,True))
@pytest.mark.parametrize('phase',('early','urgent'))
def test_actual_overlay_keeps_boss_fronts_breach_original_npcs_and_map(ui_root,split,phase):
    from test_split_hud import m, snapshot
    data=snapshot()
    data['bosses_right']=[dict(uid=40,x=140.,hp=8,max_hp=10,name='既有首领',dist=40.)]
    data['breach']=dict(side='左侧',x=-20.,time=time.time(),name='旧城墙',dist=20.)
    if not split:data.pop('views')
    hud=m.BossOverlay(ui_root,NS(h_process=1,pid=123,module_base=0,
        get_game_window_rect=lambda:(999,-30000,-30000,1280,901)))
    reference=m.BossOverlay(ui_root,NS(h_process=1,pid=123,module_base=0,
        get_game_window_rect=lambda:(999,-30000,-30000,1280,901)))
    hud.integrity_ok=True;hud.advisor_frontline=rows(phase)
    reference.integrity_ok=True;reference.advisor_frontline={}
    original=copy.deepcopy(data);reference_data=copy.deepcopy(data)
    try:
        with patch.object(m.user32,'IsIconic',return_value=0),patch.object(m.user32,'GetForegroundWindow',return_value=0), \
                patch.object(m.time,'monotonic',return_value=10.),patch.object(m.time,'time',return_value=data['breach']['time']):
            reference.update_overlay(reference_data,{})
            hud.update_overlay(data,{})
        top=hud._split_canvases[1] if split else hud.canvas
        painter=top._advisor_frontline_painter
        assert set(painter.rows)=={'左侧','右侧'}
        assert len(top.find_withtag(overlay.FrontlinePainter.TAG))==18
        assert painter.blocked, 'Main must pass the actually drawn original notice bounds.'
        for bounds in top._advisor_frontline_bounds.values():
            assert all(not overlay._overlap(bounds,box) for box in painter.blocked)
        visible=[top.itemcget(item,'text') for item in top.find_all()
            if top.type(item)=='text' and top.itemcget(item,'state')!='hidden']
        assert any('既有首领' in text for text in visible)
        assert any('旧城墙' in text for text in visible)
        assert any('工匠' in text for text in visible)
        if split:
            bottom=hud._split_canvases[2]
            assert not bottom.find_withtag(overlay.FrontlinePainter.TAG)
            assert bottom._map_hitboxes
        else:assert top._map_hitboxes
        # Original drawing attaches screen projections (sx) to world rows in
        # single-player; compare with the same fixture without the new panels.
        assert data==reference_data
        assert data['navigation']==original['navigation']
        current_canvases=hud._split_canvases if split else {1:hud.canvas}
        reference_canvases=reference._split_canvases if split else {1:reference.canvas}
        assert set(current_canvases)==set(reference_canvases)
        for player,canvas in current_canvases.items():
            base=reference_canvases[player]
            assert canvas._map_hitboxes==base._map_hitboxes
            assert canvas._npc_covered_uids==base._npc_covered_uids
            before=[base.itemcget(item,'text') for item in base.find_all()
                if base.type(item)=='text' and base.itemcget(item,'state')!='hidden']
            after=[canvas.itemcget(item,'text') for item in canvas.find_all()
                if canvas.type(item)=='text' and canvas.itemcget(item,'state')!='hidden']
            assert all(text in after for text in before),[text for text in before if text not in after]
    finally:
        hud.close();reference.close()
