"""Failure reproduction, consent and bounded-cost diagnostics. No game attach."""
import ast
import copy
import ctypes as C
import hashlib
import json
from pathlib import Path
import re
import struct
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import zipfile
import pytest
import diagnostic_incidents as incidents
import diagnostic_support as support
from runtime_diagnostics import RuntimeDiagnostics
from banker_capacity import BankerCapacity
from feedback import FeedbackStore
from diagnostic_report import feedback_summary

ROOT=Path(__file__).resolve().parents[1]


class Memory:
    def __init__(self):self.blocks={};self.reads=0
    def put(self,at,raw):self.blocks[at]=bytearray(raw)
    def value(self,at,fmt,*values):self.put(at,struct.pack(fmt,*values))
    def read(self,at,size):
        self.reads+=1
        for start,data in self.blocks.items():
            if start<=at and at+size<=start+len(data):return bytes(data[at-start:at-start+size])
        return None


def capacity_game():
    memory=Memory();base=0x180000000;kingdom=0x100000;player=0x110000;wallet=0x120000;klass=0x130000;fields=0x140000;static=0x150000
    for at,size in ((kingdom,256),(player,0x300),(wallet,256),(klass,0x180),(static,256)):
        memory.put(at,b'\0'*size)
    def write(at,fmt,value):
        raw=struct.pack(fmt,value)
        for start,data in memory.blocks.items():
            if start<=at and at+len(raw)<=start+len(data):data[at-start:at-start+len(raw)]=raw;return
        raise AssertionError(at)
    memory.write=write
    for at,value in ((kingdom+0x80,player),(player+0x10,1),(player+0xF0,wallet),
        (wallet,klass),(wallet+0x10,1),(wallet+0x78,player),(klass+0x80,fields),(klass+0xB8,static)):
        write(at,'<Q',value)
    write(player+0x220,'<B',1);write(wallet+0x54,'<i',40);write(wallet+0x51,'<B',1);write(klass+0x124,'<H',5)
    text_at=0x160000;type_at=0x170000
    names=[('TotalCapacity',0x54),('showCurrencyBag',0x51),('_playerRef',0x78),('_currencyBag',0x70),('<InfiniteMoney>k__BackingField',8)]
    table=b''
    for i,(name,offset) in enumerate(names):
        memory.put(text_at+i*0x100,name.encode()+b'\0'*(128-len(name)))
        memory.put(type_at+i*16,b'\0'*8+struct.pack('<I',0x20010)+b'\0'*4)
        table+=struct.pack('<QQQiI',text_at+i*0x100,type_at+i*16,klass,offset,0)
    memory.put(fields,table);memory.put(0x180000,b'Wallet'+b'\0'*122);memory.put(0x180100,b'\0'*128)
    write(klass+0x10,'<Q',0x180000);write(klass+0x18,'<Q',0x180100)
    for rva,value in (incidents.CAPACITY_BOUND,)+incidents.CAPACITY_ENTRIES:memory.put(base+rva,bytes.fromhex(value))
    memory.value(base+0x3FF6940,'<Q',0x2001601d)
    diary=RuntimeDiagnostics()
    core=NS(Core_GetLastError=lambda:b'Capacity: wallet_metadata_unavailable',Core_GetCheat=lambda code:0)
    g=NS(pid=73,h_process=1,module_base=base,core=core,read_mem=memory.read,_runtime_diagnostics=diary,
        _process_generation=2,_scene_generation=7,_workshop_lock=threading.RLock(),scene_identity=lambda:(1,kingdom,3,4,5,6,7),
        fingerprint_report={'compatibility':{'verified':True,'rule_set':'game247','profile':'synthetic-game247'}})
    return g,memory,dict(base=base,player=player,wallet=wallet,klass=klass,fields=fields,static=static)


def test_evidence_entries_exactly_match_the_shipping_native_guard():
    source=(ROOT/'capacity_hook_targets.h').read_text()
    parsed=[]
    for rva,kind,length,body in re.findall(r'\{(0x[0-9A-F]+),\s*(\d),\s*(\d+),\s*\{([^}]+)\}',source):
        data=bytes(int(v.strip(),16) for v in body.split(','));assert len(data)==int(length)
        parsed.append((int(rva,16),data.hex()))
    assert tuple(parsed)==incidents.CAPACITY_ENTRIES
    assert f'0x{incidents.CAPACITY_BOUND[0]:X}' in (ROOT/'wallet_capacity.h').read_text()


def test_failure_keeps_native_reason_metadata_prologue_and_legacy_token_without_writes():
    game,memory,at=capacity_game();before=copy.deepcopy(memory.blocks)
    incidents.record_native_failure(game,26,True)
    event=game._runtime_diagnostics.export(True)['native_failures'][-1]
    detail=event['guard_capture']
    assert event['reason']=='wallet_metadata_unavailable' and event['reason_attributed_to_request']
    assert detail['status']=='captured' and len(detail['entries'])==14
    assert all(row['status']=='original' for row in detail['entries'])
    assert detail['wallets'][0]['metadata']['native_infinite_money'] is False
    assert detail['wallets'][0]['metadata']['static_flag_unique']
    assert detail['legacy_usage_slot']['state']=='encoded_metadata_value'
    assert detail['legacy_usage_slot']['used_by_current_feature'] is False
    assert detail['cost']['read_calls']<384 and detail['cost']['requested_bytes']<24576
    assert memory.blocks==before
    text=json.dumps(event)
    assert all(hex(at[key]) not in text for key in ('player','wallet','klass','fields','static'))


@pytest.mark.parametrize('tamper,expected',[('field_owner','owner_layout_or_static_flag_mismatch'),
    ('field_offset','owner_layout_or_static_flag_mismatch'),('native_money',None),('field_count','field_count_out_of_range')])
def test_metadata_disambiguates_actual_guard_conditions(tamper,expected):
    game,memory,at=capacity_game()
    if tamper=='field_owner':memory.write(at['fields']+16,'<Q',0)
    if tamper=='field_offset':memory.write(at['fields']+24,'<i',0x58)
    if tamper=='native_money':memory.write(at['static']+8,'<B',1)
    if tamper=='field_count':memory.write(at['klass']+0x124,'<H',129)
    result=incidents._capacity_details(game)['wallets'][0]['metadata']
    assert result['reason']==expected
    if tamper=='native_money':assert result['native_infinite_money'] is True


def test_changed_entry_records_actual_prefix_without_accusing_other_mods():
    game,memory,at=capacity_game();rva=incidents.CAPACITY_ENTRIES[0][0]
    memory.put(at['base']+rva,b'\xe9\x01\x02\x03\x04')
    detail=incidents._capacity_details(game);entry=detail['entries'][1]
    assert entry['status']=='different' and entry['actual']=='e901020304'
    assert 'do not identify another mod' in detail['interpretation']


@pytest.mark.parametrize('condition,reason',[('unverified','build_not_verified_for_detailed_reads'),
    ('other_rules','build_not_verified_for_detailed_reads'),('busy','game_operation_busy'),('closed','game_not_connected')])
def test_unverified_closed_or_busy_capture_does_not_read_memory(condition,reason):
    game,memory,_=capacity_game()
    if condition=='unverified':game.fingerprint_report['compatibility']['verified']=False
    if condition=='other_rules':game.fingerprint_report['compatibility']['rule_set']='unknown'
    if condition=='busy':game._workshop_lock=NS(acquire=lambda **kwargs:False)
    if condition=='closed':game.h_process=None
    assert incidents._capacity_details(game)['reason']==reason and memory.reads==0


def test_scene_change_discards_pointers_and_partial_wallet_results():
    game,memory,_=capacity_game();original=game.scene_identity()
    game.scene_identity=Mock(side_effect=[original,(999,)+original[1:]])
    result=incidents._capacity_details(game)
    assert result['reason']=='scene_changed_during_capture' and 'wallets' not in result
    assert game._workshop_lock.acquire(blocking=False);game._workshop_lock.release()


def test_reader_has_request_byte_and_time_limits():
    game,_,at=capacity_game();reader=incidents.LimitedReader(game,clock=lambda:1.)
    for _ in range(384):reader.read(at['wallet'],1)
    with pytest.raises(incidents.EvidenceUnavailable,match='budget'):reader.read(at['wallet'],1)
    reader=incidents.LimitedReader(game,clock=lambda:1.);reader.bytes=24576
    with pytest.raises(incidents.EvidenceUnavailable,match='budget'):reader.read(at['wallet'],1)
    clocks=iter([1.,1.026]);reader=incidents.LimitedReader(game,clock=lambda:next(clocks))
    with pytest.raises(incidents.EvidenceUnavailable,match='budget'):reader.read(at['wallet'],1)


def test_duplicate_clicks_are_rate_limited_and_last_eight_failures_survive_event_flood():
    game,_,_=capacity_game()
    with patch.object(incidents,'_capacity_details',return_value={'status':'synthetic'}) as detail:
        for _ in range(50):incidents.record_native_failure(game,26,True)
    assert detail.call_count==1
    diary=game._runtime_diagnostics
    for _ in range(200):diary.event('ui_notice',message='test')
    report=diary.export(True)
    assert len(report['native_failures'])==8 and report['event_retention']['native_failures']==8
    assert report['native_failures'][-1]['guard_capture']['status']=='rate_limited'
    assert len(report['native_failure_captures'])==1 and report['native_failure_captures'][0]['guard_capture']['status']=='synthetic'
    assert 'native_failures' not in diary.export(False)
    assert 'guard_capture' not in str(diary.export(False)['last_native_failure'])


def test_capture_or_log_errors_cannot_change_the_feature_return_or_skip_cleanup():
    game,_,_=capacity_game();game.core.Core_SetCheat=Mock(return_value=False)
    value=BankerCapacity(game);value.prepare=Mock(return_value=NS(context=0x10000,enable=Mock()))
    value.bindings=NS(write=Mock());value.cleanup=Mock()
    game._runtime_diagnostics.native_failure=Mock(side_effect=OSError('synthetic'))
    assert value.set_enabled(True) is False
    game.core.Core_SetCheat.assert_called_once_with(26,1);value.cleanup.assert_called_once()
    assert game._runtime_diagnostics.diagnostic_health['failure_count']==1


def test_native_reason_is_saved_before_gate_cleanup_can_replace_it():
    game,_,_=capacity_game();game.core.Core_SetCheat=lambda *args:False
    value=BankerCapacity(game);value.prepare=Mock(return_value=NS(context=0x10000,enable=Mock()))
    value.bindings=NS(write=Mock());value.cleanup=lambda:setattr(game.core,'Core_GetLastError',lambda:b'other message after cleanup')
    assert value.set_enabled(True) is False
    assert game._runtime_diagnostics.export(True)['native_failures'][-1]['reason']=='wallet_metadata_unavailable'


@pytest.mark.parametrize('code,state,hexcode',[(259,'still_active',None),(0,'exited','0x00000000'),(0xC0000005,'exited','0xC0000005')])
def test_os_exit_code_remains_distinct_from_crash_causation(code,state,hexcode):
    def query(handle,out):C.cast(out,C.POINTER(C.c_ulong)).contents.value=code;return True
    fn=Mock(side_effect=query)
    with patch.object(C,'WinDLL',return_value=NS(GetExitCodeProcess=fn)):
        report=incidents.process_exit_state(123)
    assert report['state']==state and report['exit_code_hex']==hexcode and report['crash_confirmed'] is None
    if code==0xC0000005:assert report['exception_code_hint']=='access_violation'


def test_process_end_is_sampled_before_the_core_closes_the_existing_handle():
    from test_split_hud import m
    order=[];attached=[True]
    def detach():order.append('detach');attached[0]=False
    game=NS(pid=73,h_process=123,_runtime_diagnostics=RuntimeDiagnostics(),
        core=NS(Core_IsAttached=lambda:attached[0],Core_Detach=detach),
        audit_wallet=Mock(),clear_scene_caches=Mock())
    with patch.object(incidents,'process_exit_state',side_effect=lambda handle:order.append('query') or {'state':'exited','exit_code_hex':'0xC0000005'}):
        m.ProcessHooker.detach(game,diagnostic_reason='process_not_detected')
    assert order==['query','detach'] and game.h_process is None
    saved=game._runtime_diagnostics.export(True)['last_process_end']
    assert saved['pid']==73 and saved['disconnect_reason']=='process_not_detected'
    assert saved['exit_code_hex']=='0xC0000005'


def crash_xml(app='KingdomTwoCrowns.exe'):
    return f'''<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System>
      <Provider Name="Application Error"/><EventID>1000</EventID><TimeCreated SystemTime="2026-10-23T01:00:00Z"/>
      <Computer>SECRET_MACHINE</Computer><Security UserID="SECRET_SID"/></System><EventData>
      <Data Name="AppName">{app}</Data><Data Name="ExceptionCode">c0000005</Data>
      <Data Name="FaultingOffset">0000000000813c30</Data><Data Name="ModuleName">GameAssembly.dll</Data>
      <Data Name="ModuleVersion">2.4.3.0</Data><Data Name="ProcessId">0x1abc</Data>
      <Data Name="AppPath">C:\\Users\\example\\Game\\KingdomTwoCrowns.exe</Data>
      <Data Name="Extra">SECRET_UNRELATED_MESSAGE</Data></EventData></Event>'''


def test_system_error_parser_only_keeps_game_name_time_module_and_numeric_failure_fields():
    result=support.parse_crash_event(crash_xml());text=json.dumps(result)
    assert result['exception_code']=='c0000005' and result['module']=='GameAssembly.dll'
    assert result['game_pid']=='0x1abc' and 'SECRET' not in text and 'Users' not in text
    assert support.parse_crash_event(crash_xml('UnrelatedPrivateApp.exe')) is None
    assert support.parse_crash_event('malformed') is None
    assert support.parse_crash_event('x'*32769) is None


@pytest.mark.parametrize('repeat,expected_limit',[(False,False),(True,True)])
def test_windows_event_query_retries_timeout_closes_handles_and_enforces_eight_event_limit(repeat,expected_limit):
    xml=crash_xml();steps=[0]
    def next_event(handle,limit,events,timeout,flags,count):
        steps[0]+=1
        if steps[0]==1:C.set_last_error(1460);return False
        if steps[0]>2 and not repeat:C.set_last_error(259);return False
        events[0]=222;C.cast(count,C.POINTER(C.c_ulong)).contents.value=1;return True
    def render(context,event,flags,size,buffer,used,properties):
        data=(xml+'\0').encode('utf-16-le');C.cast(used,C.POINTER(C.c_ulong)).contents.value=len(data)
        if not buffer:C.set_last_error(122);return False
        C.memmove(buffer,data,len(data));return True
    api=NS(EvtQuery=Mock(return_value=900),EvtNext=Mock(side_effect=next_event),EvtRender=Mock(side_effect=render),EvtClose=Mock(return_value=True))
    with patch.object(C,'WinDLL',return_value=api):result=support.recent_game_crashes()
    assert result['limit_reached']==expected_limit
    assert len(result['events'])==(8 if repeat else 1)
    assert result['status']==('partial' if repeat else 'captured')
    assert api.EvtClose.call_args_list[-1].args==(900,)
    assert sum(call.args==(222,) for call in api.EvtClose.call_args_list)==len(result['events'])
    query=api.EvtQuery.call_args.args
    assert query[0] is None and query[1]=='Application' and '172800000' in query[2]
    assert "Data[@Name='AppName']='KingdomTwoCrowns.exe'" in query[2]


def test_individual_support_section_failure_keeps_other_evidence_and_no_game_calls():
    game=NS(pid=None,h_process=None,core=None)
    with patch.object(support,'loaded_game_modules',side_effect=OSError('synthetic')), \
         patch.object(support,'recent_game_crashes',return_value={'status':'captured','events':[]}):
        result=support.collect_support_evidence(game,'synthetic-r67','3.0.0 R67')
    assert result['loaded_modules']=={'status':'unavailable','error_type':'OSError'}
    assert result['trainer_file']['status']=='captured' and result['game_crash_events']['status']=='captured'


def test_file_identity_is_exact_cached_bounded_and_never_exports_the_path(tmp_path):
    path=tmp_path/'Private user folder'/'trainer_core.dll';path.parent.mkdir();path.write_bytes(b'synthetic core')
    support._hash_cache.clear();first=support.file_identity(path);second=support.file_identity(path)
    assert first['sha256']==hashlib.sha256(path.read_bytes()).hexdigest() and not first['cache_hit'] and second['cache_hit']
    assert str(path.parent) not in json.dumps(first) and 'loaded_image' in first['source']
    for i in range(8):
        p=tmp_path/f'core{i}.dll';p.write_bytes(str(i).encode());support.file_identity(p)
    assert len(support._hash_cache)==4
    secret=tmp_path/'developer_private_key.pem';secret.write_text('SYNTHETIC_NOT_A_KEY')
    assert support.file_identity(secret)['reason']=='unsupported_file_type'


@pytest.mark.parametrize('selected',[False,True])
def test_feedback_package_respects_opt_in_and_keeps_existing_tally_contract(tmp_path,selected):
    game,_,_=capacity_game();incidents.record_native_failure(game,26,True)
    collector=Mock(return_value={'game_crash_events':{'status':'captured','events':[]},'core_file':{'sha256':'synthetic'}})
    store=FeedbackStore(tmp_path)
    report=store.prepare(kind='问题反馈',category='金币、宝石与国库 / 钱袋溢出与补给',title='synthetic',description='synthetic steps',
        context={'trainer_version':'3.0.0','build':'failure-evidence-game243-20261023-r67','_runtime_diagnostics':game._runtime_diagnostics,'_support_capture':collector},
        include_logs=selected,include_fingerprint=False)
    with zipfile.ZipFile(report['zip_path']) as archive:
        manifest=json.loads(archive.read('附件清单.json'));data=json.loads(archive.read('运行信息.json'))
        body=archive.read('问题描述.md').decode();embedded=body.split('```json\n',1)[1].split('\n```',1)[0]
        assert json.loads(embedded)==data and manifest['selection']['logs']==selected
        assert 'https://tally.so/r/XxVDM4' in archive.read('提交说明.txt').decode()
        assert 'native_failures' in data['runtime_diagnostics'] if selected else 'native_failures' not in data['runtime_diagnostics']
        assert 'support_diagnostics' in data if selected else 'support_diagnostics' not in data
        assert not any(name.lower().endswith(('.dmp','.sav','.pem')) for name in archive.namelist())
        assert all(hashlib.sha256(archive.read(row['name'])).hexdigest()==row['sha256'] for row in manifest['entries'])
    assert collector.call_count==int(selected)


def test_optional_support_query_failure_does_not_prevent_problem_submission(tmp_path):
    store=FeedbackStore(tmp_path)
    report=store.prepare(kind='问题反馈',category='存档、崩溃与其他 / 正常游玩中崩溃',title='synthetic',description='synthetic',
        context={'_support_capture':Mock(side_effect=OSError('not available'))},include_logs=True,include_fingerprint=False)
    with zipfile.ZipFile(report['zip_path']) as archive:
        data=json.loads(archive.read('运行信息.json'))
    assert data['support_diagnostics']=={'status':'unavailable','error_type':'OSError'}


def test_disconnected_loader_evidence_is_distinct_from_process_modules(tmp_path,monkeypatch):
    import diagnostic_support as support
    import compatibility_checks
    root=tmp_path/'private_installation';nested=root/'BepInEx'/'core';nested.mkdir(parents=True)
    (nested/'BepInEx.Core.dll').touch();(root/'winhttp.dll').touch()
    monkeypatch.setattr(compatibility_checks,'resolve_game_installation',lambda *_:(root,'steam_installation_files',None))
    monkeypatch.setattr(support,'recent_game_crashes',lambda:{})
    game=NS(pid=None,h_process=None)
    result=support.collect_support_evidence(game)
    assert result['known_loader_files']['source']=='steam_installation_files'
    files={item['name']:item['present'] for item in result['known_loader_files']['files']}
    assert files['BepInEx/core/BepInEx.Core.dll'] and files['winhttp.dll'] and files['version.dll'] is False
    assert result['loaded_modules']['status']=='unavailable'
    assert 'private_installation' not in json.dumps(result)
    monkeypatch.setattr(compatibility_checks,'resolve_game_installation',lambda *_:(None,'game_installation',None))
    game.fingerprint_report={'files':{'version.dll':{'status':'ok'},'dinput8.dll':{'status':'absent'}}}
    result=support.collect_support_evidence(game)
    assert result['known_loader_files']['source']=='cached_game_fingerprint'
    files={item['name']:item['present'] for item in result['known_loader_files']['files']}
    assert files['version.dll'] and files['dinput8.dll'] is False and files['winhttp.dll'] is None


def test_unattached_module_enumeration_discards_reused_process(tmp_path,monkeypatch):
    import diagnostic_support as support
    import compatibility_checks
    monkeypatch.setattr(compatibility_checks,'resolve_game_installation',lambda *_:(tmp_path,'running_game_files',None))
    monkeypatch.setattr(support,'recent_game_crashes',lambda:{})
    module_query=Mock(return_value={'status':'captured','modules':[{'name':'version.dll'}]})
    monkeypatch.setattr(support,'loaded_game_modules',module_query)
    monkeypatch.setattr(support,'_observed_game_identity',Mock(side_effect=[(32,1.),(32,2.)]))
    evidence=support.collect_support_evidence(NS(pid=None,h_process=None,find_process=lambda:32))
    module_query.assert_called_once_with(32,tmp_path)
    assert evidence['process_scope']['observation']=='observed_without_attach'
    assert evidence['loaded_modules']==dict(status='unavailable',reason='process_changed_during_capture')


@pytest.mark.parametrize('logs',[False,True])
def test_feedback_export_keeps_action_summary_and_respects_optional_details(tmp_path,logs):
    from runtime_diagnostics import RuntimeDiagnostics
    from feedback import FeedbackStore
    diary=RuntimeDiagnostics()
    for i in range(20):
        diary.movement_check(dict(requested=1.5,accepted=True,coop_enabled=True,players=[
            dict(player=1,state='other_controller',walk=None),dict(player=2,state='confirmed',walk=3.0)]),2,i)
    for _ in range(40):
        diary.connection_check(77,2,'file_fingerprint','build_unverified',{'game_version':None})
    diary.resource_attempt(dict(currency=0,amount=5,native_phase='balance_delta_mismatch',phase='native_receipt',
                              balance_delta=0,wallet_before=dict(total_items=20)),2,19)
    assert len(diary.movement_checks)==12 and len(diary.connection_checks)==1
    report=FeedbackStore(tmp_path).prepare(kind='问题反馈',category='启动与游戏连接 / 软件无法启动',
        title='Synthetic run',description='Export test',context={'_runtime_diagnostics':diary},
        include_logs=logs,include_fingerprint=False)
    with zipfile.ZipFile(report['zip_path']) as bundle:data=json.loads(bundle.read('运行信息.json'))['runtime_diagnostics']
    assert data['last_movement_check']['players'][1]==dict(player=2,state='confirmed')
    assert data['last_connection_check']['stage']=='file_fingerprint'
    assert data['last_resource_attempt']['balance_delta']==0 and 'wallet_before' not in data['last_resource_attempt']
    assert all((key in data)==logs for key in ('movement_checks','resource_attempts','connection_checks'))


def test_readable_summary_distinguishes_unobserved_crash_and_declined_details():
    game,_,_=capacity_game();incidents.record_native_failure(game,26,True)
    summary=feedback_summary({'runtime_diagnostics':game._runtime_diagnostics.export(False)})
    assert 'wallet_metadata_unavailable' in str(summary) and '详细证据未选择' in str(summary)


def test_no_new_collection_is_wired_to_hud_frame_or_poll_callbacks():
    tree=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
    names={n.name:ast.unparse(n) for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
    for name in ('_draw_hud_frame','get_boss_status','maintain_custom_cheats'):
        assert all(word not in names[name] for word in ('collect_support_evidence','record_native_failure','recent_game_crashes','loaded_game_modules','file_identity'))
