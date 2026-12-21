"""Scene-local permission for the game's existing wall and tower foundations."""
from game_compatibility import invoke_game, known_function
import math
import re
import struct

from map_site_catalog import native_site
from workshop_runtime import WorkshopUnavailable


COMMAND = 'BUILD_PRESERVE_FOREST'
REGION_FIELD = 0x158
REGION_REASON = 3
LOCK_METHOD = 0x6F0FA0
MAX_PAYABLES = 4096
MAX_FOUNDATIONS = 96
FOUNDATION = re.compile(r'(wall|tower)0(?:[ _-][a-z0-9_ -]+)?')


def foundation_kind(name):
    match = FOUNDATION.fullmatch(name.lower().removesuffix('(clone)').strip())
    return match[1] if match else None


def next_prefab(game, obj, family):
    prefab = game.read_ptr(obj + 0x150)
    native = game.read_ptr(prefab + 0x10) if prefab else 0
    value = game.read_ptr(native + 0x50) if native else 0
    raw = game.read_mem(value, 128) if value else None
    name = raw.split(b'\0', 1)[0].decode('ascii', errors='replace').lower() if raw else ''
    return (prefab, native) if re.fullmatch(f'{family}1(?:[ _-][a-z0-9_ -]+)?', name) else ()


def region_reason(runtime, obj, player):
    info = runtime.method_info(obj, 'IsLockedForReason', 2)
    if runtime.ptr(info) != known_function(runtime.game, runtime.base, LOCK_METHOD):
        raise WorkshopUnavailable('当前游戏的地形判定入口已改变。')
    result = runtime.managed_info(obj, info, player, REGION_REASON)
    raw = runtime.read(result + 0x10, 4) if result else b''
    return struct.unpack('<i', raw)[0] if len(raw) == 4 else None


class ForestConstruction:
    def __init__(self, runtime):
        self.runtime = runtime
        self.game = runtime.game
        self.owned = {}
        self.scene = None
        self.active = False

    def enabled(self):
        if self.active and self.scene != self.runtime._scene_scope:
            self.close()
        return self.active

    def sites(self):
        game, runtime = self.game, self.runtime
        if not (getattr(game, 'fingerprint_report', None) or {}).get('compatibility', {}).get('verified'):
            raise WorkshopUnavailable('当前游戏构建尚未验证，保留树木建造不可用。')
        if invoke_game(runtime, 0x6A03D0) & 0xFF:
            raise WorkshopUnavailable('请在本地地图使用保留树木建造。')
        managers, _, _, player, *_ = runtime._scene_scope
        world = game.read_ptr(managers + 0x20)
        manager = game.read_ptr(managers + 0x90)
        player_site = native_site(game, player)
        if (not player_site or runtime.class_name(world) != 'World' or
                runtime.class_name(manager) != 'PayableManager'):
            raise WorkshopUnavailable('地图的建造地基尚未载入。')
        array = game.read_ptr(manager + 0x20)
        count = game.read_int(manager + 0x30)
        size = game.read_int(array + 0x18) if array else 0
        if not 0 < count <= size <= MAX_PAYABLES:
            raise WorkshopUnavailable('游戏还未登记本岛建造点。')
        raw = game.read_mem(array + 0x20, count * 8)
        if not raw or len(raw) != count * 8:
            raise WorkshopUnavailable('建造点清单读取未完成。')
        candidates = {}
        for (obj,) in struct.iter_unpack('<Q', raw):
            if (not obj or obj in candidates or game.read_mem(obj+REGION_FIELD,1) != b'\x01'
                    or runtime.class_name(obj) != 'PayableUpgrade'):
                continue
            site = native_site(game, obj)
            family = foundation_kind(site[2]) if site and site[1] == player_site[1] else None
            prefab = next_prefab(game, obj, family) if family else ()
            if prefab:
                candidates[obj] = (game.read_ptr(obj+0x10), site[:3], family, prefab)
                if len(candidates) > MAX_FOUNDATIONS:
                    raise WorkshopUnavailable('这座岛的候选地基超出已验证范围。')
        verified = {}
        for obj, record in candidates.items():
            fields = runtime.fields(obj)
            if fields.get('onlyInBuildableRegion') != REGION_FIELD or fields.get('nextPrefab') != 0x150:
                raise WorkshopUnavailable('当前游戏的地基字段与已验证构建不符。')
            x = game.get_transform_x(obj)
            if x is None or not math.isfinite(x):
                continue
            bits = struct.unpack('<I', struct.pack('<f', x))[0]
            forest = runtime.managed(world, 'GetForestForPosition', bits)
            if forest and runtime.class_name(forest) == 'Forest':
                if region_reason(runtime, obj, player) == REGION_REASON:
                    verified[obj] = record
        return verified

    def same_site(self, obj, record):
        native, identity, family, prefab = record
        current = native_site(self.game, obj, require_active=False)
        return (current and current[:3] == identity and
                self.game.read_ptr(obj + 0x10) == native and next_prefab(self.game, obj, family) == prefab)

    def apply(self, desired):
        if self.enabled() == desired:
            return self.active, len(self.owned)
        if not desired:
            self.close()
            return False, 0
        scope = self.runtime._scene_scope
        before_epoch = getattr(self.game, '_feature_epoch', 0)
        sites = self.sites()
        if not sites:
            raise WorkshopUnavailable('当前岛上没有被树林挡住的城墙或箭塔地基。')
        self.scene = scope
        try:
            for obj, record in sites.items():
                self.runtime.check_scene()
                if before_epoch != getattr(self.game, '_feature_epoch', 0):
                    raise WorkshopUnavailable('地图状态已变化，请重新开启保留树木建造。')
                address = obj + REGION_FIELD
                if not self.same_site(obj, record) or self.game.read_mem(address, 1) != b'\x01':
                    continue
                self.owned[obj] = record
                if not self.runtime.core.Core_WriteByte(address, 0) or self.game.read_mem(address, 1) != b'\0':
                    raise WorkshopUnavailable('地基状态已变化，请重新检测。')
            if not self.owned:
                raise WorkshopUnavailable('当前地基已变化，请重新开启。')
            self.runtime.check_scene()
            self.active = True
            return True, len(self.owned)
        except Exception:
            self.close()
            raise

    def close(self):
        # The permission belongs to the runtime instance, never a prefab asset.
        # Leaving the scene invalidates its objects and no stale address is written.
        game = self.game
        if self.owned and game.pid == self.runtime.pid and game.scene_identity() == self.scene:
            for obj, record in tuple(self.owned.items()):
                address = obj + REGION_FIELD
                if self.same_site(obj, record) and game.read_mem(address, 1) == b'\x00':
                    if not self.runtime.core.Core_WriteByte(address, 1) or game.read_mem(address, 1) != b'\x01':
                        continue
                self.owned.pop(obj)
            if self.owned:
                self.active = True
                raise WorkshopUnavailable('仍有地基等待恢复，请再关闭一次保留树木建造。')
        self.owned.clear()
        self.scene = None
        self.active = False
