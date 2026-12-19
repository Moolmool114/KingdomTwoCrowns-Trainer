"""Actual paint reuse, bounded publication, demand timing and separate warning UI."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import copy
import tkinter as tk
import pytest
import advisor_model as model
from advisor_overlay import draw_frontline
from hud_support import RetainedHUDCanvas
from map_clock_hud import MapClockSnapshot,draw_navigation

@pytest.fixture(scope='module')
def root(ui_root):
    return ui_root

@pytest.fixture
def canvas(root):
    value=RetainedHUDCanvas(root,width=1280,height=900)
    yield value
    value.destroy()

def test_restack_preserves_exact_visible_order_for_reappearance_and_reordered_groups(canvas):
    import random
    for n in range(36):canvas.create_text(20+n,30,text=str(n))
    # This footer is drawn outside the regular cursor, as in the real map.
    fragment='footer'
    members=tuple(tk.Canvas._create(canvas,'text',(100+n*20,50),dict(text='物资',tags=fragment)) for n in range(3))
    canvas._pool[('footer',0)]=[fragment,(),{'state':'normal'},{}]
    keys=list(canvas._pool);rng=random.Random(69)
    for frame in range(80):
        desired=rng.sample(keys,rng.randrange(1,len(keys)+1));canvas._order=desired;canvas._used=set(desired)
        for key in desired:
            tk.Canvas.itemconfigure(canvas,canvas._pool[key][0],state='normal');canvas._pool[key][2]['state']='normal'
        canvas.end_frame()
        owner={item:key for key in desired for item in ((canvas._pool[key][0],) if key!=('footer',0) else members)}
        actual=[owner[item] for item in canvas.find_all() if item in owner]
        collapsed=[key for n,key in enumerate(actual) if not n or key!=actual[n-1]]
        assert collapsed==desired
        assert all(canvas.itemcget(item,'state')=='normal' for item in owner)

def test_citizen_departure_never_raises_unchanged_map_items(canvas,monkeypatch):
    rows=[];raise_original=tk.Canvas.tag_raise
    def raised(self,item,above=None):
        rows.append(item)
        return raise_original(self,item,above) if above is not None else raise_original(self,item)
    monkeypatch.setattr(tk.Canvas,'tag_raise',raised)
    nav=dict(bounds=(-100,100),player_x=0.,markers=(('农庄',10,'#D9C18A'),),_targets=((1,'农庄',10,101),),_scope=(1,2))
    for n in (4,3,4,1,0,4):
        canvas.begin_frame()
        for i in range(n):canvas.create_rectangle(20+i*90,100,70+i*90,106,fill='green')
        draw_navigation(canvas,nav,1280,900,'Arial',True,False)
        map_items={r[0] for key,r in canvas._pool.items() if len(key)==3 and key[0]=='navigation'}
        rows.clear();canvas.end_frame()
        assert not map_items.intersection(rows)
        assert canvas._map_hitboxes and all(canvas.itemcget(item,'state')=='normal' for item in map_items)

def test_unchanged_notice_background_is_not_lowered_and_repainted_each_frame(canvas,monkeypatch):
    lowered=[];original=tk.Canvas.tag_lower
    def lower(self,item,below=None):
        lowered.append(item)
        return original(self,item,below) if below is not None else original(self,item)
    monkeypatch.setattr(tk.Canvas,'tag_lower',lower)
    for i in range(20):
        canvas.begin_frame();text=canvas.create_text(300,50,text='功能已开启')
        panel=canvas.create_rectangle(200,30,400,70,fill='black');canvas.tag_lower(panel,text)
        canvas.end_frame()
        visible=[item for item in canvas.find_all() if item in (panel,text)]
        assert visible==[panel,text]
    assert len(lowered)==1
    canvas.tag_lower(text,panel)
    assert len(lowered)==2 and canvas.find_all()[:2]==(text,panel)

@pytest.mark.parametrize('mode',('panorama','icons','text','real','atlas','classic_combo'))
def test_world_population_changes_do_not_repaint_or_hide_unchanged_map(canvas,mode,monkeypatch):
    import map_clock_hud as maps
    nav=dict(bounds=(-100,100),player_x=0.,markers=(('农庄',10,'#D9C18A'),),_targets=((1,'农庄',10,101),),_scope=(1,2))
    original=maps._draw_navigation_frame;calls=[]
    monkeypatch.setattr(maps,'_draw_navigation_frame',lambda *a,**kw:(calls.append(1),original(*a,**kw))[1])
    boxes=None
    for n in (1,4,2,0,7,1):
        canvas.begin_frame()
        for i in range(n):canvas.create_text(50+i*10,50,text='NPC')
        draw_navigation(canvas,nav,1280,900,'Microsoft YaHei UI',True,False,mode=mode)
        canvas.end_frame()
        assert canvas._map_hitboxes
        if boxes is None:boxes=copy.deepcopy(canvas._map_hitboxes)
        assert canvas._map_hitboxes==boxes
        visible=[r for key,r in canvas._pool.items() if len(key)==3 and key[0]=='navigation']
        assert visible and all(canvas.itemcget(r[0],'state')!='hidden' for r in visible)
    assert len(calls)==1
    canvas.begin_frame();canvas.end_frame()
    canvas._map_hitboxes=[]
    canvas.begin_frame();draw_navigation(canvas,nav,1280,900,'Microsoft YaHei UI',True,False,mode=mode);canvas.end_frame()
    assert canvas._map_hitboxes==boxes and len(calls)==1

def test_map_reuse_does_not_freeze_two_players_fog_filter_or_real_camera(canvas,monkeypatch):
    import map_clock_hud as maps
    original=maps._draw_navigation_frame;calls=[]
    monkeypatch.setattr(maps,'_draw_navigation_frame',lambda *a,**kw:(calls.append(1),original(*a,**kw))[1])
    data=dict(bounds=(-100,100),player_x=0.,markers=(),_scope=(1,2),players=((1,0.),))
    for x in (0.,1.,2.):
        canvas.begin_frame();draw_navigation(canvas,dict(data,cam_x=x,camera_views=((1,x,40),)),1280,900,'Arial',True,False);canvas.end_frame()
    # R176: camera moves do not move the static overview map.
    assert len(calls)==1
    for x in (0.,1.):
        canvas.begin_frame();draw_navigation(canvas,dict(data,players=((1,0.),(2,x))),1280,900,'Arial',True,False);canvas.end_frame()
    assert len(calls)==3
    for x in (0.,1.):
        canvas.begin_frame();draw_navigation(canvas,dict(data,camera_views=((1,x,40),)),1280,900,'Arial',True,False,mode='real');canvas.end_frame()
    assert len(calls)==5

def test_power_off_releases_images_and_reopening_rebuilds_every_map_image(canvas,monkeypatch):
    import map_clock_hud as maps
    from map_power import clear_map_display
    original=maps._draw_navigation_frame;calls=[]
    monkeypatch.setattr(maps,'_draw_navigation_frame',lambda *a,**kw:(calls.append(1),original(*a,**kw))[1])
    nav=dict(bounds=(-100,100),player_x=0.,markers=(('农庄',10,'#D9C18A'),),_targets=((1,'农庄',10,101),),_scope=(1,2))
    for _ in range(2):
        canvas.begin_frame();draw_navigation(canvas,nav,1280,900,'Arial',True,False);canvas.end_frame()
        assert canvas._map_hitboxes
        clear_map_display(NS(canvas=canvas))
        assert not canvas._map_hitboxes and 'navigation' not in canvas._section_cache
    assert len(calls)==2

def test_partial_roster_is_not_published_and_all_original_fields_commit_together(monkeypatch):
    snap=MapClockSnapshot(None);snap.markers=('old',);snap.targets=('old_target',);snap.scan_budget_ms=.001
    def builder(self,*args):
        self.markers=('new',);yield
        self.targets=('new_target',);yield
    monkeypatch.setattr(MapClockSnapshot,'_scan_map_roster',builder)
    tick=iter(i*.01 for i in range(100))
    monkeypatch.setattr('time.perf_counter',lambda:next(tick))
    snap._advance_map_roster(None,1,2,(1,2))
    assert snap.markers==('old',) and snap.targets==('old_target',)
    snap._advance_map_roster(None,1,2,(1,2))
    assert snap.markers==('old',)
    snap._advance_map_roster(None,1,2,(1,2))
    assert snap.markers==('new',) and snap.targets==('new_target',)

def staff_status(idle=0,recruits=2):
    return dict(_projection_process=(1,2),stats=dict(citizens=idle),navigation=dict(_scope=(1,2),bounds=(-100,100),
        camp_counts=((20,recruits),),shop_stocks=((1,'bow',0),(2,'hammer',0))))

def test_tool_tips_wait_for_demand_daylight_settling_and_no_repeat():
    alerts=model.AdvisorAlerts();opts={'staff':True};facts={'daytime':True}
    for now in (0,3,8,15):assert not alerts.update(staff_status(),facts,opts,now)
    assert not alerts.update(staff_status(idle=1),facts,opts,16)
    assert not alerts.update(staff_status(idle=1),facts,opts,18)
    assert len(alerts.update(staff_status(idle=1),facts,opts,20))==2
    assert not alerts.update(staff_status(idle=1),facts,opts,21)
    assert not alerts.update(staff_status(idle=1),{'daytime':False},opts,22)
    assert not alerts.update(staff_status(idle=1),facts,opts,23)

def test_recruitment_can_trigger_empty_tool_tip_after_last_camp_member_leaves():
    alerts=model.AdvisorAlerts();opts={'staff':True};facts={'daytime':True}
    alerts.update(staff_status(recruits=1),facts,opts,0)
    assert not alerts.update(staff_status(recruits=0),facts,opts,8)
    assert len(alerts.update(staff_status(recruits=0),facts,opts,12))==2

def test_warning_panels_use_matching_screen_edges_and_bounded_items(canvas):
    from tests.test_advisor_r68 import wall_status
    alerts=model.AdvisorAlerts();status=wall_status();opts={'frontline':True}
    status['front_walls']['右侧']=dict(x=20.,hp=80,peak_max_hp=100,lvl=3)
    status['navigation']['enemies']+=((30.,False),)
    alerts.update(status,{},opts,0);alerts.update(status,{},opts,1)
    assert set(alerts.panels)=={'左侧','右侧'}
    for _ in range(100):draw_frontline(canvas,alerts.panels,1280,900,'Arial')
    painter=canvas._advisor_frontline_painter
    assert len(canvas.find_withtag('advisor_frontline'))==18
    assert canvas.bbox(painter.items['左侧','body'])[2]<400
    assert canvas.bbox(painter.items['右侧','body'])[0]>880
    old=len(canvas.find_all());painter.paint();assert len(canvas.find_all())==old
    draw_frontline(canvas,{},1280,900,'Arial')
    assert all(canvas.itemcget(i,'state')=='hidden' for i in canvas.find_withtag('advisor_frontline'))

def test_construction_is_not_an_hp_record_and_keeps_world_positions():
    frame=dict(cam_min_x=-20.,cam_w=40.,advisor={'construction':(dict(uid=1,name='农庄',x=10.,percent=42),dict(uid=2,name='箭塔',x=50.,percent=30))})
    rows=model.construction_rows(frame,1000)
    assert len(rows)==1 and rows[0]['sx']==750 and 'hp' not in rows[0]
    assert not model.construction_rows(dict(frame,cam_w=0),1000)

@pytest.mark.parametrize('clock,stamina,cost,deadline,active,expected',[(11,.5,.3,10,0,True),(10,.5,.3,10,0,False),
    (11,.2,.3,10,0,False),(11,.5,.3,10,1,False),(None,.5,.3,10,0,None)])
def test_skill_ready_formula_matches_verified_getter_without_boxed_native_call(monkeypatch,clock,stamina,cost,deadline,active,expected):
    import advisor_reader as reader
    monkeypatch.setattr(reader,'verified_method',Mock())
    monkeypatch.setattr(reader,'pointer',lambda *a:200)
    values={'<Stamina>k__BackingField':stamina,'_staminaCost':cost,'_nextActivationTime':deadline,'_isAbilityActive':active}
    monkeypatch.setattr(reader,'number',lambda g,r,o,name,*a:values[name])
    game=NS();runtime=NS(managed_info=Mock(side_effect=AssertionError('periodic boxed invocation')))
    assert reader.skill_readiness(game,runtime,100,clock) is expected

def test_role_tally_is_bounded_commits_all_roles_and_resets_scene(monkeypatch):
    import struct
    from hud_support import RoleTally
    roster=list(range(100,140))
    raw=b''.join(struct.pack('<iiQ',1,0,p) for p in roster)
    reader=NS(pid=1,_scene_generation=1,read_ptr=lambda at:500 if at==18+0x18 else at+10,
        read_int=lambda at:len(roster),read_mem=lambda at,n:raw,npc_role=Mock(side_effect=lambda obj,go:'worker' if obj%2 else 'citizen'))
    ticks=iter(i*.0004 for i in range(1000));monkeypatch.setattr('time.perf_counter',lambda:next(ticks))
    service=RoleTally()
    for i in range(40):
        before=reader.npc_role.call_count;value=service.read(reader,18,0.)
        assert reader.npc_role.call_count-before<=16
        if value is not None:break
    assert value==dict(worker=20,citizen=20) and reader.npc_role.call_count==40
    assert service.read(reader,18,.5)==value and reader.npc_role.call_count==40
    reader._scene_generation=2
    assert service.read(reader,18,.5) is None

def test_shared_clock_uses_rva_and_one_float_query_not_absolute_address(monkeypatch):
    import ctypes as C
    import advisor_reader as reader
    assert_contract = Mock(return_value=True)
    monkeypatch.setattr(reader,'matches_hud_contract',assert_contract)
    calls=[]
    def get_float(rva,obj,result):
        calls.append((rva,obj));C.cast(result,C.POINTER(C.c_float))[0]=123.;return 1
    runtime=NS(base=0x180000000,read=lambda *a:b'code',check_scene=Mock(),core=NS(Core_CallMainThreadGetFloat=get_float))
    assert reader.skill_clock(NS(pid=1),runtime)==123.
    assert calls==[(0x2E37C70,0)] and runtime.check_scene.call_count==2
    assert_contract.assert_called_once()
