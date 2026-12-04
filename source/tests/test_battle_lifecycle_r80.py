from types import SimpleNamespace as NS
from unittest.mock import Mock
from campaign_tools_ui import CampaignToolsUI
from pathlib import Path

def test_native_reuse_checks_gate_frames_before_writing_code_or_epoch():
    source=(Path(__file__).resolve().parents[1]/'battle_observer_native.h').read_text(encoding='utf8')
    configure=source.split('EXPORT_API int __cdecl Core_BattleObserverConfigure',1)[1].split('EXPORT_API int __cdecl Core_BattleObserverStop',1)[0]
    assert configure.index('BattleObserverThreads threads;')<configure.index('clearTapSpans(true)')<configure.index('BattleObserverBuildGates()')<configure.index('BattleObserverWrite(BattleObserverRing(),&header')
    assert 'context.Rip<g_BattleObserverBlock+0x10000' in source

def test_observer_follows_battle_option_and_ready_scene_without_render_reads():
    ui=CampaignToolsUI();close=Mock();submit=Mock()
    ui.hooker=NS(h_process=1,_battle_observation_requested=False)
    ui._campaign_options={'battle':False};ui._protected_scene_was_ready=True
    ui._advisor_reader=NS(campaign=NS(close=close));ui._workshop_executor=NS(submit=submit)
    for _ in range(10):ui._campaign_sync_observer()
    assert not submit.called and not ui.hooker._battle_observation_requested
    ui._campaign_options['battle']=True;ui._campaign_sync_observer()
    assert ui.hooker._battle_observation_requested and not submit.called
    ui._protected_scene_was_ready=False;ui._campaign_sync_observer()
    submit.assert_called_once_with(close)
    for _ in range(10):ui._campaign_sync_observer()
    assert submit.call_count==1
    ui._protected_scene_was_ready=True;ui._campaign_sync_observer()
    ui._campaign_options['battle']=False;ui._campaign_sync_observer()
    assert submit.call_count==2 and not ui.hooker._battle_observation_requested
