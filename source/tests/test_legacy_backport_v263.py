"""Isolated tests: no game attach, game functions, save writes or real trainer UI."""
from pathlib import Path
import ast
import ctypes as C
import hashlib
import importlib
import json
import marshal
import struct
import sys
import threading
import time
import types

import pytest
from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'legacy_backport/v2_6_3'
_prior_resource_grants = sys.modules.get('resource_grants')
sys.path.insert(0,str(SOURCE))
try:
    bp = importlib.import_module('legacy_feature_backport')
    prepare = importlib.import_module('tools.prepare_v263_backport')
    package = importlib.import_module('tools.package_v263_backport')
finally:
    sys.path.remove(str(SOURCE))
    if _prior_resource_grants is None:
        sys.modules.pop('resource_grants',None)
    else:
        sys.modules['resource_grants'] = _prior_resource_grants


def legacy_namespace():
    code = marshal.loads((SOURCE/'baseline_main.marshal').read_bytes())
    namespace = {'__name__':'v263_isolated_test','__file__':str(SOURCE/'test.py')}
    exec(code,namespace)
    return namespace


class FakeCore:
    def __init__(self):
        self.enabled = set()
        self.calls = []
        self.attached = False
        self.fail = set()
    def Core_IsAttached(self): return self.attached
    def Core_IsProcessAlive(self): return self.attached
    def Core_Attach(self,pid):
        self.calls.append(('attach',pid)); self.attached = True; return 1
    def Core_SetCheat(self,ident,enabled):
        self.calls.append(('set',ident,enabled))
        if enabled and ident in self.fail: return 0
        self.enabled.add(ident) if enabled else self.enabled.discard(ident)
        return 1
    def Core_GetCheat(self,ident): return int(ident in self.enabled)
    def Core_MaintainHooks(self): self.calls.append(('maintain',))
    def Core_Detach(self): self.calls.append(('detach',)); self.attached=False;self.enabled.clear()
    def Core_BackportStaminaFallback(self,value): self.calls.append(('stamina',value))


def controller():
    legacy, modern = FakeCore(),FakeCore()
    legacy.attached=True
    hooker=types.SimpleNamespace(pid=42,_process_generation=0,_workshop_runtime=None,
        scene_identity=lambda:(1,2,3,4,5,6,7))
    selected=bp.SelectedCore(hooker,legacy,lambda:modern)
    return selected,hooker,legacy,modern


def test_preserved_program_all_method_code_unchanged():
    original = marshal.loads((SOURCE/'baseline_main.marshal').read_bytes())
    wrapper = package.patched_code(original)
    embedded = next(c for c in wrapper.co_consts if isinstance(c,types.CodeType))
    for old,new in zip(original.co_consts,embedded.co_consts):
        if isinstance(old,types.CodeType):
            assert marshal.dumps(old)==marshal.dumps(new)
        elif old not in ('2.6.1','__main__'):
            assert old==new


def test_ui_config_resources_are_one_shot_and_hotkeys_free():
    namespace=legacy_namespace()
    original={c['id']:dict(c) for c in namespace['CHEATS']}
    bp.install(namespace)
    configs={c['id']:c for c in namespace['CHEATS']}
    assert namespace['APP_VERSION']=='2.6.3'
    assert len(configs)==10
    for ident,value in bp.ACTIONS.items():
        assert (configs[ident]['action_currency'],configs[ident]['action_amount'])==value
        assert configs[ident]['vk'] is None and configs[ident]['cheat_id'] is None
        assert not configs[ident]['recommended']
    for ident in ('god_mode','super_build','never_night','unlock_debug'):
        assert configs[ident]==original[ident]
    assert configs['infinite_money']['vk']==original['infinite_money']['vk']
    assert configs['infinite_money']['cheat_id']==original['infinite_money']['cheat_id']
    assert {c['vk'] for c in namespace['_V263_HOTKEY_CHEATS']}=={0x70,0x71,0x72,0x73,0x76,0x77,0x78,0x79}


def test_existing_hotkey_loop_does_not_poll_f5_f6():
    namespace=legacy_namespace();bp.install(namespace)
    keys=[]
    gui=types.SimpleNamespace(running=True,hooker=types.SimpleNamespace(h_process=1),
        root=types.SimpleNamespace(after=lambda *args:None))
    for name in ('open_rights_protection_toolbox','toggle_master_hud_hotkey','toggle_hotkey_deck',
            'toggle_cheat','set_monarch_speed','set_npc_speed'):
        setattr(gui,name,lambda *a,**k:None)
    namespace['user32']=types.SimpleNamespace(GetAsyncKeyState=lambda key:keys.append(key) or 0)
    namespace['time']=types.SimpleNamespace(sleep=lambda _:setattr(gui,'running',False))
    namespace['TrainerGUI'].hotkey_listener_loop(gui)
    assert 0x74 not in keys and 0x75 not in keys
    assert 0x70 in keys and 0x79 in keys and 0x7A in keys and 0x7B in keys


def test_selected_features_never_write_original_flags():
    selected,hooker,legacy,modern=controller()
    for ident in (1,2,3,6): assert selected.set_cheat(ident,1)
    assert not any(c[0]=='set' for c in legacy.calls)
    assert selected.set_cheat(0,1) and legacy.Core_GetCheat(0)
    assert selected.set_cheat(7,1) and legacy.Core_GetCheat(7)
    assert selected.get_cheat(6)==1
    assert [c for c in modern.calls if c[0]=='attach']==[('attach',42)]
    assert selected.set_cheat(2,0)
    assert selected.get_cheat(3)==1
    assert selected.set_cheat(3,0)
    assert selected.get_cheat(2)==0 and selected.get_cheat(3)==0


def test_retired_native_refills_rejected_and_never_persist():
    selected,hooker,legacy,modern=controller()
    for ident in (4,5):
        assert selected.set_cheat(ident,1)==0
        assert selected.set_cheat(ident,0)==1
        assert selected.get_cheat(ident)==0
    assert not legacy.calls and not modern.calls


def test_failed_wallet_enable_rolled_back_and_stamina_has_r35_fallback():
    selected,hooker,legacy,modern=controller();modern.fail={1,2}
    assert selected.set_cheat(2,1)==0
    assert ('set',2,0) in modern.calls
    assert selected.set_cheat(1,1)==1 and selected.stamina
    assert ('stamina',1) in modern.calls
    assert selected.set_cheat(1,0)==1 and not selected.stamina


def test_maintenance_never_blocks_on_action_lock():
    selected,hooker,legacy,modern=controller()
    selected.set_cheat(2,1)
    ready=threading.Event();done=threading.Event()
    def hold():
        with selected.lock:
            ready.set();done.wait(3)
    thread=threading.Thread(target=hold);thread.start();assert ready.wait(1)
    before=len(modern.calls);start=time.perf_counter()
    selected.maintain();selected.request_wall()
    elapsed=time.perf_counter()-start
    done.set();thread.join()
    assert elapsed<.1 and len(modern.calls)==before
    assert ('maintain',) in legacy.calls


def test_queued_old_scene_grant_cancelled_without_execute():
    selected,hooker,legacy,modern=controller()
    selected.worker=types.SimpleNamespace(is_alive=lambda:True)
    calls=[];finished=threading.Event()
    assert selected.submit('grant',lambda:calls.append('grant'),lambda value,error:(calls.append(error),finished.set()))
    hooker._process_generation+=1
    worker=threading.Thread(target=selected._run,daemon=True);worker.start()
    assert finished.wait(1)
    assert 'grant' not in calls and '取消' in calls[0]
    assert not any(c[0]=='attach' for c in modern.calls)


def test_detach_restores_migrated_core_and_clears_scene_cache():
    selected,hooker,legacy,modern=controller()
    selected.set_cheat(1,1);selected.set_cheat(6,1)
    hooker._workshop_runtime=object()
    selected.detach()
    assert not modern.attached and not legacy.attached and not selected.stamina
    assert hooker._workshop_runtime is None and hooker._process_generation==1


def test_connection_warms_resolver_once_before_ui_actions():
    selected,hooker,legacy,modern=controller()
    facade=bp.CoreFacade(selected)
    assert facade.Core_Attach(42)
    assert selected.set_cheat(2,1)
    assert selected.set_cheat(6,1)
    assert [call for call in modern.calls if call[0]=='attach']==[('attach',42)]


def test_existing_radar_ticks_f2_f3_without_wall_or_speed():
    namespace=legacy_namespace()
    statuses=[]
    namespace['ProcessHooker'].get_boss_status=lambda self:statuses.append('original status') or None
    bp.install(namespace)
    selected,holder,legacy,modern=controller()
    selected.set_cheat(1,1);selected.set_cheat(2,1)
    hooker=namespace['ProcessHooker'].__new__(namespace['ProcessHooker'])
    hooker.h_process=1;hooker.module_base=1;hooker._selected=selected
    gui=types.SimpleNamespace(running=True,hooker=hooker,applied_monarch_speed=1.0,
        cheat_states={'infinite_stamina':True,'free_spend':True,'invulnerable_walls':False},
        root=types.SimpleNamespace(after=lambda *args:None))
    namespace['time']=types.SimpleNamespace(sleep=lambda _:setattr(gui,'running',False))
    namespace['TrainerGUI'].radar_monitor_loop(gui)
    assert statuses==['original status']
    assert ('maintain',) in modern.calls
    assert not any(call[0]=='maintain' for call in legacy.calls)
    before=len(modern.calls);hooker.get_boss_status()
    assert len(modern.calls)==before


def test_retired_legacy_patch_bytes_are_exact_original():
    raw=(ROOT/'scratch/v261_backport/baseline_core.dll').read_bytes()
    updated,changes=prepare.retired_core(raw)
    assert updated==(SOURCE/'trainer_core.dll').read_bytes()
    covered=set()
    for change in changes:
        covered.update(range(change['offset'],change['offset']+change['span']))
    assert all(a==b or index in covered for index,(a,b) in enumerate(zip(raw,updated)))
    seed=bytes.fromhex(json.loads((ROOT/'scratch/user_fixes_r33/compat_applied.json').read_text(encoding='utf-8'))['seed'])
    keys=struct.unpack('<8I',hashlib.sha256(seed).digest())
    for change in changes:
        patch_at=change['offset'];span=change['span'];capacity=(span-8)//4
        at=patch_at-(88+capacity*4);ident=change['id']
        size,count=struct.unpack_from('<2i',updated,patch_at)
        orig_size=struct.unpack_from('<i',updated,at+80)[0]
        original=prepare.decrypt(struct.unpack_from(f'<{capacity}I',updated,at+88),keys[ident%8]^0x3C6EF372,orig_size)
        patch=prepare.decrypt(struct.unpack_from(f'<{capacity}I',updated,patch_at+8),keys[ident%8]^0xA5B3C1D0,size)
        assert original==patch


def test_helpers_and_grants_are_exact_r35_implementation():
    frozen=ROOT/'version_archives/2026-10-14_v3.0.0_R35_地图全面核查修复/source'
    old=ast.parse((frozen/'KingdomTrainer.pyw').read_text(encoding='utf-8'))
    node=next(c for c in old.body if isinstance(c,ast.ClassDef) and c.name=='ProcessHooker')
    source_functions={m.name:ast.dump(m,include_attributes=False) for m in node.body if isinstance(m,ast.FunctionDef)}
    helper=ast.parse((SOURCE/'runtime_helpers.py').read_text(encoding='utf-8'))
    for function in helper.body:
        if isinstance(function,ast.FunctionDef):
            assert ast.dump(function,include_attributes=False)==source_functions[function.name]
    for name in ('resource_grants.py','workshop_runtime.py','map_site_catalog.py'):
        assert (SOURCE/name).read_bytes()==(frozen/name).read_bytes()


def test_limited_native_maintenance_cannot_touch_speeds_or_wall_hp():
    source=(SOURCE/'native/trainer_core.cpp').read_text(encoding='utf-8')
    part=source[source.index('EXPORT_API void __cdecl Core_MaintainHooks() {'):source.index('// One-Click Game File Modding')]
    assert 'MaintainNpcSpeed' not in part and 'base_walk' not in part
    assert 'MaintainWallProtection' not in part and 'MaintainCitizenProtection' not in part
    assert '0x44C' in part and '0x3F8' in part
    assert part.count('RefreshWalletGate()')==1
    assert 'cheatId!=1 && cheatId!=2 && cheatId!=3 && cheatId!=6' in source


def test_actual_action_button_uses_label_not_on_off(ui_root):
    import tkinter as tk
    namespace=legacy_namespace();bp.install(namespace)
    row=tk.Frame(ui_root,highlightthickness=1)
    button=tk.Button(row)
    gui=types.SimpleNamespace(cheat_states={'full_coins':True,'full_gems':True},
        cheat_widgets={'full_coins':{'row':row,'button':button}})
    namespace['TrainerGUI'].update_cheat_ui(gui,'full_coins')
    assert button.cget('text')=='+5 金币' and not gui.cheat_states['full_coins']
    row.destroy()


def test_one_grant_calls_native_once_and_syncs_wallet():
    # Load this version explicitly: a root resource_grants cache may coexist.
    spec=importlib.util.spec_from_file_location('legacy_v263_resource_grants_test',SOURCE/'resource_grants.py')
    legacy_grants=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy_grants)
    calls=[];values={0:8,1:2};scope=(1,2,3,4,5,6,7)
    pointers={100+0x58:200,200+0x80:300,200+0x88:0,300+0x10:301,
        300+0xE8:400,400+0x10:401}
    game=types.SimpleNamespace(is_gameplay_ready=lambda:True,scene_identity=lambda:scope,
        get_managers_inst=lambda:100,read_ptr=lambda at:pointers.get(at,0),
        read_byte=lambda at:1,read_int=lambda at:0,
        wallet_currency=lambda wallet,currency:values[currency],
        audit_wallet=lambda *a,**k:None,core=types.SimpleNamespace(Core_GetCheat=lambda _:0))
    def managed(obj,info,*args):
        calls.append((obj,info,args))
        if info=='AddCurrency': values[args[0]]+=args[1]
    runtime=types.SimpleNamespace(refresh_scene=lambda:None,check_scene=lambda:None,
        method_info=lambda obj,name,count:name,managed_info=managed)
    for currency,amount in ((0,5),(1,1)):
        before=len(calls)
        result=legacy_grants.grant_resource(game,runtime,currency,amount)
        assert result['after']==result['before']+amount
        assert len(calls)==before+2 and calls[-2][1]=='AddCurrency'
        assert calls[-1][1]=='SendWalletCurrencyCount'


def test_update_version_order_excludes_newer_versions():
    namespace=legacy_namespace();parse=namespace['parse_version_tuple']
    for old in ('2.4.2','2.6.0','2.6.1','2.6.2'): assert parse(old)<parse('2.6.3')
    for version in ('2.6.3','2.7.0','3.0.0'): assert not parse(version)<parse('2.6.3')


def test_stamina_off_resets_fatigue_and_food_buff():
    writes=[];mgr,kingdom,player,steed=0x100000,0x110000,0x120000,0x130000
    pointers={mgr+0x58:kingdom,kingdom+0x80:player,player+0x190:steed}
    game=types.SimpleNamespace(is_gameplay_ready=lambda:True,get_managers_inst=lambda:mgr,
        read_ptr=lambda at:pointers.get(at,0),is_valid_ptr=lambda ptr:ptr>0x10000,
        write_float=lambda address,value:writes.append((address,value)))
    assert bp.runtime_helpers.reset_steed_stamina(game,False)
    assert writes==[(steed+0x44C,1.0),(steed+0x448,0.0),(steed+0x3F8,0.0)]
    writes.clear();game.is_gameplay_ready=lambda:False
    assert not bp.runtime_helpers.reset_steed_stamina(game,False) and not writes


def test_wall_maintenance_invokes_game_repair_and_never_writes_hp(monkeypatch):
    import map_site_catalog
    mgr,kingdom,player,order,collection,array,wall,damage=(0x100000+i*0x10000 for i in range(8))
    pointers={mgr+0x58:kingdom,kingdom+0x80:player,kingdom+0x310:order,
        order+0x10:collection,collection+0x10:array,array+0x20:wall,
        wall+0x10:wall+999,wall+0x78:damage,damage+0x10:damage+999}
    integers={collection+0x18:1,wall+0x50:2,damage+0x104:1}
    calls=[]
    runtime=types.SimpleNamespace(class_name=lambda obj:'List`1' if obj==collection else 'Wall' if obj==wall else '',
        managed=lambda obj,name:calls.append((obj,name)))
    game=types.SimpleNamespace(is_gameplay_ready=lambda:True,_workshop_lock=threading.RLock(),
        _get_workshop_runtime=lambda:runtime,get_managers_inst=lambda:mgr,
        read_ptr=lambda at:pointers.get(at,0),read_int=lambda at:integers.get(at,0))
    monkeypatch.setattr(map_site_catalog,'native_site',lambda game,obj:(obj,101))
    bp.runtime_helpers.maintain_wall_invulnerability(game)
    assert calls==[(wall,'UpdateInvunerableState')]
    calls.clear();integers[damage+0x104]=0
    bp.runtime_helpers.maintain_wall_invulnerability(game)
    assert not calls
