from concurrent.futures import Future
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock
import tkinter as tk
import pytest
from workshop_ui import WorkshopUI
from building_demolition import scope

class Immediate:
    def submit(self,call):
        f=Future()
        try:f.set_result(call())
        except Exception as error:f.set_exception(error)
        return f

class Screen(WorkshopUI):
    def _hud_dark_choice(self,parent,var,values,command=None,width=12):
        button=tk.Menubutton(parent,textvariable=var);menu=tk.Menu(button,tearoff=False)
        for value in values:menu.add_radiobutton(label=value,variable=var,value=value)
        button.configure(menu=menu);return button
    def _hud_dark_button(self,parent,label,command,width):return tk.Button(parent,text=label,command=command)
    def _demolition_ready(self):return not self._demolition_busy

@pytest.fixture
def screen(ui_root):
    owner=Screen();owner.root=ui_root
    owner.hooker=NS(pid=3,_process_generation=1,_scene_generation=4,_feature_epoch=0,scene_identity=lambda:(1,2,3,4,5,6,7),_workshop_lock=threading.RLock())
    owner._workshop_executor=Immediate();owner._workshop_jobs=[];owner.workshop_status_var=tk.StringVar(master=ui_root)
    owner.overlay=NS(notify_workshop=Mock());owner.log=Mock()
    owner._workshop_ack=dict(workshop_ack=True,workshop_risk_ack=True)
    parent=tk.Frame(ui_root);owner.build_demolition_controls(parent)
    owner.target=dict(obj=10,native=11,klass=12,level=4,x=4.25,name='城墙 Lv.4',kind='Wall')
    owner.snapshot=dict(scope=scope(owner.hooker),rows=(owner.target,))
    owner.hooker._building_downgrade=NS(snapshot=Mock(return_value=owner.snapshot),downgrade=Mock(return_value=(True,'已降级')))
    yield owner
    parent.destroy()

def complete(owner):
    future,callback=owner._workshop_jobs.pop(0)
    try:result=future.result()
    except Exception as error:result=error
    callback(result)

def test_refresh_uses_real_menu_object_and_confirmation_names_exact_target(screen,monkeypatch):
    s=screen;s.refresh_demolition();complete(s)
    menu=s._demolition_menu.nametowidget(str(s._demolition_menu.cget('menu')))
    assert menu.entrycget(0,'label')=='城墙 Lv.4   X +4.2'
    ask=Mock(return_value=False);monkeypatch.setattr('tkinter.messagebox.askyesno',ask)
    s.confirm_demolition();assert '城墙 Lv.4' in ask.call_args.args[1]
    assert not s.hooker._building_downgrade.downgrade.called
    ask.return_value=True;s.confirm_demolition();assert s._demolition_busy
    assert s._demolition_snapshot is None
    complete(s);s.hooker._building_downgrade.downgrade.assert_called_once_with(s.target,s.snapshot['scope'])
    assert not s._demolition_busy and s.workshop_status_var.get()=='已降级'

def test_delayed_refresh_in_other_scene_cannot_offer_previous_buildings(screen):
    s=screen;s.refresh_demolition();s.hooker._scene_generation+=1;complete(s)
    assert not s._demolition_snapshot and not s._demolition_choices
    assert '地图已变化' in s.workshop_status_var.get()
