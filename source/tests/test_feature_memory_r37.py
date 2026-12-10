"""Real profile persistence, lifecycle boundaries and safe action replay."""
import concurrent.futures
import struct
from types import SimpleNamespace as NS
import tkinter as tk
import pytest
from feature_memory import FeatureMemory,SaveIdentityReader,clean_snapshot
from feature_memory_ui import FeatureMemoryUI
from workshop_runtime import bind_scene_task,WorkshopUnavailable

def snapshot(**cheats):
    return clean_snapshot({'cheats':cheats,'monarch_speed':2,'npc_speed':3,'camp_speed':8})

def test_default_guard_on_memory_off_and_no_implicit_snapshot(tmp_path):
    m=FeatureMemory(tmp_path/'profiles.json');key=m.visit({'key':'a','label':'战役1'})
    assert m.data['guard'] and not m.data['enabled']
    assert not m.remember(key,snapshot(free_spend=True)) and m.recall(key) is None
    m.flush();again=FeatureMemory(m.path)
    assert again.data['profiles'][key]['snapshot'] is None and again.recall(key) is None

def test_save_profiles_persist_separately_and_individual_disable_wins(tmp_path):
    m=FeatureMemory(tmp_path/'profiles.json');m.data['enabled']=True
    a=m.visit({'key':'a','label':'战役1'});b=m.visit({'key':'b','label':'战役2'})
    m.remember(a,snapshot(free_spend=True));m.remember(b,snapshot(infinite_stamina=True));m.flush()
    n=FeatureMemory(m.path)
    assert n.recall(a)['cheats']=={'free_spend':True}
    assert n.recall(b)['cheats']=={'infinite_stamina':True}
    n.data['profiles'][a]['enabled']=False
    assert n.recall(a) is None and not n.remember(a,snapshot(god_mode=True))

def test_global_mode_keeps_engine_profiles_separate(tmp_path):
    m=FeatureMemory(tmp_path/'profiles.json');m.data.update(enabled=True,mode='global')
    a=m.visit({'key':'a','label':'A'});b=m.visit({'key':'b','label':'B'})
    plugin=m.visit({'key':'a','label':'A'},'plugin')
    m.remember(a,snapshot(free_spend=True));m.remember(plugin,snapshot(plugin_stamina=True),'plugin')
    assert m.recall(b)['cheats']=={'free_spend':True}
    assert m.recall(plugin,'plugin')['cheats']=={'plugin_stamina':True}
    m.data['profiles'][b]['enabled']=False
    assert m.recall(b) is None

def test_recall_returns_copy_not_live_profile(tmp_path):
    m=FeatureMemory(tmp_path/'profiles.json');m.data['enabled']=True;k=m.visit({'key':'a','label':'A'})
    m.remember(k,snapshot(free_spend=True));v=m.recall(k);v['cheats']['free_spend']=False
    assert m.recall(k)['cheats']['free_spend']

@pytest.mark.parametrize('value',[None,{'cheats':None},{'npc_speed':float('nan')},{'monarch_speed':'bad'}])
def test_malformed_values_do_not_become_actions_or_invalid_speeds(value):
    result=clean_snapshot(value)
    assert result['npc_speed']>=.1 and result['monarch_speed']>=.1

class IdentityGame:
    def __init__(self):
        self.pid=1;self.module_base=0x100000;self.h_process=1;self._process_generation=1;self.reads=0
        self.pointers={0x1000:0x2000,0x2000+0xB8:0x3000,0x3008:0x4000,
            0x4018:0x5000,0x5010:0x6000,0x6020:0x7000,0x4020:0x8000,0x8010:0x9000}
        self.ints={0x4038:0,0x403C:0,0x5018:1,0x7014:3,0x8018:1,0xA010:8,0xA014:1}
        self.raw={0x7010:struct.pack('<i',1234),0xA018:struct.pack('<i',4567),0x9020:struct.pack('<Q',0xA000)}
        classes={0x4000:'GlobalSaveData',0x7000:'CampaignSaveData',0xA000:'CampaignSaveData'}
        shapes={0x4000:{'_currentCampaign':0x38,'_currentChallenge':0x3C,'campaigns':0x18,'challenges':0x20},
            0x5000:{'_items':0x10,'_size':0x18},0x8000:{'_items':0x10,'_size':0x18},
            0x7000:{'realStartDateTime':0x10,'biomeIndex':0x14},0xA000:{'challengeId':0x10,'biomeIndex':0x14,'realStartDateTime':0x18}}
        self.runtime=NS(class_name=lambda obj:classes.get(obj,''),fields=lambda obj:shapes.get(obj,{}))
    def read_ptr(self,a):self.reads+=1;return self.pointers.get(a,0)
    def read_int(self,a):self.reads+=1;return self.ints.get(a,0)
    def read_mem(self,a,n):self.reads+=1;return self.raw.get(a,b'')[:n]
    def _get_workshop_runtime(self):return self.runtime
    def reader(self):
        r=SaveIdentityReader(self);r.slot=0x1000;r.process=(self.pid,self.module_base,self._process_generation);return r

def test_save_identity_uses_int32_creation_time_not_adjacent_mutable_fields():
    g=IdentityGame();r=g.reader();a=r.sample(1)
    g.raw[0x7010]=struct.pack('<ii',1234,1)
    assert r.sample(2.1)==a
    g.raw[0x7010]=struct.pack('<i',9876)
    assert r.sample(3.2)['key']!=a['key']

def test_identity_sampling_is_cached_and_island_does_not_change_save():
    g=IdentityGame();r=g.reader();a=r.sample(1);before=g.reads
    for now in (1.1,1.2,1.5,1.9):assert r.sample(now)==a
    assert g.reads==before
    g.ints[0x70F0]=5
    assert r.sample(2.1)==a

def test_challenge_identity_comes_from_real_list_not_assumed_dictionary():
    g=IdentityGame();g.ints[0x403C]=8
    row=g.reader().sample(1)
    assert row and row['label'].startswith('挑战8')

def test_missing_current_record_is_not_remembered_as_another_save():
    g=IdentityGame();g.ints[0x4038]=99
    assert g.reader().sample(1) is None

def test_scene_queued_request_is_cancelled_when_feature_epoch_changes():
    calls=[];g=NS(pid=1,_process_generation=1,_feature_epoch=1,scene_identity=lambda:(1,2))
    operation=bind_scene_task(g,lambda:calls.append('executed'));g._feature_epoch=2
    with pytest.raises(WorkshopUnavailable):operation()
    assert not calls

class Immediate:
    def submit(self,fn,*args):
        f=concurrent.futures.Future()
        try:f.set_result(fn(*args))
        except Exception as error:f.set_exception(error)
        return f

class Owner(FeatureMemoryUI):
    def feature_memory_snapshot(self):return snapshot(free_spend=True)
    def _memory_clear_display(self):self.cleared+=1
    def refresh_memory_rows(self):pass
    def show_memory_transition(self):self.notices+=1
    def cache_feature_memory(self):pass

def owner(tmp_path):
    o=Owner();o.feature_memory=FeatureMemory(tmp_path/'profiles.json');o.feature_memory.data['enabled']=True
    o._memory_current={'key':'a','label':'A'};o._memory_current_key=o.feature_memory.visit(o._memory_current)
    o._memory_engine='external';o._memory_busy=False;o._memory_waiting_entry=False;o._memory_restore_generation=0
    o._memory_cached_key=None;o._memory_cached_snapshot=None;o._memory_restore_queue=[]
    o._memory_transport=None;o._memory_sailing=False;o._memory_source_key=None
    o._workshop_executor=Immediate();o._workshop_jobs=[];o.cleared=o.notices=0
    o.hooker=NS(h_process=1,_workshop_lock=__import__('threading').RLock(),clear_scene_caches=lambda reason:None,
        is_gameplay_ready=lambda:False,detach=lambda **kwargs:setattr(o.hooker,'h_process',None))
    o._save_identity_reader=NS(due=99);o.log=lambda text:None
    return o

def drain(o):
    while o._workshop_jobs:
        f,callback=o._workshop_jobs.pop(0)
        try:result=f.result()
        except Exception as error:result=error
        callback(result)

def test_transition_saves_original_before_closing_and_only_notifies_once(tmp_path):
    o=owner(tmp_path);key=o._memory_current_key;o.memory_leave();drain(o)
    assert o.feature_memory.recall(key)['cheats']['free_spend']
    assert o.hooker.h_process is None and o.cleared==2 and o.notices==1
    o.memory_leave();drain(o);assert o.notices==1

def test_memory_ui_defaults_and_each_profile_toggle(ui_root,tmp_path):
    o=owner(tmp_path);o.root=ui_root;o._memory_window=None
    o.refresh_memory_rows=lambda:FeatureMemoryUI.refresh_memory_rows(o)
    o.feature_memory.data['enabled']=False
    o.open_feature_memory();top=o._memory_window;top.update_idletasks()
    assert o._memory_guard_var.get() and not o._memory_enabled_var.get()
    assert len(o._memory_row_vars)==1 and o._memory_row_vars[0].get()
    assert top.winfo_reqwidth()<850
    top.destroy()

def test_auto_restore_filters_one_shot_actions_and_deprecated_entries(ui_root,tmp_path):
    o=owner(tmp_path);o.root=ui_root;o._camp_speed=tk.IntVar(master=ui_root,value=4)
    o.cheat_states={'full_coins':False,'remote_bow':False,'unlock_debug':False,'free_spend':False}
    o._feature_configs=[{'id':'full_coins','action_currency':0},{'id':'remote_bow'},
        {'id':'unlock_debug','deprecated':True},{'id':'free_spend'}]
    o.hooker.scene_identity=lambda:(1,2)
    steps=[];o._memory_restore_step=lambda generation:steps.append(generation)
    o.restore_feature_snapshot({'cheats':{key:True for key in o.cheat_states}})
    assert o._memory_restore_queue==[('cheat','free_spend',True)] and steps

def test_older_queued_profile_write_cannot_overwrite_final_close(tmp_path):
    m=FeatureMemory(tmp_path/'profiles.json');old=m.prepare_write()
    m.data['enabled']=True;m.flush();m.write_prepared(*old)
    assert FeatureMemory(m.path).data['enabled']

def test_sailing_restores_same_save_without_guard_even_when_memory_off(tmp_path):
    o=owner(tmp_path);o.feature_memory.data['enabled']=False
    o._memory_transport=(100,20,123);o.hooker.read_ptr=lambda p:123;o.hooker.read_byte=lambda p:1
    o.memory_leave();drain(o)
    assert o.notices==0 and o._memory_sailing
    restored=[];o.restore_feature_snapshot=lambda value:restored.append(value)
    o.memory_enter({'key':'a','label':'A'});drain(o)
    assert restored[0]['cheats']['free_spend'] and not o._memory_guard_pending

def test_sailing_to_different_save_still_requires_guard(tmp_path):
    o=owner(tmp_path);o._memory_transport=(100,20,123)
    o.hooker.read_ptr=lambda p:123;o.hooker.read_byte=lambda p:1
    o.memory_leave();drain(o);o.memory_enter({'key':'b','label':'B'});drain(o)
    assert o.notices==1 and o._memory_guard_pending

def test_bad_profile_dates_do_not_crash_profile_list(tmp_path):
    import json
    path=tmp_path/'profiles.json'
    path.write_text(json.dumps({'schema':1,'profiles':{'a':{'updated':'bad'}}}),encoding='utf-8')
    assert FeatureMemory(path).data['profiles']['a']['updated']==0

@pytest.mark.parametrize('choice',('好的','恢复关闭前'))
def test_guard_dialog_three_choices_preserve_original_snapshot(ui_root,tmp_path,choice):
    o=owner(tmp_path);o.root=ui_root;o._memory_dialog=None;o._memory_guard_pending=True
    o._memory_old_snapshot=snapshot(free_spend=True);o._memory_choice=None
    restored=[];o.restore_feature_snapshot=lambda value:restored.append(value)
    o.feature_memory.remember(o._memory_current_key,snapshot(infinite_stamina=True))
    FeatureMemoryUI.show_memory_transition(o);top=o._memory_dialog;top.withdraw()
    buttons=[]
    def walk(parent):
        for child in parent.winfo_children():
            if isinstance(child,tk.Button):buttons.append(child)
            walk(child)
    walk(top);next(b for b in buttons if b.cget('text')==choice).invoke();drain(o)
    assert o._memory_dialog is None and not o._memory_guard_pending
    assert restored[0]['cheats']==({'free_spend':True} if choice=='恢复关闭前' else {'infinite_stamina':True})
    assert o.feature_memory.data['guard']
    assert not o._memory_pointer_override

