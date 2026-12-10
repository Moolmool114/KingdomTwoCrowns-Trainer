"""Synthetic lifecycle/effect/scan evidence; never connects to a game."""
import copy,json,math,threading,zipfile
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import pytest
from runtime_diagnostics import (RuntimeDiagnostics,record_lifecycle,record_diagnostic_event,record_observed_features,
    record_runtime_sample,record_hud_scan,record_resource_result,connection_notice)
from diagnostic_metrics import ScanMetrics
from diagnostic_report import feedback_summary,render_summary,system_description
from feedback import FeedbackStore
from test_split_hud import m


def game_diary():
    now=[100.];d=RuntimeDiagnostics(clock=lambda:now[0]);g=NS(_runtime_diagnostics=d,pid=73,_process_generation=2,_scene_generation=7)
    return g,d,now


def test_process_discovery_and_failed_attach_are_timed_and_recovery_is_explicit():
    g,d,now=game_diary();d.process_detected(73)
    for _ in range(100):d.process_detected(73)
    assert d.event_counts['process_detected']==1
    d.attach_failed(73,'Executable section snapshot unavailable',2)
    first=feedback_summary(dict(connected=False,runtime_diagnostics=d.export()))
    assert '尚无后续成功连接记录' in str(first)
    now[0]+=2;d.attached('Attached=1','2.4.3',2)
    second=feedback_summary(dict(connected=True,runtime_diagnostics=d.export()))
    assert '随后已有成功连接记录' in str(second)


@pytest.mark.parametrize('reason',['process_not_detected','reattach_preparation','save_transition','engine_switch','app_closing'])
def test_disconnect_causes_retained_without_asserting_features_were_successfully_released(reason):
    g,d,_=game_diary();d.attached('Attached=1','2.4.3',2)
    record_observed_features(g,{'free_spend':True})
    assert d.observation_valid
    record_lifecycle(g,'disconnected',reason=reason,was_attached=True)
    value=d.export(True)
    assert value['last_disconnection']['reason']==reason and not value['observation_valid']
    assert value['feature_history']['free_spend']['last_observed'] is True  # Historical value, not a forged OFF.
    assert '进程已退出' not in connection_notice(g)


def test_empty_poll_does_not_overwrite_real_disconnect_cause():
    _,d,_=game_diary();d.attached('ok','2.4.3',2);d.disconnected('app_closing',True)
    first=copy.deepcopy(d.last_disconnection)
    for _ in range(1000):d.disconnected('process_not_detected',False)
    assert d.last_disconnection==first and d.event_counts['disconnected']==1


def test_scene_invalidation_is_a_cache_event_not_invented_travel_and_invalidates_observation():
    g,d,_=game_diary();record_observed_features(g,{'wallet_capacity':True})
    d.scene_invalidated('feature_memory_transition',8)
    assert d.last_scene_change['scene_generation']==8 and not d.observation_valid
    assert '代次不是切岛次数' in str(feedback_summary(dict(runtime_diagnostics=d.export())))
    g._scene_generation=8;record_observed_features(g,{'wallet_capacity':True})
    assert d.observation_valid and d.observed_scope['scene_generation']==8
    assert d.feature_history['wallet_capacity']['observed_scope']['scene_generation']==8


def test_unchanged_observation_is_fresh_but_does_not_spam_events():
    g,d,_=game_diary();record_observed_features(g,{'free_spend':True})
    for _ in range(300):record_observed_features(g,{'free_spend':True})
    assert d.event_counts['feature_observed']==1
    assert d.feature_history['free_spend']['evidence_level']=='configuration_observed'


def test_key_categories_survive_notice_flood_and_all_retention_is_bounded():
    _,d,_=game_diary();d.attached('ok','2.4.3',2);d.scene_invalidated('map_unloaded',8)
    d.intent('free_spend',True,'user',8);d.feature(2,True,True,8)
    for i in range(2000):d.event('ui_notice',message=str(i))
    report=d.export(True)
    assert len(report['events'])==96
    assert any(e['kind']=='connected' for e in report['lifecycle_events'])
    assert any(e['kind']=='feature_request' for e in report['feature_events'])
    for i in range(200):d.scene_invalidated('hud_scene_changed',i);d.feature(2,bool(i%2),True,i)
    assert len(d.lifecycle_events)==32 and len(d.feature_events)==96
    assert 'lifecycle_events' not in d.export(False) and 'feature_events' not in d.export(False)


def test_reset_reason_preserves_camp_exemption_and_does_not_mark_effect_verified():
    _,d,_=game_diary();d.reset_requested('save_transition',{'free_spend':True,'preserve_camps':True},('preserve_camps',))
    d.intent('free_spend',True,'memory_restore',9);d.feature(2,True,True,9)
    assert d.last_reset['features']==['free_spend'] and d.last_reset['stage']=='requested_only'
    assert 'preserve_camps' not in d.feature_history
    value=d.feature_history['free_spend']
    assert value['last_reset_reason']=='save_transition' and value['last_request_origin']=='memory_restore'
    assert value['native_result_scope']=='operation_return_only' and 'effect_verified' not in value


@pytest.mark.parametrize('before,after,price,free,status,expected',[
    (10,7,3,False,1,True),(10,10,3,True,1,True),(10,6,3,False,1,False),
    (10,10,3,False,0,None),(10,10,3,False,-22,None),(None,7,3,False,1,None),(10,7,None,False,1,None)])
def test_receipt_verifies_only_balance_delta_and_keeps_unavailable_or_pending_unknown(before,after,price,free,status,expected):
    _,d,_=game_diary();d.receipt('remote',dict(action='hammer',before=before,after=after,free=free,status=status,player=1,target={'price':price}),7)
    e=d.currency_evidence['remote:hammer:P1']
    assert e['verified'] is expected and e['fulfillment_verified'] is None and e['level']=='currency_delta'


@pytest.mark.parametrize('after,expected',[(15,True),(14,False),(None,None)])
def test_resource_grant_checks_existing_after_read_without_reading_game_or_claiming_network(after,expected):
    g,d,_=game_diary();g.read_mem=Mock(side_effect=AssertionError('new read'))
    record_resource_result(g,dict(currency=0,amount=5,before=10,after=after,player=1,sync='deferred'))
    e=d.currency_evidence['grant:0:P1']
    assert e['verified'] is expected and e['network_verified'] is None and e['sync']=='deferred'
    assert not g.read_mem.called


def test_currency_evidence_cannot_grow_with_unknown_targets_or_players():
    _,d,_=game_diary()
    for i in range(1000):
        d.receipt('remote',dict(action=str(i),status=0,player=i,target={}),7)
        d.resource_receipt(dict(currency=i,amount=5,before=10,after=15,player=i))
    assert len(d.currency_evidence)<=10


def test_metrics_count_actual_scans_mean_percentiles_and_budget_without_render_assumptions():
    c=ScanMetrics(clock=lambda:120.)
    for i in range(20):c.add(i+1,10.,(73,2),100.+i)
    r=c.export(120.)
    assert r['count']==20 and r['mean_ms']==10.5 and r['p95_ms']==19 and r['max_ms']==20
    assert r['over_budget_count']==10 and r['budget_known_count']==20 and r['percentiles_complete']
    assert r['observed_scans_per_second']==1 and r['last_scan_age_s']==1
    assert c.export(200.)['count']==0 and c.export(200.)['session_scan_count']==20


def test_metrics_are_bounded_at_excessive_call_rates_and_label_truncated_percentile():
    c=ScanMetrics()
    for second in range(120):
        for i in range(200):c.add(float(i),16.67,(73,2),100.+second+i/1000.)
    r=c.export(219.3)
    assert len(c.rows)==60 and all(len(row['latencies'])<=128 for row in c.rows)
    assert r['count']==12000 and r['retained_latencies']==7680 and not r['percentiles_complete']
    assert r['mean_ms']==99.5 and r['max_ms']==199


def test_scan_scope_change_discards_old_process_window_and_bad_values_do_not_pollute_it():
    c=ScanMetrics();c.add(90.,20.,(1,1),100.)
    c.add(2.,20.,(2,2),101.)
    for bad in (-1.,float('nan'),float('inf'),99999.,None):c.add(bad,20.,(2,2),101.1)
    r=c.export(101.5)
    assert r['count']==1 and r['p95_ms']==2 and r['session_scan_count']==2
    assert r['observed_scans_per_second'] is None


def test_scan_recorder_uses_only_existing_elapsed_budget_and_cached_process_identity():
    g,d,_=game_diary();g._hud_scan_budget_ms=16.67
    record_hud_scan(g,14.25)
    report=d.export()['measured_scans']
    assert report['count']==1 and report['over_budget_count']==0
    assert report['observed_scans_per_second'] is None


def test_scan_hook_keeps_each_invocations_own_timer_and_original_cache_cleanup():
    from hud_support import snapshot_reads
    g,d,_=game_diary();g._hud_scan_budget_ms=16.67
    def finish():g._hud_scan_ms=99999.  # Another observer changed the shared diagnostic field.
    g.core=NS(Core_BeginHUDScan=Mock(),Core_GetHUDReadCount=Mock(return_value=7),Core_EndHUDScan=Mock(side_effect=finish))
    run=snapshot_reads(lambda self:'original-result')
    with patch('hud_support.time.perf_counter',side_effect=[100.,100.005]):assert run(g)=='original-result'
    g.core.Core_BeginHUDScan.assert_called_once();g.core.Core_EndHUDScan.assert_called_once()
    value=d.export()['measured_scans']
    assert value['count']==1 and value['mean_ms']==pytest.approx(5.) and g._hud_read_count==7


def test_collector_failure_is_visible_and_does_not_escape_or_recursively_log():
    g,d,_=game_diary();d.sample=Mock(side_effect=RuntimeError('collector'))
    record_runtime_sample(NS(hooker=g),True,{},100.)
    assert d.diagnostic_health==dict(failure_count=1,last_operation='sample',last_error_type='RuntimeError')
    assert '部分证据可能缺失' in str(feedback_summary(dict(runtime_diagnostics=d.export())))


@pytest.mark.parametrize('build,product,expected',[(22631,1,'Windows 11 23H2'),(19045,1,'Windows 10 22H2'),(26100,3,'Windows Server'),(22631,None,'Windows（Build')])
def test_windows_friendly_name_keeps_raw_kernel_build_and_does_not_mislabel_servers(build,product,expected):
    version=NS(platform_version=(10,0,build),product_type=product)
    value=system_description('Windows-10-10.0.22631-SP0',version)
    assert value['display'].startswith(expected) and value['raw']=='Windows-10-10.0.22631-SP0'
    assert value['build']==build and value['product_type']==product


def test_old_disconnected_snapshot_is_not_turned_into_an_active_game_failure():
    r=feedback_summary(dict(connected=False,core_status='Attached=0, Resolved=0/36, Patched=0, LastMsg=Executable section snapshot unavailable',
        engine=dict(mode='external',unity_base_libraries={'error':'choose game path'})))
    text=render_summary(r)
    assert '缺少该次失败时间' in text and '插件基础库不适用' in text
    assert '严重' not in text and '全部失效' not in text and '游戏已退出' not in text


@pytest.mark.parametrize('bridge,expected',[(True,'已连接游戏（插件模式）'),(False,'未连接游戏（插件模式）')])
def test_plugin_summary_uses_bridge_connection_and_separates_external_history(bridge,expected):
    value=feedback_summary(dict(connected=False,engine=dict(mode='plugin',bridge={'connected':bridge}),
        runtime_diagnostics={'last_gameplay':{'time':'historical-native'},'last_gameplay_age_s':5}))
    text=render_summary(value)
    assert expected in text and '独立模式最后有效场景' in text and '当前连接采用插件桥接状态' in text


def test_package_summary_is_consistent_with_both_json_copies_and_opt_out_adds_no_optional_queries(tmp_path):
    g,d,_=game_diary();d.attached('ok','2.4.3',2);d.disconnected('app_closing',True)
    forbidden=Mock(side_effect=AssertionError('opted out'))
    r=FeedbackStore(tmp_path).prepare(kind='问题反馈',category='启动与游戏连接 / 检测不到游戏',title='状态核对',description='synthetic',
        context=dict(trainer_version='3.0.0',build='test-r59',connected=False,_runtime_diagnostics=d,
            _diagnostic_environment=forbidden,_game_capture=forbidden,_game_log_files=forbidden),
        include_logs=False,include_fingerprint=False)
    with zipfile.ZipFile(r['zip_path']) as z:
        data=json.loads(z.read('运行信息.json'));body=z.read('问题描述.md').decode();summary=z.read('诊断摘要.md').decode()
        embedded=json.loads(body.split('```json\n',1)[1].split('\n```',1)[0])
        assert data==embedded and '关闭修改器' in summary
        assert not any(name.startswith(('日志/','游戏日志/')) for name in z.namelist())
        manifest=json.loads(z.read('附件清单.json'));assert any(row['name']=='诊断摘要.md' for row in manifest['entries'])
    assert not forbidden.called


@pytest.mark.parametrize('status, denied', [
    ('Executable section snapshot unavailable', False),
    ('Attached=0, LastMsg=OpenProcess failed, error=5', True),
])
def test_actual_attach_failure_hook_records_same_existing_error_and_does_not_retry_inside_call(monkeypatch,tmp_path,status,denied):
    g,d,_=game_diary();g.pid=None;g.find_process=lambda:73;g.detach=Mock()
    monkeypatch.setattr(m,'process_directory',lambda pid:tmp_path)
    verified = {'compatibility': {'verified': True, 'rule_set': 'game247', 'binding_family': 'ktc-game250'}, 'game_version': '2.5.0'}
    g.fingerprint_collector=NS(collect=Mock(return_value=verified))
    plan=NS(report=verified)
    g.official_rules=NS(prepare_connection=Mock(return_value=plan))
    g._settle_official_rule=Mock()
    g.core=NS(Core_AttachWithLayout=Mock(return_value=False));g.get_core_status=Mock(return_value=status)
    assert m.ProcessHooker.attach(g) is False
    assert m.ProcessHooker.attach(g) is False  # Backoff leaves the current diagnosis in place.
    assert g.core.Core_AttachWithLayout.call_count==1 and g.get_core_status.call_count==1
    assert d.last_attach_failure['pid']==73 and d.last_attach_failure['process_generation']==2
    assert d.connection_checks[-1]['error_code']==(5 if denied else None)
    g.detach.assert_called_once_with(diagnostic_reason='reattach_preparation')
    if denied:
        assert g._attach_denied_pid==73
        g._settle_official_rule.assert_not_called()
        owner=NS(hooker=g,status_dot=Mock(),status_text=Mock())
        monkeypatch.setattr(m,'memory_allowed',lambda _:True)
        monkeypatch.setattr(m,'tr',lambda message:message)
        m.TrainerGUIBase.update_ui_status(owner,False)
        assert '错误 5' in owner.status_text.config.call_args.kwargs['text']
        g.find_process=lambda:None
        assert m.ProcessHooker.attach(g) is False
        m.TrainerGUIBase.update_ui_status(owner,False)
        assert '等待游戏启动' in owner.status_text.config.call_args.kwargs['text']
    else:
        g._settle_official_rule.assert_called_once_with(g.official_rules,plan,False,'核心未能按这份规则连接。')


def test_no_process_hook_reports_not_detected_without_fabricating_an_exit():
    g,d,_=game_diary();g.find_process=lambda:None;g.detach=Mock()
    assert m.ProcessHooker.attach(g) is False
    g.detach.assert_called_once_with(diagnostic_reason='process_not_detected')
    assert d.last_process_detection['detected'] is False
