"""Coverage, power boundaries, restoration, main-thread failure and snow semantics."""
import math,struct,threading,types
import pytest
import map_units
from basic_actions import BasicActions,WorkshopUnavailable
from map_discovery import disclose_navigation
from runtime_diagnostics import RuntimeDiagnostics,record_map_teleport
from workshop_runtime import WorkshopRuntime

NS=types.SimpleNamespace

class UnitWorld:
    def __init__(self):
        self.calls=0;self.ptrs={};self.ints={};self.names={};self.positions={};self.identities={}
        self.roles={};self.klass=0x100000;self.kingdom=0x200000
        self.fields={'_workers':0x300,'_farmers':0x308}
        self.add_list('_workers',0x300000,0x400000,[])
        self.add_list('_farmers',0x500000,0x600000,[])
    def read_ptr(self,a):self.calls+=1;return self.ptrs.get(a,0)
    def read_int(self,a):self.calls+=1;return self.ints.get(a,0)
    def read_mem(self,a,n):self.calls+=1;return b''.join(struct.pack('<Q',self.ptrs.get(a+i,0)) for i in range(0,n,8))
    def get_transform_x(self,a):self.calls+=1;return self.positions.get(a)
    def add_list(self,field,obj,array,members):
        self.ptrs[self.kingdom+self.fields[field]]=obj;self.ptrs[obj+0x10]=array
        self.ints[obj+0x18]=len(members);self.roles[obj]='List`1'
        for i,member in enumerate(members):self.ptrs[array+0x20+i*8]=member
    def actor(self,obj,klass,name,x,scene=4,active=True,parent=0):
        self.ptrs[obj]=klass;self.ptrs[klass+0x10]=klass+0x1000;self.names[klass+0x1000]=name
        self.ptrs[obj+0x10]=obj+0x10000000 if active else 0
        self.ptrs[klass+0x58]=parent;self.positions[obj]=x
        self.identities[obj]=(obj+10,scene,name,b'') if active else None
    def runtime(self):return NS(fields=lambda obj:self.fields,class_name=lambda obj:self.roles.get(obj,''),text=lambda addr:self.names.get(addr,''))
    def read(self,reader,**kw):return reader.read(self,self.runtime(),self.kingdom,(-100,100),4,(1,2,3),**kw)

def world(monkeypatch):
    g=UnitWorld();monkeypatch.setattr(map_units,'native_site',lambda g,obj:g.identities.get(obj));return g

def test_both_toggles_off_never_touch_game_or_metadata():
    class NoRead:
        def __getattr__(self,key):pytest.fail('disabled read: '+key)
    reader=map_units.MapUnitSnapshot()
    for _ in range(100):assert reader.read(NoRead(),NoRead(),1,(-2,2),4,(1,2),now=1)==()
    assert not reader.types and reader.latest==()

def test_roles_are_independent_with_live_scene_identity_filter(monkeypatch):
    g=world(monkeypatch)
    g.actor(100,10000,'Worker',-10);g.actor(200,20000,'Farmer',10)
    g.actor(300,30000,'Greed',12);g.actor(400,40000,'Worker',15,scene=99)
    g.actor(500,50000,'Worker',20,active=False);g.actor(600,60000,'Worker',float('nan'))
    g.actor(700,70000,'Worker',200)
    g.add_list('_workers',0x300000,0x400000,[100,300,400,500,600,700])
    g.add_list('_farmers',0x500000,0x600000,[200])
    reader=map_units.MapUnitSnapshot()
    assert g.read(reader,workers=True,now=1)==((-10,'worker',100),)
    assert g.read(reader,farmers=True,now=1.01)==((10,'farmer',200),)
    assert g.read(reader,workers=True,farmers=True,now=1.02)==((-10,'worker',100),(10,'farmer',200))

def test_subclass_dedup_cache_cadence_and_map_transition(monkeypatch):
    g=world(monkeypatch);g.actor(100,10000,'Worker',-10)
    g.actor(200,20000,'Farmer',10);g.actor(300,30000,'SpecialFarmer',15,parent=20000)
    g.add_list('_workers',0x300000,0x400000,[100,100])
    g.add_list('_farmers',0x500000,0x600000,[200,300])
    reader=map_units.MapUnitSnapshot();first=g.read(reader,workers=True,farmers=True,now=1);before=g.calls
    assert len(first)==3 and g.read(reader,workers=True,farmers=True,now=1.05) is first and g.calls==before
    g.positions[100]=-20;assert g.read(reader,workers=True,farmers=True,now=1.09)[0][0]==-20
    assert reader.due==1.25  # Positions update without rescanning the roster.
    assert reader.read(g,g.runtime(),g.kingdom,(-100,100),4,(9,8,7),workers=True,now=1.26)==((-20,'worker',100),)
    assert reader.scope==(9,8,7)
    assert reader.read(g,g.runtime(),g.kingdom,None,4,(9,8,7),workers=True,now=1.27)==() and not reader.types

def test_map_off_clears_previous_positions_without_any_further_read(monkeypatch):
    g=world(monkeypatch);g.actor(100,10000,'Worker',0);g.add_list('_workers',0x300000,0x400000,[100])
    r=map_units.MapUnitSnapshot();assert g.read(r,workers=True,now=1)
    before=g.calls;assert not g.read(r,now=2) and g.calls==before and not r.types

def test_type_cache_stays_bounded_without_dropping_valid_actors(monkeypatch):
    g=world(monkeypatch);actors=[]
    for i in range(140):
        obj=0x1000000+i*0x100;klass=0x2000000+i*0x10000
        g.actor(obj,klass,'Worker',i/10);actors.append(obj)
    g.add_list('_workers',0x300000,0x400000,actors)
    reader=map_units.MapUnitSnapshot();assert len(g.read(reader,workers=True,now=1))==140
    assert len(reader.types)==128 and len(g.read(reader,workers=True,now=2))==140

def test_map_power_releases_unit_images_but_preserves_world_items(ui_root):
    from hud_support import RetainedHUDCanvas
    from map_power import clear_map_display
    c=RetainedHUDCanvas(ui_root)
    try:
        c.begin_frame();bar=c.create_rectangle(1,1,40,5,fill='green',tags='world_health')
        map_units.draw_map_units(c,((0,'worker',1),(5,'farmer',2)),lambda x:100+x,-10,10,10,100)
        c.end_frame();images=[str(image) for image in c._map_unit_sprites.values()]
        clear_map_display(NS(canvas=c,_split_canvases={}))
        assert c.itemcget(bar,'state')=='normal' and not c._map_unit_sprites
        assert all(not r[2].get('image') or str(r[2]['image']) not in images for r in c._pool.values())
        assert not set(images)&set(ui_root.tk.call('image','names'))
    finally:c.destroy()

def test_map_master_off_skips_new_readers_even_when_both_unit_preferences_on():
    from unittest.mock import patch
    from test_map_power_refresh_r58 import loop_owner,run_loop,m
    owner=loop_owner();owner._hud_options.update(map_workers=True,map_farmers=True)
    with patch.object(m,'MapClockSnapshot') as navigation:
        frames=run_loop(owner,10)
    assert not navigation.called and all('navigation' not in frame for frame in frames)
    assert owner.hooker.get_boss_status.call_count==10

def test_exploration_hides_unit_positions_together_with_other_unexplored_entities():
    rows=((-50,'worker',1),(0,'farmer',2),(50,'worker',3))
    out=disclose_navigation({'bounds':(-100,100),'units':rows,'markers':(),'player_x':0,'explored_ranges':((-10,10),)},True)
    assert out['units']==((0,'farmer',2),)

def archer_service(value):
    from test_basic_r36 import service
    s=service();obj=0x100000;values={obj+0xE4:.11,obj+0xE8:value,obj+0xE0:2.3,obj+0x50:1.7};writes=[]
    s.game=NS(read_ptr=lambda at:123,read_float=lambda at:values[at],write_float=lambda at,v:(writes.append((at,v)),values.update({at:v})))
    s._identity=lambda *a:(obj,1,'archer',b'')
    r=NS(fields=lambda obj:{'_unitSpacingAtWall':0xE4,'_guardRandomOffset':0xE8,'_minDistanceFromWall':0xE0,'shootCooldownTime':0x50})
    return s,r,obj,values,writes

@pytest.mark.parametrize('offset',[-.8,0.,.4])
def test_no_queue_closes_both_position_terms_and_restores(offset):
    s,r,obj,values,writes=archer_service(offset)
    for key in ('_unitSpacingAtWall','_guardRandomOffset'):s._apply(r,obj,key,'archers_no_queue',1)
    def targets(depth):return 30-1*(depth*values[obj+0xE4]+values[obj+0xE0]+values[obj+0xE8])
    assert len({targets(depth) for depth in range(20)})==1
    assert values[obj+0xE0]==2.3 and values[obj+0x50]==1.7
    s._restore('archers_no_queue');assert values[obj+0xE4]==.11 and values[obj+0xE8]==offset

def test_random_offset_restore_respects_later_external_edits():
    s,r,obj,values,writes=archer_service(-.8)
    for key in ('_unitSpacingAtWall','_guardRandomOffset'):s._apply(r,obj,key,'archers_no_queue',1)
    values[obj+0xE8]=.7;s._restore('archers_no_queue');assert values[obj+0xE8]==.7 and values[obj+0xE4]==.11

def snow_runtime(paused=False,kind='SnowController',invoke_failure=False):
    r=WorkshopRuntime.__new__(WorkshopRuntime);calls=[]
    r.core=NS(Core_GetCheat=lambda n:0);r.ensure_debug=lambda:20;r.prerequisites=lambda code:None
    r.get_float=lambda rva:0. if paused else 1.;r.game=NS(get_managers_inst=lambda:100)
    addresses={(100,'ambient'):101,(200,'<snowController>k__BackingField'):201}
    ptrs={101:200,201:300,316:400};r.field=lambda obj,name:addresses[(obj,name)];r.ptr=lambda addr:ptrs.get(addr,0)
    r.class_name=lambda obj:kind
    def managed(*a):
        calls.append(a)
        if invoke_failure:raise WorkshopUnavailable('managed exception')
    r.managed=managed;return r,calls

def test_snow_triggers_native_animation_without_calendar_or_color_writes():
    r,calls=snow_runtime();ok,message=r.execute('DIR_MELT_SNOW',{})
    assert ok and calls==[(300,'MeltAllSnow')] and '动画' in message and '冬季仍继续' in message

def test_snow_paused_or_unavailable_never_claims_completed():
    for r,calls in (snow_runtime(paused=True),snow_runtime(kind='Other')):
        with pytest.raises(WorkshopUnavailable):r.execute('DIR_MELT_SNOW',{})
        assert not calls

def test_snow_exception_is_reported_by_existing_managed_boundary():
    r,calls=snow_runtime(invoke_failure=True)
    with pytest.raises(WorkshopUnavailable,match='managed exception'):r.execute('DIR_MELT_SNOW',{})
    assert len(calls)==1

def test_teleport_diary_is_bounded_and_does_not_create_currency_errors():
    g=NS(_runtime_diagnostics=RuntimeDiagnostics(),_scene_generation=4)
    for _ in range(200):
        record_map_teleport(g,'requested','箭塔',12.)
        record_map_teleport(g,'completed','箭塔',12.,False,'test')
    diary=g._runtime_diagnostics
    assert len(diary.events)==96 and diary.events[-1]['success'] is False
    assert diary.events[-1]['scene_generation']==4 and not diary.currency_evidence

@pytest.mark.parametrize('style',('panorama','icons','text','real','atlas','classic_combo'))
@pytest.mark.parametrize('layout',('ground','framed','classic'))
def test_unit_strip_keeps_map_height_targets_and_names_readable(ui_root,style,layout):
    import tkinter as tk
    from map_clock_hud import draw_navigation,navigation_height
    c=tk.Canvas(ui_root,width=1280,height=900)
    rows=(('王城',0,'#F5C86A'),('箭塔',120,'#AAA'),('流民营',-150,'#91C58A'))
    targets=tuple((i+1,row[0],row[1],i+100) for i,row in enumerate(rows))
    data=dict(bounds=(-600,600),markers=rows,player_x=0,_targets=targets,_scope=(1,2),
        facility_levels=(('王城',0,5),('箭塔',120,3)),camp_counts=((-150,2),))
    try:
        for zoom in (1.,1.5,3.,6.,8.):
            before=navigation_height(1280,style,zoom)
            c.delete('all');draw_navigation(c,data,1280,900,'Microsoft YaHei UI',True,False,mode=style,zoom=zoom,icon_layout=layout)
            old_targets={b[4][0] for b in c._map_hitboxes}
            c.delete('all');frame=dict(data,units=tuple((x,role,i) for i,(x,role) in enumerate(((-150,'worker'),(0,'farmer'),(120,'worker')))))
            draw_navigation(c,frame,1280,900,'Microsoft YaHei UI',True,False,mode=style,zoom=zoom,icon_layout=layout)
            assert before==navigation_height(1280,style,zoom)
            assert old_targets=={b[4][0] for b in c._map_hitboxes}
            images=[i for i in c.find_withtag('map_units') if c.type(i)=='image']
            assert images and len(c._map_unit_sprites)<=2
            for image in images:
                x1,y1,x2,y2=c.bbox(image)
                for text in c.find_all():
                    if c.type(text)!='text':continue
                    a,b,d,e=c.bbox(text)
                    assert not (min(x2,d)>max(x1,a) and min(y2,e)>max(y1,b)),(style,layout,zoom,c.itemcget(text,'text'))
    finally:c.destroy()

@pytest.mark.parametrize('same_scene,identity_ok,core_ok',[(False,True,True),(True,False,True),(True,True,True),(True,True,False)])
def test_map_teleport_validates_scene_and_records_before_and_after(monkeypatch,same_scene,identity_ok,core_ok):
    from test_split_hud import m
    import map_site_catalog
    g=m.ProcessHooker.__new__(m.ProcessHooker);scope=(1,2,3,400,5,6,7);calls=[]
    g._workshop_lock=threading.RLock();g.scene_identity=lambda:scope;g.is_gameplay_ready=lambda:True
    g.read_ptr=lambda addr:900 if identity_ok else 0;g.get_transform_x=lambda obj:12.
    g._runtime_diagnostics=RuntimeDiagnostics();g._scene_generation=4;g.last_teleport_error='camera method raised an exception'
    def move(x):calls.append(x);return core_ok
    g.teleport_monarch_to_x=move
    monkeypatch.setattr(map_site_catalog,'native_site',lambda g,obj:(1,4 if same_scene or obj==400 else 99,'',b''))
    ok,message=g.execute_map_teleport((100,'箭塔',12,900),scope)
    accepted=same_scene and identity_ok
    assert len(calls)==int(accepted) and ok==bool(accepted and core_ok)
    assert len(g._runtime_diagnostics.events)==2*int(accepted)
    if accepted and not core_ok:assert '人物已移动' in message
