import ctypes as C,struct
from pathlib import Path
import pytest
from converted_tower_fields import FIELDS,INDEX as IX,MAGIC
from converted_tower_generated import CONVERTED_TOWER
from converted_towers import era_highest
from workshop_runtime import WorkshopUnavailable


def chain():
 return {i:dict(level=i,next=i+1 if i<6 else None,stone=i in (2,3),iron=i in (4,5)) for i in range(7)}

@pytest.mark.parametrize('age,level',[(0,2),(1,2),(2,4),(3,6)])
def test_first_reversion_respects_current_era(age,level):assert era_highest(chain(),age)['level']==level

def test_incomplete_upgrade_chain_rejected():
 d=chain();d.pop(4)
 with pytest.raises(WorkshopUnavailable):era_highest(d,3)

def test_cycle_rejected():
 d=chain();d[3]['next']=2
 with pytest.raises(WorkshopUnavailable):era_highest(d,3)

class Simulation:
 def __init__(self,fail=0,stock=False,incomplete=False,stale=False,not_removed=False):
  self.keep=[];self.calls=[];self.errors=[];self.fail=fail;self.incomplete=incomplete;self.not_removed=not_removed;self.parents={};self.stock=stock
  self.ctx=(C.c_uint64*len(FIELDS))();self.cp=C.addressof(self.ctx)
  self.old=self.component(100);self.stamp=self.component(200);self.newgo=self.buf(128);self.oldgo=self.buf(128);self.prefabgo=self.buf(128)
  self.oldgonative=self.buf(128);self.newgonative=self.buf(128);self.prefabgonative=self.buf(128)
  self.put(self.oldgo+16,self.oldgonative);self.put(self.newgo+16,self.newgonative);self.put(self.prefabgo+16,self.prefabgonative)
  C.c_byte.from_address(self.oldgonative+0x47).value=1
  for obj in (self.old,self.stamp):self.put(self.ptr(obj+16)+32,self.oldgonative)
  self.prefab=self.component(300);self.put(self.ptr(self.prefab+16)+32,self.prefabgonative)
  self.newstamp=self.component(200);self.header=self.buf();self.put(self.header+24,self.newgo);C.c_int.from_address(self.header+48).value=2;self.put(self.newstamp+32,self.header);self.cc=self.component(400);self.persistent=self.component(100);self.tower=self.component(500)
  for obj in (self.cc,self.persistent,self.tower,self.newstamp):self.put(self.ptr(obj+16)+32,self.newgonative)
  C.c_byte.from_address(self.persistent+32).value=1;C.c_byte.from_address(self.persistent+112).value=1
  C.c_int.from_address(self.cc+32).value=100;C.c_float.from_address(self.cc+36).value=100
  C.c_int.from_address(self.tower+32).value=6
  self.oldtr=self.buf();self.newtr=self.buf();self.parent=self.buf();self.parents[self.oldtr]=self.parent;self.parents[self.newtr]=0
  self.boxtrue=self.buf();C.c_byte.from_address(self.boxtrue+16).value=1
  self.vec=self.buf();struct.pack_into('<3f',(C.c_char*128).from_address(self.vec),16,1.5,2,3)
  self.quat=self.buf();struct.pack_into('<4f',(C.c_char*128).from_address(self.quat),16,0,0,0,1)
  self.methods={};n=1
  for name in ('get_go','get_transform','get_parent','set_parent','get_position','set_position','get_rotation','set_rotation','get_scale','set_scale','asset_swap','instantiate','register_object','get_component','force_complete','destroy','persistent_contains','tower_contains','set_active','drop_stock'):
   self.methods[n]=name;self.set(name,n);n+=1
  self.set('magic',MAGIC);self.set('version',1);self.set('old',self.old);self.set('old_class',100 if not stale else 101);self.set('old_native',self.ptr(self.old+16));self.set('old_go_native',self.oldgonative)
  self.set('carrier',self.stamp);self.set('prefab',self.prefab);self.set('construction_class',400);self.set('persistent_class',100);self.set('tower_class',500);self.set('level_offset',32);self.set('build_total_offset',32);self.set('build_done_offset',36);self.set('level',6)
  self.set('stamp_class',200);self.set('stamp_type',1004);self.set('construction_type',1001);self.set('persistent_type',1002);self.set('tower_type',1003);self.set('one',1)
  self.set('route',65535);self.set('header_id',2)
  if stock:
   self.item=self.component(600);self.itemgo=self.buf();self.itemtr=self.buf();self.itemparent=self.oldtr
   self.put(self.itemgo+16,self.buf());self.put(self.ptr(self.item+16)+32,self.ptr(self.itemgo+16));self.parents[self.itemtr]=self.itemparent
   self.items=self.buf();self.put(self.items+32,self.item);self.stockdata=self.buf(128);struct.pack_into('<6Q',(C.c_char*128).from_address(self.stockdata),0,self.item,600,self.ptr(self.item+16),0,0,0)
   self.set('stock_count',1);self.set('stock_array',self.items);self.set('stock_data',self.stockdata)
  CB=C.CFUNCTYPE(C.c_uint64,C.c_uint64,C.c_uint64,C.c_void_p,C.c_void_p)
  self.callback=CB(self.invoke);self.set('invoke',C.cast(self.callback,C.c_void_p).value)
 def buf(self,size=128):
  b=C.create_string_buffer(size);self.keep.append(b);return C.addressof(b)
 def component(self,klass):
  p=self.buf(512);self.put(p,klass);self.put(p+16,self.buf());return p
 def ptr(self,p):return C.c_uint64.from_address(p).value
 def put(self,p,v):C.c_uint64.from_address(p).value=v
 def set(self,key,value):self.ctx[IX[key]]=value
 def get(self,key):return self.ctx[IX[key]]
 def invoke(self,info,obj,args,exc):
  try:return self.run(info,obj,args,exc)
  except Exception as e:self.errors.append(repr(e));self.put(exc,0xBAD);return 0
 def run(self,info,obj,args,exc):
  name=self.methods[info];self.calls.append(name)
  if len(self.calls)==self.fail:self.put(exc,0xBAD);return 0
  a=[self.ptr(args+i*8) for i in range(3)] if args else [0,0,0]
  if name=='get_go':return {self.stamp:self.oldgo,self.prefab:self.prefabgo,**({self.item:self.itemgo} if self.stock else {})}[obj]
  if name=='get_transform':return {self.oldgo:self.oldtr,self.newgo:self.newtr,**({self.itemgo:self.itemtr} if self.stock else {})}[obj]
  if name=='get_parent':return self.parents[obj]
  if name=='set_parent':self.parents[obj]=a[0];return 0
  if name in ('get_position','get_scale'):return self.vec
  if name=='get_rotation':return self.quat
  if name=='asset_swap':assert a[0]==self.prefabgo;return self.prefabgo
  if name=='instantiate':assert a[0]==self.prefabgo;return self.newgo
  if name=='register_object':assert C.c_int.from_address(a[1]).value==2;return 0
  if name=='get_component':return {1001:self.cc,1002:self.persistent,1003:self.tower,1004:self.newstamp}[a[0]]
  if name=='force_complete':
   if self.incomplete:C.c_float.from_address(self.cc+36).value=0
   return 0
  if name in ('persistent_contains','tower_contains'):return self.boxtrue
  if name=='destroy':
   obj=a[0]
   if obj==self.oldgo:
    if self.not_removed:return 0
    for p in (self.old,self.stamp,self.oldgo):self.put(p+16,0)
   elif obj==self.newgo:
    for p in (self.cc,self.persistent,self.tower,self.newgo):self.put(p+16,0)
   else:raise AssertionError('unexpected destroy')
   return 0
  if name=='drop_stock':
   assert self.stock and obj==self.item and self.parents[self.itemtr]==self.parent
   assert not self.ptr(self.old+16)
   return 0
  if name=='set_active':C.c_byte.from_address(self.oldgonative+0x47).value=1
  return 0
 def execute(self):
  k=C.WinDLL('kernel32');k.VirtualAlloc.argtypes=[C.c_void_p,C.c_size_t,C.c_ulong,C.c_ulong];k.VirtualAlloc.restype=C.c_void_p;k.VirtualFree.argtypes=[C.c_void_p,C.c_size_t,C.c_ulong]
  region=k.VirtualAlloc(None,4096,0x3000,0x40);assert region
  try:
   C.memmove(region,CONVERTED_TOWER,len(CONVERTED_TOWER));result=C.CFUNCTYPE(C.c_uint64,C.c_void_p)(region)(self.cp)
   assert not self.errors,self.errors
   return result
  finally:k.VirtualFree(region,0,0x8000)

@pytest.mark.parametrize('stock',(False,True))
def test_complete_native_transaction(stock):
 s=Simulation(stock=stock);assert s.execute()==1;assert s.get('stage')==4;assert not s.ptr(s.old+16);assert s.ptr(s.newgo+16)
 assert s.calls[-1]==('drop_stock' if stock else 'destroy')
 if stock:assert s.parents[s.itemtr]==s.parent and s.ptr(s.item+16) and s.get('stock_drop_count')==1

@pytest.mark.parametrize('fail',range(1,33))
def test_managed_failures_leave_original_or_completed_replacement(fail):
 s=Simulation(fail=fail,stock=True);result=s.execute()
 if result:
  assert s.get('stage')==4 and not s.ptr(s.old+16)
 else:
  assert C.c_int64(s.get('stage')).value==-2 and s.ptr(s.old+16)
  assert not s.get('new_go') or not s.ptr(s.newgo+16)
  assert s.parents[s.itemtr]==s.itemparent

def test_stale_object_is_not_touched():
 s=Simulation(stale=True);assert s.execute()==0;assert not s.calls

def test_force_complete_must_actually_complete():
 s=Simulation(incomplete=True);assert s.execute()==0;assert C.c_int64(s.get('stage')).value==-2;assert s.ptr(s.old+16)


def test_ordinary_swap_and_protected_core_bodies_unchanged():
 import re
 root=Path(__file__).resolve().parents[1]
 old=(root/'scratch/session_r80/before/trainer_core.cpp').read_text(encoding='utf8');new=(root/'trainer_core.cpp').read_text(encoding='utf8')
 from native_wallet_contract_r83 import native_before_wallet
 new=native_before_wallet(new)
 block=new[new.index('#include "converted_tower_layout.h"'):new.index('EXPORT_API int __cdecl Core_BindDebugTools')]
 rest=new.replace(block,'')
 for addition in ('static bool CoreBattleObserverPrepareAttach(DWORD pid);','if (!CoreBattleObserverPrepareAttach(pid)) return 0;',
                  '#include "battle_observer_native.h"','Core_BattleObserverStop();'):
  assert rest.count(addition)==1
  rest=rest.replace(addition,'')
 assert old.split()==rest.split()
@pytest.mark.parametrize('branch',('Baker','Ballista','TowerKnight','FireTower'))
@pytest.mark.parametrize('age,expected',[(1,2),(2,4),(3,6)])
def test_all_hermit_branches_use_real_reverse_edge_and_era(monkeypatch,branch,age,expected):
 import converted_towers as mod,feature_memory
 from types import SimpleNamespace as NS
 ptr={};integers={};buffers={};fields={};components={};numbers={}
 def text(address,value):
  raw=value.encode('utf-16le');integers[address+16]=len(value);buffers[address+20]=raw
 catalog=[]
 for i in range(7):
  obj=10000+i*1000;pay=obj+100;tower=obj+200;go=obj+300;nextref=obj+400;array=obj+500;edge=obj+600;tag=obj+700;specialref=obj+800
  catalog.append(dict(id=i,obj=obj,native=obj+900,go=go,name='Tower'+str(i)))
  components[obj]={'PayableUpgrade':pay,'Tower':tower};fields[pay]={'nextPrefab':32,'passengerUpgrades':40,'requiresStoneTech':48,'requiresIronTech':49}
  numbers[(tower,'level')]=i;numbers[(pay,'requiresStoneTech')]=int(i in (2,3));numbers[(pay,'requiresIronTech')]=int(i in (4,5))
  ptr[pay+32]=nextref if i<6 else 0;ptr[nextref+16]=go+1000
  ptr[pay+40]=array;integers[array+24]=1 if i>=4 else 0;ptr[array+32]=edge;fields[edge]={'tag':16,'prefab':24};ptr[edge+16]=tag;text(tag,mod.TAGS[branch]);ptr[edge+24]=specialref;ptr[specialref+16]=999999
 specialobj=80000;catalog.append(dict(id=333,obj=specialobj,native=8888,go=999999,name='Tower Special'));components[specialobj]={branch:123}
 targetobj=90000;actualprefab=91000;components[targetobj]={'PrefabID':actualprefab};fields[actualprefab]={'prefabID':32};integers[actualprefab+32]=333;numbers[(777,'furthestUnlockedTech')]=age
 g=NS(read_ptr=lambda p:ptr.get(p,0),read_int=lambda p:integers.get(p,0),read_mem=lambda p,n:buffers.get(p,b'')[:n])
 r=NS(fields=lambda p:fields.get(p,{}),class_name=lambda p:'CampaignSaveData' if p==777 else '')
 monkeypatch.setattr(mod,'attached_components',lambda g,r,p:components.get(p,{}));monkeypatch.setattr(mod,'number',lambda g,r,p,k,*_:numbers.get((p,k)))
 class Reader:
  def __init__(self,g):self.campaign=777
  def sample(self):return None
 monkeypatch.setattr(feature_memory,'SaveIdentityReader',Reader)
 s=mod.ConvertedTowers(NS(game=g));result=s.lower(r,dict(obj=targetobj,converted=branch),catalog)
 assert result['level']==expected and result['age']==age and result['converted_id']==333
 # Catalog membership alone never proves a Hermit conversion.
 catalog[-1]['go']=444444
 with pytest.raises(WorkshopUnavailable,match='转换链'):s.lower(r,dict(obj=targetobj,converted=branch),catalog)


def test_old_tower_must_actually_be_removed_before_success():
 s=Simulation(not_removed=True,stock=True);assert s.execute()==0
 assert C.c_int64(s.get('stage')).value==-2 and s.ptr(s.old+16)
 assert not s.ptr(s.newgo+16) and s.parents[s.itemtr]==s.itemparent
