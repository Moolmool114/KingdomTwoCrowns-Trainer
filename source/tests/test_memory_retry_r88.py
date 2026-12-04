from concurrent.futures import Future
from types import SimpleNamespace as NS
from unittest.mock import Mock
from feature_memory_ui import FeatureMemoryUI
from standalone_runtime import init_ui_dispatch,drain_ui

class Immediate:
    def submit(self,fn,*args):
        f=Future()
        try:f.set_result(fn(*args))
        except Exception as error:f.set_exception(error)
        return f

def fixture(results):
    identity={'key':'external:a','label':'A'}
    switch=Mock(side_effect=results)
    game=NS(h_process=1,_process_identity=(77,123.5),scene_identity=lambda:(1,2,3,4,5,6,7),set_workshop_switch=switch)
    owner=NS(hooker=game,_memory_busy=False,_memory_current=None,_memory_current_key=None,_memory_sailing=False,
        feature_memory=NS(visit=lambda row,engine:row['key'],data={'guard':True}),
        _memory_deferred_switches=['BUILD_ALL_AUTO'],_memory_deferred_identity=(77,123.5),
        _memory_guard_pending=True,_memory_choice='previous',_memory_waiting_entry=True,_memory_engine='external',
        _memory_ready=True,_memory_sampling_paused=False,_memory_restore_generation=1,
        _memory_persist=Mock(),refresh_memory_rows=Mock(),cache_feature_memory=Mock(),log=Mock(),
        _workshop_jobs=[],_workshop_executor=Immediate(),_save_identity_reader=NS(sample=lambda now:identity),
        _memory_restore_for_entry=Mock(),running=True)
    owner.memory_enter=lambda row,engine='external':FeatureMemoryUI.memory_enter(owner,row,engine)
    owner.retry_memory_deferred=lambda manual=False:FeatureMemoryUI.retry_memory_deferred(owner,manual)
    init_ui_dispatch(owner)
    return owner,identity,switch

def complete(owner):
    f,callback=owner._workshop_jobs.pop();callback(f.result())

def test_temporary_failure_retries_in_existing_sample_then_restores_choice():
    app,row,switch=fixture([(False,None,'not ready'),(True,False,'closed')])
    app.memory_enter(row);complete(app)
    assert switch.call_count==1 and app._memory_deferred_switches and not app._memory_restore_for_entry.called
    FeatureMemoryUI.memory_sample(app,True,app._memory_deferred_due+1)
    assert switch.call_count==1 # Sampling never invokes a game command directly.
    drain_ui(app);complete(app)
    assert switch.call_count==2 and not app._memory_deferred_switches
    app._memory_restore_for_entry.assert_called_once()

def test_retries_are_bounded_and_manual_retry_is_available():
    app,row,switch=fixture(lambda *args:(False,None,'not ready'))
    app.memory_enter(row);complete(app)
    for _ in range(20):
        FeatureMemoryUI.memory_sample(app,True,app._memory_deferred_due+1);drain_ui(app)
        if app._workshop_jobs:complete(app)
    assert switch.call_count==5 and app._memory_deferred_switches
    app.retry_memory_deferred(manual=True);complete(app);assert switch.call_count==6

def test_old_completion_cannot_replace_a_new_transition_state():
    app,row,switch=fixture([(False,None,'not ready')]);app.memory_enter(row)
    app._memory_restore_generation+=1;app._memory_deferred_switches=['NEW_SCENE']
    complete(app);assert app._memory_deferred_switches==['NEW_SCENE']

def test_unknown_process_identity_never_submits_old_switches():
    app,row,switch=fixture([(True,False,'closed')]);app.hooker._process_identity=None
    app.memory_enter(row)
    assert not switch.called and not app._workshop_jobs
