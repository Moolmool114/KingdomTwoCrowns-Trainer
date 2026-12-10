"""Advance the native calendar after the game has written a recovery point."""
from game_compatibility import invoke_game
import math
import re
import struct
import time

from save_vault import stamp


MAX_ADVANCE_DAYS = 365
SAVE_TIMEOUT = 15.0
SAVE_SETTLE = 0.25


def parse_days(value):
    if isinstance(value, str):
        value = value.strip()
        value = int(value) if re.fullmatch('[0-9]{1,3}', value) else None
    if type(value) is not int or not 1 <= value <= MAX_ADVANCE_DAYS:
        raise ValueError(f'请输入 1–{MAX_ADVANCE_DAYS} 天之间的整数。')
    return value


def disk_stamp(source):
    try:
        return stamp(source)
    except FileNotFoundError:
        return None


def capture_before_advance(runtime, vault, context, days):
    from workshop_runtime import WorkshopUnavailable

    if vault is None or vault.error:
        raise WorkshopUnavailable('回档箱暂不可用。请检查档案目录后再推进。')
    game = runtime.game
    if not (getattr(game, 'fingerprint_report', None) or {}).get('compatibility', {}).get('verified'):
        raise WorkshopUnavailable('当前游戏构建尚未验证，推进天数不可用。')
    if invoke_game(runtime, 0x6A03D0) & 0xFF:
        raise WorkshopUnavailable('请在本地地图推进天数。')
    return capture_calendar_point(runtime, vault, context, days)


def capture_calendar_point(runtime, vault, context, days, *, rewind=False):
    from workshop_runtime import WorkshopUnavailable

    verb = '回拨' if rewind else '推进'
    if vault is None or vault.error:
        raise WorkshopUnavailable(f'回档箱暂不可用。请检查档案目录后再{verb}。')
    game = runtime.game
    epoch = getattr(game, '_feature_epoch', 0)
    runtime.check_scene()
    game_object = runtime.ptr(game.get_managers_inst() + 0x80)
    if runtime.class_name(game_object) != 'Game' or not runtime.ptr(game_object + 0x10):
        raise WorkshopUnavailable(f'请等待地图载入后再{verb}。')
    try:
        old = disk_stamp(vault.source)
        can_save = runtime.managed(game_object, 'get_CanSave')
        if not can_save or runtime.read(can_save + 0x10, 1) != b'\x01':
            raise WorkshopUnavailable(f'游戏目前不能保存，请回到地图再{verb}。')
        runtime.managed(game_object, 'TriggerSave')
        deadline = time.monotonic() + SAVE_TIMEOUT
        observed = None
        since = deadline
        while time.monotonic() < deadline:
            if epoch != getattr(game, '_feature_epoch', 0):
                raise WorkshopUnavailable(f'功能状态已变化，取消{verb}。')
            runtime.check_scene()
            current = disk_stamp(vault.source)
            now = time.monotonic()
            if current != observed:
                observed, since = current, now
            if current is not None and current != old and now - since >= SAVE_SETTLE:
                entry = vault.snapshot(f'{verb} {days} 天前', context, force=True, expected_stamp=current)
                runtime.check_scene()
                if epoch != getattr(game, '_feature_epoch', 0):
                    raise WorkshopUnavailable(f'回档点已保存，功能状态已变化，取消{verb}。')
                return entry
            time.sleep(0.08)
    except (OSError, ValueError) as error:
        raise WorkshopUnavailable(f'回档点保存失败，已取消{verb}。{error}') from error
    raise WorkshopUnavailable(f'还没收到游戏的新存档，已取消{verb}。回到地图后可以重试。')


def campaign_play_days(runtime):
    campaign = invoke_game(runtime, 0x7B5C40)
    if not campaign or runtime.fields(campaign).get('playTimeDays') != 0x110:
        return None
    raw = runtime.read(campaign + 0x110, 8)
    if len(raw) != 8:
        return None
    value = struct.unpack('<d', raw)[0]
    return value if math.isfinite(value) and value >= 0 else None
