"""R73 actual construction visibility and optional bounded management facts."""
import struct
import tkinter as tk
from unittest.mock import Mock

import pytest

import advisor_reader as reader
import construction_overlay as overlay
from facility_hud import summary_tokens
from hud_support import RetainedHUDCanvas
from test_construction_pipeline_r70 import ConstructionImage, construction_native_body


class FacilityImage(ConstructionImage):
    def __init__(self):super().__init__(b'')

    def farm(self,x=0.,stable=False,count=4,capacity=6,name=None,caption=None):
        fields=dict(isStable=0x48,maxFarmlands=0x24,maxNumSteeds=0x4C,
            stabledSteeds=0x90,**{'<farmlands>k__BackingField':0x88})
        obj=self.component('NorseFarmhouse' if name=='北欧农庄' else 'Farmhouse',fields,
            caption or ('Stable(Clone)' if stable else 'Farmhouse2(Clone)'),x)
        self.put(obj+0x48,'<B',int(stable));self.put(obj+0x24,'<i',capacity)
        self.put(obj+0x4C,'<i',capacity)
        items=self.object('List`1');array=self.object('Object[]')
        self.put(items+0x10,'<Q',array);self.put(items+0x18,'<i',count)
        self.put(array+0x18,'<i',max(count,1))
        for index in range(count):self.put(array+0x20+8*index,'<Q',0xA000+index*0x100)
        self.put(obj+(0x90 if stable else 0x88),'<Q',items)
        return obj,name or ('马厩' if stable else '农庄'),float(x),self.read_ptr(obj+0x10)


@pytest.fixture
def canvas(ui_root):
    result=RetainedHUDCanvas(ui_root,width=1280,height=720)
    yield result
    result.destroy()


def work(uid=1,**values):
    return dict(dict(uid=uid,name='城墙',x=0.,percent=42,assigned=2),**values)


def test_world_meter_returns_raw_ids_only_after_actual_visible_paint(canvas):
    rows=[work(('construction',1),sx=100),work(('construction',2),sx=300),work(('construction',3),sx=1400)]
    visible=overlay.draw_construction(canvas,rows,[0,1,2],lambda tier:100+tier*800,
        'Microsoft YaHei UI',viewport=(0,0,1280,720))
    assert visible==frozenset((1,))
    assert len(canvas.find_withtag('advisor_construction'))==3
    assert {r['uid'] for r in overlay.list_only_rows([work(1),work(2),work(3)],visible)}=={2,3}


@pytest.mark.parametrize('sx,y,visible',((-60,80,False),(-40,80,True),(1320,80,True),(1340,80,False),
    (100,-12,False),(100,-4,True),(100,720,False),(100,712,True)))
def test_partial_meter_visibility_uses_actual_meter_not_camera_or_caption(canvas,sx,y,visible):
    result=overlay.draw_construction(canvas,[work(('construction',7),sx=sx)],[0],lambda _:y,
        'Microsoft YaHei UI',viewport=(0,0,1280,720))
    assert bool(result)==visible


def test_split_union_suppresses_only_bars_actually_painted_in_either_view(canvas):
    p1=overlay.draw_construction(canvas,[work(('construction',10),sx=100)],[0],lambda _:90,
        'Microsoft YaHei UI',(0,0,1280,360))
    p2=overlay.draw_construction(canvas,[work(('construction',11),sx=900)],[0],lambda _:250,
        'Microsoft YaHei UI',(0,0,1280,360))
    rows=[work(10),work(11),work(12)]
    assert overlay.list_only_rows(rows,p1|p2)==(rows[2],)
    assert overlay.list_only_rows(rows,())==tuple(rows)  # world bars disabled


def test_visible_list_update_hides_prior_items_without_changing_world_bars(canvas):
    data=(work(1,x=-10),)
    overlay.draw_construction_lists(canvas,data,1280,720,'Microsoft YaHei UI')
    world=overlay.draw_construction(canvas,[work(('construction',1),sx=100)],[0],lambda _:500,'Microsoft YaHei UI')
    overlay.draw_construction_lists(canvas,data,1280,720,'Microsoft YaHei UI',visible_uids=world)
    assert not canvas._construction_list_painter.bounds
    assert canvas.find_withtag('advisor_construction')
    assert all(canvas.itemcget(i,'state')=='hidden' for i in canvas.find_withtag('advisor_construction_lists'))


@pytest.mark.parametrize('stable,count,capacity',((False,0,6),(False,5,6),(True,0,3),(True,2,3)))
def test_actual_read_only_farm_snapshot_distinguishes_empty_farm_and_stable(stable,count,capacity):
    image=FacilityImage();target=image.farm(stable=stable,count=count,capacity=capacity)
    value=reader.facility_stock_snapshot(image,image,target,image.scene,10.)
    assert value['count']==count and value['capacity']==capacity and value['stable']==stable
    assert value['capacity_kind']==('current' if stable else 'base')
    assert value['observed']==10. and value['x']==0.


def test_biome_subclass_reads_declared_fields_without_method_invocation():
    image=FacilityImage();target=image.farm(name='北欧农庄')
    image.method_info=Mock(side_effect=AssertionError('No game method should be called'))
    assert reader.facility_stock_snapshot(image,image,target,image.scene,0.)['count']==4
    image.method_info.assert_not_called()


def test_payable_uses_only_actual_same_gameobject_farm_component():
    image=FacilityImage();farm=image.farm();obj=image.component('PayableUpgrade',{},'Farmhouse2(Clone)')
    native=image.read_ptr(obj+0x10);farm_native=farm[3];go=image.read_ptr(native+0x20)
    image.put(farm_native+0x20,'<Q',go)
    array=image.read_ptr(go+0x20);image.put(array+32,'<I4xQ',114,farm_native);image.put(go+0x30,'<Q',3)
    target=(obj,'农庄',0.,native)
    assert reader.facility_stock_snapshot(image,image,target,image.scene,0.)['count']==4


@pytest.mark.parametrize('change',('foundation','inactive','scene','native_reused'))
def test_unbuilt_foreign_or_reused_facilities_never_publish_false_capacity(change):
    image=FacilityImage();target=image.farm(caption='Farmhouse0(Clone)' if change=='foundation' else None)
    if change=='inactive':image.set_active_cache(target[0],0)
    if change=='scene':image.use_hierarchy_scene_root(target[0],999)
    if change=='native_reused':target=(*target[:3],target[3]+0x100)
    assert reader.facility_stock_snapshot(image,image,target,image.scene,0.) is None


def test_missing_collection_is_unknown_not_zero_but_valid_empty_remains_zero():
    image=FacilityImage();target=image.farm(count=0)
    assert reader.facility_stock_snapshot(image,image,target,image.scene,0.)['count']==0
    image.put(target[0]+0x88,'<Q',0)
    value=reader.facility_stock_snapshot(image,image,target,image.scene,1.)
    assert value['count'] is None and value['capacity']==6


def test_off_and_paused_facility_sampler_do_no_extra_process_reads():
    image=FacilityImage();targets=(image.farm(),);service=reader.FacilityStocks()
    count=len(image.reads)
    assert service.read(image,image,targets,(1,2),image.scene,0.,False)==()
    assert service.read(image,image,targets,(1,2),image.scene,0.,True,True)==()
    assert len(image.reads)==count
    assert service.read(image,image,targets,(1,2),image.scene,0.,True)
    count=len(image.reads)
    for i in range(1,100):service.read(image,image,targets,(1,2),image.scene,i/100,True)
    assert len(image.reads)==count
    assert service.read(image,image,targets,(1,2),image.scene,1.,False)==()
    assert service.latest==() and service.pending is None and len(image.reads)==count


def test_roster_batches_publish_atomically_and_limit_work(monkeypatch):
    image=FacilityImage();targets=tuple(image.farm(x=float(i)) for i in range(30))
    # Exercise the object cap independently of machine load; the following
    # test separately advances the clock and exercises the soft time budget.
    monkeypatch.setattr(reader.time,'perf_counter',lambda:0.)
    service=reader.FacilityStocks()
    assert not service.read(image,image,targets,(1,2),image.scene,0.,True)
    assert not service.read(image,image,targets,(1,2),image.scene,1.,True)
    result=service.read(image,image,targets,(1,2),image.scene,2.,True)
    assert len(result)==30 and service.metrics['max_batch']<=12
    # A removed/reused pointer cannot leave a stale total in the footer.
    result=service.read(image,image,targets[:1],(1,2),image.scene,3.,True)
    assert len(result)==1


def test_soft_time_budget_always_advances_and_never_reads_entire_roster(monkeypatch):
    image=FacilityImage();targets=tuple(image.farm(x=float(i)) for i in range(4))
    clock=[0.];original=reader.facility_stock_snapshot
    def slow(*args):
        clock[0]+=.004
        return original(*args)
    monkeypatch.setattr(reader,'facility_stock_snapshot',slow)
    monkeypatch.setattr(reader.time,'perf_counter',lambda:clock[0])
    service=reader.FacilityStocks()
    for i in range(4):result=service.read(image,image,targets,(1,2),image.scene,float(i),True)
    assert len(result)==4 and service.metrics['max_batch']==1


def test_reader_publishes_stock_without_dormant_detail_or_selected_payable_reads():
    image=FacilityImage();target=image.farm();service=reader.AdvisorReader()
    service.facility=Mock(side_effect=AssertionError('Detail path must remain dormant'))
    result=service.read(image,{'navigation':{'_targets':(target,)}},{'facilities':True},now=0.)
    assert len(result['facility_stock'])==1 and result['facilities']==() and result['detail'] is None
    service.facility.assert_not_called()
    image._scene_generation+=1
    result=service.read(image,{'navigation':{'_targets':()}},{'facilities':True},now=1.)
    assert result['facility_stock']==()


def test_summary_keeps_static_base_capacity_and_never_fabricates_zero():
    data=(dict(uid=1,native=2,stable=False,count=4,capacity=6),
        dict(uid=3,native=4,stable=False,count=2,capacity=6),
        dict(uid=5,native=6,stable=True,count=0,capacity=3))
    tokens=summary_tokens(data)
    assert [(t['kind'],t['count'],t['capacity'],t['sites']) for t in tokens]==[
        ('farm',6,12,2),('stable',0,3,1)]
    assert tokens[0]['capacity_kind']=='base' and tokens[1]['capacity_kind']=='current'
    assert summary_tokens(data+data)==tokens
    unknown=summary_tokens((*data,dict(uid=7,native=8,stable=False,count=None,capacity=6)))[0]
    assert unknown['count'] is None and unknown['value']=='?/18'
    assert not unknown['known']
    assert summary_tokens(())==()
