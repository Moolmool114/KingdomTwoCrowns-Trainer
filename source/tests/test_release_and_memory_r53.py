"""Regressions for actual refresh failure, full releases and memory exemptions."""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import json
import threading
import tkinter as tk

import pytest

from feature_memory import FeatureMemory, clean_snapshot, MEMORY_EXEMPT_CHEATS
from feature_memory_ui import FeatureMemoryUI
from hud_support import visual_signature
from release_version import version_key, display_version, remote_version
from test_split_hud import m
from test_hud_motion_r40 import render_owner
from test_feature_memory_r37 import owner, drain
from test_advanced_rules_r51 import env
from rule_runtime import OwnedPatch


@pytest.mark.parametrize('value,expected',[
    ('3.0.0',(3,0,0,0)),('v2.6.3',(2,6,3,0)),('3.0.0 R53',(3,0,0,53)),
    ('v3.0.0-R100',(3,0,0,100)),(' 3.0.0r9 ',(3,0,0,9)),('3.1',(3,1,0,0)),
    ('invalid',(0,0,0,0)),(None,(0,0,0,0))])
def test_complete_release_parser(value,expected):
    assert version_key(value)==expected
    assert m.parse_version_tuple(value)==expected


@pytest.mark.parametrize('lower,higher',[
    ('3.0.0 R9','3.0.0 R10'),('3.0.0 R53','3.0.0 R100'),
    ('3.0.0','3.0.0 R1'),('3.0.0 R999','3.0.1'),('3.0.9 R99','3.1.0 R1')])
def test_revision_is_numeric_and_follows_base_version(lower,higher):
    assert version_key(lower)<version_key(higher)


@pytest.mark.parametrize('data,expected',[
    ({'version':'v3.0.0-R54'},'3.0.0 R54'),
    ({'version':'3.0.0','revision':'R54'},'3.0.0 R54'),
    ({'version':'3.0.0','revision':54},'3.0.0 R54'),
    ({'version':'3.0.0','build':'official-20261019-r54'},'3.0.0 R54'),
    ({'version':'3.0.0','build_id':'official-r54'},'3.0.0 R54'),
    ({'version':'3.0.0','tag_name':'v3.0.0-R54'},'3.0.0 R54'),
    ({'version':'3.0.0','download_url':'https://ghfast.top/https://github.com/owner/repo/releases/download/v3.0.0-R49/file.zip'},'3.0.0 R49'),
    ({'version':'3.0.0','tag_name':'v2.6.3-R54'},'3.0.0'),
    ({'version':'3.0.0','changelog':'R999 is discussed here'},'3.0.0'),
    ({'version':'3.0.0','revision':True},'3.0.0'),({'version':'bad'},''),({},'')])
def test_new_and_existing_update_feeds(data,expected):
    assert remote_version(data)==expected


class Widget:
    def __init__(self):self.options={}
    def config(self,**kwargs):self.options.update(kwargs)
    def winfo_exists(self):return True


class InlineThread:
    def __init__(self,target,**kwargs):self.target=target
    def start(self):self.target()


@pytest.mark.parametrize('revision,has_update',[(52,False),(53,False),(54,True),(100,True)])
def test_real_manual_update_path_compares_and_displays_revision(revision,has_update):
    app=NS(root=NS(after=lambda _,fn:fn()),show_new_version_dialog=Mock())
    label=Widget();button=Widget()
    with patch.object(m,'APP_DISPLAY_VERSION','3.0.0 R53'), \
         patch.object(m,'fetch_cloud_version_info',return_value=({'version':f'3.0.0 R{revision}'},None)), \
         patch.object(m.threading,'Thread',InlineThread):
        m.TrainerGUI.check_for_updates_ui(app,label,button)
    assert 'v3.0.0 R53' in label.options['text']
    assert app.show_new_version_dialog.called is has_update
    assert button.options['state']=='normal'
    if has_update:assert f'R{revision}' in label.options['text']


def test_silent_probe_uses_the_same_revision_order():
    app=NS(root=NS(after=lambda _,fn:fn()),log=Mock())
    with patch.object(m,'APP_DISPLAY_VERSION','3.0.0 R53'), \
         patch.object(m,'fetch_cloud_version_info',return_value=({'version':'3.0.0 R54'},None)), \
         patch.object(m.threading,'Thread',InlineThread):m._run_cloud_security_probe(app)
    assert 'R54' in app.log.call_args.args[0]
    assert m.APP_DISPLAY_VERSION==display_version(m.APP_VERSION,m.BUILD_ID)


def test_information_integer_sides_reach_the_real_refresh_path():
    now=[100.];app=render_owner(now)
    information={'units':{-1:{'archer':3},1:{'archer':4}},'_scope':(1,2)}
    app._latest_hud_status['kingdom_information']=information
    with patch.object(m,'memory_allowed',return_value=True), \
         patch.object(m.time,'monotonic',side_effect=lambda:now[0]), \
         patch.object(m.time,'perf_counter',side_effect=lambda:now[0]), \
         patch.object(m,'refresh_projection',side_effect=lambda r,s:s):
        m.TrainerGUI._render_overlay_frame(app)
        count=app.overlay.update_overlay.call_count
        now[0]+=.1;information['units'][-1]['archer']=5
        m.TrainerGUI._render_overlay_frame(app)
        assert app.overlay.update_overlay.call_count==count+1


def test_signature_keeps_numeric_values_and_existing_camera_and_private_filters():
    data={'views':[{'cam_x':1.,'cam_w':30.,'player_x':4.,'_id':1}],
          'kingdom_information':{'units':{-1:{'archer':3},1:{'archer':4}},'_scope':(1,2)}}
    original=visual_signature(data)
    data['views'][0].update(cam_x=3.,player_x=9.,_id=2)
    data['kingdom_information']['_scope']=(3,4)
    assert visual_signature(data)==original
    data['kingdom_information']['units'][1]['archer']=5
    assert visual_signature(data)!=original


@pytest.mark.parametrize('enabled',[False,True])
def test_exempt_state_is_never_captured_or_replayed(enabled):
    snapshot=clean_snapshot({'cheats':{'preserve_camps':enabled,'free_spend':True},
                             'workshop':{'TIME':True},'hud':{'minimap_enabled':True}})
    assert snapshot['cheats']=={'free_spend':True}
    assert snapshot['workshop']=={'TIME':True} and snapshot['hud']=={'minimap_enabled':True}


@pytest.mark.parametrize('mode',['save','global'])
def test_old_profiles_drop_the_exempt_switch_without_changing_other_entries(tmp_path,mode):
    path=tmp_path/'memory.json'
    snapshot={'cheats':{'preserve_camps':True,'free_spend':True}}
    path.write_text(json.dumps({'schema':1,'enabled':True,'mode':mode,
        'profiles':{'external:a':{'label':'A','enabled':True,'snapshot':snapshot}},
        'global':{'external':snapshot}}),encoding='utf-8')
    store=FeatureMemory(path)
    assert store.recall('external:a')['cheats']=={'free_spend':True}
    assert store.remember('external:a',{'cheats':{'preserve_camps':False,'free_spend':False}})
    store.flush()
    assert FeatureMemory(path).recall('external:a')['cheats']=={'free_spend':False}


@pytest.mark.parametrize('enabled',[False,True])
def test_display_clear_leaves_exempt_switch_exactly_as_it_was(enabled):
    app=NS(cheat_states={'preserve_camps':enabled,'free_spend':True},update_cheat_ui=Mock(),
           hooker=NS(),monarch_speed=Mock(),npc_speed=Mock(),overlay=NS(map_popup=None),
           _workshop_states={},paint_workshop_switch=Mock())
    FeatureMemoryUI._memory_clear_display(app)
    assert app.cheat_states=={'preserve_camps':enabled,'free_spend':False}


def test_exempt_native_patch_stays_installed_but_manual_close_still_restores(env):
    rules,game,b=env
    for name,key,address in [('camp','preserve_camps',0x910000),('pike','pike_durability',0x920000)]:
        game.put(address,b'A');p=OwnedPatch(b,address,b'A',b'B');p.enable()
        rules.patches[name]=p;rules.enabled[key]=True
    game.writes.clear();rules.close(exclude=MEMORY_EXEMPT_CHEATS)
    assert game.read_mem(0x910000,1)==b'B' and rules.enabled['preserve_camps']
    assert not any(address==0x910000 for address,_ in game.writes)
    assert game.read_mem(0x920000,1)==b'A' and not rules.enabled['pike_durability']
    rules.close()
    assert game.read_mem(0x910000,1)==b'A' and not rules.enabled['preserve_camps']


def configure_transition_game(app):
    game=app.hooker
    native={code:True for code in (0,2,6,10,25,26)}
    game.core=NS(Core_GetCheat=lambda code:native.get(code,False),Core_SetProtectedPickups=Mock())
    def switch(code,enabled):native[code]=enabled;return True
    game.set_cheat=Mock(side_effect=switch)
    game.restore_monarch_speed=Mock();game.set_npc_speed=Mock(return_value=True)
    game._advanced_rules=NS(enabled={'preserve_camps':True},close=Mock())
    app._memory_release_except_whitelist=lambda rules:FeatureMemoryUI._memory_release_except_whitelist(app,rules)
    return native


@pytest.mark.parametrize('enabled',[False,True])
@pytest.mark.parametrize('guard',[False,True])
@pytest.mark.parametrize('mode',['save','global'])
@pytest.mark.parametrize('profile_enabled',[False,True])
def test_all_memory_settings_leave_camp_service_live(tmp_path,enabled,guard,mode,profile_enabled):
    app=owner(tmp_path)
    app.feature_memory.data.update(enabled=enabled,guard=guard,mode=mode)
    app.feature_memory.data['profiles'][app._memory_current_key]['enabled']=profile_enabled
    native=configure_transition_game(app)
    app.memory_leave();drain(app)
    assert app.hooker.h_process==1
    rules=app.hooker._advanced_rules
    assert rules.enabled['preserve_camps']
    rules.close.assert_called_once_with(exclude=MEMORY_EXEMPT_CHEATS)
    assert native[26] and app.hooker._wallet_travel_guard
    assert not any(value for key,value in native.items() if key!=26)
    app.hooker.set_npc_speed.assert_called_once_with(1.)
    app.hooker.restore_monarch_speed.assert_called_once()


def test_restore_does_not_toggle_exempt_switch_from_stale_snapshot(ui_root,tmp_path):
    app=owner(tmp_path);app._camp_speed=tk.IntVar(master=ui_root,value=4)
    app.cheat_states={'preserve_camps':True,'free_spend':False}
    app._feature_configs=[{'id':key} for key in app.cheat_states]
    app.hooker.scene_identity=lambda:(1,2)
    app._memory_restore_step=Mock()
    app.restore_feature_snapshot({'cheats':{'preserve_camps':False,'free_spend':True}})
    assert app._memory_restore_queue==[('cheat','free_spend',True)]
    assert app.cheat_states['preserve_camps']
