from array import array
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import wave

import pytest
import hud_compositor as comp
from shortcut_deck import DEFAULT_FIELDS, deck_items, selected_fields
from software_sound import AlertCues, CUES, SoundPlayer, custom_wav, sound_profile


def test_present_deadline_follows_submitted_frame_and_focus(monkeypatch):
    timer = [10.]
    monkeypatch.setattr(comp,'perf_counter',lambda:timer[0])
    monkeypatch.setattr(comp,'load_native',lambda _:None)
    monkeypatch.setattr(comp,'timing_key',lambda *_:'display-60')
    state = NS(result=0,visible=False,revision=0)
    presenter = NS(invalidate=Mock(),publish=Mock(),close=Mock(),set_focus=Mock(),state=lambda:state)
    monkeypatch.setattr(comp,'NativePresenter',lambda *_a,**_k:presenter)
    monkeypatch.setattr(comp,'FrameTiles',lambda _:NS(canvas=lambda *_,**__:None,tiles=()))
    monkeypatch.setattr(comp,'_canvas_hits',lambda _:None)
    app = comp.HudComposition('',offset_override=0.)
    process = (3,4)
    game = NS(pid=17,h_process=5,_camera_layout_key=process)
    status = dict(_projection_process=process,_projection_scene=('island',1),views=(
        dict(_camera=123,_camera_native=456,_terrain_band=(0.,1.),rect=(0.,0.,1.,1.),
             cam_min_x=-30.,cam_w=60.,player=1),))
    configure = lambda:app.configure(game,status,(1,0,0,1040,650),60,'','')
    blank = NS(canvas=None,map_popup=None)
    assert configure()
    timer[0] += 9.
    assert configure()                  # no export submitted yet
    app.publish(blank)
    app.set_focus(None,False)
    timer[0] += 8.
    assert configure()
    app.set_focus(111,True)
    state.revision = app.revision
    assert configure()                  # committed revision is authoritative
    assert app.first_presented
    app.set_focus(None,False)
    timer[0] += 18.
    assert configure()                  # a hidden, previously committed frame
    status['_projection_scene'] = ('island',2)
    app.set_focus(111,True)
    assert configure() and not app.first_presented
    app.publish(blank)
    timer[0] += 2.1
    with pytest.raises(comp.FirstFrameTimeout):
        configure()


@pytest.mark.parametrize('name,split',[
    ('warning_arrival',.20),('boss',.58),('breach',.24)
])
@pytest.mark.parametrize('side',['left','right'])
def test_factory_alert_channel_and_timing(name,split,side):
    path = Path(__file__).resolve().parents[1]/'assets/function_cues'/f'{name}_{side}.wav'
    with wave.open(str(path),'rb') as cue:
        assert cue.getnchannels()==2
        rate = cue.getframerate()
        frames = array('h')
        frames.frombytes(cue.readframes(cue.getnframes()))
    left,right = frames[::2],frames[1::2]
    split=round(rate*split)
    assert left[:split]==right[:split] and max(left[:split])>1000
    loud,silent = (left,right) if side=='left' else (right,left)
    assert max(loud[split:])>1000 and not any(silent[split:])


def test_custom_alert_is_bound_and_uses_the_same_channel_rule(tmp_path):
    original = tmp_path/'test.wav'
    with wave.open(str(original),'wb') as cue:
        cue.setparams((1,2,8000,0,'NONE',''))
        cue.writeframes(array('h',[10000]*800).tobytes())
    player = SoundPlayer(directory=tmp_path/'owned')
    player.set_custom('boss',original)
    with pytest.raises(ValueError):
        player.set_custom('../wrong',original)
    malformed = tmp_path/'bad.wav'
    malformed.write_bytes(b'not wav')
    with pytest.raises(ValueError):
        custom_wav(malformed)
    from collections import OrderedDict
    cache = OrderedDict()
    clip,_ = player._file((1,'boss','left',.5,'standard',True,3),cache,tmp_path)
    with wave.open(str(clip),'rb') as cue:
        assert cue.getnchannels()==2
        data = array('h')
        data.frombytes(cue.readframes(cue.getnframes()))
    assert tuple(data[:2])==(5000,5000) and tuple(data[-2:])==(5000,0)
    assert sound_profile({'volume':200,'events':{'boss':{'tone':[]},'unknown':{}}})=={
        'volume':100,'events':{'boss':dict(volume=100,mute=False,tone='standard',custom=False)}}


def test_alerts_follow_new_events_ignore_retained_frames_and_combine_sides():
    audio = Mock()
    overlay = NS(sound_enabled=True,_sounds=audio)
    cues = AlertCues()
    events = {'左侧':dict(waves=(('yellow',1,10.),)), '右侧':dict(waves=(('yellow',2,10.),))}
    cues.warnings(overlay,events,10.2,True)
    cues.warnings(overlay,events,10.3,True)
    audio.play.assert_called_once_with('warning_spawn','both')
    audio.reset_mock()
    cues.warnings(overlay,{'左侧':dict(waves=(('red',3,11.),))},11.,False)
    cues.warnings(overlay,{'左侧':dict(waves=(('red',3,11.),))},11.1,True)
    assert not audio.play.called
    status = dict(bosses_left=({'uid':21},), _projection_scene=1)
    cues.threats(overlay,status,True,12.,100.)
    cues.threats(overlay,status,True,12.2,100.2)
    audio.play.assert_called_once_with('boss','left')
    cues.threats(overlay,dict(status,bosses_right=({'uid':22},)),True,13.,101.)
    assert audio.play.call_args.args==('boss','right')
    broken = dict(breach=dict(side='左侧',time=102.,x=-80.),_projection_scene=1)
    cues.threats(overlay,broken,True,14.,102.)
    cues.threats(overlay,broken,True,14.,102.)
    assert audio.play.call_args.args==('breach','left') and audio.play.call_count==3
    assert CUES['warning_spawn'].priority < CUES['warning_arrival'].priority < CUES['breach'].priority


def test_shortcut_deck_frontier_filters_and_preserves_default_choices():
    status = {'front_walls':{'左侧':dict(x=-20.,hp=42,peak_max_hp=50)}}
    panels = {'左侧':dict(enemies=4,near=True,distance=7.)}
    legacy = deck_items(selected_fields(None),{},'君主',1.,1.,True,status,panels)
    assert len(legacy)==14 and not any('42/50' in label for label,_ in legacy)
    fields = selected_fields(['left','wall','threat','distance','invalid'])
    left, = deck_items(fields,{},'君主',1.,1.,True,status,panels)
    assert '42/50' in left[0] and '7 m' in left[0]
    status['navigation'] = {'_fog_ranges':((10.,50.),)}
    assert deck_items(fields,{},'君主',1.,1.,True,status,panels)==[]
    assert selected_fields([])==frozenset() and selected_fields('hide')==DEFAULT_FIELDS
