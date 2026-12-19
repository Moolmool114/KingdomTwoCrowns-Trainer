"""Developer actions for a loaded, local Norse Lands or Call of Olympus map."""
from game_compatibility import binding, invoke_game
import struct
import time

from map_site_catalog import native_site
from workshop_commands import COMMAND_METHODS, NORSE_ITEMS
from workshop_runtime import WorkshopUnavailable


OLYMPUS = {
    'OLY_CONSTRUCT_HORSE': '特洛伊木马已开始组装。',
    'OLY_SUMMON_HORSE_PARTS': '现有的木马轮子和冠饰正在移到君主附近。',
    'OLY_STUN_SNEK': '已触发巨蛇眩晕。',
    'OLY_SUBMERGE_SNEK': '已触发巨蛇下潜。',
    'OLY_DEFEAT_SNEK': '已触发巨蛇败退。',
    'OLY_ASCEND_OLYMPUS': '已开始前往奥林匹斯圣山。',
    'OLY_DESCEND_OLYMPUS': '已开始返回巨蛇岛。',
    'OLY_FREE_PERSEPHONE': '已击破囚笼，游戏正在结算解救流程。',
    'OLY_SPAWN_FLEET': '已触发希腊舰队生成。',
    'OLY_SPAWN_BOAT_WORKERS': '已启动原版备船流程，船与工匠会陆续到位。',
    'OLY_PARTY_HAT': '已戴上周年派对帽。',
}
SERPENT_COMMANDS = {'OLY_STUN_SNEK', 'OLY_SUBMERGE_SNEK', 'OLY_DEFEAT_SNEK'}
TRAVEL_COMMANDS = {'OLY_ASCEND_OLYMPUS', 'OLY_DESCEND_OLYMPUS'}
HORSE_COMMANDS = {'OLY_CONSTRUCT_HORSE', 'OLY_SUMMON_HORSE_PARTS'}


def value(runtime, obj, method, *params, rva=None, fmt='<i'):
    boxed = runtime.managed(obj, method, *params) if rva is None else runtime.managed_rva(obj, rva, *params)
    size = struct.calcsize(fmt)
    data = runtime.read(boxed + 0x10, size) if boxed else b''
    if len(data) != size:
        raise WorkshopUnavailable('游戏尚未返回有效状态，请等待场景载入。')
    numbers = struct.unpack(fmt, data)
    return numbers[0] if len(numbers) == 1 else numbers


def live(runtime, obj, expected, scene):
    identity = native_site(runtime.game, obj) if obj and runtime.class_name(obj) == expected else None
    return bool(identity and identity[1] == scene)


def member(runtime, obj, name):
    return runtime.ptr(runtime.field(obj, name))


def components(runtime, name, index, scene):
    klass = runtime.api('il2cpp_image_get_class', runtime.ptr(runtime.ptr(runtime.debug)), index)
    if not klass or runtime.text(runtime.ptr(klass + 0x10)) != name:
        raise WorkshopUnavailable('当前游戏构建的场景对象类型未确认。')
    type_obj = runtime.api('il2cpp_type_get_object', runtime.api('il2cpp_class_get_type', klass))
    return [obj for obj in runtime.array(invoke_game(runtime, 0x2E1DC30, type_obj))
            if live(runtime, obj, name, scene)]


def _class_index(runtime, older, steam253, steam254=None, steam255=None):
    """Assembly-CSharp image indices for the 2.5.3/2.5.4/2.5.5 rebuilds."""
    layout = binding(runtime.game).native_attach_layout
    if layout == 7 and steam255 is not None: return steam255
    if layout == 6 and steam254 is not None: return steam254
    return steam253 if layout == 5 else older


def horse_project(runtime, scene):
    expected = 'TrojanHorse'.encode('utf-16-le')
    for project in components(runtime, 'AssembledBuildProject',
                              _class_index(runtime, 2881, 3066, 3071, 3072), scene):
        template = member(runtime, project, '_spawnsObjectWhenComplete')
        if not template or not runtime.ptr(template + 0x10):
            continue
        tag = runtime.managed(template, 'get_tag')
        if (tag and runtime.core.Core_ReadInt(tag + 0x10) == len(expected) // 2
                and runtime.read(tag + 0x14, len(expected)) == expected):
            return project
    raise WorkshopUnavailable('当前岛屿没有可用的特洛伊木马组装点。')


def unlock_item(runtime, campaign, item, label):
    # The original menu button toggles Locked and Unlocked. Put the button's
    # promised state in the same native setter, without touching debug UI labels.
    status = value(runtime, campaign, 'GetRulerItemStatus', item)
    if status == 0:
        raise WorkshopUnavailable('当前战役尚未开放这件北欧神器。')
    if status == 1:
        runtime.managed(campaign, 'SetRulerItemLockState', item, 2)
    if value(runtime, campaign, 'GetRulerItemStatus', item) != 2:
        raise WorkshopUnavailable('神器解锁结果未确认。')
    return True, f'【{label}】已解锁，可在游戏里的神器切换点装备。'


def equip_party_hat(runtime, managers):
    crown = member(runtime, managers, 'eventCrownManager')
    if runtime.class_name(crown) != 'EventCrownManager' or not runtime.ptr(crown + 0x10):
        raise WorkshopUnavailable('周年派对帽外观尚未载入。')
    if not value(runtime, crown, 'IsEventCrownUnlocked', 1, fmt='<?'):
        raise WorkshopUnavailable('请先在游戏里解锁周年派对帽。')
    current = value(runtime, crown, 'get_CurrentCrownPair', fmt='<ii')
    if current != (2, 1):
        runtime.managed_rva(crown, 0x561490, 2, 1)  # SelectCrown(CrownType, EventCrownType)
    if value(runtime, crown, 'get_CurrentCrownPair', fmt='<ii') != (2, 1):
        raise WorkshopUnavailable('当前君主外观未能切换到周年派对帽。')


def check_olympus(runtime, code, campaign, kingdom, game, scene):
    land = value(runtime, campaign, 'get_CurrentLand')
    if code in TRAVEL_COMMANDS:
        if land != (9 if code == 'OLY_ASCEND_OLYMPUS' else 10):
            raise WorkshopUnavailable('登山要在第十岛的巨蛇岛操作，下山要在第十一岛的圣山操作。')
        if value(runtime, game, 'get_hostStartedSailAway', fmt='<?'):
            raise WorkshopUnavailable('游戏正在切换岛屿，请等待载入。')

    if code in HORSE_COMMANDS or code == 'OLY_ASCEND_OLYMPUS':
        assembled = member(runtime, kingdom, '<SerpentLevelTrojanHorse>k__BackingField')
        if live(runtime, assembled, 'SerpentLevelTrojanHorse', scene):
            if code in HORSE_COMMANDS:
                raise WorkshopUnavailable('特洛伊木马已经组装。')
        else:
            horse_project(runtime, scene)
        if code == 'OLY_SUMMON_HORSE_PARTS':
            cargos = components(runtime, 'PlayerCargo',
                                _class_index(runtime, 1544, 1634, 1634, 1634), scene)
            parts = [member(runtime, item, '_cargoData') for item in cargos]
            if not any(data and runtime.core.Core_ReadInt(runtime.field(data, '_cargoType')) in (0, 3)
                       for data in parts):
                raise WorkshopUnavailable('岛上还没有可移动的木马轮子或冠饰。')

    if code in SERPENT_COMMANDS:
        serpent = member(runtime, kingdom, '<Serpent>k__BackingField')
        if (not live(runtime, serpent, 'WorldEatingSerpent', scene)
                or not value(runtime, serpent, 'get_IsVulnerable', fmt='<?')):
            raise WorkshopUnavailable('当前岛上没有处于可受击阶段的巨蛇。')

    if code == 'OLY_FREE_PERSEPHONE':
        cages = components(runtime, 'PersephoneCage',
                           _class_index(runtime, 1779, 1906, 1909, 1910), scene)
        if len(cages) != 1:
            raise WorkshopUnavailable('当前岛上没有唯一可用的珀耳塞福涅囚笼。')
        fsm = member(runtime, cages[0], '_fsm')
        damageable = member(runtime, cages[0], '_damageable')
        if (not fsm or not live(runtime, damageable, 'Damageable', scene)
                or value(runtime, fsm, 'get_Current') != 0):
            raise WorkshopUnavailable('珀耳塞福涅已经获救或囚笼尚未就绪。')

    if code == 'OLY_SPAWN_FLEET' and value(runtime, kingdom, 'get_FleetBoatCount') > 0:
        raise WorkshopUnavailable('岛上已有希腊舰队。')
    if code in {'OLY_SPAWN_FLEET', 'OLY_SPAWN_BOAT_WORKERS'}:
        dock = member(runtime, kingdom, 'boatSailPosition')
        if not live(runtime, dock, 'BoatSailPosition', scene):
            raise WorkshopUnavailable('当前岛屿没有可用的帆船登船点。')


def run(runtime, code, label):
    report = getattr(runtime.game, 'fingerprint_report', None) or {}
    if not report.get('compatibility', {}).get('verified'):
        raise WorkshopUnavailable('当前游戏构建尚未验证，此工坊功能不可用。')
    runtime.refresh_scene()
    if invoke_game(runtime, 0x6A03D0) & 0xFF:
        raise WorkshopUnavailable('请在本地战役使用这项工坊功能。')
    campaign = invoke_game(runtime, 0x7B5C40)
    if not campaign or runtime.class_name(campaign) != 'CampaignSaveData':
        raise WorkshopUnavailable('请等待普通战役地图载入。')
    if code in NORSE_ITEMS:
        if value(runtime, campaign, 'get_BiomeIndex') != 3:
            raise WorkshopUnavailable('请进入北欧之地战役后使用。')
        return unlock_item(runtime, campaign, NORSE_ITEMS[code], label)
    if value(runtime, campaign, 'get_BiomeIndex') != 5:
        raise WorkshopUnavailable('请进入奥林匹斯的召唤战役后使用。')

    managers, _, _, player, *_ = runtime._scene_scope
    if code == 'OLY_PARTY_HAT':
        equip_party_hat(runtime, managers)
        return True, OLYMPUS[code]
    player_site = native_site(runtime.game, player)
    kingdom = runtime.ptr(managers + 0x58)
    game = runtime.ptr(managers + 0x80)
    if not player_site or runtime.class_name(kingdom) != 'Kingdom' or runtime.class_name(game) != 'Game':
        raise WorkshopUnavailable('请等待君主与岛屿载入。')
    if runtime.get_float(0x2E37C10) <= .001:
        raise WorkshopUnavailable('请先恢复游戏运行。')
    previous_scene, available_at = getattr(runtime, '_dlc_action_window', None) or (None, 0.)
    if previous_scene == runtime._scene_scope and time.monotonic() < available_at:
        raise WorkshopUnavailable('上一个工坊动作正在结算，请稍候。')
    debug = runtime.ensure_debug()
    check_olympus(runtime, code, campaign, kingdom, game, player_site[1])
    runtime._dlc_action_window = runtime._scene_scope, time.monotonic() + 5.
    if code == 'OLY_SPAWN_BOAT_WORKERS':
        # Factory only constructs an IEnumerator; schedule it on the active
        # console GameObject and let the game's normal coroutine service run it.
        routine = runtime.managed(debug, 'SpawnBoatAndWorkers', 0)
        if not routine or not runtime.managed_rva(debug, 0x2E2C4A0, routine):
            raise WorkshopUnavailable('备船流程启动未确认，请勿连续重试。')
    else:
        runtime.managed(debug, COMMAND_METHODS[code][0])
    return True, OLYMPUS[code]
