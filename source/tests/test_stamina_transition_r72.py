"""F2 action evidence and bounded, scene-stable memory replay."""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from feature_status import set_native_stamina
from feature_memory_ui import FeatureMemoryUI
from runtime_diagnostics import RuntimeDiagnostics
from test_hud_state_r38 import game
from test_feature_memory_r37 import owner
from test_user_fixes_r33 import main


@pytest.mark.parametrize('desired',[True,False])
def test_native_action_receipt_confirms_real_flag_without_addresses(desired):
    g,values,_=game();values[2000]=b'\0' if desired else b'\1'
    g._runtime_diagnostics=RuntimeDiagnostics()
    assert set_native_stamina(g,desired) is True
    receipt=g._native_stamina_last_result
    assert receipt['stage']=='read_after' and receipt['reason']=='confirmed'
    assert receipt['before'] is not desired and receipt['after'] is desired
    assert receipt['write_attempted'] and receipt['write_returned']
    assert receipt['scope_unchanged'] and receipt['address_unchanged']
    event=g._runtime_diagnostics.events[-1]
    assert event['kind']=='native_stamina_operation' and event['success'] is True
    assert not any(key in receipt for key in ('address','scope','pointer','player'))


def test_unreadable_flag_records_prewrite_failure_without_write():
    g,values,_=game();values[2000]=b'\xff';g.write_byte=Mock()
    assert set_native_stamina(g,True) is None
    g.write_byte.assert_not_called()
    assert g._native_stamina_last_result['reason']=='native_flag_unreadable'
    assert not g._native_stamina_last_result['write_attempted']


@pytest.mark.parametrize('change',['scene','generation','process'])
def test_scope_change_while_resolving_never_writes(change):
    g,values,_=game();values[2000]=b'\0';original=g.read_mem
    scope=[g.scene_identity()];g.scene_identity=lambda:scope[0]
    def read(address,size):
        if change=='scene':scope[0]=(100,)+scope[0][1:]
        elif change=='generation':g._scene_generation=1
        else:g._process_generation+=1
        return original(address,size)
    g.read_mem=read;g.write_byte=Mock()
    assert set_native_stamina(g,True) is None
    g.write_byte.assert_not_called()
    assert g._native_stamina_last_result['reason']=='scope_changed_before_write'


def test_static_field_relocation_is_not_written_through_a_stale_address():
    g,values,_=game();values[2000]=b'\0';old=g.read_ptr;static=[2000]
    g.read_ptr=lambda address:static[0] if address==1000+0xB8 else old(address)
    read=g.read_mem
    def relocate(address,size):static[0]=3000;return read(address,size)
    g.read_mem=relocate;g.write_byte=Mock()
    assert set_native_stamina(g,True) is None
    g.write_byte.assert_not_called()
    assert g._native_stamina_last_result['reason']=='address_changed_before_write'


def test_scope_change_after_write_is_unconfirmed_and_never_retried():
    g,values,_=game();values[2000]=b'\0';write=g.write_byte;calls=[]
    def change(address,value):
        calls.append((address,value));result=write(address,value);g._scene_generation=9;return result
    g.write_byte=change
    assert set_native_stamina(g,True) is False
    assert calls==[(2000,1)] and values[2000]==b'\1'
    receipt=g._native_stamina_last_result
    assert receipt['reason']=='scope_changed_after_write' and receipt['write_attempted']
    assert receipt['after'] is None


@pytest.mark.parametrize('write_result,raises,reason',[
    (False,False,'native_write_failed'),(True,False,'native_readback_mismatch'),
    (False,True,'native_stamina_exception')])
def test_failed_or_uncertain_write_has_specific_evidence(write_result,raises,reason):
    g,values,_=game();values[2000]=b'\0';calls=[]
    def write(address,value):
        calls.append((address,value))
        if raises:raise OSError('write unavailable')
        return write_result
    g.write_byte=write
    assert set_native_stamina(g,True) is False
    assert len(calls)==1 and g._native_stamina_last_result['reason']==reason
    assert g._native_stamina_last_result['write_attempted']


def test_main_legacy_restore_failure_keeps_evidence_and_never_layers_native_write():
    g,_,flags=game();flags[1]=True
    g.core.Core_SetCheat=Mock(return_value=0);g.write_byte=Mock()
    g.fingerprint_report={'feature_execution':{}}
    assert main.ProcessHooker.set_cheat(g,1,True) is False
    g.write_byte.assert_not_called()
    result=g._feature_execution['1']
    assert result['native_success'] is False
    assert result['native_steps']['stage']=='legacy_clear'
    assert result['native_steps']['reason']=='legacy_hook_still_enabled'
    assert g.fingerprint_report['feature_execution']['1']==result


def test_main_uncertain_confirmation_retains_off_cleanup_ownership_and_does_not_retry():
    g,values,_=game();values[2000]=b'\0';old=g.write_byte;writes=[]
    def write(address,value):
        writes.append((address,value));result=old(address,value)
        if value:g._scene_generation=9
        return result
    g.write_byte=write
    assert main.ProcessHooker.set_cheat(g,1,True) is False
    receipt=g._feature_execution['1']['native_steps']
    assert receipt['write_returned'] is True and receipt['reason']=='scope_changed_after_write'
    assert g._native_stamina_owned is True and writes==[(2000,1)]
    assert main.ProcessHooker.set_cheat(g,1,False) is True
    assert g._native_stamina_owned is False and values[2000]==b'\0'
    assert writes==[(2000,1),(2000,0)]


def test_main_unreadable_native_flag_records_its_actual_step_without_writes():
    g,values,_=game();values[2000]=b'\xff';g.write_byte=Mock()
    assert main.ProcessHooker.set_cheat(g,1,True) is False
    receipt=g._feature_execution['1']['native_steps']
    assert receipt['stage']=='read_before' and receipt['reason']=='native_flag_unreadable'
    assert receipt['before'] is None and receipt['legacy_after'] is False
    assert receipt['write_attempted'] is False
    g.write_byte.assert_not_called()


def memory_app(tmp_path,monkeypatch):
    app=owner(tmp_path);app.hooker,values,_=game();values[2000]=b'\0'
    app.hooker._scene_generation=5;app.hooker._runtime_diagnostics=RuntimeDiagnostics()
    app.running=True;app._camp_speed=Mock();app._workshop_pending=set()
    app.cheat_states={'infinite_stamina':False,'free_spend':False,'preserve_camps':True}
    app._feature_configs=[{'id':key} for key in app.cheat_states]
    app._memory_current_key='external:a';app._memory_current={'key':'a','label':'A'}
    app.monarch_speed=Mock();app.npc_speed=Mock();app.sync_all_hud_options=Mock()
    app.toggle_master_hud=Mock();app.apply_monarch_speed=Mock();app.apply_npc_speed=Mock()
    app.log=Mock();pending=[];clock=[0.]
    app.root=NS(after=lambda delay,fn:pending.append((delay,fn)))
    monkeypatch.setattr('feature_memory_ui.time.monotonic',lambda:clock[0])
    def toggle(key,**kwargs):app.cheat_states[key]=not app.cheat_states[key];return True
    app.toggle_cheat=Mock(side_effect=toggle)
    def step(now):
        clock[0]=now;delay,fn=pending.pop(0);assert delay==150;fn()
    return app,values,pending,step


def test_memory_waits_for_stable_generation_and_readable_native_flag(tmp_path,monkeypatch):
    app,values,pending,step=memory_app(tmp_path,monkeypatch)
    values[2000]=None
    app.restore_feature_snapshot({'cheats':{'infinite_stamina':True}})
    step(.15);step(.31)
    app.toggle_cheat.assert_not_called()
    app.hooker._scene_generation=6;step(.46)
    values[2000]=b'\0';step(.61)
    app.toggle_cheat.assert_not_called()
    step(.77)
    app.toggle_cheat.assert_called_once_with('infinite_stamina',play_beep=False,diagnostic_origin='memory_restore')
    step(.92)
    assert not pending and app._memory_restore_scene_generation==6
    assert app.cheat_states['preserve_camps'] is True


def test_unready_entry_times_out_without_gameplay_writes_or_success_message(tmp_path,monkeypatch):
    app,values,pending,step=memory_app(tmp_path,monkeypatch)
    values[2000]=b'\xff'
    app.restore_feature_snapshot({'cheats':{'infinite_stamina':True}})
    for index in range(1,15):step(index*.151)
    assert not pending and not app._memory_restore_queue
    app.toggle_cheat.assert_not_called();app.apply_monarch_speed.assert_not_called()
    assert '未恢复' in app.log.call_args.args[0]
    event=app.hooker._runtime_diagnostics.events[-1]
    assert event['kind']=='memory_restore_not_ready' and event['write_attempted'] is False


@pytest.mark.parametrize('boundary',['save','process'])
def test_new_save_or_connection_cancels_pending_restore(tmp_path,monkeypatch,boundary):
    app,_,pending,step=memory_app(tmp_path,monkeypatch)
    app.restore_feature_snapshot({'cheats':{'infinite_stamina':True}})
    if boundary=='save':app._memory_current_key='external:b'
    else:app.hooker._process_generation+=1
    step(.31)
    app.toggle_cheat.assert_not_called()
    assert not pending and not app._memory_restore_queue
    assert '取消' in app.log.call_args.args[0]


def test_changed_scene_is_cancelled_even_before_save_identity_sampler_catches_up(tmp_path,monkeypatch):
    app,_,pending,step=memory_app(tmp_path,monkeypatch)
    original=app.hooker.scene_identity()
    app.restore_feature_snapshot({'cheats':{'infinite_stamina':True}})
    app.hooker.scene_identity=lambda:(99,)+original[1:]
    # The cached save key deliberately still belongs to the old save.
    assert app._memory_current_key=='external:a'
    step(.31)
    app.toggle_cheat.assert_not_called()
    assert not pending and not app._memory_restore_queue


def test_restore_without_initial_scene_never_selects_a_later_scene(tmp_path,monkeypatch):
    app,_,pending,_=memory_app(tmp_path,monkeypatch)
    original=app.hooker.scene_identity;app.hooker.scene_identity=lambda:None
    app.restore_feature_snapshot({'cheats':{'infinite_stamina':True}})
    app.hooker.scene_identity=original
    app.toggle_cheat.assert_not_called()
    assert not pending and not app._memory_restore_queue
    assert app._memory_restore_scope is None


def test_late_ui_callback_does_not_restart_an_expired_entry_restore(tmp_path,monkeypatch):
    app,_,pending,step=memory_app(tmp_path,monkeypatch)
    app.restore_feature_snapshot({'cheats':{'infinite_stamina':True}})
    step(15.)
    app.toggle_cheat.assert_not_called()
    assert not pending and '未恢复' in app.log.call_args.args[0]


def test_scope_change_after_first_operation_cancels_remaining_replay(tmp_path,monkeypatch):
    app,_,pending,step=memory_app(tmp_path,monkeypatch)
    app.restore_feature_snapshot({'cheats':{'free_spend':True,'infinite_stamina':True}})
    step(.31);assert app.toggle_cheat.call_args.args==('free_spend',)
    app.hooker._scene_generation+=1;step(.46)
    assert app.toggle_cheat.call_count==1 and not pending
    assert app.cheat_states['infinite_stamina'] is False


@pytest.mark.parametrize('result',[False,None])
def test_failed_or_unknown_stamina_result_is_not_retried_or_reported_complete(tmp_path,monkeypatch,result):
    app,_,pending,step=memory_app(tmp_path,monkeypatch)
    app.toggle_cheat=Mock(return_value=result)
    app.restore_feature_snapshot({'cheats':{'infinite_stamina':True}})
    step(.31);step(.46)
    assert app.toggle_cheat.call_count==1 and not pending
    assert app._memory_restore_failures==['infinite_stamina']
    assert '部分记忆未恢复' in app.log.call_args.args[0]
    event=app.hooker._runtime_diagnostics.events[-1]
    assert event['kind']=='memory_restore_finished' and event['complete'] is False


def test_unreadable_stamina_after_other_success_waits_without_repeating_that_success(tmp_path,monkeypatch):
    app,values,pending,step=memory_app(tmp_path,monkeypatch)
    app.restore_feature_snapshot({'cheats':{'free_spend':True,'infinite_stamina':True}})
    step(.31);values[2000]=None;step(.46)
    assert app.toggle_cheat.call_count==1
    values[2000]=b'\0';step(.61);step(.76)
    assert [call.args[0] for call in app.toggle_cheat.call_args_list]==['free_spend','infinite_stamina']
    assert not pending
