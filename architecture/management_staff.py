"""Reversible camp capacity, paid replenishment and scene-bound squad orders."""
from dataclasses import dataclass
import math
import time

from advisor_reader import job_collection, number, pointer
from advanced_rules import components_on_go
from capacity_restore import wallet_scope
from entity_hud import attached_components
from management_live import OwnedScalars, call_checked, campaign_runtime, site_receipt
from map_site_catalog import native_site
from workshop_runtime import WorkshopUnavailable, WorkshopWriteUnconfirmed
from workshop_undo import charge_state, knight_squad


def roster(game, runtime, kingdom, field):
    value = pointer(game, runtime, kingdom, field)
    rows = job_collection(game, runtime, value, 4096) if value else None
    if rows is None:
        raise WorkshopUnavailable('岛上的人员清单尚未稳定。')
    return rows


@dataclass(frozen=True)
class RecruitOrder:
    scope: tuple
    home: tuple
    player: int
    price: int
    goal: int


class Staffing:
    def __init__(self, game, commerce):
        self.game, self.commerce = game, commerce
        self.capacity = OwnedScalars(game)
        self.knight_limits = OwnedScalars(game)
        self.order = None
        self.pending = None
        self.arrival = None
        self.message = ''
        self.marches = {}

    def peasants(self, runtime):
        game = self.game
        scope = runtime.refresh_scene()
        home = native_site(game, scope[3])
        if not home:
            raise WorkshopUnavailable('君主所在岛屿尚未准备好。')
        residents, idle = set(), set()
        for actor in roster(game, runtime, scope[1], '_characters'):
            native = game.read_ptr(actor + 0x10)
            owner = game.read_ptr(native + 0x20) if native else 0
            if not owner:
                continue
            active = game.read_mem(owner + 0x47, 1)
            if active == b'\0':
                continue
            if active != b'\1':
                raise WorkshopUnavailable('岛上的平民人数正在变化。')
            peasant = attached_components(game, runtime, actor).get('Peasant')
            if not peasant:
                continue
            if number(game, runtime, peasant, '_character', '<Q') != actor:
                raise WorkshopUnavailable('平民归属尚未确认。')
            identity = native_site(game, peasant)
            target = number(game, runtime, peasant, '_target', '<Q')
            if not identity or identity[1] != home[1] or target is None:
                raise WorkshopUnavailable('空闲人数尚未确认。')
            key = peasant, game.read_ptr(peasant + 0x10)
            residents.add(key)
            if not target:
                idle.add(key)
        runtime.check_scene()
        return residents, len(idle)

    def population(self, player):
        runtime = campaign_runtime(self.game)
        data = self.commerce.inspect(player)
        _, idle = self.peasants(runtime)
        rows = []
        for row in data['camps']:
            obj, kind = row['key'], row['kind']
            identity = site_receipt(self.game, runtime, obj, kind)
            rows.append(dict(row, identity=identity,
                             original=self.capacity.original(runtime, obj, 'maxBeggars', '<i')
                             if kind == 'BeggarCamp' else row['maximum']))
        return dict(scope=wallet_scope(self.game), idle=idle, coins=data['coins'], rows=tuple(rows),
                    message=self.message, auto=self.order is not None, owed=int(self.arrival is not None or self.pending is not None))

    def limit_camp(self, scope, identity, limit):
        if type(limit) is not int or not 0 <= limit <= 10:
            raise WorkshopUnavailable('流民营容量请输入 1–10。')
        runtime = campaign_runtime(self.game)
        camp = identity[0]
        if (wallet_scope(self.game) != scope or
                site_receipt(self.game, runtime, camp, 'BeggarCamp') != identity or
                camp not in self.commerce._objects(runtime)):
            raise WorkshopUnavailable('流民营已变化，请重新选择。')
        original = self.capacity.original(runtime, camp, 'maxBeggars', '<i')
        self.capacity.change(runtime, camp, 'maxBeggars', '<i', limit or original)
        maximum = number(self.game, runtime, camp, 'maxBeggars')
        return '本营地上限已设为 %d 人。' % maximum

    def start(self, scope, identity, player, price, goal):
        if type(goal) is not int or not 1 <= goal <= 20:
            raise WorkshopUnavailable('空闲平民目标请输入 1–20。')
        if type(price) is not int or price < 1 or self.game.core.Core_GetCheat(2):
            raise WorkshopUnavailable('可扣款的原版招募价格尚未确认。')
        view = self.population(player)
        if view['scope'] != scope or not any(row['identity'] == identity and row['price'] == price
                                              and row['kind'] == 'CitizenHousePayable' for row in view['rows']):
            raise WorkshopUnavailable('居民屋或价格已变化，请重新读取。')
        if self.pending is not None or self.arrival is not None:
            raise WorkshopUnavailable('上一名已招募平民仍待核对，请先读取居民屋。')
        self.order = RecruitOrder(scope, identity, player, price, goal)
        self.message = '自动补员已开启。'
        return self.message

    def stop(self, message='自动补员已暂停。'):
        self.order = None
        self.message = message
        return self.message

    def step(self, now=None):
        order = self.order
        now = time.monotonic() if now is None else now
        if order is None and self.pending is None and self.arrival is None:
            return
        if not self.game.is_gameplay_ready():
            if order and wallet_scope(self.game) != order.scope:
                self.stop('岛屿已变化，自动补员已暂停。')
            return
        if self.pending is not None:
            token, scope, before = self.pending
            if wallet_scope(self.game) != scope:
                self.pending = None
                return self.stop('岛屿已变化，请核对上一笔招募结果。')
            if not self.commerce.pending or self.commerce.pending['token'] != token:
                self.pending = None
                return self.stop('上一笔招募已由交易面板处理，请核对人数与余额。')
            try:
                result = self.commerce.resolve_pending()
            except WorkshopUnavailable as error:
                self.pending = None
                return self.stop(str(error))
            if result is None:
                return
            self.pending = None
            self.arrival = scope, before, now
            self.message = receipt(result)
            return
        try:
            runtime = campaign_runtime(self.game)
            if self.arrival:
                scope, before, submitted = self.arrival
                if wallet_scope(self.game) != scope:
                    self.arrival = None
                    return self.stop('岛屿已变化，请核对上一笔招募结果。')
                residents, _ = self.peasants(runtime)
                if residents - before:
                    self.arrival = None
                elif now - submitted >= 30:
                    return self.stop('已招募的人尚未确认入城。')
                return
            if wallet_scope(self.game) != order.scope:
                return self.stop('岛屿已变化，自动补员已暂停。')
            if self.game.core.Core_GetCheat(2):
                return self.stop('免费消费已开启，自动补员已暂停。')
            if site_receipt(self.game, runtime, order.home[0], 'CitizenHousePayable') != order.home:
                return self.stop('居民屋已变化，自动补员已暂停。')
            if number(self.game, runtime, order.home[0], 'price') != order.price:
                return self.stop('招募价格已变化，请重新读取。')
            available = number(self.game, runtime, order.home[0], '<_numberOfAvailableCitizens>k__BackingField')
            if available is None or available < 0:
                return self.stop('居民屋可招募人数尚未确认。')
            if available == 0:
                self.message = '等待居民屋下次补充。'
                return
            before, idle = self.peasants(runtime)
            if idle >= order.goal:
                return
            result = self.commerce.execute('house', order.home[0], order.player, order.price)
            if result['status'] == 0:
                self.pending = result['token'], order.scope, before
                self.message = '招募待确认。'
            else:
                self.arrival = order.scope, before, now
                self.message = receipt(result)
        except WorkshopUnavailable as error:
            self.stop(str(error))

    def idle_archers(self, runtime, kingdom):
        game = self.game
        for unit in roster(game, runtime, kingdom, '_archers'):
            site = native_site(game, unit)
            if not site or runtime.class_name(unit) != 'Archer':
                continue
            fields = ('_knight', '_guardSlot', '_currentFormation', '_shootingTarget', '_huntingTarget')
            depth = number(game, runtime, unit, '_guardDepth')
            if (all(number(game, runtime, unit, field, '<Q') == 0 for field in fields)
                    and depth is not None and depth < 0):
                yield unit

    def front(self, runtime, kingdom, side):
        game = self.game
        field = 'left' if side == -1 else 'right'
        walls = pointer(game, runtime, kingdom, 'intactWall')
        wall = pointer(game, runtime, walls, field)
        if runtime.class_name(wall) == 'GameObject':
            wall = components_on_go(game, runtime, wall).get('Wall', 0)
        if not wall or not native_site(game, wall) or runtime.class_name(wall) != 'Wall':
            return None
        x = game.get_transform_x(wall)
        if x is not None and math.isfinite(x):
            return site_receipt(game, runtime, wall, 'Wall'), x
        return None

    def squads(self):
        game = self.game
        runtime = campaign_runtime(game)
        kingdom = runtime.refresh_scene()[1]
        rows = []
        for knight in roster(game, runtime, kingdom, '_knights'):
            if runtime.class_name(knight) != 'Knight' or not native_site(game, knight):
                continue
            identity = site_receipt(game, runtime, knight, 'Knight')
            fsm, state = charge_state(game, runtime, knight)
            side = number(game, runtime, knight, '<side>k__BackingField')
            if side not in (-1, 1) or state is None:
                continue
            squad = knight_squad(game, runtime, knight)
            moving = self.marches.get(identity)
            front = self.front(runtime, kingdom, side) if moving else None
            arrival = False
            if moving and front and front[0] == moving and squad is not None:
                xs = [game.get_transform_x(obj) for obj in [knight, *(a for a, _ in squad)]]
                arrival = all(x is not None and abs(x-front[1]) <= 12 for x in xs)
            ready = (state == 0 and squad is not None and
                     number(game, runtime, fsm, '_executeQueuedState', '<B') == 0 and
                     number(game, runtime, knight, '<isCharging>k__BackingField', '<B') == 0 and
                     number(game, runtime, knight, 'summonedToBoat', '<B') == 0 and
                     number(game, runtime, knight, '_currentFormation', '<Q') == 0)
            rows.append(dict(identity=identity, side=side, x=game.get_transform_x(knight), state=state,
                             squad=squad, ready=ready, arrival=arrival, moving=bool(moving),
                             front_changed=bool(moving and (front is None or front[0] != moving))))
        live = {row['identity'] for row in rows}
        self.marches = {identity: target for identity, target in self.marches.items() if identity in live}
        runtime.check_scene()
        return dict(scope=wallet_scope(game), rows=tuple(rows), free=len(tuple(self.idle_archers(runtime, kingdom))),
                    fronts={side: self.front(runtime, kingdom, side) for side in (-1, 1)})

    def squad_order(self, scope, expected, count=None, side=None, target=None):
        game = self.game
        fresh = self.squads()
        identity = expected['identity']
        selected = next((row for row in fresh['rows'] if row['identity'] == identity), None)
        if (fresh['scope'] != scope or not selected or not selected['ready'] or
                any(selected[key] != expected[key] for key in ('side', 'squad'))):
            raise WorkshopUnavailable('小队已变化或正在执行任务，请先召回并刷新。')
        knight = identity[0]
        runtime = game._get_workshop_runtime()
        kingdom = runtime.refresh_scene()[1]
        squad = selected['squad']
        if side is not None:
            if side not in (-1, 1) or target is None or fresh['fronts'][side] != target:
                raise WorkshopUnavailable('目标前沿已变化，请重新选择。')
            if side == selected['side']:
                return '小队已分配到这道前沿。'
            fsm, _ = charge_state(game, runtime, knight)
            call_checked(runtime, knight, 'set_side', 0x1C301A0, side)
            self.marches[identity] = target[0]
            call_checked(runtime, fsm, 'GoToState', 0x1FEBA30, 1)
            if number(game, runtime, knight, '<side>k__BackingField') != side:
                raise WorkshopWriteUnconfirmed('调防方向待核对。')
            _, state = charge_state(game, runtime, knight)
            if state not in (0, 1, 2):
                raise WorkshopWriteUnconfirmed('小队出发状态待核对。')
            return '已出发，抵达后刷新队伍可看回执。'
        if type(count) is not int or not 0 <= count <= 10:
            raise WorkshopUnavailable('随队弓手数量请输入 0–10。')
        delta = count - len(squad)
        available = tuple(self.idle_archers(runtime, kingdom))
        if delta > len(available):
            raise WorkshopUnavailable('可用弓手不足，请减少人数。')
        self.knight_limits.change(runtime, knight, '_maxArchers', '<i', count)
        if delta > 0:
            for archer in available[:delta]:
                if archer not in self.idle_archers(runtime, kingdom):
                    raise WorkshopWriteUnconfirmed('部分小队调整待核对，可用弓手发生变化。')
                call_checked(runtime, archer, 'SetKnight', 0x19B6960, knight)
        elif delta < 0:
            for archer, native in squad[delta:]:
                if game.read_ptr(archer + 0x10) != native or pointer(game, runtime, archer, '_knight') != knight:
                    raise WorkshopWriteUnconfirmed('部分小队调整待核对，弓手归属发生变化。')
                call_checked(runtime, archer, 'RemoveFromKnight', 0x19B4BE0, False)
        fresh_squad = knight_squad(game, runtime, knight)
        if fresh_squad is None or len(fresh_squad) != count:
            raise WorkshopWriteUnconfirmed('弓手编成已提交，请刷新核对实际人数。')
        return '已确认 %d 名随队弓手。' % count

    def close(self):
        self.order = self.pending = self.arrival = None
        self.capacity.restore()
        self.knight_limits.restore()
        self.marches.clear()


def receipt(result):
    before, after = result['before'], result['after']
    if before < 0 or after < 0 or after > before:
        return '招募已提交，扣款仍待核对。'
    return '已招募 1 名，实际扣款 %d 枚。' % (before - after)
