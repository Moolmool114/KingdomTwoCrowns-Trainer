import threading
import time
from PIL import Image
from scene_thumbnail import WorldSceneAtlas


def wait_capture(atlas):
    deadline=time.monotonic()+2
    while atlas.busy and time.monotonic()<deadline:time.sleep(.01)
    assert not atlas.busy


def test_split_change_discards_previous_full_screen_frame():
    entered=threading.Event();release=threading.Event()
    def capture(pid):
        entered.set();release.wait(2);return Image.new('RGB',(100,40),'red')
    atlas=WorldSceneAtlas(capture)
    atlas.update((1,),(0,100),50,20,123,viewport=(0,0,1,1))
    assert entered.wait(1)
    atlas.update((1,),(0,100),50,20,123,viewport=(0,0,1,.5))
    release.set();wait_capture(atlas)
    assert not sum(atlas.coverage.getdata())
    atlas.update((1,),(0,100),50,20,123,viewport=(0,0,1,.5))
    wait_capture(atlas)
    assert sum(atlas.coverage.getdata())>0


def test_projection_split_change_during_capture_is_not_composited():
    first=(0,0,1,.5);second=(0,0,1,1);rect=[first]
    def capture(pid):
        rect[0]=second;return Image.new('RGB',(100,40),'red')
    atlas=WorldSceneAtlas(capture)
    atlas.update((1,),(0,100),50,20,123,projection=lambda:((1,),50,20,rect[0]),viewport=first)
    wait_capture(atlas)
    assert not sum(atlas.coverage.getdata())


def test_alternating_players_keeps_both_explored_regions():
    atlas=WorldSceneAtlas(lambda pid:Image.new('RGB',(100,40),'red'))
    layout=((1,(0,0,1,.5)),(2,(0,.5,1,.5)))
    atlas.update((1,),(0,100),25,20,123,viewport=layout[0][1],layout=layout)
    wait_capture(atlas)
    generation=atlas.generation
    first=sum(atlas.coverage.getdata())
    atlas.due=0
    atlas.update((1,),(0,100),75,20,123,viewport=layout[1][1],layout=layout)
    wait_capture(atlas)
    assert atlas.generation==generation
    assert sum(atlas.coverage.getdata())>first*1.9
