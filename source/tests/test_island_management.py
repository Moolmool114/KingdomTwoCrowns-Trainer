from types import SimpleNamespace as NS

import pytest

from management_live import OwnedScalars
from management_build import BuildingTuning
from management_mount import Feeding, MountSettings
from management_staff import Staffing, receipt
from physical_purse import PurseProfile
from wallet_modes import PlayerPurse, WalletModes
from workshop_runtime import WorkshopUnavailable, WorkshopWriteUnconfirmed


class NativeCall:
    def __init__(self, action):
        self.action = action

    def __call__(self, *args):
        return self.action(*args)


class Model(WalletModes):
    def __init__(self, monkeypatch, previous, coins, gems=4):
        self.island = (1, 2, 3, 4, 5, 6, 7)
        game = NS(pid=1, scene_identity=lambda: self.island, wallet_currency=lambda *_: self.amounts[0])
        game.core = NS(Core_GetCheat=lambda feature: self.flags.get(feature, False),
                       Core_IsWorkshopCommandIdle=lambda: self.idle)
        game.core.Core_HandoffPhysicalPurse = NativeCall(self.native_handoff)
        game.prepare_wallet_capacity = self.prepare_unlimited
        game.prepare_treasury_link = lambda: (not self.fail_treasury, '国库已变化')
        game.set_cheat = self.set_flag
        game.refresh_wallet_purse = lambda: None
        self.flags = {25: previous == 'treasury', 26: previous == 'infinite'}
        self.amounts = (coins, gems, 0, 0, 0, 0, 0, 0)
        self.count = {'normal': 35, 'treasury': 35, 'infinite': 0x7fffffff, 'finite': 54}[previous]
        self.bank_balance = 70
        self.bank_present = True
        self.fail_treasury = False
        self.fail_transfer = False
        self.idle = True
        self.delay = False
        self.transfers = 0
        self.runtime = NS()
        physical = NS(setting='1.5×' if previous == 'finite' else None, profiles={
            ('bag', '1.25×'): PurseProfile(.8, 43), ('bag', '1.5×'): PurseProfile(.7, 54)},
            scales={}, capacity=NS(records={}))
        physical.prepare = lambda _, players, preset: (tuple(physical.profile(p, preset) for p in players), (), ())
        physical.profile = lambda player, key: physical.profiles[player.name, key]
        physical.apply = self.stage_physical
        physical.restore = self.restore_physical
        physical.adopt_capacity = lambda _: None
        super().__init__(game, NS(_runtime=lambda: self.runtime, pending=None), physical)
        monkeypatch.setattr('workshop_play.local_campaign', lambda _: True)
        monkeypatch.setattr('wallet_modes.number', lambda *args: self.bank_balance)
        monkeypatch.setattr('capacity_returns.remember_capacity_return', lambda *args: None)

    def read(self, *, payment=False):
        from capacity_restore import wallet_scope
        player = PlayerPurse(1, 24, 36, 58, 71, 'bag', self.count, 35, self.amounts)
        return self.runtime, wallet_scope(self.game), self.observed(), (player,)

    def bank(self, _):
        if not self.bank_present:
            raise WorkshopUnavailable('本岛尚无税官')
        return NS(transfer=self.transfer, bank=37), (37, 13, self.bank_balance)

    def transfer(self, runtime, owner, wallet, mode, keep, **options):
        self.transfers += 1
        assert mode == 2 and (owner, wallet) == (24, 36)
        if self.fail_transfer:
            raise WorkshopUnavailable('交易时游戏暂停')
        moved = self.amounts[0] - keep
        self.amounts = (keep, *self.amounts[1:])
        self.bank_balance += moved
        return moved

    def native_handoff(self, create_infinite, payload):
        wallet, identity, packed = payload[:3]
        assert (wallet, identity, packed & 0xffffffff) == (36, 58, 35)
        if self.delay:
            self.idle = False
            return 0
        self.flags[26] = bool(create_infinite)
        self.count = 0x7fffffff if create_infinite else packed >> 32
        return 1

    def stage_physical(self, _, players, preset, *, capacity=True):
        self.physical.setting = preset
        if capacity:
            self.count = self.physical.profile(players[0], preset).count

    def restore_physical(self, _, players, *, refresh=True, capacity=True):
        self.physical.setting = None
        if capacity:
            self.count = players[0].original

    def set_flag(self, feature, enabled):
        self.flags[feature] = enabled
        if feature == 26:
            self.count = 0x7fffffff if enabled else 35
        return True

    def prepare_unlimited(self, *, check_only=False):
        if not check_only:
            self.set_flag(26, True)
        return True


@pytest.mark.parametrize(('previous','target','coins','kept','stored'), (
    ('finite','treasury',46,31,15), ('treasury','finite',27,27,0),
    ('finite','infinite',46,46,0), ('infinite','finite',46,46,0),
    ('treasury','infinite',27,27,0), ('infinite','treasury',63,31,32),
    ('infinite','finite',63,50,13), ('finite','finite',46,39,7),
))
def test_modes_preserve_balances_and_are_mutually_exclusive(monkeypatch, previous, target, coins, kept, stored):
    mode = Model(monkeypatch, previous, coins)
    preset = ('1.25×' if previous == target else '1.5×') if target == 'finite' else None
    quote = mode.preview(target, preset)
    assert sum(amount for _, amount, _ in quote.deposits) == stored
    data, message = mode.apply(quote)
    assert data['mode'] == mode.observed() == target
    assert [mode.flags[25], mode.flags[26], bool(mode.physical.setting)].count(True) == 1
    assert data['players'][0].amounts[:2] == (kept, 4)
    assert data['bank'] == 70 + stored and kept + data['bank'] == coins + 70
    assert '已切换' in message
    if target == 'finite':
        assert data['players'][0].capacity == (43 if preset == '1.25×' else 54)


def test_failed_deposit_leaves_finite_usable_and_cannot_be_replayed(monkeypatch):
    mode = Model(monkeypatch, 'finite', 46)
    quote = mode.preview('treasury')
    mode.fail_transfer = True
    with pytest.raises(WorkshopWriteUnconfirmed):
        mode.apply(quote)
    assert mode.observed() == 'finite'
    assert mode.transfers == 1 and mode.bank_balance == 70 and mode.amounts[0] == 46
    with pytest.raises(WorkshopUnavailable, match='待确认'):
        mode.apply(quote)
    assert mode.transfers == 1
    assert mode.reconcile()['mode'] == 'finite'


def test_live_balance_changes_and_missing_bank_stop_before_writes(monkeypatch):
    mode = Model(monkeypatch, 'finite', 46)
    mode.bank_present = False
    with pytest.raises(WorkshopUnavailable, match='尚无税官'):
        mode.preview('normal')
    quote = mode.preview('infinite')
    mode.amounts = (45, 4, 0, 0, 0, 0, 0, 0)
    with pytest.raises(WorkshopUnavailable, match='变化'):
        mode.apply(quote)
    assert mode.observed() == 'finite' and not mode.transfers


def test_late_handoff_settles_from_readback_without_reposting(monkeypatch):
    mode = Model(monkeypatch, 'infinite', 46)
    mode.delay = True
    with pytest.raises(WorkshopWriteUnconfirmed):
        mode.apply(mode.preview('finite', '1.5×'))
    with pytest.raises(WorkshopWriteUnconfirmed, match='上次'):
        mode.reconcile()
    assert mode.observed() == 'infinite'
    mode.idle = True
    mode.flags[26], mode.count = False, 54
    assert mode.reconcile()['mode'] == 'finite'
    assert not mode.pending and mode.amounts[:2] == (46,4)


def test_new_treasury_failure_recovers_original_mode(monkeypatch):
    mode = Model(monkeypatch, 'infinite', 20)
    mode.fail_treasury = True
    with pytest.raises(WorkshopUnavailable, match='国库已变化'):
        mode.apply(mode.preview('treasury'))
    assert mode.observed() == 'infinite' and mode.count == 0x7fffffff
    assert not mode.transfers and mode.amounts[:2] == (20,4)


def test_unconfirmed_oversize_and_replacement_scalar_are_safe(monkeypatch):
    mode = Model(monkeypatch, 'infinite', 12, 55)
    with pytest.raises(WorkshopUnavailable, match='宝石'):
        mode.preview('finite', '1.5×')
    address, identity = 32, 90
    memory = {32: b'\x04\0\0\0', 25: identity.to_bytes(8, 'little')}
    writes = []
    def write(at, raw):
        writes.append((at,raw))
        memory[at] = raw
        return True
    game = NS(read_ptr=lambda at: int.from_bytes(memory[at], 'little'),
              read_mem=lambda at, size: memory.get(at), write_mem=write)
    runtime = NS(field=lambda *_: address, check_scene=lambda: None)
    values = OwnedScalars(game)
    values.change(runtime, 9, 'capacity', '<i', 7)
    assert values.original(runtime, 9, 'capacity', '<i') == 4
    memory[25] = (100).to_bytes(8, 'little')
    values.restore()
    assert len(writes) == 1 and not values.records


def test_replenishment_waits_for_arrival_and_then_stops_at_goal(monkeypatch):
    scope = (5, 0, 0, 0, (1, 2, 3, 4))
    home = (10, 20, 30)
    runtime = object()
    players = {1}
    price = 3
    paid = []
    def buy(*args):
        paid.append(args)
        return dict(status=1, before=15, after=12)
    game = NS(pid=5, scene_identity=lambda: scope[-1], is_gameplay_ready=lambda: True,
              core=NS(Core_GetCheat=lambda _:0))
    mock = Staffing(game, NS(execute=buy))
    mock.population = lambda _: dict(scope=scope, rows=(dict(identity=home, price=price, kind='CitizenHousePayable'),))
    mock.peasants = lambda _: (set(players),len(players))
    monkeypatch.setattr('management_staff.campaign_runtime', lambda _: runtime)
    monkeypatch.setattr('management_staff.site_receipt', lambda *args: home)
    monkeypatch.setattr('management_staff.number', lambda game, runtime, obj, field: price if field=='price' else 1)
    mock.start(scope, home, 1, price, 2)
    mock.step(1)
    mock.step(2)
    assert mock.arrival and paid == [('house',10,1,3)]
    players.add(2)
    mock.step(3)
    mock.step(4)
    assert mock.arrival is None and len(paid) == 1
    assert '扣款 3' in mock.message
    assert '待核对' in receipt(dict(before=5,after=-1))


def test_worker_duration_uses_inverse_of_speed_only_for_active_selected_job(monkeypatch):
    flags = {7:False}
    game = NS(core=NS(Core_GetCheat=lambda i: flags.get(i,False)), npc_speed_multiplier=1., read_ptr=lambda _:1)
    build = BuildingTuning(game)
    build.scope = 'island'
    build.rates = {(100,1,90):2.}
    runtime = NS(refresh_scene=lambda: (1,2), class_name=lambda i: 'Worker' if i in (10,11) else 'WorkableBuilding',
                 switch_state=lambda _:False)
    monkeypatch.setattr('management_build.campaign_runtime',lambda _:runtime)
    monkeypatch.setattr('management_build.building_scope',lambda _:'island')
    monkeypatch.setattr('management_build.roster',lambda *_:(10,11))
    monkeypatch.setattr('management_build.number',lambda *args: 6 if args[3]=='_buildPoints' else 2.)
    links = {(10,'_currentWork'):20,(11,'_currentWork'):21,(20,'_constructionBuilding'):100,(21,'_constructionBuilding'):101}
    monkeypatch.setattr('management_build.pointer',lambda g,r,obj,field:links[obj,field])
    changes, kept = [], []
    build.apply_factor = lambda _,worker,field,rate:changes.append((worker,field,rate))
    build.workers.restore = lambda keep:kept.append(keep)
    build.step()
    assert changes == [(10,'workSpeedMultiplier',.5)]
    flags[7] = True
    build.step()
    assert kept[-1] == set() and len(changes) == 1 and '暂停' in build.message


def test_feeding_restore_keeps_grass_bonus_if_original_game_refreshed_it(monkeypatch):
    runtime = NS(refresh_scene=lambda:None)
    game = NS(read_ptr=lambda _:25, _get_workshop_runtime=lambda:runtime)
    mount = MountSettings(game, None)
    mount.time = lambda _:120.
    timer = [58.]
    monkeypatch.setattr('management_mount.read_duration',lambda *args:timer[0])
    changes = []
    monkeypatch.setattr('management_mount.call_checked',lambda *args:changes.append(args[-1]))
    mount.fed = Feeding((),1,4,(7,25,9),60.,30.,100.,110.)
    mount.restore_food()
    assert mount.fed is None and not changes
    mount.fed = Feeding((),1,4,(7,25,9),60.,30.,100.,110.)
    timer[0] = 49.9
    mount.restore_food()
    assert changes == [10.]
