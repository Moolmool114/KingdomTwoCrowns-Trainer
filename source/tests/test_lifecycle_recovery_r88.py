"""R88 lifecycle regressions with synthetic processes and no game or UI window."""
import ast
import copy
import ctypes
import logging
import threading
from concurrent.futures import Future
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from campaign_tools_ui import CampaignToolsUI, campaign_close_guard
from feature_memory_ui import FeatureMemoryUI
from standalone_runtime import init_ui_dispatch, post_ui, drain_ui
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable

ROOT = Path(__file__).resolve().parents[1]


def method(class_name, name, globals_=None):
    tree = ast.parse((ROOT / 'KingdomTrainer.pyw').read_text(encoding='utf-8'))
    classes = (class_name, 'TrainerGUIBase') if class_name == 'TrainerGUI' else (class_name,)
    node = copy.deepcopy(next(member for kind in classes for cls in tree.body
        if isinstance(cls, ast.ClassDef) and cls.name == kind
        for member in cls.body if isinstance(member, ast.FunctionDef) and member.name == name))
    node.decorator_list = []
    module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    scope = dict(globals_ or {})
    exec(compile(module, 'KingdomTrainer.pyw', 'exec'), scope)
    return scope[name]


class Dialog:
    def __init__(self): self.closed = False
    def winfo_exists(self): return not self.closed
    def destroy(self): self.closed = True


def test_worker_posts_without_tk_and_drain_isolates_exceptions(monkeypatch):
    after = Mock(side_effect=AssertionError('worker must not access Tcl'))
    owner = NS(root=NS(after=after)); init_ui_dispatch(owner); seen = []
    clock = [0.]
    monkeypatch.setattr('standalone_runtime.perf_counter', lambda:clock[0])
    monkeypatch.setattr('crownwatch_ui.idle_work.input_waiting', lambda:False)
    def fail():
        clock[0] += .004
        raise ValueError('isolated')
    def post():
        post_ui(owner, fail)
        post_ui(owner, lambda: seen.append('second'))
    thread = threading.Thread(target=post); thread.start(); thread.join(1)
    assert not thread.is_alive() and not after.called and not seen
    assert drain_ui(owner) and not seen
    assert not drain_ui(owner) and seen == ['second'] and not after.called


def test_worker_without_dispatch_never_enters_tk():
    owner=NS(root=NS(after=Mock())); result=[]
    thread=threading.Thread(target=lambda:result.append(post_ui(owner,lambda:None)))
    thread.start();thread.join(1)
    assert result==[False] and not owner.root.after.called


def reconcile_owner(transition, identity):
    dialog=Dialog()
    owner=NS(hooker=NS(_process_generation=7,_process_identity=identity),
        feature_memory=NS(remember=Mock()),_memory_transition_identity=transition,
        _memory_waiting_entry=True,_memory_guard_pending=True,_memory_choice='previous',
        _memory_current=None,_memory_current_key=None,_memory_cached_snapshot=None,
        _memory_sampling_paused=True,_memory_dialog=dialog,_memory_restore_generation=2,
        _memory_sailing=True,_memory_source_key='old',_memory_old_snapshot={'cheats':{}},
        _memory_deferred_switches=['BUILD_ALL_AUTO'],_workshop_states={},cheat_states={},
        _memory_persist=Mock(),update_cheat_ui=Mock(),log=Mock())
    return owner,dialog


def test_intentional_same_process_reconnect_preserves_transition():
    identity=(77,123.5);owner,dialog=reconcile_owner(identity,identity)
    method('TrainerGUI','reconcile_new_process',{'CHEATS':[]})(owner,7)
    assert owner._memory_waiting_entry and owner._memory_guard_pending and owner._memory_choice=='previous'
    assert owner._memory_sailing and owner._memory_source_key=='old' and owner._memory_deferred_switches
    assert not dialog.closed and not owner._memory_sampling_paused and owner._memory_transition_identity is None


@pytest.mark.parametrize('transition,identity',[(None,None),((77,123.5),(77,124.5)),((77,123.5),None)])
def test_unknown_or_different_process_does_not_inherit_transition(transition,identity):
    owner,dialog=reconcile_owner(transition,identity)
    method('TrainerGUI','reconcile_new_process',{'CHEATS':[]})(owner,7)
    assert not owner._memory_waiting_entry and not owner._memory_guard_pending
    assert owner._memory_choice is None and dialog.closed and not owner._memory_sampling_paused
    assert not owner._memory_sailing and owner._memory_source_key is None
    assert owner._memory_deferred_switches==[] and owner._memory_orphaned_switches[0][1]==('BUILD_ALL_AUTO',)


class Immediate:
    def submit(self, operation, *args):
        future=Future()
        try: future.set_result(operation(*args))
        except Exception as error: future.set_exception(error)
        return future


def transition_owner(readiness, result=(True,False,'closed')):
    game=NS(_workshop_lock=threading.RLock(),h_process=1,pid=77,_process_identity=(77,123.5),
        _advanced_close_errors=[],is_gameplay_ready=readiness,clear_scene_caches=Mock(),
        set_workshop_switch=Mock(return_value=result))
    def detach(**kwargs):game.h_process=None;game.pid=None
    game.detach=Mock(side_effect=detach)
    owner=NS(hooker=game,_memory_busy=False,_memory_current={'key':'a'},_memory_current_key='external:a',
        _memory_waiting_entry=False,_memory_cached_key=None,_memory_cached_snapshot=None,_memory_transport=None,
        _memory_restore_generation=0,_memory_engine='external',_memory_sampling_paused=True,
        feature_memory=NS(data={'guard':True},remember=Mock()),_workshop_jobs=[],_workshop_executor=Immediate(),
        _save_identity_reader=NS(due=0),feature_memory_snapshot=lambda:{'cheats':{},'workshop':{'BUILD_ALL_AUTO':True}},
        _memory_persist=Mock(),_memory_clear_display=Mock(),show_memory_transition=Mock(),log=Mock())
    return owner


def finish_jobs(owner):
    for future,callback in list(owner._workshop_jobs):
        try: value=future.result()
        except Exception as error: value=error
        callback(value)
    owner._workshop_jobs=[]


def test_transition_exception_retains_unconfirmed_and_original_identity():
    def failure():raise RuntimeError('injected readiness failure')
    owner=transition_owner(failure)
    FeatureMemoryUI.memory_leave(owner);finish_jobs(owner)
    assert owner.hooker.h_process and not owner._memory_busy and not owner._memory_sampling_paused
    assert owner._memory_deferred_switches==['BUILD_ALL_AUTO']
    assert owner._memory_deferred_identity==(77,123.5) and owner._memory_close_failures


@pytest.mark.parametrize('actual',[True,None])
def test_transition_requires_explicit_false_readback(actual):
    owner=transition_owner(lambda:True,(True,actual,'not confirmed'))
    FeatureMemoryUI.memory_leave(owner);finish_jobs(owner)
    assert owner._memory_deferred_switches==['BUILD_ALL_AUTO'] and owner._memory_close_failures
    assert owner._memory_transition_identity==(77,123.5)


def test_automatic_construction_readback_mismatch_is_failure():
    core=NS(Core_WriteByte=lambda address,value:1,Core_ReadByte=lambda address:1)
    runtime=NS(core=core,refresh_scene=Mock(),static_switch_address=lambda code:123)
    with pytest.raises(WorkshopUnavailable,match='尚未检测'):
        WorkshopRuntime.set_switch(runtime,'BUILD_ALL_AUTO',False)


def test_cursor_preference_and_failed_basic_ownership_survive_display_clear():
    var=NS(set=Mock());basic=NS(enabled={'worker_courage':True})
    owner=NS(cheat_states={'mouse_pointer':True,'preserve_camps':True,'fast_coins':True},
        hooker=NS(_basic_actions=basic),update_cheat_ui=Mock(),monarch_speed=var,npc_speed=var,
        overlay=NS(map_popup=None),_workshop_states={})
    FeatureMemoryUI._memory_clear_display(owner)
    assert owner.cheat_states=={'mouse_pointer':True,'preserve_camps':True,'fast_coins':False}
    assert basic.enabled=={'worker_courage':True}


def test_old_profile_cannot_toggle_cursor():
    game=NS(scene_identity=lambda:('scene',),pid=77,_process_generation=1,_scene_generation=1)
    owner=NS(hooker=game,_camp_speed=NS(set=Mock()),_feature_configs=[{'id':'mouse_pointer'}],
        cheat_states={'mouse_pointer':False},_memory_current_key='x',_memory_restore_generation=0,
        _memory_restore_step=Mock())
    FeatureMemoryUI.restore_feature_snapshot(owner,{'cheats':{'mouse_pointer':True}})
    assert owner._memory_restore_queue==[] and owner.cheat_states['mouse_pointer'] is False


def test_refused_exit_does_not_stop_journal():
    journal=NS(stop=Mock(),prepared=Mock())
    owner=NS(_campaign_options={},_campaign_future=None,_campaign_journal=journal,
        _campaign_drain=Mock(),_advisor_wake=Mock(),running=True)
    assert campaign_close_guard(lambda o:False)(owner) is False
    assert owner.running and not journal.stop.called and not journal.prepared.called


def test_confirmed_close_stops_and_flushes_campaign_async():
    journal=NS(stop=Mock(),prepared=Mock(return_value=({'data':1},5)),write=Mock(return_value=5))
    callbacks=[];completed=[]
    owner=NS(_campaign_options={},_campaign_journal=journal,_campaign_future=None,
        root=NS(after=lambda delay,cb:callbacks.append(cb)),log=Mock())
    def submit(kind,work):
        owner._campaign_future=Immediate().submit(work);return True
    owner._campaign_submit=submit
    owner._campaign_drain=lambda:setattr(owner,'_campaign_future',None)
    assert CampaignToolsUI.finish_campaign_on_close(owner,lambda:completed.append(True)) is None
    assert not completed and journal.stop.call_args.args==('软件关闭',)
    callbacks.pop()()
    assert completed==[True] and journal.write.called


def test_failed_close_keeps_workers_and_sampling_and_never_destroys():
    def fail(**kwargs):raise RuntimeError('detach failed')
    owner=NS(hooker=NS(h_process=1,detach=fail),running=True,_memory_workers_active=True,
        _memory_sampling_paused=False,_native_closing=False,_native_detached=threading.Event(),
        cheat_states={},exit_survey_gate=lambda:True,camp_rules_to_keep=lambda:(),log=Mock(),
        shutdown_standalone_runtime=Mock(),applied_monarch_speed=1.,applied_npc_speed=1.,
        overlay=NS(close=Mock()),root=NS(destroy=Mock()))
    env=dict(wintypes=wintypes,ctypes=ctypes,kernel32=NS(GetExitCodeProcess=lambda *args:0),
        record_diagnostic_event=Mock(),record_exception=Mock(),debug_logger=logging.getLogger(__name__),
        messagebox=NS(showerror=Mock()),winmm=None)
    assert method('TrainerGUI','on_close',env)(owner) is False
    assert owner.running and owner._memory_workers_active and not owner._memory_sampling_paused
    assert not owner._native_closing and not owner._native_detached.is_set()
    assert not owner.shutdown_standalone_runtime.called and not owner.root.destroy.called


def test_speed_requires_native_success_and_does_not_claim_failure():
    core=NS(Core_IsAttached=lambda:True,Core_SetMonarchSpeed=lambda value:0,Core_MaintainHooks=Mock())
    game=NS(core=core,monarch_speed_multiplier=1.)
    native=method('ProcessHooker','set_monarch_speed',{'ctypes':ctypes})
    assert native(game,2.) is False and game.monarch_speed_multiplier==1. and not core.Core_MaintainHooks.called
    core2=NS(Core_IsAttached=lambda:True,Core_MaintainHooks=Mock())
    assert native(NS(core=core2,monarch_speed_multiplier=1.),2.) is False
    var=NS(get=lambda:2.,set=Mock());labels=NS(config=Mock());notices=NS(notify_workshop=Mock())
    gui=NS(hooker=NS(set_monarch_speed=lambda speed:False),applied_monarch_speed=1.,monarch_speed=var,
        lbl_monarch_val=labels,overlay=notices,log=Mock())
    apply=method('TrainerGUI','apply_monarch_speed',{'memory_allowed':lambda owner:True})
    assert apply(gui,2.,True) is False and gui.applied_monarch_speed==1.
    assert not labels.config.called and var.set.call_args.args==(1.,)


def test_deferred_switches_never_write_to_different_or_unknown_process():
    for identity in ((88,123.5),None):
        game=NS(h_process=1,_process_identity=identity,set_workshop_switch=Mock())
        owner=NS(hooker=game,_memory_busy=False,_memory_current=None,_memory_sailing=False,
            feature_memory=NS(visit=lambda row,engine:'external:a'),_memory_deferred_switches=['BUILD_ALL_AUTO'],
            _memory_deferred_identity=(77,123.5),_memory_persist=Mock(),refresh_memory_rows=Mock(),
            cache_feature_memory=Mock(),log=Mock(),_workshop_jobs=[])
        FeatureMemoryUI.memory_enter(owner,{'key':'a','label':'A'})
        assert not game.set_workshop_switch.called and owner._memory_deferred_switches==['BUILD_ALL_AUTO']
        assert not owner._workshop_jobs and owner.log.called


def test_detach_preserves_live_handle_when_cleanup_not_confirmed(monkeypatch):
    import diagnostic_incidents
    monkeypatch.setattr(diagnostic_incidents,'record_process_end',lambda *args:None)
    state={'attached':True}
    def detach_core():state['attached']=False
    core=NS(Core_IsAttached=lambda:state['attached'],Core_IsProcessAlive=lambda:True,
            Core_Detach=Mock(side_effect=detach_core))
    rules=NS(close=Mock(side_effect=RuntimeError('restore failed')))
    game=NS(core=core,h_process=19,pid=77,module_base=900,_advanced_rules=rules,
        audit_wallet=Mock(),_basic_close_errors=[])
    env=dict(debug_logger=logging.getLogger(__name__),record_lifecycle=Mock(),STAGE_GAME_DISCONNECTED='detached')
    with pytest.raises(RuntimeError,match='连接清理尚未确认'):
        method('ProcessHooker','detach',env)(game)
    assert game.h_process==19 and game.pid==77 and state['attached'] and not core.Core_Detach.called


def test_dead_process_can_detach_after_cleanup_failure(monkeypatch):
    import diagnostic_incidents
    monkeypatch.setattr(diagnostic_incidents,'record_process_end',lambda *args:None)
    state={'attached':True}
    core=NS(Core_IsAttached=lambda:state['attached'],Core_IsProcessAlive=lambda:False,
            Core_Detach=Mock(side_effect=lambda:state.update(attached=False)))
    game=NS(core=core,h_process=19,pid=77,module_base=900,_advanced_rules=NS(close=Mock(side_effect=RuntimeError('gone'))),
        audit_wallet=Mock(),_basic_close_errors=[],clear_scene_caches=Mock())
    env=dict(debug_logger=logging.getLogger(__name__),record_lifecycle=Mock(),STAGE_GAME_DISCONNECTED='detached')
    assert method('ProcessHooker','detach',env)(game) is True
    assert game.h_process is None and game.pid is None and core.Core_Detach.called


def test_queued_game_action_cannot_cross_scene_or_process():
    from standalone_runtime import post_game_ui
    game=NS(pid=77,_process_generation=2,_scene_generation=3,_feature_epoch=4)
    owner=NS(hooker=game,running=True,root=NS(after=Mock()));init_ui_dispatch(owner)
    seen=[];post_game_ui(owner,lambda:seen.append('old'))
    game._scene_generation+=1;drain_ui(owner)
    assert not seen
    post_game_ui(owner,lambda:seen.append('current'));drain_ui(owner)
    assert seen==['current']
    post_game_ui(owner,lambda:seen.append('after exit'));owner.running=False;drain_ui(owner)
    assert seen==['current']


def test_successful_close_stops_workers_only_after_detach():
    observed=[]
    owner=NS(running=True,_memory_workers_active=True,_memory_sampling_paused=False,_native_closing=False,
        _native_detached=threading.Event(),cheat_states={},exit_survey_gate=lambda:True,
        camp_rules_to_keep=lambda:(),log=Mock(),applied_monarch_speed=1.,applied_npc_speed=1.,
        overlay=NS(),root=NS(),finish_campaign_on_close=lambda finish:finish(),
        _finish_confirmed_close=lambda:True)
    def detach(**kwargs):
        observed.append((owner.running,owner._memory_workers_active,owner._memory_sampling_paused,owner._native_closing))
        owner.hooker.h_process=None
    owner.hooker=NS(h_process=1,detach=detach)
    owner.shutdown_standalone_runtime=lambda:setattr(owner,'_memory_workers_active',False)
    env=dict(wintypes=wintypes,ctypes=ctypes,kernel32=NS(GetExitCodeProcess=lambda *args:0),
        record_diagnostic_event=Mock(),record_exception=Mock(),debug_logger=logging.getLogger(__name__),
        messagebox=NS(showerror=Mock()),winmm=None)
    assert method('TrainerGUI','on_close',env)(owner) is True
    assert observed==[(True,True,True,True)]
    assert not owner.running and not owner._memory_workers_active and owner._native_detached.is_set()


def test_disconnect_preserves_independent_cursor_and_camp_preferences():
    callbacks=[];owner=NS(running=True,_memory_workers_active=True,_memory_sampling_paused=False,
        hooker=NS(h_process=1,_process_generation=1),overlay=NS(hide=Mock()),
        cheat_states={'mouse_pointer':True,'preserve_camps':True,'unlock_debug':True,
                      'debug_menu_localize':True,'ordinary':True},
        update_ui_status=Mock(),update_cheat_ui=Mock(),log=Mock())
    def attach():owner.hooker.h_process=None;return False
    owner.hooker.attach=attach
    env=dict(time=NS(sleep=lambda seconds:setattr(owner,'running',False)),
        post_ui=lambda obj,callback:callbacks.append(callback),record_exception=Mock(),debug_logger=Mock(),
        connection_notice=lambda hooker:'disconnected')
    method('TrainerGUI','process_monitor_loop',env)(owner)
    assert owner.cheat_states=={'mouse_pointer':True,'preserve_camps':True,'unlock_debug':True,
                                'debug_menu_localize':True,'ordinary':False}


def test_new_connection_does_not_write_speeds_from_previous_process():
    callbacks = []
    game = NS(h_process=0, pid=10, module_base=100, _process_generation=3,
              set_monarch_speed=Mock(), set_npc_speed=Mock())
    def attach():
        game.h_process=1
        return True
    game.attach=attach
    owner=NS(hooker=game, running=True, _memory_workers_active=True,
        _memory_sampling_paused=False, applied_monarch_speed=3., applied_npc_speed=2.,
        detect_game_version=Mock(return_value=None), sync_all_hud_options=Mock(),
        reconcile_new_process=Mock())
    report=Mock()
    env=dict(time=NS(sleep=lambda seconds:setattr(owner,'running',False)),
        post_ui=lambda obj,callback:callbacks.append(callback), record_exception=report,
        debug_logger=Mock())
    method('TrainerGUI','process_monitor_loop',env)(owner)
    assert owner._memory_sampling_paused and not report.called
    callbacks[-1]()
    owner.reconcile_new_process.assert_called_once_with(3)
    game.set_monarch_speed.assert_not_called()
    game.set_npc_speed.assert_not_called()


def test_transition_submission_failure_keeps_unconfirmed_switches():
    owner=transition_owner(lambda:True)
    owner._workshop_executor=NS(submit=Mock(side_effect=RuntimeError('queue stopped')))
    FeatureMemoryUI.memory_leave(owner)
    assert not owner._memory_busy and not owner._memory_sampling_paused
    assert owner._memory_deferred_switches==['BUILD_ALL_AUTO'] and owner._memory_close_failures


@pytest.mark.parametrize('actual,unresolved',[(False,False),(True,True),(None,True)])
def test_deferred_recheck_requires_confirmed_off_before_profile_restore(actual,unresolved):
    game=NS(h_process=1,_process_identity=(77,123.5),scene_identity=lambda:('m','k','g'),
            set_workshop_switch=Mock(return_value=(True,actual,'readback')))
    owner=NS(hooker=game,_memory_busy=False,_memory_current=None,_memory_sailing=False,
        feature_memory=NS(visit=lambda row,engine:'external:a'),_memory_deferred_switches=['BUILD_ALL_AUTO'],
        _memory_deferred_identity=(77,123.5),_memory_persist=Mock(),refresh_memory_rows=Mock(),
        cache_feature_memory=Mock(),log=Mock(),_workshop_jobs=[],_workshop_executor=Immediate(),
        _memory_guard_pending=False,_memory_choice=None,_memory_restore_for_entry=Mock())
    FeatureMemoryUI.memory_enter(owner,{'key':'a','label':'A'});finish_jobs(owner)
    assert bool(owner._memory_deferred_switches) is unresolved
    assert owner._memory_restore_for_entry.called is not unresolved


def test_ui_queue_close_does_not_continue_workshop_callbacks():
    from workshop_ui import WorkshopUI
    future=Future();future.set_result('completed')
    callback=Mock();owner=NS(running=True,root=NS(after=Mock()),_workshop_jobs=[(future,callback)],
                            _workshop_executor=NS(shutdown=Mock()))
    init_ui_dispatch(owner);post_ui(owner,lambda:setattr(owner,'running',False))
    WorkshopUI.workshop_tick(owner)
    assert not callback.called and not owner.root.after.called


def test_pending_confirmed_exit_does_not_cancel_queued_archive_flush():
    from workshop_ui import WorkshopUI
    executor=NS(shutdown=Mock())
    owner=NS(running=False,_close_waiting=True,root=NS(after=Mock()),_workshop_executor=executor)
    WorkshopUI.workshop_tick(owner)
    assert not executor.shutdown.called and not owner.root.after.called


def test_game_key_pressed_during_close_is_not_replayed_after_close_refusal():
    from standalone_runtime import post_game_ui
    owner=NS(running=True,_native_closing=True,hooker=NS(),root=NS(after=Mock()))
    init_ui_dispatch(owner);called=Mock()
    assert post_game_ui(owner,called) is False
    owner._native_closing=False;drain_ui(owner)
    assert not called.called and owner._ui_callbacks.empty()
