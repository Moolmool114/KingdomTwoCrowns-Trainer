"""Capacity exit contracts using artificial memory and an in-memory bank only."""
import struct
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

import capacity_restore
import resource_grants
import treasury_link
from workshop_runtime import WorkshopUnavailable


class FakeGame:
    """No process handles: reads are restricted to explicitly supplied byte blocks."""
    def __init__(self, balances=((40, 3, 0),), limits=(100,)):
        self.pid = 123
        self._process_generation = 1
        self._scene_generation = 2
        self._feature_epoch = 3
        self.scene = ('island', 4)
        self.flags = {25: False, 26: True}
        self.events = []
        self.memory = {}
        self.pointers = {0x1000 + 0x58: 0x2000}
        self.pointers.update({0x1000:0x5000,0x5000+0xB8:0x6000})
        self.memory[0x6000]=b'\1'
        self.wallets = []
        self.balances = {}
        self.limits = {}
        self.bank = 20
        self.bank_space = 1000
        self.bank_exists = True
        self.runtime = NS(refresh_scene=Mock(), check_scene=Mock(),fields=lambda obj:{'COOP_ENABLED':0})
        self.audit_wallet = Mock()
        self.core = NS(Core_GetCheat=lambda key: self.flags[key],
                       Core_GetWalletCapacityOriginal=Mock(side_effect=lambda w: self.limits[w]))
        for index, (coins, gems, other) in enumerate(balances):
            player, wallet = 0x3000 + index * 0x1000, 0x9000 + index * 0x1000
            self.pointers[0x2000 + (0x80, 0x88)[index]] = player
            self.pointers[player + 0x10] = player + 1
            self.pointers[player + 0xF0] = wallet
            self.wallets.append(wallet)
            self.limits[wallet] = limits[min(index, len(limits) - 1)]
            self.balances[wallet] = [coins, gems, other]
            self.write_wallet(wallet)

    def write_wallet(self, wallet, rows=None):
        amounts, mapping, entries = wallet + 0x20000, wallet + 0x30000, wallet + 0x40000
        rows = rows if rows is not None else [(i, 0, i, value) for i, value in enumerate(self.balances[wallet])]
        self.memory[wallet + 0x60] = struct.pack('<Q', amounts)
        self.memory[amounts + 0x30] = struct.pack('<Q', mapping)
        self.memory[mapping + 0x18] = struct.pack('<Qi', entries, len(rows))
        self.memory[entries + 0x20] = b''.join(struct.pack('<4i', *row) for row in rows)

    def read_mem(self, address, size):
        return self.memory.get(address)

    def read_ptr(self, address):
        return self.pointers.get(address, 0)

    def read_byte(self, address):
        return 1

    def scene_identity(self):
        return self.scene

    def is_gameplay_ready(self):
        return True

    def get_managers_inst(self):
        return 0x1000

    def _get_workshop_runtime(self):
        return self.runtime

    def set_cheat(self, key, enabled):
        self.events.append(('set', key, enabled))
        self.flags[key] = enabled
        return True

    def close_wallet_capacity(self):
        return capacity_restore.close_capacity(self)


class FakeBank:
    def __init__(self, game):
        self.game = game
        game.events.append(('bank_construct',))

    def find_bank(self, runtime):
        self.game.events.append(('find_bank',))
        if not self.game.bank_exists:
            raise WorkshopUnavailable('本岛尚无税官和国库')

    def transfer(self, runtime, player, wallet, mode, reserve):
        game = self.game
        game.events.append(('deposit', player, wallet, mode, reserve))
        assert mode == 2
        moved = min(max(0, game.balances[wallet][0] - reserve), game.bank_space)
        game.balances[wallet][0] -= moved
        game.bank += moved
        game.bank_space -= moved
        game.write_wallet(wallet)
        return moved


@pytest.fixture(autouse=True)
def artificial_bank(monkeypatch):
    # Prevent the production link from invoking any native game interface.
    monkeypatch.setattr(treasury_link, 'TreasuryLink', FakeBank)


def test_totals_include_special_resources_but_ignore_deleted_entries():
    game = FakeGame()
    wallet = game.wallets[0]
    game.write_wallet(wallet, [(1, 0, 0, 20), (2, 0, 1, 10), (3, 0, 7, 8), (-1, 0, 0, 999)])
    assert capacity_restore.wallet_totals(game, wallet) == (38, 20, 10)


def test_solo_hidden_player_two_does_not_trigger_a_bank_transfer():
    game=FakeGame(balances=((20,10,4),(44,0,1)),limits=(1000,1000))
    game.memory[0x6000]=b'\0'
    assert capacity_restore.close_capacity(game)=={'stored':0}
    assert game.balances[game.wallets[1]]==[44,0,1]
    assert game.events==[('set',26,False)]


def test_invalid_hidden_player_two_capacity_is_checked_before_any_player_one_deposit():
    game=FakeGame(balances=((80,10,4),(1100,0,1)),limits=(1000,1000))
    game.memory[0x6000]=b'\0'
    before={w:tuple(v) for w,v in game.balances.items()}
    with pytest.raises(WorkshopUnavailable):capacity_restore.close_capacity(game)
    assert game.flags[26] and not game.events and before=={w:tuple(v) for w,v in game.balances.items()}


@pytest.mark.parametrize('coop',[None,b'',b'\2'])
def test_unknown_participation_keeps_capacity_on_without_touching_money(coop):
    game=FakeGame();game.memory[0x6000]=coop
    with pytest.raises(WorkshopUnavailable):capacity_restore.close_capacity(game)
    assert game.flags[26] and not game.events


@pytest.mark.parametrize('broken', ['missing_pointer', 'short_pointer', 'missing_map', 'short_header',
                                   'negative_count', 'large_count', 'missing_entries', 'short_rows', 'negative_value'])
def test_unreadable_balance_is_never_an_empty_wallet_or_a_successful_close(broken):
    game = FakeGame()
    wallet = game.wallets[0]
    amounts, mapping, entries = wallet + 0x20000, wallet + 0x30000, wallet + 0x40000
    if broken == 'missing_pointer': game.memory[wallet + 0x60] = None
    if broken == 'short_pointer': game.memory[wallet + 0x60] = b'\0' * 7
    if broken == 'missing_map': game.memory[amounts + 0x30] = struct.pack('<Q', 0)
    if broken == 'short_header': game.memory[mapping + 0x18] = b'\0' * 11
    if broken in ('negative_count', 'large_count', 'missing_entries'):
        game.memory[mapping + 0x18] = struct.pack('<Qi', 0 if broken == 'missing_entries' else entries,
                                                    -1 if broken == 'negative_count' else 129 if broken == 'large_count' else 1)
    if broken == 'short_rows': game.memory[entries + 0x20] = b'\0' * 47
    if broken == 'negative_value': game.write_wallet(wallet, [(1, 0, 0, -1)])
    with pytest.raises(WorkshopUnavailable):
        capacity_restore.close_capacity(game)
    assert game.flags[26] is True
    assert game.bank == 20
    assert game.events == []


def test_confirmed_empty_dictionary_is_valid():
    game = FakeGame()
    wallet = game.wallets[0]
    game.write_wallet(wallet, [])
    assert capacity_restore.wallet_totals(game, wallet) == (0, 0, 0)
    assert capacity_restore.close_capacity(game) == {'stored': 0}
    assert game.flags[26] is False


@pytest.mark.parametrize('balance,limit,expected', [((25, 10, 0), 1000, 0),
    ((26, 10, 0), 1000, 16), ((20, 5, 16), 40, 10), ((30, 0, 0), 30, 0),
    ((30, 30, 0), 1000, 25), ((30, 3, 34), 40, 27)])
def test_soft_coin_gem_budget_and_original_total_capacity_are_independent(balance, limit, expected):
    game = FakeGame((balance,), (limit,))
    original_coins = game.bank + balance[0]
    assert capacity_restore.close_capacity(game) == {'stored': expected}
    coins, gems, other = game.balances[game.wallets[0]]
    assert game.bank + coins == original_coins
    assert (gems, other) == balance[1:]
    assert coins + gems <= 35
    assert coins + gems + other <= limit
    assert not game.flags[26]
    if expected:
        assert coins <= 10
        assert [e[0] for e in game.events].count('find_bank') == 1
    else:
        assert game.events == [('set', 26, False)]


@pytest.mark.parametrize('cause', ['no_bank', 'full_bank', 'too_many_gems', 'special_over_capacity'])
def test_impossible_exit_keeps_capacity_and_every_resource(cause):
    balance = (40, 36, 0) if cause == 'too_many_gems' else (40, 3, 40) if cause == 'special_over_capacity' else (40, 3, 0)
    game = FakeGame((balance,), (40,))
    game.bank_exists = cause != 'no_bank'
    game.bank_space = 0 if cause == 'full_bank' else 1000
    with pytest.raises(WorkshopUnavailable):
        capacity_restore.close_capacity(game)
    assert game.flags[26]
    assert game.balances[game.wallets[0]] == list(balance)
    assert game.bank == 20
    assert not any(event[0] == 'set' for event in game.events)


def test_both_local_wallets_are_checked_and_deposited():
    game = FakeGame(((45, 2, 0), (37, 4, 0)), (100, 100))
    assert capacity_restore.close_capacity(game) == {'stored': 62}
    assert [game.balances[w] for w in game.wallets] == [[10, 2, 0], [10, 4, 0]]
    assert game.bank == 82
    assert [event[2] for event in game.events if event[0] == 'deposit'] == game.wallets
    assert game.events[-1] == ('set', 26, False)


def test_second_wallet_failure_is_detected_before_first_wallet_deposit():
    game = FakeGame(((45, 2, 0), (0, 36, 0)))
    with pytest.raises(WorkshopUnavailable):
        capacity_restore.close_capacity(game)
    assert game.bank == 20
    assert game.balances[game.wallets[0]][0] == 45
    assert game.flags[26]
    assert game.events == []


def test_native_close_rejection_after_partial_deposit_keeps_coins_accounted_for():
    game = FakeGame()
    game.bank_space = 5
    # This is a native rejection contract, not a claim that Python rechecks it.
    game.set_cheat = Mock(return_value=False)
    with pytest.raises(WorkshopUnavailable, match='容量仍开启'):
        capacity_restore.close_capacity(game)
    assert game.flags[26]
    assert game.bank == 25
    assert game.balances[game.wallets[0]] == [35, 3, 0]
    assert game.bank + game.balances[game.wallets[0]][0] == 60
    game.set_cheat.assert_called_once_with(26, False)


def test_scene_change_before_transfer_never_deposits_or_disables():
    game = FakeGame()
    game.runtime.check_scene.side_effect = WorkshopUnavailable('地图变化')
    with pytest.raises(WorkshopUnavailable, match='地图变化'):
        capacity_restore.close_capacity(game)
    assert game.flags[26]
    assert game.bank == 20
    assert game.balances[game.wallets[0]] == [40, 3, 0]
    assert not any(e[0] in ('deposit', 'set') for e in game.events)


@pytest.mark.parametrize('limit', [0, -1, 1000001])
def test_unknown_original_capacity_never_attempts_an_exit(limit):
    game = FakeGame(limits=(limit,))
    with pytest.raises(WorkshopUnavailable, match='原容量未就绪'):
        capacity_restore.close_capacity(game)
    assert game.flags[26]
    assert game.events == []


def test_no_local_wallet_cannot_be_treated_as_an_empty_wallet():
    game = FakeGame(balances=())
    with pytest.raises(WorkshopUnavailable, match='钱袋尚未就绪'):
        capacity_restore.close_capacity(game)
    assert game.flags[26]
    assert game.events == []


def test_scope_changes_for_process_scene_feature_or_island_without_finding_a_bank():
    game = FakeGame()
    baseline = capacity_restore.wallet_scope(game)
    for name in ('pid', '_process_generation', '_scene_generation', '_feature_epoch', 'scene'):
        old = getattr(game, name)
        setattr(game, name, ('new',) if name == 'scene' else old + 1)
        assert capacity_restore.wallet_scope(game) != baseline
        setattr(game, name, old)
    for _ in range(5):
        assert capacity_restore.wallet_scope(game) == baseline
        capacity_restore.wallet_totals(game, game.wallets[0])
    assert game.events == []
    assert capacity_restore.close_capacity(game) == {'stored': 30}
    assert [e[0] for e in game.events].count('find_bank') == 1
    assert capacity_restore.close_capacity(game) == {'stored': 0}
    assert [e[0] for e in game.events].count('find_bank') == 1


@pytest.mark.parametrize('failure', [OSError, RuntimeError])
def test_scope_keeps_generations_when_scene_temporarily_unreadable(failure):
    game = FakeGame()
    game.scene_identity = Mock(side_effect=failure('not ready'))
    assert capacity_restore.wallet_scope(game) == (123, 1, 2, 3, None)
    assert game.events == []


def test_prepare_stops_treasury_before_depositing_and_disabling_capacity():
    game = FakeGame()
    game.flags[25] = True
    resource_grants.prepare_resource_modes(game)
    assert game.events[0] == ('set', 25, False)
    assert game.events[-1] == ('set', 26, False)
    assert not game.flags[25] and not game.flags[26]


@pytest.mark.parametrize('failure', ['treasury', 'capacity'])
def test_failed_mode_preparation_does_not_reach_the_following_grant(failure):
    game = FakeGame()
    game.flags[25] = True
    grant = Mock()
    if failure == 'treasury':
        game.set_cheat = Mock(return_value=False)
        game.close_wallet_capacity = Mock()
    else:
        game.bank_exists = False
    with pytest.raises(WorkshopUnavailable):
        resource_grants.prepare_resource_modes(game)
        grant()
    grant.assert_not_called()
    assert game.flags[26]
    if failure == 'treasury':
        game.close_wallet_capacity.assert_not_called()
        assert game.flags[25]
    else:
        assert not game.flags[25]
        assert game.bank == 20
