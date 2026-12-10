"""Run bounded on/off checks against the attached, verified local game."""
from collections import Counter
from ctypes import POINTER, byref, c_int, c_uint64
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from threading import Event
import time
import traceback
from uuid import uuid4

from feature_status import native_stamina, native_wall_state, stamina_address
from workshop_play import has_local_second_player, local_campaign
from workshop_runtime import WorkshopUnavailable


@dataclass(frozen=True)
class Check:
    id: int
    label: str
    hooks: tuple[int, ...]


# The live readback deliberately uses its own table. Signature-matching and
# legacy flags cannot distinguish an installed hook from a successful scan.
CHECKS = (
    Check(0, '君主免伤', (0, 1)), Check(1, '无限体力', ()),
    Check(2, '免费消费', (4, 5, 6, 25, 100)), Check(3, '原版免余额检查', (6, 25)),
    Check(6, '城墙免伤', (9,)), Check(7, '工匠快速施工', (10, 11)),
    Check(8, '阻止进入夜晚', (12,)), Check(10, '子民免伤', (21, 22, 23, 26)),
    Check(12, '伙伴防盗', (19, 20, 33)), Check(13, '隐士防盗', (33,)),
    Check(20, '坐骑技能免冷却', (35,)), Check(21, '沙漏充能', (34,)),
    Check(25, '国库互通', (32,)), Check(26, '无限钱袋', tuple(range(110, 123))),
)
MANUAL = (
    '实际受击、结算和阵亡，屏外建造，存档写入和恢复的效果',
    '读档、离岛上船、换岛和失败重生前后的状态，由场景记录辅助核对',
    '双人、奥林匹斯任务、特殊挑战、沙漏物件和跨战役间接影响',
    '连续跑动、画面遮挡、快捷键冲突、真实帧率和长时间运行',
    '资源领取、拆建、开门、生成单位、日历推进与回拨等会改存档的命令',
)


def game_scope(game):
    return game.pid, getattr(game, '_process_generation', 0), getattr(game, '_scene_generation', 0), game.scene_identity()


def backup_latest_save(runtime, vault, context):
    if vault is None or vault.error:
        raise WorkshopUnavailable('回档箱暂不可用。')
    runtime.check_scene()
    entry = vault.snapshot('开发者实机自检前 · 最近一次写盘', context, force=True)
    runtime.check_scene()
    return entry


def inspect_hooks(game, ids):
    read = getattr(game.core, 'Core_InspectWorkshopHook', None)
    if read is None:
        raise WorkshopUnavailable('自检需要本版配套的原生核心。')
    read.argtypes = [c_int, POINTER(c_uint64), POINTER(c_uint64)]
    read.restype = c_int
    states = ('unreadable', 'original', 'installed', 'foreign')
    rows = {}
    for id_ in ids:
        address, receipt = c_uint64(), c_uint64()
        code = read(id_, byref(address), byref(receipt))
        rows[str(id_)] = {'state': states[code] if 0 <= code < len(states) else 'unreadable',
                          'address': hex(address.value), 'receipt': f'{receipt.value:016x}'}
    return rows


def memory_snapshot(game, scope):
    if not scope[-1] or game_scope(game) != scope:
        return None
    managers, kingdom, controller, player, player_native, camera, camera_native = scope[-1]
    director = game.read_ptr(managers + 0x30)
    wallet = game.read_ptr(player + 0xF0)
    steed = game.read_ptr(player + 0x1B8)
    x = game.get_transform_x(player)
    return dict(objects={key: hex(ptr or 0) for key, ptr in
                         dict(managers=managers, kingdom=kingdom, game=controller, player=player,
                              player_native=player_native, camera=camera, camera_native=camera_native,
                              director=director, wallet=wallet, steed=steed).items()},
                day=game.read_int(director + 0xA8) if director else None,
                coins=game.wallet_currency(wallet), gems=game.wallet_currency(wallet, 1),
                player_x=x if isinstance(x, (int, float)) and math.isfinite(x) else None)


def read_rule(game, check):
    if check.id == 1:
        return native_stamina(game)
    if check.id == 6:
        return native_wall_state(game)
    return bool(game.core.Core_GetCheat(check.id))


def activation_confirmed(check, before, after):
    if check.id == 10:  # Scoped to friendly objects; global callbacks must stay stock.
        return after == before
    return all(row['state'] == 'installed' and row['receipt'] != before[id_]['receipt']
               for id_, row in after.items())


class Session:
    def __init__(self, game, directory, publish=lambda event: None, cancel=None):
        self.game = game
        self.directory = Path(directory)
        self.publish = publish
        self.cancel = cancel or Event()
        self.path = None
        self.log = None

    def event(self, event, **fields):
        row = dict(utc=datetime.now(timezone.utc).isoformat(timespec='milliseconds'), event=event, **fields)
        self.log.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
        self.log.flush()
        self.publish(row)

    def failure(self, event, error, **fields):
        self.event(event, error=str(error), stack=''.join(traceback.format_exception(error))[-6000:], **fields)

    def execute(self, mode, *, authorized=False, backup=None):
        if not authorized or mode not in ('once', 'stress', 'observe'):
            raise WorkshopUnavailable('请在开发者调试模式打开实机自检。')
        self.directory.mkdir(parents=True, exist_ok=True)
        now = datetime.now().strftime('%Y%m%d-%H%M%S')
        self.path = self.directory / f'game-selfcheck-{now}-{uuid4().hex[:6]}.jsonl'
        with self.path.open('x', encoding='utf-8', newline='\n') as self.log:
            self.event('start', mode=mode, schema=1)
            try:
                results = self.run(mode, backup)
            except Exception as error:
                self.failure('aborted', error)
                results = Counter(aborted=1)
            self.event('finish', counts=dict(results), manual=MANUAL)
        self.log = None
        return self.path, dict(results)

    def run(self, mode, backup):
        game = self.game
        if mode == 'observe':
            if not (getattr(game, 'fingerprint_report', None) or {}).get('compatibility', {}).get('verified'):
                raise WorkshopUnavailable('当前游戏构建未经验证，暂时不能记录对象状态。')
            return self.observe()
        runtime = game._get_workshop_runtime()
        local_campaign(runtime)
        scope = game_scope(game)
        if has_local_second_player(runtime, scope[-1][1]):
            raise WorkshopUnavailable('自动切换请在本地单人测试档运行。')
        if not callable(backup):
            raise WorkshopUnavailable('自动切换开始前需要在回档箱留下当前测试档。')
        if self.cancel.is_set():
            return Counter(cancelled=1)
        inspect_hooks(game, ())
        prior = backup(runtime)
        self.event('backup', id=prior.get('id') if isinstance(prior, dict) else str(prior))
        self.event('scene', pid=scope[0], process=scope[1], scene=scope[2],
                   build=(game.fingerprint_report or {}).get('game_version'), data=memory_snapshot(game, scope))
        results = Counter()
        for cycle in range(1, 4 if mode == 'stress' else 2):
            for check in CHECKS:
                if self.cancel.is_set() or game_scope(game) != scope or not game.is_gameplay_ready():
                    self.event('stopped', cycle=cycle, reason='取消或游戏场景变化')
                    results['cancelled'] += 1
                    return results
                result = self.check(check, scope, cycle)
                results[result] += 1
                if result == 'restore_failed':
                    return results
        return results

    def check(self, check, scope, cycle):
        game = self.game
        tag = dict(id=check.id, feature=check.label, cycle=cycle)
        before = inspect_hooks(game, check.hooks)
        state = read_rule(game, check)
        if state is not False or any(row['state'] != 'original' for row in before.values()):
            self.event('skipped', reason='开关已开启、未读到入口，或入口已被其他功能接管', rule=state, hooks=before, **tag)
            return 'skipped'
        if check.id in (2, 3, 25, 26) and any(game.core.Core_GetCheat(i) for i in (2, 3, 25, 26)):
            self.event('skipped', reason='钱袋或国库已有启用的互斥功能', **tag)
            return 'skipped'
        data = memory_snapshot(game, scope)
        if not data:
            self.event('skipped', reason='对象已经换场景', **tag)
            return 'skipped'
        if check.id in (25, 26):
            wallet = game.read_ptr(scope[-1][3] + 0xF0)
            capacity = game.read_int(wallet + 0x54) if wallet else 0
            coins, gems = data['coins'], data['gems']
            if coins is None or gems is None or not (10 <= coins <= 25 and 0 <= gems <= 8 and coins + gems + 2 < capacity <= 16384):
                self.event('skipped', reason='钱袋测试需要 10–25 枚金币、至多 8 颗宝石，并保留原版容量余量',
                           data=data, capacity=capacity, **tag)
                return 'skipped'
        self.event('before', hooks=before, rule=state, data=data, **tag)
        if game_scope(game) != scope or self.cancel.is_set():
            self.event('skipped', reason='开关前地图变化或已请求取消', **tag)
            return 'skipped'
        success = restored = False
        try:
            enabled = game.set_cheat(check.id, True)
            # Let the real engine see the ON state. Do not hold the UI thread.
            self.cancel.wait(.08)
            after = inspect_hooks(game, check.hooks)
            actual = read_rule(game, check)
            success = bool(enabled and actual is True and game_scope(game) == scope and activation_confirmed(check, before, after))
            effective = '开关和入口通过，子民受击行为待实机核对' if check.id == 10 else '入口或原生状态实测'
            self.event('enabled', ok=success, hooks=after, rule=actual, coverage=effective,
                       data=memory_snapshot(game, scope), **tag)
        except Exception as error:
            self.failure('enable_error', error, **tag)
        finally:
            try:
                current = game_scope(game)
                if current[:2] == scope[:2] and game.core.Core_IsAttached():
                    disabled = game.set_cheat(check.id, False)
                    actual = read_rule(game, check)
                    observed = inspect_hooks(game, check.hooks)
                    restored = bool(disabled and actual is False and observed == before)
                    self.event('restored', ok=restored, hooks=observed, rule=actual,
                               data=memory_snapshot(game, scope), scene_changed=current != scope, **tag)
                else:
                    self.event('restored', ok=False, reason='原进程已退出，无法再读取还原结果', **tag)
            except Exception as error:
                self.failure('restore_error', error, **tag)
        result = 'passed' if success and restored else 'failed' if restored else 'restore_failed'
        self.event('result', result=result, **tag)
        return result

    def observe(self):
        game = self.game
        previous = None
        end = time.monotonic() + 120.
        samples = 0
        while time.monotonic() < end and not self.cancel.is_set():
            scope = game_scope(game)
            ready = bool(scope[-1] and game.is_gameplay_ready())
            mark = scope[:3], ready, scope[-1]
            if mark != previous or (ready and samples % 10 == 0):
                self.event('observation', pid=scope[0], process=scope[1], scene=scope[2],
                           ready=ready, data=memory_snapshot(game, scope) if ready else None,
                           errors=game.native_error_events())
                previous = mark
            samples += 1
            self.cancel.wait(.5)
        return Counter(observation_samples=samples)
