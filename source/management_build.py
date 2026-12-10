"""Per-building prices, in-progress construction and friendly worker speeds."""
from dataclasses import dataclass
import math

from advisor_reader import number, pointer
from building_demolition import scope as building_scope
from game_native_contracts import PLAYER_COMPLETING_PAYABLE_OFFSET, PLAYER_PAY_STATE_OFFSET
from management_live import OwnedScalars, call_checked, campaign_runtime, site_receipt
from management_staff import roster
from workshop_runtime import WorkshopUnavailable, WorkshopWriteUnconfirmed


SPEED_CHOICES = (1., 1.5, 2., 3.)
MIN_PRICE, MAX_PRICE = 1, 16  # Payable.MIN_COIN_PRICE and MAX_COIN_PRICE on 2.5.1.


@dataclass(frozen=True)
class Price:
    identity: tuple
    currency: int
    original: int
    value: int


class BuildingTuning:
    def __init__(self, game):
        self.game = game
        self.prices = {}
        self.rates = {}
        self.worker_speed = 1.
        self.scope = None
        self.workers = OwnedScalars(game)
        self.message = ''

    def describe_price(self, runtime, payable):
        if not payable:
            return None
        game = self.game
        kind = runtime.class_name(payable)
        if kind != 'PayableUpgrade':
            return None
        identity = site_receipt(game, runtime, payable, kind, active=False)
        value = number(game, runtime, payable, 'price')
        currency = number(game, runtime, payable, '_currency')
        if value is None or not MIN_PRICE <= value <= MAX_PRICE or currency not in range(8):
            return None
        known = self.prices.get(identity)
        return Price(identity, currency, known.original if known else value, value)

    def describe(self, runtime, row):
        price = self.describe_price(runtime, row.payable)
        settings = dict(price=price, work=False, rate=1., speed=self.worker_speed)
        if row.construction and row.work and row.work[0] < row.work[1]:
            identity = site_receipt(self.game, runtime, row.construction, 'ConstructionBuildingComponent', active=False)
            settings.update(work=True, rate=self.rates.get(identity, 1.))
        return settings

    def quote(self, editor, target, same_type):
        runtime = campaign_runtime(self.game)
        stamp, rows = editor.snapshot()
        entry = next((row for row in rows if row.identity == target.identity), None)
        if entry is None:
            raise WorkshopUnavailable('所选建筑已经变化，请刷新。')
        settings = self.describe(runtime, entry)
        options = [entry]
        if same_type:
            options = [row for row in rows if (row.kind, row.prefab, row.level, row.next_name) ==
                       (entry.kind, entry.prefab, entry.level, entry.next_name)]
        priced, works = [], []
        currency = settings['price'].currency if settings['price'] else None
        for row in options:
            price = self.describe_price(runtime, row.payable)
            if price is not None and price.currency == currency:
                priced.append(price)
            if row.construction and row.work and row.work[0] < row.work[1]:
                works.append(site_receipt(self.game, runtime, row.construction,
                                          'ConstructionBuildingComponent', active=False))
        runtime.check_scene()
        return dict(stamp=stamp, name=entry.label, row=entry, settings=settings,
                    prices=tuple(priced), works=tuple(works), message=self.message)

    def payment_ready(self, runtime, payable):
        game = self.game
        if number(game, runtime, payable, '_interactingPlayer', '<Q') != 0:
            raise WorkshopUnavailable('建筑正在结算，完成或撤单后可改价。')
        kingdom = runtime.refresh_scene()[1]
        for offset in (0x80, 0x88):
            player = game.read_ptr(kingdom + offset)
            if not player or not game.read_byte(player + 0x220):
                continue
            if (game.read_mem(player + PLAYER_PAY_STATE_OFFSET, 4) != bytes(4) or
                    game.read_mem(player + PLAYER_COMPLETING_PAYABLE_OFFSET, 8) != bytes(8)):
                raise WorkshopUnavailable('君主正在投币，请等付款结算。')

    def write_price(self, runtime, row, desired):
        obj = row.identity[0]
        if self.describe_price(runtime, obj) != row:
            raise WorkshopUnavailable('建筑的报价已经变化。')
        self.payment_ready(runtime, obj)
        call_checked(runtime, obj, 'UpdateCurrency', 0x1D7BD60, row.currency, desired)
        if (number(self.game, runtime, obj, 'price') != desired or
                number(self.game, runtime, obj, '_currency') != row.currency):
            raise WorkshopWriteUnconfirmed('建筑报价已提交，请重新读取。')

    def apply(self, editor, quote, same_type, price, rate, speed):
        runtime = campaign_runtime(self.game)
        game = self.game
        if price is not None and (type(price) is not int or not 0 <= price <= MAX_PRICE):
            raise WorkshopUnavailable('请输入 1–16 的新价格，或选择恢复原价。')
        if rate is not None and rate not in SPEED_CHOICES or speed is not None and speed not in SPEED_CHOICES:
            raise WorkshopUnavailable('请选择有效的速度倍率。')
        stamp = quote['stamp']
        if building_scope(game) != stamp:
            raise WorkshopUnavailable('岛屿已经切换，请重新选择建筑。')
        fresh = self.quote(editor, quote['row'], same_type)
        if (fresh['stamp'] != stamp or fresh['prices'] != quote['prices'] or fresh['works'] != quote['works']):
            raise WorkshopUnavailable('建筑、价格或施工状态已变化，请重新读取。')
        if price is not None and not fresh['prices'] or rate is not None and not fresh['works']:
            raise WorkshopUnavailable('该建筑当前没有可改价的升级或在建项目。')
        if price is not None:
            for row in fresh['prices']:
                self.payment_ready(runtime, row.identity[0])
            changed = []
            try:
                for row in fresh['prices']:
                    desired = price or row.original
                    if desired == row.value:
                        continue
                    tracked = Price(row.identity, row.currency, row.original, desired)
                    try:
                        self.write_price(runtime, row, desired)
                    except WorkshopWriteUnconfirmed:
                        self.prices[row.identity] = tracked
                        raise
                    self.prices[row.identity] = tracked
                    changed.append(row)
                    if desired == row.original:
                        self.prices.pop(row.identity, None)
            except WorkshopUnavailable as error:
                for row in reversed(changed):
                    current = self.describe_price(runtime, row.identity[0])
                    if current:
                        self.write_price(runtime, current, row.value)
                        if row.value == row.original:
                            self.prices.pop(row.identity, None)
                        else:
                            self.prices[row.identity] = row
                raise error
        if rate is not None:
            for obj in fresh['works']:
                if rate == 1.:
                    self.rates.pop(obj, None)
                else:
                    self.rates[obj] = rate
        if speed is not None:
            self.worker_speed = speed
        self.scope = stamp
        self.step()
        return self.message or '建筑参数已读回。'

    def step(self):
        if not (self.rates or self.worker_speed != 1 or self.workers.records):
            return
        game = self.game
        if self.scope != building_scope(game):
            self.close()
            return
        runtime = campaign_runtime(game)
        kingdom = runtime.refresh_scene()[1]
        enabled = bool(self.rates) and not game.core.Core_GetCheat(7) and not runtime.switch_state('BUILD_ALL_AUTO')
        targets = {}
        for identity, rate in tuple(self.rates.items()):
            obj, native, _ = identity
            points = number(game, runtime, obj, '_currentBuildPoints', '<f')
            maximum = number(game, runtime, obj, '_buildPoints')
            if (game.read_ptr(obj+0x10) != native or points is not None and maximum and points >= maximum):
                self.rates.pop(identity)
            elif enabled and points is not None and math.isfinite(points) and maximum:
                targets[obj] = rate
        keep = set()
        for worker in roster(game, runtime, kingdom, '_workers'):
            if runtime.class_name(worker) != 'Worker' or not game.read_ptr(worker + 0x10):
                continue
            job = pointer(game, runtime, worker, '_currentWork')
            if job and runtime.class_name(job) == 'WorkableBuilding':
                rate = targets.get(pointer(game, runtime, job, '_constructionBuilding'))
                if rate is not None:
                    field = 'workSpeedMultiplier'
                    keep.add((worker, field))
                    # GetWorkTime multiplies the duration by this field.
                    self.apply_factor(runtime, worker, field, 1. / rate)
            if self.worker_speed != 1:
                field = 'runSpeed'
                keep.add((worker, field))
                globally = game.npc_speed_multiplier
                self.apply_factor(runtime, worker, field, self.worker_speed / globally)
        self.workers.restore(keep)
        if self.rates and not enabled:
            self.message = '极速或原生自动建造正在生效，施工速度已暂停。'
        else:
            self.message = '施工倍率已设置，工匠跑速 %.2f×。' % self.worker_speed

    def apply_factor(self, runtime, worker, field, rate):
        original = self.workers.original(runtime, worker, field, '<f')
        if not math.isfinite(original) or not 0 < original <= 100:
            raise WorkshopUnavailable('工匠原版速度尚未确认。')
        self.workers.change(runtime, worker, field, '<f', original * rate)

    def close(self):
        self.rates.clear()
        self.worker_speed = 1.
        self.workers.restore()
        if self.prices:
            runtime = self.game._get_workshop_runtime()
            for identity, row in tuple(self.prices.items()):
                if native_matches(self.game, identity):
                    if number(self.game, runtime, identity[0], 'price') == row.value and row.value != row.original:
                        try:
                            live = self.describe_price(runtime, identity[0])
                        except WorkshopUnavailable:
                            live = None
                        if live is None or live.identity != identity:
                            raise WorkshopUnavailable('建筑报价恢复待确认。')
                        self.write_price(runtime, live, row.original)
                self.prices.pop(identity)
        self.scope = None


def native_matches(game, identity):
    obj, native, owner = identity
    current = game.read_mem(obj + 0x10, 8)
    if current is None or len(current) != 8:
        raise WorkshopUnavailable('建筑对象恢复待确认。')
    return int.from_bytes(current, 'little') == native and game.read_ptr(native + 0x20) == owner
