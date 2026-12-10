"""R91 isolated wallets, temporary combat roles and coin-only restoration."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import struct
import pytest
from test_capacity_exit_python_r83 import FakeGame
from wallet_transit import retain_for_travel,poll_travel_guard
from battle_events import BattleEvents
from battle_facts import clean_roster
from coins_stay_dry import CoinsStayDry
from workshop_runtime import WorkshopUnavailable


@pytest.mark.parametrize('coins,gems',[(80,0),(32,4),(0,36),(500,3)])
def test_travel_keeps_owned_capacity_without_bank_or_balance_edits(coins,gems):
    g=FakeGame(balances=((coins,gems,0),));g.h_process=1
    assert retain_for_travel(g,True)
    before=dict(g.balances)
    assert poll_travel_guard(g,1.) is True
    assert not g.events and before==g.balances
    assert g._wallet_travel_guard and g.flags[26]


@pytest.mark.parametrize('balances',[((25,3,0),),((20,4,0),(10,8,0))])
def test_no_bank_needed_after_all_local_purses_fit(balances):
    g=FakeGame(balances=balances);g.h_process=1
    assert retain_for_travel(g,True)
    assert poll_travel_guard(g,1.) is False
    assert g.events==[('set',26,False)] and not g._wallet_travel_guard


def test_failed_reads_do_not_disable_guard_or_lose_resources():
    g=FakeGame();g.h_process=1;retain_for_travel(g,True);g.memory.pop(g.wallets[0]+0x60)
    with pytest.raises(WorkshopUnavailable):poll_travel_guard(g,1.)
    assert g.flags[26] and not g.events


def test_disabled_guard_performs_no_game_reads():
    g=NS(_wallet_travel_guard=False,core=Mock())
    assert poll_travel_guard(g,1.) is None
    g.core.assert_not_called()


@pytest.mark.parametrize('name,role',[('WarriorGhost(Clone)','warrior_ghost'),('WarriorGhostLeaderGreece(Clone)','knight'),('HelsGhost(Clone)','archer')])
def test_summons_cannot_be_reintroduced_as_dead_citizens_by_role_hints(name,role):
    b=BattleEvents()
    assert b._role({'actor_name':name,'actor_native':12},{12:role}) is None
    assert clean_roster({'warrior_ghost':4,'warrior_ghost_leader':1,'archer':3})=={'archer':3}


def dry_fixture():
    memory={4032:struct.pack('<i4xQ',0,5000)+struct.pack('<i4xQ',1,6000),5080:b'\1',6080:b'\1'}
    ptrs={1050:2000,2032:3000,3016:1,3032:4000,5000:9000,5016:9100}
    # Explicit fields mirror the currently verified CurrencyConfig and mapping.
    g=NS(pid=1,get_managers_inst=lambda:1000,read_ptr=lambda at:ptrs.get(at,0),
         read_int=lambda at:2 if at==3024 else 0,
         read_mem=lambda at,n:memory.get(at),write_mem=lambda at,v:memory.__setitem__(at,v) or True)
    ptrs[1000+0x50]=2000;ptrs[2000+0x20]=3000;ptrs[3000+0x10]=4000
    r=NS(refresh_scene=lambda:None,check_scene=lambda:None,
         class_name=lambda o:'CurrencyManager' if o==2000 else 'CurrencyConfig',
         fields=lambda o:{'_currencyMapping':0x20} if o==2000 else {'CurrencyType':0x18,'CanDropInWater':0x50})
    g._get_workshop_runtime=lambda:r
    return g,memory


def test_coin_toggle_restores_only_its_original_coin_setting():
    g,m=dry_fixture();dry=CoinsStayDry(g)
    assert dry.set_enabled(True)['enabled']
    assert m[5080]==b'\0' and m[6080]==b'\1'
    assert dry.observed() is True
    dry.close();assert m[5080]==m[6080]==b'\1'


def test_coin_restore_retains_record_on_unconfirmed_write():
    g,m=dry_fixture();dry=CoinsStayDry(g);dry.set_enabled(True)
    g.write_mem=lambda at,v:False
    with pytest.raises(WorkshopUnavailable):dry.close()
    assert dry.enabled and dry.record and m[5080]==b'\0'


def test_solo_hidden_second_purse_does_not_prevent_safe_recovery():
    g=FakeGame(balances=((10,2,0),(44,2,0)));g.h_process=1
    g.memory[0x6000]=b'\0'
    retain_for_travel(g,True)
    assert poll_travel_guard(g,1.) is False


def test_memory_request_can_resume_unlimited_purse_after_guard():
    g=FakeGame(balances=((10,2,0),));g.h_process=1
    retain_for_travel(g,True);g._wallet_travel_resume=True
    assert poll_travel_guard(g,1.) is None
    assert not g._wallet_travel_guard and g.flags[26] and not g.events


def test_missing_coin_state_is_unknown_and_does_not_clear_restore_record():
    g,m=dry_fixture();dry=CoinsStayDry(g);dry.set_enabled(True)
    del m[5080]
    assert dry.observed() is None
    with pytest.raises(WorkshopUnavailable):dry.close()
    assert dry.enabled and dry.record


def test_old_travel_guard_never_closes_new_process_wallet():
    g=FakeGame(balances=((10,2,0),));g.h_process=1;retain_for_travel(g,True)
    g._process_generation+=1
    assert poll_travel_guard(g,1.) is None
    assert not g._wallet_travel_guard and g.flags[26] and not g.events


def test_coin_toggle_reacquires_configuration_after_process_restart():
    g,m=dry_fixture();dry=CoinsStayDry(g);dry.set_enabled(True)
    g.pid=2;g._process_generation=1;m[5080]=b'\1'
    assert dry.set_enabled(True)['enabled'] and m[5080]==b'\0'
    assert dry.observed() is True
    dry.close();assert m[5080]==b'\1' and not dry.enabled
