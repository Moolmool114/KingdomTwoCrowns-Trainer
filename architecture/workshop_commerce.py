"""Read and apply deliberate wallet edits and quoted shop purchases."""
from dataclasses import dataclass
import struct

from crownwatch_ui.workshop_widgets import generation
from game_compatibility import binding, layout_function
from game_native_contracts import PLAYER_COMPLETING_PAYABLE_OFFSET, PLAYER_PAY_STATE_OFFSET
from workshop_runtime import WorkshopUnavailable, WorkshopWriteUnconfirmed


WALLET_LABELS = {0:'金币', 1:'宝石', 3:'骷髅', 4:'影灵', 5:'商品', 6:'蜡烛', 7:'蛋'}


@dataclass(frozen=True)
class WalletQuote:
    scope: tuple
    generation: tuple
    player: int
    wallet: int
    native: int
    capacity: int
    amounts: tuple
    currencies: tuple = (0, 1)
    pending: bool = False
    standard_limit: int = 35


def wallet_target(quote, currency, operation, amount):
    if quote.pending:
        raise WorkshopUnavailable('上一笔余额修改待确认，请刷新钱袋核对结果。')
    if currency not in quote.currencies or type(amount) is not int or amount < 0:
        raise WorkshopUnavailable('请选择币种并填写非负整数。')
    before = quote.amounts[currency]
    if operation == 'set':
        target = amount
    elif operation == 'add':
        target = before + amount
    elif operation == 'remove':
        target = before - amount
    else:
        raise WorkshopUnavailable('请选择余额修改方式。')
    other = sum(quote.amounts) - before
    standard = sum(quote.amounts[:2]) + (target - before if currency < 2 else 0)
    if target < 0 or target > before and (target + other > quote.capacity or currency < 2 and standard > quote.standard_limit):
        raise WorkshopUnavailable('修改后超出当前钱袋可用范围。')
    return target


def wallet_currencies(runtime, wallet):
    game = runtime.game
    supported = [0, 1]
    offset = runtime.fields(wallet).get('_allowedCurrencies')
    mapping = game.read_ptr(wallet + offset) if offset is not None else 0
    if not mapping or runtime.class_name(mapping) != 'CurrencyMap`1':
        return tuple(supported)
    field = runtime.fields(mapping).get('_map')
    table = game.read_ptr(mapping + field) if field is not None else 0
    if not table or runtime.class_name(table) != 'Dictionary`2':
        return tuple(supported)
    count = game.read_int(table + 0x20)
    entries = game.read_ptr(table + 0x18)
    if not entries or not 0 < count <= 16:
        return tuple(supported)
    raw = game.read_mem(entries + 0x20, count * 16)
    if raw is not None and len(raw) == count * 16:
        supported.extend(key for hash_code, _, key, flag in struct.iter_unpack('<iiiB3x', raw)
                         if hash_code >= 0 and key in WALLET_LABELS and key >= 3 and flag == 1)
    return tuple(sorted(set(supported)))


def wallet_edit_pending(service):
    edit = getattr(service, '_wallet_edit', None)
    if edit is None:
        return False
    quote, currency, target = edit
    game = service.game
    scene = game.scene_identity()
    if (generation(game)[:2] != quote.generation[:2] or (scene and scene != quote.scope)):
        service._wallet_edit = None
        return False
    if not scene:
        return True
    wallet = game.read_ptr(quote.player + 0xF0)
    native = game.read_ptr(wallet + 0x10) if wallet else 0
    if not native:
        return True
    if wallet != quote.wallet or native != quote.native:
        service._wallet_edit = None
        return False
    actual = game.wallet_currency(wallet, currency)
    if actual is not None and (target is None or actual == target):
        service._wallet_edit = None
        return False
    return True


def inspect_wallet(service, number):
    game = service.game
    with game._workshop_lock:
        runtime = service._runtime()
        if binding(game).native_layout != 3:
            raise WorkshopUnavailable('当前构建尚未验证钱袋余额编辑。')
        player = service._player(runtime, number)
        scope = game.scene_identity()
        wallet = game.read_ptr(player + 0xF0)
        native = game.read_ptr(wallet + 0x10) if wallet else 0
        if not native or runtime.class_name(wallet) != 'Wallet':
            raise WorkshopUnavailable('君主的钱袋尚未准备好。')
        offset = runtime.fields(wallet).get('TotalCapacity')
        capacity = game.read_int(wallet + offset) if offset is not None else None
        amounts = tuple(game.wallet_currency(wallet, currency) for currency in range(8))
        currencies = wallet_currencies(runtime, wallet)
        if capacity is None or capacity <= 0 or None in amounts:
            raise WorkshopUnavailable('尚未读到钱袋容量或余额。')
        runtime.check_scene()
        if game.read_ptr(player + 0xF0) != wallet or game.read_ptr(wallet + 0x10) != native:
            raise WorkshopUnavailable('君主的钱袋已变化，请重新读取。')
        mode = getattr(getattr(game, '_island_management', None), 'wallet', None)
        plan = getattr(getattr(mode, 'physical', None), 'plan', ())
        standard_limit = next((profile.count for row, profile in plan
                               if (row.wallet, row.native, profile.count) == (wallet, native, capacity)), 35)
        return WalletQuote(scope, generation(game), player, wallet, native, capacity, amounts,
                           currencies, wallet_edit_pending(service), standard_limit)


def check_wallet_payment(runtime, game, quote):
    infinite_info = runtime.method_info(quote.wallet, 'get_InfiniteMoney', 0)
    if runtime.ptr(infinite_info) != layout_function(game, runtime.base, 0x211BB70):
        raise WorkshopUnavailable('原版无限金币状态入口未验证。')
    infinite = runtime.managed_info(0, infinite_info)
    if not infinite or runtime.read(infinite + 0x10, 1) != b'\0':
        raise WorkshopUnavailable('需要确认原版无限金币已关闭。')
    if (game.read_mem(quote.player + PLAYER_PAY_STATE_OFFSET, 4) != bytes(4) or
            game.read_mem(quote.player + PLAYER_COMPLETING_PAYABLE_OFFSET, 8) != bytes(8)):
        raise WorkshopUnavailable('君主正在投币或有付款待结算，请稍后再试。')


def apply_wallet(service, number, quote, currency, operation, amount):
    game = service.game
    with game._workshop_lock, service.lock:
        modes = getattr(getattr(game, '_island_management', None), 'wallet', None)
        if (service.pending or getattr(modes, 'pending', None)
                or any(game.core.Core_GetCheat(flag) for flag in (2, 25, 26))):
            raise WorkshopUnavailable('请先结束待确认交易，并关闭免费消费、国库互通和钱袋扩容。')
        fresh = inspect_wallet(service, number)
        if quote != fresh:
            raise WorkshopUnavailable('君主、钱袋或余额已变化，请重新读取。')
        target = wallet_target(fresh, currency, operation, amount)
        before = fresh.amounts[currency]
        if target == before:
            return before, target
        runtime = service._runtime()
        if not service._has_world_auth(runtime):
            raise WorkshopUnavailable('当前没有本岛的写入权限。')
        action = 'AddCurrency' if target > before else 'RemoveCurrency'
        mutate = runtime.method_info(fresh.wallet, action, 2)
        sync = runtime.method_info(fresh.player, 'SendWalletCurrencyCount', 1)
        check_wallet_payment(runtime, game, fresh)
        if fresh != inspect_wallet(service, number) or any(game.core.Core_GetCheat(flag) for flag in (2, 25, 26)):
            raise WorkshopUnavailable('余额发生变化，请重新读取。')
        try:
            runtime.managed_info(fresh.wallet, mutate, currency, abs(target - before))
        except WorkshopWriteUnconfirmed:
            service._wallet_edit = fresh, currency, target
            raise
        runtime.check_scene()
        if game.read_ptr(fresh.player + 0xF0) != fresh.wallet or game.read_ptr(fresh.wallet + 0x10) != fresh.native:
            raise WorkshopUnavailable('已提交修改，钱袋已变化，请核对结果。')
        actual = game.wallet_currency(fresh.wallet, currency)
        if actual is None:
            # The call returned. A fresh read can resolve the result at any balance.
            service._wallet_edit = fresh, currency, None
            raise WorkshopWriteUnconfirmed('余额修改已提交，暂未读到结果。请刷新钱袋。')
        if actual != target:
            raise WorkshopUnavailable(f'游戏余额为 {actual}，预期 {target}。刷新后可重新修改。')
        try:
            runtime.managed_info(fresh.player, sync, currency)
        except WorkshopUnavailable as error:
            raise WorkshopUnavailable(f'余额已确认 {before} → {actual}，同步状态待核对。') from error
        return before, actual


def shop_step(service, number, snapshot, shop, purchased, expected_coins):
    game = service.game
    if generation(game) != snapshot['generation']:
        raise WorkshopUnavailable('岛屿或功能状态已变化，请重新读取。')
    if type(expected_coins) is not int or expected_coins < 0:
        raise WorkshopUnavailable('金币余额尚未确认，请重新读取。')
    quote = dict(scope=snapshot['scope'], player=snapshot['player'], native=shop['native'],
                 stock=shop['stock'] + purchased, maximum=shop['maximum'], coins=expected_coins,
                 free=snapshot['free'])
    return service.execute(shop['role'], shop['key'], number, shop['price'], quote=quote)
