"""Finite physical purse. Only tested game/coin configurations can be offered."""
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import struct
import sys

from advisor_reader import number, pointer
from game_compatibility import binding
from management_live import OwnedScalars, call_checked
from workshop_play import list_objects, read_number
from workshop_runtime import WorkshopUnavailable, WorkshopWriteUnconfirmed

PRESETS = ('1.25×', '1.5×', '2×')
PURSE_BUILDS = {'ktc-game251': '27203942', 'ktc-game252': '27257709', 'ktc-game253': '27314101',
                'ktc-game254': '27444405', 'ktc-game255': '27502081'}
# Inflated BiomeData.GetPrefabSwap<BagCurrency> MethodInfo slot and body.
PREFAB_SWAPS = {'ktc-game251': (0xCAA9280, 0x2BEF5A0), 'ktc-game252': (0xCAAE548, 0x2BF2D70),
                'ktc-game253': (0xCAAF578, 0x2BF3980),
                'ktc-game254': (0xCAB3BF8, 0x2BF7330),
                'ktc-game255': (0xCAB3D48, 0x2BF76E0)}


@dataclass(frozen=True)
class PurseProfile:
    scale: float
    count: int
    prefabs: tuple[str, ...] = ()


@lru_cache(maxsize=len(PURSE_BUILDS))
def load_profiles(build):
    if build is None:
        return {}
    folder = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    raw = json.loads((folder/'assets/physical_purse_profiles.json').read_text(encoding='utf-8'))
    result = {}
    for row in raw['profiles']:
        if (row['build'] == build and row['preset'] in PRESETS and row['bag']
                and .4 <= row['scale'] < 1. and 35 < row['capacity'] <= 120 and row['evidence']):
            result[row['bag'], row['preset']] = PurseProfile(row['scale'], row['capacity'], tuple(row['prefabs']))
    return result


@dataclass(frozen=True)
class Scale:
    transform: int
    native: int
    original: bytes
    applied: bytes


def live_purse(game, runtime, wallet):
    """The Wallet can exist before its physical currency display is linked."""
    if runtime.fields(wallet).get('_currencyBag') != 0x70:
        return 0
    bag = game.read_ptr(wallet + 0x70)
    if bag and runtime.class_name(bag) == 'CurrencyBag' and game.read_ptr(bag + 0x10):
        return bag
    return 0


def object_caption(game, obj):
    native = game.read_ptr(obj + 0x10) if obj else 0
    go = game.read_ptr(native + 0x20) if native else 0
    pointer_ = game.read_ptr(go + 0x50) if go else 0
    raw = game.read_mem(pointer_, 128) if pointer_ else None
    return raw.split(b'\0', 1)[0].decode('utf-8', 'replace').removesuffix('(Clone)') if raw else ''


def bag_objects(game, runtime, bag):
    visible = pointer(game, runtime, bag, '_currencyObjects')
    rows = list(list_objects(runtime, visible, 300)) if visible else []
    pools = pointer(game, runtime, bag, '_pools')
    if runtime.class_name(pools) != 'CurrencyMap`1':
        raise WorkshopUnavailable('袋内币件缓存尚未准备好。')
    for kind in (0, 1):
        # CurrencyMap's serialized fields are not the live _map entries.
        stack = runtime.managed(pools, 'get_Item', kind)
        if runtime.class_name(stack) != 'Stack`1':
            raise WorkshopUnavailable('袋内币件缓存尚未准备好。')
        array = pointer(game, runtime, stack, '_array')
        count = number(game, runtime, stack, '_size')
        if count is None or not 0 <= count <= 300:
            raise WorkshopUnavailable('袋内币件缓存尚未准备好。')
        if not count:
            continue
        size = read_number(runtime, array + 0x18, '<I')
        block = runtime.read(array + 0x20, count * 8)
        if count > size or len(block) != count * 8:
            raise WorkshopUnavailable('袋内币件缓存已变化。')
        rows.extend(obj for obj, in struct.iter_unpack('<Q', block) if obj)
    return tuple(dict.fromkeys(rows))


def bag_prefabs(game, runtime):
    currency = pointer(game, runtime, runtime.refresh_scene()[0], 'currency')
    cache = pointer(game, runtime, currency, '_currencyMappingCache')
    array = pointer(game, runtime, cache, '_entries')
    count = number(game, runtime, cache, '_count')
    if (runtime.class_name(currency) != 'CurrencyManager' or runtime.class_name(cache) != 'Dictionary`2'
            or runtime.class_name(array) != 'Entry[]' or count is None or not 1 <= count <= 16):
        raise WorkshopUnavailable('当前币种的入袋模板尚未读到。')
    data = runtime.read(array + 0x20, 32 * count)
    if len(data) != 32 * count or count > read_number(runtime, array + 0x18, '<I'):
        raise WorkshopUnavailable('入袋模板已变化。')
    rows = {}
    for _, link, kind, mapped_kind, config in struct.iter_unpack('<Iii4xi4xQ', data):
        if link < -1 or kind not in (0, 1):
            continue
        if (mapped_kind != kind or runtime.class_name(config) != 'CurrencyConfig'
                or number(game, runtime, config, 'CurrencyType') != kind):
            raise WorkshopUnavailable('币种的入袋模板与核对的结构不一致。')
        if number(game, runtime, config, 'GoesIntoBag', '<B') == 1:
            rows[kind] = pointer(game, runtime, config, 'BagPrefab')
    if not rows.get(0) or not rows.get(1):
        raise WorkshopUnavailable('金币、宝石的实体模板尚未准备好。')
    expected = PREFAB_SWAPS.get(binding(game).id)
    if expected is None:
        raise WorkshopUnavailable('本构建的币件样式入口尚未核对。')
    slot, entry = expected
    method = runtime.ptr(runtime.base + slot)
    owner = runtime.ptr(method + 0x20) if method else 0
    if (not owner or runtime.ptr(method) != runtime.base + entry
            or runtime.text(runtime.ptr(owner + 0x10)) != 'BiomeData'
            or runtime.text(runtime.ptr(method + 0x18)) != 'GetPrefabSwap'
            or runtime.read(method + 0x52, 1) != b'\x01'):
        raise WorkshopUnavailable('本岛的币件样式尚未读到。')
    result = tuple(runtime.managed_info(0, method, rows[kind]) for kind in (0, 1))
    if any(runtime.class_name(obj) != 'BagCurrency' or number(game, runtime, obj, '_currencyType') != kind
           for kind, obj in enumerate(result)):
        raise WorkshopUnavailable('本岛的实体币件模板尚未准备好。')
    return result


class PhysicalPurse:
    def __init__(self, game, profiles=None):
        self.game = game
        self._profiles = profiles
        self.capacity = OwnedScalars(game)
        self.scales = {}
        self.setting = None
        self.plan = ()
        self.templates = ()

    @property
    def profiles(self):
        if self._profiles is not None:
            return self._profiles
        return load_profiles(PURSE_BUILDS.get(binding(self.game).id))

    def profile(self, player, preset):
        profile = self.profiles.get((player.name, preset))
        if profile is None:
            raise WorkshopUnavailable('该档尚待混装实机验收。')
        return profile

    def transform(self, runtime, obj):
        game = self.game
        if runtime.class_name(obj) != 'BagCurrency':
            raise WorkshopUnavailable('袋内币件类型已变化。')
        both = number(game, runtime, obj, '_usesBothColliders', '<B')
        if (not pointer(game, runtime, obj, '_mainCollider') or both not in (0, 1) or
                both and not pointer(game, runtime, obj, '_secondaryCollider')):
            raise WorkshopUnavailable('袋内币件碰撞体尚未核对。')
        transform = runtime.managed(obj, 'get_transform')
        if runtime.class_name(transform) not in ('Transform', 'RectTransform') or not game.read_ptr(transform+16):
            raise WorkshopUnavailable('袋内币件的位置节点尚未读到。')
        return transform

    def scale_of(self, runtime, obj):
        boxed = call_checked(runtime, obj, 'get_localScale', 0x89C2AE0)
        if runtime.class_name(boxed) != 'Vector3':
            raise WorkshopUnavailable('袋内币件大小尚未读到。')
        value = runtime.read(boxed + 16, 12)
        if len(value) != 12 or not all(0 < axis <= 10 for axis in struct.unpack('<3f', value)):
            raise WorkshopUnavailable('袋内币件大小超出支持范围。')
        return value

    def remember_clone(self, runtime, obj, transform):
        identity = self.game.read_ptr(transform + 16)
        known = self.scales.get(transform)
        if not self.templates or known and known.native == identity:
            return
        kind = number(self.game, runtime, obj, '_currencyType')
        source = self.templates[kind] if kind in (0, 1) else None
        original = self.scales.get(source[1]) if source else None
        # A cloned prefab already carries the scaled transform. Use its exact
        # saved baseline and leave independently sized objects alone.
        if (original and object_caption(self.game, obj) == source[0]
                and self.scale_of(runtime, transform) == original.applied):
            self.scales[transform] = Scale(transform, identity, original.original, original.applied)

    def resize(self, runtime, transform, factor):
        identity = self.game.read_ptr(transform + 16)
        current = self.scale_of(runtime, transform)
        recorded = self.scales.get(transform)
        if recorded and recorded.native == identity:
            if current not in (recorded.original, recorded.applied):
                raise WorkshopUnavailable('袋内币件大小已变化，请先核对。')
            original = recorded.original
        else:
            original = current
        desired = struct.pack('<3f', *(x*factor for x in struct.unpack('<3f', original)))
        self.scales[transform] = Scale(transform, identity, original, desired)
        if current != desired:
            call_checked(runtime, transform, 'set_localScale', 0x89C41E0, desired)
            if self.scale_of(runtime, transform) != desired:
                raise WorkshopWriteUnconfirmed('袋内币件缩放待核对。')

    def prepare(self, runtime, players, preset):
        profiles = tuple(self.profile(player, preset) for player in players)
        if len({row.scale for row in profiles}) != 1:
            raise WorkshopUnavailable('两位君主的钱袋需要相同的币件尺寸。')
        # On 27444405 the wallet counts one crown towards TotalCapacity,
        # but it has no CurrencyBag model. Keep counting it in overflow().
        max_crowns = 1 if binding(self.game).id == 'ktc-game254' else 0
        if any(not 0 <= player.amounts[2] <= max_crowns or any(player.amounts[3:])
               for player in players):
            raise WorkshopUnavailable('当前有未经物理验收的特殊币种。')
        prefabs = bag_prefabs(self.game, runtime)
        names = tuple(object_caption(self.game, obj) for obj in prefabs)
        if any(profile.prefabs and profile.prefabs != names for profile in profiles):
            raise WorkshopUnavailable('当前币件外形尚未完成混装验收。')
        bag = tuple(obj for player in players for obj in bag_objects(self.game, runtime, player.bag))
        return profiles, prefabs, bag

    def apply(self, runtime, players, preset, *, capacity=True):
        profiles, prefabs, coins = self.prepare(runtime, players, preset)
        scale = profiles[0].scale
        nodes = {obj: self.transform(runtime, obj) for obj in dict.fromkeys((*prefabs, *coins))}
        for obj in coins:
            self.remember_clone(runtime, obj, nodes[obj])
        self.plan = tuple(zip(players, profiles))
        self.setting = preset
        self.templates = tuple((object_caption(self.game, obj), nodes[obj]) for obj in prefabs)
        # Use the native clear path only if resizing existing in-bag geometry.
        for player in players:
            call_checked(runtime, player.bag, 'Clear', 0x24BADA0)
        for transform in nodes.values():
            self.resize(runtime, transform, scale)
        if capacity:
            for player, profile in self.plan:
                self.capacity.change(runtime, player.wallet, 'TotalCapacity', '<i', profile.count)
                call_checked(runtime, player.bag, 'Refresh', 0x24BDD00)

    def adopt_capacity(self, runtime):
        for player, profile in self.plan:
            self.capacity.adopt(runtime, player.wallet, 'TotalCapacity', '<i', player.original, profile.count)
        for player, _ in self.plan:
            call_checked(runtime, player.bag, 'Refresh', 0x24BDD00)

    def restore(self, runtime, players, *, refresh=True, capacity=True):
        if not (self.setting or self.scales or self.capacity.records):
            return
        for player in players:
            for obj in bag_objects(self.game, runtime, player.bag):
                transform = self.transform(runtime, obj)
                self.remember_clone(runtime, obj, transform)
            call_checked(runtime, player.bag, 'Clear', 0x24BADA0)
        for obj, row in tuple(self.scales.items()):
            current = self.game.read_mem(obj + 16, 8)
            if current is None or len(current) != 8:
                raise WorkshopUnavailable('袋内币件大小恢复待确认。')
            if int.from_bytes(current, 'little') == row.native and self.scale_of(runtime, obj) == row.applied:
                call_checked(runtime, obj, 'set_localScale', 0x89C41E0, row.original)
                if self.scale_of(runtime, obj) != row.original:
                    raise WorkshopWriteUnconfirmed('币件原始大小恢复待确认。')
            self.scales.pop(obj)
        if capacity:
            self.capacity.restore()
        else:
            self.capacity.records.clear()
        for player in players:
            if refresh:
                call_checked(runtime, player.bag, 'Refresh', 0x24BDD00)
        self.setting = None
        self.plan = ()
        self.templates = ()
