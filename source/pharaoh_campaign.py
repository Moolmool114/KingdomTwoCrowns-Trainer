"""Read-only Pharaoh Lands story state shared by the campaign page and HUD."""
import struct
import time
from typing import NamedTuple


# QuestType and QuestState from Steam 2.4.7 rev25901. The completion bit is
# independent of the current step (especially on the islands with branches).
ISLANDS = (
    ('拉神', ('尚未推进', '收集祭坛所需物品', '等待见证日出', '拉神已获救')),
    ('巴塔', ('尚未推进', '已修好一座石柱', '受到阿努比斯庇护', '触怒了阿努比斯')),
    ('索贝克', ('尚未推进', '已修好一座祭坛', '已修好两座祭坛', '祭坛已全部修好')),
    ('斯芬克斯', ('尚未推进', '已解开雕像谜题', '血月已经来临', '已挺过血月', '已见证雕像')),
    ('奥西里斯与伊西斯', ('尚未推进', '已找到伊西斯', '已攻下洞穴', '已攻下洞穴并找到伊西斯', '二神已团聚')),
    ('阿努比斯与阿佩什', ('尚未推进', '阿努比斯已被激怒', '已击败阿佩什', '已摧毁洞穴')),
    ('赛特', ('尚未推进', '已完成亡灵之书', '已解开冥界钥匙谜题', '已进入冥界', '已击败赛特', '已击败贪婪生物')),
)
FIRST_QUEST = 12
QUEST_MANAGER = 0x3F957C0
ISLAND_SAVE_DATA = 0x3FE1440


class CaveNames:
    """Reuse the minimap's registered name without rescanning a cave each frame."""
    def __init__(self):
        self.names = {}

    def name(self, game, root, portal):
        from map_site_catalog import native_site, pharaoh_landmark

        native = game.read_ptr(portal+0x10)
        if not native:
            return None
        key = root, portal, native
        now = time.monotonic()
        cached = self.names.get(key)
        if cached is not None and now < cached[0]:
            return cached[1]
        name = None
        if active_island(game,(None,None,root)) in (4,6):
            identity = native_site(game,portal)
            if identity:
                landmark = pharaoh_landmark(game,game._get_workshop_runtime(),portal,identity)
                if landmark:
                    name = landmark[1][0]
        if len(self.names) >= 8:
            self.names.clear()
        self.names[key] = (float('inf') if name else now+.75,name)
        return name


class Progress(NamedTuple):
    island: int
    quests: tuple

    def label(self, island):
        return stage_label(island, self.quests[island])


def stage_label(island, row):
    if row is None:
        return '进度未知'
    step, completed = row
    if completed:
        return '已完成'
    stages = ISLANDS[island][1]
    return stages[step] if 0 <= step < len(stages) else '进度未知'


def active_island(game, scope):
    """Use the loaded biome and map. A save-file preview can be stale in menus."""
    profile = (getattr(game, 'fingerprint_report', None) or {}).get('compatibility', {})
    if not scope or not profile.get('verified') or profile.get('rule_set') != 'game247':
        return None
    root = scope[2]
    tracker = game.read_ptr(root + 0xB8)
    if not tracker or game.read_mem(tracker + 0x40, 8) != struct.pack('<ii', 6, 0):
        return None
    island = game.read_int(root + 0x78)
    return island if 0 <= island < len(ISLANDS) else None


def static_fields(game, rva, class_name):
    klass = game.read_ptr(game.module_base + rva)
    name = game.read_ptr(klass + 0x10) if klass else 0
    if name and game.read_mem(name, len(class_name) + 1) == class_name + b'\0':
        return game.read_ptr(klass + 0xB8)
    return 0


def read_progress(game, scope, now=None):
    if not scope:
        return None
    now = time.monotonic() if now is None else now
    scope_key = (getattr(game, 'pid', 0), getattr(game, '_process_generation', 0),
                 getattr(game, '_scene_generation', 0), scope)
    cached = getattr(game, '_pharaoh_progress_cache', None)
    if cached is not None and cached[0] == scope_key and now < cached[1]:
        return cached[2]
    island = active_island(game, scope)
    result = _read_progress(game, scope, island) if island is not None else None
    game._pharaoh_progress_cache = (scope_key, now + .75, result)
    return result


def _read_progress(game, scope, island):
    static = static_fields(game, QUEST_MANAGER, b'QuestManager')
    store = game.read_ptr(static + 8) if static else 0
    if not store:
        return None
    runtime = game._get_workshop_runtime()
    if runtime.class_name(store) != 'Dictionary`2':
        return None
    header = game.read_mem(store + 0x18, 24)
    if not header or len(header) != 24:
        return None
    entries, count, _, _, version = struct.unpack('<Qiiii', header)
    if not entries or not 0 < count <= game.read_int(entries + 0x18) <= 128:
        return None
    data = game.read_mem(entries + 0x20, 24 * count)
    if not data or len(data) != 24 * count:
        return None
    quests = [None] * len(ISLANDS)
    for code, _, quest, obj in struct.iter_unpack('<iii4xQ', data):
        index = quest - FIRST_QUEST
        if code < 0 or not 0 <= index < len(quests) or runtime.class_name(obj) != 'QuestStatusData':
            continue
        step = game.read_mem(obj + 0x10, 4)
        completed = game.read_mem(obj + 0x20, 1)
        if step is not None and len(step) == 4 and completed in (b'\0', b'\1'):
            quests[index] = (struct.unpack('<i', step)[0], completed == b'\1')
    if not any(quests) or game.read_int(store + 0x2C) != version or game.scene_identity() != scope:
        return None
    return Progress(island, tuple(quests))
