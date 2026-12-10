"""Wallet switches distinguish the money ledger from the optional Unity display."""
from threading import RLock
from types import SimpleNamespace as NS

import pytest

from basic_actions import BasicActions
from game_compatibility import BASE_BINDINGS, bindings_for
from test_island_management import NativeCall
from test_split_hud import m as trainer
from wallet_modes import WalletModes
from workshop_runtime import WorkshopUnavailable


class WalletScene:
    def __init__(self, monkeypatch, p1=501, p2=0):
        self.scene = (100, 200, 300, 1000, 400, 10000, 10001)
        self.pid = 55
        self.h_process = 1
        self.game_bindings = bindings_for('ktc-game251')
        self._workshop_lock = RLock()
        self.flags = {25:False, 26:False}
        self.balances = {2000:(25,2,1,0,0,0,0,0),4000:(0,0,0,0,0,0,0,0)}
        self.changes, self.visuals = [], []
        self.roles = {2000:'Wallet',4000:'Wallet',501:'CurrencyBag',502:'CurrencyBag',503:'GameObject'}
        self.ptrs = {100+0x58:200,200+0x80:1000,200+0x88:3000,
                     1000+0x10:301,3000+0x10:302,1000+0xF0:2000,3000+0xF0:4000,
                     2000+0x10:401,4000+0x10:402,2000+0x78:1000,4000+0x78:3000,
                     2000+0x70:p1,4000+0x70:p2,501+0x10:601,502+0x10:602,503+0x10:603}
        self.fields = {'TotalCapacity':0x54,'showCurrencyBag':0x51,'_currencyBag':0x70,'_playerRef':0x78}
        self.runtime = NS(game=self, base=0x50000000, fields=lambda wallet: self.fields,
                          class_name=lambda obj:self.roles.get(obj,''), refresh_scene=self.scene_identity,
                          check_scene=lambda:None, method_info=lambda *_:111, ptr=lambda _:0x50000000+0x211BB70,
                          managed_info=lambda *_:219, read=lambda *_:b'\0',
                          managed=lambda bag,operation:self.visuals.append((bag,operation)))
        self.bank_present = True
        self.second_active = True
        def player_site(game, obj):
            return (302,1) if game is self and obj==3000 and self.second_active else None
        monkeypatch.setattr('basic_actions.native_site',player_site)
        monkeypatch.setattr('wallet_modes.native_site',player_site)
        self.core = NS(Core_GetCheat=lambda flag:self.flags.get(flag,False),
                       Core_GetWalletCapacityOriginal=NativeCall(lambda _:1000),
                       Core_IsWorkshopCommandIdle=lambda:True)
        self.service=NS(game=self, _runtime=lambda:self.runtime, pending=None)
        self.service._player=lambda runtime,index:BasicActions._player(self.service,runtime,index)
        self.manager=WalletModes(self,self.service,NS(setting=None,profiles={},scales={},capacity=NS(records={})))
        self.manager.bank = self.bank
        monkeypatch.setattr('workshop_runtime.WorkshopRuntime',lambda _:self.runtime)

    def scene_identity(self):
        return self.scene

    def get_managers_inst(self):
        return self.scene[0]

    def is_gameplay_ready(self):
        return bool(self.scene)

    def read_ptr(self, address):
        return self.ptrs.get(address,0)

    def read_int(self, address):
        return 0x7fffffff if self.flags[26] else 1000

    def read_byte(self, address):
        return int(address in (1000+0x220,3000+0x220))

    def read_mem(self, address, size):
        return bytes(size)

    def wallet_currency(self, wallet, currency):
        return self.balances[wallet][currency]

    def bank(self, runtime):
        if not self.bank_present:
            raise WorkshopUnavailable('本岛尚无税官和国库；建立国库后再开启')
        return NS(), (540,640,70)

    def set_cheat(self, flag, enabled):
        self.changes.append((flag,enabled))
        self.flags[flag] = enabled
        return True

    def prepare_treasury_link(self):
        self.bank(self.runtime)
        return True, '国库就绪'

    def audit_wallet(self, *args, **kwargs):
        pass

    prepare_wallet_capacity = trainer.ProcessHooker.prepare_wallet_capacity
    refresh_wallet_purse = trainer.ProcessHooker.refresh_wallet_purse


@pytest.mark.parametrize(('mode','flag'), [('treasury',25),('infinite',26)])
@pytest.mark.parametrize(('p1','p2'), [(501,0),(0,0),(501,503)])
def test_missing_optional_display_does_not_block_accounting_modes(monkeypatch,mode,flag,p1,p2):
    rig = WalletScene(monkeypatch,p1,p2)
    original = dict(rig.balances)
    ledger = rig.manager.inspect()
    assert tuple(row.bag for row in ledger['players'])==(p1,0)
    quote = rig.manager.preview(mode)
    assert not rig.changes and not rig.visuals
    data,_ = rig.manager.apply(quote)
    assert data['mode']==mode and rig.changes==[(flag,True)]
    assert rig.balances==original
    if p1 and mode=='infinite':
        assert rig.visuals==[(501,'Clear'),(501,'HideImmediate')]
    else:
        assert not rig.visuals
    restored,_ = rig.manager.apply(rig.manager.preview('normal'))
    assert restored['mode']=='normal' and rig.changes[-1]==(flag,False)
    assert rig.balances==original
    assert all(bag==501 for bag,_ in rig.visuals)


def test_logical_quote_survives_display_changes_between_preview_and_apply(monkeypatch):
    rig = WalletScene(monkeypatch)
    quote = rig.manager.preview('infinite')
    rig.ptrs[2000+0x70]=0
    rig.ptrs[4000+0x70]=502
    data,_ = rig.manager.apply(quote)
    assert data['mode']=='infinite'
    assert rig.visuals==[(502,'Clear'),(502,'HideImmediate')]


def test_capacity_never_sends_visual_updates_to_a_destroyed_display(monkeypatch):
    rig = WalletScene(monkeypatch)
    apply = rig.set_cheat
    def trigger(flag, enabled):
        ok = apply(flag,enabled)
        rig.ptrs[501+0x10] = 0
        return ok
    rig.set_cheat = trigger
    assert rig.prepare_wallet_capacity()
    assert rig.flags[26] and not rig.visuals


def test_delayed_display_and_finite_guard_do_not_require_guessing(monkeypatch):
    rig = WalletScene(monkeypatch)
    rig.ptrs[501+0x10]=0
    with pytest.raises(WorkshopUnavailable,match='P1 的实体钱袋尚未就绪'):
        rig.manager.preview('finite','1.5×')
    assert not rig.changes and not rig.visuals
    data = rig.manager.inspect()
    assert all(not any(profiles) for profiles in data['profiles'].values())


def test_inactive_second_player_does_not_block_the_physical_purse_or_select_a_wallet(monkeypatch):
    rig = WalletScene(monkeypatch)
    rig.second_active = False
    assert tuple(row.number for row in rig.manager.inspect()['players']) == (1,)
    with pytest.raises(WorkshopUnavailable,match='所选君主未在本机控制'):
        rig.service._player(rig.runtime,2)
    rig.second_active = True
    with pytest.raises(WorkshopUnavailable,match='P2 的实体钱袋尚未就绪'):
        rig.manager.preview('finite','1.5×')


def test_scene_and_owner_change_still_block_execution(monkeypatch):
    rig = WalletScene(monkeypatch)
    quote = rig.manager.preview('treasury')
    rig.scene = rig.scene[:2]+(777,)+rig.scene[3:]
    with pytest.raises(WorkshopUnavailable,match='变化'):
        rig.manager.apply(quote)
    rig.ptrs[2000+0x78]=3000
    with pytest.raises(WorkshopUnavailable,match='归属'):
        rig.manager.preview('infinite')
    assert not rig.changes and not rig.visuals


def test_missing_bank_keeps_treasury_off(monkeypatch):
    rig = WalletScene(monkeypatch,0,0)
    rig.bank_present=False
    with pytest.raises(WorkshopUnavailable,match='尚无税官'):
        rig.manager.preview('treasury')
    assert not rig.changes


def test_legacy_capacity_still_requires_a_display(monkeypatch):
    rig = WalletScene(monkeypatch,0,0)
    rig.game_bindings=BASE_BINDINGS
    with pytest.raises(WorkshopUnavailable,match='钱袋尚未准备好'):
        rig.prepare_wallet_capacity(check_only=True)
    assert not rig.changes
