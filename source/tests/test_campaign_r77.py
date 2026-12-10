"""R77: inert recovery, scoped observations, spoiler boundaries and off paths."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest

import save_vault as vault_module
from save_vault import SaveVault
from campaign_journal import CampaignJournal
from campaign_reader import CampaignReader, detail_relations
import garrison_reader as guard
from campaign_tools_ui import CampaignToolsUI, OPTIONS


@pytest.fixture
def vault(tmp_path):
    source=tmp_path/'game/global-v35';source.parent.mkdir();source.write_bytes(b'original-whole-save')
    return SaveVault(tmp_path/'vault',source,alive=lambda:False)


def test_whole_file_recovery_preserves_a_pinned_exact_pre_restore_copy(vault):
    a=vault.snapshot();vault.source.write_bytes(b'newer-all-slots')
    result=vault.restore(a['id'])
    assert vault.source.read_bytes()==b'original-whole-save'
    recovery=next(r for r in vault.entries if r['id']==result['recovery'])
    assert recovery['pinned'] and vault._file(recovery).read_bytes()==b'newer-all-slots'
    assert SaveVault(vault.directory,vault.source).listing()[0]['id']==recovery['id']


@pytest.mark.parametrize('problem',['running','corrupt','unknown','symlink_source'])
def test_restore_refuses_without_touching_existing_save(vault,problem,monkeypatch):
    point=vault.snapshot();vault.source.write_bytes(b'newer')
    key=point['id']
    if problem=='running':vault.alive=lambda:True
    elif problem=='corrupt':vault._file(point).write_bytes(b'corrupt')
    elif problem=='unknown':key='0'*32
    else:monkeypatch.setattr(Path,'is_symlink',lambda p:p==vault.source)
    with pytest.raises(ValueError):vault.restore(key)
    assert vault.source.read_bytes()==b'newer'


def test_restore_rechecks_running_game_after_pre_restore_backup(vault):
    point=vault.snapshot();vault.source.write_bytes(b'newer')
    times=iter((False,True));vault.alive=lambda:next(times)
    with pytest.raises(ValueError):vault.restore(point['id'])
    assert vault.source.read_bytes()==b'newer' and vault.entries[-1]['pinned']


def test_auto_requires_two_stable_observations_deduplicates_and_follows_changed_save(vault):
    assert vault.auto_snapshot() is None
    assert vault.auto_snapshot() is not None
    assert vault.auto_snapshot() is None
    vault.source.write_bytes(b'next-save')
    assert vault.auto_snapshot() is None
    assert vault.auto_snapshot() is not None
    assert len(vault.entries)==2


def test_changed_file_during_read_is_not_snapshotted(vault,monkeypatch):
    stamp=vault_module.stamp;calls=iter((stamp(vault.source),(0,1,1)))
    monkeypatch.setattr(vault_module,'stamp',lambda p:next(calls))
    with pytest.raises(ValueError):vault.snapshot()
    assert not vault.entries and not vault.directory.exists()


def test_retention_never_deletes_unknown_or_pinned_files(vault,monkeypatch):
    monkeypatch.setattr(vault_module,'MAX_POINTS',3)
    first=vault.snapshot(pin=True);unknown=vault.directory/'user-file.keep';unknown.write_bytes(b'keep')
    for index in range(10):
        vault.source.write_bytes(str(index).encode());vault.snapshot()
    assert len(vault.entries)==4 and vault._file(first).exists() and unknown.read_bytes()==b'keep'
    assert all(r['id']==first['id'] or not r['pinned'] for r in vault.entries)


def test_pin_limit_and_disk_limit_refuse_before_writing(vault,monkeypatch):
    monkeypatch.setattr(vault_module,'MAX_PINNED',1)
    first=vault.snapshot(pin=True);vault.source.write_bytes(b'another')
    with pytest.raises(ValueError):vault.snapshot(pin=True)
    monkeypatch.setattr(vault_module,'MAX_BYTES',len(b'original-whole-save'))
    with pytest.raises(ValueError):vault.snapshot()
    assert len(vault.entries)==1 and vault.entries[0]['id']==first['id']


def test_index_paths_cannot_select_external_files(vault):
    vault.directory.mkdir();(vault.directory/'index.json').write_text(json.dumps({'schema':1,'entries':[
        dict(id='../external',sha256='a'*64,size=10,pinned=False)]}))
    other=SaveVault(vault.directory,vault.source,lambda:False)
    assert not other.entries
    with pytest.raises(ValueError):other.restore('../external')


def identity(i=1):return dict(key=str(i)*24,label='战役'+str(i))
def context(i=1,land=1,scene=1):return dict(valid=True,key=str(i)*24,island=land,day=20,scene=scene,paused=False)
def status(enemies=((5.,False),),feed=True):
    return dict(_campaign_enemy_feed=feed,front_walls={'右侧':dict(x=8.,hp=60,peak_max_hp=100)},
        navigation=dict(_scope=(1,2),bounds=(-100.,100.),_island_seed=12,player_x=0.,
            explored_ranges=((-10.,10.),),markers=(('城墙',8.,'x'),('秘密',80.,'x')),
            enemies=enemies,enemy_types=((5.,False,4),(80.,True,5))))


def test_history_contains_only_explored_locations_never_raw_targets_or_addresses(tmp_path):
    journal=CampaignJournal(tmp_path/'journal.json');data=status();before=copy.deepcopy(data)
    journal.update(identity(),context(),data,history=True,now=1,wall_time=10)
    raw=json.dumps(journal.data,ensure_ascii=False)
    assert '秘密' not in raw and '_scope' not in raw and data==before
    island=next(iter(journal.data['saves'][identity()['key']]['islands'].values()))
    assert island['places']==[dict(name='城墙',x=8.)] and island['observed']==10


@pytest.mark.parametrize('bad',[None,dict(valid=False),context(2)])
def test_unknown_or_mismatched_identity_never_pairs_new_map_with_old_context(tmp_path,bad):
    journal=CampaignJournal(tmp_path/'j')
    journal.update(identity(),bad,status(),history=True,battle=True,now=1)
    assert not journal.data['saves'] and not journal.active


def test_islands_and_saves_are_separate_and_no_new_scans_are_requested(tmp_path):
    journal=CampaignJournal(tmp_path/'j')
    for i,land in ((1,1),(1,2),(2,1)):
        journal.update(identity(i),context(i,land),status(),history=True,now=land,wall_time=land)
    assert len(journal.data['saves'])==2
    assert len(journal.data['saves'][identity()['key']]['islands'])==2
    assert not hasattr(journal,'game')


def test_battle_peaks_and_type_use_real_kind_not_boss_boolean(tmp_path):
    journal=CampaignJournal(tmp_path/'j')
    journal.update(identity(),context(),status(),battle=True,now=0,wall_time=100)
    journal.update(identity(),context(),status(((5.,False),(6.,False))),battle=True,now=1,wall_time=101)
    journal.update(identity(),context(),status(()),battle=True,now=2)
    journal.update(identity(),context(),status(()),battle=True,now=7)
    row=journal.data['saves'][identity()['key']]['battles'][0]
    from advisor_model import enemy_label
    assert row['peak']==2 and row['types']=={enemy_label(4):1}
    assert row['walls']['右侧 8.0']==60 and row['partial']
    assert row['result']!='胜利' and 'kills' not in row and 'deaths' not in row


@pytest.mark.parametrize('interruption',['feed','pause','save','scene','off'])
def test_gaps_or_lifecycle_changes_cannot_be_reported_as_victory(tmp_path,interruption):
    journal=CampaignJournal(tmp_path/'j')
    journal.update(identity(),context(),status(),battle=True,now=0)
    ctx=context();data=status((),feed=interruption!='feed')
    if interruption=='pause':ctx['paused']=True
    if interruption=='save':ctx['key']='2'*24
    if interruption=='scene':ctx['scene']=2
    journal.update(identity(),ctx,data,battle=interruption!='off',now=10)
    row=journal.data['saves'][identity()['key']]
    assert not row['battles'] or all(r['partial'] and r['result']!='胜利' for r in row['battles'])
    if journal.active:assert journal.active['partial']


def test_off_path_never_loads_store_reads_disk_or_submits_jobs():
    owner=NS(_campaign_options=dict.fromkeys(OPTIONS,False),_campaign_window=None,_campaign_future=None,
        _advisor_alive=lambda x:False,_campaign_drain=Mock(side_effect=AssertionError('drain on dormant path')))
    CampaignToolsUI.campaign_tick(owner,Mock(side_effect=AssertionError('read status')))
    owner._campaign_options['garrison']=True
    CampaignToolsUI.campaign_tick(owner,None)
    owner._campaign_drain.assert_not_called()


def test_reader_entirely_off_never_reads_game_or_runtime():
    game=Mock();runtime=Mock();row={'name':'same'};service=CampaignReader()
    assert service.read(game,runtime,{}, {},row,False,(1,2,3))==(row,{})
    assert not game.mock_calls and not runtime.mock_calls


def test_closing_details_with_other_flags_off_does_not_walk_any_roster():
    service=CampaignReader();game=Mock();runtime=Mock()
    assert service.detail(game,runtime,None,{'garrison':True}) is None
    assert not game.mock_calls and not runtime.mock_calls


def test_wall_detail_text_distinguishes_assignment_nearby_unknown_and_loading():
    row=dict(garrison=dict(archers=4,pikemen=None,leaders=1,near_archers=2,near_pikemen=None,near_leaders=1))
    result=detail_relations(row)
    assert result[0][0]=='本墙防守分配' and result[1][0]=='墙边10米内'
    assert '未识别' in result[0][1]
    assert detail_relations(dict(garrison=dict(loading=True)))==(('本墙防守分配','读取中'),)


def test_unreadable_contract_does_not_display_false_zeros():
    service=guard.GarrisonRoster();game=NS(pid=1,_process_generation=1,_scene_generation=1)
    result=service.read(game,object(),10,(20,30),lambda key:False)
    assert all(result[k] is None for k in ('archers','pikemen','leaders'))


def test_empty_typed_hashset_is_zero_without_changing_general_collection_reader(monkeypatch):
    values={'_count':0,'_version':4}
    monkeypatch.setattr(guard,'number',lambda g,r,o,k:values[k])
    assert guard.roster_items(None,NS(class_name=lambda p:'HashSet`1'),10)==()


def test_journal_disk_flush_is_bounded_and_atomic(tmp_path):
    journal=CampaignJournal(tmp_path/'j')
    journal.update(identity(),context(),status(),history=True,now=1)
    assert journal.prepared(now=1) is None
    data,rev=journal.prepared(now=16);journal.written=journal.write(data,rev)
    assert journal.prepared(now=40) is None
    assert CampaignJournal(tmp_path/'j').data==journal.data


def test_observations_while_fog_has_no_ranges_cannot_leak_locations(tmp_path):
    journal=CampaignJournal(tmp_path/'j');data=status();data['navigation']['explored_ranges']=()
    journal.update(identity(),context(),data,history=True,battle=True,now=1)
    assert not journal.active
    assert all(not r['places'] for r in journal.data['saves'][identity()['key']]['islands'].values())


def test_ui_never_takes_vault_io_lock_while_file_job_is_running():
    from campaign_tools_ui import CampaignToolsUI
    owner=NS(_campaign_vault=Mock(),_campaign_journal=Mock(),_campaign_future=object(),_campaign_future_kind='snapshot',
        _campaign_status=Mock(),_campaign_notice=Mock(),_campaign_note='')
    CampaignToolsUI._campaign_refresh(owner)
    assert not owner._campaign_vault.mock_calls


@pytest.fixture
def garrison_world(monkeypatch):
    import struct
    monkeypatch.setattr(guard,'time',NS(perf_counter=lambda:0.,monotonic=guard.time.monotonic))
    counts={'archers':(101,102,103,104),'pikemen':(201,202),'leaders':(301,302)}
    pointers={(100,'intactWall'):20,(20,'left'):31,(20,'right'):32,
        (100,'_archers'):41,(100,'_pikemen'):42,(100,'_knights'):43}
    nums={(100,'_hasOverrideGuardPosition'):0,(301,'<side>k__BackingField'):-1,(302,'<side>k__BackingField'):1,
        (302,'<isCharging>k__BackingField'):1}
    monkeypatch.setattr(guard,'number',lambda g,r,o,n,fmt='<i':nums.get((o,n),0))
    monkeypatch.setattr(guard,'pointer',lambda g,r,o,n:pointers.get((o,n),0))
    monkeypatch.setattr(guard,'roster_items',lambda g,r,o:{41:counts['archers'],42:counts['pikemen'],43:counts['leaders']}[o])
    ident=lambda obj:(1000 if obj==10 else 1001 if obj==11 else obj+5000,2,'valid',b'components')
    monkeypatch.setattr(guard,'native_site',lambda g,o:ident(o))
    fields={'_currentFormation':0x1c0,'_guardSlot':0x1d8,'_guardSide':0x1e4,'_guardDepth':0x1e8,'_knight':0x1f0}
    raw={}
    for obj,side,depth,slot,knight in ((101,-1,0,0,0),(102,1,0,0,0),(103,-1,0,99,0),(104,-1,-1,0,301)):
        buf=bytearray(0x38)
        for key,fmt,value in (('_guardSide','<i',side),('_guardDepth','<i',depth),('_guardSlot','<Q',slot),('_knight','<Q',knight)):
            struct.pack_into(fmt,buf,fields[key]-0x1c0,value)
        raw[obj+0x1c0]=bytes(buf)
    positions={10:-20.,11:20.,101:-21.,102:19.,103:-19.,104:-19.,201:-35.,202:24.,301:-21.,302:21.}
    game=NS(pid=1,_process_generation=1,_scene_generation=1,get_managers_inst=lambda:1,
        read_ptr=lambda a:{1+0x58:100,31+0x10:1000,32+0x10:1001,201+0x108:31,202+0x108:32}.get(a,0),
        read_mem=lambda a,n:raw.get(a,b'')[:n],get_transform_x=lambda o:positions.get(o))
    runtime=NS(class_name=lambda o:'GameObject' if o in (31,32) else 'Unit',
        fields=lambda o:dict(fields) if 101<=o<=104 else {'assignedGP':0x100})
    return game,runtime,ident,counts,nums,positions


@pytest.mark.parametrize('wall,expected',[(10,(2,1,1,2,0,1)),(11,(1,1,0,1,1,0))])
def test_actual_assignment_excludes_towers_and_attacking_teams_and_does_not_use_unused_wall_counts(garrison_world,wall,expected):
    game,runtime,ident,_,_,_=garrison_world
    result=guard.GarrisonRoster().read(game,runtime,wall,ident(wall),lambda k:True)
    assert tuple(result[key] for key in ('archers','pikemen','leaders','near_archers','near_pikemen','near_leaders'))==expected


def test_changed_roster_invalidates_a_multi_pulse_total(garrison_world,monkeypatch):
    game,runtime,ident,counts,_,_=garrison_world
    original=guard.roster_items;calls=[]
    def changed(g,r,o):
        calls.append(o)
        return () if len(calls)>3 and o==41 else original(g,r,o)
    monkeypatch.setattr(guard,'roster_items',changed)
    result=guard.GarrisonRoster().read(game,runtime,10,ident(10),lambda k:True)
    assert result['archers'] is None and result['leaders'] is None


def test_missing_position_is_unknown_arrival_not_zero(garrison_world):
    game,runtime,ident,_,_,positions=garrison_world
    positions[101]=None
    result=guard.GarrisonRoster().read(game,runtime,10,ident(10),lambda k:True)
    assert result['archers']==2 and result['near_archers'] is None


def test_garrison_budget_reports_loading_until_all_units_are_processed(garrison_world,monkeypatch):
    game,runtime,ident,_,_,_=garrison_world
    value=[0.]
    def clock():value[0]+=.003;return value[0]
    monkeypatch.setattr(guard.time,'perf_counter',clock)
    service=guard.GarrisonRoster();rows=[]
    for _ in range(8):rows.append(service.read(game,runtime,10,ident(10),lambda key:True))
    assert rows[0]['loading'] and rows[0]['archers'] is None
    assert rows[-1]['archers']==2 and rows[-1]['pikemen']==1


@pytest.mark.parametrize('kind,state,days,expected',[('TimeStatue',1,3,'运转中'),('TimeStatue',2,0,'破裂'),
    ('TimeStatue',99,3,'未识别'),('TimedStatue',2,2,'已激活'),('Statue',2,None,'已激活'),('Statue',1,None,'待献币')])
def test_blessings_preserve_per_type_status_and_only_real_finite_timer(kind,state,days,expected):
    import struct
    profile=NS(campaign=50)
    fields={'deity':0x40,'MaxCharge':0x44,'charges':0x48}
    if kind=='TimeStatue':fields={'status':0x40,'_daysRemaining':0x44}
    if kind=='TimedStatue':fields['_daysLeft']=0x4c
    memory={10+0x40:state if kind=='TimeStatue' else 1,10+0x44:days or 0,10+0x4c:days or 0,
            50+0x30:1000,1000+0x20+4:state}
    runtime=NS(fields=lambda obj:{'deityStatuses':0x30} if obj==50 else fields,
        class_name=lambda obj:'CampaignSaveData' if obj==50 else kind)
    game=NS(_save_identity_reader=profile,read_int=lambda p:6 if p==1000+0x18 else 0,
        read_mem=lambda at,n:struct.pack('<Q' if n==8 else '<i',memory.get(at,0)))
    service=CampaignReader();service.contract=lambda g,n:True
    value=service.blessing(game,runtime,{kind:10},'神像',5.)
    assert value['status']==expected
    assert value['days']==(days if kind!='Statue' else None)
    assert value['timed']==(kind!='Statue')


def test_historical_record_rotation_has_global_bound(tmp_path):
    journal=CampaignJournal(tmp_path/'j')
    for i in range(18):
        profile=dict(key=f'{i:024x}',label=str(i))
        for land in range(20):
            ctx=dict(context(),key=profile['key'],island=land+1)
            journal.update(profile,ctx,status(),history=True,now=land,wall_time=land+i*20)
    assert sum(len(r['islands']) for r in journal.data['saves'].values())<=128


def test_malformed_historical_rows_never_reach_the_ui(tmp_path):
    path=tmp_path/'j';path.write_text(json.dumps(dict(schema=1,saves={'1'*24:dict(label='test',islands={'bad':[]},battles=[None])})))
    journal=CampaignJournal(path)
    assert not journal.data['saves']['1'*24]['islands'] and not journal.data['saves']['1'*24]['battles']


@pytest.mark.parametrize('cancelled',[False,True])
def test_nested_close_drains_file_job_without_restarting_read_queries(cancelled):
    from advisor_ui import advisor_close_guard
    from campaign_tools_ui import campaign_close_guard
    callbacks=[];pending=Mock();pending.done.return_value=False
    owner=NS(_campaign_options={},_campaign_future=pending,_campaign_journal=None,_advisor_future=None,
        _advisor_draining=False,_campaign_closing=False,running=True,_advisor_wake=Mock(),
        root=NS(after=lambda delay,callback:callbacks.append(callback)))
    owner._campaign_drain=lambda:setattr(owner,'_campaign_future',None)
    def method(o):o.running=cancelled
    close=advisor_close_guard(campaign_close_guard(method));close(owner)
    assert owner._campaign_closing and not owner._advisor_wake.called and callbacks
    pending.done.return_value=True;callbacks.pop()()
    assert not owner._campaign_closing and owner.running==cancelled
    assert owner._advisor_wake.call_count==(1 if cancelled else 0)


def test_detail_sampler_is_silent_during_archive_shutdown():
    from advisor_ui import AdvisorUI
    owner=NS(running=True,_campaign_closing=True,_advisor_draining=False,_advisor_timer='old')
    AdvisorUI._advisor_pulse(owner)
    assert owner._advisor_timer is None


def test_manual_action_is_queued_behind_background_observation_with_original_selection():
    owner=NS(_campaign_selection='point-a',_campaign_future=object(),_campaign_deferred=None,_campaign_note='')
    CampaignToolsUI._campaign_action(owner,'restore')
    owner._campaign_selection='point-b'
    assert owner._campaign_deferred==('restore','point-a')


def test_long_battle_with_replaced_fronts_keeps_bounded_details(tmp_path):
    journal=CampaignJournal(tmp_path/'j')
    for i in range(40):
        data=status();data['front_walls']['右侧']['x']=-9.+i*.3
        journal.update(identity(),context(),data,battle=True,now=i)
    assert len(journal.active['walls'])<=32 and journal.active['partial']


def test_island_archive_retains_observed_building_levels_and_fronts_only(tmp_path):
    journal=CampaignJournal(tmp_path/'j');data=status()
    data['navigation']['facility_levels']=(('城墙',8.,5),('秘密',80.,7))
    data['front_walls']['左侧']=dict(x=-90.,hp=10,peak_max_hp=100)
    journal.update(identity(),context(),data,history=True,now=1)
    row=next(iter(journal.data['saves'][identity()['key']]['islands'].values()))
    assert row['places']==[dict(name='城墙',x=8.,level=5)]
    assert row['fronts']==[dict(side='右侧',hp=60,maximum=100)]
    prepared=journal.prepared(force=True);journal.write(*prepared)
    assert CampaignJournal(tmp_path/'j').data==journal.data


def test_missing_live_file_can_be_recovered_to_the_known_save_location(vault):
    point=vault.snapshot();vault.source.unlink()
    result=vault.restore(point['id'])
    assert vault.source.read_bytes()==b'original-whole-save' and result['recovery'] is None


def test_empty_corrupt_live_file_is_preserved_before_recovery(vault):
    point=vault.snapshot();vault.source.write_bytes(b'')
    result=vault.restore(point['id'])
    empty=next(r for r in vault.entries if r['id']==result['recovery'])
    assert empty['size']==0 and empty['pinned'] and vault._file(empty).read_bytes()==b''
    assert vault.source.read_bytes()==b'original-whole-save'
    with pytest.raises(ValueError):vault.restore(empty['id'])
    assert len(SaveVault(vault.directory,vault.source).entries)==2


def test_same_metadata_but_different_buffered_contents_are_not_saved(vault,monkeypatch):
    import io
    length=vault.source.stat().st_size;reads=iter((b'a'*length,b'b'*length));original=Path.open
    monkeypatch.setattr(Path,'open',lambda p,*a,**k:io.BytesIO(next(reads)) if p==vault.source else original(p,*a,**k))
    with pytest.raises(ValueError):vault.snapshot()
    assert not vault.entries and not vault.directory.exists()


def test_snapshot_metadata_does_not_call_last_connected_save_the_current_save():
    owner=NS(hooker=NS(h_process=0),_protected_scene_was_ready=False,_save_identity_reader=NS(latest=identity()))
    assert CampaignToolsUI._campaign_capture_context(owner)=={}
    owner.hooker.h_process=1;owner._protected_scene_was_ready=True
    assert CampaignToolsUI._campaign_capture_context(owner)==identity()
