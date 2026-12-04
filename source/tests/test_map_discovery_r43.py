"""Spoiler boundaries, persistent visit identity, idle maps and real mouse links."""
import copy
import json
from types import SimpleNamespace as NS
from unittest.mock import patch
import pytest
from map_discovery import MapExploration,MapRestState,disclose_navigation,merge_ranges
from map_clock_hud import draw_navigation,navigation_height
from map_layout import single_row_landmarks, wrap_label
from hud_support import RetainedHUDCanvas,visual_signature
from test_split_hud import tk_root,m,snapshot


def navigation():
    return dict(bounds=(-100.,100.),player_x=0.,_scope=(1,2),_island_seed=123,
        markers=(('王城',0.,'#F5C86A'),('宝石箱',80.,'#74CDD4')),
        companions=(('隐士',70.,'#D8A8EF'),),structures=((80.,'箭塔'),),forests=((-90.,90.),),
        enemies=((2.,False),(85.,True)),camp_counts=((3.,2),(80.,9)),
        shop_stocks=((4.,'bow',3),(90.,'hammer',7)),facility_levels=(('王城',0.,3),('宝石箱',80.,2)),
        _targets=((10,'王城',0.,110),(20,'宝石箱',80.,120)),explored_ranges=((-15.,15.),),
        front_walls={'左侧':{'x':-80.,'hp':42,'peak_max_hp':100},'右侧':{'x':10.,'hp':50,'peak_max_hp':100}})


def test_single_line_at_largest_map_size_does_not_measure_smaller_fonts():
    measured = []

    def size(text, pixels):
        measured.append((text, pixels))
        return len(text) * pixels

    markers = [('王城', 100, '#AAA'), ('箭塔', 200, '#AA8')]
    cards = single_row_landmarks(markers, lambda x: x, 0, 400, len, 48, measure_size=size)
    assert [(card['display_label'], card['text_size']) for card in cards] == [('王城', 14), ('箭塔', 14)]
    assert measured == [('王城', 14), ('箭塔', 14)]


def test_map_wrap_stops_measuring_an_over_budget_name():
    label = '长名称' * 35
    measured = []

    def size(text):
        measured.append(text)
        return len(text)

    assert wrap_label(label, 7, size, max_lines=3) is None
    rejected = len(measured)
    measured.clear()
    lines = wrap_label(label, 7, size).splitlines()
    assert ''.join(lines) == label and len(lines) == 15
    assert rejected < len(measured) / 3
    measured.clear()
    assert wrap_label(label, 7, size, max_lines=1) is None
    assert measured == [label]
    assert wrap_label('城  ', 1, len, max_lines=1) == '城'
    assert wrap_label('城', 0, len, max_lines=1) == '城'


def test_map_wrap_preserves_search_when_translation_widens_a_shorter_prefix():
    def measure(text):
        return 8 if text == 'abcd' else len(text)

    assert wrap_label('abcdefgh', 5, measure, max_lines=2) == 'abcde\nfgh'


def test_map_keeps_complete_label_when_no_adjacent_group_can_merge():
    label = '长名称 ' * 6 + '城墙'
    markers = [(label, 24, '#AA8')]
    cards = single_row_landmarks(markers, lambda x: x, 0, 48, len, 40,
                                measure_size=lambda text, _: 10 * len(text))
    card = cards[0]
    assert card['entries'] == markers and not card['text_fits']
    assert card['display_label'] == wrap_label(label, card['width'] - 6, lambda text: 10 * len(text))


def test_fog_filters_every_label_threat_total_level_and_teleport_source_without_mutating_original():
    original=navigation();before=copy.deepcopy(original);visible=disclose_navigation(original,True)
    assert original==before and disclose_navigation(original,False) is original
    assert visible['markers']==(original['markers'][0],) and visible['_targets']==(original['_targets'][0],)
    assert visible['companions']==() and visible['structures']==() and visible['enemies']==((2.,False),)
    assert visible['camp_counts']==((3.,2),) and visible['shop_stocks']==((4.,'bow',3),)
    assert visible['forests']==((-15.,15.),) and len(visible['facility_levels'])==1
    assert tuple(visible['front_walls'])==('右侧',) and visible['_undiscovered_walls']==('左侧',)


def test_teleport_and_two_players_do_not_reveal_an_unseen_gap(tmp_path):
    e=MapExploration(tmp_path/'exploration.json');nav=navigation();profile='a'*24
    frame=e.observe(nav,[dict(cam_min_x=-90,cam_max_x=-60),dict(cam_min_x=60,cam_max_x=90)],profile)
    assert frame['explored_ranges']==((-90.,-60.),(60.,90.))
    frame=e.observe(nav,[dict(cam_min_x=-10,cam_max_x=10)],profile)
    assert frame['explored_ranges']==((-90.,-60.),(-10.,10.),(60.,90.))
    assert len(merge_ranges([(0,1),(.5,3),(9,10)],(-100,100)))==2


def test_history_is_scoped_by_save_island_and_generation_and_survives_restart(tmp_path):
    path=tmp_path/'exploration.json';e=MapExploration(path);nav=navigation()
    e.observe(nav,[dict(cam_min_x=60,cam_max_x=90)],'a'*24)
    pending=e.prepare_write(now=1);assert pending;e.write_prepared(*pending)
    restored=MapExploration(path)
    assert restored.observe(nav,[dict(cam_min_x=-10,cam_max_x=10)],'a'*24)['explored_ranges']==((-10.,10.),(60.,90.))
    assert restored.observe(nav,[dict(cam_min_x=-10,cam_max_x=10)],'b'*24)['explored_ranges']==((-10.,10.),)
    assert restored.observe(dict(nav,_island_seed=999),[dict(cam_min_x=-10,cam_max_x=10)],'a'*24)['explored_ranges']==((-10.,10.),)
    assert restored.observe(dict(nav,_scope=(9,9)),[dict(cam_min_x=-10,cam_max_x=10)],None)['explored_ranges']==((-10.,10.),)


def test_exploration_writes_are_limited_and_old_jobs_cannot_overwrite_new_history(tmp_path):
    e=MapExploration(tmp_path/'exploration.json');nav=navigation();profile='a'*24
    e.observe(nav,[dict(cam_min_x=-10,cam_max_x=10)],profile);first=e.prepare_write(1)
    e.observe(nav,[dict(cam_min_x=60,cam_max_x=90)],profile);assert e.prepare_write(2) is None
    last=e.prepare_write(2,force=True);e.write_prepared(*last);e.write_prepared(*first)
    row=next(iter(json.loads(e.path.read_text())['records'].values()))
    assert row['ranges']==[[-10.,10.],[60.,90.]]


@pytest.mark.parametrize('raw',('[]','null','{"records":[]}','{"records":{"bad":1}}','invalid json'))
def test_corrupt_history_never_prevents_navigation_or_regular_hud_from_starting(tmp_path,raw):
    path=tmp_path/'history.json';path.write_text(raw)
    e=MapExploration(path)
    assert e.observe(navigation(),[dict(cam_min_x=-10,cam_max_x=10)],'a'*24)['explored_ranges']==((-10.,10.),)


def test_stationary_fold_wakes_on_either_player_slow_walk_interaction_and_new_scene():
    r=MapRestState();nav=navigation();players=[dict(player=1,player_x=0),dict(player=2,player_x=40)]
    assert not r.update(nav,players,True,now=1)
    assert r.update(nav,players,True,now=9.01)
    players[1]['player_x']+=.03;assert r.update(nav,players,True,now=9.1)
    players[1]['player_x']+=.03;assert not r.update(nav,players,True,now=9.2)
    assert not r.update(nav,players,True,interacting=True,now=18)
    assert r.update(nav,players,True,now=26.1)
    assert not r.update(dict(nav,_scope=(3,4)),players,True,now=26.2)
    assert not r.update(nav,players,False,now=1000)


@pytest.mark.parametrize('mode',('panorama','icons','text','real','atlas','classic_combo'))
@pytest.mark.parametrize('layout',('classic','framed','ground'))
def test_actual_map_hides_unexplored_names_enemies_groups_and_mouse_targets(tk_root,mode,layout):
    c=RetainedHUDCanvas(tk_root);nav=navigation();popup=dict(scope=nav['_scope'],targets=nav['_targets'],anchor=(600,220))
    try:
        c.begin_frame()
        draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',True,True,mode,icon_layout=layout,fog=True,detail_popup=popup)
        c.end_frame()
        text=' '.join(c.itemcget(i,'text') for i in c.find_all() if c.type(i)=='text' and c.itemcget(i,'state')!='hidden')
        assert '宝石箱' not in text and '隐士' not in text
        assert '可招募 2' in text and '可招募 11' not in text
        targets=[r[4] for r in c._map_hitboxes if isinstance(r[4],(tuple,list))]
        assert all(t[0]!=20 for t in targets)
        assert any(t[0]==10 for t in targets)
        assert len(c.find_withtag('map_enemy'))==1
        assert '未探索' in text
    finally:c.destroy()


def test_folded_rail_keeps_clock_and_restores_full_map_with_no_stale_mouse_regions(tk_root):
    c=RetainedHUDCanvas(tk_root);nav=navigation();nav['clock']={'day':4,'text':'16:00','blood_moon':{'text':'今夜血月','urgent':True}}
    try:
        c.begin_frame();draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',True,True);c.end_frame()
        assert c._map_hitboxes
        c.begin_frame();draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',True,True,collapsed=True);c.end_frame()
        assert c._map_hitboxes==[] and c._map_details==[]
        assert c.find_withtag('map_folded') and c.find_withtag('blood_moon')
        assert navigation_height(1280,collapsed=True)==24
        c.begin_frame();draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',True,True);c.end_frame()
        assert c._map_hitboxes and all(c.itemcget(i,'state')=='hidden' for i in c.find_withtag('map_folded'))
    finally:c.destroy()


def test_fog_and_folding_leave_all_world_health_bars_and_their_y_coordinates_intact(tk_root):
    o=m.BossOverlay(tk_root,NS(h_process=0));o.integrity_ok=True;o.canvas=RetainedHUDCanvas(tk_root)
    data=snapshot();data.pop('views');data.update(cam_min_x=-10,cam_w=20)
    data['navigation']=navigation();data['on_screen_structures']=data['on_screen_structures'][:1]
    data['on_screen_citizens']=data['on_screen_citizens'][:1]
    try:
        captures=[]
        for fog,folded in ((False,False),(True,False),(True,True),(False,False)):
            o.minimap_fog=fog;o.minimap_collapsed=folded;o._draw_hud_frame(copy.deepcopy(data),1280,900,{},1.,1.,False)
            captures.append([(o.canvas.type(i),o.canvas.coords(i),o.canvas.itemcget(i,'text') if o.canvas.type(i)=='text' else '')
                for i in o.canvas.find_withtag('__hud_world') if o.canvas.itemcget(i,'state')!='hidden'])
        assert captures[0] and all(frame==captures[0] for frame in captures[1:])
    finally:o.canvas.destroy();o.canvas=None;o.close()


def test_visual_signature_ignores_camera_translation_but_observes_npcs_map_motion_and_health():
    original=snapshot();value=visual_signature(original)
    moved=copy.deepcopy(original);moved['views'][0].update(cam_x=2,cam_min_x=-8,cam_max_x=12,player_x=2)
    assert visual_signature(moved)==value
    moved['on_screen_citizens'][0]['hp']=0;assert visual_signature(moved)!=value
    moved=copy.deepcopy(original);moved['navigation']['player_x']=2;assert visual_signature(moved)!=value
