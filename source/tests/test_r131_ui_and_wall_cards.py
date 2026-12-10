"""R131 regression cases for input order, eager pages, and exact wall identities."""
from dataclasses import replace
from types import SimpleNamespace as NS
import tkinter as tk
from unittest.mock import Mock

import pytest

from advisor_hud import SearchHotspot, SearchResults, make_window, move_window, show_window
from building_card_hud import DEFAULT_CARD_OPTIONS, card_options, draw_ridge_cards
from building_card_styles import CardAppearance, SKINS
from context_hud import building_cards
from crownwatch_ui.layout import Layout, SECTIONS, TAB_LABELS
from crownwatch_ui.window_registry import new_page, prepare, show_page, when_opened
from crownwatch_ui.workspace_model import clean
from crownwatch_ui.building_preview import FONT, gallery_sample
from garrison_reader import WallCardRoster
from hud_launcher import HudLauncher, HEIGHT, WIDTH, rail_position
from standalone_runtime import drain_ui, init_ui_dispatch, post_game_ui, post_ui
from test_window_input_r126 import pump


def test_tab_migration_keeps_fold_ids_and_the_old_hud_button_order():
    pages={name:tuple(row[0] for row in specs) for name,specs in SECTIONS.items()}
    assert tuple(TAB_LABELS)==('general','overlays','campaign','challenge','devtools')
    assert pages['overlays']==('hud','intelligence','navigation','wheel')
    assert not set(pages['general']) & set(pages['overlays'])
    group='overlays/hud/flow/a02'
    old={'schema':1,'pages':{'general':{'columns':2,'blocks':[
        {'id':'navigation','lane':1,'span':1},{'id':'hud','lane':0,'span':2},
        {'id':'speed','lane':1,'span':1}]}},'groups':{'general/hud/flow/a02':['b','a']}}
    migrated=clean(old,pages,{group:('a','b','c')})
    assert [b['id'] for b in migrated['pages']['overlays']['blocks']]==['navigation','hud','intelligence','wheel']
    assert migrated['pages']['overlays']['blocks'][0]['lane']==1
    assert migrated['pages']['general']['blocks'][0]['id']=='speed'
    assert migrated['groups'][group]==['b','a','c']


def test_user_input_precedes_coalesced_status_in_fifo_order(monkeypatch):
    monkeypatch.setattr('crownwatch_ui.idle_work.input_waiting',lambda:False)
    owner=NS(game=None,hooker=NS(pid=180),running=True)
    init_ui_dispatch(owner)
    seen=[]
    post_ui(owner,lambda:seen.append('old'),latest='hud_status')
    post_game_ui(owner,lambda:seen.append('zoom'))
    post_ui(owner,lambda:seen.append('F11'),priority=True)
    post_game_ui(owner,lambda:seen.append('details'))
    post_ui(owner,lambda:seen.append('current'),latest='hud_status')
    assert not drain_ui(owner)
    assert seen==['zoom','F11','details','current']


def test_prepared_tool_stays_withdrawn_until_opened_and_activates_once(ui_root):
    owner=NS(root=ui_root)
    events=[]
    def build():
        top=new_page(ui_root)
        tk.Entry(top).pack()
        when_opened(top,lambda:events.append(top.state()))
        return top
    top=prepare(owner,build)
    try:
        ui_root.update()
        assert top.state()=='withdrawn' and top._cw_warmed and not events
        assert show_page(top) is top and show_page(top) is top
        assert events==['normal'] and len(top.winfo_children())==1
    finally:
        top.destroy()


def test_interactive_scroll_advances_an_already_queued_view():
    window = NS(after_idle=Mock(return_value='idle'), after=Mock(return_value='interactive'), after_cancel=Mock())
    ui = NS(window=window, page=object(), view_job=None, place_view=Mock())
    Layout.queue_view(ui)
    Layout.queue_view(ui, interactive=True)
    Layout.queue_view(ui, interactive=True)
    Layout.queue_view(ui)
    window.after_idle.assert_called_once_with(ui.place_view)
    window.after_cancel.assert_called_once_with('idle')
    window.after.assert_called_once_with(0, ui.place_view)
    assert ui.view_job == 'interactive'


def test_open_tool_refresh_yields_to_pending_input_and_skips_a_hidden_window(monkeypatch):
    calls, callbacks = [], []
    root = NS(after=lambda delay, callback:callbacks.append(callback) or len(callbacks))
    status, input_pending = ['normal'], [True]
    top = NS(_root=lambda:root, winfo_exists=lambda:True, state=lambda:status[0])
    monkeypatch.setattr('crownwatch_ui.idle_work.input_waiting', lambda:input_pending[0])
    when_opened(top, lambda:calls.append('refresh'), after_paint=True, repeat=True)
    shown, = top._cw_show_tasks
    shown()
    assert len(callbacks) == 1
    callbacks.pop(0)()
    assert not calls and len(callbacks) == 1
    input_pending[0] = False
    callbacks.pop(0)()
    assert calls == ['refresh']
    shown()
    status[0] = 'withdrawn'
    callbacks.pop(0)()
    assert calls == ['refresh']


def test_map_search_accepts_immediate_keystroke_and_keeps_real_result_rows(ui_root):
    owner=NS(root=ui_root,_hud_window_state=(44,10,20,1280,820),_advisor_map_height=260)
    top=make_window(owner,'地点搜索',lambda:None)
    entry=tk.Entry(top)
    entry.pack(fill='x')
    results=SearchResults(top)
    results.pack(fill='both',expand=True)
    try:
        show_window(top,entry)
        assert pump(ui_root,lambda:top.focus_lastfor() is entry)
        entry.event_generate('<KeyPress>',keysym='f')
        ui_root.update()
        assert entry.get()=='f'
        data=({'name':'农庄','direction':'→ 15 m'},{'name':'城墙','direction':'← 3 m'})
        results.set_rows(data)
        ui_root.update()
        draws=results._render_count
        selection=Mock()
        results.bind('<<ListboxSelect>>',selection)
        results.event_generate('<Button-1>',x=28,y=57)
        ui_root.update()
        assert results.curselection()==(1,) and selection.call_count==1
        move_window(top,owner._hud_window_state,260)
        assert results._render_count==draws
    finally:
        top.destroy()


def test_launcher_is_clickable_while_game_owns_the_foreground(ui_root):
    from ctypes.wintypes import POINT
    from test_single_screen_r127 import hwnd, m
    game,trainer=tk.Toplevel(ui_root),tk.Toplevel(ui_root)
    game.geometry('900x590+22+35')
    trainer.geometry('400x310+200+72')
    done=Mock()
    launcher=HudLauncher(trainer,m.user32,done)
    assert rail_position(900,590,250,(200,309,610,331))==(613,309)
    try:
        ui_root.update()
        rect=(hwnd(game),game.winfo_rootx(),game.winfo_rooty(),900,590)
        launcher.sync(rect,rect[0],True,(613,309),'norse_lands')
        ui_root.update()
        assert trainer.state()=='normal' and launcher.window.state()=='normal'
        assert (launcher.window.winfo_width(),launcher.window.winfo_height())==(WIDTH,HEIGHT)
        assert (launcher.window.winfo_rootx(),launcher.window.winfo_rooty())==(rect[1]+613,rect[2]+309)
        target=m.user32.WindowFromPoint(POINT(rect[1]+625,rect[2]+321))
        assert m.user32.GetAncestor(target,2)==launcher.hwnd
        launcher.art.event_generate('<ButtonRelease-1>',x=12,y=12)
        ui_root.update()
        assert launcher.window.state()=='withdrawn' and done.call_count==1
        launcher.sync(rect,hwnd(trainer),True)
        assert launcher.window.state()=='withdrawn'
    finally:
        launcher.close()
        trainer.destroy()
        game.destroy()


def test_map_magnifier_has_its_own_clickable_pixel_region(ui_root):
    from ctypes.wintypes import POINT
    from test_single_screen_r127 import hwnd, m
    game=tk.Toplevel(ui_root)
    game.geometry('780x510+22+31')
    hit=SearchHotspot(m.user32)
    try:
        ui_root.update()
        rect=(hwnd(game),game.winfo_rootx(),game.winfo_rooty(),780,510)
        frame=NS(_map_hitboxes=((728,220,758,248,('id','search',0,0,'search'),(2,3)),))
        hit.sync(rect,rect[0],frame,(2,3))
        ui_root.update()
        def target(x,y):
            return m.user32.GetAncestor(m.user32.WindowFromPoint(POINT(rect[1]+x,rect[2]+y)),2)
        assert target(744,234)==hit.hwnd and target(705,232)==rect[0]
        assert hit.window_for(rect[0])==hit.hwnd and hit.window_for(0) is None
        assert m.user32.GetWindowLongW(hit.hwnd,-20)&0x08000000
        hit.sync(rect,rect[0],frame,(2,4))
        ui_root.update()
        assert target(744,234)==rect[0] and not m.user32.IsWindowVisible(hit.hwnd)
        assert hit.window_for(rect[0]) is None
    finally:
        hit.close()
        game.destroy()


def test_wall_card_uses_one_bounded_assignment_walk_and_drops_old_scene(monkeypatch):
    reader=WallCardRoster()
    game=NS(pid=40,_scene_generation=2,get_managers_inst=lambda:1,
            read_ptr=lambda addr:{1016:91,2016:92}.get(addr,100),
            get_transform_x=lambda obj:11. if obj==1 else 60.)
    status={'on_screen_structures':[
        dict(uid=1000,_native=91,x=10.,hp=200,type='wall'),
        dict(uid=2000,_native=92,x=30.,hp=200,type='wall')]}
    monkeypatch.setattr('garrison_reader.native_site',lambda game,obj:(obj+20,game._scene_generation))
    monkeypatch.setattr('garrison_reader.guard_mapping',lambda *_:{-1:1020,1:2020})
    monkeypatch.setattr(reader,'roster',lambda *_:(('archers',1),('archers',2),('pikemen',3)))
    monkeypatch.setattr('garrison_reader.assigned_target',lambda g,r,obj,role,m:1020 if obj<3 else 2020)
    crews=reader.read(game,None,status,lambda _:True,now=10.)
    assert crews[(1000,91)]['near_archers']==1 and crews[(1000,91)]['archers']==2
    assert crews[(2000,92)]['pikemen']==1 and crews[(2000,92)]['near_pikemen']==0
    walls=building_cards({},status['on_screen_structures'],garrisons=crews)
    assert [w['garrison'] for w in walls]==list(crews.values())
    assert not building_cards({},[dict(status['on_screen_structures'][0],_native=95)],garrisons=crews)
    game._scene_generation+=1
    assert reader.read(game,None,status,lambda _:False,now=10.1)=={}


@pytest.mark.parametrize('skin',tuple(SKINS))
def test_crew_is_opt_in_and_fits_the_existing_card_styles(ui_root,skin):
    canvas=tk.Canvas(ui_root,width=900,height=330)
    appearance=CardAppearance(skin,next(iter(SKINS[skin].materials)))
    options=replace(DEFAULT_CARD_OPTIONS,appearance=appearance)
    status=dict(cam_min_x=-16.,cam_w=32.,_terrain_band=(.19,.93),player=1)
    sample=gallery_sample('combined')
    try:
        _,without=draw_ridge_cards(canvas,status,(sample,),900,330,307,FONT,1.,'medieval',options)
        canvas.delete('all')
        enabled=replace(options,fields=options.fields|{'garrison'},opacity=0)
        _,with_crew=draw_ridge_cards(canvas,status,(sample,),900,330,307,FONT,1.,'medieval',enabled)
        assert len(without)==len(with_crew)==1
        assert with_crew[0][3]-with_crew[0][1]>without[0][3]-without[0][1]
        assert with_crew[0][2]<=900 and with_crew[0][3]<=330
        assert card_options(enabled.preference())==enabled
        assert len(getattr(canvas,'_wall_crew_photos',{}))<=36
    finally:
        canvas.destroy()
