"""Shared scene checks and reversible scalar settings for island management."""
from dataclasses import dataclass
import struct

from game_compatibility import binding, layout_function
from map_site_catalog import native_site
from workshop_play import local_campaign
from workshop_runtime import WorkshopUnavailable


def campaign_runtime(game):
    if binding(game).native_layout != 3:
        raise WorkshopUnavailable('当前构建尚未验证此功能。')
    runtime = game._get_workshop_runtime()
    local_campaign(runtime)
    return runtime


def site_receipt(game, runtime, obj, kind, *, active=True):
    player = native_site(game, runtime.refresh_scene()[3], False)
    site = native_site(game, obj, active)
    if not player or not site or site[1] != player[1] or runtime.class_name(obj) != kind:
        raise WorkshopUnavailable('当前岛屿对象已变化，请重新读取。')
    return obj, game.read_ptr(obj + 0x10), site[0]


def call_checked(runtime, obj, name, rva, *args):
    method = runtime.method_info(obj, name, len(args))
    if runtime.ptr(method) != layout_function(runtime.game, runtime.base, rva):
        raise WorkshopUnavailable('原版操作入口已变化，请重新读取。')
    return runtime.managed_info(obj, method, *args)


@dataclass(frozen=True)
class Scalar:
    identity: int
    address: int
    baseline: bytes
    applied: bytes


class OwnedScalars:
    """Leave consumed progress and transactions to the game. Restore tuning only."""

    def __init__(self, game):
        self.game = game
        self.records = {}

    def original(self, runtime, obj, field, fmt):
        key = obj, field
        prior = self.records.get(key)
        if prior and self.game.read_ptr(obj + 0x10) == prior.identity:
            return struct.unpack(fmt, prior.baseline)[0]
        raw = self.game.read_mem(runtime.field(obj, field), struct.calcsize(fmt))
        if raw is None or len(raw) != struct.calcsize(fmt):
            raise WorkshopUnavailable('游戏原值尚未读到。')
        return struct.unpack(fmt, raw)[0]

    def change(self, runtime, obj, field, fmt, desired):
        game = self.game
        address = runtime.field(obj, field)
        identity = game.read_ptr(obj + 0x10)
        encoded = struct.pack(fmt, desired)
        current = game.read_mem(address, len(encoded))
        if not identity or current is None or len(current) != len(encoded):
            raise WorkshopUnavailable('游戏对象尚未准备好。')
        key = obj, field
        prior = self.records.get(key)
        if prior and prior.identity != identity:
            self.records.pop(key)
            prior = None
        if prior and current not in (prior.baseline, prior.applied):
            raise WorkshopUnavailable('游戏中的参数发生变化，请恢复后重新应用。')
        if current == encoded and not prior:
            return
        if current != encoded:
            runtime.check_scene()
            if game.read_ptr(obj + 0x10) != identity or game.read_mem(address, len(encoded)) != current:
                raise WorkshopUnavailable('对象或参数已变化，请重新读取。')
            self.records[key] = Scalar(identity, address, prior.baseline if prior else current, encoded)
            if not game.write_mem(address, encoded) or game.read_mem(address, len(encoded)) != encoded:
                raise WorkshopUnavailable('参数写入待核对。')

    def restore(self, keep=()):
        game = self.game
        for key, row in tuple(self.records.items()):
            if key in keep:
                continue
            obj, _ = key
            raw = game.read_mem(obj + 0x10, 8)
            if raw is None or len(raw) != 8:
                raise WorkshopUnavailable('游戏对象恢复待确认。')
            if struct.unpack('<Q', raw)[0] == row.identity:
                current = game.read_mem(row.address, len(row.applied))
                if current is None or len(current) != len(row.applied):
                    raise WorkshopUnavailable('游戏参数恢复待确认。')
                if current == row.applied and row.applied != row.baseline:
                    if not game.write_mem(row.address, row.baseline) or game.read_mem(
                            row.address, len(row.baseline)) != row.baseline:
                        raise WorkshopUnavailable('游戏参数恢复待确认。')
            self.records.pop(key)

    def adopt(self, runtime, obj, name, fmt, baseline, applied):
        address = runtime.field(obj, name)
        identity = self.game.read_ptr(obj + 0x10)
        previous, current = struct.pack(fmt, baseline), struct.pack(fmt, applied)
        if not identity or self.game.read_mem(address, len(current)) != current:
            raise WorkshopUnavailable('游戏参数应用待核对。')
        self.records[obj, name] = Scalar(identity, address, previous, current)
