import ctypes as C,struct
from types import SimpleNamespace as NS
from unittest.mock import Mock
from pathlib import Path
import pytest,pefile
from building_swap_generated import BUILDING_SWAP
from building_downgrade import BuildingDowngrade,CONTRACTS
from building_demolition import verify_contract
from workshop_runtime import WorkshopUnavailable

def test_native_changes_are_limited_to_reviewed_gem_and_building_entries():
 import re
 root=Path(__file__).resolve().parents[1]
 old=(root/'scratch/session_r75/before/trainer_core.cpp').read_text(encoding='utf-8')
 new=(root/'trainer_core.cpp').read_text(encoding='utf-8')
 from native_wallet_contract_r83 import native_before_wallet
 new=native_before_wallet(new)
 def body(source,name):
  found=re.search(r'\b'+name+r'\([^;{}]*\)\s*\{',source);assert found,name
  start=found.end()-1;depth=1;i=start+1
  while depth:
   if source[i]=='{':depth+=1
   elif source[i]=='}':depth-=1
   i+=1
  return source[start:i]
 for name in ('ApplyWalletGate','Core_SetCheat','Core_Detach','ResetProcessCaches'):
  a,b=body(old,name),body(new,name)
  if name=='Core_SetCheat':
   a=a[:a.index('case 2:')]+a[a.index('case 3:'):]
   b=b[:b.index('case 2:')]+b[b.index('case 3:'):]
   assert a==b
  old=old.replace(body(old,name),'{ REVIEWED_'+name+' }',1)
  new=new.replace(body(new,name),'{ REVIEWED_'+name+' }',1)
 new=new.replace('#include "wallet_gems.h"\n','')
 start=new.index('#include "building_swap_generated.h"')
 end=new.index(body(new,'Core_RunBuildingSwap'),start)+len(body(new,'Core_RunBuildingSwap'))
 new=new[:start]+new[end:]
 start=new.index('#include "converted_tower_layout.h"')
 end=new.index('EXPORT_API int __cdecl Core_BindDebugTools',start)
 new=new[:start]+new[end:]
 for addition in ('static bool CoreBattleObserverPrepareAttach(DWORD pid);','if (!CoreBattleObserverPrepareAttach(pid)) return 0;',
                  '#include "battle_observer_native.h"'):
  assert new.count(addition)==1
  new=new.replace(addition,'')
 assert old.split()==new.split()

def test_native_downgrade_contracts_match_local_game(installed_game_image):
 p=pefile.PE(str(installed_game_image),fast_load=True)
 try:verify_contract(NS(module_base=0,read_mem=p.get_data),CONTRACTS)
 finally:p.close()

@pytest.mark.parametrize('original',(0,0xAABBCC))
@pytest.mark.parametrize('fail',(0,1,2))
@pytest.mark.parametrize('stale',(False,True))
def test_same_frame_native_sequence_exception_rollback_and_identity_guard(fail,stale,original):
 k=C.WinDLL('kernel32',use_last_error=True);k.VirtualAlloc.argtypes=[C.c_void_p,C.c_size_t,C.c_ulong,C.c_ulong];k.VirtualAlloc.restype=C.c_void_p
 k.VirtualFree.argtypes=[C.c_void_p,C.c_size_t,C.c_ulong]
 region=k.VirtualAlloc(None,4096,0x3000,0x40);assert region
 ctx=C.create_string_buffer(128);obj=C.create_string_buffer(0x160);cp=C.addressof(ctx);op=C.addressof(obj)
 calls=[]
 CALLBACK=C.CFUNCTYPE(C.c_uint64,C.c_uint64,C.c_uint64,C.c_uint64,C.c_uint64)
 @CALLBACK
 def invoke(info,target,args,exception):
  assert target==op
  value=C.c_int.from_address(C.c_uint64.from_address(args).value).value if args else None
  calls.append((info,value))
  if len(calls)==fail:C.c_uint64.from_address(exception).value=0xBAD
  return 0
 FIELDSET=C.CFUNCTYPE(None,C.c_uint64,C.c_uint64,C.c_uint64)
 @FIELDSET
 def restore(target,field,value):
  assert target==op and field==30
  reference=C.c_uint64.from_address(value).value
  calls.append(('restore',reference))
  C.c_uint64.from_address(op+0x150).value=reference
 struct.pack_into('<Q',obj,0,111 if not stale else 112);struct.pack_into('<Q',obj,16,222)
 struct.pack_into('<Q',obj,0x150,original)
 struct.pack_into('<6Q',ctx,0,C.cast(invoke,C.c_void_p).value,10,20,op,111,222)
 struct.pack_into('<Q',ctx,0x40,cp+0x48);struct.pack_into('<i',ctx,0x48,18);struct.pack_into('<i',ctx,0x60,19)
 struct.pack_into('<3Q',ctx,0x68,30,C.cast(restore,C.c_void_p).value,original)
 try:
  C.memmove(region,BUILDING_SWAP,len(BUILDING_SWAP));result=C.CFUNCTYPE(C.c_uint64,C.c_uint64)(region)(cp)
  stage=struct.unpack_from('<i',ctx,0x58)[0]
  if stale:assert result==0 and stage==-1 and calls==[]
  elif fail:assert result==0 and stage==-2 and calls[-1]==('restore',original) and C.c_uint64.from_address(op+0x150).value==original
  else:assert result==1 and stage==3 and calls==[(10,18),(20,None)]
 finally:k.VirtualFree(region,0,0x8000)

def test_disabled_downgrade_performs_no_reads_or_background_tasks():
 class NoGame:
  def __getattr__(self,key):raise AssertionError(key)
 for _ in range(1000):s=BuildingDowngrade(NoGame());assert not s.inflight and s.command_region is None

def test_stale_scene_rejects_before_any_game_call():
 g=NS(pid=2,_process_generation=1,_scene_generation=1,_feature_epoch=0,scene_identity=lambda:123)
 s=BuildingDowngrade(g)
 with pytest.raises(WorkshopUnavailable):s.downgrade({},('old',))

def test_nearest_target_is_local_bounded_and_ties_never_guessed():
 g=NS(read_ptr=lambda at:9,get_transform_x=lambda obj:0.)
 s=BuildingDowngrade(g);s._environment=lambda:(None,12,None,123)
 s.snapshot=lambda:dict(rows=({'x':20.},))
 with pytest.raises(WorkshopUnavailable):s.nearest()
 s.snapshot=lambda:dict(rows=({'x':-2.},{'x':2.}))
 with pytest.raises(WorkshopUnavailable):s.nearest()
 s.snapshot=lambda:dict(rows=({'x':-1.},{'x':3.}))
 assert s.nearest()==({'x':-1.},123)

def test_role_switches_share_one_visible_row_and_preserve_state(ui_root):
 import tkinter as tk
 from advanced_rules_ui import AdvancedRulesUI
 parent=tk.Frame(ui_root);before=tk.Label(parent,text='before');before.pack()
 keys=('pike_durability','ninja_durability','berserker_durability')
 rows={key:{'row':tk.Frame(parent)} for key in keys}
 for row in rows.values():row['row'].pack()
 after=tk.Label(parent,text='after');after.pack()
 owner=NS(cheat_widgets=rows,cheat_states={key:True for key in keys})
 for theme,selected in [('shogun',keys[1]),('norse_lands',keys[2]),('medieval',keys[0]),('dead_lands',keys[0]),('call_of_olympus',keys[0]),('shogun',keys[1])]:
  AdvancedRulesUI.sync_specialist_row(owner,theme)
  assert parent.pack_slaves()==[before,rows[selected]['row'],after]
  assert all(owner.cheat_states.values())
 parent.destroy()
