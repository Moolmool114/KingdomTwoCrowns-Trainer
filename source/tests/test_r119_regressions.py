"""Coverage for card priority, first-enable timing and sound arbitration."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import Mock
import wave

import pytest

from context_hud import ContextCues, save_context_option
from payment_hud import overlaps
from test_advisor_lifecycle_r71 import Owner
from test_building_cards_r96 import nearby_buildings
from test_context_cues_r92 import fake_game, view_status
from test_split_hud import overlay, snapshot, tk_root
import software_sound as sound


@pytest.mark.parametrize('direction', (-1, 1))
def test_building_card_clips_at_the_edge_while_preserving_its_anchor(overlay, direction):
    data = snapshot()
    data['views'] = data['views'][:1]
    view = data['views'][0]
    view['rect'] = (0,0,1,1)
    view['_terrain_band'] = (.57,.71)
    position = direction * 9.85
    data['upgrade_cues'] = (dict(uid=9,x=position,player=1,label='Lv.5',state='ready',price=12,currency=0),)
    overlay.update_overlay(data)
    canvas = overlay.canvas
    card, = canvas.find_withtag('building_card')
    bounds = canvas.bbox(card)
    anchor = 640*(1+position/10)
    assert (bounds[0]+bounds[2])/2 == pytest.approx(anchor,abs=2)
    edge = 1280 if direction>0 else 0
    assert bounds[0]<edge<bounds[2]
    gently_moved = deepcopy(data)
    for key in ('cam_x','cam_min_x','cam_max_x'):
        gently_moved['views'][0][key] -= direction*.1
    assert not overlay.viewport_needs_layout(gently_moved, buildings_only=True)
    overlay.follow_projection(gently_moved)
    after = canvas.bbox(card)
    assert after[0]-bounds[0] == pytest.approx(direction*6,abs=1)
    assert after[0]<edge<after[2]
    moved = deepcopy(data)
    for key in ('cam_x','cam_min_x','cam_max_x'):
        moved['views'][0][key] -= direction*7.2
    assert overlay.viewport_needs_layout(moved, buildings_only=True)
    overlay.update_overlay(moved)
    assert not canvas.bbox('building_card')


def test_lower_npc_labels_leave_the_building_card_in_place(overlay):
    data = snapshot()
    data['views'] = data['views'][:1]
    data['views'][0].update(rect=(0,0,1,1),_terrain_band=(.52,.67))
    wall, _, upgrade, hermit, _ = nearby_buildings()
    data.update(upgrade_cues=(upgrade,),hermit_cues=(hermit,),on_screen_structures=[wall],on_screen_citizens=[])
    overlay.merge_bars_enabled = False
    overlay.update_overlay(data)
    c = overlay.canvas
    before = c.bbox('building_card')
    assert before
    data['on_screen_citizens'] = [dict(uid=i+1000,x=(i%7-3)*.055,name='工匠',role='worker',
                                     hp=1,max_hp=1,coins=i%4) for i in range(24)]
    overlay.update_overlay(data)
    assert c.bbox('building_card') == before
    npcs = [item for item in c.find_withtag('__hud_world')
            if c.type(item)=='text' and '工匠' in c.itemcget(item,'text') and c.bbox(item)]
    assert len(npcs) == len(data['on_screen_citizens'])
    assert set(c._npc_covered_uids) == set(range(1000,1024))
    assert all(c.bbox(item)[1]>=0 and not overlaps(before,c.bbox(item)) for item in npcs)


def test_upgrade_enable_restarts_only_its_sampler():
    owner = Owner()
    owner._advisor_window = None
    owner._advisor_facts = {'skills':{1:('ready',)},'upgrade_cues':('old',)}
    owner._load_user_preferences = dict
    owner._save_user_preferences = Mock()
    owner.upgrade_hint = SimpleNamespace(get=lambda:True)
    owner._advisor_option_values = lambda: {'upgrades':True}
    owner._advisor_wake = Mock()
    owner.hooker.scene_identity = lambda: (1,2)
    save_context_option(owner, 'upgrade_hint')
    assert owner._advisor_facts == {'skills':{1:('ready',)}}
    assert owner._advisor_wake.called and owner._hud_content_due==0.
    owner._advisor_pulse()
    assert not owner._workshop_executor.submit.called
    assert owner.root.after.call_args.args[0] == 150
    owner._latest_hud_status['_upgrade_candidates'] = (dict(uid=9),)
    owner._advisor_pulse()
    assert owner._workshop_executor.submit.call_count == 1


def test_context_enable_interrupts_existing_hermit_sampling_deadline(monkeypatch):
    game = fake_game()
    cues = ContextCues()
    rows = []
    def read(game, runtime, scene, status, now, hermit, upgrade):
        rows.append((hermit,upgrade))
        if upgrade:
            cues.upgrades[19] = dict(uid=19,_observed=now)
        return ()
    monkeypatch.setattr(cues, '_hermit_rows', read)
    cues.read(game,view_status(),hermit=True,now=10.)
    assert cues.due > 10.01
    result = cues.read(game,view_status(),hermit=True,upgrade=True,now=10.01)
    assert rows == [(True,False),(True,True)]
    assert result['_upgrade_candidates'][0]['uid'] == 19


def test_sound_is_local_async_with_alert_priority_and_immediate_mute(monkeypatch):
    from gc import collect
    from threading import Event
    now = [10.]
    monkeypatch.setattr(sound, 'monotonic', lambda:now[0])
    called = Event()
    play = Mock(side_effect=lambda *_:called.set())
    monkeypatch.setattr(sound.winsound, 'PlaySound', play)
    player = sound.SoundPlayer()
    directory = Path(player.paths['boss']).parent
    sources = json.loads((directory/'sources.json').read_text(encoding='utf-8'))
    for name, path in player.paths.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==sources['clips'][name]['wav_sha256']
        with wave.open(path,'rb') as clip:
            assert (clip.getnchannels(),clip.getsampwidth(),clip.getframerate())==(1,2,24000)
    # Finalize Tk font objects left by earlier tests on their owning thread.
    collect()
    def receive(operation):
        called.clear()
        operation()
        assert called.wait(2.)
    try:
        for key in ('enable','boss','breach'):
            receive(lambda:player.play(key))
        assert not player.play('confirm') and not player.play('boss')
        assert play.call_count == 3
        assert all(args.args[1] & sound.winsound.SND_ASYNC for args in play.call_args_list)
        receive(lambda:player.stop(alert_only=True))
        assert play.call_args.args == (None,0)
        receive(lambda:player.play('disable'))
        player.stop(alert_only=True)
        assert play.call_args.args[0].endswith('disable.wav')
        receive(player.stop)
        assert play.call_args.args == (None,0)
    finally:
        player.close()
        player._thread.join(2.)
