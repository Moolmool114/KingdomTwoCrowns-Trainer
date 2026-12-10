"""Scene-bound cancellation of pending work, unclaimed stock and knight orders."""
from dataclasses import dataclass
import math
import time

from advisor_reader import job_collection, number, pointer, workers_for_work
from building_demolition import scope
from game_compatibility import binding, invoke_game, layout_function
from map_site_catalog import native_site
from rule_runtime import RuleBindings
from shop_catalog import item_picked_up, shop_items
from workshop_dlc import value
from workshop_play import local_campaign
from workshop_runtime import WorkshopUnavailable, WorkshopWriteUnconfirmed


@dataclass(frozen=True)
class PaidOrder:
    player: int
    native: int
    number: int
    amount: int


@dataclass(frozen=True)
class UndoTarget:
    kind: str
    action: str
    label: str
    obj: int
    native: int
    related: int
    x: float
    refund: PaidOrder | None = None
    related_native: int = 0
    side: int = 0
    squad: tuple = ()

    @property
    def identity(self):
        return self.kind, self.obj, self.native, self.related, self.related_native


def rack(runtime, game, store):
    rack_items = pointer(game, runtime, store, '_items')
    raw = shop_items(game, runtime, rack_items,
                     lambda r, items: job_collection(game, r, items, 128)) if rack_items else None
    if raw is None:
        return None
    goods = []
    for obj in dict.fromkeys(raw):
        native = game.read_ptr(obj + 0x10)
        if not native:
            continue
        picked = item_picked_up(game, runtime, obj)
        if picked is None:
            return None
        if not picked:
            goods.append((obj, native))
    return tuple(goods) if pointer(game, runtime, store, '_items') == rack_items else None


def purchase_state(runtime, game, shop):
    obj, kind = shop['key'], shop['kind']
    if kind == 'PayableShield':
        return number(game, runtime, obj, '_status')
    if kind == 'PayableWorkshopBarrel':
        barrels = pointer(game, runtime, obj, '_activeBarrels')
        active = job_collection(game, runtime, barrels, 64) if barrels else None
        return frozenset(active) if active is not None else None
    if kind == 'PayableForge':
        active = invoke_game(runtime, 0x2E1DC30, RuleBindings(game).managed_type('DroppableArmor'))
        if not active:
            return None
        result = []
        for item in runtime.array(active):
            if runtime.class_name(item) == 'DroppableArmor' and game.read_ptr(item + 0x10):
                x = game.get_transform_x(item)
                if x is not None and abs(x-shop['x']) < 12:
                    result.append(item)
        return frozenset(result)
    return rack(runtime, game, obj)


def remember_purchase(service, result, initial):
    game = service.game
    token = scope(game)
    if result['status'] != 1 or token[-1] != result['scope'] or result['before'] < 0:
        return
    target = result['target']
    price = 0 if result['free'] else target['price']
    if result['before'] - result['after'] != price:
        return
    runtime = service._runtime()
    if game.read_ptr(target['key'] + 0x10) != target['native']:
        return False
    confirmed = purchase_state(runtime, game, target)
    if target['kind'] == 'PayableShield':
        return initial == 0 and confirmed == 1
    if target['kind'] in ('PayableForge', 'PayableWorkshopBarrel'):
        return confirmed is not None and len(confirmed - initial) == 1
    if confirmed is None:
        return False
    inserted = set(confirmed) - set(initial)
    if len(inserted) != 1:
        return
    if getattr(service, '_undo_scope', None) != token:
        service._undo_scope = token
        service._undo_receipts = {}
    receipts = service._undo_receipts
    if len(receipts) >= 128:
        receipts.pop(next(iter(receipts)))
    (obj, native), = inserted
    receipts[target['key'], target['native'], obj, native] = PaidOrder(
        result['payer'], result['payer_native'], result['player'], price)
    return True


def tree_ready(game, runtime, tree):
    actors = pointer(game, runtime, tree, '_currentActors')
    workers = job_collection(game, runtime, actors, 16) if actors else None
    return (runtime.class_name(tree) == 'WorkableTree'
            and number(game, runtime, tree, '_marked', '<B') == 1
            and number(game, runtime, tree, '_chopped', '<B') == 0
            and workers is not None and len(workers) == 0)


def charge_state(game, runtime, knight):
    fsm = pointer(game, runtime, knight, '_fsm')
    if runtime.class_name(fsm) != 'StateMachine':
        return fsm, None
    return fsm, number(game, runtime, fsm, '<Current>k__BackingField')


def knight_squad(game, runtime, knight):
    registry = pointer(game, runtime, knight, '_archers')
    archers = job_collection(game, runtime, registry, 32) if registry else None
    if archers is None:
        return None
    members = []
    for archer in archers:
        native = game.read_ptr(archer + 0x10)
        if (not native or runtime.class_name(archer) != 'Archer' or
                pointer(game, runtime, archer, '_knight') != knight):
            return None
        members.append((archer, native))
    return tuple(sorted(members))


def snapshot(service):
    game = service.game
    with game._workshop_lock:
        runtime = service._runtime()
        if binding(game).native_layout != 3:
            raise WorkshopUnavailable('当前构建尚未验证撤单和召回。')
        local_campaign(runtime)
        token = scope(game)
        if not token[-1]:
            raise WorkshopUnavailable('请进入可操控的本地岛屿。')
        _, kingdom, _, player, *_ = token[-1]
        identity = native_site(game, player)
        if not identity:
            raise WorkshopUnavailable('请进入可操控的本地岛屿。')
        scene = identity[1]
        receipts = (service._undo_receipts if getattr(service, '_undo_scope', None) == token else {})
        rows = []

        def add(kind, action, label, obj, related, **details):
            x = game.get_transform_x(obj)
            native = game.read_ptr(obj + 0x10)
            if native and x is not None and math.isfinite(x) and service._identity(obj, scene):
                rows.append(UndoTarget(kind, action, label, obj, native, related, x, **details))

        trees = pointer(game, runtime, kingdom, '_payableTrees')
        payables = (*service._objects(runtime), *(job_collection(game, runtime, trees, 4096) or ()))
        for payable in dict.fromkeys(payables):
            if not service._identity(payable, scene):
                continue
            related_native = game.read_ptr(payable + 0x10)
            kind = runtime.class_name(payable)
            if kind == 'PayableTree':
                tree = pointer(game, runtime, payable, '_workable')
                if tree and tree_ready(game, runtime, tree):
                    add('tree', '撤回伐木标记', '已标记树木', tree, payable, related_native=related_native)
            elif kind in ('PayableShop', 'PayableSidedShop'):
                for item, native in rack(runtime, game, payable) or ():
                    add('rack', '撤回未领取装备', '货架装备', item, payable, related_native=related_native,
                        refund=receipts.get((payable, related_native, item, native)))
        for knight in job_collection(game, runtime, pointer(game, runtime, kingdom, '_knights'), 256) or ():
            if runtime.class_name(knight) != 'Knight':
                continue
            fsm, state = charge_state(game, runtime, knight)
            if state == 3 and number(game, runtime, knight, '<isCharging>k__BackingField', '<B') == 1:
                squad = knight_squad(game, runtime, knight)
                side = number(game, runtime, knight, '<side>k__BackingField')
                if squad is not None and side in (-1, 1):
                    add('knight', '召回骑士小队', '出征骑士', knight, fsm, side=side, squad=squad)
        runtime.check_scene()
        return token, tuple(sorted(rows, key=lambda row: (row.kind, row.x)))


def exact(runtime, obj, method, count, rva):
    info = runtime.method_info(obj, method, count)
    if runtime.ptr(info) != layout_function(runtime.game, runtime.base, rva):
        raise WorkshopUnavailable('游戏入口已变化，请核对构建。')
    return info


def work_is_registered(runtime, kingdom, work):
    game = runtime.game
    tracker = pointer(game, runtime, kingdom, 'workTracker')
    # CheckWork in 2.5.1 reads this same HashSet. Read membership by pointer so
    # an already-destroyed Workable is never passed back to a managed method.
    jobs = pointer(game, runtime, tracker, '_totalJobs') if tracker else 0
    active = job_collection(game, runtime, jobs, 8192) if jobs else None
    if active is None:
        raise WorkshopUnavailable('工匠任务登记状态尚未读回。')
    return work in active


def unmark_tree(runtime, game, kingdom, target):
    tree = target.obj
    if not tree_ready(game, runtime, tree):
        raise WorkshopUnavailable('工匠已开始这份伐木任务。')
    marked = runtime.field(tree, '_marked')
    remove = exact(runtime, kingdom, 'RemoveWork', 1, 0x1BD2A30)
    marks = []
    array = pointer(game, runtime, tree, 'chopMarks')
    if array:
        for sprite in runtime.array(array):
            if runtime.class_name(sprite) != 'SpriteRenderer' or not runtime.ptr(sprite + 0x10):
                raise WorkshopUnavailable('伐木标记对象尚未就绪。')
            go = runtime.managed(sprite, 'get_gameObject')
            if not go:
                raise WorkshopUnavailable('伐木标记对象尚未就绪。')
            marks.append((go, runtime.method_info(go, 'SetActive', 1)))
    if (not work_is_registered(runtime, kingdom, tree) or not tree_ready(game, runtime, tree) or
            workers_for_work(game, runtime, kingdom, tree) != ()):
        raise WorkshopUnavailable('伐木任务已变化，请重新读取。')
    runtime.check_scene()
    if (game.read_ptr(tree + 0x10) != target.native or
            game.read_ptr(target.related + 0x10) != target.related_native or
            pointer(game, runtime, target.related, '_workable') != tree):
        raise WorkshopUnavailable('所选树木已变化，请重新读取。')
    if not game.write_byte(marked, 0):
        raise WorkshopUnavailable('撤回伐木标记失败。')
    try:
        runtime.managed_info(kingdom, remove, tree)
        for go, disable in marks:
            runtime.managed_info(go, disable, False)
        if (value(runtime, tree, 'IsMarked', fmt='<?') or work_is_registered(runtime, kingdom, tree) or
                workers_for_work(game, runtime, kingdom, tree) != () or
                any(value(runtime, go, 'get_activeSelf', fmt='<?') for go, _ in marks)):
            raise WorkshopUnavailable('伐木标记或工匠任务仍在。')
    except WorkshopUnavailable as error:
        raise WorkshopWriteUnconfirmed(f'伐木撤回待确认。{error}') from error


def recall(runtime, game, target):
    knight, fsm = target.obj, target.related
    switch = exact(runtime, fsm, 'GoToState', 1, 0x1FEBA30)
    clear_charge = exact(runtime, knight, 'set_isCharging', 1, 0x1C300F0)
    retreat = exact(runtime, knight, 'SetRetreating', 1, 0x1C2BED0)
    if (charge_state(game, runtime, knight) != (fsm, 3) or
            number(game, runtime, fsm, '_executeQueuedState', '<B') != 0 or
            knight_squad(game, runtime, knight) != target.squad):
        raise WorkshopUnavailable('骑士小队已经离开出征状态。')
    runtime.managed_info(fsm, switch, 1)
    try:
        # GoToState queues the transition. Current changes on a later game update.
        for _ in range(24):
            runtime.check_scene()
            if game.read_ptr(knight + 0x10) != target.native:
                raise WorkshopUnavailable('骑士对象已变化。')
            if charge_state(game, runtime, knight) == (fsm, 1):
                break
            time.sleep(.02)
        else:
            raise WorkshopUnavailable('骑士回防状态尚未读回。')
        runtime.managed_info(knight, clear_charge, False)
        runtime.managed_info(knight, retreat, True)
        if (number(game, runtime, knight, '<isRetreating>k__BackingField', '<B') != 1 or
                number(game, runtime, knight, '<isCharging>k__BackingField', '<B') != 0 or
                knight_squad(game, runtime, knight) != target.squad or
                any(number(game, runtime, pointer(game, runtime, archer, '_mover'), 'facingMode')
                    not in (-1, 1) for archer, _ in target.squad)):
            raise WorkshopUnavailable('骑士或随队弓手的回防状态尚未读回。')
    except WorkshopUnavailable as error:
        raise WorkshopWriteUnconfirmed(f'已发出召回，结果待确认。{error}') from error


def withdraw_item(runtime, game, target):
    item, store = target.obj, target.related
    reset_slot = exact(runtime, store, 'NotifyDroppableCollected', 1, 0x1D9D140)
    bindings = RuleBindings(game)
    remove = bindings.method_info(bindings.klass('Pool'), 'DespawnOrDestroyImmediate', 1,
                                  parameters=('UnityEngine.GameObject',), owner=('', 'Pool'), returns=('code', 1))
    go = runtime.managed(item, 'get_gameObject')
    if (not go or runtime.ptr(remove) != layout_function(runtime.game, runtime.base, 0x1E56580) or
            game.read_ptr(store + 0x10) != target.related_native or
            (item, target.native) not in (rack(runtime, game, store) or ())):
        raise WorkshopUnavailable('装备已被领取或货架状态已变化。')
    go_native = runtime.ptr(go + 0x10)
    if not go_native or not value(runtime, go, 'get_activeInHierarchy', fmt='<?'):
        raise WorkshopUnavailable('货架装备已失效。')
    if (item, target.native) not in (rack(runtime, game, store) or ()) or not unclaimed(game, runtime, item, store):
        raise WorkshopUnavailable('装备已被领取。')
    runtime.managed_info(store, reset_slot, item)
    try:
        if (runtime.ptr(go + 0x10) != go_native or game.read_ptr(item + 0x10) != target.native or
                not unclaimed(game, runtime, item, store, after_callback=True)):
            raise WorkshopUnavailable('装备已被认领。')
        runtime.managed_info(0, remove, go)
        goods = rack(runtime, game, store)
        if (goods is None or (item, target.native) in goods or
                (runtime.ptr(go + 0x10) == go_native and value(runtime, go, 'get_activeInHierarchy', fmt='<?'))):
            raise WorkshopUnavailable('装备仍在货架或场景里。')
    except WorkshopUnavailable as error:
        raise WorkshopWriteUnconfirmed(f'装备撤回结果待确认。{error}') from error


def unclaimed(game, runtime, item, store, *, after_callback=False):
    parents = (0, store) if after_callback else (store,)
    return (item_picked_up(game, runtime, item) is False and
            number(game, runtime, item, 'parentShopRef', '<Q') in parents and
            all(number(game, runtime, item, name, '<Q') == 0
                for name in ('friendlyClaimer', 'enemyClaimer', '_thiefRef')))


def apply(service, target, expected):
    from workshop_commerce import apply_wallet, check_wallet_payment, inspect_wallet, wallet_target
    game = service.game
    with game._workshop_lock, service.lock:
        if service.pending or scope(game) != expected:
            raise WorkshopUnavailable('岛屿已变化或仍有交易待确认。')
        token, rows = snapshot(service)
        identity = target.identity
        fresh = next((row for row in rows if row.identity == identity), None)
        if (token != expected or fresh is None or (fresh.refund, fresh.side, fresh.squad) !=
                (target.refund, target.side, target.squad)):
            raise WorkshopUnavailable('所选对象已变化，请重新读取。')
        runtime = service._runtime()
        if not service._has_world_auth(runtime):
            raise WorkshopUnavailable('当前没有本岛的写入权限。')
        paid = target.refund
        if paid and paid.amount:
            if any(game.core.Core_GetCheat(flag) for flag in (2,25,26)):
                raise WorkshopUnavailable('请先关闭会影响退款的钱袋功能。')
            quote = inspect_wallet(service, paid.number)
            if quote.player != paid.player or game.read_ptr(quote.player + 0x10) != paid.native:
                raise WorkshopUnavailable('原付款君主已变化，请重新读取。')
            wallet_target(quote, 0, 'add', paid.amount)
            check_wallet_payment(runtime, game, quote)
        attempts = getattr(service, '_undo_attempts', None)
        if not attempts or attempts[0] != token:
            attempts = service._undo_attempts = (token, set())
        if identity in attempts[1]:
            raise WorkshopUnavailable('该对象已有撤回请求待核对。')
        attempts[1].add(identity)
        try:
            if target.kind == 'tree':
                unmark_tree(runtime, game, token[-1][1], fresh)
            elif target.kind == 'knight':
                recall(runtime, game, fresh)
            else:
                withdraw_item(runtime, game, fresh)
        except WorkshopWriteUnconfirmed:
            raise
        except WorkshopUnavailable:
            attempts[1].discard(identity)
            raise
        attempts[1].discard(identity)
        if target.kind == 'rack':
            receipts = getattr(service, '_undo_receipts', {})
            receipts.pop((target.related, target.related_native, target.obj, target.native), None)
            if paid and paid.amount:
                try:
                    apply_wallet(service, paid.number, quote, 0, 'add', paid.amount)
                except WorkshopUnavailable as error:
                    raise WorkshopWriteUnconfirmed(f'已确认装备撤回。退款需核对。{error}') from error
                return f'已确认装备撤回，退回 {paid.amount} 金币。'
        if target.kind == 'knight':
            return f'已召回骑士和 {len(fresh.squad)} 名随队弓手。'
        return '已撤回。'
