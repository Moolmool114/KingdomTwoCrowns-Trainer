"""Explicit one-shot grants through the game's normal wallet accounting."""
import ctypes as C
from workshop_runtime import WorkshopUnavailable
from runtime_diagnostics import record_resource_result


def prepare_resource_modes(game):
    """Run only under the same lock as the following one-shot wallet grant."""
    if game.core.Core_GetCheat(25) and not game.set_cheat(25,False):
        raise WorkshopUnavailable('国库互通尚未关闭，本次未领取')
    if game.core.Core_GetCheat(26):
        game.close_wallet_capacity()

def grant_resource(game, runtime, currency, amount, *, _building_refund=False):
    if not ((currency == 0 and type(amount) is int and 1 <= amount <= 256) if _building_refund else (currency, amount) in ((0, 5), (1, 1))):
        raise WorkshopUnavailable('资源数量不受支持')
    if not game.is_gameplay_ready():
        raise WorkshopUnavailable('请先进入可操控的地图')
    if game.core.Core_GetCheat(26) or game.core.Core_GetCheat(25):
        raise WorkshopUnavailable('请先关闭容量无限和国库互通，再领取资源')
    runtime.refresh_scene()
    scope = game.scene_identity()
    managers = game.get_managers_inst()
    kingdom = game.read_ptr(managers + 0x58)
    candidates = [game.read_ptr(kingdom + offset) for offset in (0x80, 0x88)]
    player = next((p for p in candidates if p and game.read_ptr(p + 0x10) and game.read_byte(p + 0x220)), 0)
    if not player:
        raise WorkshopUnavailable('未找到本机可操控的君主')
    wallet = game.read_ptr(player + 0xF0)
    if not wallet or not game.read_ptr(wallet + 0x10):
        raise WorkshopUnavailable('当前钱袋尚未准备好')
    before = game.wallet_currency(wallet, currency)
    if before is None or before > 2147483647 - amount:
        raise WorkshopUnavailable('钱袋余额无法确认或已到上限，本次未领取')
    # Resolve both interfaces before the irreversible grant. Only one native
    # AddCurrency call; no retries, raw dictionary writes, or global refill flag.
    add_info = runtime.method_info(wallet, 'AddCurrency', 2)
    send_info = runtime.method_info(player, 'SendWalletCurrencyCount', 1)
    runtime.check_scene()
    if game.read_ptr(player + 0xF0) != wallet:
        raise WorkshopUnavailable('钱袋已更换，请重新点击')
    game.audit_wallet('resource_grant_before', force=True)
    invoke_rva = runtime.exports().get('il2cpp_runtime_invoke')
    if not invoke_rva:
        raise WorkshopUnavailable('当前游戏版本缺少资源领取接口')
    payload = (C.c_uint64 * 10)(player, game.read_ptr(player + 0x10),
        wallet, game.read_ptr(wallet + 0x10), add_info, send_info,
        currency, amount, runtime.base + invoke_rva, kingdom)
    receipt = (C.c_int64 * 4)(0, -1, -1, 0)
    grant = getattr(game.core, 'Core_RefundBuildingCoins' if _building_refund else 'Core_GrantResource', None)
    if grant is None:
        raise WorkshopUnavailable('资源领取核心尚未更新')
    grant.argtypes = [C.POINTER(C.c_uint64), C.POINTER(C.c_int64)]
    grant.restype = C.c_int
    # One atomic main-thread transaction owns AddCurrency and its receipt.
    # A timeout may still be executing: never retry this irreversible operation.
    runtime.check_scene()
    status = grant(payload, receipt)
    if status != 1:
        runtime.record_failure('resource_grant', status)
        raise WorkshopUnavailable('领取结果待确认（%s）' % status)
    effect, before, after, sync_code = receipt
    sync = 'sent' if sync_code == 1 else 'deferred'
    same = game.scene_identity() == scope and game.read_ptr(player + 0xF0) == wallet
    game.audit_wallet('resource_grant_after', force=True)
    result = dict(currency=currency, amount=amount, before=before if before >= 0 else None,
                after=after if after >= 0 else None,
                player=game.read_int(player + 0x2A4) + 1 if same else None, sync=sync)

    record_resource_result(game,result)
    if effect != 1:
        reason = {-3: '地图或钱袋已变化，本次未领取',
                  -4: '钱袋容量不足，本次未领取',
                  -5: '领取后余额待确认'}.get(effect,
                  '领取结果待确认')
        raise WorkshopUnavailable(reason)
    return result
