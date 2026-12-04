"""R44 regressions: citizen-loop wallet shadowing and Haglet-backed item state."""
from pathlib import Path
from types import SimpleNamespace as NS
import ctypes as C
import pytest
from treasury_link import TreasuryLink
from shop_catalog import shop_stock,item_picked_up
from map_interaction import draw_map_totals

def treasury(monkeypatch,coins=3,citizen_coins=7,role='worker'):
    link=TreasuryLink.__new__(TreasuryLink)
    link.scene=(1000,2000,3000,4000,5000,6000,7000);link.bank=8000;link.bank_native=9000
    link.next_tick=0;link.cursor=0;link.overflow_count=0;link.overflow_blocked=False;link.status=''
    link.empty_since=None;link.recovery_until=0;link.retry_at=0;link.retry_delay=3;link.stored_overflow=0
    player_wallet=10000;citizen=11000;citizen_wallet=12000;chars=13000;slots=14000;native=15000
    ptrs={2000+0x1F8:chars,chars+0x18:slots,slots+0x28:citizen,citizen+0x10:native,
          native+0x20:16000,citizen+0x98:citizen_wallet,4000+0xF0:player_wallet}
    amounts={player_wallet:coins,citizen_wallet:citizen_coins};calls=[];contexts=[];shows=[]
    core=NS(Core_SetTreasuryOverflowContext=lambda v:contexts.append(tuple(v) if v else None) or 1,
            Core_GetTreasuryOverflowTotal=lambda:0,Core_GetPurseOverflowCount=lambda:0)
    game=NS(core=core,module_base=0,read_ptr=lambda at:ptrs.get(at,0),
            read_int=lambda at:{8000+0xB0:100,chars+0x24:1,slots+0x20:1,player_wallet+0x54:35}.get(at,0),
            read_byte=lambda at:0,npc_role=lambda *args:role,
            wallet_currency=lambda w,c=0:amounts[w] if c==0 else 0)
    link.game=game;link.find_bank=lambda r:8000
    link.other_purse_units=lambda w:0
    clock=[100.];monkeypatch.setattr('treasury_link.time.monotonic',lambda:clock[0])
    runtime=NS(invoke=lambda *a:0,fields=lambda obj:{'COOP_ENABLED':4},managed=lambda *a:shows.append(a))
    def transfer(r,owner,wallet,mode,target):
        calls.append((owner,wallet,mode,target))
        if mode==0:
            moved=max(0,amounts[wallet]-target);amounts[wallet]-=moved;return moved
        moved=max(0,target-amounts[wallet]);amounts[wallet]+=moved;return moved
    link.transfer=transfer
    return link,runtime,clock,calls,amounts,shows

@pytest.mark.parametrize('coins,citizen_coins',[(0,7),(3,7),(9,7),(3,0),(3,1),(3,33)])
def test_player_refill_uses_player_wallet_after_visiting_citizen_wallet(monkeypatch,coins,citizen_coins):
    link,runtime,clock,calls,amounts,shows=treasury(monkeypatch,coins,citizen_coins)
    link.tick(runtime,{})
    assert calls[-1]==(4000,10000,1,min(10,coins+4))
    assert amounts[10000]==min(10,coins+4)
    assert shows==[(10000,'ShowCurrencyBag')]
    assert all(row[1]==12000 for row in calls if row[2]==0)

def test_no_refill_when_player_has_ten_even_if_citizen_is_empty(monkeypatch):
    link,runtime,clock,calls,amounts,shows=treasury(monkeypatch,10,0)
    link.tick(runtime,{})
    assert not calls and not shows and amounts[10000]==10


def test_pharaoh_javelin_thrower_taxes_leave_one_coin_and_refill_uses_the_ruler_wallet(monkeypatch):
    link,runtime,clock,calls,amounts,shows=treasury(monkeypatch,3,7,role='javelin_thrower')
    assert link.tick(runtime,{}) == (100,6,4)
    assert calls == [(11000,12000,0,1),(4000,10000,1,7)]
    assert amounts == {10000:7,12000:1}


def test_current_registered_banker_is_checked_in_its_scene_without_an_image_index(monkeypatch):
    link,runtime,*_=treasury(monkeypatch)
    link.find_bank=TreasuryLink.find_bank.__get__(link)
    link.scene=None
    runtime.refresh_scene=lambda:None
    runtime.check_scene=lambda:None
    runtime.fields=lambda obj: {'banker':0x1C0} if obj==2000 else {'_stashedCoins':0xB0,'_wallet':0x78}
    runtime.class_name=lambda obj: 'Banker' if obj==8000 else 'Player'
    link.game.scene_identity=lambda:(1000,2000,3000,4000,5000,6000,7000)
    link.game.read_ptr=lambda address:{2000+0x1C0:8000,8000+0x10:9000}.get(address,0)
    monkeypatch.setattr('treasury_link.native_site', lambda game,obj,require_active=True: (obj,-4))
    def no_fallback(_):
        pytest.fail('A live registered Banker should not require a global scan.')
    monkeypatch.setattr('treasury_link.RuleBindings',no_fallback)
    assert link.find_bank(runtime)==8000
    assert link.bank_native==9000 and link.game._scene_banker==8000

def test_overflow_recovers_with_remaining_coins_and_only_probes_one(monkeypatch):
    link,runtime,clock,calls,amounts,shows=treasury(monkeypatch,4,0)
    link.overflow_blocked=True;link.retry_at=103.;link.purse_settled=lambda *args:True
    link.tick(runtime,{});assert not calls and link.overflow_blocked
    clock[0]=102.;link.tick(runtime,{});assert not calls
    clock[0]=103.1;link.tick(runtime,{})
    assert not link.overflow_blocked and calls==[(4000,10000,1,5)] and amounts[10000]==5
    clock[0]=103.5;link.game.core.Core_GetPurseOverflowCount=lambda:1
    link.tick(runtime,{})
    assert link.overflow_blocked and len(calls)==1 and link.retry_at>clock[0]

def test_unsettled_bag_never_runs_a_recovery_probe(monkeypatch):
    link,runtime,clock,calls,amounts,shows=treasury(monkeypatch,4,0)
    link.overflow_blocked=True;link.retry_at=1.;link.purse_settled=lambda *args:False
    for t in (100,104,130):clock[0]=t;link.tick(runtime,{})
    assert link.overflow_blocked and not calls

@pytest.mark.parametrize('coins', (0,1,4,9))
def test_bag_settled_means_real_icons_and_pending_balance_agree(coins):
    link=TreasuryLink.__new__(TreasuryLink);wallet=1000;bag=2000;objects=3000;array=4000
    gems=2;icons=[10000+i*100 for i in range(coins+gems)]
    ptrs={wallet+0x70:bag,bag+0x10:1,bag+0x60:objects,objects+0x10:array,bag+0x70:6000,bag+0x78:7000}
    ptrs.update({array+0x20+i*8:p for i,p in enumerate(icons)})
    values={objects+0x18:len(icons)};values.update({p+0x30:int(i>=coins) for i,p in enumerate(icons)})
    link.game=NS(read_ptr=lambda a:ptrs.get(a,0),read_int=lambda a:values.get(a,0))
    pending=[0];link.map_values=lambda obj:({0:pending[0]} if obj==7000 else {0:coins,1:gems})
    assert link.purse_settled(wallet,coins,gems)
    pending[0]=1;assert not link.purse_settled(wallet,coins,gems)

@pytest.mark.parametrize('count,picked',[(4,0),(7,0),(7,3),(1,1)])
@pytest.mark.parametrize('wrapper_kind',('HagletValue`1','Bool'))
def test_haglet_bool_counts_actual_stock_independently_of_pointer_low_byte(count,picked,wrapper_kind):
    items=[0x10000+i*0x1000 for i in range(count)]
    wrappers=[0x800030+i*0x100 for i in range(count)] # low byte nonzero is not true
    ptrs={100+0x50:200};ptrs.update({p+0x10:1 for p in items});ptrs.update({p+0x100:w for p,w in zip(items,wrappers)})
    g=NS(read_ptr=lambda a:ptrs.get(a,0),read_byte=lambda a:int(a in [w+0x54 for w in wrappers[:picked]]))
    def fields(obj):return {'_items':0x50} if obj==100 else {'_value':0x54} if obj in wrappers else {'_pickedUp':0x100}
    r=NS(fields=fields,class_name=lambda obj:wrapper_kind if obj in wrappers else 'List`1')
    assert shop_stock(g,r,100,lambda *args:items,9,lambda item:(item,9))==count-picked

def test_missing_haglet_wrapper_does_not_masquerade_as_an_empty_shop():
    g=NS(read_ptr=lambda a:{100+0x50:200,1000+0x10:1}.get(a,0))
    r=NS(fields=lambda obj:{'_items':0x50} if obj==100 else {'_pickedUp':0x100},class_name=lambda obj:'List`1')
    assert shop_stock(g,r,100,lambda *args:[1000]) is None

def test_unknown_stock_is_question_mark_in_fixed_statistics_not_a_false_zero(ui_root):
    import tkinter as tk
    c=tk.Canvas(ui_root)
    try:
        draw_map_totals(c,{'shop_stocks':((1,'hammer',None),(2,'bread',7),(3,'bread',0))},0,0,'Arial')
        labels=[c.itemcget(i,'text') for i in c.find_withtag('map_stock_totals')]
        assert '锤 ?' in labels and '面包 7' in labels
    finally:c.destroy()
