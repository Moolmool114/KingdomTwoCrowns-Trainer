"""Interactive HUD windows: native ownership, stale input and scene lifetimes."""
import ctypes as C
from ctypes import wintypes as W
from concurrent.futures import Future
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch

import pytest
import tkinter as tk

import advisor_hud
from advisor_ui import AdvisorUI
from advisor_model import AdvisorAlerts


class Top:
    def __init__(self,kind):
        self._advisor_kind=kind;self._advisor_size=(370,400)
        self.exists=True;self.current='normal';self.lifts=0
    def winfo_exists(self):return self.exists
    def state(self):return self.current
    def withdraw(self):self.current='withdrawn'
    def deiconify(self):self.current='normal'
    def geometry(self,value):self.geometry_value=value
    def destroy(self):self.exists=False
    def lift(self):self.lifts+=1


class Owner(AdvisorUI):
    def __init__(self):
        self.root=NS(after=Mock(return_value='scheduled'),after_cancel=Mock())
        self.running=True;self._advisor_draining=False
        self._advisor_options={};self._advisor_facts={};self._advisor_future=None
        self._advisor_epoch=0;self._advisor_due=0.;self._advisor_timer=None
        self._advisor_reader=NS(read=Mock(return_value={}))
        self._advisor_alerts=AdvisorAlerts();self._advisor_pending_notices=[]
        self._advisor_window=None;self._advisor_search=None
        self._advisor_player=NS(get=lambda:'P1');self._advisor_lock_requested=False
        self._advisor_request=None;self._workshop_executor=NS(submit=Mock(return_value=NS(done=lambda:False)))
        self.hooker=NS(h_process=1,pid=100,_process_generation=1,_scene_generation=1,_feature_epoch=1)
        self._protected_scene_was_ready=True
        self._hud_options={'hud':True};self._hud_sampling_visible=True;self._hud_pause_hidden=False
        self._hud_window_state=(10,0,0,1280,720)
        self._latest_hud_status={'navigation':{'_scope':(1,2),'player_x':0.}}
        self.overlay=NS(hud_enabled=True,map_master_enabled=True,minimap_enabled=True,
            minimap_mode='panorama',minimap_zoom=1.,minimap_collapsed=False,advisor_frontline={},
            workshop_notice_active=lambda:False)
        self._advisor_update_details=Mock();self._advisor_update_search=Mock()
        self._advisor_ui_scope=None;self._advisor_input_owned=False


@pytest.mark.parametrize('field',('pid','_process_generation','_scene_generation','_feature_epoch'))
def test_queued_input_is_rejected_after_any_game_lifecycle_change(field):
    app=Owner();app.open_advisor_search=Mock()
    app.queue_advisor_action('search')
    callback=app.root.after.call_args.args[1]
    setattr(app.hooker,field,getattr(app.hooker,field)+1)
    callback()
    assert not app.open_advisor_search.called


def test_dispatch_runs_only_current_explicit_action_without_game_reads():
    app=Owner();app.open_advisor_search=Mock();app.toggle_advisor_details=Mock()
    app._advisor_dispatch('search',app._advisor_context())
    app._advisor_dispatch('details',app._advisor_context())
    assert app.open_advisor_search.call_count==app.toggle_advisor_details.call_count==1
    assert not app._workshop_executor.submit.called and not app._advisor_reader.read.called


@pytest.mark.parametrize('condition',('loading','disconnected','pause','background','hud','map'))
def test_search_input_cannot_reappear_later_after_invalid_context(condition):
    app=Owner();app.open_advisor_search=Mock();scope=app._advisor_context()
    if condition=='loading':app._protected_scene_was_ready=False
    elif condition=='disconnected':app.hooker.h_process=0
    elif condition=='pause':app._hud_pause_hidden=True
    elif condition=='background':app._hud_sampling_visible=False
    elif condition=='hud':app.overlay.hud_enabled=False
    elif condition=='map':app.overlay.map_master_enabled=False
    app._advisor_dispatch('search',scope)
    assert not app.open_advisor_search.called and not app.root.after.called


def test_scene_change_destroys_all_panels_cancels_search_and_stale_future():
    app=Owner();app._advisor_window=Top('details');app._advisor_search=Top('search')
    app._advisor_search_due='debounce';app._advisor_ui_scope=app._advisor_context()
    app._advisor_input_owned=True;app._advisor_typing_before=False;app._basic_typing=True
    details,search=app._advisor_window,app._advisor_search
    future=app._advisor_future=Future();app._advisor_future_epoch=app._advisor_epoch
    app.hooker._scene_generation+=1
    app._advisor_pulse()
    assert not details.exists and not search.exists and future.cancelled()
    assert app._advisor_window is app._advisor_search is app._advisor_future is None
    assert not app._advisor_pointer_override and not app._basic_typing
    assert app.root.after_cancel.call_args.args==('debounce',)
    assert not app._workshop_executor.submit.called and not app.root.after.called
    app._advisor_pulse()
    assert app._advisor_window is app._advisor_search is None


def test_completed_old_query_error_cannot_replace_new_scene_facts():
    app=Owner();future=Future();future.set_exception(RuntimeError('old scene'))
    app._advisor_future=future;app._advisor_future_epoch=app._advisor_epoch-1
    app._advisor_facts={'detail':{'name':'new scene'}}
    app._advisor_pulse()
    assert app._advisor_facts=={'detail':{'name':'new scene'}}


def test_completed_old_scene_error_is_discarded_even_without_open_panel():
    # Optional information can have a running future without either popup.
    # A scene cancellation must not publish that old failure into the new save.
    app=Owner();future=Future();future.set_exception(RuntimeError('old scene'))
    app._advisor_future=future;app._advisor_future_epoch=app._advisor_epoch
    app._advisor_future_scope=app._advisor_context()
    app.hooker._scene_generation+=1
    app._advisor_facts={'detail':{'name':'new scene'}}
    app._advisor_pulse()
    assert app._advisor_facts=={'detail':{'name':'new scene'}}
    assert app._advisor_future is None and not app.root.after.called


def test_same_scene_background_hides_and_restores_without_activating():
    app=Owner();top=app._advisor_search=Top('search');app._advisor_ui_scope=app._advisor_context()
    app._hud_sampling_visible=False;app._advisor_pulse()
    assert top.state()=='withdrawn' and not app._advisor_pointer_override
    assert not app._advisor_update_search.called
    app._hud_sampling_visible=True;app._advisor_pulse()
    assert top.state()=='normal' and top.lifts==1 and app._advisor_pointer_override
    assert not app._workshop_executor.submit.called


def test_hud_off_ends_interaction_and_never_reopens_it():
    app=Owner();top=app._advisor_window=Top('details')
    app._advisor_ui_scope=app._advisor_context();app.overlay.hud_enabled=False
    app._advisor_pulse()
    assert not top.exists and app._advisor_window is None
    app.overlay.hud_enabled=True;app._advisor_pulse()
    assert app._advisor_window is None and not app.root.after.called


def test_detail_close_does_not_overwrite_unrelated_text_input():
    app=Owner();app._basic_typing=True
    app._advisor_close_details()
    assert app._basic_typing


@pytest.mark.skipif(__import__('sys').platform!='win32',reason='Native Win32 ownership')
def test_interactive_panel_native_owner_is_not_noactivate_hud(ui_root):
    api=C.WinDLL('user32',use_last_error=True)
    api.GetAncestor.argtypes=(W.HWND,W.UINT);api.GetAncestor.restype=W.HWND
    api.GetWindow.argtypes=(W.HWND,W.UINT);api.GetWindow.restype=W.HWND
    api.GetWindowLongPtrW.argtypes=(W.HWND,C.c_int);api.GetWindowLongPtrW.restype=C.c_ssize_t
    hud=tk.Toplevel(ui_root);hud.withdraw();hud.overrideredirect(True)
    owner=NS(root=ui_root,overlay=NS(top=hud),_hud_window_state=(0,-30000,-30000,1280,720))
    top=advisor_hud.make_window(owner,'R72 native ownership',Mock())
    try:
        # No mock of Toplevel.deiconify, geometry, window ownership or styles.
        top.deiconify();top.update_idletasks()
        handle=api.GetAncestor(top.winfo_id(),2) or top.winfo_id()
        hud_handle=api.GetAncestor(hud.winfo_id(),2) or hud.winfo_id()
        assert api.GetWindow(handle,4)!=hud_handle # GW_OWNER
        assert not api.GetWindowLongPtrW(handle,-20)&(0x20|0x08000000)
        assert str(top.transient())=='' and top._advisor_interactive
        # Withdrawing a NOACTIVATE HUD must not withdraw the independent panel.
        hud.withdraw();ui_root.update_idletasks()
        assert api.GetWindowLongPtrW(handle,-20)&0x8 # WS_EX_TOPMOST
        assert top.state()=='normal' and top.winfo_ismapped()
    finally:top.destroy();hud.destroy()
