"""Minimap interpolation, independent publication and draw order."""
from pathlib import Path
import time
from unittest.mock import Mock

from hud_compositor import FrameTiles, NativePresenter, Scene, View, load_native
from map_motion import MapMotion
from test_hud_compositor_r124 import corpus, pixel


def test_positions_follow_only_matching_actors_in_the_same_island():
    motion=MapMotion()

    def frame(stamp,x,now,scope='island',split=False):
        data=dict(bounds=(-100.,100.),_scope=scope,player_x=x,
                  _position_times={name:stamp for name in ('player','companions','units','enemies')},
                  _moving_dogs=(('狼崽',x+3,'#91C58A',50,51),),
                  _moving_enemies=((x+6,False,4,60,61,0),),
                  enemy_types=((x+6,False,4),),
                  hermit_targets=((70,'火焰隐士',x+2,71),),
                  units=((x+5,'farmer',80),))
        views=[dict(player=1,player_x=x)]
        if split:views.append(dict(player=2,player_x=x+9))
        painted=motion.frame(data,views,now)
        assert data['player_x']==x and data['hermit_targets'][0][2]==x+2
        return painted

    previous=frame(8.,0.,8.)
    assert previous['players']==((1,0.),)
    interpolated=frame(8.08,4.,8.12)
    assert abs(interpolated['player_x']-2.)<1e-10
    assert [round(x,4) for x in (interpolated['companions'][0][1],interpolated['enemies'][0][0],
                                interpolated['hermit_targets'][0][2],interpolated['units'][0][0])]==[5.,8.,4.,7.]
    assert interpolated['enemy_types'][0][2]==4
    assert frame(8.08,4.,9.)['player_x']==4.
    assert frame(8.16,37.,8.17)['player_x']==37.  # teleported within the same island
    assert frame(8.24,39.,8.24,split=True)['players']==((1,39.),(2,48.))
    assert frame(8.32,42.,8.32,'new island',True)['player_x']==42.
    assert motion.frame(None,(),8.4) is None and not motion.samples


def test_disappearing_and_recycled_units_do_not_leave_tracks():
    motion=MapMotion()
    data=dict(bounds=(-100.,100.),_scope=1,_position_times={'companions':3.},
              hermit_targets=((77,'弩炮隐士',1.,19),))
    motion.frame(data,(),3.)
    data['_position_times']={'companions':3.08}
    data['hermit_targets']=((77,'火焰隐士',2.,20),)
    assert motion.frame(data,(),3.08)['hermit_targets']==data['hermit_targets']
    data['hermit_targets']=()
    assert motion.frame(data,(),3.09)['hermit_targets']==()


def test_map_raster_keeps_top_layer_and_transparent_gaps(ui_root):
    root,canvas=corpus(ui_root)
    try:
        canvas._map_fast_layer=True
        canvas.begin_frame()
        canvas.create_rectangle(40,180,180,203,fill='#113355',outline='')
        assert canvas.begin_cached_section('navigation','map')
        canvas.create_rectangle(60,170,74,200,fill='#CCAA44',outline='')
        canvas.create_rectangle(80,170,94,200,fill='#CCAA44',outline='')
        canvas.end_cached_section('navigation','map')
        canvas.end_frame()
        root.update_idletasks()
        native=load_native(Path(__file__).resolve().parents[1]/'hud_compositor.dll')
        cache={}
        map_tiles=FrameTiles(native)
        map_tiles.canvas(0,canvas,320,240,layer='map',map_cache=cache)
        assert len(map_tiles.tiles)==1
        assert pixel(map_tiles.tiles[0],64,188)==(68,170,204,255)
        assert pixel(map_tiles.tiles[0],77,188)==(0,0,0,0)
        assert canvas.canvasx(0)==0 and all(canvas.itemcget(item,'state')!='hidden' for item in canvas.find_all())
        reused=FrameTiles(native)
        reused._capture=Mock(return_value={})
        reused.canvas(0,canvas,320,240,layer='map',map_cache=cache)
        reused._capture.assert_called_once_with(canvas.winfo_id(),())
        assert reused.tiles[0] is map_tiles.tiles[0]
    finally:
        root.destroy()


def test_map_footer_fragment_keeps_native_pixels_until_actual_content_changes(ui_root):
    root,canvas=corpus(ui_root)
    try:
        native=load_native(Path(__file__).resolve().parents[1]/'hud_compositor.dll')
        item=canvas.create_rectangle(35,172,95,196,fill='#ccaa44',outline='',
                                     tags=('kingdom_information_fragment',))
        canvas._kingdom_footer_fragment={'key':('before',)}
        root.update_idletasks()
        cache={}
        first=FrameTiles(native)
        first.canvas(0,canvas,320,240,layer='map',map_cache=cache)
        current=FrameTiles(native)
        current.canvas(0,canvas,320,240,layer='map',map_cache=cache)
        assert current.tiles[0] is first.tiles[0]
        canvas.itemconfigure(item,fill='#336699')
        canvas._kingdom_footer_fragment={'key':('after',)}
        next_frame=FrameTiles(native)
        next_frame.canvas(0,canvas,320,240,layer='map',map_cache=cache)
        assert pixel(next_frame.tiles[0],50,182)==(153,102,51,255)
    finally:
        root.destroy()


def test_native_map_updates_do_not_require_another_world_frame():
    native=load_native(Path(__file__).resolve().parents[1]/'hud_compositor.dll')
    presenter=NativePresenter(native,None,None,diagnostic=True)
    views=(View*2)(View(0,0,0,0,320,240,0.,20.,.5))
    frame=Scene(1,1,-6000,-6000,320,240,60,1,0.,views)

    def wait(predicate):
        until=time.perf_counter()+2
        while time.perf_counter()<until:
            state=presenter.state()
            assert state.result==0,hex(state.result&0xffffffff)
            if predicate(state):
                return state
            time.sleep(.004)
        raise AssertionError('Native map commit did not arrive')

    map_tiles=FrameTiles(native)
    map_tiles.image(0,5,200,16,16,b'\x44\xaa\xcc\xff'*256,0,None,0.)
    try:
        presenter.invalidate(1)
        frame.revision=19
        presenter.publish_map(frame,map_tiles.tiles)
        frame.revision=7
        presenter.publish(frame,[])
        first=wait(lambda state: state.revision==7 and state.map_revision==19)
        frame.revision=20
        presenter.publish_map(frame,[])
        assert wait(lambda state: state.map_revision==20).revision==7
        frame.revision=8
        presenter.publish(frame,[])
        after=wait(lambda state: state.revision==8)
        assert after.map_revision==20 and after.map_commits==first.map_commits+1
        presenter.invalidate(2)
        wait(lambda state: not state.visible and state.map_revision==0)
    finally:
        presenter.close()
