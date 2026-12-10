"""Release checks for the building operation boundary on Steam 2.5.1."""
from hashlib import sha256
from threading import RLock
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pefile
import pytest
from dataclasses import replace

import building_editor as edit
from building_editor import Building, BuildingEditor, GAME251_METHODS, WorkshopUnavailable
from test_game251_full_bridge import game251_pe  # shared installed image fixture


def test_new_building_native_contracts_match_exact_251_image(game251_pe):
    for name,(rva,size,digest) in GAME251_METHODS.items():
        assert sha256(game251_pe.get_data(rva,size)).hexdigest()==digest,name


def sample(**kw):
    return Building(**(dict(obj=10,native=20,go=30,scene=4,prefab='Wall2(Clone)',label='城墙',
                           kind='Wall',x=120.,level=2,hp=10,nominal_hp=80,invulnerable=False,
                           work=(12.,32),damage=50,construction=60,payable=70,next_name='Wall3',
                           actions=('health','restore','invulnerable','progress','finish','upgrade')) | kw))


@pytest.fixture
def editor(monkeypatch):
    stamp=(101,2,3,4,(10,20,30,40,50,60,70))
    game=NS(core=NS(Core_GetCheat=lambda i:0),read_ptr=lambda a:20)
    runtime=NS(managed_info=Mock())
    service=BuildingEditor(game,NS(_inspect=lambda *a:None))
    monkeypatch.setattr(edit,'scope',lambda _:stamp)
    monkeypatch.setattr(edit,'attached_components',lambda *a: {'Wall':90})
    monkeypatch.setattr(edit,'RuleBindings',lambda _:NS())
    service.authority=Mock()
    service.environment=Mock(return_value=(runtime,0,200,4,stamp))
    service.describe=Mock(return_value=sample())
    service.method=Mock(return_value=1001)
    return service,runtime,stamp


@pytest.mark.parametrize('key,arg',[('health',0),('health',901),('progress',-1),('progress',40)])
def test_out_of_bounds_never_invokes_game(editor,monkeypatch,key,arg):
    service,runtime,stamp=editor
    monkeypatch.setattr(edit,'value',lambda *a,**k:80)
    with pytest.raises(WorkshopUnavailable):
        service.apply(sample(),stamp,key,arg)
    runtime.managed_info.assert_not_called()


def test_repair_uses_native_wall_max_and_reads_back(editor,monkeypatch):
    service,runtime,stamp=editor
    monkeypatch.setattr(edit,'value',lambda *a,**k:105)
    monkeypatch.setattr(edit,'number',lambda *a,**k:105)
    ok,message=service.apply(sample(),stamp,'restore')
    assert ok and '105/105' in message
    runtime.managed_info.assert_called_once_with(50,1001,105)


def test_scene_change_and_recycled_object_stop_before_dispatch(editor):
    service,runtime,stamp=editor
    with pytest.raises(WorkshopUnavailable,match='岛屿已变化'):
        service.apply(sample(),stamp[:-1],'health',50)
    service.describe.return_value=sample(native=999)
    with pytest.raises(WorkshopUnavailable,match='替换或回收'):
        service.apply(sample(),stamp,'health',50)
    runtime.managed_info.assert_not_called()


def test_convertible_tower_reuses_the_existing_downgrade_service(editor, monkeypatch):
    service, runtime, stamp = editor
    target = sample(kind='Baker', actions=('downgrade',))
    confirmed = {'converted': 'Baker', 'obj': 91}
    service.describe.return_value = target
    service.downgrade.converted_towers = NS(inspect=Mock(return_value=confirmed))
    service.downgrade.downgrade = Mock(return_value=(True, '箭塔已还原'))
    monkeypatch.setattr(edit, 'attached_components', lambda *a: {'Baker': 90, 'Persistent': 91})
    assert service.apply(target, stamp, 'downgrade')[0]
    service.downgrade.converted_towers.inspect.assert_called_once_with(runtime, 91, 4)
    service.downgrade.downgrade.assert_called_once_with(confirmed, stamp)


def test_construction_completion_uses_native_increment_and_final_points(editor,monkeypatch):
    service,runtime,stamp=editor
    monkeypatch.setattr(edit,'construction_points',lambda *a:(32.,32))
    assert service.apply(sample(),stamp,'finish')[0]
    runtime.managed_info.assert_called_once_with(60,1001,20)


def test_upgrade_requires_native_successor_and_blocks_duplicate_when_pending(editor,monkeypatch):
    service,runtime,stamp=editor
    monkeypatch.setattr(edit,'value',lambda *a,**k:True)
    monkeypatch.setattr(edit,'number',lambda *a,**k:0)
    monkeypatch.setattr(edit,'native_site',lambda *a:(30,4,'Wall2(Clone)'))
    monkeypatch.setattr(edit,'next_template',lambda *a:'Wall3')
    service.snapshot=lambda:(stamp,())
    assert service.apply(sample(),stamp,'upgrade')[0] is False
    runtime.managed_info.assert_called_once_with(70,1001)
    with pytest.raises(WorkshopUnavailable,match='上次操作尚未确认'):
        service.apply(sample(),stamp,'upgrade')
    runtime.managed_info.assert_called_once()


def test_editor_ui_selects_scoped_building_and_sends_typed_value(ui_root,monkeypatch):
    from concurrent.futures import Future
    import tkinter as tk
    import workshop_building_ui as ui

    monkeypatch.setattr(ui,'memory_allowed',lambda _:True)
    identity=(1,2,3,4,5,6,7)
    stamp=(33,0,0,0,identity)
    rows = [sample(), sample(obj=11, go=31, label='废弃的瞭望站', actions=(), work=None)]
    def apply(target, token, key, value):
        assert token == stamp
        rows[0] = replace(target, hp=value)
        return True, '城墙 · 耐久 50/80'
    service=NS(snapshot=lambda:(stamp,tuple(rows)),apply=Mock(side_effect=apply))
    class Owner(ui.WorkshopBuildingEditorUI):
        def author_write_busy(self): return False
        def building_editor(self): return service
        def finish_workshop_action(self,pid,_,code,switch,result):
            assert (pid,code,switch)==(33,'BUILDING_EDITOR_APPLY',False)
            self.workshop_status_var.set(result[1])
    def submit(job):
        result=Future()
        result.set_result(job())
        return result
    owner=Owner()
    owner.root=ui_root
    owner.devtool_sections={}
    owner._workshop_ack={'workshop_ack':True,'workshop_risk_ack':True}
    owner._workshop_executor=NS(submit=submit)
    owner._workshop_pending=set()
    owner._workshop_jobs=[]
    owner._play_pending=None
    owner.workshop_status_var=tk.StringVar(ui_root)
    owner.hooker=NS(pid=33,scene_identity=lambda:identity,_workshop_lock=RLock())
    owner.build_building_editor(ui_root)
    def complete():
        f,finish=owner._workshop_jobs.pop(0)
        finish(f.result())
    try:
        owner._building_refresh.invoke()
        complete()
        assert '城墙' in owner._building_title.get() and owner._building_metrics['health'][0].get() == '10 / 80'
        owner._building_hp.set('50')
        owner._building_actions['health'].invoke()
        complete()
        service.apply.assert_called_once_with(sample(),stamp,'health',50)
        assert '50/80' in owner._building_receipt.get()
        assert owner.selected_building().go == rows[0].go
        assert owner._building_metrics['health'][0].get() == '50 / 80'
        assert owner._building_hp.get() == '50'
        owner._building_filter.set('edit')
        assert owner._building_list.tree.get_children() == ('30',)
        owner._building_actions['finish'].invoke()
        assert owner._building_confirmation[2] == 'finish' and not owner._workshop_jobs
        owner.hooker._feature_epoch = 1
        owner.confirm_building_edit()
        assert owner._building_snapshot is None and not owner._workshop_jobs
        service.apply.assert_called_once()
    finally:
        owner.devtool_sections['buildings'].destroy()
