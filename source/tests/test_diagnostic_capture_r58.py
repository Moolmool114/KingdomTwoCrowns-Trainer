"""Synthetic scene/receipt/privacy evidence; never attaches to a game."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
from pathlib import Path
import json,threading,zipfile
import pytest
import feedback,diagnostic_capture as capture,diagnostic_environment as environment
from feedback import FeedbackStore,FeedbackWindow,known_game_logs,redact,redact_context
from runtime_diagnostics import RuntimeDiagnostics,cached_navigation,record_receipt
from exit_survey import rating_prefill


def cache_owner():
    clock=[100.]
    diary=RuntimeDiagnostics(clock=lambda:clock[0])
    audit=NS(last_valid={'wallets':[dict(player=1,capacity=40,currency={'Coins':40,'Gems':2})]},last_valid_at=100.,last_valid_utc='synthetic')
    game=NS(h_process=1,_wallet_audit=audit,_runtime_diagnostics=diary,_scene_generation=7,_process_generation=1,_hud_scan_ms=3.)
    app=NS(hooker=game,cheat_states={'wallet_capacity':False},_hud_options={'hud':True})
    return app,diary,clock


def test_short_history_keeps_balance_changes_and_issue_mark_survives_cleanup():
    owner,diary,clock=cache_owner()
    for index in range(150):
        clock[0]=100.+index;owner.hooker._wallet_audit.last_valid['wallets'][0]['currency']['Coins']=index
        assert diary.sample(owner,True,{},clock[0])
    mark=diary.mark();assert mark['available']
    owner.hooker._wallet_audit.last_valid['wallets'][0]['currency']['Coins']=999
    clock[0]+=1;diary.sample(owner,True,{},clock[0])
    owner.hooker.h_process=0;clock[0]+=5;diary.sample(owner,False,None,clock[0])
    value=diary.export(True)
    assert len(value['recent_timeline'])==120 and value['last_gameplay_age_s']==5
    assert value['issue_mark']['last_gameplay']['wallet']['wallets'][0]['currency']['Coins']==149
    assert len(value['issue_mark']['recent'])==30
    assert value['recent_timeline'][-1]['wallet']['wallets'][0]['currency']['Coins']==999
    assert 'recent_timeline' not in diary.export(False) and 'issue_mark' not in diary.export(False)


@pytest.mark.parametrize('options,visible,paused,status,reason',[
    ({'hud':False},True,False,{},'hud_disabled'),({'hud':True},False,False,{},'background_or_minimized'),
    ({'hud':True},True,True,{},'menu_hidden'),({'hud':True},True,False,None,'status_unavailable'),
    ({'hud':True},True,False,{},'sampled')])
def test_sampler_explains_missing_hud_and_does_not_count_stale_scan_as_current(options,visible,paused,status,reason):
    owner,diary,_=cache_owner();owner._hud_options=options;owner._hud_sampling_visible=visible;owner._hud_pause_hidden=paused
    diary.sample(owner,True,status,100.)
    report=diary.export()
    assert report['last_sampling']['reason']==reason
    assert report['sampled_performance']['scan']['count']==int(reason=='sampled')


def test_percentiles_are_cached_point_observations_and_stale_render_is_excluded():
    owner,diary,clock=cache_owner()
    for i in range(20):
        clock[0]=100.+i;owner.hooker._hud_scan_ms=i+1
        owner._diagnostic_last_render=(2.,180,60,True,True,clock[0] if i<10 else 50.)
        diary.sample(owner,True,{},clock[0])
    perf=diary.export()['sampled_performance']
    assert perf['scan']==dict(count=20,median_ms=10.5,p95_ms=19,max_ms=20)
    assert perf['render']['count']==10 and 'not game FPS' in perf['scope']


def test_missing_inventory_is_unknown_known_empty_stock_is_zero_and_positions_are_excluded():
    assert cached_navigation(None) is None
    unknown=cached_navigation({'markers':()})
    assert unknown['inventory']['hammer'] is None and unknown['recruitable'] is None
    known=cached_navigation({'shop_stocks':[(123,'bow',3),(456,'hammer',None)],'camp_counts':[(888,4)]})
    assert known['inventory']==dict(bow=3,hammer=None,scythe=0,bread=0) and known['recruitable']==4
    assert all(str(n) not in json.dumps(known) for n in (123,456,888))


def test_receipt_retains_cost_stage_and_async_failure_but_no_token_target_pointers_or_false_negative_balance():
    owner,diary,_=cache_owner()
    result=dict(action='hammer',status=-22,before=5,after=-1,stage=3,free=False,player=1,
        token='SECRET_NONCE',scope=(123456,),target=dict(key=456789,x=998877,members=[12,13],kind='PayableShop',price=3,stock=2))
    record_receipt(owner.hooker,'remote_confirmation',result)
    event=diary.export(True)['events'][-1];text=json.dumps(event)
    assert event['before']==5 and event['after'] is None and event['status']==-22 and event['stage']==3
    assert event['target']['price']==3 and event['target_source']=='inspection_before_request'
    assert all(v not in text for v in ('SECRET_NONCE','123456','456789','998877','members'))


def fake_scene(monkeypatch):
    game=NS(h_process=1,pid=73,_process_generation=2,_scene_generation=7,_workshop_lock=threading.RLock(),
        fingerprint_report={'compatibility':{'verified':True}},scene_identity=lambda:(1,200,3,4,5,6,7))
    numbers={300+4:40,300+8:90};pointers={200+16:300,300+16:900,300+24:400}
    flags={300+12:1,300+13:0}
    game.read_ptr=lambda at:pointers.get(at,0);game.read_int=lambda at:numbers.get(at)
    game.read_byte=lambda at:flags.get(at);game.read_float=lambda at:12.5
    game._workshop_runtime=NS(class_name=lambda obj:{200:'Kingdom',300:'Banker',400:'Wallet'}.get(obj),
        fields=lambda obj:{'banker':16} if obj==200 else dict(playerMaxCoins=4,_stashedCoins=8,_canPayout=12,_triggerPayout=13,_lastPayout=20,_wallet=24))
    snapshot={'state':'ready','wallets':[dict(player=1,wallet='RAW_ADDRESS',capacity=999,physical_display=False,auto_drop=False,currency={'Coins':45,'Gems':2})]}
    monkeypatch.setattr('wallet_audit.read_snapshot',lambda *args,**kwargs:snapshot)
    monkeypatch.setattr('wallet_audit.wallet_values',lambda *args:{'Coins':5})
    game.write_mem=Mock(side_effect=AssertionError('capture attempted write'))
    game.execute_devtool_cmd=Mock(side_effect=AssertionError('capture attempted invocation'))
    return game,numbers,pointers,flags


def test_manual_capture_compares_actual_coin_amount_with_independent_banker_limit_without_writes(monkeypatch):
    game,numbers,_,_=fake_scene(monkeypatch)
    report=capture.collect_game_evidence(game)
    assert report['status']=='captured' and report['banker']['payout_limit']==40
    assert report['banker']['held_coins']==5 and report['banker']['stored_coins']==90 and report['banker']['can_payout']
    assert report['wallets'][0]['at_or_above_banker_payout_limit']
    assert 'RAW_ADDRESS' not in json.dumps(report) and 'wallet' not in report['wallets'][0]
    numbers[304]=50;assert not capture.collect_game_evidence(game)['wallets'][0]['at_or_above_banker_payout_limit']
    game.write_mem.assert_not_called();game.execute_devtool_cmd.assert_not_called()


@pytest.mark.parametrize('condition,reason',[('disconnected','game_not_connected'),('unverified','build_not_verified_for_detailed_reads'),('busy','game_operation_busy')])
def test_detailed_capture_never_reads_when_disconnected_unverified_or_busy(monkeypatch,condition,reason):
    game,_,_,_=fake_scene(monkeypatch)
    if condition=='disconnected':game.h_process=0
    elif condition=='unverified':game.fingerprint_report['compatibility']['verified']=False
    else:game._workshop_lock=NS(acquire=lambda **kwargs:False)
    game.scene_identity=Mock(side_effect=AssertionError('unexpected read'))
    assert capture.collect_game_evidence(game)['reason']==reason
    game.scene_identity.assert_not_called()


def test_scene_change_discards_partial_capture_and_releases_lock(monkeypatch):
    game,_,_,_=fake_scene(monkeypatch);scopes=iter([(1,200,3,4,5,6,7),(10,200,3,4,5,6,7)])
    game.scene_identity=lambda:next(scopes)
    report=capture.collect_game_evidence(game)
    assert report['reason']=='scene_changed_during_capture' and 'wallets' not in report
    assert game._workshop_lock.acquire(blocking=False);game._workshop_lock.release()


def test_bank_absence_and_unknown_values_are_not_fake_zeroes(monkeypatch):
    game,numbers,pointers,flags=fake_scene(monkeypatch);numbers[304]=-1;flags[312]=7
    report=capture.collect_game_evidence(game)
    assert report['banker']['payout_limit'] is None and report['banker']['can_payout'] is None
    assert report['wallets'][0]['at_or_above_banker_payout_limit'] is None
    pointers[216]=0
    assert capture.collect_game_evidence(game)['banker']=={'status':'not_present'}


def test_manual_environment_queries_hardware_once_and_does_not_export_unique_ids(monkeypatch):
    monkeypatch.setattr(environment,'_cache',None)
    hardware=Mock(return_value=dict(cpu_model='Synthetic CPU',display_adapters=[dict(model='Synthetic GPU',driver_version='1.2')]))
    monkeypatch.setattr(environment,'_windows_hardware',hardware)
    first=environment.collect_environment();second=environment.collect_environment()
    assert first['logical_cpus'] and first['ram_total_mib']>0 and first['process_bits']==64
    assert second['at_export']['self_rss_mib']>0 and hardware.call_count==1
    assert all(key not in json.dumps(second).lower() for key in ('"serial"','"mac"','"hostname"','"device_id"','"username"'))
    first['display_adapters'].clear();assert environment.collect_environment()['display_adapters']


def bundle(store,context,**kwargs):
    return store.prepare(kind='问题反馈',category='金币、宝石与国库 / 钱袋溢出与补给',title='合成问题',description='测试描述',context=context,include_fingerprint=False,**kwargs)


def test_declining_diagnostics_does_not_read_hardware_game_logs_or_game_memory(tmp_path):
    callbacks={key:Mock(side_effect=AssertionError('declined '+key)) for key in ('_diagnostic_environment','_game_capture','_game_log_files')}
    report=bundle(FeedbackStore(tmp_path),callbacks,include_logs=False)
    with zipfile.ZipFile(report['zip_path']) as z:
        context=json.loads(z.read('运行信息.json'));manifest=json.loads(z.read('附件清单.json'))
        assert manifest['collection']['game_logs']=='not_selected' and 'environment' not in context
        assert not any(key.startswith('_') for key in context)
    for callback in callbacks.values():callback.assert_not_called()


def test_selected_game_logs_are_bounded_tagged_timestamped_redacted_and_separate_from_software(tmp_path):
    log=tmp_path/'Player.log';log.write_bytes(b'Steam: Logged in as: SyntheticAccount\n'+b'a'*(1024*1024)+b'\n[Error] SyntheticAccount\nLAST_EVENT\n')
    report=bundle(FeedbackStore(tmp_path/'profile'),dict(_game_log_files=lambda:[log,tmp_path/'Player-prev.log'],
        _diagnostic_environment=lambda:{'cpu_model':'Test','api_key':'SECRET_VALUE'},_game_capture=lambda:{'status':'captured'}),include_logs=True)
    with zipfile.ZipFile(report['zip_path']) as z:
        manifest=json.loads(z.read('附件清单.json'));context=json.loads(z.read('运行信息.json'))
        row=manifest['log_sources'][0];name=next(n for n in z.namelist() if n.startswith('游戏日志/'))
        text=z.read(name).decode('utf-8')
        assert manifest['collection']['game_logs']=='included' and row['origin']=='game' and row['truncated']
        assert sum(b-a for a,b in row['segments'])==192*1024 and row['modified_at']
        assert manifest['log_sources'][1]['status']=='unreadable'
        assert 'LAST_EVENT' in text and 'SyntheticAccount' not in text
        assert context['environment']['api_key']=='[已隐藏]' and context['manual_game_capture']['status']=='captured'


def test_known_game_log_resolution_is_an_exact_allowlist_without_directory_enumeration(tmp_path,monkeypatch):
    monkeypatch.setattr(Path,'glob',Mock(side_effect=AssertionError('broad directory search')))
    result=known_game_logs(tmp_path/'game',tmp_path/'user')
    assert len(result)==3 and [p.name for p in result]==['Player.log','Player-prev.log','LogOutput.log']
    assert result[0]==tmp_path/'user/AppData/LocalLow/noio/KingdomTwoCrowns/Player.log'


@pytest.mark.parametrize('name',['api_key','api-key','passwd','access_token','password'])
def test_nested_credentials_are_redacted(name):
    assert redact_context({'nested':{name:'SENSITIVE'}})['nested'][name]=='[已隐藏]'


def test_record_issue_is_cache_only_and_review_page_has_no_issue_metadata_controls(ui_root,tmp_path):
    owner,diary,_=cache_owner();diary.sample(owner,True,{},100.)
    factory=Mock(return_value={'_runtime_diagnostics':diary})
    window=FeedbackWindow(ui_root,FeedbackStore(tmp_path),factory,[]);window.top.withdraw()
    try:
        window.mark_issue();assert diary.issue_mark is not None and window.status.get()=='现场已记录'
        assert not window.busy and window.prepared is None
    finally:window.close()
    rating=FeedbackWindow(ui_root,FeedbackStore(tmp_path),factory,[],prefill=rating_prefill(5,''));rating.top.withdraw()
    try:
        assert not hasattr(rating,'page1') and not hasattr(rating,'page2')
        def walk(widget):
            for child in widget.winfo_children():
                yield child;yield from walk(child)
        labels=[widget.cget('text') for widget in walk(rating.top) if 'text' in widget.keys()]
        assert not any(word in text for word in ('记录现场','问题时间','频率','发生了什么') for text in labels)
    finally:rating.close()


def test_async_failed_payment_keeps_native_receipt_before_original_exception_is_raised():
    from basic_actions import BasicActions,WorkshopUnavailable
    owner,diary,_=cache_owner();owner.hooker._workshop_lock=threading.RLock()
    def complete(token,receipt):
        receipt[2]=5;receipt[3]=0xFFFFFFFFFFFFFFFF;receipt[4]=3;receipt[5]=0
        return -22
    owner.hooker.core=NS(Core_GetRemoteCommerceResult=complete)
    service=BasicActions.__new__(BasicActions);service.game=owner.hooker;service.lock=threading.RLock()
    service.pending=dict(token=17,action='hammer',player=1,target={'price':3,'stock':1})
    with pytest.raises(WorkshopUnavailable):service.resolve_pending()
    event=diary.export(True)['events'][-1]
    assert service.pending is None and event['source']=='remote_commerce_confirmation'
    assert event['status']==-22 and event['before']==5 and event['after'] is None


def test_problem_time_and_frequency_are_preserved_and_change_the_prepared_package_key(ui_root,tmp_path,monkeypatch):
    class Inline:
        def __init__(self,target,**kwargs):self.target=target
        def start(self):self.target()
    monkeypatch.setattr(feedback.threading,'Thread',Inline)
    window=FeedbackWindow(ui_root,FeedbackStore(tmp_path),lambda:{},[]);window.top.withdraw();window._post=Mock()
    try:
        window.second_page();window.title.set('合成问题');window.description.insert('1.0','合成经过')
        window.with_logs.set(False);window.with_fingerprint.set(False)
        window.incident_time.set('昨天21点左右');window.frequency.set('偶发');window.prepare('preview')
        report=window.store.history()[0]
        with zipfile.ZipFile(report['zip_path']) as z:context=json.loads(z.read('运行信息.json'))
        assert context['incident']==dict(time_hint='昨天21点左右',frequency='偶发',source='user_input')
        a=feedback.context_cache_key(context);context['incident']['frequency']='每次'
        assert feedback.context_cache_key(context)!=a
    finally:window.close()


@pytest.mark.parametrize('collector_key',['_diagnostic_environment','_game_capture'])
def test_optional_collector_failure_does_not_destroy_the_feedback_package(tmp_path,collector_key):
    def fail():raise OSError('synthetic, no private contents')
    report=bundle(FeedbackStore(tmp_path),{collector_key:fail},include_logs=True)
    with zipfile.ZipFile(report['zip_path']) as z:
        value=json.loads(z.read('运行信息.json'))['environment' if collector_key=='_diagnostic_environment' else 'manual_game_capture']
        assert value=={'status':'unavailable','error_type':'OSError'}
        assert z.testzip() is None


def test_loading_wallet_snapshot_is_explicitly_unavailable_not_empty_balance(monkeypatch):
    game,_,_,_=fake_scene(monkeypatch)
    monkeypatch.setattr('wallet_audit.read_snapshot',lambda *args,**kwargs:{'state':'waiting','reason':'map_not_ready'})
    value=capture.collect_game_evidence(game)
    assert value['status']=='unavailable' and value['reason']=='map_not_ready' and 'wallets' not in value
