"""Verify locator clocks use successful frame publication rather than input time."""
from pathlib import Path
import time

from hud_compositor import InputTile, MAP_LOCATOR, MAP_LOCATOR_LOCK, NativePresenter, Scene, TILE_LIMIT, View, load_native
from map_focus_hud import RIPPLE_SECONDS, _pixels
import pytest

ROOT = Path(__file__).resolve().parents[1]

def wait_for(predicate, timeout=2.5):
    end = time.monotonic()+timeout
    while time.monotonic()<end:
        value = predicate()
        if value:
            return value
        time.sleep(.012)
    pytest.fail("compositor publication did not finish")

def test_delayed_frame_and_replacement_do_not_drop_or_restart_map_ripple():
    presenter = NativePresenter(load_native(ROOT/'hud_compositor.dll'), None, None, diagnostic=True)
    def publish(revision, event, epoch=1, two_views=True):
        scene = Scene(epoch, revision, -5000, -5000, 400, 420, 60, 2 if two_views else 1, 0)
        for index in range(scene.view_count):
            scene.views[index] = View(0, 0, 0, 210*index, 400, 210, -32., 64., .5)
        fill = b'\xff'*16
        layers = [InputTile(1000+i,0,120,48,2,2,0,0.,0.,0.,fill) for i in range(TILE_LIMIT)]
        for index in range(scene.view_count):
            for lock in (False, True):
                w,h,pixels = _pixels(16,14,bool(index),lock)
                shape = MAP_LOCATOR_LOCK if lock else MAP_LOCATOR
                layers.append(InputTile(420+index*2+int(lock),index,162,108,w,h,shape,event,0.,0.,pixels))
        presenter.publish(scene,layers)

    def visible(revision):
        result = presenter.state()
        assert result.result == 0
        return result if result.visible and result.revision==revision else None

    try:
        presenter.invalidate(1)
        presenter.set_focus(None, False)
        publish(1, 888.)
        time.sleep(RIPPLE_SECONDS+.13)
        assert presenter.state().locator_starts == 0
        presenter.set_focus(None, True)
        frame = wait_for(lambda: visible(1))
        assert (frame.locator_starts,frame.locator_waves) == (2,2)
        publish(2,888.)
        frame = wait_for(lambda: visible(2))
        assert (frame.locator_starts,frame.locator_waves) == (2,2)
        time.sleep(RIPPLE_SECONDS+.13)
        publish(3,888.)
        frame = wait_for(lambda: visible(3))
        assert (frame.locator_starts,frame.locator_waves) == (2,0) and frame.bytes > 0
        presenter.invalidate(2)
        publish(4,888.,epoch=2,two_views=False)
        frame = wait_for(lambda: visible(4))
        assert (frame.locator_starts,frame.locator_waves) == (3,1)
    finally:
        presenter.close()
