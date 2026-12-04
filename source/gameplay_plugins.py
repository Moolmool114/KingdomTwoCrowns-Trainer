"""Validated local gameplay recipes and ownership of the mounted speed effect."""

from dataclasses import dataclass
import math
import struct


ADAPTER = 'gameplay_rules.v1'
CONTRACT = {
    'scope': 'An active single-player map of a verified Windows game build.',
    'evaluation': 'First matching rule wins. All conditions in when must match. Empty when means always.',
    'observations': {
        'game.hour': {'range': '[0, 24)', 'operators': ['at_least', 'below', 'interval'],
                      'interval': '[start, end), both from 0 to 24, may wrap midnight'},
        'game.day': {'range': '[0, 99999]', 'operators': ['at_least', 'below']},
    },
    'effects': {'mount.speed': {'factor': [0.5, 3.0], 'target': 'current monarch mount, walk and run',
                                'restore': 'Original speed on exit, on an unmet condition, or on disable.'}},
    'max_rules': 6,
    'max_conditions_per_rule': 3,
    'config_example': {'rules': [{'when': [{'fact': 'game.hour', 'op': 'interval', 'value': [7, 19]},
                                          {'fact': 'game.day', 'op': 'at_least', 'value': 4}],
                                'effect': {'target': 'mount.speed', 'factor': 1.25}}]},
}


def _in_range(value, minimum, maximum, *, integer=False):
    return (type(value) is int or not integer and type(value) is float) and minimum <= value <= maximum


def _condition(value):
    if not isinstance(value, dict) or value.keys() != {'fact', 'op', 'value'}:
        return False
    fact, op, number = value['fact'], value['op'], value['value']
    if fact == 'game.day':
        return op in ('at_least', 'below') and _in_range(number, 0, 99999, integer=True)
    if fact != 'game.hour':
        return False
    if op == 'interval':
        return (isinstance(number, list) and len(number) == 2
                and all(_in_range(point, 0, 24) for point in number) and number[0] != number[1])
    return op in ('at_least', 'below') and _in_range(number, 0, 24)


def prepare(config):
    rules = config.get('rules') if isinstance(config, dict) and config.keys() == {'rules'} else None
    if not isinstance(rules, list) or not 1 <= len(rules) <= CONTRACT['max_rules']:
        raise ValueError('玩法插件需要 1 至 6 条规则。')
    for rule in rules:
        if not isinstance(rule, dict) or rule.keys() != {'when', 'effect'}:
            raise ValueError('每条玩法规则需要填写条件和效果。')
        when, effect = rule['when'], rule['effect']
        if not isinstance(when, list) or len(when) > 3 or not all(_condition(part) for part in when):
            raise ValueError('玩法条件可使用游戏时间和天数。请检查条件的格式和数值。')
        if (not isinstance(effect, dict) or effect.keys() != {'target', 'factor'}
                or effect['target'] != 'mount.speed' or not _in_range(effect['factor'], .5, 3)):
            raise ValueError('目前可改变君主坐骑移速，倍数范围为 0.5 至 3。')
    return config


def _matches(condition, facts):
    actual = facts[condition['fact']]
    op, value = condition['op'], condition['value']
    if op == 'at_least':
        return actual >= value
    if op == 'below':
        return actual < value
    start, end = value
    return start <= actual < end if start < end else actual >= start or actual < end


def choose_factor(config, facts):
    return next((row['effect']['factor'] for row in config['rules']
                 if all(_matches(part, facts) for part in row['when'])), 1.0)


def preview_only(_config, _parameters, _facts):
    raise ValueError('开启后，玩法规则会在符合条件的游戏地图中自动运行。')


def sample_context(game, ready):
    if not ready or not (getattr(game, 'fingerprint_report', None) or {}).get('compatibility', {}).get('verified'):
        return None
    scene = game.scene_identity()
    if not scene:
        return None
    managers, _, _, player = scene[:4]
    runtime = game._get_workshop_runtime()
    coop_offset = runtime.fields(managers).get('COOP_ENABLED')
    statics = game.read_ptr(game.read_ptr(managers) + 0xB8)
    if (not statics or type(coop_offset) is not int or not 0 <= coop_offset < 256
            or game.read_mem(statics + coop_offset, 1) != b'\0' or game.read_mem(player + 0x220, 1) != b'\1'):
        return None
    director = game.read_ptr(managers + 0x30)
    if not director or runtime.class_name(director) != 'Director':
        return None
    clock = game.read_mem(director + 0xA8, 20)
    if not clock or len(clock) != 20:
        return None
    day, hour = struct.unpack_from('<i', clock)[0], struct.unpack_from('<f', clock, 16)[0]
    if not 0 <= day < 100000 or not math.isfinite(hour) or not 0 <= hour <= 24:
        return None
    mount = sample_mount(game, scene)
    if mount is None or game.scene_identity() != scene:
        return None
    return (game.pid, game._process_generation, scene, mount[:2]), {'game.hour': hour % 24, 'game.day': day}, mount[2]


def sample_mount(game, scene):
    mount = game.read_ptr(scene[3] + 0x1B8)
    native = game.read_ptr(mount + 0x10) if mount else 0
    speed = game.read_mem(mount + 0x170, 8) if native else None
    if not speed or len(speed) != 8:
        return None
    speeds = struct.unpack('<2f', speed)
    if not all(math.isfinite(value) and 0 < value <= 60 for value in speeds):
        return None
    return mount, native, speeds


def _speed_matches(observed, expected, factor=1.0):
    return all(abs(have - base * factor) <= .055 for have, base in zip(observed, expected))


@dataclass(frozen=True)
class MountLease:
    owner: str
    scope: tuple
    base: tuple
    factor: float


class GameplayPlugins:
    """Run on the existing game worker. The UI only reads the last status."""

    def __init__(self, host):
        self.host = host
        self.lease = None
        self.due = 0.0
        self.manual_revision = None
        self.manual_scope = None
        self.state = None

    def wanted(self, now):
        return (self.host.gameplay or self.lease is not None) and now >= self.due

    def manual_speed_changed(self, scope=None):
        self.lease = None
        self.manual_revision = self.host.gameplay_revision
        self.manual_scope = scope
        self.state = '已使用软件里的手动倍速。'

    def clear(self):
        self.lease = None
        self.due = 0.0
        self.manual_revision = self.manual_scope = None
        self.state = None

    def _restore(self, game):
        lease = self.lease
        if lease is None:
            return True
        if (game.pid, game._process_generation) != lease.scope[:2]:
            self.clear()
            return True
        self.state = '正在恢复原来的坐骑速度。'
        if not game._clear_plugin_mount_factor():
            return False
        self.lease = None
        self.state = '已恢复原来的坐骑速度。'
        return True

    def step(self, game, ready, now):
        self.due = now + .25
        active = self.host.gameplay
        if not active:
            self._restore(game)
            return
        owner, config = active
        context = sample_context(game, ready)
        if self.lease and (not context or self.lease.scope != context[0] or self.lease.owner != owner):
            if not self._restore(game):
                return
            context = sample_context(game, ready)
        if context is None:
            self.state = '等待已验证的单人地图。'
            return
        scope, facts, speed = context
        if (game.monarch_speed_multiplier != 1.0 or
                (self.manual_revision == self.host.gameplay_revision and self.manual_scope == scope[2])):
            self.state = '已使用软件里的手动倍速。'
            return
        factor = choose_factor(config, facts)
        if not self.lease and factor == 1.0:
            self.state = '等待符合插件条件。'
            return
        if factor == 1.0:
            self._restore(game)
            return
        if self.lease and factor == self.lease.factor and _speed_matches(speed, self.lease.base, factor):
            return
        lease = self.lease or MountLease(owner, scope, speed, 1.0)
        if active is not self.host.gameplay:
            return
        self.lease = MountLease(owner, scope, lease.base, factor)
        if not game._apply_plugin_mount_factor(scope[2], scope[3], factor):
            self._restore(game)
            self.state = '本次未能确认坐骑速度。'
            return
        mount = sample_mount(game, scope[2])
        if (not mount or mount[:2] != scope[3] or game.scene_identity() != scope[2]
                or not _speed_matches(mount[2], lease.base, factor)):
            self._restore(game)
            return
        self.state = '玩法插件正在生效。'

    def before_detach(self, game):
        # Core_Detach independently retries restoration before losing the handle.
        self._restore(game)
