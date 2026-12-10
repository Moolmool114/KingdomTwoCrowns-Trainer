"""Fix only Banker's payout ceiling query while owned wallet expansion is on.

No worker or scene-object cache. Native payout limits, bank withdrawals,
currency spawning and collection keep their original implementation.
"""
import logging
import struct
import threading
from rule_runtime import RuleBindings,OwnedPatch,create_gate,qwords
from banker_capacity_generated import BANKER_GATE
from game_compatibility import known_function, matches_contract
from rule_contracts import CONTRACTS, contracts_for
from workshop_runtime import WorkshopUnavailable
from diagnostic_incidents import record_native_failure

LOG=logging.getLogger('KingdomTrainer')
MARKERS=(0xA173B8469012CDEF,0xB284C9570123DEF0)

def capacity_failure_message(core):
    """Keep older native cores compatible; log the exact failed guard locally."""
    getter=getattr(core,'Core_GetLastError',None)
    raw=getter() if getter else b''
    detail=raw.decode('utf-8',errors='replace') if isinstance(raw,bytes) else str(raw or '')
    LOG.warning('[CAPACITY_GUARD] %s',detail or 'native_reason_unavailable')
    reasons={
        'wallet_metadata_unavailable':'当前钱包结构尚未验证；扩容未开启',
        'native_infinite_money_enabled':'游戏原生无限金钱仍开启，请先关闭再开启扩容',
        'capacity_bound_mismatch':'当前游戏的钱袋容量入口不匹配；扩容未开启',
        'resource_conflict':'冲突的金钱功能仍开启；扩容未开启',
        'auto_drop_enabled':'自动撒币仍开启，请先关闭再开启扩容',
        'unowned_expansion':'钱袋已被其他扩容功能修改；本次未覆盖',
        'wallet_not_ready':'钱袋尚未准备好，请等待地图载入完成',
        'entry_mismatch':'钱袋入口与原版不一致；扩容未开启，详情已写入日志',
        'allocation_failed':'未能分配扩容所需内存；扩容未开启',
        'patch_write_failed':'未能写入扩容入口；详情已写入日志',
        'restore_balance_exceeds_capacity':'余额超过原钱袋容量，暂时无法关闭扩容',
        'state_unavailable':'钱袋状态暂不可读',
        'restore_wallet_identity_changed':'地图或钱袋已更换，请重试',
        'restore_execution_unconfirmed':'钱袋切换仍待确认',
        'state_write_failed':'钱袋切换未完成',
        'restore_write_failed':'钱袋入口恢复未完成',
        'restore_code_unverified':'钱袋恢复入口不匹配',
    }
    if detail.startswith('Capacity: '):
        reason=detail[len('Capacity: '):].split(' ',1)[0]
        if reason in reasons:return reasons[reason]
    return '钱袋入口已被其他模组接管，或当前版本不受支持；扩容未开启'


def adopt_banker_gate(b):
    """Recover only our exact predicate left by an interrupted application."""
    b.valid();g=b.game;c=contracts_for(g)['banker_capacity']
    entry=b.method(b.klass('Banker'),'Payout',0)
    raw=g.read_mem(entry,c['entry_size'])
    if not matches_contract(g, raw, c['entry_sha256']):
        raise WorkshopUnavailable('财政官协程入口尚未验证')
    target=known_function(g, g.module_base, c['body_rva']);raw=g.read_mem(target,c['size'])
    if raw is None or len(raw)!=c['size']:raise WorkshopUnavailable('财政官协程尚未读取')
    callee=b.method(b.klass('Player'),'get_coins',0);at=target+c['site']
    getter=g.read_mem(callee,c['callee_size'])
    if not matches_contract(g, getter, c['callee_sha256']):
        raise WorkshopUnavailable('财政官余额查询入口尚未验证')
    original=b'\xE8'+struct.pack('<i',callee-at-5);actual=raw[c['site']:c['site']+5]
    if actual==original:return None
    normalized=raw[:c['site']]+original+raw[c['site']+5:]
    if actual[0]!=0xE8 or not matches_contract(g, normalized, c['sha256']):
        raise WorkshopUnavailable('财政官入口已被其他模组修改')
    region=at+5+struct.unpack_from('<i',actual,1)[0];ctx=region+0x1000
    if region<0x10000 or region&0xFFFF:raise WorkshopUnavailable('财政官兼容门来源尚未验证')
    expected=BANKER_GATE.replace(qwords(MARKERS[0]),qwords(ctx)).replace(qwords(MARKERS[1]),qwords(callee))
    live=g.read_mem(ctx,16)
    if g.read_mem(region,len(expected))!=expected or live is None or live[:8] not in (qwords(0),qwords(1)) or live[8:] not in (qwords(0),qwords(1)):
        raise WorkshopUnavailable('财政官兼容门归属尚未验证')
    patch=OwnedPatch(b,at,original,actual,ctx,True,(target,c['size'],c['sha256'],c['site']))
    patch.region=region;patch.enabled=live[:8]==qwords(1)
    return patch

class BankerCapacity:
    def __init__(self,game):
        self.game=game;self.patch=None;self.bindings=None;self.lock=threading.RLock()

    def notice(self,error):
        LOG.warning('[CAPACITY_BANKER] supplemental fix unavailable: %s',error)
        getattr(self.game,'compatibility_notice',lambda message:None)('财政官适配暂未验证，容量功能仍按原方式尝试开启。')

    def cleanup(self):
        try:self.close()
        except Exception as error:LOG.warning('[CAPACITY_BANKER] owned gate cleanup: %s',error)

    def native_request(self,enabled):
        result=bool(self.game.core.Core_SetCheat(26,int(enabled)))
        # Capture the native reason before cleanup or another action can replace it.
        if not result:record_native_failure(self.game,26,enabled)
        return result

    def prepare(self):
        scope=(self.game.pid,getattr(self.game,'_process_generation',0))
        if self.bindings is None or self.bindings.scope!=scope:
            self.bindings=RuleBindings(self.game);self.patch=None
        if self.patch is None:
            b=self.bindings
            for name,expected in (
                ('Player',{'hasLocalAuthority':0x220,'<wallet>k__BackingField':0xF0,'playerId':0x2A4}),
                ('Wallet',{'TotalCapacity':0x54,'_playerRef':0x78})):
                fields=b.class_fields(b.klass(name))
                if any(fields.get(key)!=offset for key,offset in expected.items()):
                    raise WorkshopUnavailable('财政官取款的钱袋结构尚未验证')
            self.patch=adopt_banker_gate(b) or create_gate(b,'banker_capacity',BANKER_GATE,MARKERS,qwords(0,0))
        return self.patch

    def set_enabled(self,enabled):
        with self.lock:
            core=self.game.core
            if enabled:
                try:
                    patch=self.prepare()
                    self.bindings.write(patch.context+8,qwords(0));patch.enable()
                except Exception as error:
                    # An optional compatibility fix must not block the original
                    # capacity feature. Leave unverified/foreign CALLs alone.
                    self.cleanup();self.notice(error)
                    return self.native_request(True)
                if not self.native_request(True):
                    self.cleanup();return False
                try:self.bindings.write(patch.context+8,qwords(1))
                except Exception as error:
                    self.cleanup();self.notice(error)
                    return True  # Core expansion succeeded; never truncate it.
                LOG.info('[CAPACITY_BANKER] enabled; native bank debit and payout budget retained')
                return True
            if not self.native_request(False):return False
            self.cleanup()
            return True

    def close(self):
        with self.lock:
            if not self.patch:return
            try:self.bindings.write(self.patch.context+8,qwords(0))
            finally:self.patch.disable()

