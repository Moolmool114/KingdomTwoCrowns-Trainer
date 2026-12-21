"""Settings scoped to the current rider and their instantiated abilities."""
from dataclasses import dataclass
import math

from advisor_reader import number, pointer
from advanced_rules import AdvancedRules
from capacity_restore import wallet_scope
from management_live import OwnedScalars, call_checked, campaign_runtime, site_receipt
from workshop_runtime import WorkshopUnavailable
from map_site_catalog import native_site


MOUNT_DURATION = {'SpeedBoostSteedAbility': 'abilityActiveTime',
                  'KelpieSteedAbility': 'transformationDuration'}
POWER_DURATION = {'LokiStaff': '_transformationDuration', 'MedusaShield': '_petrifyDuration'}
NAMES = {
    'ArtemisBow': '阿耳忒弥斯之弓', 'HeimdalItem': '海姆达尔号角', 'HelsHead': '海拉权能',
    'HephaestusHammer': '赫菲斯托斯之锤', 'HermesStaff': '赫尔墨斯之杖', 'LokiStaff': '洛基法杖',
    'MedusaShield': '美杜莎盾牌', 'StaffOfRa': '拉神权杖', 'ThorItem': '雷神之锤',
    'SpeedBoostSteedAbility': '坐骑加速', 'KelpieSteedAbility': '水妖变身',
    'PushAttackSteedAbility': '击退', 'SummonGhostSteedAbility': '召唤卫队',
    'ChargeAttackSteedAbility': '冲锋', 'WolfAttackSteedAbility': '狼扑击',
    'ChargeFireSteedAbility': '喷火', 'ChargeFlySteedAbility': '蓄力飞行',
    'BuffUnitsSteedAbility': '强化友军', 'JumpAttackSteedAbility': '跳跃攻击',
}


@dataclass(frozen=True)
class Ability:
    identity: tuple
    name: str
    group: str
    cooldown: float | None
    duration: float | None
    current_deadline: float | None
    duration_field: str | None
    original_cooldown: float | None = None
    original_duration: float | None = None


@dataclass
class Feeding:
    scope: tuple
    player: int
    rider: int
    mount: tuple
    duration: float
    starting_timer: float
    started: float
    refreshed_at: float | None = None


class MountSettings:
    def __init__(self, game, commerce):
        self.game, self.commerce = game, commerce
        self.tuning = OwnedScalars(game)
        self.fed = None
        self.preferences = {}
        self.message = ''

    def cooldown_override(self, group):
        if group == 'mount':
            return bool(self.game.core.Core_GetCheat(20))
        rules = getattr(self.game, '_advanced_rules', None)
        return bool(rules and rules.enabled.get('ruler_no_cooldown'))

    def rider(self, runtime, player):
        actor = self.commerce._player(runtime, player)
        steed = pointer(self.game, runtime, actor, '_steed')
        if not steed or number(self.game, runtime, steed, 'wellFedDuration', '<f') is None:
            raise WorkshopUnavailable('君主的坐骑尚未读到。')
        return actor, steed, site_receipt(self.game, runtime, steed, runtime.class_name(steed))

    def time(self, runtime):
        return runtime.get_float(0x2E37C70)

    def ability_rows(self, runtime, actor, steed):
        game = self.game
        ability_array = pointer(game, runtime, steed, 'steedAbilities')
        source = []
        if ability_array:
            source += [(obj, 'mount') for obj in runtime.array(ability_array) if obj]
        rules = getattr(game, '_advanced_rules', None) or AdvancedRules(game)
        source.extend((power, 'power') for power in rules._children(actor, 'ItemOfPower')
                      if power and native_site(game, power))
        rows = []
        for obj, group in source:
            fields = runtime.fields(obj)
            if group == 'mount':
                if (pointer(game, runtime, obj, '_rider') != actor or
                        pointer(game, runtime, obj, '_steed') != steed):
                    continue
                cooldown_field = '_cooldown'
            else:
                owner_field = '_player' if '_player' in fields else '<player>k__BackingField'
                if pointer(game, runtime, obj, owner_field) != actor:
                    continue
                cooldown_field = '_itemCooldown'
            kind = runtime.class_name(obj)
            identity = site_receipt(game, runtime, obj, kind)
            effect = (MOUNT_DURATION if group == 'mount' else POWER_DURATION).get(kind)
            cd = self.preference(runtime, obj, cooldown_field)
            duration = self.preference(runtime, obj, effect) if effect and effect in fields else None
            rows.append(Ability(identity, NAMES.get(kind, '坐骑技能' if group == 'mount' else '已装备神器'),
                                group, cd, duration, read_duration(game, runtime, obj, '_nextActivationTime'),
                                effect, self.original(runtime, obj, cooldown_field, cd),
                                self.original(runtime, obj, effect, duration)))
        return tuple(rows)

    def preference(self, runtime, obj, field):
        selected = self.preferences.get((obj, field))
        return selected[1] if selected else read_duration(self.game, runtime, obj, field)

    def original(self, runtime, obj, field, value):
        if value is None:
            return None
        selected = self.preferences.get((obj, field))
        return selected[5] if selected else self.tuning.original(runtime, obj, field, '<f')

    def inspect(self, player):
        runtime = campaign_runtime(self.game)
        actor, steed, mount = self.rider(runtime, player)
        remaining = read_duration(self.game, runtime, steed, '<WellFedTimer>k__BackingField')
        duration = read_duration(self.game, runtime, steed, 'wellFedDuration')
        return dict(scope=wallet_scope(self.game), rider=actor, mount=mount, remaining=remaining,
                    duration=duration, abilities=self.ability_rows(runtime, actor, steed), now=self.time(runtime),
                    can_feed=number(self.game, runtime, steed, 'canEat', '<B') == 1 and bool(duration),
                    active=bool(self.fed and self.fed.mount == mount), timers={
                        group: self.cooldown_override(group) for group in ('mount', 'power')},
                    message=self.message)

    def set_feeding(self, player, quote, enabled):
        fresh = self.inspect(player)
        if any(fresh[key] != quote[key] for key in ('scope', 'rider', 'mount', 'duration')):
            raise WorkshopUnavailable('君主或坐骑已变化，请重新读取。')
        if not enabled:
            if self.fed and self.fed.mount == fresh['mount']:
                self.restore_food()
            return '所选坐骑使用原版饱食计时。'
        if not fresh['can_feed'] or fresh['remaining'] is None:
            raise WorkshopUnavailable('当前坐骑没有已核对的饱食时长。')
        if self.fed and self.fed.mount == fresh['mount']:
            return '所选坐骑已开启保持饱食。'
        if self.fed:
            self.restore_food()
        self.fed = Feeding(fresh['scope'], player, fresh['rider'], fresh['mount'],
                           fresh['duration'], fresh['remaining'], fresh['now'])
        self.step()
        return '已应用饱食效果。'

    def set_ability(self, player, quote, identity, cooldown, duration, *, reset=False):
        fresh = self.inspect(player)
        if (fresh['scope'], fresh['rider'], fresh['mount']) != (quote['scope'], quote['rider'], quote['mount']):
            raise WorkshopUnavailable('坐骑或神器已变化，请重新读取。')
        entry = next((row for row in fresh['abilities'] if row.identity == identity), None)
        if entry is None:
            raise WorkshopUnavailable('所选技能已经卸下，请重新读取。')
        if any(value is not None and (not math.isfinite(value) or not .1 <= value <= 600.)
               for value in (cooldown, duration)):
            raise WorkshopUnavailable('请输入 0.1–600 秒，或将参数留空。')
        if cooldown is not None and entry.cooldown is None or duration is not None and entry.duration is None:
            raise WorkshopUnavailable('当前技能缺少已核对的参数。')
        runtime = self.game._get_workshop_runtime()
        obj = identity[0]
        field = '_cooldown' if entry.group == 'mount' else '_itemCooldown'
        if reset:
            keys = {(obj, field), (obj, entry.duration_field)}
            self.tuning.restore(self.tuning.records.keys() - keys)
            for key in keys:
                self.preferences.pop(key, None)
            self.message = '已恢复所选技能的原版参数。'
            return self.message
        if cooldown is not None:
            key = obj, field
            if not self.cooldown_override(entry.group):
                self.tuning.change(runtime, obj, field, '<f', cooldown)
            self.preferences[key] = (identity, cooldown, fresh['scope'], entry.group, player,
                                     entry.original_cooldown)
        if duration is not None:
            self.tuning.change(runtime, obj, entry.duration_field, '<f', duration)
            self.preferences[obj, entry.duration_field] = (identity, duration, fresh['scope'], None, player,
                                                        entry.original_duration)
        self.message = ('参数已保存，当前由免冷却优先控制。' if cooldown is not None
                        and self.cooldown_override(entry.group) else '参数已读回，下次施放生效。')
        return self.message

    def restore_food(self):
        fed = self.fed
        if not fed:
            return
        game = self.game
        if game.read_ptr(fed.mount[0] + 0x10) == fed.mount[1] and fed.refreshed_at is not None:
            runtime = game._get_workshop_runtime()
            runtime.refresh_scene()
            now = self.time(runtime)
            current = read_duration(game, runtime, fed.mount[0], '<WellFedTimer>k__BackingField')
            if current is None:
                raise WorkshopUnavailable('饱食的原版计时恢复待确认。')
            expected = max(0., fed.duration - max(0., now - fed.refreshed_at))
            if now >= fed.refreshed_at and current <= expected + .4:
                remaining = max(0., fed.starting_timer - max(0., now - fed.started))
                call_checked(runtime, fed.mount[0], 'set_WellFedTimer', 0x2027730, remaining)
        self.fed = None

    def step(self):
        if self.fed is None and not self.preferences:
            return
        game = self.game
        if not game.is_gameplay_ready():
            return
        runtime = game._get_workshop_runtime()
        runtime.refresh_scene()
        token = wallet_scope(game)
        fed = self.fed
        if fed:
            actor, steed, identity = self.rider(runtime, fed.player)
            if token != fed.scope or (actor, identity) != (fed.rider, fed.mount):
                self.restore_food()
                self.message = '坐骑已更换，保持饱食已暂停。'
            else:
                timer = read_duration(game, runtime, steed, '<WellFedTimer>k__BackingField')
                if timer is None:
                    raise WorkshopUnavailable('饱食计时尚未读到。')
                if timer < fed.duration * .85:
                    fed.refreshed_at = self.time(runtime)
                    call_checked(runtime, steed, 'set_WellFedTimer', 0x2027730, fed.duration)
                    if (read_duration(game, runtime, steed, '<WellFedTimer>k__BackingField') or 0.) < fed.duration * .85:
                        raise WorkshopUnavailable('饱食应用结果待核对。')
                    fed.refreshed_at = self.time(runtime)
        keep = set()
        owners = {}
        for key, (identity, value, scope, group, player, _) in tuple(self.preferences.items()):
            if scope != token or game.read_ptr(key[0] + 0x10) != identity[1]:
                self.preferences.pop(key)
                continue
            if player not in owners:
                try:
                    owners[player] = self.rider(runtime, player)[:2]
                except WorkshopUnavailable:
                    owners[player] = 0, 0
            actor, steed = owners[player]
            fields = runtime.fields(key[0])
            if '_steed' in fields and '_rider' in fields:
                current = bool(actor and pointer(game, runtime, key[0], '_rider') == actor and
                               pointer(game, runtime, key[0], '_steed') == steed)
            else:
                holder = '_player' if '_player' in fields else '<player>k__BackingField'
                current = bool(actor and pointer(game, runtime, key[0], holder) == actor
                               and native_site(game, key[0]))
            if not current:
                self.preferences.pop(key)
            else:
                keep.add(key)
                if group is not None and not self.cooldown_override(group):
                    self.tuning.change(runtime, *key, '<f', value)
        self.tuning.restore(keep)

    def close(self):
        self.restore_food()
        self.tuning.restore()
        self.preferences.clear()


def read_duration(game, runtime, obj, field):
    value = number(game, runtime, obj, field, '<f')
    return value if value is not None and math.isfinite(value) and 0 <= value <= 86400 else None
