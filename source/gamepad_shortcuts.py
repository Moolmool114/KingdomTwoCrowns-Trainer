"""XInput state and the catalogue of Crownwatch's existing keyboard actions."""
import ctypes as C
from dataclasses import dataclass
import re
import sys


BUTTONS = dict(zip(
    ('↑', '↓', '←', '→', 'Menu', 'View', 'LS', 'RS', 'LB', 'RB', 'A', 'B', 'X', 'Y'),
    (0x0001, 0x0002, 0x0004, 0x0008, 0x0010, 0x0020, 0x0040, 0x0080,
     0x0100, 0x0200, 0x1000, 0x2000, 0x4000, 0x8000),
))
MENU_BUTTONS = BUTTONS['LS'] | BUTTONS['RS']
KNOWN_BUTTONS = sum(BUTTONS.values())
STICK_NEUTRAL = 9500
STICK_MOVE = 16500


@dataclass(frozen=True)
class Sample:
    buttons: int = 0
    x: int = 0
    y: int = 0


class _XInputState(C.Structure):
    # XINPUT_STATE with its nested XINPUT_GAMEPAD fields laid out in ABI order.
    _fields_ = [('packet', C.c_uint32), ('buttons', C.c_uint16), ('left_trigger', C.c_uint8),
                ('right_trigger', C.c_uint8), ('left_x', C.c_int16), ('left_y', C.c_int16),
                ('right_x', C.c_int16), ('right_y', C.c_int16)]


class XInput:
    def __init__(self):
        self.read = None
        if sys.platform == 'win32':
            for library in ('xinput1_4.dll', 'xinput9_1_0.dll'):
                try:
                    # Search the Windows system directory, even when run inside a game's directory.
                    self._library = C.WinDLL(library, winmode=0x800)
                    self.read = self._library.XInputGetState
                except (OSError, AttributeError):
                    continue
                self.read.argtypes = (C.c_uint32, C.POINTER(_XInputState))
                self.read.restype = C.c_uint32
                break
        self.buffer = _XInputState()

    def sample(self, slot):
        state = self.buffer
        if self.read is not None and self.read(slot, C.byref(state)) == 0:
            return Sample(state.buttons & KNOWN_BUTTONS, state.right_x, state.right_y)
        return None


@dataclass(frozen=True)
class Action:
    key: str
    label: str
    keyboard: str
    group: str
    scope: str
    value: object = None


def cheat_shortcuts(cheats):
    """Resolve aliases and exact modifiers after the product has applied its keyboard config."""
    result = {}
    for cheat in cheats:
        if cheat.get('vk') is None or cheat.get('deprecated'):
            continue
        spec = (cheat['vk'], frozenset(cheat.get('modifiers', ())),
                cheat.get('keyboard_target', cheat['id']), 'keyboard_target' in cheat)
        result.setdefault(spec, cheat)
    return result


def build_catalog(cheats, speeds, wheel_key):
    from radial_model import SHORT_LABELS
    groups = {}

    def add(key, label, keyboard, group, scope, value=None):
        groups.setdefault(group, []).append(Action(key, label, keyboard, group, scope, value))

    add('hud', 'HUD 总开关', 'F11', 'HUD 与地图', 'attached')
    add('deck', '快捷看板', 'Ctrl+F11', 'HUD 与地图', 'attached')
    add('wheel', '打开快捷轮盘', wheel_key, 'HUD 与地图', 'game')
    for key, label, keyboard, direction in (
            ('zoom_in', '放大小地图', '+', 1), ('zoom_out', '缩小小地图', '−', -1),
            ('pan_left', '向左平移小地图', ',', -1), ('pan_right', '向右平移小地图', '.', 1)):
        add(key, label, keyboard, 'HUD 与地图', 'game', direction)
    add('advisor', '查看指针所指设施', 'Ctrl+I', 'HUD 与地图', 'pointer')
    add('downgrade', '降级附近建筑', 'Ctrl+Z', '王国功能', 'game')

    for (_vk, _mods, key, game_only), cheat in cheat_shortcuts(cheats).items():
        label = SHORT_LABELS.get(key) or re.sub(r'^\W+', '', cheat['name']).split(' [', 1)[0]
        if key == 'specialist_durability':
            label = '当前文明的专属兵种耐久'
        # Feature aliases may use the same keyboard shortcut in different campaigns.
        add('cheat.' + key, label, cheat['hotkey_name'], '王国功能',
            'island' if game_only else 'attached', key)

    for i, speed in enumerate(speeds, 1):
        add(f'monarch.{i}', f'君主速度 {speed:g}×', f'Alt+{i}', '君主速度', 'attached', speed)
        add(f'npc.{i}', f'NPC 速度 {speed:g}×', f'Ctrl+{i}', 'NPC 速度', 'attached', speed)

    add('diagnostics', '打开故障诊断', 'Alt+F9', '软件工具', 'either')
    add('rights', '打开正版权益工具箱', 'Alt+F10', '软件工具', 'either')
    for key, label, keyboard, keysym, state in (
            ('commands', '打开跨页指令', 'Ctrl+K', 'k', 0x4),
            ('find', '查找', 'Ctrl+F', 'f', 0x4),
            ('undo', '撤销', 'Ctrl+Z', 'z', 0x4),
            ('redo', '重做', 'Ctrl+Y', 'y', 0x4),
            ('save', '保存布局', 'Ctrl+S', 's', 0x4),
            ('submit', '提交当前输入', 'Ctrl+Enter', 'Return', 0x4),
            ('previous', '上一条搜索结果', 'Shift+Enter', 'Return', 0x1),
            ('delete', '删除当前列表项', 'Delete', 'Delete', 0),
            ('first', '跳到开头或最小值', 'Home', 'Home', 0),
            ('last', '跳到末尾或最大值', 'End', 'End', 0)):
        add('ui.' + key, label, keyboard, '软件工具', 'app', (keysym, state))
    result = {}
    for entries in groups.values():
        for entry in entries:
            result.setdefault(entry.key, entry)
    return result


def pair(first, second):
    if first not in BUTTONS or second not in BUTTONS or first == second:
        return 0
    mask = BUTTONS[first] | BUTTONS[second]
    return mask if mask != MENU_BUTTONS else 0


def normalize(raw, catalogue):
    raw = raw if isinstance(raw, dict) else {}
    slot = raw.get('slot')
    if type(slot) is not int or not 0 <= slot < 4:
        slot = 0
    stored = raw.get('bindings', {})
    stored = stored if isinstance(stored, dict) else {}
    bindings, used = {}, set()
    for key in catalogue:
        names = stored.get(key)
        if isinstance(names, (list, tuple)) and len(names) == 2 and all(isinstance(n, str) for n in names):
            mask = pair(*names)
            if mask and mask not in used:
                bindings[key] = [name for name, bit in BUTTONS.items() if mask & bit]
                used.add(mask)
    return {'enabled': raw.get('enabled') is True, 'slot': slot, 'bindings': bindings}


class Edges:
    """Arm only in neutral, including after reconnecting or changing context."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.armed = False
        self.buttons = 0
        self.stick_armed = False

    def read(self, sample):
        extent = max(abs(sample.x), abs(sample.y))
        if not self.armed:
            self.armed = sample.buttons == 0 and extent <= STICK_NEUTRAL
            self.stick_armed = self.armed
            return 0, False
        pressed = sample.buttons if sample.buttons & ~self.buttons else 0
        self.buttons = sample.buttons
        turn = self.stick_armed and extent >= STICK_MOVE
        if extent <= STICK_NEUTRAL:
            self.stick_armed = True
        elif turn:
            self.stick_armed = False
        return pressed, turn
