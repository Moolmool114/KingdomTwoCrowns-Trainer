"""R78: automatic, scoped HUD data without losing the existing coverage."""
import copy,ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import tkinter as tk
import pytest
from test_campaign_r77 import garrison_world,identity,context,status
import garrison_reader as guard
from campaign_journal import CampaignJournal
from campaign_presentation import BattlePresentation,display_preferences
from campaign_reader import CampaignReader
from campaign_hud import draw_campaign,place_box,overlap,battle_hit
from hud_support import RetainedHUDCanvas


def event():return dict(serial=1,eligible=True,row=dict(island=3,day=42,peak=23,seconds=81,partial=False,walls={'左侧':81,'右侧':65},breaches=[]))


@pytest.mark.parametrize('value',[None,[],{'battle_mode':'bad','battle_duration':0},{'battle_duration':True},{'battle_duration':'120'}])
def test_display_defaults_cannot_enable_a_feature(value):
    assert display_preferences(value)==dict(battle_mode='button',battle_duration=45)


def test_battle_button_panel_toggles_pin_report_and_reject_old_scene_click():
    p=BattlePresentation();scope=(1,2,3,4)
    assert p.accept(event(),scope,display_preferences({}),now=10)
    original=p.until;token=p.token
    assert p.toggle(token,scope,now=20) and p.expanded
    assert p.toggle(token,scope,now=30) and not p.expanded and p.until==original
    assert p.value(scope,True,now=54)
    assert p.value(scope,True,now=5500)
    p.accept(event(),scope,display_preferences({'battle_mode':'panel'}),now=60)
    assert p.expanded and not p.toggle(token,scope,now=61)
    assert p.value((1,2,4,4),True,now=61) is None


def test_disable_or_unverified_completion_never_opens_report():
    p=BattlePresentation()
    assert not p.accept(dict(event(),eligible=False),(1,),display_preferences({}),now=1)
    assert p.row is None
    p.accept(event(),(1,),display_preferences({}),now=1)
    assert p.value((1,),False,now=2) is None


@pytest.mark.parametrize('phase,global_enemy,daytime,eligible',[
    ({'verified':True,'dangerous':False},False,False,True),
    ({'verified':True,'dangerous':True},False,False,False),
    ({'verified':False,'dangerous':False},False,False,False),
    ({'verified':True,'dangerous':False},True,False,False),
    ({'verified':True,'dangerous':False},False,True,False)])
def test_only_verified_safe_night_and_empty_global_feed_produce_toast(tmp_path,phase,global_enemy,daytime,eligible):
    journal=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=dict(phase,daytime=daytime))
    journal.update(identity(),ctx,status(),battle=True,now=0)
    data=status(())
    if global_enemy:data['navigation']['enemies']=((1000.,False),)
    for n in range(1,8):journal.update(identity(),ctx,data,battle=True,now=n)
    assert bool(journal.completed)==eligible
    if journal.completed:
        assert journal.completed['row']['result']=='夜间交战结束'
        assert 'save' not in journal.completed['row'] and '_night' not in journal.completed['row']


def test_interruption_and_loaded_history_do_not_replay_a_popup(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=dict(verified=True,dangerous=True,daytime=False))
    j.update(identity(),ctx,status(),battle=True,now=0)
    j.stop('切换存档',now=20)
    assert j.completed is None
    data,rev=j.prepared(now=30,force=True);j.write(data,rev)
    loaded=CampaignJournal(tmp_path/'j')
    assert loaded.data['saves'] and loaded.completed is None


def fronts_status():
    return dict(front_walls={'左侧':{'x':-20.},'右侧':{'x':20.}},navigation={'explored_ranges':((-100.,100.),)})


@pytest.fixture
def fronts_world(garrison_world,monkeypatch):
    game,runtime,ident,counts,nums,positions=garrison_world
    original=guard.pointer;roster=guard.roster_items
    monkeypatch.setattr(guard,'pointer',lambda g,r,o,n:44 if o==100 and n=='_walls' else original(g,r,o,n))
    monkeypatch.setattr(guard,'roster_items',lambda g,r,o:(10,11) if o==44 else roster(g,r,o))
    return game,runtime,ident,counts,nums,positions


def test_two_fronts_share_one_pass_and_counts_remain_native_assignments(fronts_world):
    game,runtime,*_=fronts_world;reader=guard.FrontGarrison()
    rows=reader.read(game,runtime,fronts_status(),lambda _:True,now=1)
    assert reader.processed==8
    assert [(r['archers'],r['pikemen'],r['leaders'],r['near_archers'],r['near_pikemen']) for r in rows]==[(2,1,1,2,0),(1,1,0,1,1)]


def test_fronts_unexplored_or_contract_unknown_do_not_read_a_roster(fronts_world,monkeypatch):
    game,runtime,*_=fronts_world;reader=guard.FrontGarrison();data=fronts_status();data['navigation']['explored_ranges']=()
    monkeypatch.setattr(guard,'roster_items',Mock(side_effect=AssertionError('hidden roster')))
    assert reader.read(game,runtime,data,lambda _:True)==()
    assert reader.read(game,object(),data,lambda _:False)==()


def test_front_batch_yields_and_completes_without_publishing_partial_zeros(fronts_world,monkeypatch):
    game,runtime,*_=fronts_world;clock=[0.]
    def perf():clock[0]+=.003;return clock[0]
    monkeypatch.setattr(guard.time,'perf_counter',perf);reader=guard.FrontGarrison();rows=[]
    for n in range(8):rows.append(reader.read(game,runtime,fronts_status(),lambda _:True,now=1+n*.15))
    assert rows[0][0]['loading'] and rows[0][0]['archers'] is None
    assert rows[-1][0]['archers']==2


def test_battle_predicate_is_verified_read_only_and_unknown_is_not_safe(monkeypatch):
    import struct
    from campaign_reader import CONTRACTS
    reader=CampaignReader();reader.contract=Mock(return_value=False)
    game=NS(get_managers_inst=lambda:1,read_ptr=lambda at:10 if at==1+0x38 else 20,read_mem=Mock())
    runtime=NS(class_name=lambda p:'EnemyManager')
    assert reader.battle_phase(game,runtime)['verified'] is False
    game.read_mem.assert_not_called()
    reader.contract.return_value=True
    monkeypatch.setattr('advisor_reader.number',lambda *a:0)
    for attack,flag,danger in ((0,0,False),(1,0,True),(0,1,True)):
        game.read_mem.return_value=struct.pack('<iI B',attack,0,flag)
        assert reader.battle_phase(game,runtime)==dict(verified=True,dangerous=danger,daytime=False)
    assert CONTRACTS['battle_safe'][1]==32


@pytest.mark.parametrize('size',[(1280,720),(1920,1080),(800,600)])
@pytest.mark.parametrize('expanded',[False,True])
def test_hud_layout_avoids_map_clock_wallet_and_warning(ui_root,size,expanded):
    w,h=size;canvas=tk.Canvas(ui_root,width=w,height=h);canvas.pack();ui_root.update_idletasks()
    battle=dict(row=event()['row'],expanded=expanded,token=(1,1),scope=(1,2,3,4))
    blessings=({'name':'工匠祝福','status':'已激活','days':None},{'name':'沙漏','status':'运转中','days':2})
    blocked=((w-310,48,w-12,80),(w-250,220,w-12,304))
    bounds=draw_campaign(canvas,battle,blessings,w,h,'Microsoft YaHei UI',map_height=302,top=92,blocked=blocked)
    assert bounds
    for box in bounds:
        assert box[0]>=0 and box[2]<=w and box[1]>=92 and box[3]<=h-302-32
        assert not any(overlap(box,b) for b in blocked)
    if len(bounds)>1:assert not overlap(bounds[0],bounds[1])
    assert canvas._campaign_battle_hit and battle_hit(NS(canvas=canvas),*canvas._campaign_battle_hit['bounds'][:2])
    before=canvas._campaign_painter.metrics['paints'];items=len(canvas.find_all())
    for _ in range(50):draw_campaign(canvas,battle,blessings,w,h,'Microsoft YaHei UI',map_height=302,top=92,blocked=blocked)
    assert canvas._campaign_painter.metrics['paints']==before and len(canvas.find_all())==items
    draw_campaign(canvas,None,(),w,h,'Microsoft YaHei UI')
    assert canvas._campaign_battle_hit is None
    assert all(canvas.itemcget(i,'state')=='hidden' for i in canvas.find_withtag('campaign_hud'))
    canvas.destroy()


@pytest.mark.parametrize('mode',['panorama','icons','text','real','atlas','classic_combo'])
@pytest.mark.parametrize('health',[False,True])
def test_garrisons_use_existing_map_height_and_survive_health_toggle(ui_root,mode,health):
    from map_clock_hud import draw_navigation,navigation_height
    canvas=RetainedHUDCanvas(ui_root,width=1280,height=900)
    data=dict(bounds=(-100.,100.),player_x=0.,markers=(),front_walls={'左侧':dict(x=-20.,hp=50,peak_max_hp=100),'右侧':dict(x=20.,hp=100,peak_max_hp=100)})
    rows=tuple(dict(side=side,x=x,archers=4,pikemen=1,leaders=1,near_archers=2,near_pikemen=1,near_leaders=1) for side,x in (('左侧',-20.),('右侧',20.)))
    old=navigation_height(1280,mode,1.)
    canvas.begin_frame();draw_navigation(canvas,data,1280,900,'Microsoft YaHei UI',True,False,mode=mode,show_wall_health=health,garrisons=rows);canvas.end_frame()
    assert canvas.find_withtag('campaign_front_garrison')
    assert navigation_height(1280,mode,1.)==old
    canvas.destroy()


def test_archived_r78_added_the_product_name_and_preserved_its_original_sampler():
    archive=Path(__file__).resolve().parents[3]/'version_archives'
    root=next(archive.glob('*_R78_Crownwatch_品牌与HUD情报_*'))/'source'
    before=ast.parse((root/'scratch/session_r78/before/KingdomTrainer.pyw').read_text(encoding='utf8'))
    after=ast.parse((root/'KingdomTrainer.pyw').read_text(encoding='utf8'))
    cls=lambda tree,n:next(v for v in tree.body if isinstance(v,ast.ClassDef) and v.name==n)
    assert ast.dump(cls(before,'ProcessHooker'),include_attributes=False)==ast.dump(cls(after,'ProcessHooker'),include_attributes=False)
    gui=cls(after,'TrainerGUI');header=next(n for n in gui.body if isinstance(n,ast.FunctionDef) and n.name=='setup_header')
    strings=[n.value for n in ast.walk(header) if isinstance(n,ast.Constant) and isinstance(n.value,str)]
    assert '👑 Crownwatch' in strings and '👑 KINGDOM TWO CROWNS' not in strings


def test_native_override_is_not_mistaken_for_two_front_wall_positions(fronts_world,monkeypatch):
    game,runtime,_,_,nums,_=fronts_world;nums[100,'_hasOverrideGuardPosition']=1
    original=guard.pointer
    monkeypatch.setattr(guard,'pointer',lambda g,r,o,n:10 if o==100 and n=='_overrideGuardWall' else original(g,r,o,n))
    rows=guard.FrontGarrison().read(game,runtime,fronts_status(),lambda _:True,now=1)
    assert [r['x'] for r in rows]==[-20.,20.]
    assert rows[0]['archers']==3 and rows[1]['archers']==0


def test_sampling_gap_does_not_popup_an_old_night_after_reopening_hud(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=dict(verified=True,dangerous=True,daytime=False))
    j.update(identity(),ctx,status(),battle=True,now=0)
    j.update(identity(),ctx,status((),feed=False),battle=True,now=1)
    ctx['battle_phase']['dangerous']=False
    for n in range(2,10):j.update(identity(),ctx,status(()),battle=True,now=n)
    assert j.completed is None
    assert j.data['saves'][identity()['key']]['battles'][-1]['partial']


def test_empty_draw_and_previously_closed_hud_do_not_call_tk():
    c=NS(_campaign_painter=NS(visible=False))
    assert draw_campaign(c,None,(),1280,900,'font')==()
    assert draw_campaign(NS(),None,(),1280,900,'font')==()


def test_original_world_items_survive_new_panels_and_canvas_reset(ui_root):
    c=RetainedHUDCanvas(ui_root);row=dict(row=event()['row'],expanded=True,token=(1,1),scope=(1,2,3,4))
    for visible in (True,False,True):
        c.begin_frame();old=c.create_text(20,20,text='original NPC 42',tags='original_npc')
        draw_campaign(c,row if visible else None,(),1280,900,'Microsoft YaHei UI');c.end_frame()
        assert c.itemcget(old,'text')=='original NPC 42' and c.itemcget(old,'state')=='normal'
    c.delete('all')
    c.begin_frame();draw_campaign(c,row,(),1280,900,'Microsoft YaHei UI');c.end_frame()
    assert c._campaign_battle_hit and c.find_withtag('campaign_hud')
    c.destroy()


@pytest.mark.parametrize('language',['zh','en'])
def test_actual_fonts_and_text_stay_inside_panel_at_small_size(ui_root,language):
    import ui_language
    previous=ui_language.current_language();ui_language.set_language(ui_root,language)
    try:
        c=RetainedHUDCanvas(ui_root);row=dict(row=event()['row'],expanded=True,token=(1,1),scope=(1,2,3,4))
        c.begin_frame();bounds=draw_campaign(c,row,(),800,600,'Microsoft YaHei UI',map_height=302,top=92);c.end_frame()
        assert bounds and c._campaign_battle_hit
        box=c._campaign_battle_hit['bounds'];assert box[3]-box[1]==156
        for item in c.find_withtag('campaign_hud'):
            if c.type(item)=='text' and c.itemcget(item,'state')!='hidden':
                b=c.bbox(item)
                assert b[0]>=box[0] and b[2]<=box[2] and b[1]>=box[1] and b[3]<=box[3]
        assert all(abs(f.cget('size'))>=12 for f in c._campaign_fonts.values())
        c.destroy()
    finally:ui_language.set_language(ui_root,previous)
