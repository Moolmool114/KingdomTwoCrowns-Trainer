"""Bounded, clock-injected map effects; no game, sampler or live timers needed."""
from types import SimpleNamespace as NS
import time
from unittest.mock import Mock
import tkinter as tk
import pytest

from warning_wave import draw_warning_waves,clear_warning_waves,TAG,DURATION,STRIPS
from hud_support import RetainedHUDCanvas


def panels(side='左侧',color='yellow',serial=1,when=100.,phase='early'):
    return {side:dict(phase=phase,waves=((color,serial,when),))}


@pytest.fixture
def canvas(ui_root,monkeypatch):
    result=RetainedHUDCanvas(ui_root,width=1280,height=720)
    result.after=Mock(side_effect=lambda *a:'timer')
    result.after_cancel=Mock();monkeypatch.setattr(result,'winfo_ismapped',lambda:True)
    yield result
    clear_warning_waves(result);result.destroy()


def test_disabled_is_zero_allocations_and_zero_timers(canvas):
    assert draw_warning_waves(canvas,panels(),None,False) is None
    assert not hasattr(canvas,'_warning_wave_painter') and not canvas.find_all()
    assert not canvas.after.called


def test_initial_enable_and_scene_change_consume_existing_events(canvas):
    painter=draw_warning_waves(canvas,panels(),(0,20,1200,34),True,scope=(1,1),now=100.)
    assert not painter.active and not painter.items and painter.timer is None
    assert not canvas.after.called
    draw_warning_waves(canvas,panels(serial=2,when=100.1),(0,20,1200,34),True,scope=(1,1),now=100.2)
    assert painter.active and painter.timer=='timer'
    draw_warning_waves(canvas,panels(serial=3,when=100.2),(0,20,1200,34),True,scope=(1,2),now=100.3)
    assert not painter.active and not painter.items and painter.timer is None
    assert canvas.after_cancel.called


@pytest.mark.parametrize('reason',('off','no_bounds','pause','map_hidden'))
def test_hide_and_off_cancel_immediately_and_do_not_replay_on_resume(canvas,reason):
    painter=draw_warning_waves(canvas,{},(10,20,1270,38),True,now=100.)
    value=panels(when=100.1)
    draw_warning_waves(canvas,value,(10,20,1270,38),True,now=100.3)
    assert painter.active
    draw_warning_waves(canvas,value,None if reason!='off' else (10,20,1270,38),reason!='off',now=100.4)
    assert not painter.active and not painter.items and painter.timer is None
    count=canvas.after.call_count
    draw_warning_waves(canvas,value,(10,20,1270,38),True,now=100.5)
    assert canvas.after.call_count==count and not painter.active


@pytest.mark.parametrize('when',(90.,101.,float('inf'),float('nan')))
def test_stale_future_or_malformed_events_never_schedule(canvas,when):
    draw_warning_waves(canvas,{},(0,0,100,10),True,now=100.)
    painter=draw_warning_waves(canvas,panels(when=when),(0,0,100,10),True,now=100.)
    assert not painter.active and not canvas.after.called and len(painter.seen)<=4


@pytest.mark.parametrize('side',('左侧','右侧'))
@pytest.mark.parametrize('bounds',((0,0,100,10),(20,30,640,50),(0,100,2560,150)))
def test_ribbon_clips_to_requested_band_and_moves_from_correct_edge(canvas,side,bounds):
    left,top,right,bottom=bounds
    painter=draw_warning_waves(canvas,{},bounds,True,now=100.)
    draw_warning_waves(canvas,panels(side=side,when=100.1),bounds,True,now=100.15)
    visible=[canvas.coords(item) for item in canvas.find_withtag(TAG) if canvas.itemcget(item,'state')!='hidden']
    assert visible
    for x0,y0,x1,y1 in visible:
        assert left<=x0<=x1<=right and top<=y0<y1<=bottom and y1-y0<=10
    if side=='左侧':assert max(box[2] for box in visible)<left+(right-left)/3
    else:assert min(box[0] for box in visible)>right-(right-left)/3
    assert len(canvas.find_withtag(TAG))==STRIPS


def test_two_sides_newer_red_preempts_yellow_and_items_never_accumulate(canvas):
    bounds=(0,0,1200,10);painter=draw_warning_waves(canvas,{},bounds,True,scope=1,now=100.)
    for number in range(1,101):
        when=100.+number/100
        value=panels('左侧','yellow',number,when)
        value.update(panels('右侧','red',number,when,'urgent'))
        draw_warning_waves(canvas,value,bounds,True,scope=1,now=when+.05)
        assert len(canvas.find_withtag(TAG))<=STRIPS*2
        assert len(painter.seen)<=4 and painter.timer=='timer'
    value=panels('左侧','red',101,101.1,'urgent')
    draw_warning_waves(canvas,value,bounds,True,scope=1,now=101.2)
    assert painter.active['左侧'][0]=='red'
    painter.clock=lambda:101.1+DURATION+.01;painter._tick()
    assert not painter.active and not painter.items and painter.timer is None


def test_retained_frame_pool_and_hitboxes_are_untouched(canvas):
    canvas.begin_frame();item=canvas.create_text(5,5,text='地点名称');canvas.end_frame()
    canvas._map_hitboxes=[('original',)];pool=dict(canvas._pool)
    painter=draw_warning_waves(canvas,{},(0,30,800,40),True,now=100.)
    draw_warning_waves(canvas,panels(when=100.1),(0,30,800,40),True,now=100.2)
    assert canvas._pool==pool and canvas._map_hitboxes==[('original',)]
    canvas.begin_frame();canvas.create_text(5,5,text='地点名称');canvas.end_frame()
    assert canvas.itemcget(item,'state')!='hidden'
    assert all(canvas.itemcget(i,'state')!='hidden' for i in canvas.find_withtag(TAG) if canvas.coords(i)[2]>canvas.coords(i)[0])
    clear_warning_waves(canvas)
    assert canvas.find_all()==(item,) and canvas._pool==pool


def test_destroy_cancels_scheduled_callback(canvas):
    painter=draw_warning_waves(canvas,{},(0,0,500,10),True,now=100.)
    draw_warning_waves(canvas,panels(when=100.1),(0,0,500,10),True,now=100.2)
    painter._destroy(NS(widget=canvas))
    assert painter.disposed and painter.timer is None and not painter.active
    assert canvas.after_cancel.called


def test_wave_is_above_map_ground_but_below_enemy_marks_and_composition(canvas):
    canvas.begin_frame()
    ground=canvas.create_rectangle(0,0,500,40,fill='#142128',tags='map_ground')
    marker=canvas.create_polygon(80,10,84,14,80,18,76,14,fill='red',tags='map_enemy')
    label=canvas.create_text(80,24,text='贪婪怪 8',tags='map_enemy_composition')
    canvas.end_frame()
    painter=draw_warning_waves(canvas,{},(0,0,500,32),True,now=100.)
    draw_warning_waves(canvas,panels(when=100.1),(0,0,500,32),True,now=100.2)
    stack=canvas.find_all();wave=canvas.find_withtag(TAG)
    assert stack.index(ground)<min(stack.index(i) for i in wave)
    assert max(stack.index(i) for i in wave)<stack.index(marker)<stack.index(label)
    assert len(canvas._pool)==3


def test_animation_does_not_schedule_after_completion_and_cost_is_bounded(canvas):
    painter=draw_warning_waves(canvas,{},(0,0,2560,14),True,now=100.)
    data=panels(when=100.1);data.update(panels('右侧','red',1,100.1,'urgent'))
    draw_warning_waves(canvas,data,(0,0,2560,14),True,now=100.12)
    ids=canvas.find_withtag(TAG);began=time.perf_counter()
    for index in range(18):painter._paint(100.12+index*.04)
    elapsed=time.perf_counter()-began
    assert canvas.find_withtag(TAG)==ids and len(ids)<=24 and elapsed<.25
    painter.clock=lambda:100.1+DURATION+.01;painter._tick()
    assert painter.timer is None and not painter.items and not painter.active
    count=canvas.after.call_count
    for _ in range(100):draw_warning_waves(canvas,data,(0,0,2560,14),True,now=102.)
    assert canvas.after.call_count==count
