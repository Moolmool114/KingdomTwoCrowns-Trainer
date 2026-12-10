"""Real Tk geometry, stacking and bounded warning animation; no game access."""
import copy
import tkinter as tk
import tkinter.font as tkfont
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

import advisor_overlay as warnings
import ui_language
from hud_support import RetainedHUDCanvas


def warning_rows():
    return {
        '左侧': dict(low=True, hp=349, maximum=1000, enemies=25, distance=17.6),
        '右侧': dict(low=False, hp=700, maximum=1000, enemies=3, distance=8.2),
    }


@pytest.fixture
def canvas(ui_root):
    value = RetainedHUDCanvas(ui_root, width=2560, height=1351)
    yield value
    value.destroy()


def settled(canvas, rows, width, height, monkeypatch):
    monkeypatch.setattr(warnings.time, 'monotonic', lambda: 10.)
    warnings.draw_frontline(canvas, rows, width, height, 'Microsoft YaHei UI')
    painter = canvas._advisor_frontline_painter
    painter.paint(11.)
    monkeypatch.setattr(warnings.time, 'monotonic', lambda: 11.)
    return painter


@pytest.mark.parametrize('language', ('zh', 'en'))
@pytest.mark.parametrize('width,height', ((640,360), (800,450), (1280,360),
    (1280,720), (1920,540), (1920,1080), (2560,675), (2560,1351)))
def test_cards_fit_full_and_half_height_viewports_with_complete_readable_text(
        canvas, monkeypatch, language, width, height):
    monkeypatch.setattr(ui_language, '_locale', language)
    painter = settled(canvas, warning_rows(), width, height, monkeypatch)
    assert len(canvas.find_withtag(warnings.FrontlinePainter.TAG)) == 18
    bounds = {}
    for side in painter.SIDES:
        body = bounds[side] = canvas.bbox(painter.items[side, 'body'])
        assert 0 <= body[0] < body[2] <= width
        assert 0 <= body[1] < body[3] <= height
        for key in ('title', 'hp', 'threat'):
            item = painter.items[side, key]
            box = canvas.bbox(item)
            assert body[0] < box[0] <= box[2] < body[2], (language, width, height, side, key, body, box)
            assert body[1] < box[1] <= box[3] < body[3]
            assert '…' not in canvas.itemcget(item, 'text')
            font_spec = canvas.itemcget(item, 'font')
            # Tk Font.actual/cget converts negative pixel sizes to points.
            # Inspect the requested Canvas pixel size and actual line height.
            assert int(canvas.tk.splitlist(font_spec)[1]) <= -12
            font = tkfont.Font(root=canvas, font=font_spec)
            assert font.metrics('linespace') >= 12
        assert canvas.bbox(painter.items[side, 'title'])[3] <= canvas.bbox(painter.items[side, 'hp'])[1]
        assert canvas.bbox(painter.items[side, 'hp'])[3] <= canvas.bbox(painter.items[side, 'track'])[1]
        assert canvas.bbox(painter.items[side, 'track'])[3] <= canvas.bbox(painter.items[side, 'threat'])[1]
    assert bounds['左侧'][2] < bounds['右侧'][0]
    assert bounds['左侧'][0] <= 16 and bounds['右侧'][2] >= width-16


def test_unchanged_warning_performs_no_canvas_mutation_or_restack(canvas, monkeypatch):
    rows = warning_rows()
    painter = settled(canvas, rows, 1280, 900, monkeypatch)
    calls = []
    for name in ('coords', 'itemconfigure', 'tag_raise', '_create'):
        original = getattr(tk.Canvas, name)
        def recorded(self, *args, _original=original, _name=name, **kwargs):
            if self is canvas:
                calls.append((_name, args, kwargs))
            return _original(self, *args, **kwargs)
        monkeypatch.setattr(tk.Canvas, name, recorded)
    for _ in range(1000):
        warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
    assert not calls
    assert len(painter.items) == 18 and painter.timer is None


def test_changed_durability_only_updates_its_number_and_meter(canvas, monkeypatch):
    rows = warning_rows()
    painter = settled(canvas, rows, 1280, 900, monkeypatch)
    calls = []
    for name in ('coords', 'itemconfigure', 'tag_raise', '_create'):
        original = getattr(tk.Canvas, name)
        def recorded(self, *args, _original=original, _name=name, **kwargs):
            if self is canvas:
                calls.append((_name, args))
            return _original(self, *args, **kwargs)
        monkeypatch.setattr(tk.Canvas, name, recorded)
    rows['左侧']['hp'] = 348
    warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
    assert calls == [('itemconfigure', (painter.items['左侧', 'hp'],)),
                     ('coords', (painter.items['左侧', 'fill'], *painter._styles['左侧', 'fill'][0]))]


def test_frontline_stays_above_new_world_items_without_mutating_world(canvas, monkeypatch):
    rows = warning_rows()
    painter = settled(canvas, rows, 1280, 900, monkeypatch)
    world = tk.Canvas._create(canvas, 'text', (500,200), dict(text='原有NPC血条'))
    original = (canvas.coords(world), canvas.itemcget(world, 'text'))
    assert canvas.find_all()[-1] == world
    warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
    stack = canvas.find_all()
    assert stack.index(world) < min(stack.index(item) for item in painter.items.values())
    assert (canvas.coords(world), canvas.itemcget(world, 'text')) == original


def test_canvas_clear_and_panel_hide_restore_same_sides_without_leak(canvas, monkeypatch):
    rows = warning_rows()
    painter = settled(canvas, rows, 1280, 900, monkeypatch)
    for _ in range(30):
        warnings.draw_frontline(canvas, {}, 1280, 900, 'Microsoft YaHei UI')
        assert all(canvas.itemcget(item, 'state') == 'hidden' for item in painter.items.values())
        warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
        assert len(canvas.find_all()) == 18
        assert all(canvas.itemcget(item, 'state') == 'normal' for item in painter.items.values())
    canvas.delete('all')
    warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
    assert len(canvas.find_all()) == 18
    assert all(canvas.type(item) for item in painter.items.values())


def test_all_off_has_no_painter_items_or_timer_and_cancels_animation(canvas, monkeypatch):
    warnings.draw_frontline(canvas, {}, 1280, 900, 'Microsoft YaHei UI')
    assert not hasattr(canvas, '_advisor_frontline_painter')
    assert not canvas.find_all()
    monkeypatch.setattr(canvas, 'winfo_ismapped', lambda: True)
    monkeypatch.setattr(warnings.time, 'monotonic', lambda: 10.)
    rows = warning_rows()
    warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
    painter = canvas._advisor_frontline_painter
    timer = painter.timer
    assert timer and timer in canvas.tk.call('after', 'info')
    for _ in range(100):
        warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
        assert painter.timer == timer
    warnings.draw_frontline(canvas, {}, 1280, 900, 'Microsoft YaHei UI')
    assert painter.timer is None and timer not in canvas.tk.call('after', 'info')
    for _ in range(100):
        warnings.draw_frontline(canvas, {}, 1280, 900, 'Microsoft YaHei UI')
    assert painter.timer is None


def test_animation_is_short_independent_and_does_not_restart_on_live_data(canvas, monkeypatch):
    monkeypatch.setattr(canvas, 'winfo_ismapped', lambda: True)
    rows = warning_rows()
    painter = settled(canvas, rows, 1280, 900, monkeypatch)
    assert painter.timer is None
    entered = copy.deepcopy(painter.entered)
    rows['左侧']['enemies'] = 26
    warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
    assert painter.entered == entered and painter.timer is None


def test_destroy_cancels_outstanding_animation(canvas, monkeypatch):
    monkeypatch.setattr(canvas, 'winfo_ismapped', lambda: True)
    warnings.draw_frontline(canvas, warning_rows(), 1280, 900, 'Microsoft YaHei UI')
    painter = canvas._advisor_frontline_painter
    timer = painter.timer
    assert timer
    canvas.destroy()
    assert painter.timer is None and timer not in canvas.tk.call('after', 'info')


def test_unknown_distance_does_not_discard_warning_or_change_hp(canvas, monkeypatch):
    rows = warning_rows()
    rows['左侧']['distance'] = None
    painter = settled(canvas, rows, 1280, 900, monkeypatch)
    assert canvas.itemcget(painter.items['左侧', 'threat'], 'text') == '敌群 25'
    assert canvas.itemcget(painter.items['左侧', 'hp'], 'text') == '349/1000'


def test_large_exact_numbers_remain_readable_without_sharing_a_text_row(canvas, monkeypatch):
    rows = warning_rows()
    rows['左侧'].update(hp=2147483647, maximum=2147483647, enemies=2048, distance=17.9)
    painter = settled(canvas, rows, 640, 360, monkeypatch)
    body = canvas.bbox(painter.items['左侧', 'body'])
    hp = canvas.bbox(painter.items['左侧', 'hp'])
    threat = canvas.bbox(painter.items['左侧', 'threat'])
    assert body[0] < hp[0] < hp[2] < body[2]
    assert hp[3] < threat[1]
    assert canvas.itemcget(painter.items['左侧', 'hp'], 'text') == '2147483647/2147483647'


def test_language_change_refreshes_text_without_recreating_items(canvas, monkeypatch):
    rows = warning_rows()
    painter = settled(canvas, rows, 1280, 900, monkeypatch)
    ids = dict(painter.items)
    monkeypatch.setattr(ui_language, '_locale', 'en')
    warnings.draw_frontline(canvas, rows, 1280, 900, 'Microsoft YaHei UI')
    assert painter.items == ids
    assert canvas.itemcget(painter.items['左侧', 'title'], 'text') == 'LEFT · WALL LOW'
    assert canvas.itemcget(painter.items['右侧', 'threat'], 'text') == 'Enemies 3 · 8m'


@pytest.mark.parametrize('split', (False, True))
@pytest.mark.parametrize('boss_side,expected_side,x', (
    ('left', '右侧', -40.), ('right', '左侧', 140.)))
def test_actual_overlay_keeps_same_side_boss_without_duplicate_split_alerts(
        ui_root, split, boss_side, expected_side, x):
    from test_split_hud import m, snapshot
    data = snapshot()
    data['bosses_'+boss_side] = [dict(uid=40, x=x, hp=8, max_hp=10, name='既有首领', dist=40.)]
    if not split:
        data.pop('views')
    overlay = m.BossOverlay(ui_root, NS(h_process=1, pid=123, module_base=0,
        get_game_window_rect=lambda: (999,-30000,-30000,1280,901)))
    overlay.integrity_ok = True
    overlay.advisor_frontline = warning_rows()
    try:
        with patch.object(m.user32, 'IsIconic', return_value=0), \
                patch.object(m.user32, 'GetForegroundWindow', return_value=0):
            overlay.update_overlay(data, {})
        top = overlay._split_canvases[1] if split else overlay.canvas
        painter = top._advisor_frontline_painter
        # R72: the Boss's identity does not replace the wall/enemy information.
        # Both original Boss and same-side frontline remain visible.
        assert set(painter.rows) == {'左侧','右侧'}
        assert len(top.find_withtag(warnings.FrontlinePainter.TAG)) == 18
        for bounds in top._advisor_frontline_bounds.values():
            assert all(not warnings._overlap(bounds,blocked) for blocked in painter.blocked)
        assert any('既有首领' in top.itemcget(item, 'text') for item in top.find_all()
                   if top.type(item) == 'text' and top.itemcget(item, 'state') != 'hidden')
        assert any('工匠' in top.itemcget(item, 'text') for item in top.find_withtag('__hud_world')
                   if top.type(item) == 'text' and top.itemcget(item, 'state') != 'hidden')
        if split:
            bottom = overlay._split_canvases[2]
            assert not bottom.find_withtag(warnings.FrontlinePainter.TAG)
            assert bottom._map_hitboxes
        else:
            assert top._map_hitboxes
    finally:
        overlay.close()


@pytest.mark.parametrize('split', (False, True))
def test_master_hud_off_hides_frontline_when_workshop_notice_keeps_overlay_open(ui_root, split):
    from test_split_hud import m, snapshot
    data = snapshot()
    if not split:
        data.pop('views')
    overlay = m.BossOverlay(ui_root, NS(h_process=1, pid=123, module_base=0,
        get_game_window_rect=lambda: (999,-30000,-30000,1280,901)))
    overlay.integrity_ok = True
    overlay.advisor_frontline = warning_rows()
    try:
        with patch.object(m.user32, 'IsIconic', return_value=0), \
                patch.object(m.user32, 'GetForegroundWindow', return_value=0):
            overlay.update_overlay(data, {})
            top = overlay._split_canvases[1] if split else overlay.canvas
            painter = top._advisor_frontline_painter
            assert any(top.itemcget(item, 'state') != 'hidden' for item in painter.items.values())
            overlay.hud_enabled = False
            overlay.notify_workshop('功能已关闭', False)
            overlay.update_overlay(data, {})
        assert overlay.is_visible
        assert all(top.itemcget(item, 'state') == 'hidden' for item in painter.items.values())
        assert painter.timer is None
        assert any('功能已关闭' == top.itemcget(item, 'text') for item in top.find_all()
                   if top.type(item) == 'text' and top.itemcget(item, 'state') != 'hidden')
    finally:
        overlay.close()


def test_pause_hide_show_rebuilds_warning_items_without_duplicate_or_missing_map(ui_root):
    from test_split_hud import m, snapshot
    data = snapshot()
    overlay = m.BossOverlay(ui_root, NS(h_process=1, pid=123, module_base=0,
        get_game_window_rect=lambda: (999,-30000,-30000,1280,901)))
    overlay.integrity_ok = True
    overlay.advisor_frontline = warning_rows()
    try:
        with patch.object(m.user32, 'IsIconic', return_value=0), \
                patch.object(m.user32, 'GetForegroundWindow', return_value=0):
            for _ in range(5):
                overlay.update_overlay(data, {})
                top = overlay._split_canvases[1]
                bottom = overlay._split_canvases[2]
                painter = top._advisor_frontline_painter
                assert len(top.find_withtag(warnings.FrontlinePainter.TAG)) == 18
                assert bottom._map_hitboxes
                overlay.hide()
                assert not overlay.is_visible and not top.find_all() and not bottom.find_all()
                if painter.timer is not None:
                    top.after_cancel(painter.timer)
                painter.tick()
                assert painter.timer is None and not top.find_all()
    finally:
        overlay.close()
