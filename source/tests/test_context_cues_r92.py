"""Currencies, optional reads, retained pixel text, split views and fold state."""
import copy
import struct
import tkinter as tk
import tkinter.font as tf
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest

from context_hud import ContextCues,shortage,draw_payment_cues
from citizen_labels import draw_citizen_label
from hud_layout import world_transform
from hud_support import RetainedHUDCanvas
from hud_viewports import viewport_status
from general_sections import GeneralSections,fold_card
from mount_cooldown import MountCooldowns,set_mount_cooldown
from test_npc_sources_r42 import Memory
from test_split_hud import snapshot


@pytest.mark.parametrize('price,paid,available,result',[(16,0,14,2),(16,12,2,2),(16,12,4,0),(4,1,0,3),
    (1,0,0,1),(1,1,0,0),(4,0,None,None),(4,5,0,None),(0,0,0,None),(17,0,0,17),
    (18,0,16,2),(20,15,3,2),(40,10,28,2),(100001,0,0,None)])
def test_shortage_uses_remaining_payment_and_unknown_is_not_zero(price,paid,available,result):
    assert shortage(price,paid,available)==result
    assert shortage(price,paid,available,free=True)==0


def fake_game():
    g=Memory();g.runtime.refresh_scene=lambda:None
    g.scene_identity=lambda:(g.managers,g.kingdom,1,g.player,2,3,4)
    g.is_gameplay_ready=lambda:True
    g.schemas.setdefault('Player',{}).update({'<selectedPayable>k__BackingField':0x278,'_payState':0x194,'_floatingCurrency':0x1A0,'<wallet>k__BackingField':0xF0,'hasLocalAuthority':0x220})
    g.put(g.player+0x220,b'\1');g.integer(g.player+0x194,2)
    g.wallet_currency=lambda wallet,currency=0:2
    g.get_transform_position=lambda p:(g.x[p],2.,0.) if p in g.x else None
    return g


def payable(g,currency=0,price=16,paid=12):
    obj=g.actor('WorkableBuilding',0)[0]
    g.schemas['WorkableBuilding']={'price':0x20,'_currency':0x28,'passengerUpgrades':0x180,'_currencyIndicatorContainer':0xE8}
    g.integer(obj+0x20,price);g.integer(obj+0x28,currency)
    g.ptr(g.player+0x278,obj);g.ptr(g.player+0xF0,g.alloc())
    floating=g.listing([g.alloc() for _ in range(paid)])
    g.schemas['List`1']={'_size':0x18};g.ptr(g.player+0x1A0,floating)
    return obj


def view_status():
    return dict(views=[dict(player=1,cam_min_x=-20,cam_max_x=20)],cam_w=40,cam_min_x=-20,ground_fraction=.562)


@pytest.mark.parametrize('currency',[0,1])
def test_payment_reader_separates_gems_and_coins_and_keeps_partial_payment(currency,monkeypatch):
    g=fake_game();p=payable(g,currency)
    monkeypatch.setattr('context_hud.native_site',lambda g,obj:g.identity(obj))
    rows=ContextCues().read(g,view_status(),payment=True,now=1.)['payment_cues']
    assert len(rows)==1 and rows[0]['missing']==2 and rows[0]['currency']==currency
    assert rows[0]['paid']==12 and rows[0]['uid']==p


@pytest.mark.parametrize('state',[3,7])
def test_completed_and_cancelled_payments_hide_cue(state,monkeypatch):
    g=fake_game();payable(g);g.integer(g.player+0x194,state)
    monkeypatch.setattr('context_hud.native_site',lambda g,obj:g.identity(obj))
    assert not ContextCues().read(g,view_status(),payment=True,now=1.)['payment_cues']


def test_off_zero_game_access_and_no_cache_growth():
    class Bomb:
        def __getattribute__(self,key):raise AssertionError(key)
    cues=ContextCues()
    for _ in range(100):assert cues.read(Bomb(),{},False,False)=={}
    assert not cues.last and cues.metrics['passes']==0


def test_warm_read_throttle_and_scene_change_remove_old_cues(monkeypatch):
    g=fake_game();payable(g);monkeypatch.setattr('context_hud.native_site',lambda g,obj:g.identity(obj))
    s=ContextCues();s.read(g,view_status(),payment=True,now=1.)
    reads=g.reads
    for i in range(100):s.read(g,view_status(),payment=True,now=1.01)
    assert g.reads==reads
    g._scene_generation+=1;g.ptr(g.player+0x278,0)
    assert not s.read(g,view_status(),payment=True,now=1.02)['payment_cues']
    assert not s.last['payment_cues']


def test_hermit_uses_actual_upgrade_tags_not_theme_or_level(monkeypatch):
    g=fake_game();obj=payable(g);g.payables([obj]);up=g.alloc('PassengerUpgrade')
    g.ptr(g.player+0x278,0)  # Original payment UI is closed during the hermit cue.
    g.schemas['PassengerUpgrade']={'tag':0x10,'prefab':0x18}
    g.ptr(up+0x10,0x1234);g.ptr(up+0x18,g.alloc())
    g.ptr(obj+0x180,g.array([up]));g.kinds[g.read_ptr(obj+0x180)]='PassengerUpgrade[]'
    monkeypatch.setattr('context_hud.native_site',lambda g,obj:g.identity(obj))
    monkeypatch.setattr('context_hud.managed_string',lambda g,p:'BallistaHermit')
    s=ContextCues();rows=s.read(g,view_status(),hermit=True,now=1.)['hermit_cues']
    assert len(rows)==1 and rows[0]['names']==('弩炮隐士',)
    g.ptr(obj+0x180,0)
    assert not s.read(g,view_status(),hermit=True,now=1.2)['hermit_cues']


def test_split_cues_stay_on_corresponding_local_view():
    s=snapshot();s['payment_cues']=[dict(player=1,x=0),dict(player=2,x=100)]
    s['hermit_cues']=[dict(x=0),dict(x=100)]
    for v in s['views']:
        out=viewport_status(s,v)
        assert out['payment_cues']==(dict(player=v['player'],x=v['player_x']),)
        assert out['hermit_cues']==(dict(x=v['player_x']),)


@pytest.mark.parametrize('currency',[0,1])
def test_native_free_rule_suppresses_warning_for_both_currency_types(currency,monkeypatch):
    g=fake_game();payable(g,currency);monkeypatch.setattr('context_hud.native_site',lambda g,obj:g.identity(obj))
    wallet=g.read_ptr(g.player+0xF0);klass=g.alloc();static=g.alloc()
    g.kinds[wallet]='Wallet';g.schemas['Wallet']={'<InfiniteMoney>k__BackingField':0};g.ptr(wallet,klass);g.ptr(klass+0xB8,static);g.put(static,b'\1')
    assert not ContextCues().read(g,view_status(),payment=True,now=1.)['payment_cues']


def test_treasury_is_available_for_payment_only_after_it_credits_purse(monkeypatch):
    g=fake_game();p=payable(g);monkeypatch.setattr('context_hud.native_site',lambda g,obj:g.identity(obj))
    bank=g.actor('Banker',0)[0];g.schemas['Banker']={'_stashedCoins':0xB0};g.integer(bank+0xB0,100)
    g._context_treasury_enabled=True;g._treasury_link=NS(bank=bank,bank_native=g.read_ptr(bank+16),scene=g.scene_identity())
    service=ContextCues()
    assert service.read(g,view_status(),payment=True,now=1.)['payment_cues'][0]['missing']==2
    g.wallet_currency=lambda wallet,currency:4 if currency==0 else 2
    assert not service.read(g,view_status(),payment=True,now=1.2)['payment_cues']
    g.integer(p+0x28,1)
    assert service.read(g,view_status(),payment=True,now=1.4)['payment_cues'][0]['missing']==2


@pytest.mark.parametrize('dpi',[1.,1.25,1.5,2.])
@pytest.mark.parametrize('scale',[.75,1.,1.25,1.7])
def test_red_runs_use_retained_actual_pixel_font_and_world_scale(ui_root,dpi,scale):
    old=ui_root.tk.call('tk','scaling');ui_root.tk.call('tk','scaling',dpi)
    canvas=RetainedHUDCanvas(ui_root,width=1200,height=90)
    try:
        canvas._hud_card_transform=world_transform(500,40,scale)
        label='[弓箭手 ×12] 12/12 (持币:123)'
        draw_citizen_label(canvas,500,40,label,'#80DEEA',('Arial',8),True)
        canvas._flush_mutations();items=[i for i in canvas.find_all() if canvas.itemcget(i,'state')!='hidden']
        assert ''.join(canvas.itemcget(i,'text') for i in items)==label
        actual=tf.Font(root=canvas,font=canvas.itemcget(items[0],'font'))
        xs=[canvas.coords(i)[0] for i in items]
        assert abs(xs[1]-xs[0]-actual.measure(canvas.itemcget(items[0],'text')))<=.01
        assert abs(xs[2]-xs[1]-actual.measure('123'))<=.01
    finally:canvas.destroy();ui_root.tk.call('tk','scaling',old)


def test_folding_never_invokes_functions_and_restores_original_widget_order(ui_root):
    prefs={};owner=NS(_load_user_preferences=lambda:copy.deepcopy(prefs),_save_user_preferences=lambda d:prefs.update(d))
    outer=tk.Frame(ui_root);c=tk.Canvas(outer);c.pack();bar=tk.Scrollbar(outer)
    card=tk.Frame(c);card.pack();header=tk.Frame(card);header.pack();tk.Label(header,text='HUD').pack()
    controls=[tk.Button(card,text=str(i),command=Mock()) for i in range(4)]
    for w in controls:w.pack(fill='x',padx=7)
    groups=GeneralSections(owner,outer,c,bar);fold_card(groups,'hud','HUD',card)
    order=tuple(card.pack_slaves());groups.set('hud',True)
    assert tuple(card.pack_slaves())==(header,)
    groups.visibility(controls[1],False);groups.set('hud',False)
    assert tuple(card.pack_slaves())==tuple(w for w in order if w is not controls[1])
    groups.visibility(controls[1],True);assert tuple(card.pack_slaves())==order
    assert prefs['general_collapsed']==[]
    outer.destroy()


def mounted():
    g=fake_game();s=g.actor('Steed',0)[0];g.ptr(g.player+0x1B8,s)
    g.schemas['Steed']={'steedAbilities':0x400}
    a=g.actor('SummonGhostSteedAbility',0)[0];g.ptr(a,g.alloc())
    g.schemas['SummonGhostSteedAbility']={'_cooldown':0x2C,'_steed':0x38,'_rider':0x40,'_nextActivationTime':0x54}
    g.ptr(a+0x38,s);g.ptr(a+0x40,g.player);g.put(a+0x2C,struct.pack('<f',12.));g.put(a+0x54,struct.pack('<f',100.))
    g.put(a+0x50,b'\1');g.ptr(a+0xB8,0x987654);g.ptr(s+0x400,g.array([a]))
    g.write_mem=lambda p,data:g.put(p,data) or True;g.write_float=lambda p,v:g.write_mem(p,struct.pack('<f',v))
    g.core=NS(Core_SetCheat=Mock(return_value=1))
    return g,s,a


def test_summon_cooldown_restores_and_never_changes_active_ghosts_or_lifespan():
    g,s,a=mounted();old=g.read_mem(a+0x50,0x70)
    assert set_mount_cooldown(g,True)
    assert g.read_mem(a+0x2C,4)==b'\0'*4 and g.read_mem(a+0x54,4)==b'\0'*4
    assert g.read_mem(a+0x50,4)==old[:4] and g.read_ptr(a+0xB8)==0x987654
    assert set_mount_cooldown(g,False)
    assert g.read_mem(a+0x2C,4)==struct.pack('<f',12.)
    assert not g._mount_cooldown.enabled and not g._mount_cooldown.records
    reads=g.reads;g._mount_cooldown.refresh();assert g.reads==reads


def test_mount_swap_restores_previous_ability_and_process_change_discards_old_ownership():
    g,s,a=mounted();service=MountCooldowns(g);service.set_enabled(True)
    g.ptr(g.player+0x1B8,0);service.refresh(now=service.due+.1)
    assert g.read_mem(a+0x2C,4)==struct.pack('<f',12.) and not service.records
    g.ptr(g.player+0x1B8,s);service.refresh(now=service.due+.1)
    g._process_generation+=1
    service.close();assert not service.records


def test_failed_native_hook_rolls_back_supplement():
    g,s,a=mounted();g.core.Core_SetCheat.return_value=0
    assert set_mount_cooldown(g,True) is False
    assert g.read_mem(a+0x2C,4)==struct.pack('<f',12.) and not g._mount_cooldown.enabled


def test_concurrent_maintenance_cannot_reapply_after_switch_off():
    from concurrent.futures import ThreadPoolExecutor
    g,s,a=mounted();service=MountCooldowns(g);service.set_enabled(True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending=[pool.submit(service.refresh,service.due+1) for _ in range(20)]
        pool.submit(service.close).result()
        for job in pending:job.result()
    assert not service.enabled and not service.records
    assert g.read_mem(a+0x2C,4)==struct.pack('<f',12.)


def test_hidden_local_player_is_not_modified():
    g,s,a=mounted();native=g.read_ptr(g.player+0x10);g.put(g.read_ptr(native+0x20)+0x47,b'\0')
    service=MountCooldowns(g);service.set_enabled(True)
    assert not service.records and g.read_mem(a+0x2C,4)==struct.pack('<f',12.)


def test_index_updates_collapsed_scrollregion_before_positioning(ui_root):
    owner=NS(_load_user_preferences=lambda:{},_save_user_preferences=Mock())
    outer=tk.Frame(ui_root);outer.pack();canvas=tk.Canvas(outer,width=400,height=180);canvas.pack();bar=tk.Scrollbar(outer)
    content=tk.Frame(canvas);canvas.create_window(0,0,anchor='nw',window=content)
    card=tk.Frame(content);card.pack();head=tk.Label(card,text='HUD');head.pack()
    spacer=tk.Frame(card,width=360,height=800);spacer.pack()
    target=tk.Frame(card);target.pack();tk.Label(target,text='地图').pack();tk.Frame(target,width=360,height=400).pack()
    groups=GeneralSections(owner,outer,canvas,bar);fold_card(groups,'hud','HUD',card);fold_card(groups,'map','地图',target)
    groups.all(True);ui_root.update_idletasks();canvas.configure(scrollregion=canvas.bbox('all'))
    groups.jump('map')
    assert not groups.groups['hud']['collapsed'] and not groups.groups['map']['collapsed']
    assert canvas.canvasy(0)>500
    outer.destroy()


def test_high_cost_visual_has_bounded_items_and_exact_shortage(ui_root):
    canvas=RetainedHUDCanvas(ui_root,width=1920,height=1080)
    try:
        state=view_status()
        state['payment_cues']=[dict(price=100000,paid=99990,available=8,missing=2,currency=0,
            slots=((99998,0.,2.5,.3125,2.8125),(99999,.4,2.5,.7125,2.8125)),vertical=(1.875,15.))]
        draw_payment_cues(canvas,state,1920,1080,'Arial');canvas._flush_mutations()
        assert len(canvas.find_all())<=34
        assert any(canvas.type(i)=='text' and '2' in canvas.itemcget(i,'text') for i in canvas.find_all())
    finally:canvas.destroy()
