import copy
import struct
from types import SimpleNamespace

import pytest

from context_hud import building_cards
from hud_viewports import viewport_status
from payment_hud import overlaps
from test_split_hud import m, snapshot


def identity(go, scene, *components):
    return (go, scene, 'Wall4(Clone)', b''.join(struct.pack('<I4xQ', 0, ptr) for ptr in components))


def nearby_buildings():
    left = dict(uid=101, x=0., name='LV4 左侧防线#5', hp=390, max_hp=450, type='wall', _native=1001)
    right = dict(uid=102, x=0., name='LV3 右侧外墙', hp=200, max_hp=200, type='wall', _native=1002)
    site = identity(5001, 9, left['_native'], 3001)
    upgrade = dict(uid=301, x=0., player=1, label='Lv.5', state='money', price=12, currency=0, _building=site)
    hermit = dict(uid=301, x=0., names=('号角隐士',), _building=site)
    work = dict(uid=('construction',101), x=0., name='城墙', percent=42, _building=site)
    return left, right, upgrade, hermit, work


def test_identity_join_groups_upgrade_hermit_hp_and_job_without_merging_neighbour():
    wall, other, upgrade, hermit, work = nearby_buildings()
    state = dict(upgrade_cues=(upgrade,), hermit_cues=(hermit,))
    card, = building_cards(state, (other, wall), (work,))
    assert card['durability'] is wall
    assert card['work'] is work
    assert card['upgrade'] is upgrade
    assert card['hermit'] is hermit
    stale = dict(hermit, _building=identity(5001, 10, 3001))
    cards = building_cards(dict(state, hermit_cues=(stale,)), (other, wall), (work,))
    assert len(cards) == 2 and all(not ('upgrade' in c and 'hermit' in c) for c in cards)


@pytest.mark.parametrize('fits',[True, False])
def test_world_card_replaces_only_its_drawn_meters_and_releases_them_when_disabled(ui_root, monkeypatch, fits):
    if not fits:
        monkeypatch.setattr('building_card_hud._position', lambda *args,**kwargs: None)
    wall, other, upgrade, hermit, work = nearby_buildings()
    data = snapshot()
    data['on_screen_structures'] = [wall, dict(other, x=4.)]
    data['upgrade_cues'] = (upgrade,)
    data['hermit_cues'] = (hermit,)
    work = dict(work, uid=101)
    data['advisor'] = dict(construction=(work,),construction_list=(work,))
    data = viewport_status(data, data['views'][0], True, False)
    overlay = m.BossOverlay(ui_root, SimpleNamespace(h_process=0))
    overlay.integrity_ok = True
    overlay.stats_hud_enabled = False
    canvas = overlay.canvas = m.RetainedHUDCanvas(ui_root)

    def draw(state):
        overlay._draw_hud_frame(copy.deepcopy(state),1280,680,{},1.,1.,False)
        return [canvas.itemcget(item,'text') for item in canvas.find_all()
                if canvas.type(item)=='text' and canvas.itemcget(item,'state')!='hidden']

    try:
        labels = draw(data)
        assert labels.count(wall['name']) == 1 and labels.count(other['name']) == 1
        assert canvas._construction_visible_uids == {101}
        assert set(canvas._npc_covered_uids) == {21}
        if fits:
            panel, = canvas.find_withtag('building_card')
            box = canvas.bbox(panel)
            assert '390/450  86%' in labels and '施工 42%' in labels
            assert '号角隐士' in labels and 'Lv.5' in labels and '× 12' in labels
            for tag in ('building_card_title','building_card_value','building_upgrade','building_card_hermit'):
                bounds = canvas.bbox(tag)
                assert bounds and all(box[i]<=bounds[i] if i<2 else bounds[i]<=box[i] for i in range(4))
            assert not overlaps(canvas.bbox('building_card_title'),canvas.bbox('building_upgrade'))
        else:
            assert not canvas.find_withtag('building_card')
            assert '390/450 (86%)' in labels and '城墙 · 施工 42%' in labels
        off = dict(data,upgrade_cues=(),hermit_cues=(),advisor={})
        labels = draw(off)
        assert '390/450 (86%)' in labels and '号角隐士' not in labels
        assert not canvas.bbox('building_card')
        assert not canvas._construction_visible_uids
    finally:
        overlay.close()


def test_disabled_durability_does_not_leak_into_visible_upgrade_cards(ui_root):
    wall, _, upgrade, hermit, _ = nearby_buildings()
    data = snapshot()
    data['on_screen_structures'] = [wall]
    data['upgrade_cues'] = (upgrade,)
    data['hermit_cues'] = (hermit,)
    data = viewport_status(data,data['views'][0],True,False)
    overlay = m.BossOverlay(ui_root, SimpleNamespace(h_process=0))
    overlay.integrity_ok = True
    overlay.structure_bar_enabled = False
    canvas = overlay.canvas = m.RetainedHUDCanvas(ui_root)
    try:
        overlay._draw_hud_frame(data,1280,680,{},1.,1.,False)
        assert canvas.bbox('building_card') and not canvas.bbox('building_card_value')
        assert canvas.bbox('building_upgrade') and canvas.bbox('building_card_hermit')
    finally:
        overlay.close()
