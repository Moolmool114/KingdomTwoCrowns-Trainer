"""Exercise production shortcut definitions/listener with fake keys, without a game."""
import ast
import ctypes
from ctypes import wintypes
import os
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_split_hud import m as trainer

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'KingdomTrainer.pyw').read_text(encoding='utf-8'))
METHOD = next(method for cls in TREE.body if isinstance(cls, ast.ClassDef) and cls.name == 'TrainerGUIBase'
              for method in cls.body if isinstance(method, ast.FunctionDef) and method.name == 'hotkey_listener_loop')


CHEATS = trainer.CHEATS
POINTER = next(row for row in CHEATS if row['id'] == 'mouse_pointer')


def run_keys(frames, attached=True):
    events = []
    step = [0]
    owner = NS(running=True, hooker=NS(h_process=int(attached), pid=1234),
               overlay=NS(hud_enabled=False, minimap_enabled=False, is_visible=False),
               root=NS(after=lambda delay, callback: callback()),
               toggle_cheat=lambda feature: events.append(feature))

    def read(key):
        return 0x8000 if key in frames[step[0]] else 0

    def sleep(seconds):
        assert seconds == (.01 if attached else .03)
        step[0] += 1
        if step[0] >= len(frames):
            owner.running = False

    def foreground(window, output):
        ctypes.cast(output, ctypes.POINTER(wintypes.DWORD))[0] = owner.hooker.pid
        return 1
    user = NS(GetAsyncKeyState=read, GetForegroundWindow=lambda: 1,
              GetWindowThreadProcessId=foreground)
    def unexpected_error(*args):
        pytest.fail('Production hotkey loop raised unexpectedly: ' + str(args[-1]))
    namespace = dict(CHEATS=CHEATS, SPEED_PRESETS=(), user32=user, time=NS(sleep=sleep),
                     ctypes=ctypes,wintypes=wintypes,os=os,
                     record_exception=unexpected_error,debug_logger=None)
    exec(compile(ast.Module(body=[METHOD], type_ignores=[]), 'production_hotkeys', 'exec'), namespace)
    namespace['hotkey_listener_loop'](owner)
    return events


def test_pointer_shortcut_is_unique_and_labels_and_exact_translation_match():
    assert (POINTER['vk'], POINTER['modifiers']) == (0x4D, ('ctrl',))
    assert POINTER['hotkey_name'] == POINTER['pill_text'] == 'Ctrl+M'
    assert [row['id'] for row in CHEATS if row.get('vk') == 0x4D] == ['mouse_pointer']
    assert 'Ctrl+M' in POINTER['desc'] and '无快捷键' not in POINTER['desc']
    english = json.loads((ROOT / 'assets/locales/en.json').read_text(encoding='utf-8'))
    assert 'Ctrl+M' in english['exact'][POINTER['desc']]
    for file in ('KingdomTrainer.pyw', 'assets/locales/en.json'):
        assert not (ROOT / file).read_bytes().startswith(b'\xef\xbb\xbf')


def test_ctrl_m_fires_once_per_physical_press_and_rearms_after_release():
    assert run_keys([{0x11, 0x4D}, {0x11, 0x4D}, {0x11}, {0x11, 0x4D}, set()]) == ['mouse_pointer'] * 2


@pytest.mark.parametrize('modifiers', [set(), {0x10}, {0x12}, {0x11, 0x10}, {0x11, 0x12}])
def test_plain_m_and_other_modifiers_do_not_toggle(modifiers):
    assert run_keys([modifiers | {0x4D}, set()]) == []


def test_changing_modifiers_while_m_is_held_does_not_retrigger():
    assert run_keys([{0x4D}, {0x11, 0x4D}, set()]) == []
    assert run_keys([{0x11, 0x4D}, {0x4D}, {0x11, 0x4D}, set()]) == ['mouse_pointer']


def test_no_game_connection_does_not_toggle_pointer():
    assert run_keys([{0x11, 0x4D}, set()], attached=False) == []
