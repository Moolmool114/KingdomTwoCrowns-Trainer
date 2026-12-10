import struct

import pytest

from building_card_hud import DEFAULT_CARD_OPTIONS, _position, draw_ridge_cards
from context_hud import building_cards
from hud_support import RetainedHUDCanvas
from payment_hud import draw_payment_cues, overlaps, read_slots
from test_context_cues_r92 import fake_game, payable
from test_upgrade_and_return_r94 import upgrade_case
from upgrade_hud import UpgradeEligibility


def test_native_slot_reader_checks_owner_and_applies_parent_transform():
    game = fake_game()
    owner = payable(game, price=4, paid=0)
    game.schemas['WorkableBuilding']['_coinIndicatorsP1'] = 0xb8
    game.schemas['CurrencyIndicator'] = {'_renderer':0x40}
    renderer = game.alloc('SpriteRenderer')
    native, go, parts, transform, hierarchy, matrices, parents = (game.alloc() for _ in range(7))
    game.ptr(renderer+0x10, native)
    game.ptr(native+0x20, go)
    game.put(go+0x20, struct.pack('<Q',parts)+bytes(31)+b'\1')
    game.ptr(parts+8, transform)
    game.put(transform+0x28, struct.pack('<Qi',hierarchy,1))
    game.put(hierarchy+0x18, struct.pack('<QQ',matrices,parents))
    game.put(parents, struct.pack('<ii',-1,0))
    game.put(matrices, struct.pack('<12f',10,3,0,0,0,0,0,1,2,1,1,0))
    game.put(matrices+48, struct.pack('<12f',1,2,0,0,0,0,0,1,1,1,1,0))
    items = []
    for index,player,p in ((2,0,owner),(1,1,owner),(0,0,owner+8),(4,0,owner)):
        item = game.alloc('CurrencyIndicator')
        game.ptr(item+0x40,renderer)
        game.put(item+0x50,struct.pack('<Qii',p,index,player))
        items.append(item)
    game.ptr(owner+0xb8,game.listing(items))
    assert read_slots(game,game.runtime,owner,1,4,0) == ((2,11.6875,5.,12.3125,5.3125),)
    game.put(go+0x47,b'\0')
    assert read_slots(game,game.runtime,owner,1,4,0) == ()


def test_two_row_shortage_outlines_real_tail_and_places_badge_outside(ui_root):
    canvas = RetainedHUDCanvas(ui_root,width=1200,height=600)
    slots = ((0,-.4,2.,-.0875,2.3125),(1,0.,2.,.3125,2.3125),
             (2,-.4,2.4,-.0875,2.7125),(3,0.,2.4,.3125,2.7125))
    status = dict(cam_w=30,cam_min_x=-15,payment_cues=(
        dict(price=4,paid=1,available=1,missing=2,currency=0,slots=slots,vertical=(2.,15.)),))
    canvas.begin_frame()
    group,badge = draw_payment_cues(canvas,status,1200,600,'Microsoft YaHei UI')
    canvas.end_frame()
    assert not overlaps(group,badge)
    assert group == pytest.approx((584,271.5,612.5,300))
    frames = canvas.find_withtag('payment_missing_slot')
    assert len(frames)==2
    for frame, left in zip(frames,(584,600)):
        assert canvas.itemcget(frame,'outline') == '#D78D70'
        assert canvas.itemcget(frame,'fill') == ''
        assert float(canvas.itemcget(frame,'width')) == 1.
        coordinates = canvas.coords(frame)
        assert min(coordinates[::2])==pytest.approx(left)
        assert max(coordinates[1::2])==pytest.approx(284)
    label, = canvas.find_withtag('payment_shortfall')
    assert canvas.type(label)=='text' and canvas.itemcget(label,'text')=='×2'
    assert not overlaps(canvas.bbox(label), group)
    canvas.destroy()


@pytest.mark.parametrize('scale',[1.,1.5,2.])
def test_large_upgrade_and_hermit_cues_keep_clear_of_reserved_rectangles(ui_root,scale):
    canvas = RetainedHUDCanvas(ui_root,width=1200,height=720)
    status = dict(cam_w=30,cam_min_x=-15,_terrain_band=(.51,.7),ridge_farms=(0.,),upgrade_cues=(
        dict(x=0,label='Lv.5',state='money',price=12,currency=0),),
        hermit_cues=(dict(x=0,names=('弩炮隐士',)),))
    canvas.begin_frame()
    _,boxes = draw_ridge_cards(canvas,status,building_cards(status),1200,720,670,
                              'Microsoft YaHei UI',scale,'medieval',DEFAULT_CARD_OPTIONS)
    canvas.end_frame()
    assert len(boxes)==2
    assert not overlaps(*boxes,2)
    assert all(not overlaps(box,(583,366,617,508)) for box in boxes)
    label_bounds=canvas.bbox('building_upgrade')
    assert label_bounds
    canvas.destroy()


@pytest.mark.parametrize('reason,cleared',[(1,False),(2,True),(3,False),(6,True)])
def test_cleared_filter_uses_native_region_lock_and_not_money_or_tech(monkeypatch,reason,cleared):
    game,status,row=upgrade_case()
    row['requires_region']=True
    monkeypatch.setattr('advisor_reader.locked_query',lambda *args:(True,reason))
    cues=UpgradeEligibility().read(game,game.runtime,status,[(1,game.player,1)],10.)
    assert cues[0]['_cleared'] is cleared


def test_dense_world_cue_leaves_existing_bars_visible_when_no_room():
    assert _position(60,40,48,(10,130),120,[(0,20,120,120)]) is None
