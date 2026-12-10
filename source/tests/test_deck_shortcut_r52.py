"""Run the production listener against fake keys, never send OS input or attach."""
from pathlib import Path
from types import SimpleNamespace as NS
import ast
import ctypes
from ctypes import wintypes
import os
import pytest

ROOT=Path(__file__).resolve().parents[1]
SOURCE=(ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig')
TREE=ast.parse(SOURCE)
METHOD=next(method for cls in TREE.body if isinstance(cls,ast.ClassDef) and cls.name=='TrainerGUIBase'
            for method in cls.body if isinstance(method,ast.FunctionDef) and method.name=='hotkey_listener_loop')

def run_keys(frames,attached=True):
    events=[];reads=[];step=[0]
    owner=NS(running=True,hooker=NS(h_process=int(attached),pid=1234),
        overlay=NS(hud_enabled=False,minimap_enabled=False,is_visible=False),
        root=NS(after=lambda delay,callback:callback()),
        toggle_master_hud_hotkey=lambda:events.append('hud'),toggle_hotkey_deck=lambda:events.append('deck'))
    def read(key):
        reads.append(key);return 0x8000 if key in frames[step[0]] else 0
    def sleep(seconds):
        assert seconds==(.01 if attached else .03)
        step[0]+=1
        if step[0]>=len(frames):owner.running=False
    def foreground(window, output):
        ctypes.cast(output, ctypes.POINTER(wintypes.DWORD))[0] = owner.hooker.pid
        return 1
    user = NS(GetAsyncKeyState=read, GetForegroundWindow=lambda: 1,
              GetWindowThreadProcessId=foreground)
    def unexpected_error(*args):
        pytest.fail('Production hotkey loop raised unexpectedly: ' + str(args[-1]))
    namespace=dict(CHEATS=[],SPEED_PRESETS=(),memory_allowed=lambda obj:True,
                   user32=user,time=NS(sleep=sleep),ctypes=ctypes,wintypes=wintypes,os=os,
                   record_exception=unexpected_error,debug_logger=None)
    code=ast.Module(body=[METHOD],type_ignores=[]);exec(compile(code,'production_hotkeys','exec'),namespace)
    namespace['hotkey_listener_loop'](owner)
    assert 0x7B not in reads,'Steam F12 must not be polled by the trainer'
    return events

@pytest.mark.parametrize('modifier',[set(),{0x11},{0x10},{0x12}])
def test_steam_screenshot_key_never_controls_trainer(modifier):
    assert run_keys([modifier|{0x7B},modifier|{0x7B},set()])==[]

def test_plain_f11_only_toggles_master_hud_once_per_physical_press():
    assert run_keys([{0x7A},{0x7A},set(),{0x7A},set()])==['hud','hud']

def test_ctrl_f11_only_toggles_deck_once_per_physical_press():
    assert run_keys([{0x11,0x7A},{0x11,0x7A},set()])==['deck']

@pytest.mark.parametrize('modifier',[{0x10},{0x12},{0x11,0x10},{0x11,0x12}])
def test_other_f11_combinations_do_not_trigger_a_second_action(modifier):
    assert run_keys([modifier|{0x7A},set()])==[]

def test_releasing_ctrl_while_holding_f11_does_not_also_toggle_hud():
    assert run_keys([{0x11,0x7A},{0x7A},{0x7A},set()])==['deck']

def test_adding_ctrl_to_held_f11_does_not_also_toggle_deck():
    assert run_keys([{0x7A},{0x11,0x7A},set()])==['hud']

def test_released_f11_can_select_the_other_action_on_next_press():
    assert run_keys([{0x11,0x7A},{0x11},{0x7A},set()])==['deck','hud']

def test_no_game_connection_does_not_activate_deck_or_hud():
    assert run_keys([{0x11,0x7A},set(),{0x7A},set()],attached=False)==[]



def test_visible_shortcut_labels_match_listener_and_retire_f12():
    labels = (ROOT/'shortcut_deck.py').read_text(encoding='utf-8')
    settings = (ROOT/'crownwatch_ui/sections.py').read_text(encoding='utf-8')
    assert '[Ctrl+F11]收起' in labels and '快捷看板 [Ctrl+F11]' in settings
    assert all('[F12]' not in value for value in (SOURCE, labels, settings))
