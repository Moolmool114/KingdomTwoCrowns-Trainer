"""Targeted checks for the agreement, shared HUD routes and stereo cue."""
from array import array
from collections import OrderedDict
from dataclasses import replace
from math import sqrt
from pathlib import Path
import struct
from types import SimpleNamespace as NS
from unittest.mock import Mock
import wave

import pytest

from advisor_model import AdvisorAlerts
from building_card_hud import DEFAULT_CARD_OPTIONS
from context_hud import active_upgrade_cues
import entity_hud
from hud_compositor import MAP_LOCATOR, InputTile, NativePresenter, Scene, View, load_native
from hud_support import RetainedHUDCanvas
import map_clock_hud
import map_focus_hud as locator
from software_sound import AlertCues, SoundPlayer
from startup_agreement import AGREEMENT_VERSION, agreement_document, notice_required
from test_consent_records_r85 import dialog
from test_hud_coverage_r108 import world_texts
from test_hud_display_r120 import visible
from test_split_hud import overlay, snapshot, tk_root
from test_upgrade_and_return_r94 import upgrade_case
from test_window_input_r126 import pump
from upgrade_hud import UpgradeEligibility
from warning_wave import draw_warning_waves

SOURCE=Path(__file__).resolve().parents[1]


def test_new_agreement_defaults_and_persists_explicit_different_preferences(ui_root,tmp_path):
    old=dict(agreement_version='2026-11-19.1',agreement_accepted=True,author_home_policy_version=1)
    d,state,events=dialog(ui_root,tmp_path,old)
    try:
        assert d.no_home.get() and d.no_remind.get() and d.required
        assert agreement_document('zh')['version']==AGREEMENT_VERSION!=old['agreement_version']
        d.no_remind.set(False)
        d.layout.canvas.yview_moveto(1.)
        ui_root.update()
        d.confirmation.set(d.document['confirmation_phrase'])
        assert d.confirm() and events==[(True,False)]
        assert state['no_open_home'] is True and state['no_remind'] is False
        assert notice_required(state,d.store)
        assert not notice_required(dict(state,no_remind=True),d.store)
    finally:
        if not d.closed:d.close()


def test_active_slots_supply_initial_clearance_without_querying_selected_payable(overlay,monkeypatch):
    game,status,candidate=upgrade_case()
    obj=candidate['uid']
    candidate.update(requires_region=True,_title='箭塔')
    game.ptr(game.player+0x278,obj)
    game.schemas['WorkableBuilding']['_coinIndicatorsP1']=0xb8
    game.schemas['CurrencyIndicator']={'_renderer':0x40}
    indicator,renderer,native,go=(game.alloc() for _ in range(4))
    game.kinds[indicator]='CurrencyIndicator'
    game.ptr(indicator+0x40,renderer)
    game.put(indicator+0x50,struct.pack('<Qii',obj,0,0))
    game.ptr(renderer+0x10,native)
    game.ptr(native+0x20,go)
    game.put(go+0x47,b'\1')
    game.ptr(obj+0xb8,game.listing([indicator]))
    lock=Mock()
    monkeypatch.setattr('advisor_reader.locked_query',lock)
    read=UpgradeEligibility()
    data=snapshot()
    data['views']=data['views'][:1]
    data['_upgrade_candidates']=(candidate,)
    data['building_occlusion']=((1,obj,go),)
    facts={'upgrade_cues':read.read(game,game.runtime,status,[(1,game.player,1)],10.)}
    data['upgrade_cues']=active_upgrade_cues(data,facts,10.,True)
    overlay.update_overlay(data,{})
    assert {'Lv.4','× 20'} <= set(world_texts(overlay.canvas))
    assert visible(overlay.canvas,'building_upgrade')
    overlay.building_card_options=replace(DEFAULT_CARD_OPTIONS,hide_on_interact=True)
    overlay.update_overlay(data,{})
    assert not visible(overlay.canvas,'building_upgrade')
    game.put(go+0x47,b'\0')
    facts={'upgrade_cues':read.read(game,game.runtime,status,[(1,game.player,1)],10.3)}
    assert not active_upgrade_cues(data,facts,10.3,True)
    assert active_upgrade_cues(data,facts,10.3,False)
    lock.assert_not_called()


def minimap_case():
    target=(17,'农庄',10.,101)
    navigation=dict(bounds=(-80.,80.),markers=(('农庄',10.,'#CBE18F'),),
                    player_x=0.,_targets=(target,),_scope=(2,1))
    return navigation,target


def test_compatibility_locator_grows_once_then_keeps_a_bright_anchor(ui_root,monkeypatch):
    navigation,target=minimap_case()
    canvas=RetainedHUDCanvas(ui_root,width=960,height=720)
    clock=[100.]
    monkeypatch.setattr(locator.time,'monotonic',lambda:clock[0])
    original=map_clock_hud._draw_navigation_frame
    redraw=Mock(wraps=original)
    monkeypatch.setattr(map_clock_hud,'_draw_navigation_frame',redraw)
    try:
        focus=(target,navigation['_scope'],108.)
        def draw(selected):
            canvas.begin_frame()
            map_clock_hud.draw_navigation(canvas,navigation,960,720,'Arial',True,False,focus=selected)
            canvas.end_frame()
        draw(None)
        assert not hasattr(canvas,'_map_focus_painter')
        base=tuple(canvas.find_all())
        draw(focus)
        painter=canvas._map_focus_painter
        width = 0
        for age in (.01,.24,.47,.67,.93,1.31,6.):
            clock[0]=100.+age
            painter._cancel()
            painter._tick()
            draw(focus)
            anchors=canvas.find_withtag(locator.ANCHOR_TAG)
            assert len(anchors)==9
            assert canvas.itemcget(anchors[1],'fill')==locator.LIGHT
            if age<locator.RIPPLE_SECONDS:
                box=canvas.bbox(painter.item)
                assert box[2]-box[0]>=width
                width=box[2]-box[0]
            else:
                assert painter.item is None and painter.timer is None
        assert width>=50
        clock[0]=108.1
        painter._cancel()
        painter._tick()
        draw(focus)
        assert painter.timer is None and not canvas.find_withtag(locator.TAG)
        visible=tuple(item for item in canvas.find_all() if canvas.itemcget(item,'state')!='hidden')
        assert visible==base and redraw.call_count==1
    finally:
        canvas.destroy()


def test_native_locator_reuses_textures_and_clears_with_scope_fog_or_fold(ui_root):
    navigation,target=minimap_case()
    canvas=RetainedHUDCanvas(ui_root,width=900,height=600)
    now=locator.time.monotonic()
    focus=(target,navigation['_scope'],now+locator.LOCATOR_SECONDS)
    def draw(data=navigation,**options):
        canvas.begin_frame()
        map_clock_hud.draw_navigation(canvas,data,900,600,'Arial',True,False,
                                      focus=focus,native_focus=True,**options)
        canvas.end_frame()
    try:
        draw()
        painter=canvas._map_focus_painter
        first,lock=painter.composition_tiles(now+.1)
        x,y,w,h,pixels,event,is_lock=first
        assert len(pixels)==w*h*4 and event==focus[2] and not is_lock
        later=painter.composition_tiles(now+2.)
        assert lock[-1] and later[0][4] is pixels and later[1][4] is lock[4]
        assert painter.timer is None and not canvas.find_withtag(locator.TAG)
        assert not painter.composition_tiles(now+8.)
        draw(collapsed=True)
        assert not painter.composition_tiles(now+.2)
        draw(dict(navigation,explored_ranges=((-80.,0.),)),fog=True)
        assert not painter.composition_tiles(now+.2)
        draw(dict(navigation,_scope=(3,1)))
        assert not painter.composition_tiles(now+.2)
        draw()
        assert locator._pixels.cache_info().currsize<=32
        assert painter.composition_tiles(now+.3)[0][4] is pixels
    finally:
        canvas.destroy()


def test_native_presenter_accepts_locator_effect_in_the_split_view(ui_root):
    presenter=NativePresenter(load_native(SOURCE/'hud_compositor.dll'),None,None,diagnostic=True)
    try:
        scene=Scene(1,1,-6000,-6000,320,480,60,2,0)
        scene.views[0]=View(0,0,0,0,320,240,-16.,32.,.5)
        scene.views[1]=View(0,0,0,240,320,240,-8.,32.,.5)
        clip=InputTile(130,1,-16,150,64,64,MAP_LOCATOR,0.,0.,.24,locator.locator_pixels())
        presenter.invalidate(1)
        presenter.publish(scene,(clip,))
        assert pump(ui_root,lambda:presenter.state().revision==1,timeout=1.6)
        state=presenter.state()
        assert state.result==0 and state.bytes==64*64*4
    finally:
        presenter.close()


def enemies(now,*rows,scope=1):
    return dict(scope=scope,time=now,rows=rows)


def actor(uid,x,*,wave=-1,standalone=True,retreat=False):
    return dict(uid=uid,native=100+uid,x=x,wave=wave,standalone_spawn=standalone,kind=0,retreat=retreat)


def defense(motion,**kw):
    return dict(_projection_process=(2,1),_projection_scene=1,
                navigation=dict(_scope=1,bounds=(-300.,300.),markers=(('王城',90.,'#AABBCC'),),
                                explored_ranges=((-80.,30.),)),
                _advisor_enemy_motion=motion,**kw)


@pytest.mark.parametrize('native',(False,True))
def test_cave_births_inside_or_without_wall_reach_the_wave_and_sound_sinks(ui_root,native):
    model=AdvisorAlerts()
    canvas=RetainedHUDCanvas(ui_root,width=960,height=640)
    sound=Mock()
    overlay=NS(sound_enabled=True,_sounds=sound)
    bounds=(22,400,938,424)
    walls={'左侧':dict(x=-40.,hp=100.,peak_max_hp=100.,lvl=3)}
    options=dict(frontline=True)
    try:
        model.update(defense(enemies(10.),front_walls=walls),{},options,10.)
        painter=draw_warning_waves(canvas,model.wave_panels,bounds,True,scope=1,now=10.,native=native)
        painter.clock=lambda:10.6
        # Both caves lie in the right half of the island coordinates, but they
        # are on opposite sides of the real kingdom centre.
        sample=enemies(10.5,actor(1,25.),actor(2,135.))
        model.update(defense(sample,front_walls=walls),{'scope':('late worker',)},options,10.5)
        assert not model.panels
        assert set(model.wave_panels)=={'左侧','右侧'}
        draw_warning_waves(canvas,model.wave_panels,bounds,True,scope=1,now=10.6,native=native)
        if native:
            assert len(painter.composition_tiles())==2 and painter.timer is None
        else:
            assert len(painter.active)==2 and painter.timer is not None
        cues=AlertCues()
        cues.warnings(overlay,model.wave_panels,10.6,True)
        cues.warnings(overlay,model.wave_panels,10.7,True)
        sound.play.assert_called_once_with('warning_spawn','both')
        # A second distinct cave release need not wait for the old 8 s side cooldown.
        sample=enemies(12.25,*sample['rows'],actor(3,130.,wave=0))
        model.update(defense(sample,front_walls=walls),{},options,12.25)
        assert tuple(model.wave_panels)==('右侧',)
        assert model.wave_panels['右侧']['waves'][0][0]=='yellow'
    finally:
        canvas.destroy()


def test_fog_retreated_actors_single_missed_sample_and_resuming_do_not_replay():
    model=AdvisorAlerts()
    opts=dict(frontline=True,map_fog=True)
    model.update(defense(enemies(10.)),{},opts,10.)
    old=actor(1,25.)
    model.update(defense(enemies(10.5,old,actor(2,130.),actor(3,-70.,retreat=True))),{},opts,10.5)
    assert tuple(model.wave_panels)==('左侧',)
    model.update(defense(enemies(11.5)),{},opts,11.5)
    model.update(defense(enemies(11.75,old)),{},opts,11.75)
    assert model.event_serial==1
    model.update(defense(enemies(12.,old)),{},opts,12.,paused=True)
    model.update(defense(enemies(12.5,old,actor(4,5.))),{},opts,12.5)
    assert not model.wave_panels and model.event_serial==1
    model.update(dict(defense(enemies(13.,actor(5,0.),scope=2)),_projection_scene=2),{},opts,13.)
    assert not model.wave_panels


def test_assigning_a_wave_number_to_a_live_cave_actor_is_not_a_second_spawn():
    model=AdvisorAlerts()
    opts=dict(frontline=True)
    model.update(defense(enemies(10.)),{},opts,10.)
    model.update(defense(enemies(10.5,actor(1,25.,wave=0))),{},opts,10.5)
    model.update(defense(enemies(12.25,actor(1,25.,wave=3,standalone=False))),{},opts,12.25)
    assert not model.wave_panels and model.event_serial==1


def test_live_enemy_registry_path_marks_a_real_non_numbered_enemy(monkeypatch):
    obj,native,go=1000,1200,1400
    managers,kingdom,enemy_manager=2000,3000,4000
    fields={'_type':0x48,'damageable':0x40,'<waveType>k__BackingField':0x60,'<waveID>k__BackingField':0x64}
    raw=bytearray(0x78)
    struct.pack_into('<Q',raw,0,800)
    struct.pack_into('<Q',raw,0x10,native)
    struct.pack_into('<Qii',raw,0x40,63,0,0)
    struct.pack_into('<ii',raw,0x60,0,-1)
    ptr={managers+0x38:enemy_manager,enemy_manager+0xC8:5000,native+0x20:go,obj+0x10:native}
    runtime=NS(fields=lambda _:fields,class_name=lambda _:'Troll')
    reader=NS(h_process=True,pid=7,module_base=99,_get_workshop_runtime=lambda:runtime,
              read_ptr=lambda at:ptr.get(at,0),
              read_mem=lambda at,size:bytes(raw) if (at,size)==(obj,0x78)
              else b'\1' if (at,size)==(go+0x47,1) else b'\xff'*4 if at==obj+0x64 else None,
              get_transform_x=lambda _:125.)
    monkeypatch.setattr(entity_hud,'hashset_items',lambda _reader,container:(obj,) if container==5000 else ())
    monkeypatch.setattr(entity_hud,'damage_info',lambda *args:True)
    assert entity_hud.map_enemy_positions(reader,managers,kingdom,(-300.,300.))==((125.,False),)
    row,=reader._map_enemy_motion['rows']
    assert row['standalone_spawn'] and row['wave']==-1


def channels(path):
    stereo=array('h')
    with wave.open(str(path),'rb') as clip:
        assert clip.getnchannels()==2
        rate=clip.getframerate()
        stereo.frombytes(clip.readframes(clip.getnframes()))
    return rate,stereo[::2],stereo[1::2]


def rms(values):
    return sqrt(sum(v*v for v in values)/len(values))


@pytest.mark.parametrize('side',('left','right','both'))
def test_yellow_cue_direction_is_audible_from_the_first_onset(side):
    rate,left,right=channels(SOURCE/'assets/function_cues'/f'warning_spawn_{side}.wav')
    onset=round(.135*rate)
    metal=round(.19*rate)
    first,other=(right,left) if side=='right' else (left,right)
    assert rms(first[:onset])>5*rms(other[:onset])>0
    assert rms(first[metal:round(.43*rate)])>350
    assert not any(other[metal:round(.43*rate)])
    if side=='both':
        delay=round(.49*rate)
        assert rms(right[delay:delay+onset])>5*rms(left[delay:delay+onset])>0
        assert not any(left[delay+metal:])


def test_custom_yellow_and_two_sided_route_do_not_change_boss_contract(tmp_path):
    player=SoundPlayer(directory=tmp_path/'owned')
    source=SOURCE/'assets/cue_inputs/knock.wav'
    player.set_custom('warning_spawn',source)
    for index,side in enumerate(('left','both'),1):
        clip,_=player._file((index,'warning_spawn',side,.7,'standard',True,1),OrderedDict(),tmp_path)
        rate,left,right=channels(clip)
        cut=(len(left)-round(.07*rate))//2
        assert rms(left[:cut])>5*rms(right[:cut])>0
        assert not any((right if side=='left' else left)[cut:])
