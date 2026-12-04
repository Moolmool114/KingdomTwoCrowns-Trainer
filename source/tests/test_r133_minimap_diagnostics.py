"""The new search route and automatic summaries use synthetic data only."""
from collections import OrderedDict
from copy import deepcopy
import json
import logging
from pathlib import Path
from queue import Queue
from time import monotonic, sleep
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

import advisor_ui
import automatic_diagnostics as diagnostic
from hud_compositor import FrameTiles, HudComposition, MAP_LOCATOR, MAP_LOCATOR_LOCK, Scene, TILE_LIMIT, View
from hud_support import RetainedHUDCanvas
from map_clock_hud import draw_navigation
from map_focus_hud import LOCATOR_SECONDS, time
from test_consent_records_r85 import dialog
from test_split_hud import m

ENDPOINT = 'https://diagnostics.example.test/api/diagnostics/v1'


def test_icon_and_point_follow_actual_map_art_and_keep_edges(ui_root):
    target=(4,'农庄',-79.9,101)
    nav=dict(bounds=(-80.,80.),markers=(('农庄',target[2],'#CBE18F'),),
             player_x=0.,_targets=(target,),_scope=(1,2))
    canvas=RetainedHUDCanvas(ui_root,width=800,height=520)
    now=time.monotonic()
    focus=(target,nav['_scope'],now+LOCATOR_SECONDS)
    def draw(mode):
        canvas.begin_frame()
        draw_navigation(canvas,nav,800,520,'Arial',True,False,mode=mode,focus=focus,native_focus=True)
        canvas.end_frame()
        return canvas._map_focus_painter
    try:
        icon=draw('panorama').target
        assert icon.icon and icon.x<120
        point=draw('text')
        assert not point.target.icon
        projection=canvas._map_focus_projection
        assert point.target.x==round(projection[5]+(target[2]-projection[3])/
                                     (projection[4]-projection[3])*(projection[6]-projection[5]))
        assert {t[-1] for t in point.composition_tiles(now+.14)}=={False,True}
        assert all(t[0]+t[2]>0 and t[1]+t[3]>0 for t in point.composition_tiles(now+.14))
        assert len(point.composition_tiles(now+2.))==2  # Wait for the displayed native frame.
        assert not point.composition_tiles(now+LOCATOR_SECONDS+.05)
    finally:
        canvas.destroy()


def test_bridge_publishes_intersecting_pair_in_a_full_view_and_rejects_outside(ui_root,monkeypatch):
    width,height=390,235
    canvas=RetainedHUDCanvas(ui_root,width=width,height=height)
    canvas._map_focus_painter=NS(composition_tiles=lambda now:(
        (-17,45,64,64,b'\x00'*(64*64*4),.08,False),
        (-7,51,24,28,b'\x00'*(24*28*4),.08,True),
        (-90,40,64,64,b'\x00'*(64*64*4),.08,False),
        (width,40,64,64,b'\x00'*(64*64*4),.08,False)))
    scene=Scene(1,1,0,0,width,height,60,1,0.)
    scene.views[0]=View(0,0,0,0,width,height,-10.,20.,.5)
    bridge=NS(players=(1,),backend=NS(),scene=scene,presenter=Mock(),first_revision=None,
              hit_frames=OrderedDict(),focus=(None,False))
    def full_canvas(frame, index, *_, **__):
        for _ in range(TILE_LIMIT):
            frame.image(index,2,2,1,1,b'\xff'*4,0,None,0.)
    monkeypatch.setattr(FrameTiles,'canvas',full_canvas)
    try:
        HudComposition.publish(bridge,NS(canvas=canvas,map_popup=None))
        _,tiles=bridge.presenter.publish.call_args.args
        assert all(tile.moving==0 for tile in tiles[:TILE_LIMIT])
        assert [(tile.x,tile.moving) for tile in tiles[TILE_LIMIT:]]==[(-17,MAP_LOCATOR),(-7,MAP_LOCATOR_LOCK)]
    finally:
        canvas.destroy()


def test_selected_result_uses_one_sound_and_only_valid_rows(monkeypatch):
    tap=Mock()
    monkeypatch.setattr('software_sound.play_ui',tap)
    row=dict(target=(4,'农庄',20.,4),scope=(1,2),x=20.)
    selection=Mock(side_effect=[None,row,row,dict(row,target=(5,'马厩',20.,5))])
    app=NS(_advisor_current_selection=selection,overlay=NS(map_pan=Mock(),map_rest=Mock()),
           minimap_zoom=NS(get=lambda:2.),_latest_hud_status={'navigation':{}})
    assert not advisor_ui.AdvisorUI._advisor_focus(app)
    assert all(advisor_ui.AdvisorUI._advisor_focus(app) for _ in range(3))
    assert [call.args[1] for call in tap.call_args_list]==['map_located','map_located']
    assert app.overlay.map_pan.focus.call_count==2


def test_owned_focus_handoff_keeps_static_layout(monkeypatch):
    foreground=[101]
    game_rect=(100,10,20,900,650)
    win=NS(GetForegroundWindow=lambda:foreground[0],
           GetWindowThreadProcessId=lambda _win,ptr:setattr(ptr._obj,'value',m.os.getpid()))
    monkeypatch.setattr(m,'user32',win)
    owner=NS(hooker=NS(get_game_window_rect=lambda:game_rect),overlay=Mock())
    assert m.TrainerGUI._hud_surface_state(owner,10.)==(True,True)
    foreground[0]=102
    assert m.TrainerGUI._hud_surface_state(owner,10.01)==(True,False)
    owner.overlay.set_hud_focus.assert_called_with(102,True)


@pytest.mark.parametrize('opt_in',(False,True))
def test_agreement_sets_explicit_opt_in_only(ui_root,tmp_path,monkeypatch,opt_in):
    monkeypatch.setattr(diagnostic,'REPORTING_PAUSED',False)
    monkeypatch.setattr(diagnostic,'configured_endpoint',lambda:ENDPOINT)
    d,prefs,_=dialog(ui_root,tmp_path)
    try:
        assert d.diagnostic_option is not None
        assert not d.diagnostic_opt_in.get()
        d.diagnostic_opt_in.set(opt_in)
        d.layout.canvas.yview_moveto(1.)
        ui_root.update()
        d.confirmation.set(d.document['confirmation_phrase'])
        assert d.confirm()
        assert diagnostic.opted_in(prefs,ENDPOINT) is opt_in
        assert not diagnostic.opted_in(prefs,ENDPOINT.replace('example','new'))
    finally:
        if not d.closed:d.close()


def test_paused_diagnostics_preserves_consent_and_skips_the_collector(ui_root,tmp_path,monkeypatch):
    monkeypatch.setattr(diagnostic,'REPORTING_PAUSED',True)
    diagnostic.configured_endpoint.cache_clear()
    collector=Mock()
    monkeypatch.setattr(diagnostic,'Collector',collector)
    d,prefs,_=dialog(ui_root,tmp_path)
    try:
        previous=diagnostic.consent_value(ENDPOINT,True)
        prefs[diagnostic.KEY]=previous
        assert d.diagnostic_endpoint is None
        assert d.diagnostic_option is None
        d.layout.canvas.yview_moveto(1.)
        ui_root.update()
        d.confirmation.set(d.document['confirmation_phrase'])
        assert d.confirm()
        assert prefs[diagnostic.KEY]==previous
        owner=NS(root=NS(),_load_user_preferences=lambda:prefs)
        diagnostic.sync_owner(owner,'4.0.0 R141','test-pause',logging.Logger('R141 diagnostics'))
        collector.assert_not_called()
    finally:
        diagnostic.configured_endpoint.cache_clear()
        if not d.closed:d.close()


def test_worker_omits_private_fields_retries_and_discards_after_opt_out(tmp_path):
    consent=diagnostic.consent_value(ENDPOINT,True)
    prefs=tmp_path/'preferences.json'
    prefs.write_text(json.dumps(dict(agreement_accepted=True,automatic_diagnostics=consent)),encoding='utf-8')
    sent=Queue()
    def send(endpoint,body):
        sent.put((endpoint,json.loads(body)))
        return True
    logger=logging.Logger('R133 diagnostics')
    directory=tmp_path/'pending'
    worker=diagnostic.Collector(logger,directory,prefs,ENDPOINT,'4.0.0 R133','test-r133',consent,transport=send)
    worker.activate()
    try:
        try:
            raise ValueError(r'D:\private\Alice; account diagnostic@example.test')
        except ValueError:
            logger.exception('[IRRELEVANT] fake log that stays here')
            logger.exception('[HUD_FRAME_FAILED] private notes')
        endpoint,report=sent.get(timeout=7)
        assert endpoint==ENDPOINT and report['event']=='HUD_FRAME_FAILED'
        assert diagnostic.valid_report(report)
        assert not any(term in json.dumps(report) for term in ('Alice','account','private','email'))
        assert worker.pending.maxsize==12
        worker.transport=lambda *_:False
        pending=deepcopy(report)
        pending['id']='1'*32
        worker.pending.put(pending)
        deadline=monotonic()+2.
        while monotonic()<deadline and not any(directory.glob('*.json')):sleep(.02)
        assert any(directory.glob('*.json'))
        prefs.write_text('{"agreement_accepted":true}',encoding='utf-8')
        worker.finish(wait=True)
        assert not list(directory.iterdir())
        assert diagnostic.consent_value(ENDPOINT,True)!=consent
    finally:
        worker.finish(wait=True)
