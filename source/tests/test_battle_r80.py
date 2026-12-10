import copy
import struct
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest

from battle_facts import BattleCounters,STAT_IDS,retreat_summary,roster_snapshot
from campaign_journal import CampaignJournal
from test_campaign_r77 import identity,context,status


def phase(now,count=1,retreating=None):
    return dict(verified=True,dangerous=True,daytime=False,retreat_verified=True,
        active_enemies=count,retreating=count if retreating is None else retreating,retreat_sample_at=now)


@pytest.mark.parametrize('daytime',[True,False])
def test_retreating_living_army_finishes_report_and_does_not_repeat(tmp_path,daytime):
    j=CampaignJournal(tmp_path/'journal');ctx=dict(context(),battle_phase=dict(phase(0),daytime=daytime))
    data=status()
    for n in range(7):
        ctx['battle_phase']=dict(phase(n),daytime=daytime)
        j.update(identity(),ctx,data,battle=True,now=n)
    assert j.completed['row']['result']=='敌群撤退'
    assert j.completion_serial==1 and j.active is None
    for n in range(7,30):
        ctx['battle_phase']=dict(phase(n),daytime=daytime)
        j.update(identity(),ctx,data,battle=True,now=n)
    assert j.completion_serial==1 and j.active is None
    ctx['battle_phase']=phase(30,1,0)
    j.update(identity(),ctx,data,battle=True,now=30)
    assert j.active


def test_retreat_must_cover_all_global_enemies_and_reset_if_enemy_reengages(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0,2,1));data=status(((5.,False),(8.,False)))
    for n in range(8):
        ctx['battle_phase']=phase(n,2,1);j.update(identity(),ctx,data,battle=True,now=n)
    assert j.completed is None
    for n in range(8,12):
        ctx['battle_phase']=phase(n,2);j.update(identity(),ctx,data,battle=True,now=n)
    ctx['battle_phase']=phase(12,2,1);j.update(identity(),ctx,data,battle=True,now=12)
    for n in range(13,18):
        ctx['battle_phase']=phase(n,2);j.update(identity(),ctx,data,battle=True,now=n)
    assert j.completed is None
    ctx['battle_phase']=phase(18,2);j.update(identity(),ctx,data,battle=True,now=18)
    assert j.completed


def test_stale_retreat_flags_and_paused_game_do_not_finish(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0));data=status()
    for n in range(10):j.update(identity(),ctx,data,battle=True,now=n)
    assert j.completed is None
    for n in range(10,20):
        ctx['battle_phase']=phase(n);ctx['paused']=True;j.update(identity(),ctx,data,battle=True,now=n)
    assert j.completed is None


def test_hidden_global_retreating_army_can_end_observed_battle(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0));j.update(identity(),ctx,status(),battle=True,now=0)
    outside=status(((80.,False),))
    for n in range(1,8):
        ctx['battle_phase']=phase(n);j.update(identity(),ctx,outside,battle=True,now=n)
    assert j.completed['row']['result']=='敌群撤退'


def test_motion_batch_must_match_current_scene_and_global_active_list():
    game=NS(pid=7,module_base=8,_process_generation=9,_scene_generation=10)
    data=status()
    rows=[dict(uid=1,native=2,x=5.,wave=1,retreat=True)]
    game._map_enemy_motion=dict(scope=(7,8,9,10,11,12),time=2.,rows=rows)
    assert retreat_summary(game,data,now=2.5)['retreating']==1
    assert retreat_summary(game,data,now=4)=={}
    game._scene_generation=99;assert retreat_summary(game,data,now=2.5)=={}
    game._scene_generation=10;game._map_enemy_motion['rows']=rows+rows
    assert retreat_summary(game,status(((5.,False),(5.,False))),now=2.5)=={}


def test_current_map_summary_uses_constant_time_even_for_large_army():
    class PublishedRows(list):
        def __iter__(self):raise AssertionError('published batch was traversed again')
    game=NS(pid=7,module_base=8,_process_generation=9,_scene_generation=10)
    game._map_enemy_motion=dict(scope=(7,8,9,10,11),time=1.,rows=PublishedRows([None]*8192),retreating=8192)
    data=status(((5.,False),)*8192)
    assert retreat_summary(game,data,now=1.1)['retreating']==8192
    assert retreat_summary(game,data,now=3)=={}


def test_producer_retreat_count_keeps_existing_damage_identity_dedup(monkeypatch):
    import entity_hud as hud
    rows=[dict(obj=i,native=i+100,boss=False,kind=0,damage=4,retreat=True,wave=1) for i in (1,2)]
    game=NS(_get_workshop_runtime=lambda:None,get_transform_x=lambda obj:float(obj))
    monkeypatch.setattr(hud,'enemy_snapshot',lambda *a:dict(scope=(7,8,9,10),time=1.,records=rows))
    monkeypatch.setattr(hud,'damage_info',lambda *a:True)
    assert hud.map_enemy_positions(game,0,0,(-100,100))==((1.,False),)
    assert game._map_enemy_motion['retreating']==1 and len(game._map_enemy_motion['rows'])==1


def counts(at,**values):return dict(verified=True,at=at,values=values)


def test_native_cumulative_counts_delta_survives_missing_sample_and_persistence(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0),battle_counts=counts(0,enemy_kills=100,dogs_lost=2))
    j.update(identity(),ctx,status(()),battle=True,now=0)
    for n in range(1,8):
        ctx['battle_phase']=phase(n)
        ctx['battle_counts']=None if n==3 else counts(n,enemy_kills=100+n,dogs_lost=3)
        j.update(identity(),ctx,status(),battle=True,now=n)
    row=j.completed['row'];assert row['counters']['enemy_kills']==6 and row['counters']['dogs_lost']==1
    assert not any(k.startswith('_') for k in row)
    data,rev=j.prepared(now=30,force=True);j.write(data,rev)
    loaded=CampaignJournal(j.path)
    assert loaded.data['saves'][identity()['key']]['battles'][0]['counters']==row['counters']


def test_counter_reset_is_unknown_not_a_negative_loss(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0),battle_counts=counts(0,enemy_kills=100))
    j.update(identity(),ctx,status(()),battle=True,now=0)
    for n in range(1,8):
        ctx['battle_phase']=phase(n);ctx['battle_counts']=counts(n,enemy_kills=0 if n==3 else 101+n)
        j.update(identity(),ctx,status(),battle=True,now=n)
    assert j.completed['row']['counters']['enemy_kills'] is None


def test_missing_counter_feed_does_not_manufacture_zero(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0))
    for n in range(8):
        ctx['battle_phase']=phase(n);j.update(identity(),ctx,status(),battle=True,now=n)
    assert 'counters' not in j.completed['row']


def test_stats_reader_uses_one_array_and_no_game_calls(monkeypatch):
    from battle_facts import BattleCounters
    values=[0.]*203;values[9]=153.;values[170]=7.
    memory={332:400,424:203}
    game=NS(get_managers_inst=lambda:1,read_ptr=lambda at:memory.get(at,0),read_int=lambda at:memory.get(at,0),
        read_mem=Mock(return_value=struct.pack('<203f',*values)))
    runtime=NS(class_name=lambda obj:{300:'Stats',400:'Single[]'}.get(obj,''),fields=lambda obj:{'_newStats':0x20})
    monkeypatch.setattr('advisor_reader.pointer',lambda *a:300)
    reader=BattleCounters();first=reader.read(game,runtime,lambda _:True,now=1)
    assert first['values']['enemy_kills']==153 and first['values']['shields_bought']==7
    assert game.read_mem.call_count==1
    for n in range(30):assert reader.read(game,runtime,lambda _:True,now=1.1) is first
    assert game.read_mem.call_count==1


def test_unverified_counter_layout_does_no_memory_batch_read():
    game=NS(read_mem=Mock())
    assert BattleCounters().read(game,object(),lambda _:False,now=1) is None
    game.read_mem.assert_not_called()


def test_roster_reuses_completed_scoped_tally_without_memory_reads():
    game=NS(pid=7,_process_generation=8,_scene_generation=9,read_mem=Mock())
    game._hud_role_tally=NS(scope=(7,8,9,123),observed=1.,complete=True,counts={'archer':20,'citizen':2})
    row=roster_snapshot(game,now=2)
    assert row['values']['archer']==20 and row['values']['worker']==0
    game.read_mem.assert_not_called()
    game._scene_generation=10;assert roster_snapshot(game,now=2) is None
    game._scene_generation=9;assert roster_snapshot(game,now=5) is None
    game._hud_role_tally.complete=False;assert roster_snapshot(game,now=2) is None


def test_original_roster_counts_survive_large_tally_but_battle_metadata_is_incomplete():
    from hud_support import RoleTally
    state={'end':2049}
    game=NS(pid=1,read_ptr=lambda at:9000 if at==100+0x18 else 0,
        read_int=lambda at:state['end'],read_mem=lambda at,n:struct.pack('<iiQ',-1,0,0)*(n//16))
    tally=RoleTally();assert tally.read(game,100,now=1)=={}
    assert tally.complete is False and tally.observed is None and tally.countLimit==2048
    state['end']=0;assert tally.read(game,100,now=3)=={}
    assert tally.complete is True and tally.observed==3


def test_roster_journal_records_strength_changes_without_calling_them_losses(tmp_path):
    j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0))
    for n in range(8):
        ctx['battle_phase']=phase(n)
        ctx['battle_roster']=counts(n,archer=20-n,worker=10+n)
        j.update(identity(),ctx,status(),battle=True,now=n)
    row=j.completed['row']
    assert row['roster']['start']=={'archer':20,'worker':10}
    assert row['roster']['end']=={'archer':15,'worker':15}
    assert row['roster']['change']=={'archer':-5,'worker':5}
    assert not any(k in row for k in ('dead','casualties'))
    data,rev=j.prepared(now=30,force=True);j.write(data,rev)
    loaded=CampaignJournal(j.path)
    assert loaded.data['saves'][identity()['key']]['battles'][0]['roster']==row['roster']


def ev(seq,kind,**kw):
    return dict(seq=seq,epoch=77,kind=kind,amount=1,flags=16,actor=100,actor_native=200,
        actor_name='Archer(Clone)',**kw)


def test_confirmed_hit_children_commit_after_callback_and_deduplicate():
    from battle_events import BattleEvents
    reader=BattleEvents()
    begin=ev(1,1);begin['amount']=3
    demote=ev(2,2,cause_hit_seq=1,other_native=210);demote['flags']=1|16
    item=ev(3,4,cause_hit_seq=1,other_name='Bow(Clone)');item['flags']=1|16
    coin=ev(4,5,cause_hit_seq=1);coin.update(flags=1|16,amount=2)
    end=ev(5,8,cause_hit_seq=1)
    reader.consume([begin,demote,item,coin],77)
    assert not reader.totals['demoted'] and not reader.totals['equipment_dropped']
    reader.consume([end],77)
    assert reader.totals['harmed']=={'archer':1} and reader.totals['damage']=={'archer':3}
    assert reader.totals['demoted']=={'archer':1}
    assert reader.totals['equipment_dropped']=={'bow':1} and reader.totals['currency_dropped']=={'coin':2}
    reader.consume([begin,demote,item,coin,end],77)
    assert reader.totals['demoted']=={'archer':1}


def test_uncommitted_missing_or_wrong_actor_hit_end_never_makes_losses():
    from battle_events import BattleEvents
    reader=BattleEvents();reader.consume([ev(1,1),ev(2,2,cause_hit_seq=1)],77)
    end=ev(3,8,cause_hit_seq=1);end['actor_native']=999
    reader.consume([end],77)
    reader.consume([ev(4,2),ev(5,4,other_name='Bow'),ev(6,5)],77)
    assert not reader.totals['demoted'] and not reader.totals['equipment_dropped']


def test_capture_chain_keeps_original_role_and_excludes_noncombat_demotion():
    from battle_events import BattleEvents
    reader=BattleEvents();chain=ev(1,2,other_native=210);chain['flags']=16|32
    capture=ev(2,7);capture.update(actor_native=210,actor_name='Peasant(Clone)')
    capture['flags']=16|64
    offering=ev(3,2);offering['actor_name']='Archer(Clone)'
    reader.consume([chain,capture,offering],77)
    assert reader.totals['captured']=={'archer':1} and reader.totals['demoted']=={'archer':1}


def test_native_squid_capture_original_actor_and_final_beggar_use_same_chain():
    from battle_events import BattleEvents
    reader=BattleEvents();first=ev(1,2,other_native=210);first.update(flags=16|32,actor_name='Knight(Clone)')
    second=ev(2,2,other_native=220);second.update(flags=16|32,actor_native=210,actor_name='Peasant(Clone)')
    capture=ev(3,7,other_native=220);capture.update(flags=16|64,actor_name='Knight(Clone)')
    reader.consume([first,second,capture],77)
    assert reader.totals['captured']=={'knight':1} and reader.totals['demoted']=={'knight':1}
    assert reader.diagnostics['capture_drops_untracked']==1


def test_player_carry_is_not_capture_and_enemy_loot_is_distinct_from_drops():
    from battle_events import BattleEvents
    reader=BattleEvents();player=ev(1,7);player['actor_name']='HermitBaker(Clone)'
    loot=ev(2,9);loot.update(flags=16|64,actor_name='Coin(Clone)',source_name='TrollWeak(Clone)')
    reader.consume([player,loot],77)
    assert not reader.totals['captured'] and reader.totals['looted']=={'coin':1}
    assert not reader.totals['currency_dropped']


def test_native_death_is_not_inferred_from_demotion_or_enemy_disappearance():
    from battle_events import BattleEvents
    reader=BattleEvents();reader.consume([ev(1,3),ev(2,6,other_name='OilBarrel(Clone)')],77)
    enemy=ev(3,3);enemy['actor_name']='GreedArcher(Clone)'
    reader.consume([enemy],77,hints={200:'archer'})
    assert reader.totals['dead']=={'archer':1} and reader.totals['projectiles']=={'oil':1}


def test_replaced_professional_old_object_death_is_not_a_citizen_death():
    from battle_events import BattleEvents
    reader=BattleEvents()
    demote=ev(2,2,cause_hit_seq=1,other_native=210);demote['flags']=1|16
    reader.consume([ev(1,1),demote,ev(3,8,cause_hit_seq=1),ev(4,3,cause_hit_seq=1)],77)
    assert reader.totals['demoted']=={'archer':1} and not reader.totals['dead']
    # A later pooled unit receives its own new hit context.
    reader.consume([ev(5,1),ev(6,8,cause_hit_seq=5),ev(7,3,cause_hit_seq=5)],77)
    assert reader.totals['dead']=={'archer':1}


def test_event_scope_sequence_gaps_and_context_limit_are_bounded():
    from battle_events import BattleEvents,MAX_CONTEXTS
    reader=BattleEvents();reader.consume([ev(2,1)],77,lost=4)
    assert reader.diagnostics['gaps']==1 and reader.diagnostics['lost']==4
    wrong=ev(3,3);wrong['epoch']=66;reader.consume([wrong],77)
    assert not reader.totals['dead']
    reader.consume([ev(n,1) for n in range(3,MAX_CONTEXTS+6)],77)
    assert len(reader.hits)==MAX_CONTEXTS and reader.diagnostics['contexts_lost']==4
    reader.consume([],88)
    assert reader.sequence==0 and not reader.hits and not reader.totals['dead']


def test_event_role_hint_can_use_original_cached_native_go():
    from battle_events import BattleEvents
    reader=BattleEvents();e=ev(1,3);e['actor_name']='CustomUnitPrefab'
    reader.consume([e],77,hints={200:'ninja'})
    assert reader.totals['dead']=={'ninja':1}


def test_native_ring_reader_never_configures_while_disabled():
    from battle_events import BattleObserverReader
    core=NS(Core_BattleObserverConfigure=Mock(),Core_BattleObserverDrain=Mock())
    reader=BattleObserverReader();assert reader.read(NS(core=core),now=1) is None
    core.Core_BattleObserverConfigure.assert_not_called();core.Core_BattleObserverDrain.assert_not_called()


def test_native_event_journal_delta_and_persistence(tmp_path):
    from battle_events import BattleEvents
    stream=BattleEvents();j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0))
    stream.consume([],77);ctx['battle_events']=stream.snapshot(0)
    j.update(identity(),ctx,status(()),battle=True,now=0)
    for n in range(1,8):
        stream.consume([ev(n,3)],77)
        ctx['battle_phase']=phase(n);ctx['battle_events']=stream.snapshot(n)
        j.update(identity(),ctx,status(),battle=True,now=n)
    row=j.completed['row'];assert row['events']['dead']=={'archer':6}
    assert row['events']['coverage']['gaps']==0
    data,rev=j.prepared(now=30,force=True);j.write(data,rev)
    assert CampaignJournal(j.path).data['saves'][identity()['key']]['battles'][0]['events']==row['events']


def test_native_reader_cache_scope_and_disable_use_64bit_epoch():
    import ctypes
    from battle_events import BattleObserverReader,NativeEvent
    state={'epoch':0,'configure':[],'drains':0}
    def configure(enabled,epoch):
        state['configure'].append((enabled,epoch));state['epoch']=epoch;return 1
    def drain(raw,capacity,info,info_count):
        state['drains']+=1
        batch=ctypes.cast(raw,ctypes.POINTER(NativeEvent));record=batch[0]
        record.seq=1;record.epoch=state['epoch'];record.kind=3;record.flags=16
        record.amount=1;record.actor_name=b'Archer(Clone)'
        for i,value in enumerate((1,state['epoch'],1,0,1,1,1,1)):info[i]=value
        return 1
    core=NS(Core_BattleObserverConfigure=ctypes.CFUNCTYPE(ctypes.c_int,ctypes.c_int,ctypes.c_uint64)(configure),
        Core_BattleObserverDrain=ctypes.CFUNCTYPE(ctypes.c_int,ctypes.c_void_p,ctypes.c_int,ctypes.POINTER(ctypes.c_uint64),ctypes.c_int)(drain))
    game=NS(core=core,pid=1,module_base=2,_process_generation=3,_scene_generation=4,_battle_observation_requested=True)
    reader=BattleObserverReader();snapshot=reader.read(game,now=1)
    assert state['configure'][0][1]>2**32 and snapshot['totals']['dead']=={'archer':1}
    for _ in range(30):assert reader.read(game,now=1.1) is snapshot
    assert state['drains']==1
    game._scene_generation=5;reader.read(game,now=1.2)
    assert [x[0] for x in state['configure']]==[1,0,1]
    game._battle_observation_requested=False;assert reader.read(game,now=1.3) is None
    reader.close();assert [x[0] for x in state['configure']]==[1,0,1,0]


def test_observer_restart_keeps_earlier_confirmed_losses(tmp_path):
    from battle_events import BattleEvents
    stream=BattleEvents();j=CampaignJournal(tmp_path/'j');ctx=dict(context(),battle_phase=phase(0))
    stream.consume([],77);ctx['battle_events']=stream.snapshot(0)
    j.update(identity(),ctx,status(()),battle=True,now=0)
    for n in range(1,8):
        epoch=77 if n<3 else 88
        e=ev(n if epoch==77 else n-2,3);e['epoch']=epoch
        stream.consume([e],epoch)
        ctx['battle_phase']=phase(n);ctx['battle_events']=stream.snapshot(n)
        j.update(identity(),ctx,status(),battle=True,now=n)
    assert j.completed['row']['events']['dead']=={'archer':5}
    assert j.completed['row']['events']['coverage']['observer_restarted']==1
