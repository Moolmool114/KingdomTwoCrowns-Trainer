from types import SimpleNamespace as NS
from unittest.mock import Mock
import struct
import pytest
from feature_memory import clean_snapshot,restoration_mismatches
from workshop_state import CloudVisibility
from treasury_link import TreasuryLink
from workshop_runtime import WorkshopRuntime,WorkshopUnavailable

@pytest.mark.parametrize('raw',(b'',b'\x02',b'\x01\x00'))
def test_unreadable_static_switch_is_unknown_instead_of_closed(raw):
    r=NS(game=NS(),refresh_scene=lambda:None,static_switch_address=lambda code:1000,read=lambda *a:raw)
    with pytest.raises(WorkshopUnavailable):WorkshopRuntime.switch_state(r,'VIS_DISABLE_FOG')

@pytest.mark.parametrize('raw,expected',[(b'\0',False),(b'\1',True)])
def test_static_switch_confirmed_values_and_inverted_meaning(raw,expected):
    r=NS(game=NS(),refresh_scene=lambda:None,static_switch_address=lambda code:1000,read=lambda *a:raw)
    assert WorkshopRuntime.switch_state(r,'VIS_DISABLE_FOG') is expected
    assert WorkshopRuntime.switch_state(r,'VIS_COINBAG_TOGGLE') is not expected

def resource_bag(coins=6,gems=11,shades=3):
    wallet,bag,objects,array=1000,2000,3000,4000
    kinds=[0]*coins+[1]*gems+[4]*shades
    icons=[10000+i*100 for i in range(len(kinds))]
    ptrs={wallet+0x70:bag,bag+0x10:1,bag+0x60:objects,objects+0x10:array,bag+0x70:6000,bag+0x78:7000}
    ptrs.update({array+0x20+i*8:p for i,p in enumerate(icons)})
    values={objects+0x18:len(icons)};values.update({p+0x30:k for p,k in zip(icons,kinds)})
    link=TreasuryLink.__new__(TreasuryLink)
    link.game=NS(read_ptr=lambda p:ptrs.get(p,0),read_int=lambda p:values.get(p,0))
    maps={6000:{0:coins,1:gems,4:shades},7000:{}}
    link.map_values=lambda p:maps.get(p)
    return link,values,icons,maps

def test_other_real_currency_does_not_permanently_block_spill_recovery():
    link,_,_,maps=resource_bag()
    assert link.purse_settled(1000,6,11)
    assert link.purse_evidence['physical_currencies']=={'Coins':6,'Gems':11,'Shades':3}
    assert link.other_purse_units(1000)==3
    maps[7000][4]=1
    assert not link.purse_settled(1000,6,11)

def test_unknown_physical_currency_remains_unconfirmed():
    link,values,icons,_=resource_bag()
    values[icons[-1]+0x30]=999
    assert not link.purse_settled(1000,6,11)
    assert link.purse_evidence['reason']=='unknown_currency' and link.purse_evidence['unknown_currency']==999

def test_unreadable_currency_dictionary_header_is_not_an_empty_map():
    link=TreasuryLink.__new__(TreasuryLink)
    link.game=NS(read_ptr=lambda p:2000,read_int=lambda p:0,read_mem=lambda p,n:None)
    assert link.map_values(1000) is None

@pytest.mark.parametrize('stage',('header','array','kind'))
def test_purse_read_failures_never_claim_settled(stage):
    link,_,_,_=resource_bag()
    def read(address,size):
        if address==3016:return None if stage=='header' else struct.pack('<Qi',4000,1)
        if address==4032:return None if stage=='array' else struct.pack('<Q',10000)
        if address==10048:return None if stage=='kind' else struct.pack('<i',0)
        raise AssertionError((address,size))
    link.game.read_mem=read
    assert not link.purse_settled(1000,1,0)
    assert link.purse_evidence['reason'] in ('icon_list_unreadable','icon_currency_unreadable')

def test_treasury_diagnostic_export_uses_cached_purse_evidence_without_reads():
    from runtime_diagnostics import RuntimeDiagnostics
    evidence={'reason':'presentation_not_settled','physical_currencies':{'Coins':6,'Shades':3}}
    g=NS(h_process=1,_treasury_link=NS(purse_evidence=evidence))
    owner=NS(hooker=g,cheat_states={'treasury_link':True})
    diary=RuntimeDiagnostics();assert diary.sample(owner,True,None,100.)
    assert diary.last_gameplay['treasury']['purse']==evidence
    evidence['reason']='changed'
    assert diary.last_gameplay['treasury']['purse']['reason']=='presentation_not_settled'

@pytest.mark.parametrize('other',range(0,35,4))
def test_refill_budget_reserves_all_other_physical_currency(monkeypatch,other):
    from test_treasury_refill_stock_r45 import treasury
    link,runtime,clock,calls,amounts,shows=treasury(monkeypatch,3,0)
    link.other_purse_units=lambda w:other
    link.game.wallet_currency=lambda w,c=0:amounts[w] if c==0 else 11
    link.tick(runtime,{})
    assert amounts[10000]<=max(3,min(10,35-11-other,7))

def test_final_snapshot_detects_a_later_mutual_exclusion():
    snapshot=clean_snapshot({'cheats':{'free_spend':True,'treasury_link':True}})
    configs=[{'id':'free_spend'},{'id':'treasury_link'}]
    assert restoration_mismatches(snapshot,configs,{'free_spend':False,'treasury_link':True},(),{},())==['free_spend']

def test_full_restore_does_not_claim_conflicting_saved_switches_both_restored(tmp_path,monkeypatch):
    from test_stamina_transition_r72 import memory_app
    app,_,pending,step=memory_app(tmp_path,monkeypatch)
    app._feature_configs.append({'id':'treasury_link'})
    app.cheat_states.update(free_spend=False,treasury_link=False)
    app._workshop_jobs=[]
    def toggle(key,**kwargs):
        app.cheat_states[key]=True
        if key=='treasury_link':app.cheat_states['free_spend']=False
        return True
    app.toggle_cheat=Mock(side_effect=toggle)
    app.restore_feature_snapshot({'cheats':{'free_spend':True,'treasury_link':True}})
    step(.31);step(.46);step(.61)
    assert not pending and app._memory_restore_failures==['free_spend']
    assert app.hooker._runtime_diagnostics.events[-1]['complete'] is False
    assert app.toggle_cheat.call_count==2

def test_snapshot_ignores_actions_and_independent_preferences_and_checks_unknown():
    snapshot=clean_snapshot({'cheats':{'preserve_camps':True,'mouse_pointer':True,'remote_bow':True,'full_gems':True,'god_mode':True},'workshop':{'VIS_DISABLE_FOG':True}})
    configs=[{'id':k} for k in ('preserve_camps','mouse_pointer','remote_bow','god_mode')]+[{'id':'full_gems','action_currency':1}]
    assert restoration_mismatches(snapshot,configs,{'god_mode':True},('god_mode',),{'VIS_DISABLE_FOG':False},('VIS_DISABLE_FOG',))==['god_mode','VIS_DISABLE_FOG']

@pytest.mark.parametrize('read_fails',[False,True])
def test_cloud_restore_keeps_unconfirmed_journal_and_retries(read_fails):
    values={101:1};broken=[True]
    def read(address,size):
        if broken[0] and read_fails:return None
        return struct.pack('<Q',9) if size==8 else bytes([values[address]])
    def write(address,value):
        if broken[0]:return False
        values[address]=value;return True
    guard=CloudVisibility(NS(game=NS(read_mem=read,write_byte=write)))
    guard.records={100:(9,1,0)};guard.owned=True
    with pytest.raises(RuntimeError):guard.restore()
    assert guard.records and guard.owned and values[101]==1
    broken[0]=False
    assert guard.restore()==1 and not guard.records and values[101]==0

def test_cloud_close_keeps_ownership_if_static_restore_does_not_apply():
    g=NS(read_byte=lambda p:1,write_byte=lambda p,v:False)
    guard=CloudVisibility(NS(game=g,static_switch_address=lambda key:1000))
    guard.owned=True;guard.original=False
    with pytest.raises(RuntimeError):guard.close()
    assert guard.owned
