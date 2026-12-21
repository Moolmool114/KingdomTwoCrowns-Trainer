"""Rebuild only the native campaign calendar and its future Director events."""
from game_compatibility import invoke_game
from dataclasses import dataclass, replace
import logging
import math
import struct

from workshop_calendar import capture_calendar_point, parse_days
from workshop_runtime import WorkshopUnavailable
from game_fingerprint import SUPPORTED_GAME_RULES


PROMPT_PREFERENCE = 'calendar_rewind_skip_backup_prompt'
HORIZON = 10  # Director.Update also plans in blocks of ten days.
LOG = logging.getLogger('KingdomTrainer')


@dataclass(frozen=True)
class RewindArrival:
    identity: tuple
    before_day: int
    target_day: int
    checked_scene: tuple


def scene_stamp(game):
    return (getattr(game, '_process_generation', 0), getattr(game, '_scene_generation', 0),
            game.scene_identity())


def read_value(runtime, address, fmt):
    size = struct.calcsize(fmt)
    raw = runtime.read(address, size)
    if len(raw) != size:
        raise WorkshopUnavailable('日历数据尚未读到，请等待地图载入。')
    return struct.unpack(fmt, raw)[0]


def target_date(day, first_visit, days, play_days=None):
    days = parse_days(days)
    target = day - days
    if target < max(1, first_visit):
        raise WorkshopUnavailable('回拨日期不能早于本任君主首次登上本岛的那一天。')
    if play_days is not None and (not math.isfinite(play_days) or play_days <= days):
        raise WorkshopUnavailable('离岛衰败用的累计天数不足。可取消勾选后回拨日历。')
    return target


def scheduled_events(runtime, queue):
    if runtime.class_name(queue) != 'List`1':
        raise WorkshopUnavailable('未读到原版日程表，回拨未能完成。')
    items = runtime.ptr(queue + 0x10)
    count = read_value(runtime, queue + 0x18, '<i')
    capacity = read_value(runtime, items + 0x18, '<I') if items else 0
    if not items or not 0 <= count <= min(capacity, 512):
        raise WorkshopUnavailable('原版日程表长度异常，回拨未能完成。')
    if not count:
        return ()
    raw = runtime.read(items + 0x20, count * 8)
    if len(raw) != count * 8:
        raise WorkshopUnavailable('原版日程表没有读完，回拨未能完成。')
    result = []
    for event, in struct.iter_unpack('<Q', raw):
        if runtime.class_name(event) != 'DirectorEvent':
            raise WorkshopUnavailable('发现不认识的日程类型，回拨未能完成。')
        raw_event = runtime.read(event + 0x10, 12)
        if len(raw_event) != 12:
            raise WorkshopUnavailable('原版日程表没有读完，回拨未能完成。')
        kind, day, hour = struct.unpack('<iif', raw_event)
        if not (0 <= kind <= 5 and day >= 0 and math.isfinite(hour)):
            raise WorkshopUnavailable('原版日程包含异常日期，回拨未能完成。')
        result.append((event, kind, day, hour))
    return tuple(result)


class CalendarRewind:
    def __init__(self, runtime):
        self.runtime = runtime
        self.game = runtime.game
        self.runtime.check_scene()
        self.scene = self.game.scene_identity()
        self.epoch = getattr(self.game, '_feature_epoch', 0)
        fingerprint = getattr(self.game, 'fingerprint_report', None) or {}
        if fingerprint.get('compatibility', {}).get('rule_set') != SUPPORTED_GAME_RULES:
            raise WorkshopUnavailable('当前游戏构建尚未验证，日历回拨不可用。')
        managers = self.game.get_managers_inst()
        self.director = runtime.ptr(managers + 0x30)
        self.director_native = runtime.ptr(self.director + 0x10) if self.director else 0
        self.enemies = runtime.ptr(managers + 0x38)
        self.game_object = runtime.ptr(managers + 0x80)
        self.campaign = invoke_game(runtime, 0x7B5C40)  # CampaignSaveData.current
        if not self.director_native or any(runtime.class_name(obj) != name for obj, name in (
                (self.director, 'Director'), (self.enemies, 'EnemyManager'),
                (self.game_object, 'Game'), (self.campaign, 'CampaignSaveData'))):
            raise WorkshopUnavailable('请等待战役地图载入后再回拨。')
        if read_value(runtime, runtime.field(self.campaign, 'challengeId'), '<i') != 0:
            raise WorkshopUnavailable('日历回拨只在本地战役中可用。')
        self.playing = runtime.field(self.director, '_playing')
        self.queue = runtime.field(self.director, '_events')
        self.last = runtime.field(self.director, '_lastDayAdded')
        self.sort = runtime.field(self.director, '_needsSort')
        self.season_start = runtime.field(self.director, '<CurrentSeasonStartDay>k__BackingField')
        self.play_days = runtime.field(self.campaign, 'playTimeDays')

    def check(self):
        self.runtime.check_scene()
        if (self.scene != self.game.scene_identity()
                or self.epoch != getattr(self.game, '_feature_epoch', 0)
                or self.runtime.ptr(self.scene[0] + 0x30) != self.director
                or self.runtime.ptr(self.director + 0x10) != self.director_native):
            raise WorkshopUnavailable('地图或功能状态已变化，日历回拨已取消。')

    def read(self, address, fmt):
        return read_value(self.runtime, address, fmt)

    def write(self, address, fmt, value):
        self.runtime.check_scene()
        data = struct.pack(fmt, value)
        if not self.game.write_mem(address, data) or self.runtime.read(address, len(data)) != data:
            raise WorkshopUnavailable('游戏没有确认日历写入。')

    def write_play_days(self, value):
        # The main game loop can add a fraction even while Director.Update is paused.
        self.runtime.check_scene()
        if (not self.game.write_mem(self.play_days, struct.pack('<d', value))
                or not 0 <= self.read(self.play_days, '<d') - value < .02):
            raise WorkshopUnavailable('游戏没有确认日历写入。')

    def replace_queue(self, queue):
        r = self.runtime
        r.api('il2cpp_gc_wbarrier_set_field', self.director, self.queue, queue)
        if r.ptr(self.queue) != queue:
            raise WorkshopUnavailable('游戏没有确认日程表切换。')

    def day(self):
        return invoke_game(self.runtime, 0x537610, self.director) & 0xFFFFFFFF

    def identity(self):
        from feature_memory import SaveIdentityReader

        reader = SaveIdentityReader(self.game)
        selected = reader.sample()
        if selected and reader.campaign == self.campaign:
            return selected['key'], self.read(self.runtime.field(self.campaign, 'reign'), '<i')
        return None

    def refresh_season(self):
        self.write(self.season_start, '<i', -1)
        self.runtime.managed(self.director, 'ForceUpdateSeason')
        self.runtime.managed(self.director, 'UpdatePreviousSeason')

    def verify_window(self):
        self.check()
        r = self.runtime
        if invoke_game(r, 0x6A03D0) & 0xFF:
            raise WorkshopUnavailable('日历回拨只在本地战役中可用。')
        allowed = r.managed(self.game_object, 'get_CanSave')
        if (not allowed or r.read(allowed + 0x10, 1) != b'\x01'
                or r.read(self.playing, 1) != b'\x01'
                or not invoke_game(r, 0x5373D0, self.director) & 0xFF):
            raise WorkshopUnavailable('请在地图的白天、没有怪潮时回拨日历。')
        field = lambda name: r.field(self.enemies, name)
        if (r.ptr(field('_redMoonStartCoroutine')) or self.read(field('_retaliationsQueued'), '<i')
                or any(r.read(field(name), 1) != b'\x00' for name in (
                    '_enemiesAttacking', 'isEndlessNight', '<isRedMoon>k__BackingField', '<isDarkness>k__BackingField'))
                or invoke_game(r, 0x553990, self.enemies) & 0xFF
                or invoke_game(r, 0x553860, self.enemies) & 0xFF):
            raise WorkshopUnavailable('请等血月、反击或剧情怪潮结束后再回拨。')

    def destination(self, days, adjust_decay):
        first_visit = max(self.read(self.director + 0xA0, '<i'),
                          self.read(self.director + 0xAC, '<i'))
        return target_date(self.day(), first_visit, days,
                           self.read(self.play_days, '<d') if adjust_decay else None)

    def reschedule(self, target, hour, queue):
        r, director = self.runtime, self.director
        self.write(self.last, '<i', target - 1)
        r.managed(director, 'AddCycle', target - 1, HORIZON)
        if self.read(self.last, '<i') != target - 1 + HORIZON:
            raise WorkshopUnavailable('游戏没有排完回拨后的日程。')
        r.managed(director, 'set_TotalDaysInReign', target)
        if self.day() != target:
            raise WorkshopUnavailable('游戏没有确认回拨后的日期。')
        seconds = self.read(director + 0x20, '<f')
        if not math.isfinite(seconds) or seconds <= 0:
            raise WorkshopUnavailable('游戏时钟数据异常，回拨未能完成。')
        # Hour zero only schedules today’s waves. Execute that entry to generate the
        # real spawn times. Never execute expired spawns, portal opens or day flips.
        for event, kind, day, at in scheduled_events(r, queue):
            if kind == 4 and day == target and at <= hour:
                r.managed(event, 'Execute', seconds)
        for index, (_, _, day, at) in reversed(tuple(enumerate(scheduled_events(r, queue)))):
            if (day, at) <= (target, hour):
                r.managed(queue, 'RemoveAt', index)
        r.managed(director, 'SortEvents')
        future = scheduled_events(r, queue)
        if not future or any((day, at) <= (target, hour) for _, _, day, at in future):
            raise WorkshopUnavailable('游戏没有确认回拨后的未来日程。')

    def apply(self, days, adjust_decay):
        r, director = self.runtime, self.director
        self.verify_window()
        old = r.ptr(self.queue)
        scheduled_events(r, old)
        root_names = ('il2cpp_object_new', 'il2cpp_gchandle_new', 'il2cpp_gchandle_free',
                      'il2cpp_gc_wbarrier_set_field')
        if any(name not in r.exports() for name in root_names):
            raise WorkshopUnavailable('当前构建缺少日历回拨所需的运行时接口。')
        # Resolve methods while the normal calendar is still running.
        for obj, methods in ((old, (('.ctor', 0), ('RemoveAt', 1))), (director, (
                ('AddCycle', 2), ('set_TotalDaysInReign', 1), ('SortEvents', 0),
                ('ForceUpdateSeason', 0), ('UpdatePreviousSeason', 0)))):
            for method, count in methods:
                r.method_info(obj, method, count)
        roots = []
        try:
            new = r.api('il2cpp_object_new', r.ptr(old))
            for queue in (new, old):
                handle = r.api('il2cpp_gchandle_new', queue, 0) if queue else 0
                if not handle:
                    raise WorkshopUnavailable('无法准备回拨后的日程表。')
                roots.append(handle)
            r.managed(new, '.ctor')
            self.verify_window()
            if r.ptr(self.queue) != old:
                raise WorkshopUnavailable('地图日程已刷新，请重新发起回拨。')
            before, target = self.replace_and_commit(old, new, days, adjust_decay)
        finally:
            for handle in reversed(roots):
                try:
                    r.api('il2cpp_gchandle_free', handle)
                except WorkshopUnavailable:
                    LOG.warning('[CALENDAR_REWIND] Game scene changed before releasing a calendar reference')
        try:
            identity = self.identity()
        except WorkshopUnavailable:
            identity = None
        if identity:
            previous = getattr(self.game, '_rewind_arrival', None)
            if previous and previous.identity == identity:
                before = max(before, previous.before_day)
            self.game._rewind_arrival = RewindArrival(identity, before, target, scene_stamp(self.game))

    def replace_and_commit(self, old, new, days, adjust_decay):
        r, director = self.runtime, self.director
        changed = False
        season_changed = False
        decay_target = None
        try:
            self.write(self.playing, '<B', 0)
            before = self.day()
            target = self.destination(days, adjust_decay)
            hour = self.read(director + 0xB8, '<f')
            last = self.read(self.last, '<i')
            sort = self.read(self.sort, '<B')
            season_start = self.read(self.season_start, '<i')
            if not (math.isfinite(hour) and 0 <= hour < 24 and target < 0x7FFFFFFF - HORIZON):
                raise WorkshopUnavailable('游戏时钟正在换日，请稍后回拨。')
            self.check()
            changed = True
            self.replace_queue(new)
            self.reschedule(target, hour, new)
            self.check()
            season_changed = True
            self.refresh_season()
            if adjust_decay:
                current = self.read(self.play_days, '<d')
                target_date(before, 1, days, current)
                # Keep the normal fractional play time accrued while preparing the command.
                decay_target = current - days
                self.write_play_days(decay_target)
            LOG.info('[CALENDAR_REWIND] before=%d target=%d hour=%.2f horizon=%d decay=%s',
                     before, target, hour, self.read(self.last, '<i'), adjust_decay)
        except Exception as error:
            if changed:
                try:
                    r.check_scene()
                    self.replace_queue(old)
                    r.managed(director, 'set_TotalDaysInReign', before)
                    self.write(self.last, '<i', last)
                    self.write(self.sort, '<B', sort)
                    if season_changed:
                        self.refresh_season()
                        self.write(self.season_start, '<i', season_start)
                    if decay_target is not None:
                        accrued = self.read(self.play_days, '<d')
                        # The game loop may have added a fraction after the write.
                        if 0 <= accrued - decay_target < days:
                            self.write_play_days(accrued + days)
                except Exception as rollback:
                    LOG.exception('[CALENDAR_REWIND] Calendar restoration could not be confirmed')
                    raise WorkshopUnavailable('回拨结果尚未确认，请先检查游戏日期和回档点。') from rollback
            if isinstance(error, (WorkshopUnavailable, struct.error)):
                raise WorkshopUnavailable(str(error)) from error
            LOG.exception('[CALENDAR_REWIND] Unexpected error while rebuilding the calendar')
            raise WorkshopUnavailable('日历回拨已取消。详情可在日志查看。') from error
        finally:
            current = self.game.scene_identity()
            if (current and current[2] == self.scene[2]
                    and r.ptr(current[0] + 0x30) == director
                    and r.ptr(director + 0x10) == self.director_native):
                # The camera can be replaced without replacing the suspended Director.
                if not self.game.write_mem(self.playing, b'\x01') or r.read(self.playing, 1) != b'\x01':
                    raise WorkshopUnavailable('回拨结果尚未确认，请先检查游戏日期和回档点。')
        return before, target


def synchronize_arrival(game):
    """Keep the rewound season in step when the original landing code resets it."""
    pending = getattr(game, '_rewind_arrival', None)
    if pending is None or not game.is_gameplay_ready():
        return False
    current = scene_stamp(game)
    if not current[2] or current == pending.checked_scene or not game._workshop_lock.acquire(blocking=False):
        return False
    try:
        if pending is not game._rewind_arrival or current != scene_stamp(game):
            return False
        runtime = game._get_workshop_runtime()
        runtime.refresh_scene()
        entry = CalendarRewind(runtime)
        if (invoke_game(runtime, 0x599E30, entry.game_object) & 0xFFFFFFFF) != 2:  # Game.State.Playing
            return False
        game._rewind_arrival = replace(pending, checked_scene=current)
        if entry.identity() != pending.identity or invoke_game(runtime, 0x6A03D0) & 0xFF:
            return False
        day = entry.day()
        if not pending.target_day <= day < pending.before_day:
            game._rewind_arrival = None
            return False
        expected = invoke_game(runtime, 0x531FB0, entry.director, day) & 0xFFFFFFFF
        current_season = invoke_game(runtime, 0x537350, entry.director) & 0xFFFFFFFF
        if expected not in (1, 2, 4, 8) or expected == current_season:
            return False
        entry.check()
        if entry.day() != day:
            return False
        old_start = entry.read(entry.season_start, '<i')
        try:
            entry.refresh_season()
        except WorkshopUnavailable:
            entry.check()
            if entry.read(entry.season_start, '<i') == -1:
                entry.write(entry.season_start, '<i', old_start)
            raise
        actual = invoke_game(runtime, 0x537350, entry.director) & 0xFFFFFFFF
        LOG.info('[CALENDAR_ARRIVAL] day=%d season_before=%d expected=%d actual=%d',
                 day, current_season, expected, actual)
        return actual == expected
    except WorkshopUnavailable:
        game._rewind_arrival = replace(pending, checked_scene=current)
        LOG.info('[CALENDAR_ARRIVAL] Game did not confirm the seasonal refresh on this island', exc_info=True)
        return False
    finally:
        game._workshop_lock.release()


def execute(runtime, day_count, adjust_decay, make_point, vault, context):
    try:
        days = parse_days(day_count)
    except ValueError as error:
        raise WorkshopUnavailable(str(error)) from error
    rewind = CalendarRewind(runtime)
    rewind.verify_window()
    rewind.destination(days, adjust_decay)
    if make_point:
        capture_calendar_point(runtime, vault, context, days, rewind=True)
    rewind.apply(days, adjust_decay)
    date_note = f'战役日历已回拨 {days} 天。'
    decay_note = '已同时减少离岛衰败计时。' if adjust_decay else '离岛衰败计时照常。'
    backup_note = '回拨前存档已放入回档箱。' if make_point else '本次没有建立回档点。'
    return True, date_note + decay_note + backup_note
