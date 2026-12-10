"""Remote scope/cost selection, restoration and hotkey/UI regression."""
import ast,concurrent.futures,ctypes as C,importlib.machinery,json,sys,threading,time,types
from pathlib import Path
import pytest
from basic_actions import BasicActions,collection,WorkshopUnavailable
from basic_ui import BasicUI,configs,BASIC_ACTIONS

ROOT=Path(__file__).resolve().parents[1]

def service():
    value=BasicActions.__new__(BasicActions)
    value.lock=threading.RLock();value.enabled={'fast_beggars':False,'archers_no_queue':False}
    value.multiplier=4;value.records={};value.metrics={'passes':0,'last_ms':0,'writes':0}
    value.scope=None;value.authority_scope=None;value.authoritative=False;value.pending=None
    return value

def test_only_selected_generation_field_changes_and_off_restores(monkeypatch):
    s=service();obj=0x100000;values={obj+36:120.,obj+32:2.,obj+40:9.};writes=[]
    s.game=types.SimpleNamespace(read_ptr=lambda at:obj+999,read_float=lambda at:values[at],
        write_float=lambda at,value:(writes.append((at,value)),values.update({at:value})))
    s._identity=lambda *args:(obj,123,'camp',b'')
    r=types.SimpleNamespace(fields=lambda obj:{'spawnInterval':36,'maxBeggars':32,'hungerInterval':40})
    s._apply(r,obj,'spawnInterval','fast_beggars',123)
    assert writes==[(obj+36,30.)] and values[obj+32]==2 and values[obj+40]==9
    s._restore('fast_beggars');assert values[obj+36]==120 and len(writes)==2

def test_repeated_multipliers_do_not_compound():
    s=service();obj=0x100000;current=[200.]
    s.game=types.SimpleNamespace(read_ptr=lambda at:123,read_float=lambda at:current[0],write_float=lambda at,v:current.__setitem__(0,v))
    s._identity=lambda *args:(obj,1,'house',b'')
    r=types.SimpleNamespace(fields=lambda obj:{'_cooldownOfSpawning':0x140})
    s._apply(r,obj,'_cooldownOfSpawning','fast_beggars',1);assert current[0]==50
    s.multiplier=8;s._apply(r,obj,'_cooldownOfSpawning','fast_beggars',1);assert current[0]==25
    s._restore();assert current[0]==200

def test_queue_only_spacing_changes_not_shooting_or_following():
    s=service();obj=0x100000;values={obj+0xE4:.11,obj+0xE0:2.3,obj+0x50:1.7};writes=[]
    s.game=types.SimpleNamespace(read_ptr=lambda at:123,read_float=lambda at:values[at],
        write_float=lambda at,v:(writes.append((at,v)),values.update({at:v})))
    s._identity=lambda *args:(obj,1,'archer',b'')
    r=types.SimpleNamespace(fields=lambda obj:{'_unitSpacingAtWall':0xE4,'_minDistanceFromWall':0xE0,'shootCooldownTime':0x50})
    s._apply(r,obj,'_unitSpacingAtWall','archers_no_queue',1)
    assert writes==[(obj+0xE4,0)] and values[obj+0xE0]==2.3 and values[obj+0x50]==1.7
    s._restore();assert values[obj+0xE4]==.11

def test_restore_does_not_touch_destroyed_or_other_mod_changed_objects():
    for alive,current,expected in ((False,0,0),(True,.5,0),(True,0,1)):
        s=service();calls=[];obj=0x100000;value=[current]
        s.records[(obj,'x')]={'obj':obj,'native':123,'offset':36,'original':120.,'last':0.,'key':'fast_beggars'}
        def write(at,desired):calls.append((at,desired));value[0]=desired;return True
        s.game=types.SimpleNamespace(read_ptr=lambda at:123 if alive else 0,read_float=lambda at:value[0],write_float=write)
        s._restore();assert len(calls)==expected and not s.records

def test_disabled_service_does_zero_reads_or_work():
    s=service();s.executor=types.SimpleNamespace(submit=lambda *a:pytest.fail('disabled submission'))
    s.game=types.SimpleNamespace(scene_identity=lambda:pytest.fail('disabled memory read'))
    for _ in range(100):s.tick()

def test_one_hz_scheduling_does_not_block_on_worker():
    s=service();s.enabled['fast_beggars']=True;s.executor=concurrent.futures.ThreadPoolExecutor(max_workers=1)
    s.next_tick=0.;s.future=None;s.last_error=0.;started=threading.Event();release=threading.Event()
    s.game=types.SimpleNamespace(scene_identity=lambda:(1,2),_workshop_lock=threading.RLock())
    s._maintain=lambda:(started.set(),release.wait(2))
    before=time.perf_counter();s.tick();assert time.perf_counter()-before<.1 and started.wait(1)
    future=s.future
    for _ in range(100):s.tick()
    assert s.future is future;release.set();s.executor.shutdown()

def test_player_selector_never_uses_remote_peer_wallet(monkeypatch):
    s=service();ptrs={2+0x80:1000,2+0x88:2000,1000+0x10:1010,2000+0x10:2010}
    s.game=types.SimpleNamespace(scene_identity=lambda:(1,2),read_ptr=lambda a:ptrs.get(a,0),read_byte=lambda a:int(a==2000+0x220))
    monkeypatch.setattr('basic_actions.native_site',lambda _game,p:(2010,1) if p==2000 else None)
    assert s._player(None)==2000 and s._player(None,2)==2000
    with pytest.raises(WorkshopUnavailable):s._player(None,1)

def test_native_transaction_selects_real_house_price_and_only_one_command():
    s=service();scope=(1,2,3);calls=[]
    state={'scope':scope,'player':1000,'player_number':1,'player_x':0,'camps':[
        {'key':3000,'kind':'CitizenHousePayable','x':3,'count':3,'price':5,'members':[]},
        {'key':4000,'kind':'BeggarCamp','x':100,'count':2,'price':1,'members':[5000]}]}
    s.inspect=lambda *a:state
    ptrs={1000+0x10:1010,1000+0xF0:2000,2000+0x10:2010,3000+0x10:3010,5000+0x10:5010}
    def transact(payload,receipt):
        calls.append(list(payload));receipt[0]=1;receipt[2]=20;receipt[3]=15;receipt[4]=5;return 1
    s.game=types.SimpleNamespace(_workshop_lock=threading.RLock(),read_ptr=lambda a:ptrs.get(a,0),module_base=0x100000,
        scene_identity=lambda:scope,core=types.SimpleNamespace(Core_RemoteCommerce=transact))
    r=types.SimpleNamespace(fields=lambda obj:{'price':32,'_interactingPlayer':160},exports=lambda:{'il2cpp_runtime_invoke':12},
        method_info=lambda *args:12345,check_scene=lambda:None)
    s._runtime=lambda:r
    result=s.execute('recruit');assert result['target']['price']==5 and calls[0][20]==5 and calls[0][21]==2
    calls.clear();s.execute('recruit',4000);assert calls[0][20]==1 and calls[0][4]==5000 and calls[0][21]==1
    calls.clear()
    with pytest.raises(WorkshopUnavailable):s.execute('recruit',3000,expected_price=1)
    assert not calls

def test_full_or_empty_targets_never_submit():
    s=service();s.game=types.SimpleNamespace(_workshop_lock=threading.RLock())
    s.inspect=lambda *a:{'camps':[],'shops':[],'player':1,'scope':(1,2)};s._runtime=lambda:None
    for action in ('recruit','bow','hammer'):
        with pytest.raises(WorkshopUnavailable):s.execute(action)

def test_hotkey_definitions_no_conflicting_combinations():
    rows=configs();keys=[(c['vk'],c['modifiers']) for c in rows if c['vk'] is not None]
    assert len(set(keys))==len(keys)
    assert {(r['hotkey_name'],r['id']) for r in rows}>={('F5','remote_recruit'),('F6','remote_bow'),('Shift+F6','remote_hammer')}
    assert all(not r['recommended'] for r in rows)

def test_existing_money_modes_are_kept_and_policy_explicit():
    for states,word in (({},'正常消费'),({'free_spend':True},'不扣'),({'wallet_capacity':True},'只花已有'),({'treasury_link':True},'正常扣款')):
        owner=types.SimpleNamespace(cheat_states=states)
        assert word in BasicUI.basic_money_policy(owner)
        assert owner.cheat_states==states

def test_foundation_card_uses_existing_dark_controls(ui_root):
    import tkinter as tk
    m=importlib.machinery.SourceFileLoader('ui_basic_r36',str(ROOT/'KingdomTrainer.pyw')).load_module()
    owner=m.TrainerGUI.__new__(m.TrainerGUI)
    owner.root=ui_root;owner.cheat_states={};owner.cheat_widgets={};owner._basic_configs=configs()
    frame=tk.Frame(ui_root)
    owner.build_basic_facilities(frame);frame.update_idletasks()
    assert set(owner.cheat_widgets)=={c['id'] for c in configs()}
    assert frame.winfo_reqwidth()<950
    owner._remote_pending=True;owner.paint_basic_button('remote_bow')
    assert owner.cheat_widgets['remote_bow']['button'].cget('state')=='disabled'
    frame.destroy()

def test_wheel_cannot_change_generation_combo():
    source=(ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8')
    method=next(n for n in ast.walk(ast.parse(source)) if isinstance(n,ast.FunctionDef) and n.name=='_hud_dark_choice')
    assert 'Menubutton' in ast.get_source_segment(source,method)
    assert 'Combobox' not in ast.get_source_segment(source,method)

def test_world_transaction_does_not_raw_write_money_or_recruit_counter():
    source=(ROOT/'basic_actions.py').read_text(encoding='utf-8')
    body=next(n for n in ast.walk(ast.parse(source)) if isinstance(n,ast.FunctionDef) and n.name=='execute')
    text=ast.get_source_segment(source,body)
    assert 'write_int' not in text and 'write_float' not in text and 'AddCurrency' not in text
    assert text.count('Core_RemoteCommerce(')==1


def test_failed_speed_change_restores_multiplier_and_disables_real_state():
    s=service();s.enabled['fast_beggars']=True
    s.game=types.SimpleNamespace(_workshop_lock=threading.RLock(),scene_identity=lambda:(1,2))
    s._runtime=lambda:types.SimpleNamespace(invoke=lambda *args:1)
    s._has_world_auth=lambda runtime:True
    restored=[];s._restore=lambda key:restored.append(key)
    def fail():raise WorkshopUnavailable('write failed')
    s._maintain=fail
    with pytest.raises(WorkshopUnavailable):s.set_feature('fast_beggars',True,8)
    assert s.multiplier==4 and not s.enabled['fast_beggars'] and restored==['fast_beggars']


def test_menu_refresh_replaces_choices_with_actual_prices(ui_root):
    import tkinter as tk
    m=importlib.machinery.SourceFileLoader('ui_refresh_basic_r36',str(ROOT/'KingdomTrainer.pyw')).load_module()
    owner=m.TrainerGUI.__new__(m.TrainerGUI)
    owner.root=ui_root;owner.cheat_states={};owner.cheat_widgets={};owner._basic_configs=configs()
    frame=tk.Frame(ui_root);owner.build_basic_facilities(frame)
    owner.hooker=types.SimpleNamespace(h_process=1,pid=1,scene_identity=lambda:(1,2))
    owner._workshop_executor=types.SimpleNamespace(submit=lambda task:None);owner._workshop_jobs=[]
    BasicUI.refresh_basic_status(owner)
    finish=owner._workshop_jobs.pop()[1]
    finish({'scope':(1,2),'player_number':1,'coins':7,'camps':[
        {'key':123,'name':'居民屋','x':16,'count':2,'price':5}],
        'shops':[{'role':'bow','stock':1,'maximum':4,'price':2}]})
    menu=owner._camp_menu.nametowidget(owner._camp_menu.cget('menu'))
    assert menu.index('end')==1 and '2人' in menu.entrycget(1,'label')
    assert owner._camp_targets[menu.entrycget(1,'label')]==(123,5)
    assert '金币 7' in owner._basic_status.get() and '弓 1/4' in owner._basic_status.get()
    frame.destroy()


def test_hotkeys_require_physical_press_and_match_modifiers_and_focus(monkeypatch):
    from importlib.util import module_from_spec, spec_from_loader
    import os

    loader = importlib.machinery.SourceFileLoader('ui_basic_hotkeys', str(ROOT/'KingdomTrainer.pyw'))
    app = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(app)
    game_pid, other_pid, app_pid = 1, 999, os.getpid()
    frames = [
        (game_pid, False, {0x11, 0x74}, ['fast_beggars']),
        (game_pid, False, {0x74}, []),                # Releasing Ctrl must not recruit.
        (game_pid, False, set(), []),
        (other_pid, False, {0x74}, []),
        (game_pid, False, {0x74}, []),                # Refocus must not dispatch a held key.
        (game_pid, False, set(), []),
        (game_pid, False, {0x10, 0x75}, ['remote_hammer']),
        (game_pid, False, set(), []),
        (app_pid, True, {0x74}, []),                 # A focused text field owns the keys.
    ]
    calls = []
    frame = 0
    owner = types.SimpleNamespace(running=True, hooker=types.SimpleNamespace(pid=game_pid, h_process=1),
                                 toggle_cheat=calls.append)
    owner.root = types.SimpleNamespace(after=lambda delay, callback: callback())

    def get_pid(window, output):
        pid, typing, _, _ = frames[frame]
        owner._basic_typing = typing
        output._obj.value = pid

    def next_frame(_interval):
        nonlocal frame
        assert calls == frames[frame][3]
        calls.clear()
        frame += 1
        owner.running = frame < len(frames)

    api = types.SimpleNamespace(GetAsyncKeyState=lambda vk: 0x8000 if vk in frames[frame][2] else 0,
                                GetForegroundWindow=lambda: 1, GetWindowThreadProcessId=get_pid)
    monkeypatch.setattr(app, 'user32', api)
    monkeypatch.setattr(app, 'time', types.SimpleNamespace(sleep=next_frame))
    monkeypatch.setattr(app, 'record_exception', lambda *args: pytest.fail('Shortcut loop raised unexpectedly'))
    app.TrainerGUI.hotkey_listener_loop(owner)
    assert frame == len(frames)


def test_uncertain_balance_notification_never_displays_zero_cost():
    messages=[]
    owner=types.SimpleNamespace(paint_basic_button=lambda key:None,log=lambda message:messages.append(message),
        overlay=types.SimpleNamespace(notify_workshop=lambda *a:None),_basic_status=types.SimpleNamespace(set=lambda *a:None))
    BasicUI.finish_remote_action(owner,'remote_bow',{'action':'bow','target':{'price':2},
        'before':20,'after':-1,'free':False,'player':1,'status':2})
    assert '2金币' in messages[0] and '待核对' in messages[0] and '0金币' not in messages[0]






def test_unverified_build_cannot_call_fixed_world_authority_rva():
    from basic_actions import WORLD_AUTH_PREFIX,WORLD_AUTH_RVA
    s=service();s.game=types.SimpleNamespace(module_base=0x100000,read_mem=lambda *a:b'\x90'*len(WORLD_AUTH_PREFIX))
    r=types.SimpleNamespace(invoke=lambda *a:pytest.fail('unverified native call'))
    with pytest.raises(WorkshopUnavailable):s._has_world_auth(r)
    s.game.read_mem=lambda address,count:WORLD_AUTH_PREFIX
    calls=[];r.invoke=lambda rva:calls.append(rva) or 1
    assert s._has_world_auth(r) and calls==[WORLD_AUTH_RVA]


def test_disconnected_pending_transaction_ends_with_explicit_error():
    s=service();s.pending=None
    with pytest.raises(WorkshopUnavailable,match='游戏连接已变化'):s.resolve_pending()
