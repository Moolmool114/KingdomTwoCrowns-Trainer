"""Construction roster -> byte reads -> published DTO -> original Tk renderer.

The fixture is an isolated byte-addressed game image. Only metadata discovery,
scene identity and Transform lookup are provided by the fixture; production
native_site, attached_components, collection, facility and read are exercised.
No game process is attached, invoked or modified.
"""
import ast
from pathlib import Path
import struct
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

import advisor_reader as reader_module
from advisor_reader import AdvisorReader
from advisor_model import construction_rows, construction_state
from kingdom_info import collection
from map_site_catalog import native_site
from test_split_hud import m, snapshot, tk_root

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def construction_native_body():
    """Steam 2.4.7 get_NeedsMoreWork, verified by the actual reader."""
    return bytes.fromhex('660f6e41300f5bc00f2f41640f97c0c3')


class ConstructionImage:
    pid=701
    module_base=0x180000000
    h_process=0  # MenuVisibility has no live process and never touches Windows.
    _process_generation=1
    _scene_generation=1

    def __init__(self,native_body):
        self.memory={};self.next=0x100000;self.names={};self.shapes={};self.positions={}
        self.t=0.;self.transform_cost=0.;self.transform_calls=[]
        self.scene=2;self.body=native_body;self.reads=[];self.version_mutation=False
        self.managers=self.allocate();self.kingdom=self.object('Kingdom',{
            'playerOne':0x80,'playerTwo':0x88,'workTracker':0x258,
            '_workers':0x190,'<isDaytime>k__BackingField':0x179})
        self.put(self.managers+0x58,'<Q',self.kingdom)
        self.player=self.component('Player',{'hasLocalAuthority':0x220})
        self.put(self.player+0x220,'<B',1)
        self.put(self.kingdom+0x80,'<Q',self.player)
        self.tracker=self.object('ActorTracker`2',{'_totalJobs':0x18})
        self.put(self.kingdom+0x258,'<Q',self.tracker)
        self.roster=self.object('HashSet`1',{'_slots':0x18,'_count':0x20,'_lastIndex':0x24,'_freeList':0x28,'_version':0x38})
        self.put(self.tracker+0x18,'<Q',self.roster)
        self.workers=self.object('HashSet`1',{'_count':0x20})
        self.put(self.workers+0x20,'<i',3);self.put(self.kingdom+0x190,'<Q',self.workers)
        self.put(self.kingdom+0x179,'<B',1)
        self.native_info=self.allocate();self.put(self.native_info,'<Q',self.module_base+0xA5EDC0)
        self.jobs=[];self.buildings={};self.set_jobs(())

    def allocate(self,size=0x400):
        at=self.next;self.next+=max(0x400,size+0x100)
        self.memory.update({at+i:0 for i in range(size)})
        return at

    def object(self,name,fields=None):
        obj=self.allocate();self.names[obj]=name;self.shapes[obj]=fields or {};return obj

    def component(self,name,fields=None,caption=None,x=0.):
        obj=self.object(name,fields);native=self.allocate();go=self.allocate()
        transform=self.allocate();scene=self.allocate();array=self.allocate();link=self.allocate()
        self.put(obj+0x10,'<Q',native);self.put(native+0x20,'<Q',go)
        self.put(native+0x18,'<Q',link);self.put(link,'<Q',obj)
        self.put(go+0x20,'<Q',array);self.put(go+0x30,'<Q',2);self.put(go+0x47,'<B',1)
        self.put(array,'<I4xQ',120,transform);self.put(array+16,'<I4xQ',114,native)
        self.put(transform+0x88,'<Q',scene);self.put(scene+8,'<i',self.scene)
        text=self.allocate();raw=(caption or name+'(Clone)').encode()+b'\0'
        self.write(text,raw);self.put(go+0x50,'<Q',text)
        self.positions[obj]=float(x)
        return obj

    def add_building(self,done=40.,total=100,x=0.):
        job=self.component('WorkableBuilding',{'_constructionBuilding':0x50},'WallWood(Clone)',x)
        construction=self.object('ConstructionBuildingComponent',{'_buildPoints':0x30,'_currentBuildPoints':0x64})
        self.put(job+0x50,'<Q',construction);self.put(construction+0x30,'<i',total)
        self.put(construction+0x64,'<f',done);self.buildings[job]=construction
        self.jobs.append(job);self.set_jobs(self.jobs);return job

    def set_active_cache(self,obj,value):
        native=self.read_ptr(obj+0x10);go=self.read_ptr(native+0x20)
        self.put(go+0x47,'<B',value)

    def use_hierarchy_scene_root(self,obj,scene_handle=None):
        native=self.read_ptr(obj+0x10);go=self.read_ptr(native+0x20)
        array=self.read_ptr(go+0x20);transform=self.read_ptr(array+8)
        root=self.read_ptr(transform+0x88)
        if scene_handle is not None:self.put(root+8,'<i',scene_handle)
        hierarchy=self.allocate();roots=self.allocate();ancestor=self.allocate()
        self.put(transform+0x88,'<Q',0);self.put(transform+0x28,'<Q',hierarchy)
        self.put(hierarchy+0x30,'<Q',roots);self.put(roots,'<Q',ancestor)
        self.put(ancestor+0x88,'<Q',root)

    def set_jobs(self,jobs):
        self.jobs=list(jobs);slots=self.allocate(max(0x400,0x20+16*len(jobs)))
        self.put(slots+0x18,'<i',len(jobs));self.put(self.roster+0x18,'<Q',slots)
        self.put(self.roster+0x20,'<i',len(jobs));self.put(self.roster+0x24,'<i',len(jobs))
        self.put(self.roster+0x28,'<i',-1);self.put(self.roster+0x38,'<i',100)
        for i,obj in enumerate(jobs):self.put(slots+0x20+16*i,'<iiQ',1,0,obj)

    def write(self,at,raw):self.memory.update({at+i:b for i,b in enumerate(raw)})
    def put(self,at,fmt,*values):self.write(at,struct.pack(fmt,*values))
    def read_mem(self,at,size):
        self.reads.append((at,size))
        try:raw=bytes(self.memory[at+i] for i in range(size))
        except KeyError:return b''
        if self.version_mutation and size==len(self.jobs)*16 and at==self.read_ptr(self.roster+0x18)+0x20:
            self.put(self.roster+0x38,'<i',self.read_int(self.roster+0x38)+1)
        return raw
    def read_ptr(self,at):
        raw=self.read_mem(at,8);return struct.unpack('<Q',raw)[0] if len(raw)==8 else 0
    def read_int(self,at):
        raw=self.read_mem(at,4);return struct.unpack('<i',raw)[0] if len(raw)==4 else 0
    def get_managers_inst(self):return self.managers
    def scene_identity(self):return (self.managers,self.scene,self._scene_generation)
    def get_transform_x(self,obj):
        self.transform_calls.append(obj);self.t+=self.transform_cost;return self.positions.get(obj)
    def _get_workshop_runtime(self):return self
    def refresh_scene(self):return None
    def check_scene(self):return None
    def class_name(self,obj):return self.names.get(obj,'')
    def fields(self,obj):return self.shapes.get(obj,{})
    def method_info(self,obj,name,count):
        assert self.class_name(obj)=='ConstructionBuildingComponent' and name=='get_NeedsMoreWork' and count==0
        return self.native_info
    def ptr(self,at):return self.read_ptr(at)
    @property
    def base(self):return self.module_base
    def read(self,at,size):
        return self.body if at==self.module_base+0xA5EDC0 and size==16 else self.read_mem(at,size)


@pytest.fixture
def image(construction_native_body):return ConstructionImage(construction_native_body)


def read_passes(service,image,n=8,options=None):
    result=None
    for i in range(n):result=service.read(image,{},options or {'construction':True},now=i*.25)
    return result


def test_pause_preserves_current_scene_work_without_mutating_previous_snapshot(image,monkeypatch):
    image.add_building()
    advisor=AdvisorReader()
    options=dict(construction=True,construction_list=True)
    first=advisor.read(image,{},options,now=10.)
    assert first['facilities']
    monkeypatch.setattr(advisor.menu,'read',lambda *args:True)
    paused=advisor.read(image,{},options,now=12.)
    assert paused['paused'] and paused['facilities'][0]['construction']['state']=='已暂停'
    assert first['facilities'][0]['construction']['state']=='施工中'
    image._scene_generation+=1
    switched=advisor.read(image,{},options,now=13.)
    assert not switched['facilities']


def test_actual_tracker_reader_finds_every_paid_build_without_minimap_or_stats(image,monkeypatch):
    expected={image.add_building(x=x) for x in (-5.,0.,6.)}
    image.transform_cost=.003
    monkeypatch.setattr(reader_module.time,'perf_counter',lambda:image.t)
    service=AdvisorReader();result=read_passes(service,image,9)
    assert {r['target'][0] for r in result['facilities']}==expected
    assert all(row['construction']['percent']==40 for row in result['facilities'])
    assert result['workers']==3 and result['daytime'] is True


def test_budget_covers_transform_work_and_never_prepares_entire_twelve_job_batch(image,monkeypatch):
    for x in range(12):image.add_building(x=float(x))
    image.transform_cost=.003;monkeypatch.setattr(reader_module.time,'perf_counter',lambda:image.t)
    service=AdvisorReader();result=service.read(image,{},dict(construction=True),now=0.)
    assert len(image.transform_calls)==1
    assert len(result['facilities'])==1
    assert service.metrics['max_batch']<=1


def test_incomplete_rounding_is_visible_until_real_work_points_complete(image):
    obj=image.add_building(done=99.9,total=100)
    service=AdvisorReader();result=read_passes(service,image,1)
    assert construction_state(99.9,100)['percent']==99
    assert result['facilities'][0]['construction']['percent']==99
    image.put(image.buildings[obj]+0x64,'<f',100.)
    assert not read_passes(service,image,1)['facilities']


def test_invalid_jobs_and_destroyed_unity_components_do_not_hide_live_work(image):
    image.jobs.append(image.object('WorkableTree',{'strength':0x20}))
    dead=image.add_building(x=3.)
    image.put(dead+0x10,'<Q',0)
    valid=image.add_building(x=6.)
    result=read_passes(AdvisorReader(),image)
    assert {r['target'][0] for r in result['facilities']}=={valid}


def test_job_unregistration_and_scene_change_purge_old_progress(image):
    image.add_building();service=AdvisorReader();assert read_passes(service,image,1)['facilities']
    image.set_jobs(())
    assert not read_passes(service,image,1)['facilities']
    image.add_building();assert read_passes(service,image,1)['facilities']
    image._scene_generation+=1;image.scene+=1
    image.player=image.component('Player',{'hasLocalAuthority':0x220})
    image.put(image.player+0x220,'<B',1);image.put(image.kingdom+0x80,'<Q',image.player)
    assert not read_passes(service,image,1)['facilities']


def test_real_hashset_version_change_during_roster_copy_is_rejected(image):
    image.add_building();image.version_mutation=True
    assert collection(image, image, image.roster) is None
    assert not read_passes(AdvisorReader(),image,1)['facilities']


def test_unallocated_roster_is_empty_unless_its_header_is_inconsistent(image):
    image.put(image.roster + 0x18, '<Q', 0)
    assert collection(image, image, image.roster) == ()

    image.put(image.roster + 0x20, '<i', 1)
    assert collection(image, image, image.roster) is None


def test_current_registered_construction_with_inactive_cache_matches_live_report(image):
    # Real scene handles can be negative. Real construction uses the shared
    # hierarchy-root path rather than a Transform's direct scene pointer.
    image.scene=-228106;image.use_hierarchy_scene_root(image.player,image.scene)
    expected={}
    for done,total,x in ((89.,120,5.5),(67.,90,7.),(31.,90,-1.25)):
        obj=image.add_building(done=done,total=total,x=x);image.set_active_cache(obj,0)
        image.use_hierarchy_scene_root(obj,image.scene)
        expected[obj]=round(done/total*100)
        # Normal map/purchase/teleport callers still require the active cache.
        assert native_site(image,obj) is None
    before=dict(image.memory)
    rows=read_passes(AdvisorReader(),image)['facilities']
    assert {row['target'][0]:row['construction']['percent'] for row in rows}==expected
    assert all(row['identity'][1]==image.scene and row['construction']['done']<row['construction']['total'] for row in rows)
    assert image.memory==before  # No writes to wake/activate an object or alter progress.


def test_inactive_unregistered_prefab_is_never_promoted_from_map_target_to_construction(image):
    obj=image.add_building(done=31.,total=90,x=-1.25);image.set_active_cache(obj,0)
    image.set_jobs(())
    target=(obj,'城墙',-1.25,image.read_ptr(obj+0x10))
    status={'navigation':{'_targets':(target,)}}
    assert native_site(image,obj) is None
    facts=AdvisorReader().read(image,status,{'construction':True},now=0.)
    assert not facts['facilities']


def test_inactive_cache_opt_in_still_requires_current_player_scene(image):
    obj=image.add_building();image.set_active_cache(obj,0)
    native=image.read_ptr(obj+0x10);go=image.read_ptr(native+0x20)
    components=image.read_ptr(go+0x20);transform=image.read_ptr(components+8)
    scene=image.read_ptr(transform+0x88);image.put(scene+8,'<i',image.scene+1)
    assert not read_passes(AdvisorReader(),image)['facilities']


def test_unresolved_native_active_cache_is_not_accepted_even_for_registered_jobs(image):
    obj=image.add_building();image.set_active_cache(obj,0xFF)
    assert native_site(image,obj) is None
    assert native_site(image,obj,False) is None
    assert not read_passes(AdvisorReader(),image)['facilities']


@pytest.mark.parametrize('failure',('transform','native'))
def test_failed_liveness_revalidation_hides_previously_observed_job(image,failure):
    obj=image.add_building();service=AdvisorReader()
    assert read_passes(service,image,1)['facilities']
    if failure=='transform':image.positions.pop(obj)
    else:image.put(obj+0x10,'<Q',image.allocate())
    assert not read_passes(service,image,1)['facilities']


def test_slow_roster_revisit_does_not_drop_registered_buildings_after_five_seconds(image,monkeypatch):
    expected={image.add_building(x=float(x)) for x in range(13)}
    image.transform_cost=.003;monkeypatch.setattr(reader_module.time,'perf_counter',lambda:image.t)
    service=AdvisorReader()
    for i in range(28):result=service.read(image,{},dict(construction=True),now=float(i))
    assert {r['target'][0] for r in result['facilities']}==expected
    image.set_jobs(tuple(expected)[1:])
    assert len(service.read(image,{},dict(construction=True),now=29.)['facilities'])==12


def production_advisor_dto(owner,status):
    """Execute the actual source block used by the radar sampler, not a copy."""
    tree=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
    radar=next(node for node in ast.walk(tree) if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name=='radar_monitor_loop')
    block=next(node for node in ast.walk(radar) if isinstance(node,ast.If) and isinstance(node.test,ast.BoolOp)
        and 'scope[:3]' in ast.unparse(node.test) and any(isinstance(child,ast.Subscript) and ast.unparse(child)=="status['advisor']" for child in ast.walk(node)))
    source=ast.fix_missing_locations(ast.Module(body=[block],type_ignores=[]))
    facts=owner._advisor_facts
    exec(compile(source,str(ROOT/'KingdomTrainer.pyw'),'exec'),{'self':owner,'scope':facts['scope'],'facts':facts,'status':status})


def test_real_reader_to_main_dto_to_original_world_canvas_without_map(image,tk_root):
    image.add_building(done=42.,x=4.)
    facts=read_passes(AdvisorReader(),image,1)
    owner=NS(hooker=image,overlay=NS(advisor_skills=False),_advisor_options={'construction':True},_advisor_facts=facts)
    data=snapshot();data['views']=[];data['navigation']=None
    production_advisor_dto(owner,data)
    assert construction_rows(data,1280)[0]['sx']==pytest.approx(896.)
    overlay=m.BossOverlay(tk_root,NS(h_process=1,pid=123,module_base=0,
        get_game_window_rect=lambda:(999,-30000,-30000,1280,901)))
    overlay.integrity_ok=True;overlay.minimap_enabled=False;overlay.stats_hud_enabled=False
    try:
        with patch.object(m.user32,'IsIconic',return_value=0),patch.object(m.user32,'GetForegroundWindow',return_value=0):
            overlay.update_overlay(data,{})
        canvas=overlay.canvas
        labels=[canvas.itemcget(i,'text') for i in canvas.find_withtag('advisor_construction')
            if canvas.type(i)=='text' and canvas.itemcget(i,'state')!='hidden']
        assert len(labels)==1 and '施工 42%' in labels[0]
        assert len(canvas.find_withtag('advisor_construction'))==3
        assert not data.get('navigation')
    finally:overlay.close()


def test_construction_alone_is_sufficient_to_open_the_hud(image,tk_root):
    image.add_building(done=42.,x=4.);facts=read_passes(AdvisorReader(),image,1)
    owner=NS(hooker=image,overlay=NS(advisor_skills=False),_advisor_options={'construction':True},_advisor_facts=facts)
    data=dict(cam_x=0.,cam_min_x=-10.,cam_w=20.,views=(),stats=None,steed=None,
        on_screen_citizens=(),on_screen_structures=(),on_screen_greeds=(),on_screen_bosses=(),bosses_left=(),bosses_right=())
    production_advisor_dto(owner,data)
    overlay=m.BossOverlay(tk_root,NS(h_process=1,pid=123,module_base=0,
        get_game_window_rect=lambda:(999,-30000,-30000,1280,901)))
    overlay.integrity_ok=True;overlay.minimap_enabled=False;overlay.clock_enabled=False
    overlay.stats_hud_enabled=False;overlay.stamina_bar_enabled=False
    try:
        with patch.object(m.user32,'IsIconic',return_value=0),patch.object(m.user32,'GetForegroundWindow',return_value=0):
            overlay.update_overlay(data,{})
        assert overlay.is_visible and overlay.top is not None
        canvas=overlay.canvas
        labels=[canvas.itemcget(i,'text') for i in canvas.find_withtag('advisor_construction') if canvas.type(i)=='text']
        assert len(labels)==1 and '施工 42%' in labels[0]
    finally:overlay.close()
