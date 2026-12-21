"""Read native spawn catalogs and classify objects for the workshop."""
from game_compatibility import invoke_game
import ctypes as C
from dataclasses import dataclass
import math

from remote_scratch import RemoteScratch
from win32_bindings import configure_memory_api
from workshop_play import list_objects, read_number
from workshop_runtime import WorkshopUnavailable


RESOURCE = 'Prefabs/DebugTools/DebugSpawnablePrefabs'


def text(runtime, obj):
    if not obj:
        return ''
    count = read_number(runtime, obj + 0x10, '<i')
    if not 0 < count <= 120:
        return ''
    return runtime.read(obj + 0x14, count * 2).decode('utf-16-le', errors='replace')


def load_resource(runtime, name):
    data = name.encode('ascii') + b'\0'
    kernel = configure_memory_api()
    with RemoteScratch(runtime.game, len(data), '无法读取游戏自带的物件库。', kernel=kernel,
                       handle=runtime.core.Core_GetProcessHandle(), error=WorkshopUnavailable) as buffer:
        if not runtime.core.Core_WriteProcessMem(buffer, C.create_string_buffer(data), len(data)):
            raise WorkshopUnavailable('无法读取游戏自带的物件库。')
        key = runtime.api('il2cpp_string_new', buffer)
        return invoke_game(runtime, 0x2E1E130, key) if key else 0


def native_catalog(runtime):
    cache = getattr(runtime, '_workshop_spawn_catalog', None)
    if cache and cache[0] == runtime._scene_scope:
        return cache[1]
    results = {}
    for suffix in ('', 'Alt', 'Alt2'):
        catalog = load_resource(runtime, RESOURCE + suffix)
        if runtime.class_name(catalog) != 'DebugToolsSpawnPrefabs' or not runtime.ptr(catalog + 0x10):
            continue
        for obj in list_objects(runtime, runtime.ptr(runtime.field(catalog, 'spawnPrefabs')), 512):
            if runtime.class_name(obj) != 'GameObject' or not runtime.ptr(obj + 0x10):
                continue
            name = text(runtime, runtime.managed(obj, 'get_name'))
            if name:
                results.setdefault(name.casefold(), (name, obj))
    runtime._workshop_spawn_catalog = runtime._scene_scope, results
    return results


def prefab(runtime, aliases):
    catalog = native_catalog(runtime)
    for name in aliases:
        _, obj = catalog.get(name.casefold(), (None, 0))
        if obj and runtime.ptr(obj + 0x10):
            return obj
    # Names with a biome suffix can exist in the generic editor asset even
    # on a different map. Require exact neutral variants above.
    raise WorkshopUnavailable('这个单位不在当前游戏的通用生成清单里。')

MAX_BATCH = 64
MAX_ROWS = 8

# These are scene infrastructure or scripted proxies, not independent spawns.
EXCLUDED = frozenset(name.casefold() for name in (
    'Player', 'Portal', 'Tough Boss Spawner', 'Tough Troll Decoy', 'Hermes_Shade [Forced]',
))
CATEGORIES = ('全部', '敌方', '王国', '动物', '坐骑', '物件与其他')
ENEMIES = {
    'Troll': '小魔物', 'Boss': '巨型魔物', 'BossWithCrownstealer': '携带夺冠怪的巨型魔物',
    'CrownStealer': '夺冠怪', 'Crusher': '粉碎怪', 'GreedArcher': '魔物弓箭手',
    'GreedKnight': '魔物骑士', 'Squid': '乌贼', 'Troll_peasant': '魔物平民',
    'GreedGolem': '魔物石像', 'Lurker': '潜伏者', 'AnubisWarriorEnemy': '敌方阿努比斯战士',
    'Greed_Bunny': '魔物兔',
}
KINGDOM = {
    'Archer': '弓箭手', 'Banker': '财政官', 'Beggar': '流民', 'Worker': '工匠',
    'Farmer': '农夫', 'Knight': '骑士', 'Ninja': '忍者', 'Peasant': '平民', 'Pikeman': '长矛兵',
    'Squire': '侍从', 'JavelinThrower': '标枪兵', 'Berserker_norselands': '狂战士',
    'Berserker_leader_norselands': '狂战士首领', 'Shade': '影兵',
    'Hermit Baker': '面包隐士', 'Hermit Ballista': '弩炮隐士', 'Hermit Fire': '火焰塔隐士',
    'Hermit Horn': '号角隐士', 'Hermit Horsekeeper': '马厩隐士', 'Hermit Knight': '骑士隐士',
    'HermitDemolisher': '拆除隐士', 'Stable_Keeper_norselands': '马厩管理员（北欧）',
    'Hermes_Shade': '赫尔墨斯影兵',
}
ANIMALS = {
    'Deer': '鹿', 'Dog': '猎犬', 'Critter': '兔子', 'Boar': '野猪',
    'CritterVariant': '小型野兽', 'Cat_norselands': '猫',
    'CritterVariant_grouse_f_norselands': '雌松鸡', 'CritterVariant_grouse_m_norselands': '雄松鸡',
    'CritterVariant_squirrel_norselands': '松鼠',
}
MOUNTS = {
    'Bear': '熊', 'Beetle': '甲虫', 'Camel Egypt': '骆驼', 'Catcart_norselands': '猫拉战车',
    'Cerberus Greece': '地狱三头犬', 'Chariot Day Greece': '太阳战车', 'Chariot Egypt': '法老战车',
    'Chariot Night Greece': '月亮战车', 'Chimera Greece': '奇美拉', 'Crocodile': '鳄鱼',
    'Donkey Greece': '驴', 'Elk': '马鹿', 'Gamigin': '加米金', 'Golem': '魔像',
    'Griffin P1': '狮鹫（玩家 1）', 'Griffin P2': '狮鹫（玩家 2）',
    'Griffin Skull P1': '骷髅狮鹫（玩家 1）', 'Griffin Skull P2': '骷髅狮鹫（玩家 2）',
    'Gullinbursti': '黄金野猪', 'Hippocampus Greece': '海马', 'Horse Burst': '冲刺马',
    'Horse DayNight_norselands': '昼夜马', 'Horse Fast': '疾驰马', 'Horse Regular': '普通马',
    'Horse Regular P2': '普通马（玩家 2）', 'Horse Stamina': '耐力马',
    'Horse Stamina_bamboo': '耐力马（幕府）', 'Kelpie': '水马', 'Kirin': '麒麟',
    'LargeBlackCat Egypt': '大黑猫', 'Lizard': '蜥蜴', 'Molossian Hound Greece': '摩洛西亚猎犬',
    'Pegasus Greece': '飞马', 'Rainbow Pony': '彩虹小马', 'Reindeer': '驯鹿',
    'Reindeer_norselands': '驯鹿（北欧）', 'Scarab_Egypt': '圣甲虫', 'Scorpion_Egypt': '巨蝎',
    'Skeleton Horse Stamina Egypt': '骷髅马（法老之地）', 'Sleipnir': '八足神马',
    'Spider Greece': '蜘蛛', 'Spookyhorse': '幽灵马', 'Stag': '雄鹿', 'Stag P2': '雄鹿（玩家 2）',
    'Unicorn': '独角兽', 'Unicorn Dark': '黑独角兽', 'Warhorse P1': '战马（玩家 1）',
    'Warhorse P2': '战马（玩家 2）', 'Warhorse Plague P1': '瘟疫战马（玩家 1）',
    'Warhorse Plague P2': '瘟疫战马（玩家 2）', 'Wolf Bamboo P1': '巨狼（幕府 · 玩家 1）',
    'Wolf Bamboo P2': '巨狼（幕府 · 玩家 2）', 'Wolf P1': '巨狼（玩家 1）',
    'Wolf P2': '巨狼（玩家 2）', 'Wolf_norselands': '巨狼（北欧）',
}
OBJECTS = {
    'Catapult': '投石车', 'Bomb': '炸弹', 'Rollable Oil Barrel': '可滚动油桶', 'Boat': '船',
    'Boat_Fleet_Greece': '舰队船只（奥林匹斯）', 'BerryBush': '浆果丛', 'Forge': '锻造铺',
    'Hephaestus_Hammer_greece': '赫菲斯托斯之锤', 'Idol_Oracle_greece': '神谕神像',
    'Persephone': '珀耳塞福涅', 'Statue Archer': '弓手神像', 'Statue Farmer': '农夫神像',
    'Statue Knight': '骑士神像', 'Statue Worker': '工匠神像', 'TeleporterRift': '传送裂隙',
    'ToolArmor': '骑士护甲', 'ToolBerserker': '狂战士装备', 'ToolBerserkerLeader': '狂战士首领装备',
    'ToolBow': '弓', 'ToolHammer': '工匠锤', 'ToolNinja': '忍者装备', 'ToolNpcShield_norselands': '北欧盾牌',
    'ToolPike': '长矛', 'ToolScythe': '镰刀', 'Torch': '火把',
}
ARENA_NAMES = {key.casefold(): (group, label)
               for group, names in (('敌方', ENEMIES), ('王国', KINGDOM), ('动物', ANIMALS),
                                    ('坐骑', MOUNTS), ('物件与其他', OBJECTS))
               for key, label in names.items()}
MOUNT_PREFIXES = (
    'bear', 'beetle', 'camel ', 'catcart_', 'cerberus ', 'chariot ', 'chimera ',
    'crocodile', 'donkey ', 'elk', 'gamigin', 'golem', 'griffin ', 'gullinbursti',
    'hippocampus ', 'horse ', 'kelpie', 'kirin', 'largeblackcat ', 'lizard',
    'molossian ', 'pegasus ', 'rainbow pony', 'reindeer', 'scarab_', 'scorpion_',
    'skeleton horse ', 'sleipnir', 'spider ', 'spookyhorse', 'stag', 'unicorn', 'warhorse ', 'wolf',
)


def arena_catalog(runtime):
    rows = []
    for key, (name, obj) in native_catalog(runtime).items():
        if key in EXCLUDED or not runtime.ptr(obj + 0x10):
            continue
        category, label = arena_name(key, name)
        rows.append((key, category, label, name))
    if not rows:
        raise WorkshopUnavailable('当前岛的原版生成清单为空。')
    return tuple(sorted(rows, key=lambda row: (CATEGORIES.index(row[1]), row[3].casefold())))


def arena_name(key, original):
    known = ARENA_NAMES.get(key)
    if known:
        return known
    if key.startswith('hermit'):
        return '王国', f'隐士 · {original}'
    if key.startswith('crittervariant_'):
        return '动物', f'野生动物 · {original}'
    if key.startswith(MOUNT_PREFIXES):
        return '坐骑', f'坐骑 · {original}'
    return '物件与其他', f'未命名物件 · {original}'


@dataclass(frozen=True)
class ArenaPoint:
    kind: str
    x: float | None = None


ARENA_POINTS = {'castle':'主城', 'left':'左前沿', 'right':'右前沿', 'map':'地图选点'}


def valid_destination(point):
    return type(point) is bool or (type(point) is ArenaPoint and point.kind in ARENA_POINTS
        and (point.x is None if point.kind != 'map' else type(point.x) is float and math.isfinite(point.x)))


def validate_roster(roster):
    if not 1 <= len(roster) <= MAX_ROWS:
        raise WorkshopUnavailable(f'每批可安排 1–{MAX_ROWS} 行。')
    count = 0
    for key, amount, at_camera in roster:
        if (not isinstance(key, str) or not key or key in EXCLUDED or
                type(amount) is not int or not 1 <= amount <= MAX_BATCH or not valid_destination(at_camera)):
            raise WorkshopUnavailable('请选择当前清单中的对象，并填写有效数量。')
        count += amount
    if count > MAX_BATCH:
        raise WorkshopUnavailable(f'每批最多生成 {MAX_BATCH} 个。')
    return count
