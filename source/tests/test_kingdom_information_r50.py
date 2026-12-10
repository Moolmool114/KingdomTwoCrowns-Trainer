"""Read-only ownership, real stock, budget, popup and regression contracts."""
import ast
import copy
from pathlib import Path
from types import SimpleNamespace as NS
import tkinter as tk
import pytest

import kingdom_info
from kingdom_info import KingdomInfoSnapshot, equipment_role, info_lines, collection
from map_clock_hud import draw_navigation, MAP_MODE_LABELS
from map_interaction import draw_detail_popup, GroupLabel
from map_discovery import disclose_navigation
from shop_catalog import shop_role
from test_npc_sources_r42 import Memory


@pytest.fixture
def memory(monkeypatch):
    g=Memory()
    monkeypatch.setattr(kingdom_info,'native_site',lambda game,obj:game.identity(obj))
    g._npc_component_roles={}
    for field,_ in kingdom_info.UNIT_SOURCES:g.source(field,[])
    return g


def actor(g,name,x,side=None,needs=None,farmland=None):
    obj,ch,go,_=g.actor(name,x,character=True)
    fields=g.schemas[name]
    if side is not None:
        field='_guardSide' if name=='Archer' else '<side>k__BackingField' if name=='Knight' else 'side'
        fields[field]=0x70;g.integer(obj+0x70,side)
    if needs is not None:fields['_needsArmor']=0x78;g.put(obj+0x78,bytes([int(needs)]))
    if farmland is not None:fields['_farmland']=0x80;g.ptr(obj+0x80,farmland)
    g._npc_component_roles[(ch,go)]=(0,name.lower())
    return obj,ch,go


def finish(reader,g,now=1.):
    for _ in range(2000):
        result=reader.read(g,g.runtime,g.managers,g.kingdom,now=now)
        if not reader.pending and reader.current is None and result is not None:return result
    pytest.fail('bounded reader did not complete')


@pytest.mark.parametrize('raw,item,expected',[
    ('Shop Pike(Clone)','DroppableTool','pike'),('Pike Left(Clone)','DroppableTool','pike'),
    ('Ninja Right(Clone)','DroppableTool','ninja'),('Shop Ninja(Clone)','DroppableTool','ninja'),
    ('Forge(Clone)','DroppableArmor','armor'),('ShieldShopLeft','DroppableTool',None),
    ('Statue Pike','DroppableTool',None),('Archer','DroppableTool',None),
    ('Farmhouse','DroppableTool',None)])
def test_new_inventory_classifier_never_changes_purchase_routes(raw,item,expected):
    assert equipment_role(raw,item)==expected
    if expected:assert shop_role(raw,'',item) is None


def test_garrison_uses_assignment_not_world_x_and_preserves_squad_archers(memory):
    g=memory
    left,_,_=actor(g,'Archer',80,-1)
    right,_,_=actor(g,'Archer',-90,1)
    leader,_,_=actor(g,'Knight',70,-1,needs=False)
    g.schemas['Archer']['_knight']=0x88;g.ptr(right+0x88,leader)
    pike,_,_=actor(g,'Pikeman',-80,1)
    squire,_,_=actor(g,'Knight',-70,1,needs=True)
    ninja,ch,go=actor(g,'Ninja',-60,1)
    g.primary([ch]);g._npc_component_roles[(ch,go)]=(0,'ninja')
    g.source('_archers',[left,right]);g.source('_pikemen',[pike]);g.source('_knights',[leader,squire])
    data=finish(KingdomInfoSnapshot(),g)
    assert data['units'][-1]['archer']==2 and data['units'][1]['archer']==0
    assert data['units'][1]['pikeman']==1 and data['units'][1]['ninja']==1
    assert data['units'][-1]['knight']==1 and data['units'][1]['squire']==1


def test_farmer_assignment_is_not_inferred_from_standing_position_or_time(memory):
    g=memory;land,_,_,_=g.actor('Farmland',100)
    assigned,_,_=actor(g,'Farmer',0,farmland=land)
    idle,_,_=actor(g,'Farmer',100,farmland=0)
    stale,_,_=actor(g,'Farmer',100,farmland=0xDEADBEEF)
    g.source('_farmers',[assigned,idle,stale])
    data=finish(KingdomInfoSnapshot(),g)
    assert data['farmers']=={'assigned':1,'unassigned':1,'unknown':1}


def test_missing_leader_promotion_field_is_unknown_not_rank(memory):
    g=memory;leader,_,_=actor(g,'Knight',0,-1);g.schemas['Knight']['rank']=0x78;g.integer(leader+0x78,5)
    g.source('_knights',[leader]);data=finish(KingdomInfoSnapshot(),g)
    assert all(data['units'][side]['knight'] is None and data['units'][side]['squire'] is None for side in (-1,1))


def test_destroyed_inactive_and_other_scene_units_are_excluded(memory):
    g=memory;valid,_,_=actor(g,'Archer',0,-1);gone,_,_=actor(g,'Archer',0,-1)
    hidden,_,go=actor(g,'Archer',0,-1);foreign,_,_=actor(g,'Archer',0,-1)
    g.ptr(gone+0x10,0);g.put(go+0x47,b'\0')
    identity=g.identities[foreign];g.identities[foreign]=(identity[0],8,*identity[2:])
    g.source('_archers',[valid,gone,hidden,foreign,valid])
    assert finish(KingdomInfoSnapshot(),g)['units'][-1]['archer']==1


def test_stock_reads_physical_unpicked_items_and_keeps_side_ownership(memory):
    g=memory
    shop,_,_,_=g.actor('PayableSidedShop',80)
    identity=g.identities[shop];g.identities[shop]=(*identity[:2],'PikeLeft(Clone)',identity[3])
    g.schemas['PayableSidedShop']={'side':0x70,'itemPrefab':0x78,'_items':0x80}
    g.integer(shop+0x70,-1)
    item,_,_,_=g.actor('DroppableTool',80);picked,_,_,_=g.actor('DroppableTool',80)
    g.schemas['DroppableTool']={'pickedUp':0x90};g.put(item+0x90,b'\0');g.put(picked+0x90,b'\1')
    g.ptr(shop+0x78,item);g.ptr(shop+0x80,g.array([item,picked],'Droppable[]'));g.payables([shop])
    data=finish(KingdomInfoSnapshot(),g)
    assert data['equipment']==((80,'pike',1,-1),)
    assert any('长矛1' in text for text,_ in info_lines(data))


def test_catapult_state_queue_and_loaded_fire_round_are_not_conflated(memory):
    g=memory;shop,_,_,_=g.actor('PayableWorkshop',-20);cat,_,_,_=g.actor('Catapult',-30)
    g.schemas['PayableWorkshop']={'_catapult':0x70};g.ptr(shop+0x70,cat)
    g.schemas['Catapult']={'side':0x70,'_state':0x74,'queuedOilBarrels':0x78,'currentLaunchableIsOil':0x7C}
    g.integer(cat+0x70,-1);g.integer(cat+0x74,4);g.integer(cat+0x78,3);g.put(cat+0x7C,b'\1')
    g.payables([shop,shop]);data=finish(KingdomInfoSnapshot(),g)
    assert data['catapults']==({'_object':cat,'side':-1,'state':'装填','oil':3,'loaded_oil':1},)
    assert any('火桶3 · 已装火弹' in text for text,_ in info_lines(data))


def test_transported_barrels_stay_separate_from_catapult_queue(memory):
    g=memory;shop,_,_,_=g.actor('PayableWorkshop',-20);cat,_,_,_=g.actor('Catapult',-30)
    supply,_,_,_=g.actor('PayableWorkshopBarrel',-20);barrel,_,_,_=g.actor('RollableBarrel',-25)
    g.schemas['PayableWorkshop']={'_catapult':0x70};g.ptr(shop+0x70,cat)
    g.schemas['PayableWorkshopBarrel']={'catapultCounterpart':0x70,'_activeBarrels':0x78}
    g.ptr(supply+0x70,shop);g.ptr(supply+0x78,g.listing([barrel]))
    g.schemas['Catapult']={'side':0x70,'_state':0x74,'queuedOilBarrels':0x78,'currentLaunchableIsOil':0x7C}
    g.integer(cat+0x70,-1);g.integer(cat+0x74,2);g.integer(cat+0x78,3)
    g.payables([supply,shop]);data=finish(KingdomInfoSnapshot(),g)
    assert data['catapults'][0]['incoming_oil']==1 and data['catapults'][0]['oil']==3


def test_empty_and_corrupt_collections_are_distinct(memory):
    g=memory;values=g.listing([])
    assert collection(g,g.runtime,values)==()
    g.integer(values+0x18,8193);assert collection(g,g.runtime,values) is None
    slots=g.hashset([]);g.integer(slots+0x24,1)
    assert collection(g,g.runtime,slots) is None


def test_disabled_information_performs_no_reads_and_discards_pending():
    reader=KingdomInfoSnapshot();reader.pending.append(('unit','archer',123))
    g=NS(__getattr__=lambda key:pytest.fail('disabled reader touched the game'))
    assert reader.read(g,None,1,2,enabled=False) is None
    assert not reader.pending and reader.latest is None


def test_completed_snapshot_is_cached_and_new_work_does_not_mutate_previous(memory):
    g=memory;unit,_,_=actor(g,'Archer',0,-1);g.source('_archers',[unit])
    reader=KingdomInfoSnapshot();data=finish(reader,g);before=copy.deepcopy(data);reads=g.reads
    for _ in range(100):assert reader.read(g,g.runtime,g.managers,g.kingdom,now=1.5) is data
    assert g.reads==reads
    g.integer(unit+0x70,1);finish(reader,g,now=3)
    assert data==before and reader.latest['units'][1]['archer']==1


def test_reader_is_bounded_and_scene_change_never_leaks_old_numbers(memory):
    g=memory;units=[actor(g,'Archer',i,-1)[0] for i in range(45)];g.source('_archers',units)
    reader=KingdomInfoSnapshot();reader.BUDGET_SECONDS=1
    assert reader.read(g,g.runtime,g.managers,g.kingdom,now=1) is None
    assert reader.metrics['max_batch']<=16 and reader.pending
    g._scene_generation+=1;g.source('_archers',[])
    data=finish(reader,g,now=2)
    assert data['units'][-1]['archer']==0 and data['_scope'][2]==g._scene_generation


def test_bad_info_reader_does_not_write_or_invoke_game(memory):
    g=memory;g.runtime.fields=lambda _:(_ for _ in ()).throw(RuntimeError('unreadable'))
    assert KingdomInfoSnapshot().read(g,g.runtime,g.managers,g.kingdom) is None
    tree=ast.parse(Path(kingdom_info.__file__).read_text(encoding='utf-8'))
    calls=[n.func.attr for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)]
    assert not any(name.startswith(('write_','Core_Write','Core_Call','invoke','managed')) for name in calls)


@pytest.mark.parametrize('mode',tuple(MAP_MODE_LABELS))
@pytest.mark.parametrize('zoom',(1.,1.5,3.,6.,8.))
def test_camp_popup_keeps_original_geometry_names_and_teleport_targets(ui_root,mode,zoom):
    data=dict(bounds=(-100.,100.),player_x=0.,_scope=(1,2),markers=(('流民营',-8.,'#91C58A'),('居民屋',8.,'#91C58A')),
              camp_counts=((-8.,2),(8.,0)),_targets=((11,'流民营',-8.,111),(22,'居民屋',8.,222)))
    canvases=[];snapshots=[]
    for enabled in (False,True):
        c=tk.Canvas(ui_root);canvases.append(c)
        draw_navigation(c,data,1280,900,'Microsoft YaHei UI',True,False,mode=mode,zoom=zoom,information=enabled)
        snapshots.append([(c.type(i),c.coords(i),c.itemcget(i,'text') if c.type(i)=='text' else '') for i in c.find_all()])
    assert snapshots[0]==snapshots[1]
    assert len(canvases[1]._map_details)>=1
    popup=dict(GroupLabel('营地',data['_targets'],(500,600)).payload,scope=data['_scope'])
    c=tk.Canvas(ui_root);c._map_hitboxes=[];draw_detail_popup(c,popup,dict(data,_information=True),1280,900,'Microsoft YaHei UI')
    text=''.join(c.itemcget(i,'text') for i in c.find_all() if c.type(i)=='text')
    assert '可招募2人' in text and '可招募0人' in text
    assert [b[4] for b in c._map_hitboxes]==[(11,'流民营',-8.,111,'single'),(22,'居民屋',8.,222,'single')]
    for canvas in [*canvases,c]:canvas.destroy()


def test_unexplored_camp_counts_never_appear_in_popup(ui_root):
    data=dict(bounds=(-100,100),explored_ranges=((-15,15),),_scope=(1,2),camp_counts=((0,2),(80,9)),
              _targets=((1,'流民营',0,101),(2,'居民屋',80,102)))
    visible=disclose_navigation(data,True)
    from map_discovery import disclosed_popup
    popup=dict(GroupLabel('营地',data['_targets'],(500,600)).payload,scope=(1,2))
    popup=disclosed_popup(popup,visible);c=tk.Canvas(ui_root);c._map_hitboxes=[]
    draw_detail_popup(c,popup,dict(visible,_information=True),1280,900,'Microsoft YaHei UI')
    assert len(c._map_hitboxes)==1 and c._map_hitboxes[0][4][0]==1
    c.destroy()


@pytest.mark.parametrize('width,height,map_height',[(1280,720,302),(1920,1080,302),(2560,1440,302),(1280,360,0),(1280,600,302)])
def test_information_panel_stays_above_map_and_does_not_shift_clock(ui_root,width,height,map_height):
    from kingdom_info import draw_information
    data={'units':{side:dict(archer=30,pikeman=8,ninja=2,squire=1,knight=2) for side in (-1,1)},
          'farmers':dict(assigned=8,unassigned=2,unknown=0),
          'equipment':((-20,'pike',3,-1),(20,'armor',2,1)),
          'catapults':tuple(dict(side=s,state='就绪',oil=4,loaded_oil=1) for s in (-1,1))}
    c=tk.Canvas(ui_root);c._stats_panel_bottom=68
    bottom=height-map_height-64 if map_height else height-32
    draw_information(c,data,width,height,'Microsoft YaHei UI',bottom=bottom)
    items=c.find_withtag('kingdom_information')
    assert items and len(items)>=len(info_lines(data))
    assert c._stats_panel_bottom==68
    boxes=[c.bbox(i) for i in items]
    assert all(b[0]>=0 and b[2]<width-300 and b[3]<height-map_height for b in boxes)
    for i,a in enumerate(boxes):
        for b in boxes[i+1:]:assert not (max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3]))
    c.destroy()


def test_unchanged_information_reuses_layout_without_font_measurement(ui_root,monkeypatch):
    from kingdom_info import draw_information
    from map_interaction import label_font
    c=tk.Canvas(ui_root);draw_information(c,None,1280,720,'Microsoft YaHei UI')
    font=label_font(c,'Microsoft YaHei UI',13)
    monkeypatch.setattr(font,'measure',lambda _:pytest.fail('repeated information font measurement'))
    for _ in range(50):draw_information(c,None,1280,720,'Microsoft YaHei UI')
    c.destroy()


@pytest.mark.parametrize('demo',(False,True))
def test_information_toggle_does_not_break_original_hud_preview_without_game_data(ui_root,demo):
    from test_split_hud import m
    from hud_support import RetainedHUDCanvas
    owner=m.BossOverlay(ui_root,NS(h_process=0));owner.integrity_ok=True
    owner.information_enabled=True;owner.canvas=RetainedHUDCanvas(ui_root)
    try:
        owner._draw_hud_frame(None,1280,900,{},1.,1.,demo)
        assert owner.canvas.find_withtag('kingdom_information')
        if demo:assert owner.canvas._npc_covered_uids
    finally:owner.canvas.destroy();owner.canvas=None;owner.close()


@pytest.mark.parametrize('failed_stage',('managers','pointer','runtime'))
def test_unavailable_optional_runtime_never_raises_and_retries_with_backoff(memory,failed_stage):
    from workshop_runtime import WorkshopUnavailable
    g=memory;calls=[];available=[False]
    def step(stage,value):
        calls.append(stage)
        if stage==failed_stage and not available[0]:raise WorkshopUnavailable('not ready')
        return value
    game=NS(pid=0,_process_generation=0,_scene_generation=0,
            get_managers_inst=lambda:step('managers',g.managers),
            read_ptr=lambda address:step('pointer',g.kingdom),
            _get_workshop_runtime=lambda:step('runtime',g.runtime))
    reader=KingdomInfoSnapshot()
    assert reader.read_game(game,now=1.) is None
    previous=tuple(calls)
    for _ in range(100):assert reader.read_game(game,now=2.) is None
    assert tuple(calls)==previous and not reader.pending
    available[0]=True
    # Successful discovery reaches the ordinary bounded reader, with its exact inputs.
    reader.read=lambda hook,runtime,managers,kingdom,now: (hook,runtime,managers,kingdom,now)
    assert reader.read_game(game,now=3.1)==(game,g.runtime,g.managers,g.kingdom,3.1)
