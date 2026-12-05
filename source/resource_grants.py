"""Explicit one-shot grants through the game's normal wallet accounting."""
import ctypes as C
import time
from workshop_runtime import WorkshopUnavailable
from runtime_diagnostics import record_diagnostic_event,record_resource_result

RECEIPT_PHASES={1:'owner_or_scene_before_add',2:'balance_unreadable_before_add',3:'currency_integer_limit',
                4:'game_wallet_capacity',5:'crownwatch_purse_budget',6:'owner_or_scene_changed_after_add',
                7:'balance_unreadable_after_add',8:'add_currency_exception',9:'balance_delta_mismatch',
                10:'sync_call_exception',11:'owner_or_scene_changed_after_sync',12:'sync_call_completed'}


def prepare_resource_modes(game):
    """Run only under the same lock as the following one-shot wallet grant."""
    if game.core.Core_GetCheat(25) and not game.set_cheat(25,False):
        raise WorkshopUnavailable('国库互通尚未关闭，本次未领取')
    if game.core.Core_GetCheat(26):
        game.close_wallet_capacity()

def grant_resource(game, runtime, currency, amount, *, _building_refund=False, prepare=False):
    started=time.perf_counter()
    trace=dict(action='building_refund' if _building_refund else 'grant',
               currency=currency if type(currency) is int and currency in (0,1) else None,
               amount=amount if type(amount) is int and 1<=amount<=256 else None,
               phase='preparing_money_modes',result='unconfirmed')
    generation=getattr(game,'_process_generation',0);scene=getattr(game,'_scene_generation',0)
    try:
        if prepare:
            trace['money_modes_before']={'infinite_purse':bool(game.core.Core_GetCheat(26)),
                                         'treasury_link':bool(game.core.Core_GetCheat(25))}
            prepare_resource_modes(game)
        return _grant_resource(game,runtime,currency,amount,_building_refund,trace)
    finally:
        trace['work_ms']=round((time.perf_counter()-started)*1000,1)
        record_diagnostic_event(game,'resource_attempt',trace,generation,scene)


def _grant_resource(game,runtime,currency,amount,building_refund,trace):
    trace['phase']='validating_request'
    if not ((currency == 0 and type(amount) is int and 1 <= amount <= 256) if building_refund else (currency, amount) in ((0, 5), (1, 1))):
        raise WorkshopUnavailable('资源数量不受支持')
    trace['phase']='map_not_ready'
    if not game.is_gameplay_ready():
        raise WorkshopUnavailable('请先进入可操控的地图')
    infinite=bool(game.core.Core_GetCheat(26));treasury=bool(game.core.Core_GetCheat(25))
    trace.update(phase='money_modes',money_modes_at_request={'infinite_purse':infinite,'treasury_link':treasury})
    if infinite or treasury:
        raise WorkshopUnavailable('请先关闭容量无限和国库互通，再领取资源')
    trace['phase']='local_player_lookup'
    runtime.refresh_scene()
    scope = game.scene_identity()
    managers = game.get_managers_inst()
    kingdom = game.read_ptr(managers + 0x58)
    candidates = [game.read_ptr(kingdom + offset) for offset in (0x80, 0x88)]
    player = next((p for p in candidates if p and game.read_ptr(p + 0x10) and game.read_byte(p + 0x220)), 0)
    if not player:
        raise WorkshopUnavailable('未找到本机可操控的君主')
    trace.update(player=candidates.index(player)+1,phase='wallet_lookup')
    wallet = game.read_ptr(player + 0xF0)
    if not wallet or not game.read_ptr(wallet + 0x10):
        raise WorkshopUnavailable('当前钱袋尚未准备好')
    before = game.wallet_currency(wallet, currency)
    trace.update(phase='balance_precheck',balance_precheck=before)
    if before is None or before > 2147483647 - amount:
        raise WorkshopUnavailable('钱袋余额无法确认或已到上限，本次未领取')
    # Resolve both interfaces before the irreversible grant. Only one native
    # AddCurrency call; no retries, raw dictionary writes, or global refill flag.
    trace['phase']='wallet_method_lookup'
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
    trace['phase']='native_entry_lookup'
    extended = None if building_refund else getattr(game.core,'Core_GrantResourceWithEvidence',None)
    receipt = (C.c_int64 * 8)(0,-1,-1,0,0,-1,-1,-1) if extended else (C.c_int64 * 4)(0,-1,-1,0)
    grant = extended or getattr(game.core,'Core_RefundBuildingCoins' if building_refund else 'Core_GrantResource',None)
    if grant is None:
        raise WorkshopUnavailable('资源领取核心尚未更新')
    grant.argtypes = [C.POINTER(C.c_uint64), C.POINTER(C.c_int64)]
    grant.restype = C.c_int
    # One atomic main-thread transaction owns AddCurrency and its receipt.
    # A timeout may still be executing: never retry this irreversible operation.
    runtime.check_scene()
    trace['phase']='main_thread_bridge'
    status = grant(payload, receipt)
    trace['bridge_status']=status
    if status != 1:
        runtime.record_failure('resource_grant', status)
        raise WorkshopUnavailable('领取结果待确认（%s）' % status)
    effect, before, after, sync_code = receipt[:4]
    trace.update(phase='native_receipt',receipt_status=effect,
                 balance_before=before if before>=0 else None,balance_after=after if after>=0 else None,
                 balance_delta=after-before if before>=0 and after>=0 else None,
                 sync_call='completed' if sync_code==1 else 'unconfirmed' if effect==1 else 'not_reached',
                 remote_acknowledged=None)
    if extended:
        phase,total,capacity,standard=receipt[4:]
        trace.update(native_phase=RECEIPT_PHASES.get(phase),
                     wallet_before={'total_items':total if total>=0 else None,'game_capacity':capacity if capacity>=0 else None,
                                    'coins_and_gems':standard if standard>=0 else None,'crownwatch_budget':35})
    sync = 'sent' if sync_code == 1 else 'deferred'
    same = game.scene_identity() == scope and game.read_ptr(player + 0xF0) == wallet
    trace['scene_and_wallet_still_current']=same
    game.audit_wallet('resource_grant_after', force=True)
    result = dict(currency=currency, amount=amount, before=before if before >= 0 else None,
                after=after if after >= 0 else None,
                player=game.read_int(player + 0x2A4) + 1 if same else None, sync=sync)

    record_resource_result(game,result)
    if effect != 1:
        if effect==-4 and trace.get('native_phase')=='crownwatch_purse_budget':
            raise WorkshopUnavailable('金币和宝石合计将超过 35 个，本次未领取')
        reason = {-3: '地图或钱袋已变化，本次未领取',
                  -4: '钱袋容量不足，本次未领取',
                  -5: '领取后余额待确认'}.get(effect,
                  '领取结果待确认')
        raise WorkshopUnavailable(reason)
    trace['result']='local_balance_confirmed'
    return result
