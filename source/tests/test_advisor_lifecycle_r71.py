"""Independent cross-module lifecycle/geometry audit; never attaches a game."""
import ast
import ctypes
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch,call

import pytest
import tkinter as tk

from advisor_model import AdvisorAlerts
from advisor_ui import AdvisorUI
import advisor_hud
import construction_overlay
from hud_support import RetainedHUDCanvas

ROOT=Path(__file__).resolve().parents[1]


class Top:
    def __init__(self,kind='details'):
        self.current='normal';self.exists=True;self._advisor_kind=kind;self._advisor_size=(370,400)
    def winfo_exists(self):return self.exists
    def state(self):return self.current
    def withdraw(self):self.current='withdrawn'
    def deiconify(self):self.current='normal'
    def geometry(self,value):self.geometry_value=value
    def destroy(self):self.exists=False


class Owner(AdvisorUI):
    def __init__(self):
        self.root=NS(after=Mock(return_value='scheduled'),after_cancel=Mock())
        self.running=True;self._advisor_draining=False
        self._advisor_options={};self._advisor_facts={};self._advisor_future=None
        self._advisor_epoch=0;self._advisor_due=0.;self._advisor_timer=None
        self._advisor_reader=NS(read=Mock(return_value={}))
        self._advisor_alerts=AdvisorAlerts();self._advisor_pending_notices=[]
        self._advisor_window=Top();self._advisor_search=None
        self._advisor_player=NS(get=lambda:'P1');self._advisor_lock_requested=False
        self._advisor_request=None;self._workshop_executor=NS(submit=Mock(return_value=NS(done=lambda:False)))
        self.hooker=NS(h_process=1,pid=100,_process_generation=1,_scene_generation=1)
        self._protected_scene_was_ready=True
        self._hud_options={'hud':True};self._hud_sampling_visible=True;self._hud_pause_hidden=False
        self._hud_window_state=(10,0,0,1280,720)
        self._latest_hud_status={'navigation':{'_scope':(1,2),'player_x':0.}}
        self.overlay=NS(hud_enabled=True,map_master_enabled=True,minimap_enabled=True,
            minimap_mode='panorama',minimap_zoom=1.,minimap_collapsed=False,advisor_frontline={},
            workshop_notice_active=lambda:False)
        self._advisor_update_details=Mock();self._advisor_update_search=Mock()


@pytest.mark.parametrize('reason',('pause','background','hud_off','lost_window','disconnected','loading'))
def test_detail_window_hidden_and_no_query_when_game_context_not_visible(reason):
    owner=Owner();window=owner._advisor_window
    if reason=='pause':owner._hud_pause_hidden=True
    elif reason=='background':owner._hud_sampling_visible=False
    elif reason=='hud_off':owner.overlay.hud_enabled=False;owner._hud_options['hud']=False
    elif reason=='lost_window':owner._hud_window_state=None;owner._latest_hud_status={}
    elif reason=='disconnected':owner.hooker.h_process=0
    elif reason=='loading':owner._protected_scene_was_ready=False
    owner._advisor_pulse()
    assert not window.exists or window.state()=='withdrawn',reason
    assert not owner._workshop_executor.submit.called,reason


def test_all_closed_optional_controls_schedule_no_sampler_or_engine_query():
    owner=Owner();owner._advisor_window=None
    owner._advisor_pulse()
    assert not owner._workshop_executor.submit.called
    assert not owner.root.after.called


def test_search_alone_does_not_query_engine_and_map_switch_closes_it():
    owner=Owner();owner._advisor_window=None;owner._advisor_search=Top('search')
    owner._advisor_pulse()
    assert not owner._workshop_executor.submit.called
    window=owner._advisor_search;owner.overlay.map_master_enabled=False
    owner._advisor_pulse()
    assert not window.exists and owner._advisor_search is None
    assert not owner._advisor_pointer_override
    assert not owner._workshop_executor.submit.called


def test_hidden_historical_single_canvas_does_not_steal_split_list_page_click(monkeypatch):
    hidden=NS(winfo_manager=lambda:'',_viewport_geometry=(0,0,1280,720))
    visible=NS(winfo_manager=lambda:'place',_viewport_geometry=(0,0,1280,360))
    owner=Owner();owner.overlay.canvas=hidden;owner.overlay._split_canvases={1:visible}
    selected=[]
    monkeypatch.setattr(construction_overlay,'construction_list_click',lambda c,x,y:selected.append(c) or True)
    assert owner._advisor_construction_click(130,200)
    assert selected==[visible]


def test_selected_p2_detail_distance_uses_p2_position(ui_root,monkeypatch):
    import ui_language
    monkeypatch.setattr(ui_language,'_locale','zh')
    owner=Owner();owner._advisor_player=NS(get=lambda:'P2')
    owner._advisor_detail_text=tk.Text(ui_root)
    owner._advisor_facts={'detail':dict(name='农庄',x=105.,price=8,currency=0)}
    source={'navigation':{'player_x':0.},'views':[{'player':1,'player_x':0.},{'player':2,'player_x':100.}]}
    try:
        AdvisorUI._advisor_update_details(owner,source)
        text=owner._advisor_detail_text.get('1.0','end')
        assert '→ 5 m' in text and '105 m' not in text
    finally:owner._advisor_detail_text.destroy()


def test_open_search_updates_result_labels_after_language_change(ui_root,monkeypatch):
    import ui_language
    owner=Owner();owner._advisor_query=NS(get=lambda:'')
    owner._advisor_search_rows=();owner._advisor_search_signature=None
    owner._advisor_results=tk.Listbox(ui_root);owner._advisor_search_status=tk.Label(ui_root)
    owner._hud_options={'map_master':True,'minimap':True}
    source={'navigation':dict(bounds=(-100,100),player_x=0.,_scope=(1,2),_targets=((1,'农庄',5.,101),))}
    try:
        monkeypatch.setattr(ui_language,'_locale','zh')
        AdvisorUI._advisor_update_search(owner,source)
        assert '农庄' in owner._advisor_results.get(0)
        monkeypatch.setattr(ui_language,'_locale','en')
        AdvisorUI._advisor_update_search(owner,source)
        assert 'Farm' in owner._advisor_results.get(0) and not ui_language.CJK.search(owner._advisor_results.get(0))
    finally:owner._advisor_results.destroy();owner._advisor_search_status.destroy()


def test_single_tall_construction_name_cannot_cross_map_blocker(ui_root):
    canvas=RetainedHUDCanvas(ui_root,width=640,height=360)
    try:
        blocker=(0,210,640,360)
        construction_overlay.draw_construction_lists(canvas,
            [dict(uid=1,name='雅典娜的阿尔忒弥斯珀耳塞福涅试验改造农庄',x=-20.,percent=40,assigned=1)],
            640,360,'Microsoft YaHei UI',top=100,blocked=(blocker,))
        for bounds in canvas._construction_list_painter.bounds.values():
            assert bounds[3]<=blocker[1] or bounds[1]>=blocker[3]
    finally:canvas.destroy()


def test_collapsed_map_search_control_does_not_cover_original_expand_caption(ui_root):
    from map_clock_hud import draw_navigation,navigation_height
    canvas=RetainedHUDCanvas(ui_root,width=1280,height=720)
    try:
        data=dict(bounds=(-100,100),player_x=0.,_scope=(1,2))
        canvas.begin_frame();draw_navigation(canvas,data,1280,720,'Microsoft YaHei UI',True,False,collapsed=True)
        advisor_hud.draw_search_button(canvas,1280,720,24,'Microsoft YaHei UI',(1,2),True);canvas.end_frame()
        text=next(i for i in canvas.find_all() if canvas.type(i)=='text' and canvas.itemcget(i,'text')=='移动展开')
        box=canvas.bbox(text);hit=canvas._map_hitboxes[-1][:4]
        assert box[2]<=hit[0] or box[0]>=hit[2] or box[3]<=hit[1] or box[1]>=hit[3]
    finally:canvas.destroy()


def test_actual_split_composes_search_hit_in_game_window_coordinates(ui_root):
    from test_split_hud import m,snapshot
    data=snapshot();overlay=m.BossOverlay(ui_root,NS(h_process=1,pid=123,module_base=0,
        get_game_window_rect=lambda:(999,-30000,-30000,1280,901)))
    overlay.integrity_ok=True;overlay.advisor_search_control=True
    try:
        with patch.object(m.user32,'IsIconic',return_value=0),patch.object(m.user32,'GetForegroundWindow',return_value=0):
            overlay.update_overlay(data,{})
        hits=[h for h in overlay.canvas._map_hitboxes if len(h[4])>4 and h[4][4]=='search']
        assert len(hits)==1
        child=overlay._split_canvases[2];dx,dy,width,height=child._viewport_geometry
        local=next(h for h in child._map_hitboxes if len(h[4])>4 and h[4][4]=='search')
        assert hits[0][:4]==(local[0]+dx,local[1]+dy,local[2]+dx,local[3]+dy)
        assert hits[0][1]>=dy and hits[0][3]<=dy+height
    finally:overlay.close()


def test_actual_construction_list_does_not_cover_breach_banner_beside_central_boss(ui_root):
    from test_split_hud import m,snapshot
    data=snapshot();data.pop('views')
    data['on_screen_bosses']=[dict(uid=80,x=0.,name='测试首领',hp=10,max_hp=20)]
    data['breach']=dict(side='左侧',x=-12.,name='城墙',dist=12.,time=time.time())
    data['advisor']={'construction_list':(dict(uid=1,name='农庄',x=-5.,percent=40,assigned=2),)}
    overlay=m.BossOverlay(ui_root,NS(h_process=1,pid=123,module_base=0,
        get_game_window_rect=lambda:(999,-30000,-30000,1024,720)))
    overlay.integrity_ok=True;overlay.stats_hud_enabled=False
    try:
        with patch.object(m.user32,'IsIconic',return_value=0),patch.object(m.user32,'GetForegroundWindow',return_value=0):
            overlay.update_overlay(data,{})
        canvas=overlay.canvas
        banners=[canvas.bbox(i) for i in canvas.find_all() if canvas.type(i)=='rectangle' and
            canvas.itemcget(i,'fill')=='#240B10' and canvas.itemcget(i,'state')!='hidden']
        assert banners
        painter=getattr(canvas,'_construction_list_painter',None)
        for bounds in painter.bounds.values() if painter else ():
            for box in banners:
                assert bounds[2]<=box[0] or bounds[0]>=box[2] or bounds[3]<=box[1] or bounds[1]>=box[3]
    finally:overlay.close()


def test_actual_map_mouse_dispatch_search_never_teleports_on_double_click(monkeypatch):
    # Execute the actual mouse-press branch AST without the perpetual keyboard
    # listener or any Windows/game process. No duplicate routing implementation.
    from test_split_hud import m
    tree=ast.parse((ROOT/'KingdomTrainer.pyw').read_text('utf-8-sig'))
    loop=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='hotkey_listener_loop')
    branch=next(n for n in ast.walk(loop) if isinstance(n,ast.If) and
        ast.unparse(n.test)=='mouse_point is not None')
    parsed=ast.parse('def dispatch(self, last_map_click):\n    mouse_point=(20,20)\n    alt_down=False\n    ctrl_down=False\n')
    parsed.body[0].body.extend((branch,ast.Return(ast.Name('last_map_click',ast.Load()))))
    parsed=ast.fix_missing_locations(parsed)
    monkeypatch.setattr(m.user32,'GetForegroundWindow',lambda:10)
    monkeypatch.setattr(m.user32,'GetWindowThreadProcessId',lambda hwnd,ptr:setattr(ptr._obj,'value',123) or 1)
    def position(ptr):ptr._obj.x=120;ptr._obj.y=220;return 1
    monkeypatch.setattr(m.user32,'GetCursorPos',position)
    target=('map-search','搜索地点',0,0,'search');scope=(1,2)
    canvas=NS(_map_hitboxes=((5,5,35,35,target,scope),),_map_details=())
    owner=NS(overlay=NS(hud_enabled=True,is_visible=True,minimap_enabled=True,map_popup=None,canvas=canvas),
        hooker=NS(pid=123),_hud_window_state=(10,100,200,1280,720),
        _advisor_construction_click=Mock(return_value=False),queue_advisor_action=Mock(),
        map_teleport_action=Mock())
    owner.root=NS(after=lambda delay,callback:callback())
    namespace=dict(m.__dict__);exec(compile(parsed,'actual_mouse_dispatch','exec'),namespace)
    last=(time.monotonic(),20,20,(900,'城墙',0,500),scope)
    assert namespace['dispatch'](owner,last) is None
    assert namespace['dispatch'](owner,last) is None
    # R72 routes explicit HUD input through the scene-scoped dispatcher. Two
    # clicks remain search actions; neither click can enter teleport handling.
    assert owner.queue_advisor_action.call_args_list==[call('search'),call('search')]
    assert not owner.map_teleport_action.called
