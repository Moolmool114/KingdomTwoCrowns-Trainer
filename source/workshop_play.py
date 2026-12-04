"""Play controls backed by the verified local campaign's native game methods."""
from game_compatibility import invoke_game
from dataclasses import dataclass
import math
import struct
import time

from entity_hud import hashset_items
from map_site_catalog import native_site
from workshop_dlc import components, member, value
from workshop_runtime import WorkshopUnavailable


@dataclass(frozen=True)
class PlayAction:
    section: str
    title: str
    english: str
    risk: bool = False


ACTIONS = {
    'CAM_BOOKMARK_SAVE': PlayAction('timecam', '记下镜头位置', 'Save camera position'),
    'CAM_BOOKMARK_LOAD': PlayAction('timecam', '前往镜头书签', 'Go to camera bookmark'),
    'CAM_PIN_SET': PlayAction('timecam', '标记运镜终点', 'Mark camera destination'),
    'CAM_PIN_PAN': PlayAction('timecam', '平移到标记', 'Pan to mark'),
    'CAM_PIN_RELEASE': PlayAction('timecam', '到标记时解除锁定', 'Unlock at mark'),
    'CAM_STOP': PlayAction('timecam', '停止镜头平移', 'Stop camera pan'),
    'CAM_NO_LEAD': PlayAction('timecam', '居中跟随君主', 'Follow ruler without look-ahead'),
    'CAM_FOLLOW_SPAWN': PlayAction('timecam', '跟随最近生成的单位', 'Follow last spawned unit'),
    'DIRECTOR_RATE': PlayAction('director', '设置昼夜速度', 'Set day/night speed', True),
    'DIRECTOR_FASTER': PlayAction('director', '加快昼夜一档', 'Speed up day/night', True),
    'RULER_HIDE': PlayAction('visuals', '隐藏君主画面', 'Hide ruler sprite'),
    'RULER_SHOW': PlayAction('visuals', '恢复君主画面', 'Show ruler sprite'),
    'MOVEMENT_STOP': PlayAction('visuals', '暂停地图移动', 'Stop movement'),
    'MOVEMENT_RESUME': PlayAction('visuals', '恢复地图移动', 'Resume movement'),
    'LOCAL_COOP_PROMPT': PlayAction('visuals', '打开本地双人提示', 'Open local co-op prompt'),
    'STEED_KEEP': PlayAction('visuals', '换坐骑时留下旧坐骑', 'Keep old mount when switching'),
    'STEED_REPLACE': PlayAction('visuals', '换坐骑时移除旧坐骑', 'Remove old mount when switching'),
    'CONTROL_SPAWN': PlayAction('visuals', '接管最近生成的单位', 'Control last spawned unit'),
    'CONTROL_RULER': PlayAction('visuals', '交回君主控制', 'Return control to ruler'),
    'SPAWN_POSITION': PlayAction('visuals', '设置单位出现位置', 'Set unit spawn position'),
    'SPAWN_UNIT': PlayAction('visuals', '生成一个测试单位', 'Spawn one test unit', True),
    'TELEPORT_HERMIT_CABIN': PlayAction('teleport', '前往隐士小屋', 'Go to hermit cabin'),
    'PORTALS_OPEN': PlayAction('director', '打开现存魔物门', 'Open existing Greed portals', True),
    'PAY_SELECTED': PlayAction('director', '为当前建筑投一次币', 'Pay one coin into selected building', True),
    'RULER_UNLOCK_GROUP': PlayAction('unlocks', '解锁死亡之地四位英雄', 'Unlock all four Dead Lands rulers', True),
    'RULER_RANDOMIZE_GROUP': PlayAction('unlocks', '随机换装与纹章', 'Randomize rulers and coat of arms', True),
    'NORSE_UNLOCK_GROUP': PlayAction('unlocks', '解锁四件北欧神器', 'Unlock all four Norse artefacts', True),
    'START_ATHENA': PlayAction('olympus', '开启雅典娜任务', 'Start Athena quest', True),
    'START_ARTEMIS': PlayAction('olympus', '开启阿尔忒弥斯任务', 'Start Artemis quest', True),
    'START_HEPHAESTUS': PlayAction('olympus', '开启赫淮斯托斯任务', 'Start Hephaestus quest', True),
    'START_HERMES': PlayAction('olympus', '开启赫尔墨斯任务', 'Start Hermes quest', True),
}
QUESTS = {'START_ATHENA': 5, 'START_ARTEMIS': 6, 'START_HEPHAESTUS': 7, 'START_HERMES': 8}
CHOICES = {
    'bookmark': (('1', '1'), ('2', '2'), ('3', '3'), ('4', '4'), ('5', '5')),
    'clock': (('1×', '1×'), ('2×', '2×'), ('4×', '4×'), ('8×', '8×')),
    'spawn_at': (('君主身边', 'At ruler'), ('镜头中央', 'At camera')),
    'unit': (('流民', 'Vagrant'), ('弓箭手', 'Archer'), ('工匠', 'Builder'), ('鹿', 'Deer'), ('兔子', 'Rabbit')),
}
OPTIONS = {'CAM_BOOKMARK_SAVE': 'bookmark', 'CAM_BOOKMARK_LOAD': 'bookmark',
           'DIRECTOR_RATE': 'clock', 'SPAWN_POSITION': 'spawn_at', 'SPAWN_UNIT': 'unit'}
UNIT_NAMES = (('Beggar', 'Vagrant'), ('Archer',), ('Worker', 'Builder'), ('Deer',), ('Critter',))
STATIC_FLAGS = {
    'movement': (0x4009F80, 'Mover', 'DebugDisableMovement', 0),
    'steed': (0x3F89218, 'Player', 'DebugReplaceSteed', 1),
}
PIN_TOLERANCE = 0.1875  # DebugTools.Update, verified for the supported game build.


def read_number(runtime, address, fmt):
    raw = runtime.read(address, struct.calcsize(fmt)) if address else b''
    if len(raw) != struct.calcsize(fmt):
        raise WorkshopUnavailable('游戏状态尚未读到，请回到地图后再试。')
    return struct.unpack(fmt, raw)[0]


def list_objects(runtime, container, limit=256):
    if runtime.class_name(container) != 'List`1':
        raise WorkshopUnavailable('游戏对象清单尚未载入。')
    items = runtime.ptr(container + 0x10)
    count = read_number(runtime, container + 0x18, '<i')
    capacity = read_number(runtime, items + 0x18 if items else 0, '<I')
    if not 0 <= count <= min(capacity, limit):
        raise WorkshopUnavailable('游戏对象清单长度异常。')
    data = runtime.read(items + 0x20, count * 8) if count else b''
    if len(data) != count * 8:
        raise WorkshopUnavailable('游戏对象清单发生变化。')
    return tuple(obj for (obj,) in struct.iter_unpack('<Q', data) if obj)


def local_campaign(runtime):
    if not (getattr(runtime.game, 'fingerprint_report', None) or {}).get('compatibility', {}).get('verified'):
        raise WorkshopUnavailable('当前游戏构建未经验证。')
    runtime.refresh_scene()
    if not runtime.game.is_gameplay_ready() or invoke_game(runtime, 0x6A03D0) & 0xFF:
        raise WorkshopUnavailable('请进入本地战役地图。')
    campaign = invoke_game(runtime, 0x7B5C40)
    if runtime.class_name(campaign) != 'CampaignSaveData':
        raise WorkshopUnavailable('请进入普通战役，本功能在挑战岛不可用。')
    return campaign


def has_local_second_player(runtime, kingdom):
    player2 = runtime.ptr(kingdom + 0x88)
    return bool(player2 and native_site(runtime.game, player2))


class PlayControls:
    def __init__(self, runtime):
        self.runtime = runtime
        self.scope = None
        self.bookmarks = {}
        self.pin = None
        self.pin_moving = False
        self.pin_release = False
        self.pin_settle_until = None
        self.spawn_at_camera = False
        self.spawned = None
        self.controlled = False
        self.camera_owned = False
        self.static_before = {}
        self.sprite = None
        self.clock = None
        self.cooldowns = {}

    def scene(self):
        runtime = self.runtime
        campaign = local_campaign(runtime)
        if self.scope != runtime._scene_scope:
            previous = self.scope
            self.scope = runtime._scene_scope
            if previous is None or previous[:5] != self.scope[:5]:
                self.sprite = None
                self.controlled = False
            if previous is None or previous[2] != self.scope[2]:
                self.clock = None
            self.bookmarks.clear()
            self.pin = None
            self.cancel_pin_pan()
            self.spawn_at_camera = False
            self.spawned = None
            self.camera_owned = False
            self.cooldowns.clear()
        return campaign

    def require_ruler_control(self):
        if self.controlled:
            current = self.runtime.game.scene_identity()
            if current and current[:5] == self.scope[:5]:
                raise WorkshopUnavailable('请先交回君主控制，再操作君主或镜头。')

    def use(self, code, option):
        if code not in ACTIONS or type(option) is not int or not 0 <= option < len(CHOICES.get(OPTIONS.get(code), (None,))):
            raise WorkshopUnavailable('请重新选择工坊操作和选项。')
        campaign = self.scene()
        runtime = self.runtime
        managers, kingdom, game, player, _, camera, _ = self.scope
        player_site = native_site(runtime.game, player)
        if not player_site or runtime.class_name(player) != 'Player' or runtime.class_name(camera) != 'MainCamera':
            raise WorkshopUnavailable('君主或镜头尚未载入。')
        scene = player_site[1]
        if code.startswith('CAM_'):
            return self.camera_action(code, option, camera, kingdom, scene)
        if code in QUESTS or code in {'RULER_UNLOCK_GROUP', 'NORSE_UNLOCK_GROUP', 'RULER_RANDOMIZE_GROUP'}:
            return self.unlock(code, campaign)
        if code.startswith('DIRECTOR_'):
            return self.set_clock(code, option, managers)
        if code in {'RULER_HIDE', 'RULER_SHOW'}:
            return self.show_sprite(player, code == 'RULER_SHOW')
        if code in {'MOVEMENT_STOP', 'MOVEMENT_RESUME', 'STEED_KEEP', 'STEED_REPLACE'}:
            key = 'movement' if code.startswith('MOVEMENT_') else 'steed'
            state = self.set_flag(key, code in {'MOVEMENT_STOP', 'STEED_REPLACE'})
            return ('地图移动已暂停。' if state else '地图移动已恢复。') if key == 'movement' else (
                '换坐骑后会移除旧坐骑。' if state else '换坐骑后会留下旧坐骑。')
        if code == 'LOCAL_COOP_PROMPT':
            if self.controlled:
                raise WorkshopUnavailable('请先交回君主控制。')
            self.running_game()
            if read_number(runtime, runtime.field(game, 'blockStateProgression'), '<B'):
                raise WorkshopUnavailable('剧情或切换正在进行，暂时不能切换双人模式。')
            solo = not has_local_second_player(runtime, kingdom)
            if solo:
                # This is the same Menu singleton used by TriggerCoopPrompt.
                type_info = runtime.ptr(runtime.base + 0x3FAA218)
                menu = invoke_game(runtime, 0x122B830, type_info) if type_info else 0
                if runtime.class_name(menu) != 'Menu' or not read_number(runtime, runtime.field(menu, 'coopAllowed'), '<B'):
                    raise WorkshopUnavailable('游戏当前不允许加入本地双人。')
            self.once('local_coop', 2.)
            runtime.managed(game, 'TriggerCoopPrompt', 0) if solo else runtime.managed(game, 'TriggerCoopEndPrompt')
            return '已请求本地双人提示，请切回游戏查看并确认。'
        if code == 'SPAWN_POSITION':
            self.spawn_at_camera = bool(option)
            return '下一次生成在镜头中央。' if option else '下一次生成在君主身边。'
        if code in {'SPAWN_UNIT', 'CONTROL_SPAWN', 'CONTROL_RULER'}:
            return self.units(code, option, player, kingdom, scene)
        if code == 'TELEPORT_HERMIT_CABIN':
            return self.hermit_cabin(player, scene)
        if code == 'PORTALS_OPEN':
            return self.open_portals(kingdom, scene)
        if code == 'PAY_SELECTED':
            return self.pay_selected(player, scene)
        raise WorkshopUnavailable('这个工坊入口在本版不可用。')

    def running_game(self):
        if self.runtime.get_float(0x2E37C10) <= .001:
            raise WorkshopUnavailable('请先在游戏里解除暂停。')

    def once(self, key, seconds):
        now = time.monotonic()
        if now < self.cooldowns.get(key, 0):
            raise WorkshopUnavailable('上一条操作正在结算，请稍候。')
        self.cooldowns[key] = now + seconds

    def cancel_pin_pan(self):
        self.pin_moving = self.pin_release = False
        self.pin_settle_until = None

    def observe_pin_pan(self):
        if not (self.pin_moving and self.pin_release):
            return
        runtime = self.runtime
        game = runtime.game
        if game.scene_identity() != self.scope or has_local_second_player(runtime, self.scope[1]):
            self.cancel_pin_pan()
            return
        camera = self.scope[5]
        try:
            panning = read_number(runtime, runtime.field(camera, '_panning'), '<B')
            target = read_number(runtime, runtime.field(camera, '_panTo' if panning else '_targetX'), '<f')
            if not math.isclose(target, self.pin, rel_tol=0, abs_tol=.01):
                self.cancel_pin_pan()
                return
            if panning:
                self.pin_settle_until = None
            else:
                now = time.monotonic()
                if self.pin_settle_until is None:
                    self.pin_settle_until = now + 5
                elif now >= self.pin_settle_until:
                    self.cancel_pin_pan()
                    return
            x = game.get_transform_x(camera)
            if x is not None and abs(x - self.pin) < PIN_TOLERANCE:
                connection = getattr(game, '_connection_lock', None)
                if connection is not None and not connection.acquire(blocking=False):
                    return
                try:
                    if self.pin_moving and self.pin_release:
                        self.cancel_pin_pan()
                        # Reuse the original Update's SetTarget(float, bool)
                        # branch without enabling the rest of its input loop.
                        runtime.managed_rva(camera, 0x660E10, float(x), 0)
                finally:
                    if connection is not None:
                        connection.release()
        except WorkshopUnavailable:
            self.cancel_pin_pan()
            raise

    def camera_action(self, code, option, camera, kingdom, scene):
        runtime = self.runtime
        if has_local_second_player(runtime, kingdom):
            raise WorkshopUnavailable('镜头书签和运镜请在单人视角使用。')
        if self.controlled and code != 'CAM_STOP':
            raise WorkshopUnavailable('请先交回君主控制，再切换镜头目标。')
        if code == 'CAM_BOOKMARK_LOAD' and option not in self.bookmarks:
            raise WorkshopUnavailable(f'镜头书签 {option + 1} 是空的。')
        if code in {'CAM_PIN_PAN', 'CAM_PIN_RELEASE'} and self.pin is None:
            raise WorkshopUnavailable('请先标记运镜终点。')
        debug = runtime.ensure_debug()
        if runtime.camera() != camera:
            raise WorkshopUnavailable('主镜头已经变化，请重试。')
        if code in {'CAM_BOOKMARK_SAVE', 'CAM_BOOKMARK_LOAD'}:
            slots = member(runtime, debug, '_camPos')
            if not slots or read_number(runtime, slots + 0x18, '<I') != 5:
                raise WorkshopUnavailable('游戏的五个镜头书签尚未载入。')
            address = slots + 0x20 + 4 * option
        if code == 'CAM_BOOKMARK_SAVE':
            x = runtime.position(camera)[0]
            runtime.managed(debug, 'OnButtonSaveCamPos', option)
            actual = read_number(runtime, address, '<f')
            if not math.isfinite(actual) or not math.isclose(x, actual, rel_tol=0, abs_tol=1.0):
                raise WorkshopUnavailable('镜头书签写入未确认。')
            self.bookmarks[option] = actual
            return f'镜头位置已记在书签 {option + 1}。'
        if code == 'CAM_PIN_SET':
            self.cancel_pin_pan()
            self.pin = None
            runtime.managed(debug, 'OnButtonSetPin')
            pin = read_number(runtime, runtime.field(debug, '_panPin'), '<f')
            if not math.isfinite(pin):
                raise WorkshopUnavailable('没有读到有效的运镜终点。')
            self.pin = pin
            return '已标记当前镜头位置，移开镜头后可点「平移到标记」。'
        if code == 'CAM_PIN_RELEASE':
            self.pin_release = True
            if self.pin_moving:
                self.observe_pin_pan()
            return '已请求在到达运镜标记时解除锁定。'
        if code == 'CAM_BOOKMARK_LOAD' and not math.isclose(
                read_number(runtime, address, '<f'), self.bookmarks[option], rel_tol=0, abs_tol=.01):
            del self.bookmarks[option]
            raise WorkshopUnavailable('这个镜头书签已变化，请重新记下位置。')
        if code == 'CAM_PIN_PAN':
            pin = read_number(runtime, runtime.field(debug, '_panPin'), '<f')
            if not math.isclose(pin, self.pin, rel_tol=0, abs_tol=.01):
                self.cancel_pin_pan()
                self.pin = None
                raise WorkshopUnavailable('运镜终点已变化，请重新标记。')
        if code == 'CAM_FOLLOW_SPAWN':
            self.last_unit(scene)
        if code != 'CAM_PIN_PAN':
            self.cancel_pin_pan()
        if code in {'CAM_BOOKMARK_LOAD', 'CAM_PIN_PAN', 'CAM_NO_LEAD', 'CAM_FOLLOW_SPAWN'}:
            runtime.managed(camera, 'StopPan')
            self.camera_owned = True
        if code == 'CAM_BOOKMARK_LOAD':
            runtime.managed(debug, 'OnButtonLoadCamPos', option)
            target = runtime.get_float(0x620370, camera)
            if not math.isclose(target, self.bookmarks[option], rel_tol=0, abs_tol=.1):
                raise WorkshopUnavailable('书签已读出，镜头目标未确认。')
            return f'镜头正在前往书签 {option + 1}。'
        if code == 'CAM_PIN_PAN':
            self.pin_moving = False
            self.pin_settle_until = None
            runtime.managed(debug, 'OnButtonPanToPin')
            self.pin_moving = True
            return '镜头已开始向标记平移。'
        method, message = {
            'CAM_STOP': ('OnButtonStopPan', '已停止镜头平移。'),
            'CAM_NO_LEAD': ('OnButtonLockOnPlayerWithoutLead', '镜头已切换为居中跟随君主。'),
            'CAM_FOLLOW_SPAWN': ('OnButtonLockToLastSpawn', '镜头已改为跟随最近生成的单位。'),
        }[code]
        runtime.managed(debug, method)
        return message

    def set_clock(self, code, option, managers):
        runtime = self.runtime
        director = runtime.ptr(managers + 0x30)
        native = runtime.ptr(director + 0x10) if director else 0
        if not native or runtime.class_name(director) != 'Director':
            raise WorkshopUnavailable('昼夜时钟尚未载入。')
        address = runtime.field(director, '<ClockSpeedModifier>k__BackingField')
        current = read_number(runtime, address, '<f')
        if not math.isfinite(current) or not 0 < current <= 8:
            if current != 0 or code != 'DIRECTOR_RATE' or option != 0:
                raise WorkshopUnavailable('昼夜已暂停或被事件控制，先恢复正常速度。')
        if value(runtime, director, 'get_IsRedMoonPauseTime', fmt='<?'):
            raise WorkshopUnavailable('血月正在控制时钟，结束后再调整。')
        desired = float((1, 2, 4, 8)[option]) if code == 'DIRECTOR_RATE' else min(8., max(1., current * 2.))
        if self.clock and self.clock[:2] != (director, native):
            self.clock = None
        if desired != current:
            if self.clock is None:
                self.clock = director, native, current
            runtime.managed(director, 'AdjustTime', desired)
        if read_number(runtime, address, '<f') != desired:
            raise WorkshopUnavailable('昼夜速度未确认，请检查是否有剧情或菜单在控制时钟。')
        if self.clock and desired == self.clock[2]:
            self.clock = None
        return f'昼夜速度为 {desired:g} 倍，人物跑速照旧。'

    def sprite_object(self, player):
        runtime = self.runtime
        puppet = runtime.ptr(player + 0xC8)
        if not puppet or not runtime.ptr(puppet + 0x10):
            raise WorkshopUnavailable('君主画面尚未载入。')
        obj = invoke_game(runtime, 0x2E23850, puppet)
        if runtime.class_name(obj) != 'GameObject' or not runtime.ptr(obj + 0x10):
            raise WorkshopUnavailable('君主画面尚未载入。')
        return obj

    def show_sprite(self, player, show):
        runtime = self.runtime
        obj = self.sprite_object(player)
        native = runtime.ptr(obj + 0x10)
        old = value(runtime, obj, 'get_activeSelf', fmt='<?')
        if self.sprite and self.sprite[:2] != (obj, native):
            self.sprite = None
        if old != show:
            if not self.sprite:
                self.sprite = obj, native, old
            runtime.managed(obj, 'SetActive', int(show))
            if value(runtime, obj, 'get_activeSelf', fmt='<?') != show:
                raise WorkshopUnavailable('君主画面显隐未确认。')
        if self.sprite and show == self.sprite[2]:
            self.sprite = None
        return '君主画面已恢复。' if show else '君主画面已隐藏，游戏仍可操作。'

    def flag_address(self, key):
        runtime = self.runtime
        slot, expected, field, offset = STATIC_FLAGS[key]
        klass = runtime.ptr(runtime.base + slot)
        if not klass or runtime.text(runtime.ptr(klass + 0x10)) != expected:
            raise WorkshopUnavailable('原版调试开关的类型尚未载入。')
        entries = runtime.ptr(klass + 0x80)
        if not entries or runtime.text(runtime.ptr(entries + 32 * offset)) != field:
            raise WorkshopUnavailable('原版调试开关的位置未确认。')
        static = runtime.ptr(klass + 0xB8)
        if not static:
            raise WorkshopUnavailable('原版调试开关尚未初始化。')
        return static + offset

    def set_flag(self, key, state):
        runtime = self.runtime
        address = self.flag_address(key)
        current = read_number(runtime, address, '<B')
        if current not in (0, 1):
            raise WorkshopUnavailable('调试开关状态异常。')
        if current != int(state):
            runtime.check_scene()
            self.static_before.setdefault(key, current)
            method = 'OnButtonDisableMovement' if key == 'movement' else 'OnButtonRemoveSteedAfterSwitch'
            runtime.managed(runtime.ensure_debug(), method)
        if read_number(runtime, address, '<B') != int(state):
            raise WorkshopUnavailable('调试开关状态未确认。')
        if self.static_before.get(key) == int(state):
            self.static_before.pop(key)
        return state

    def close(self):
        runtime = self.runtime
        runtime.check_process()
        self.cancel_pin_pan()
        for key, before in list(self.static_before.items()):
            address = self.flag_address(key)
            if read_number(runtime, address, '<B') != before and not runtime.core.Core_WriteByte(address, before):
                return False
            if read_number(runtime, address, '<B') != before:
                return False
            del self.static_before[key]
        current = runtime.game.scene_identity()
        if not current or self.scope is None or current[2] != self.scope[2]:
            return True
        runtime.refresh_scene()
        if self.controlled and current[:5] == self.scope[:5]:
            self.units('CONTROL_RULER', 0, self.scope[3], self.scope[1], None)
        if self.camera_owned and current == self.scope and not has_local_second_player(runtime, self.scope[1]):
            camera = self.scope[5]
            runtime.managed(camera, 'StopPan')
            runtime.managed(runtime.ensure_debug(), 'OnButtonLockToPlayer')
            self.camera_owned = False
        if self.sprite and current[:5] == self.scope[:5]:
            obj, native, previous = self.sprite
            if native == runtime.ptr(obj + 0x10) and obj == self.sprite_object(self.scope[3]):
                self.show_sprite(self.scope[3], previous)
        if self.clock:
            director, native, previous = self.clock
            if director == runtime.ptr(current[0] + 0x30) and runtime.ptr(director + 0x10) == native:
                runtime.managed(director, 'AdjustTime', previous)
                if read_number(runtime, runtime.field(director, '<ClockSpeedModifier>k__BackingField'), '<f') != previous:
                    return False
            self.clock = None
        return True

    def unlock(self, code, campaign):
        runtime = self.runtime
        biome = value(runtime, campaign, 'get_BiomeIndex')
        if code == 'RULER_RANDOMIZE_GROUP':
            self.once('appearance', 1.)
            runtime.managed(runtime.ensure_debug(), 'OnButtonRandomizeAppearance')
            return '两位君主的外观和纹章已随机重置。'
        if code in QUESTS:
            quest = QUESTS[code]
            if biome != 5 or invoke_game(runtime, 0x78EC10) not in (quest, quest - 4):
                raise WorkshopUnavailable('请登上对应的奥林匹斯神祇岛后使用。')
            if invoke_game(runtime, 0x78BD50, quest) & 0xFF or invoke_game(runtime, 0x78BE30, quest) & 0xFF:
                return '任务已经开始或完成，保留现有进度。'
            self.running_game()
            self.once('quest', 3.)
            invoke_game(runtime, 0x78DBC0, quest)
            if not invoke_game(runtime, 0x78BE30, quest) & 0xFF:
                raise WorkshopUnavailable('任务启动未确认，请先检查游戏里的任务状态。')
            return '任务已开始，后续仍按游戏原有流程完成。'
        item = code == 'NORSE_UNLOCK_GROUP'
        if biome != (3 if item else 2):
            raise WorkshopUnavailable('请在北欧之地使用。' if item else '请在死亡之地使用。')
        ids = range(1, 5) if item else range(6, 10)
        getter = 'GetRulerItemStatus' if item else 'GetRulerStatus'
        setter = 'SetRulerItemLockState' if item else 'SetRulerLockState'
        prior = {i: value(runtime, campaign, getter, i) for i in ids}
        if not all(s in (1, 2) for s in prior.values()):
            raise WorkshopUnavailable('这个存档尚未开放全部相关角色或神器。')
        for i, status in prior.items():
            if status == 1:
                runtime.managed(campaign, setter, *( (i, 2) if item else (i, 2, 1)))
        if any(value(runtime, campaign, getter, i) != 2 for i in ids):
            raise WorkshopUnavailable('解锁未全部确认，请先到游戏内检查。')
        return '四件北欧神器已解锁。' if item else '四位死亡之地英雄已解锁。'

    def open_portals(self, kingdom, scene):
        runtime = self.runtime
        self.running_game()
        address = runtime.static_switch_address('RULE_SPAWNING_TOGGLE')
        if read_number(runtime, address, '<B') != 0:
            raise WorkshopUnavailable('「停止魔物刷新」开启中，请先关闭。')
        self.once('portals', 2.)
        opened = 0
        portal_set = member(runtime, kingdom, '_portals')
        if runtime.class_name(portal_set) != 'HashSet`1':
            raise WorkshopUnavailable('本岛的魔物门清单尚未准备好。')
        portals = hashset_items(runtime.game, portal_set, limit=64)
        for portal in portals:
            site = native_site(runtime.game, portal)
            if not site or site[1] != scene or runtime.class_name(portal) != 'Portal':
                continue
            if value(runtime, portal, 'get_state') == 1:
                runtime.managed(portal, 'Open', 0)
                opened += value(runtime, portal, 'get_state') == 0
        return f'已确认开启 {opened} 扇魔物门。' if opened else '当前没有可由原版流程打开的关闭魔物门。'

    def pay_selected(self, player, scene):
        from forest_construction import region_reason
        runtime = self.runtime
        self.running_game()
        if any(runtime.core.Core_GetCheat(i) for i in (2, 3, 25, 26)):
            raise WorkshopUnavailable('请先关闭免费消费、国库互通和无限钱袋。')
        target = member(runtime, player, '<selectedPayable>k__BackingField')
        site = native_site(runtime.game, target)
        if not site or site[1] != scene or runtime.class_name(target) != 'PayableUpgrade':
            raise WorkshopUnavailable('请让君主站在可以升级的建筑旁，等原版投币槽出现。')
        if region_reason(runtime, target, player) != 21 or not value(runtime, target, 'CanPay', player, fmt='<?'):
            raise WorkshopUnavailable('建筑尚未解锁、不可用，或游戏要求其他建造条件。')
        wallet = runtime.ptr(player + 0xF0)
        before = runtime.game.wallet_currency(wallet)
        if before is None or before <= 0 or value(runtime, target, 'get_Currency') != 0:
            raise WorkshopUnavailable('当前建筑需要金币且钱袋中至少要有一枚。')
        self.once('payment', 1.)
        # The debug button starts a delayed, unbounded payment coroutine. Use
        # the input-side native action for a single coin on the validated target.
        if not value(runtime, player, 'get_CanInteractWithWorld', fmt='<?'):
            raise WorkshopUnavailable('当前游戏状态不能投币。')
        if member(runtime, player, '<selectedPayable>k__BackingField') != target:
            raise WorkshopUnavailable('选中的建筑已变化，请再确认一次。')
        runtime.managed(player, 'AddCurrencyToSelectedPayable')
        after = runtime.game.wallet_currency(wallet)
        if after is None or after >= before:
            raise WorkshopUnavailable('本次投币尚未读回，请看游戏里的原版槽位。')
        return '已为建筑投下一枚金币。'

    def hermit_cabin(self, player, scene):
        runtime = self.runtime
        sites = components(runtime, 'Cabin', 299, scene)
        if not sites:
            raise WorkshopUnavailable('本岛没有找到隐士小屋。')
        origin = runtime.position(player)[0]
        positions = [runtime.position(obj)[0] for obj in sites]
        x = min((p for p in positions if math.isfinite(p)), key=lambda p: abs(p - origin), default=None)
        runtime.check_scene()
        if x is None or runtime.core.Core_TeleportMonarch(x, .88) != 1:
            raise WorkshopUnavailable('没能到达隐士小屋，人物位置请以游戏为准。')
        return '已前往最近的隐士小屋。'

    def last_unit(self, scene):
        runtime = self.runtime
        if not self.spawned:
            raise WorkshopUnavailable('请先用工坊生成一个单位。')
        obj, native = self.spawned
        if (runtime.ptr(obj + 0x10) != native or runtime.class_name(obj) != 'GameObject'
                or value(runtime, obj, 'get_scene') != scene or not value(runtime, obj, 'get_activeInHierarchy', fmt='<?')):
            raise WorkshopUnavailable('最近生成的单位已离开本岛或被回收。')
        if member(runtime, runtime.ensure_debug(), '_lastSpawned') != obj:
            raise WorkshopUnavailable('原版调试菜单的最近单位已变化，请重新生成。')
        return obj

    def units(self, code, option, player, kingdom, scene):
        runtime = self.runtime
        if code != 'CONTROL_RULER' and has_local_second_player(runtime, kingdom):
            raise WorkshopUnavailable('请在本地单人模式生成或接管测试单位。')
        debug = runtime.ensure_debug()
        if code == 'CONTROL_RULER':
            if self.controlled:
                runtime.managed(debug, 'OnButtonControlPlayer')
                if member(runtime, debug, '_lastControlled'):
                    raise WorkshopUnavailable('君主控制还未恢复，请再次尝试。')
                self.controlled = False
            return '控制已交回君主。'
        self.running_game()
        if self.controlled:
            raise WorkshopUnavailable('请先交回君主控制。')
        if code == 'CONTROL_SPAWN':
            self.last_unit(scene)
            runtime.managed(debug, 'OnButtonControlLastSpawn')
            self.controlled = bool(member(runtime, debug, '_lastControlled'))
            if not self.controlled:
                raise WorkshopUnavailable('这个单位不支持控制，可以用镜头跟随它。')
            return '现在由玩家控制该单位，可随时交回君主。'
        self.once('spawn', 1.)
        return self.spawn_unit(debug, option, player, scene)

    def spawn_unit(self, debug, option, player, scene):
        from workshop_spawn import prefab
        runtime = self.runtime
        asset = prefab(runtime, UNIT_NAMES[option])
        state = runtime.field(debug, '_spawnOnCamera')
        previous = read_number(runtime, state, '<B')
        try:
            if previous != int(self.spawn_at_camera):
                runtime.managed(debug, 'OnButtonSpawnOnCamera')
            before = member(runtime, debug, '_lastSpawned')
            runtime.managed(debug, 'SpawnPrefab', asset, 0.0, bytes(16), 1, -1)
            obj = member(runtime, debug, '_lastSpawned')
            if obj == before or not obj or runtime.class_name(obj) != 'GameObject' or not runtime.ptr(obj + 0x10):
                raise WorkshopUnavailable('游戏未确认生成新单位，请勿连续重试。')
            self.spawned = obj, runtime.ptr(obj + 0x10)
        finally:
            runtime.check_scene()
            if read_number(runtime, state, '<B') != previous:
                runtime.managed(debug, 'OnButtonSpawnOnCamera')
        return f'已生成「{CHOICES["unit"][option][0]}」。'
