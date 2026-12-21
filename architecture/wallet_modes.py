"""One coordinator for the three mutually exclusive purse modes."""
import ctypes as C
from dataclasses import dataclass, replace

from advisor_reader import number
from capacity_restore import wallet_scope, wallet_totals
from game_compatibility import binding
from map_site_catalog import native_site
from physical_purse import PhysicalPurse, PRESETS, bag_prefabs, live_purse, object_caption
from treasury_link import TreasuryLink
from workshop_commerce import check_wallet_payment, inspect_wallet
from workshop_runtime import WorkshopUnavailable, WorkshopWriteUnconfirmed


MODES = {'normal': '普通钱袋', 'finite': '实体钱袋有限扩容',
         'treasury': '国库互通', 'infinite': '钱袋容量无限'}
FEATURES = {'treasury_link': 'treasury', 'wallet_capacity': 'infinite'}
PURSE_NOT_READY = 'P%d 的实体钱袋尚未就绪，请回到游戏后重新读取。'


@dataclass(frozen=True)
class PlayerPurse:
    number: int
    owner: int
    wallet: int
    native: int
    bag: int
    name: str
    capacity: int
    original: int
    amounts: tuple


@dataclass(frozen=True)
class Switch:
    scope: tuple
    previous: str
    target: str
    preset: str | None
    players: tuple
    deposits: tuple
    bank: tuple | None


def overflow(players, limits):
    transfers = []
    for player, limit in zip(players, limits, strict=True):
        coins, *other = player.amounts
        keep = limit - sum(other)
        if keep < 0:
            raise WorkshopUnavailable('宝石或其他币种装不进目标钱袋，请先使用一部分。')
        if coins > keep:
            transfers.append((player.number, coins - keep, keep))
    return tuple(transfers)


def require_physical_purses(players):
    missing = next((player for player in players if not player.bag), None)
    if missing:
        raise WorkshopUnavailable(PURSE_NOT_READY % missing.number)


class WalletModes:
    def __init__(self, game, commerce, physical=None):
        self.game, self.commerce = game, commerce
        self.physical = PhysicalPurse(game) if physical is None else physical
        self.pending = None
        self.scope = None
        self.handoff = None

    def observed(self):
        game = self.game
        modes = [mode for mode, active in (('finite', self.physical.setting and self.handoff is None),
                 ('treasury', game.core.Core_GetCheat(25)), ('infinite', game.core.Core_GetCheat(26))) if active]
        if len(modes) > 1:
            raise WorkshopWriteUnconfirmed('检测到钱袋模式冲突，请先核对实际状态。')
        return modes[0] if modes else 'normal'

    def read(self, *, payment=False):
        game = self.game
        if binding(game).native_layout != 3 or not game.is_gameplay_ready():
            raise WorkshopUnavailable('进入已适配构建的可操控岛屿后再读取钱袋。')
        runtime = self.commerce._runtime()
        mode = self.observed()
        scope = wallet_scope(game)
        if not scope[-1]:
            raise WorkshopUnavailable('钱袋归属等待地图载入。')
        kingdom = scope[-1][1]
        players = []
        for index, offset in enumerate((0x80, 0x88), 1):
            player = game.read_ptr(kingdom + offset)
            if not player or not game.read_ptr(player + 0x10) or not game.read_byte(player + 0x220):
                continue
            if index == 2 and not native_site(game, player):
                continue
            value = inspect_wallet(self.commerce, index)
            if value.pending:
                raise WorkshopUnavailable('钱包交易待确认，请先核对余额。')
            if payment:
                check_wallet_payment(runtime, game, value)
            wallet = value.wallet
            if value.player != player or game.read_ptr(wallet + 0x78) != player:
                raise WorkshopUnavailable('钱袋归属已变化，请重新读取。')
            bag = live_purse(game, runtime, wallet)
            original = value.capacity
            if mode == 'infinite':
                entry = game.core.Core_GetWalletCapacityOriginal
                entry.argtypes = [C.c_uint64]
                entry.restype = C.c_int
                original = entry(wallet)
            elif mode == 'finite':
                original = self.physical.capacity.original(runtime, wallet, 'TotalCapacity', '<i')
            if not 0 < original <= 1000000:
                raise WorkshopUnavailable('原版容量尚未确认。')
            players.append(PlayerPurse(index, player, wallet, value.native, bag, object_caption(game, bag),
                                       value.capacity, original, value.amounts))
        if not players or scope != wallet_scope(game):
            raise WorkshopUnavailable('钱袋归属已变化，请重新读取。')
        runtime.check_scene()
        if mode == 'finite':
            require_physical_purses(players)
        return runtime, scope, mode, tuple(players)

    def inspect(self):
        runtime, scope, mode, players = self.read()
        profiles = {name: tuple(self.physical.profiles.get((player.name, name)) if player.bag else None
                                for player in players) for name in PRESETS}
        if mode != 'finite' and any(profile and profile.prefabs for rows in profiles.values() for profile in rows):
            try:
                names = tuple(object_caption(self.game, obj) for obj in bag_prefabs(self.game, runtime))
            except WorkshopUnavailable:
                names = ()
            profiles = {name: tuple(profile if profile and (not profile.prefabs or profile.prefabs == names) else None
                                    for profile in rows) for name, rows in profiles.items()}
        try:
            _, bank = self.bank(runtime)
        except WorkshopUnavailable:
            bank = None
        return dict(scope=scope, mode=mode, players=players, profiles=profiles, pending=self.pending is not None,
                    bank=bank[2] if bank else None, preset=self.physical.setting)

    def bank(self, runtime):
        link = getattr(self.game, '_treasury_link', None) or TreasuryLink(self.game)
        link.find_bank(runtime, preview=True)
        amount = number(self.game, runtime, link.bank, '_stashedCoins')
        if amount is None or amount < 0:
            raise WorkshopUnavailable('国库余额尚未核对。')
        return link, (link.bank, link.bank_native, amount)

    def preview(self, target, preset=None):
        if target not in MODES:
            raise WorkshopUnavailable('请选择有效的钱袋模式。')
        if self.pending or self.commerce.pending:
            raise WorkshopUnavailable('钱袋或采购结果待确认，请先核对。')
        runtime, scope, previous, players = self.read(payment=True)
        if 'finite' in (previous, target):
            require_physical_purses(players)
        else:
            # A display spawning or disappearing can't invalidate a balance-only quote.
            players = tuple(replace(player, bag=0, name='') for player in players)
        if self.game.core.Core_GetCheat(2) and target != 'normal':
            raise WorkshopUnavailable('请先关闭免费消费，再切换钱袋模式。')
        deposits = ()
        bank = None
        if target == 'treasury':
            _link, bank = self.bank(runtime)
        elif target == 'finite':
            from workshop_play import local_campaign
            local_campaign(runtime)
            profiles, _, _ = self.physical.prepare(runtime, players, preset)
            # The stock TotalCapacity can be 1000. Use the project's normal
            # physical purse budget when deciding whether this is an expansion.
            if any(p.count <= min(player.original, 35) for player, p in zip(players, profiles)):
                raise WorkshopUnavailable('该档位未达到当前钱袋的扩容要求。')
            deposits = overflow(players, tuple(p.count for p in profiles))
        elif target == 'infinite':
            self.game.prepare_wallet_capacity(check_only=True)
        if previous in ('finite', 'infinite') and target in ('normal', 'treasury'):
            limits = tuple(min(player.original, 35) for player in players)
            deposits = overflow(players, limits)
        if previous == 'treasury' and target == 'finite' and deposits:
            raise WorkshopUnavailable('国库互通仍在使用，请先核对钱袋实际容量与余额。')
        if deposits and bank is None:
            _link, bank = self.bank(runtime)
        if deposits and (any(player != 1 for player, _, _ in deposits) or
                         sum(count for _, count, _ in deposits) + bank[2] > 99999999):
            raise WorkshopUnavailable('国库无法完整接收这笔转存，请先消费超额金币。')
        return Switch(scope, previous, target, preset, players, deposits, bank)

    def apply(self, quote):
        if self.preview(quote.target, quote.preset) != quote:
            raise WorkshopUnavailable('模式、余额或国库变化，请重新查看切换。')
        game = self.game
        runtime = self.commerce._runtime()
        previous, target = quote.previous, quote.target
        previous_preset = self.physical.setting
        if previous == target and (target != 'finite' or quote.preset == self.physical.setting):
            return self.inspect(), '%s已生效。' % MODES[target]
        moved = 0
        players = quote.players
        try:
            if quote.deposits:
                link, bank = self.bank(runtime)
                if bank != quote.bank:
                    raise WorkshopUnavailable('国库已经变化，请重新查看切换。')
                amounts = {number_: (amount, keep) for number_, amount, keep in quote.deposits}
                after = []
                for player in players:
                    row = amounts.get(player.number)
                    if row is None:
                        after.append(player)
                        continue
                    amount, keep = row
                    physical_limit = (player.capacity if previous == 'finite' else
                                      self.physical.profile(player, quote.preset).count
                                      if previous == 'infinite' and target == 'finite' else 0)
                    try:
                        stored = link.transfer(runtime, player.owner, player.wallet, 2, keep,
                                               **({'physical_limit': physical_limit} if physical_limit else {}))
                    except WorkshopUnavailable as error:
                        raise WorkshopWriteUnconfirmed('转存结果待确认，请核对余额。') from error
                    actual = game.wallet_currency(player.wallet, 0)
                    bank_now = number(game, runtime, link.bank, '_stashedCoins')
                    if stored != amount or actual != keep or bank_now != bank[2] + moved + amount:
                        raise WorkshopWriteUnconfirmed('转存金额待确认，请核对钱袋和国库。')
                    moved += stored
                    after.append(replace(player, amounts=(actual, *player.amounts[1:])))
                    if previous == 'infinite' and target != 'finite':
                        from capacity_returns import remember_capacity_return
                        remember_capacity_return(game, link, player.owner, player.wallet)
                players = tuple(after)
            if quote.scope != wallet_scope(game):
                raise WorkshopWriteUnconfirmed('场景已变化，请核对钱袋现状。')
            if {previous, target} == {'finite', 'infinite'}:
                self.start_handoff(runtime, quote, players)
            elif previous != target:
                if previous == 'infinite':
                    if not game.set_cheat(26, False):
                        raise WorkshopWriteUnconfirmed('容量无限关闭待确认。')
                    game.refresh_wallet_purse()
                elif previous == 'treasury':
                    if not game.set_cheat(25, False):
                        raise WorkshopWriteUnconfirmed('国库互通关闭待确认。')
                elif previous == 'finite':
                    self.physical.restore(runtime, players)
            if self.observed() not in ('normal', target):
                raise WorkshopWriteUnconfirmed('旧的钱袋模式关闭待确认。')
            if self.observed() != target or target == previous == 'finite':
                if target == 'treasury':
                    prepared, message = game.prepare_treasury_link()
                    if not prepared or not game.set_cheat(25, True):
                        raise WorkshopUnavailable(message if not prepared else '国库互通开启未确认。')
                elif target == 'infinite':
                    game.prepare_wallet_capacity()
                elif target == 'finite':
                    try:
                        self.physical.apply(runtime, players, quote.preset)
                    except WorkshopWriteUnconfirmed:
                        raise
                    except WorkshopUnavailable:
                        self.physical.restore(runtime, players)
                        raise
            actual = self.inspect()
            if actual['scope'] != quote.scope or actual['mode'] != target:
                raise WorkshopWriteUnconfirmed('钱袋模式结果待确认，请读取当前状态。')
            expected = tuple((p.owner,p.wallet,p.native,p.amounts) for p in players)
            observed = tuple((p.owner,p.wallet,p.native,p.amounts) for p in actual['players'])
            if expected != observed:
                raise WorkshopWriteUnconfirmed('检测到钱袋余额变化，请读取当前状态。')
            if target == 'finite' and any(p.capacity != self.physical.profile(p, quote.preset).count
                                          for p in actual['players']):
                raise WorkshopWriteUnconfirmed('实体钱袋容量等待读回。')
        except WorkshopWriteUnconfirmed:
            self.pending = quote
            raise
        except WorkshopUnavailable as error:
            if not game.core.Core_IsWorkshopCommandIdle():
                self.pending = quote
                raise WorkshopWriteUnconfirmed('钱袋切换待确认，请读取当前状态。') from error
            if wallet_scope(game) == quote.scope and self.observed() == 'normal' and previous != 'normal':
                try:
                    if previous == 'treasury':
                        enabled, reason = game.prepare_treasury_link()
                        if not enabled or not game.set_cheat(25, True):
                            raise WorkshopUnavailable(reason)
                    elif previous == 'infinite':
                        game.prepare_wallet_capacity()
                    elif previous == 'finite':
                        self.physical.apply(runtime, players, previous_preset)
                except WorkshopUnavailable as restore_error:
                    self.pending = quote
                    raise WorkshopWriteUnconfirmed('切换失败，原钱袋模式恢复待核对。%s' % restore_error) from error
            if moved:
                raise WorkshopUnavailable('已转存 %d 枚金币，钱袋模式切换未完成。%s' % (moved, error)) from error
            raise
        self.scope = quote.scope if target == 'finite' else None
        return actual, ('已切换到%s。' % MODES[target] if not moved else
                        '已切换到%s，转存 %d 枚金币。' % (MODES[target], moved))

    def start_handoff(self, runtime, quote, players):
        game = self.game
        entering_finite = quote.target == 'finite'
        fn = getattr(game.core, 'Core_HandoffPhysicalPurse', None)
        if fn is None:
            raise WorkshopUnavailable('当前核心没有实体钱袋互切入口。')
        fn.argtypes, fn.restype = [C.c_int, C.POINTER(C.c_uint64)], C.c_int
        payload = (C.c_uint64 * 6)()
        for player in players:
            limit = self.physical.profile(player, quote.preset).count if entering_finite else player.capacity
            at = (player.number - 1) * 3
            payload[at:at+3] = (player.wallet, player.native, player.original | limit << 32)
        self.handoff = quote, players
        try:
            if entering_finite:
                self.physical.apply(runtime, players, quote.preset, capacity=False)
            if fn(int(not entering_finite), payload) != 1:
                raise WorkshopWriteUnconfirmed('钱袋互切待确认，请读取当前状态。')
            self.finish_handoff(runtime)
        except WorkshopUnavailable as error:
            raise WorkshopWriteUnconfirmed(str(error)) from error

    def finish_handoff(self, runtime):
        quote, players = self.handoff
        if wallet_scope(self.game) != quote.scope:
            raise WorkshopWriteUnconfirmed('岛屿已变化，钱袋互切仍待核对。')
        unlimited = bool(self.game.core.Core_GetCheat(26))
        if unlimited:
            self.physical.restore(runtime, players, refresh=False, capacity=False)
        elif quote.target == 'finite':
            self.physical.adopt_capacity(runtime)
            banker_gate = getattr(self.game, '_banker_capacity', None)
            if banker_gate:
                banker_gate.cleanup()
        self.handoff = None

    def reconcile(self):
        previous = self.pending
        if previous:
            if not self.game.core.Core_IsWorkshopCommandIdle():
                raise WorkshopWriteUnconfirmed('游戏仍在处理上次钱袋操作，请继续游戏后再读取。')
            if self.handoff:
                self.finish_handoff(self.commerce._runtime())
        state = self.inspect()
        if self.physical.setting:
            for player in state['players']:
                if self.physical.profile(player, self.physical.setting).count != player.capacity:
                    raise WorkshopUnavailable('实体钱袋容量尚未确认，请尝试恢复普通钱袋。')
        self.pending = None
        state['pending'] = False
        self.scope = state['scope'] if state['mode'] == 'finite' else None
        if previous:
            state['message'] = '结果已读回 · %s' % MODES[state['mode']]
            if state['scope'] == previous.scope and previous.bank and state['bank'] is not None:
                state['message'] += ' · 国库余额 %d' % state['bank']
        return state

    def close(self):
        if self.pending:
            self.reconcile()
        if self.physical.setting or self.physical.scales or self.physical.capacity.records:
            runtime, scope, _, players = self.read(payment=True)
            require_physical_purses(players)
            if overflow(players, tuple(min(player.original, 35) for player in players)):
                raise WorkshopUnavailable('请在钱袋设置中确认转存或消费超额资源，再恢复普通钱袋。')
            for player, _ in self.physical.plan:
                if self.game.read_ptr(player.wallet + 0x10) == player.native:
                    total, coins, gems = wallet_totals(self.game, player.wallet)
                    if total > player.original or coins + gems > 35:
                        raise WorkshopUnavailable('仍有钱袋超出原版容量，等待该君主的钱袋恢复。')
            self.physical.restore(runtime, players)
        self.pending = self.scope = None
