"""Actual registry layouts, house visual models and non-Character professions."""
import struct
from types import SimpleNamespace as NS
import pytest
import npc_hud
from npc_hud import scan_citizens,NPCSnapshot,ROLE_SOURCES
from entity_catalog import component_role,ROLE_COMPONENTS
from hud_palette import ROLE_CONFIG
from test_split_hud import m,tk_root,canvas_texts,snapshot
from hud_support import RetainedHUDCanvas

VIEW={'player':1,'cam_x':0.,'cam_w':40.,'cam_min_x':-20.,'cam_max_x':20.,'rect':(0,0,1,1),'steed':None}


class Memory:
    def __init__(self):
        self.data={};self.next=0x400000;self.kinds={};self.schemas={};self.x={};self.identities={};self.comps={}
        self.pid=1;self.module_base=0x10000000;self._process_generation=1;self._scene_generation=1;self.scene=7
        self._hud_hostile_damageables=set();self.reads=0
        self.managers=self.alloc();self.kingdom=self.alloc('Kingdom');self.world=self.alloc('World');self.pm=self.alloc('PayableManager')
        self.ptr(self.managers+0x20,self.world);self.ptr(self.managers+0x90,self.pm)
        self.schemas['World']={};self.schemas['PayableManager']={'AllPayables':0x20,'currentPayableCount':0x30}
        self.schemas['Kingdom']={'_characters':0x1F8,'banker':0x1C0,'playerOne':0x80,'<BeggarCamps>k__BackingField':0x2B8}
        for i,(name,_) in enumerate(ROLE_SOURCES):self.schemas['Kingdom'][name]=0x400+i*8
        self.player=self.actor('Player',0)[0];self.ptr(self.kingdom+0x80,self.player)
        self.ptr(self.kingdom+0x1F8,self.hashset([]));self.payables([])
        self.runtime=NS(class_name=lambda obj:self.kinds.get(obj,''),fields=lambda obj:self.schemas.get(self.kinds.get(obj,''),{}),
            method=lambda obj,name,n:{'get_childCount':0x1000,'GetChild':0x1100}[name])

    def alloc(self,kind=''):
        obj=self.next;self.next+=0x1000
        if kind:self.kinds[obj]=kind
        self.put(obj,b'\0'*0x500);return obj
    def put(self,p,data):self.data.update((p+i,b) for i,b in enumerate(data))
    def ptr(self,p,value):self.put(p,struct.pack('<Q',value))
    def integer(self,p,value):self.put(p,struct.pack('<i',value))
    def read_ptr(self,p):return struct.unpack('<Q',self.read_mem(p,8) or b'\0'*8)[0]
    def read_int(self,p):return struct.unpack('<i',self.read_mem(p,4) or b'\0'*4)[0]
    def read_byte(self,p):return (self.read_mem(p,1) or b'\0')[0]
    def read_mem(self,p,n):
        self.reads+=1
        if not p or not any(p+i in self.data for i in range(min(n,24))):return None
        return bytes(self.data.get(p+i,0) for i in range(n))
    def _get_workshop_runtime(self):return self.runtime
    def get_transform_x(self,p):return self.x.get(p) if self.read_ptr(p+0x10) else None
    def wallet_currency(self,p):return 2 if p else 0
    def npc_role(self,p,go):return component_role(self.comps[go])
    def identity(self,p):
        result=self.identities.get(p)
        return result if result and self.read_ptr(p+0x10) and self.read_byte(result[0]+0x47)==1 else None
    def component(self,name,go,x):
        obj=self.alloc(name);native=self.alloc();handle=self.alloc()
        self.ptr(obj+0x10,native);self.ptr(native+0x20,go);self.ptr(native+0x18,handle);self.ptr(handle,obj)
        self.x[obj]=x;self.identities[obj]=(go,self.scene,name,b'');self.comps[go][name]=obj
        array=self.alloc();self.ptr(go+0x20,array);self.integer(go+0x30,len(self.comps[go]))
        for i,p in enumerate(self.comps[go].values()):self.put(array+i*16,struct.pack('<QQ',120 if self.kinds[p]=='Transform' else 1,self.read_ptr(p+0x10)))
        return obj
    def actor(self,name,x,character=False,use_hp=False,dead=False):
        go=self.alloc();self.put(go+0x47,b'\1');self.comps[go]={};tf=self.component('Transform',go,x)
        obj=self.component(name,go,x)
        ch=obj if name=='Character' else self.component('Character',go,x) if character else 0
        if ch:
            self.schemas[name]={'_character':0x38};self.ptr(obj+0x38,ch)
        if ch or name=='StableKeeper':
            damage=self.component('Damageable',go,x);self.put(damage+0x58,bytes([int(use_hp)])+b'\0'*3+struct.pack('<i',5 if use_hp else 0))
            self.put(damage+0x100,b'\0'*4+struct.pack('<i',3 if use_hp else 0)+b'\0'+bytes([int(dead)]))
            if ch:self.ptr(ch+0xC8,damage)
        return obj,ch,go,tf
    def array(self,values,kind='Object[]',capacity=None):
        arr=self.alloc(kind);self.integer(arr+0x18,capacity if capacity is not None else len(values))
        for i,v in enumerate(values):self.ptr(arr+0x20+i*8,v)
        return arr
    def listing(self,values):
        p=self.alloc('List`1');a=self.array(values,capacity=max(4,len(values)))
        self.ptr(p+0x10,a);self.integer(p+0x18,len(values));return p
    def hashset(self,values,index=None):
        count=(index+1) if index is not None else len(values);p=self.alloc('HashSet`1');slots=self.alloc('Slot[]')
        # A sparse, late live slot catches the old hard-coded 2048-slot cutoff.
        self.put(slots+0x20,b'\xff'*count*16);self.integer(slots+0x18,count)
        self.ptr(p+0x18,slots);self.integer(p+0x20,len(values));self.integer(p+0x24,count);self.integer(p+0x28,1)
        for i,value in enumerate(values):self.put(slots+0x20+(index if index is not None else i)*16,struct.pack('<iiQ',1,0,value))
        return p
    def primary(self,characters):self.ptr(self.kingdom+0x1F8,self.hashset(characters))
    def source(self,name,values,kind='List'):
        self.ptr(self.kingdom+self.schemas['Kingdom'][name],self.hashset(values) if kind=='HashSet' else self.listing(values))
    def payables(self,values):self.ptr(self.pm+0x20,self.array(values,'Payable[]',2000));self.integer(self.pm+0x30,len(values))
    def house(self,x,count=3,combat_models=False):
        p,_,_,_=self.actor('CitizenHousePayable',x);self.schemas['CitizenHousePayable']={'citizens':344,'<_numberOfAvailableCitizens>k__BackingField':356}
        models=[]
        for i in range(count):
            go=self.alloc();self.put(go+0x47,b'\1');self.comps[go]={};self.component('Transform',go,x+i*.5)
            self.component('SpriteRenderer',go,x+i*.5);model=self.alloc('GameObject');self.ptr(model+0x10,go);models.append(model)
            if combat_models:
                damage=self.component('Damageable',go,x+i*.5)
                self.put(damage+0x58,b'\1'+b'\0'*3+struct.pack('<i',5))
                self.put(damage+0x100,b'\0'*4+struct.pack('<i',3)+b'\0\0')
        self.ptr(p+344,self.listing(models));self.integer(p+356,count);return p,models
    def roots(self,actors):
        layer,_,_,tf=self.actor('Transform',0);self.schemas['World']={'<gameLayer>k__BackingField':0x60};self.ptr(self.world+0x60,layer)
        native=self.read_ptr(layer+0x10);self.ptr(native+0x60,self.array([],capacity=0)+0x20)
        arr=self.alloc();self.ptr(native+0x60,arr);self.integer(native+0x70,len(actors))
        for i,p in enumerate(actors):
            go=self.identities[p][0];transform=self.comps[go]['Transform'];self.ptr(arr+i*8,self.read_ptr(transform+0x10))
        for name,rva,fn,body in (('get_childCount',0x1000,0x30000000,b'\x8b\x41\x70\xc3'),
            ('GetChild',0x1100,0x30001000,b'\x3b\x51\x70\x48\x8b\x41\x60\x48\x63\xd2\x48\x8b\x1c\xd0')):
            slot=self.module_base+0x3000+rva;self.ptr(slot,fn)
            self.put(self.module_base+rva,b'\x48\x8b\x05'+struct.pack('<i',slot-(self.module_base+rva+7)));self.put(fn,body)
        return native
    def scan(self):return scan_citizens(self,self.managers,self.kingdom,[VIEW],{},ROLE_CONFIG)


@pytest.fixture
def memory(monkeypatch):
    g=Memory()
    monkeypatch.setattr(npc_hud,'native_site',lambda reader,obj,require_active=True:
        g.identity(obj) if require_active else g.identities.get(obj))
    monkeypatch.setattr(npc_hud.time,'perf_counter',lambda:100.)
    return g


@pytest.mark.parametrize('name,role',[(k,v) for k,v in ROLE_COMPONENTS.items() if not v.startswith('greed_')])
def test_actual_attached_profession_components_are_not_filtered_out(memory,name,role):
    g=memory;p,ch,_,_=g.actor(name,2,character=True,use_hp=name=='Ninja');g.primary([ch])
    rows=g.scan();assert len(rows)==1 and rows[0]['role']==role and rows[0]['name']==ROLE_CONFIG[role][0]


def test_ordinary_camp_only_and_targetable_house_beggars_are_all_counted_once(memory):
    g=memory;p,ch,_,_=g.actor('Beggar',2,character=True);q,other,_,_=g.actor('Beggar',4,character=True)
    g.primary([ch]);g.source('_beggars',[p]);camp,_,_,_=g.actor('BeggarCamp',3)
    g.schemas['BeggarCamp']={'_beggars':48};g.ptr(camp+48,g.listing([p,q]));g.source('<BeggarCamps>k__BackingField',[camp])
    house,models=g.house(7,combat_models=True);g.payables([house]);rows=g.scan()
    assert {r['uid'] for r in rows}=={ch,other,*models}
    assert len(rows)==5 and all(r['role']=='beggar' for r in rows)


def test_pure_house_display_models_never_get_invented_health_bars(memory):
    g=memory;p,ch,_,_=g.actor('Beggar',2,character=True);g.primary([ch])
    house,models=g.house(4);g.payables([house]);rows=g.scan()
    assert [row['uid'] for row in rows]==[ch]
    assert all(row['uid'] not in models for row in rows)


def test_targetable_house_actor_keeps_real_health_and_disappears_on_death(memory):
    g=memory;house,models=g.house(4,count=1,combat_models=True);g.payables([house])
    row=g.scan()[0];assert (row['hp'],row['max_hp'],row['uses_hit_points'])==(3,5,True)
    damage=g.comps[g.read_ptr(models[0]+0x10)]['Damageable']
    g.put(damage+0x109,b'\1');assert g.scan()==[]


@pytest.mark.parametrize('name,role,source', [('Banker','banker','banker'),('Hermit','hermit','hermits'),('StableKeeper','stableKeeper','_stableKeepers')])
def test_non_character_professions_come_from_their_own_live_sources(memory,name,role,source):
    g=memory;p,_,_,_=g.actor(name,2)
    if source=='banker':g.ptr(g.kingdom+0x1C0,p)
    else:g.source(source,[p])
    rows=g.scan();assert len(rows)==1 and rows[0]['role']==role


def test_hermit_labels_follow_live_roles_for_both_character_sources(memory):
    g=memory
    ballista,character,*_=g.actor('Hermit',2,character=True)
    baker,*_=g.actor('Hermit',2)
    g.schemas['Hermit']['_hermitType']=0x110
    g.integer(ballista+0x110,2)
    g.integer(baker+0x110,3)
    g.primary([character])
    g.source('hermits',[ballista,baker])
    rows=g.scan()
    assert {row['uid']:row['name'] for row in rows}=={character:'弩炮隐士',baker:'面包／酿造隐士'}


def test_merchant_discovery_uses_actual_scene_component_instead_of_prefab_name(memory):
    g=memory;p,_,_,_=g.actor('Merchant',2);g.roots([p])
    rows=g.scan();assert len(rows)==1 and rows[0]['name']=='商人'
    assert g._npc_snapshot.layout is True and g._npc_snapshot.index_work<=12


def test_housing_availability_and_native_visibility_are_sampled_each_time(memory):
    g=memory;house,models=g.house(0,combat_models=True);g.payables([house]);assert len(g.scan())==3
    g.integer(house+356,1);assert len(g.scan())==1
    g.put(g.read_ptr(models[0]+0x10)+0x47,b'\0');assert len(g.scan())==1
    g.integer(house+356,0);assert g.scan()==[]


def test_sparse_character_slot_after_2048_is_preserved(memory):
    g=memory;p,ch,_,_=g.actor('Farmer',0,character=True)
    g.ptr(g.kingdom+0x1F8,g.hashset([ch],index=3000))
    assert [row['uid'] for row in g.scan()]==[ch]


def test_primary_slot_order_is_retained_for_stable_overlapping_bar_layout(memory):
    g=memory;people=[g.actor(name,0,character=True)[1] for name in ('Worker','Archer','Farmer','Beggar','Knight')]
    order=[people[i] for i in (3,1,4,0,2)];g.primary(order)
    assert [row['uid'] for row in g.scan()]==order


def test_death_hidden_models_old_scene_and_stolen_objects_do_not_get_resurrected(memory):
    g=memory;p,ch,_,_=g.actor('Beggar',0,character=True,dead=True);g.primary([ch]);g.source('_beggars',[p])
    house,models=g.house(4,combat_models=True);g.payables([house]);assert len(g.scan())==3
    for model in models:g.put(g.read_ptr(model+0x10)+0x47,b'\0')
    assert g.scan()==[]
    g.scene=99;g._scene_generation+=1;g.primary([]);g.payables([]);g.source('_beggars',[])
    assert g.scan()==[] and g._npc_snapshot.scene==7  # Player's verified scene controls filtering.


def test_unsupported_native_tree_layout_keeps_registry_and_house_npcs(memory):
    g=memory;p,ch,_,_=g.actor('Worker',0,character=True);g.primary([ch]);g.roots([p])
    g.put(0x30000000,b'\x90'*4);house,models=g.house(4,combat_models=True);g.payables([house])
    assert len(g.scan())==4 and g._npc_snapshot.layout is False


def test_scene_root_work_is_bounded_and_does_not_rewalk_the_scene_each_frame(memory):
    g=memory;people=[g.actor('Merchant',i)[0] for i in range(30)];g.roots(people)
    g.scan();state=g._npc_snapshot
    assert state.index_work==12 and len(state.nodes)==12
    g.scan();assert len(state.nodes)==12  # Same timestamp: no extra discovery work.


def test_temporary_loading_and_unresolved_accessor_recover_without_restarting(memory,monkeypatch):
    g=memory;now=[100.];monkeypatch.setattr(npc_hud.time,'monotonic',lambda:now[0])
    p,_,_,_=g.actor('Merchant',2);g.roots([p]);g.put(0x30000000,b'\x90'*4)
    house,models=g.house(4,combat_models=True);g.payables([house]);g.put(g.identities[g.player][0]+0x47,b'\0')
    assert g.scan()==[]
    g.put(g.identities[g.player][0]+0x47,b'\1');g.put(0x30000000,b'\x8b\x41\x70\xc3');now[0]=103.
    assert {row['uid'] for row in g.scan()}=={p,*models}


def test_one_bad_optional_source_cannot_remove_regular_unit_hud(memory,monkeypatch):
    g=memory;p,ch,_,_=g.actor('Worker',0,character=True);g.primary([ch])
    house,_=g.house(4,combat_models=True);g.payables([house]);read_fields=g.runtime.fields
    def fields(p):
        if p==house:raise ValueError('scene changed during optional read')
        return read_fields(p)
    monkeypatch.setattr(g.runtime,'fields',fields)
    assert [row['uid'] for row in g.scan()]==[ch]
    assert g._npc_diagnostics['source_failures']==[('house','ValueError')]


def test_future_character_profession_still_gets_a_visible_fallback(memory):
    g=memory;p,ch,_,_=g.actor('FutureDlcProfession',0,character=True);g.primary([ch])
    assert g.scan()[0]['name']=='平民'


def test_stale_camp_member_does_not_hide_primary_units_or_housing(memory,monkeypatch):
    g=memory;p,ch,_,_=g.actor('Worker',0,character=True);g.primary([ch])
    camp,_,_,_=g.actor('BeggarCamp',2);stale,_,_,_=g.actor('Beggar',3)
    g.schemas['BeggarCamp']={'_beggars':48};g.ptr(camp+48,g.listing([stale]))
    g.source('<BeggarCamps>k__BackingField',[camp]);house,models=g.house(4,combat_models=True);g.payables([house])
    read_fields=g.runtime.fields
    def fields(p):
        if p==stale:raise ValueError('camp member unloaded')
        return read_fields(p)
    monkeypatch.setattr(g.runtime,'fields',fields)
    assert {row['uid'] for row in g.scan()}=={ch,*models}
    assert g._npc_diagnostics['source_failures']==[('camp_member','ValueError')]


def test_second_local_player_can_supply_scene_when_first_player_is_inactive(memory):
    g=memory;g.put(g.identities[g.player][0]+0x47,b'\0')
    p2,_,_,_=g.actor('Player',0);g.ptr(g.kingdom+0x88,p2)
    house,models=g.house(4,combat_models=True);g.payables([house]);assert len(g.scan())==3


def test_actual_canvas_keeps_housing_labels_above_map_and_partial_edge_bars(tk_root):
    o=m.BossOverlay(tk_root,NS(h_process=0));o.integrity_ok=True;o.canvas=RetainedHUDCanvas(tk_root)
    data=snapshot();data.pop('views');data['cam_min_x']=-10.;data['cam_w']=20.
    data['on_screen_structures']=[];data['on_screen_citizens']=[]
    for i,role in enumerate(('archer','worker','farmer','knight','pikeman','ninja','hermit','banker')):
        label,bar,text=ROLE_CONFIG[role]
        data['on_screen_citizens'].append(dict(uid=i,x=0.,role=role,name=label,color=bar,text_color=text,hp=1,max_hp=1))
    data['on_screen_citizens'] += [dict(uid=90,x=-9.99,role='beggar',name='难民',hp=1,max_hp=1),
        dict(uid=91,x=9.99,role='beggar',name='难民',hp=1,max_hp=1)]
    try:
        o._draw_hud_frame(data,1280,900,{},1.,1.,False)
        labels=[i for i in o.canvas.find_withtag('__hud_world') if o.canvas.type(i)=='text']
        assert len(labels)==10
        from map_clock_hud import navigation_height
        limit=900-navigation_height(1280,o.minimap_mode,o.minimap_zoom,False)
        assert all(o.canvas.bbox(i)[3]<limit for i in labels)
        assert sum('难民' in o.canvas.itemcget(i,'text') for i in labels)==2
        assert set(o.canvas._npc_covered_uids)=={*range(8),90,91}
    finally:o.canvas.destroy();o.canvas=None;o.close()
