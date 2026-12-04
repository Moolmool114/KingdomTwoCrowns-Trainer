"""Use the production renderer on archived versions and the candidate."""
import pytest

from building_card_hud import DEFAULT_CARD_OPTIONS, draw_ridge_cards
from hud_support import RetainedHUDCanvas
from test_hud_coverage_r108 import position, renderer, world_texts
from test_split_hud import canvas_texts, m, overlay, snapshot, tk_root


def sample(uid, x):
    name = '箭塔' + str(uid)
    return dict(
        anchor=dict(uid=uid, x=x, name=name),
        durability=dict(uid=uid, name='Lv.4 ' + name, type='wall', hp=390, max_hp=500, x=x),
        upgrade=dict(uid=uid, name=name, x=x, state='ready', label='Lv.5',
                     currency=0, price=12, player=1),
        hermit=dict(uid=uid, x=x, names=('弩炮隐士',)),
    )


@pytest.mark.parametrize('points,farms,band', [
    ((-1.4, 0, 1.4), (), 57),
    ((-9.8, 9.8), (), 66),
    ((-9.8, 9.8), (-9.65, 9.65), 66),
])
def test_each_card_and_field_is_visible(tk_root, points, farms, band):
    canvas = RetainedHUDCanvas(tk_root, width=1280, height=720)
    status = dict(cam_w=20, cam_min_x=-10, ridge_farms=farms,
                  _terrain_band=(.55, .55+(band+8)/720))
    cards = [sample(i, x) for i, x in enumerate(points, 1)]
    try:
        canvas.begin_frame()
        _, boxes = draw_ridge_cards(canvas, status, cards, 1280, 720, 690,
                                   'Microsoft YaHei UI', 1, 'medieval', DEFAULT_CARD_OPTIONS)
        canvas.end_frame()
        assert len(boxes) == len(cards)
        texts = canvas_texts(canvas)
        for index in range(1, len(cards)+1):
            assert 'Lv.4 箭塔' + str(index) in texts
        assert texts.count('390/500  78%') == len(cards)
        assert texts.count('弩炮隐士') == len(cards)
        assert texts.count('Lv.5') == len(cards)
        assert texts.count('12') == len(cards)
        for item in canvas.find_all():
            if canvas.type(item) != 'text' or canvas.bbox(item)[3] < 0:
                continue
            left, top, right, bottom = canvas.bbox(item)
            assert any(x <= left < right <= r and y <= top < bottom <= b
                       for x, y, r, b in boxes), (canvas.itemcget(item, 'text'), (left, top, right, bottom))
            if all(abs(point)<8 for point in points):
                assert 0 <= left < right <= 1280
        if any(abs(point)>9 for point in points):
            assert any(left<0 or right>1280 for left,_,right,_ in boxes)
    finally:
        canvas.destroy()


@pytest.mark.parametrize('direction', (-1, 1))
def test_upgrade_and_hermit_enter_on_camera_motion_between_samples(overlay, direction):
    data = snapshot()
    data['views'] = data['views'][:1]
    building = sample(401, 12.4*direction)
    data['upgrade_cues'] = (building['upgrade'],)
    data['hermit_cues'] = (building['hermit'],)
    projected = [data]
    with renderer(overlay, data) as (app, now):
        from unittest.mock import patch
        with patch.object(m, 'refresh_projection', side_effect=lambda reader, status: projected[0]):
            m.TrainerGUI._render_overlay_frame(app)
            bounds=overlay.canvas.bbox('building_card')
            assert bounds[2]<0 if direction<0 else bounds[0]>1280
            now[0] += .004
            projected[0] = position(data, 0, 2.65*direction)
            assert not overlay.viewport_needs_layout(projected[0], buildings_only=True)
            m.TrainerGUI._render_overlay_frame(app)
            edge=0 if direction<0 else 1280
            bounds=overlay.canvas.bbox('building_card')
            assert bounds[0]<edge<bounds[2]
            assert {'Lv.5', '弩炮隐士'} <= set(world_texts(overlay.canvas))
            assert app._latest_hud_status is data
            now[0] += .004
            projected[0] = data
            m.TrainerGUI._render_overlay_frame(app)
            bounds=overlay.canvas.bbox('building_card')
            assert bounds[2]<0 if direction<0 else bounds[0]>1280


@pytest.mark.parametrize('metric,known', [
    ('weapon_uses', True), ('weapon_uses', False), ('unknown', False),
])
def test_long_pike_or_unknown_labels_keep_original_grouping(overlay, metric, known):
    overlay.update_overlay(snapshot(), {})
    items = [dict(uid=i, x=7, name='长矛兵', role='pikeman',
                  hp=0, max_hp=0 if metric=='unknown' else 4, coins=220,
                  health_known=known, metric=metric, weapon_uses_known=known, sx=7, tax_due=i==1)
             for i in range(2)]
    canvas=overlay.canvas
    normalized=overlay._build_citizen_cluster(items[:1])['label']
    raw='[长矛兵] 0/'+('1' if metric=='unknown' else '4')+' (持币:220)'
    face=(m.PIXEL_FONT_FAMILY,8)
    a,b=canvas.text_width(normalized,face)+24,canvas.text_width(raw,face)+24
    assert a!=b,(normalized,raw,a,b)
    items[1]['x']+=(a+b)/2
    groups = overlay.cluster_and_merge_citizens(items, 1280, 0, 1280)
    if a>b:
        assert len(groups)==1 and groups[0]['uid']==(0,1)
        assert '持币:440' in groups[0]['label'] and groups[0]['tax_due']
    else:
        assert [group['uid'] for group in groups]==[(0,),(1,)]


def test_short_split_keeps_upgrade_hermit_original_durability_and_work(overlay):
    data=snapshot()
    overlay.hooker.get_game_window_rect=lambda:(999,100,100,1280,761)
    nearest=sample(401,0.)
    data['views'][0]['_terrain_band']=(.54,.61)
    data['on_screen_structures']=[nearest['durability']]
    data['upgrade_cues']=(nearest['upgrade'],)
    data['hermit_cues']=(nearest['hermit'],)
    work=dict(uid=401,x=0.,name='施工箭塔',percent=38,assigned=1)
    data['advisor']={'construction':(work,),'construction_list':(work,)}
    overlay.update_overlay(data,{})
    c=overlay._split_canvases[1]
    assert {'Lv.5','弩炮隐士','390/500 (78%)','施工箭塔 · 施工 38%'}<=set(world_texts(c))
    assert c._construction_visible_uids=={401}
    assert '施工箭塔 · 施工 38%' not in canvas_texts(overlay._split_canvases[2])
