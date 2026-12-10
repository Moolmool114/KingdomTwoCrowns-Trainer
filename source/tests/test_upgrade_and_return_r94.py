"""Targeted R94 contracts. No full project regression or actual FPS claims."""
import copy,struct,threading
from types import SimpleNamespace as NS
from unittest.mock import Mock
import tkinter as tk
import pytest
from upgrade_hud import UpgradeEligibility,prefab_description,draw_upgrade
from context_hud import ContextCues,draw_payment_cues
from capacity_returns import CapacityReturns,maintain_capacity_returns
from general_sections import GeneralSections,fold_card
from hud_support import RetainedHUDCanvas
from test_context_cues_r92 import fake_game,payable,view_status
from test_capacity_exit_python_r83 import FakeGame


class Unreadable:
    def __getattribute__(self,key):raise AssertionError('off feature accessed '+key)


def test_off_paths_never_access_game():
    for i in range(200):
        assert ContextCues().read(Unreadable(),{},False,False,upgrade=False)=={}
        assert UpgradeEligibility().read(Unreadable(),None,{},(),1,enabled=False)==()
    assert maintain_capacity_returns(NS(),{}) is None


def upgrade_case():
    g=fake_game();obj=payable(g,price=20,paid=0);g.ptr(g.player+0x278,0)
    native=g.read_ptr(obj+16);prefab=g.alloc();g.ptr(prefab+16,0x12345)
    g.runtime.class_name=lambda o:g.kinds.get(o,'Unknown')
    row=dict(uid=obj,native=native,prefab=prefab,prefab_native=0x12345,
        x=0.,y=1.,label='Lv.4',price=20,currency=0,_observed=10.)
    status=view_status();status['_upgrade_candidates']=(row,)
    return g,status,row


@pytest.mark.parametrize('locked,reason,state',[(False,21,'money'),(True,6,'tech'),(True,7,'tech'),
    (True,8,'hermit'),(True,1,'time'),(True,3,'region'),(True,15,'locked')])
def test_real_lock_reason_takes_precedence_over_ordinary_shortfall(monkeypatch,locked,reason,state):
    g,status,row=upgrade_case();query=Mock(return_value=(locked,reason))
    monkeypatch.setattr('advisor_reader.locked_query',query)
    service=UpgradeEligibility();out=service.read(g,g.runtime,status,[(1,g.player,1)],10.)
    assert len(out)==1 and out[0]['state']==state
    assert query.call_count==1
    for i in range(100):service.read(g,g.runtime,status,[(1,g.player,1)],10.1)
    assert query.call_count==1


def test_selected_payable_is_never_queried_for_a_new_native_lock(monkeypatch):
    g,status,row=upgrade_case();g.ptr(g.player+0x278,row['uid'])
    query=Mock();monkeypatch.setattr('advisor_reader.locked_query',query)
    cue,=UpgradeEligibility().read(g,g.runtime,status,[(1,g.player,1)],10.)
    assert cue['uid']==row['uid'] and cue['state']=='pending'
    query.assert_not_called()


def test_other_information_queries_cannot_raise_upgrade_native_call_rate(monkeypatch):
    g,status,row=upgrade_case();query=Mock(return_value=(False,21))
    monkeypatch.setattr('advisor_reader.locked_query',query)
    s=UpgradeEligibility();s.read(g,g.runtime,status,[(1,g.player,1)],10.)
    second=dict(row,uid=g.alloc());g.ptr(second['uid']+16,row['native']);status['_upgrade_candidates']=(row,second)
    for now in (10.15,10.3,10.6,10.9):s.read(g,g.runtime,status,[(1,g.player,1)],now)
    assert query.call_count==1
    s.read(g,g.runtime,status,[(1,g.player,1)],11.01);assert query.call_count==2


def test_stale_replaced_prefab_and_scene_changes_cannot_reuse_readiness(monkeypatch):
    g,status,row=upgrade_case();query=Mock(return_value=(False,21));monkeypatch.setattr('advisor_reader.locked_query',query)
    s=UpgradeEligibility();assert s.read(g,g.runtime,status,[(1,g.player,1)],10.)
    g.ptr(row['prefab']+16,0x65432)
    assert s.read(g,g.runtime,status,[(1,g.player,1)],10.1)==() and not s.cache
    g.ptr(row['prefab']+16,row['prefab_native']);g._scene_generation+=1
    assert s.read(g,g.runtime,status,[(1,g.player,1)],10.2)
    assert query.call_count==2
    assert s.read(g,g.runtime,status,[(1,g.player,1)],15.)==() and not s.cache


def test_free_spend_suppresses_false_money_cross_for_gems_and_coins(monkeypatch):
    g,status,row=upgrade_case();monkeypatch.setattr('advisor_reader.locked_query',lambda *a:(False,21))
    wallet=g.read_ptr(g.player+0xF0);klass=g.alloc();statics=g.alloc()
    g.kinds[wallet]='Wallet';g.schemas['Wallet']={'<InfiniteMoney>k__BackingField':0};g.ptr(wallet,klass);g.ptr(klass+0xB8,statics);g.put(statics,b'\1')
    for currency in (0,1):
        row['currency']=currency
        assert UpgradeEligibility().read(g,g.runtime,status,[(1,g.player,1)],10.)[0]['state']=='ready'


def test_upgrade_uses_real_treasury_only_for_coin_currency(monkeypatch):
    g,status,row=upgrade_case();monkeypatch.setattr('advisor_reader.locked_query',lambda *a:(False,21))
    bank=g.actor('Banker',0)[0];g.schemas['Banker']={'_stashedCoins':0xB0};g.integer(bank+0xB0,100)
    g._context_treasury_enabled=True;g._treasury_link=NS(bank=bank,bank_native=g.read_ptr(bank+16),scene=g.scene_identity())
    assert UpgradeEligibility().read(g,g.runtime,status,[(1,g.player,1)],10.)[0]['state']=='ready'
    row['currency']=1
    assert UpgradeEligibility().read(g,g.runtime,status,[(1,g.player,1)],10.)[0]['state']=='money'


def test_prefab_level_reads_actual_branch_rather_than_current_plus_one():
    g=fake_game();prefab=g.alloc();native=g.alloc();array=g.alloc();component=g.alloc();handle=g.alloc();obj=g.alloc()
    g.ptr(prefab+16,native);g.ptr(native+0x20,array);g.integer(native+0x30,1)
    g.put(array,struct.pack('<I4xQ',114,component));g.ptr(component+0x18,handle);g.ptr(handle,obj);g.ptr(obj+16,component)
    g.kinds[obj]='Tower';g.schemas['Tower']={'level':0x40};g.integer(obj+0x40,6)
    assert prefab_description(g,g.runtime,prefab)=='Lv.6'
    g.kinds[obj]='Castle';g.schemas['Castle']={'level':0x40}
    assert prefab_description(g,g.runtime,prefab)=='Lv.7'


def return_case():
    g=FakeGame(balances=((7,4,3),),limits=(35,));g.flags[26]=False;g._workshop_lock=threading.RLock()
    g.read_int=lambda at:35 if at==g.wallets[0]+0x54 else 0
    g.runtime.fields=lambda obj:{};g.runtime.managed=Mock()
    player=0x3000;wallet=g.wallets[0];bank=0xB0000;g.pointers[wallet+16]=wallet+1
    g.pointers[wallet+0x78]=player;g.pointers[bank+16]=bank+1
    quota=[5];g.core.Core_GetCapacityReturnRemaining=lambda i:quota[0]
    link=NS(bank=bank,bank_native=bank+1,purse_settled=Mock(return_value=True))
    def transfer(r,p,w,mode,target):
        assert mode==3 and not g.flags[25] and not g.flags[26]
        moved=min(target-g.balances[w][0],quota[0],4);quota[0]-=moved
        g.balances[w][0]+=moved;g.write_wallet(w);return moved
    link.transfer=Mock(side_effect=transfer)
    service=CapacityReturns.__new__(CapacityReturns);service.game=g;service.rows={};service.due=0;service.error=None
    service.scope=(g.pid,g._process_generation,g.scene_identity());service.remember(link,player,wallet)
    g._capacity_returns=service
    return g,service,link,quota


def test_closed_capacity_returns_only_confirmed_deposit_and_never_collects_overflow():
    g,s,link,quota=return_case();original=list(g.balances[g.wallets[0]])
    assert s.tick({},1.)==3 and g.balances[g.wallets[0]]==[10,*original[1:]] and quota[0]==2
    # New full-purse balance is not swept into a bank or reserve.
    g.balances[g.wallets[0]][0]=30;g.write_wallet(g.wallets[0])
    assert s.tick({},2.) is None and quota[0]==2 and link.transfer.call_count==1


@pytest.mark.parametrize('states',[{'free_spend':True},{'wallet_capacity':True},{'coin_protect':True},{'infinite_coins':True}])
def test_returns_pause_under_existing_money_modes(states):
    g,s,link,quota=return_case();s.tick(states,1.)
    link.transfer.assert_not_called();assert quota[0]==5


def test_scene_replacement_and_explicit_treasury_mode_discard_only_automatic_quota():
    for change in ('scene','treasury'):
        g,s,link,quota=return_case()
        if change=='scene':g.scene=('another',5)
        s.tick({'treasury_link':change=='treasury'},1.)
        assert not s.rows and quota[0]==5;link.transfer.assert_not_called()


@pytest.mark.parametrize('scale',[1.,1.5,2.])
def test_new_payment_graphics_have_no_prose_and_retained_items_remain_bounded(ui_root,scale):
    c=RetainedHUDCanvas(ui_root,width=1200,height=500);c._hud_layout_profile={'world_size':scale}
    row=dict(uid=1,x=0,y=2,price=20,paid=0,missing=2,currency=0,
        slots=((18,0.,2.5,.3125,2.8125),(19,.4,2.5,.7125,2.8125)),vertical=(1.875,15.))
    status=dict(payment_cues=(row,),cam_min_x=-10,cam_w=20,ground_fraction=.562)
    for _ in range(100):
        c.begin_frame();draw_payment_cues(c,status,1200,500,'Microsoft YaHei UI')
        for state in ('ready','money','tech','hermit'):
            draw_upgrade(c,dict(row,label='Lv.4',state=state,reason=6),300+100*len(state),100,'Microsoft YaHei UI',scale)
        c.end_frame()
    texts=[c.itemcget(i,'text') for i in c.find_all() if c.type(i)=='text' and c.itemcget(i,'state')!='hidden']
    assert '×2' in texts and not any('还缺' in t or '投币' in t for t in texts)
    assert len(c.find_all())<130 and len(c._upgrade_text_widths)<20
    c.destroy()
