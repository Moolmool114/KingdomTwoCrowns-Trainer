"""Follow real map cards through mouse routing, popup painting and dismissal."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import pytest
from map_clock_hud import draw_navigation
from map_interaction import popup_input
from map_layout import ZOOM_LEVELS
from test_split_hud import m, overlay, tk_root, snapshot, canvas_texts
from test_hud_motion_r40 import render_owner

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
GUI = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'TrainerGUIBase')
MOUSE = next(n for n in GUI.body if isinstance(n, ast.FunctionDef) and n.name == 'hotkey_listener_loop')
SCOPE = (1, 2, 3, 4, 5, 6, 7)


def navigation():
    names = ('王城', '城墙', '箭塔', '流民营', '居民屋', '农具铺', '工具铺', '弓箭铺', '面包店', '传送门')
    return {'bounds': (-100, 100), 'player_x': 0, '_scope': SCOPE,
        'markers': [(name, i*.12, '#A3BFC9') for i, name in enumerate(names)],
        '_targets': [(i+1, name, i*.12, i+100) for i, name in enumerate(names)]}


def owner(o):
    app = render_owner([100.])
    app.overlay = o
    app.hooker = NS(pid=123, h_process=None, scene_identity=lambda: SCOPE)
    app._hud_sampling_visible = False
    app._hud_window_state = (999, 100, 100, 1280, 901)
    app.root = NS(after=lambda delay, fn: fn())
    app.map_popup_pointer = lambda *args: m.TrainerGUI.map_popup_pointer(app, *args)
    app.show_map_group = lambda *args: m.TrainerGUI.show_map_group(app, *args)
    app.change_map_detail_page = lambda *args: m.TrainerGUI.change_map_detail_page(app, *args)
    app.moves = []
    app.map_teleport_action = lambda *args: app.moves.append(args)
    return app


def click(app, x, y, twice=False):
    """Run one iteration of the actual polling worker; no OS input is sent."""
    def position(point):
        point._obj.x, point._obj.y = round(x+100), round(y+100)
        return 1
    def foreground(hwnd, process): process._obj.value = app.hooker.pid
    app.running = True
    frames = iter((True, False, True) if twice else (True,))
    pressed = next(frames)
    def next_frame(_):
        nonlocal pressed
        pressed = next(frames, None)
        if pressed is None: app.running = False
    context = dict(memory_allowed=lambda _: True, CHEATS=[], SPEED_PRESETS=(1,),
        ctypes=m.ctypes, wintypes=m.wintypes,
        user32=NS(GetAsyncKeyState=lambda key: 0x8000 if key == 1 and pressed else 0,
            GetWindowThreadProcessId=foreground, GetForegroundWindow=lambda: 999,
            GetCursorPos=position, GetDoubleClickTime=lambda: 500),
        time=NS(monotonic=lambda: 100., sleep=next_frame))
    exec(compile(ast.Module(body=[MOUSE], type_ignores=[]), 'map-mouse-worker', 'exec'), context)
    context['hotkey_listener_loop'](app)
    app.running = True


@pytest.mark.parametrize('mode', ('panorama', 'icons', 'text', 'real', 'classic_combo'))
@pytest.mark.parametrize('zoom', ZOOM_LEVELS)
@pytest.mark.parametrize('layout', ('classic', 'framed', 'ground'))
def test_every_combined_card_opens_full_list_even_when_its_name_fits(overlay, mode, zoom, layout):
    o = overlay; app = owner(o)
    o.ensure_window()
    draw_navigation(o.canvas, navigation(), 1280, 901, 'Microsoft YaHei UI', True, False,
        mode=mode, zoom=zoom, icon_layout=layout, background=False)
    groups = [card for card in o.canvas._landmark_layout if len(card['entries']) > 1]
    assert groups and all(not card.get('collapsed') for card in groups)
    assert len(o.canvas._map_details) == len(groups)
    a, b, c, d, label, scope = o.canvas._map_details[0]
    o.is_visible = True
    click(app, (a+c)/2, d-3)
    assert not app.moves, 'Opening a list must not spend or teleport'
    assert o.map_popup and {t[0] for t in o.map_popup['targets']} == set(range(1, 11))
    draw_navigation(o.canvas, navigation(), 1280, 901, 'Microsoft YaHei UI', True, False,
        mode=mode, zoom=zoom, icon_layout=layout, background=False, detail_popup=o.map_popup)
    links = [box for box in o.canvas._map_hitboxes if len(box[4]) > 4 and box[4][4] == 'single']
    assert len(links) == 10 and o.map_popup['_bounds'][3] < label.payload['anchor'][1]
    a, b, c, d, target, scope = links[-1]
    click(app, (a+c)/2, (b+d)/2)
    assert app.moves == [(target, scope)] and o.map_popup is None


def test_group_click_is_painted_immediately_and_idle_close_clears_same_frame(overlay):
    o = overlay; app = owner(o)
    data = snapshot(); data['views'] = []
    data['navigation'] = navigation(); app._latest_hud_status = data
    clock = [100.]
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', side_effect=lambda: clock[0]), \
         patch.object(m.user32, 'GetCursorPos', return_value=0):
        m.TrainerGUI._render_overlay_frame(app)
        a, b, c, d, *_ = o.canvas._map_details[0]
        clock[0] += .001  # Next content frame has not become due yet.
        click(app, (a+c)/2, d-3)
        m.TrainerGUI._render_overlay_frame(app)
        assert '点击地点名称瞬移' in canvas_texts(o.canvas)
        clock[0] += 2.1
        m.TrainerGUI._render_overlay_frame(app)
        assert o.map_popup is None and '点击地点名称瞬移' not in canvas_texts(o.canvas)


def test_scene_change_discards_popup_and_paints_no_stale_link(overlay):
    o = overlay; app = owner(o)
    data = snapshot(); data['views'] = []; data['navigation'] = navigation()
    app._latest_hud_status = data
    with patch.object(m, 'memory_allowed', return_value=True), \
         patch.object(m.time, 'monotonic', return_value=100.), \
         patch.object(m.user32, 'GetCursorPos', return_value=0):
        m.TrainerGUI._render_overlay_frame(app)
        a, b, c, d, *_ = o.canvas._map_details[0]
        click(app, (a+c)/2, d-3)
        data['navigation'] = dict(data['navigation'], _scope=(9,)*7)
        m.TrainerGUI._render_overlay_frame(app)
        assert o.map_popup is None
        assert '点击地点名称瞬移' not in canvas_texts(o.canvas)


def test_outside_click_and_actual_pointer_movement_keep_existing_idle_rules():
    popup = {'until': 102., '_bounds': (10, 10, 200, 100)}
    assert not popup_input(popup, 20, 20, now=100.)
    assert not popup_input(popup, 21, 20, now=101.9)
    assert not popup_input(popup, 21, 20, now=103.)
    assert popup_input(popup, 21, 20, now=104.)
    assert popup_input(popup, 0, 0, clicked=True, now=102.)


def test_split_group_and_popup_links_use_bottom_viewport_coordinates(overlay):
    o = overlay; app = owner(o); data = snapshot(); data['navigation'] = navigation()
    o.update_overlay(data, {})
    a, b, c, d, label, scope = o.canvas._map_details[0]
    assert b >= 450
    click(app, (a+c)/2, d-3)
    o.update_overlay(data, {})
    bottom = o._split_canvases[2]
    assert '点击地点名称瞬移' in canvas_texts(bottom)
    assert '点击地点名称瞬移' not in canvas_texts(o._split_canvases[1])
    local = o.map_popup['_bounds']; absolute = o.map_popup['_input_bounds']
    assert absolute == pytest.approx((local[0], local[1]+450, local[2], local[3]+450))
    link = next(box for box in o.canvas._map_hitboxes if len(box[4]) > 4 and box[4][4] == 'single')
    a, b, c, d, target, scope = link
    click(app, (a+c)/2, (b+d)/2)
    assert app.moves == [(target, scope)] and o.map_popup is None


def test_popup_page_and_link_never_activate_the_group_underneath(overlay):
    from map_interaction import GroupLabel, draw_detail_popup
    o = overlay; app = owner(o); o.ensure_window(); o.is_visible = True
    targets = tuple((i, '居民屋与远程补给地点'+str(i), i, 100+i) for i in range(60))
    label = GroupLabel('原组合', targets, (350, 600))
    app.show_map_group(label, SCOPE)
    o.canvas._map_hitboxes = []
    o.canvas._map_details = [(0, 0, 1280, 901, label, SCOPE)]
    draw_detail_popup(o.canvas, o.map_popup, {'_scope': SCOPE}, 1280, 901, 'Microsoft YaHei UI')
    page = next(b for b in o.canvas._map_hitboxes if b[4][4] == 'page')
    a, b, c, d, target, scope = page
    click(app, (a+c)/2, (b+d)/2)
    assert not app.moves and o.map_popup['page'] == target[1]
    o.canvas._map_hitboxes = []
    draw_detail_popup(o.canvas, o.map_popup, {'_scope': SCOPE}, 1280, 901, 'Microsoft YaHei UI')
    a, b, c, d, target, scope = next(b for b in o.canvas._map_hitboxes if b[4][4] == 'single')
    click(app, (a+c)/2, (b+d)/2)
    assert app.moves == [(target, scope)] and o.map_popup is None


def test_group_icon_still_double_clicks_its_representative(overlay):
    o = overlay; app = owner(o); o.ensure_window(); o.is_visible = True
    draw_navigation(o.canvas, navigation(), 1280, 901, 'Microsoft YaHei UI', True, False, background=False)
    a, b, c, d, target, scope = o.canvas._map_hitboxes[-1]
    # The icon sits above the exact location dots; this targets the group card.
    x, y = (a+c)/2, b+2
    click(app, x, y)
    assert o.map_popup is None and not app.moves, 'An icon click must not cover the second click with a popup'
    click(app, x, y, twice=True)
    assert app.moves == [(target, scope)]


@pytest.mark.parametrize('same_kind', (True, False))
def test_shortened_groups_and_repeated_places_also_have_individual_links(overlay, same_kind):
    o = overlay; o.ensure_window()
    data = navigation()
    names = ['城墙' if same_kind else '远程招募与升级设施位置'+str(i) for i in range(50)]
    data.update(markers=[(name, i*.001, '#A3BFC9') for i, name in enumerate(names)],
        _targets=[(i+1, name, i*.001, i+100) for i, name in enumerate(names)])
    draw_navigation(o.canvas, data, 480, 720, 'Microsoft YaHei UI', True, False, background=False)
    assert len(o.canvas._map_details) == 1
    label = o.canvas._map_details[0][4]
    assert len(label.payload['targets']) == 50
    if not same_kind: assert o.canvas._landmark_layout[0]['collapsed']


def test_legacy_grass_popup_anchor_is_above_the_actual_group_name(overlay):
    o = overlay; o.ensure_window()
    draw_navigation(o.canvas, navigation(), 640, 720, 'Microsoft YaHei UI', True, False,
        mode='classic_combo', zoom=2, icon_layout='ground', background=False)
    label = o.canvas._map_details[0][4]
    group_text = next(i for i in o.canvas.find_all() if o.canvas.type(i) == 'text'
        and o.canvas.itemcget(i, 'text').startswith('王城 /'))
    assert label.payload['anchor'][1] <= o.canvas.bbox(group_text)[1]
