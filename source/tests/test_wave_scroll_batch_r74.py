"""Routing isolation, exact native draw equivalence and authoritative breach waves."""
import copy
from types import SimpleNamespace as NS
from unittest.mock import Mock
import time
import tkinter as tk
import pytest

from hud_support import RetainedHUDCanvas
from wheel_routing import scroll_at_pointer
from warning_wave import draw_warning_waves,DURATION,TAG
from advisor_model import AdvisorAlerts

def test_wheel_routes_only_inside_own_canvas_and_window(ui_root):
    ui_root.geometry('500x400+20+20');canvas=tk.Canvas(ui_root,height=150);canvas.pack()
    child=tk.Frame(canvas);canvas.create_window(0,0,window=child,anchor='nw')
    label=tk.Label(child,text='main');label.pack()
    top=tk.Toplevel(ui_root);other=tk.Canvas(top);other.pack()
    ui_root.update_idletasks();canvas.yview_scroll=Mock();other.yview_scroll=Mock()
    canvas.winfo_ismapped=lambda:True
    for widget in (other,top,ui_root,None):
        canvas.winfo_containing=Mock(return_value=widget)
        assert scroll_at_pointer(canvas,NS(x_root=25,y_root=25,delta=-120)) is None
    assert not canvas.yview_scroll.called
    canvas.winfo_containing=Mock(return_value=label)
    assert scroll_at_pointer(canvas,NS(x_root=25,y_root=25,delta=-120))=='break'
    canvas.yview_scroll.assert_called_once_with(1,'units');top.destroy();canvas.destroy()

@pytest.mark.parametrize('kind',(tk.Text,tk.Listbox,tk.Spinbox,tk.Scale))
def test_native_controls_do_not_scroll_page_twice(ui_root,kind):
    canvas=tk.Canvas(ui_root);canvas.pack();widget=kind(canvas);widget.pack();ui_root.update_idletasks()
    canvas.winfo_ismapped=lambda:True
    canvas.winfo_containing=lambda *a:widget;canvas.yview_scroll=Mock()
    scroll_at_pointer(canvas,NS(x_root=0,y_root=0,delta=120))
    assert not canvas.yview_scroll.called;canvas.destroy()

def native_snapshot(canvas):
    return tuple((canvas.type(i),canvas.coords(i),{k:canvas.itemcget(i,k) for k in canvas.itemconfigure(i)}) for i in canvas.find_all())

def test_batched_frames_match_immediate_native_items_including_styles_and_stacking(ui_root):
    left=RetainedHUDCanvas(ui_root);right=RetainedHUDCanvas(ui_root)
    for n in range(24):
        left.begin_frame();right.begin_frame();right._in_frame=False
        for i in range(18 if n%3 else 8):
            for c in (left,right):
                rect=c.create_rectangle(i*10+n,20,i*10+n+9,32,fill='green' if n%2 else 'red',tags=('npc','__hud_world'))
                text=c.create_text(i*10+n,16,text='角色 '+str(n),font=('Arial',-12),fill='gold')
                c.tag_lower(rect,text)
                assert c.bbox(text)
        left.end_frame();right.end_frame()
        assert native_snapshot(left)==native_snapshot(right)
    left.delete('all');assert not left._mutations and not left._pool
    left.destroy();right.destroy()

def test_deferred_text_is_tcl_data_not_code_and_queries_flush(ui_root):
    canvas=RetainedHUDCanvas(ui_root)
    canvas.begin_frame();item=canvas.create_text(10,10,text='initial');canvas.end_frame()
    text='[set ::crownwatch_injected 1]; $unsafe \\ \n建筑'
    canvas.begin_frame();canvas.create_text(40,50,text=text,fill='red')
    assert canvas._mutations
    box=canvas.bbox(item)
    assert box and canvas.itemcget(item,'text')==text and not canvas._mutations
    assert canvas.tk.call('info','exists','::crownwatch_injected')==0
    canvas.end_frame();canvas.destroy()

def test_hidden_item_cannot_reappear_from_delayed_previous_frame(ui_root):
    canvas=RetainedHUDCanvas(ui_root)
    canvas.begin_frame();item=canvas.create_text(10,10,text='NPC');canvas.end_frame()
    canvas.begin_frame();canvas.create_text(20,10,text='NPC updated');canvas.delete('all');canvas.end_frame()
    assert not canvas.find_all() and not canvas._mutations
    canvas.begin_frame();item=canvas.create_text(30,10,text='current');canvas.end_frame()
    canvas.begin_frame();canvas.end_frame()
    assert canvas.itemcget(item,'state')=='hidden';canvas.destroy()

def test_new_breach_wave_needs_no_remaining_wall_and_never_creates_warning_card():
    a=AdvisorAlerts();data={'navigation':{'_scope':(1,2)},'front_walls':{'左侧':dict(x=-40.,hp=100.,peak_max_hp=100.,lvl=3)}}
    a.update(data,{}, {'frontline':True},10.)
    a.update(data,{}, {'frontline':True},10.5)
    data['front_walls']={}
    data['breach']=dict(side='左侧',time=time.time(),x=-40.)
    a.update(data,{}, {'frontline':True},11.)
    assert not a.panels and a.wave_panels['左侧']['waves'][0][0]=='black'
    serial=a.event_serial;a.update(data,{}, {'frontline':True},11.4)
    assert a.event_serial==serial
    a.update(data,{}, {'frontline':True},12.6);assert not a.wave_panels


def test_destroyed_outer_wall_can_report_after_the_next_front_is_already_visible():
    a=AdvisorAlerts()
    data={'navigation':{'_scope':(1,2)},'front_walls':{'左侧':dict(x=-40.,hp=50,peak_max_hp=50,lvl=2)}}
    options={'frontline':True}
    a.update(data,{},options,10.)
    data['front_walls']['左侧']=dict(x=-20.,hp=50,peak_max_hp=50,lvl=2)
    a.update(data,{},options,10.5)
    data['breach']=dict(side='左侧',time=time.time(),x=-40.)
    a.update(data,{},options,11.)
    assert a.wave_panels['左侧']['waves'][0][0]=='black'

@pytest.mark.parametrize('reason',('initial','old','manual','disabled','fog','scene'))
def test_stale_hidden_manual_or_initial_breach_is_not_replayed(reason):
    a=AdvisorAlerts();data={'navigation':{'_scope':(1,2)},'front_walls':{}}
    breach=dict(side='右侧',time=time.time(),x=80.)
    if reason=='initial':data['breach']=breach
    a.update(data,{}, {'frontline':True},10.)
    if reason=='old':breach['time']-=12
    if reason=='manual':breach['player_demolition']=True
    if reason=='scene':data['navigation']['_scope']=(1,3)
    if reason=='fog':data['navigation']['_fog_ranges']=((-10,10),)
    data['breach']=breach
    a.update(data,{}, {'frontline':reason!='disabled','map_fog':reason=='fog'},11.)
    assert not a.wave_panels

def test_black_wave_slower_duration_and_cleanup(ui_root,monkeypatch):
    assert DURATION==1.5
    canvas=RetainedHUDCanvas(ui_root);monkeypatch.setattr(canvas,'winfo_ismapped',lambda:True)
    canvas.after=Mock(return_value='wave');canvas.after_cancel=Mock()
    p=draw_warning_waves(canvas,{},(0,0,1000,20),True,scope=1,now=10.)
    rows={'右侧':dict(phase='breach',waves=(('black',1,10.1),))}
    draw_warning_waves(canvas,rows,(0,0,1000,20),True,scope=1,now=10.5)
    assert p.active['右侧'][0]=='black'
    assert {canvas.itemcget(i,'fill') for i in canvas.find_withtag(TAG)}<={'#FF354A','#FFF1F5'}
    assert all(canvas.itemcget(i,'fill')!='#FFF1F5' for i in canvas.find_withtag(TAG))
    p._paint(11.1);assert p.active
    p.clock=lambda:11.61;p._tick();assert not p.items and p.timer is None
    canvas.destroy()

def test_non_front_wall_destruction_does_not_emit_black_wave():
    a=AdvisorAlerts();data={'navigation':{'_scope':(1,2)},'front_walls':{'左侧':dict(x=-100.,hp=100.,peak_max_hp=100.,lvl=3)}}
    a.update(data,{}, {'frontline':True},10.);a.update(data,{}, {'frontline':True},10.5)
    data['breach']=dict(side='左侧',time=time.time(),x=-40.)
    a.update(data,{}, {'frontline':True},11.)
    assert not any(e[0]=='black' for row in a.wave_panels.values() for e in row.get('waves',()))

def test_exact_native_stack_cache_still_detects_external_reordering(ui_root):
    c=RetainedHUDCanvas(ui_root)
    def draw():
        c.begin_frame();text=c.create_text(30,30,text='NPC');bg=c.create_rectangle(10,10,50,50);c.tag_lower(bg,text);c.end_frame()
        return bg,text
    bg,text=draw();assert c.find_all()==(bg,text)
    tk.Canvas.tag_raise(c,bg);assert c.find_all()==(text,bg)
    draw();assert c.find_all()==(bg,text)
    c.destroy()

def test_default_style_cache_is_per_canvas_kind_and_matches_native_defaults(ui_root,monkeypatch):
    c=RetainedHUDCanvas(ui_root);original=tk.Canvas.itemconfigure;queries=[]
    def configure(self,*a,**kw):
        if not kw and len(a)==1:queries.append(a[0])
        return original(self,*a,**kw)
    monkeypatch.setattr(tk.Canvas,'itemconfigure',configure)
    c.begin_frame()
    items=[c.create_text(i*10,20,text='角色',fill='red') for i in range(100)]
    c.end_frame();assert len(queries)==1
    expected={name:spec[3] for name,spec in original(c,items[-1]).items() if len(spec)==5}
    assert all(record[3]==expected for record in c._pool.values())
    c.destroy()
