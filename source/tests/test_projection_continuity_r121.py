"""Viewport races the R120 renderer previously exposed as HUD jumps."""
import struct
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from hud_viewports import refresh_projection
from test_hud_coverage_r108 import renderer, position, world_texts
from test_hud_geometry_r120 import sample
from test_split_hud import m, overlay, snapshot, tk_root


def geometry(y, size, aspect):
    buffer=bytearray(0x9c)
    struct.pack_into('<fff',buffer,0,y,-10.,size)
    struct.pack_into('<f',buffer,0x98,aspect)
    return bytes(buffer)


def test_single_refresh_updates_scale_with_the_actual_camera_center():
    # A worker read from the previous zoom previously supplied the span
    # for 8 instead of 10 world units on either side of the current camera.
    process=(13,8,1)
    view=dict(player=1,cam_x=0.,cam_w=16.,_camera=10,_camera_native=11)
    state=dict(_projection_process=process,views=(view,))
    reader=SimpleNamespace(pid=13,module_base=8,h_process=1,_process_generation=1,
        _camera_layout_key=process[:2],read_ptr=lambda a:11,
        get_transform_x=lambda p:3.,
        read_mem=lambda address,size:geometry(2.,5.,2.))
    latest=refresh_projection(reader,state)
    assert latest['cam_min_x']==-7 and latest['cam_max_x']==13 and latest['cam_w']==20
    assert latest['views'][0]['_terrain_band']==(.60,.70)
    assert state['views'][0]['cam_w']==16


def test_split_hold_keeps_the_entire_previous_projection_not_mixed_axes():
    process=(13,8,1)
    a=dict(player=1,cam_x=0.,cam_w=16.,_camera=10,_camera_native=11)
    b=dict(player=2,cam_x=10.,cam_w=16.,_camera=20,_camera_native=21)
    state=dict(_projection_process=process,views=(a,b,))
    world={11:geometry(.4,4,2.),21:geometry(.7,5,2.)}
    reader=SimpleNamespace(pid=13,module_base=8,h_process=1,_process_generation=1,
        _camera_layout_key=process[:2],read_ptr=lambda a:{26:11,36:21}[a],
        get_transform_x=lambda p:float(p),
        read_mem=lambda address,size:world[address-0x448])
    before=refresh_projection(reader,state)
    world.update({11:geometry(1.2,6,2.),21:None})
    after=refresh_projection(reader,state)
    assert after['views']==before['views']


@pytest.mark.parametrize('direction',(-1,1))
def test_late_pan_crossing_gets_the_card_state_before_present(overlay,direction):
    data=snapshot()
    data['views']=data['views'][:1]
    cue=sample(501,10.6*direction)
    data['upgrade_cues']=(cue['upgrade'],)
    data['hermit_cues']=(cue['hermit'],)
    moved=position(data,0,.8*direction)
    with renderer(overlay,data) as (app,_):
        with patch.object(m,'refresh_projection',side_effect=(data,moved)), \
             patch.object(overlay,'present',wraps=overlay.present) as present:
            m.TrainerGUI._render_overlay_frame(app)
            assert present.call_count==1
            assert {'Lv.5','弩炮隐士'}<=set(world_texts(overlay.canvas))
            assert app._latest_hud_status is data


def test_late_zoom_does_not_hide_fixed_hud(overlay):
    data=snapshot()
    data['views']=data['views'][:1]
    moved=dict(data,views=(dict(data['views'][0],cam_w=40,cam_min_x=-20,cam_max_x=20),))
    with renderer(overlay,data) as (app,_):
        with patch.object(m,'refresh_projection',side_effect=(data,moved)), \
             patch.object(overlay,'present',wraps=overlay.present) as present:
            m.TrainerGUI._render_overlay_frame(app)
            assert present.call_count==1
            assert overlay.is_visible and overlay.canvas._map_hitboxes
