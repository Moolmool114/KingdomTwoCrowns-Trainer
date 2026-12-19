"""R178: the zoom guidance is in the manual and available from a hover '?' button."""
from importlib.machinery import SourceFileLoader
from pathlib import Path
import tkinter as tk

from crownwatch_ui.detail_widgets import hover_tip
from crownwatch_ui.help_content import asset_directory, manual_content
from test_single_screen_r127 import pump


ROOT = Path(__file__).resolve().parents[1]


def _manual_zoom_row():
    for chapter in manual_content():
        for label, details in chapter.entries:
            if label.startswith('地图缩放'):
                return label, details
    raise AssertionError('地图缩放说明不在使用说明书里')


def test_handbook_and_regenerated_html_explain_default_and_zoom_levels():
    label, details = _manual_zoom_row()
    assert '默认推荐 1×' in label
    assert '固定的整岛总览' in details
    assert '不一定在游戏画面人物的正下方或HUD中央' in details
    assert '同一张全岛图为底按真实倍数放大' in details
    assert '立即以君主为中心跟随' in details
    assert '2×约显示半座岛' in details and '4×约四分之一' in details
    assert '都会清除之前的拖动/定位中心' in details
    assert '默认推荐用「1×」看整座岛' in next(c.introduction for c in manual_content() if '默认推荐用「1×」看整座岛' in c.introduction)
    html = (asset_directory().parent / '使用说明书.html').read_text(encoding='utf-8')
    # The shipped offline HTML must be the regenerated text, not a stale copy.
    assert '地图缩放（默认推荐 1×）' in html
    assert '默认推荐用「1×」看整座岛' in html
    for phrase in ('固定的整岛总览', '不一定在游戏画面人物的正下方或HUD中央', '2×约显示半座岛',
                   '4×约四分之一', '都会清除之前的拖动/定位中心'):
        assert phrase in html
    assert '**' not in details       # the plain-text handbook renderer does not parse bold


def test_help_button_is_attached_to_the_real_legacy_zoom_row(ui_root):
    module = SourceFileLoader('zoom_help_row_r178_main', str(ROOT / 'KingdomTrainer.pyw')).load_module()
    row = tk.Frame(ui_root)
    # Construct only the legacy base object (no process hooks, threads or GUI
    # startup); its real widget factory and help helper are exercised below.
    app = object.__new__(module.TrainerGUIBase)
    try:
        # The production zoom row packs full-island immediately before calling
        # this helper.  Use the same parent and check the resulting real widget.
        tk.Button(row, text='全岛', width=5).pack(side='left', padx=6)
        button = app._add_map_zoom_help(row)
        row.update()
        assert button is app.map_zoom_help_button and button.winfo_exists()
        assert str(button.cget('text')) == '?'
        assert button.bind('<Enter>') and button.bind('<Leave>')
        siblings = row.pack_slaves()
        assert siblings[-1] is button
        # The real legacy row calls this helper directly after 全岛.
        import inspect
        source = inspect.getsource(module.TrainerGUIBase.build_general_tab)
        assert "self._hud_dark_button(zoom_row,'全岛'" in source
        assert source.index('self._hud_dark_button(zoom_row,\'全岛\'') < source.index('self._add_map_zoom_help(zoom_row)')
    finally:
        row.destroy()


def test_help_button_and_text_are_also_built_in_the_modern_ui(production_hud):
    app, _ui = production_hud
    button = app.map_zoom_help_button
    assert button.winfo_exists() and str(button.cget('text')) == '?'
    assert button.bind('<Enter>') and button.bind('<Leave>')
    assert '默认推荐1×' in app.map_zoom_help_text
    assert '2×约半座岛' in app.map_zoom_help_text


def test_hover_help_appears_and_hides_without_focus_click(ui_root):
    module = SourceFileLoader('zoom_help_r178_main', str(ROOT / 'KingdomTrainer.pyw')).load_module()
    tip = module.MAP_ZOOM_HELP
    assert len(tip) < 130                  # concise: three short lines, not a wall
    assert len(tip.splitlines()) == 3
    assert '默认推荐1×' in tip and '2×约半座岛' in tip and '4×约四分之一' in tip
    assert '切档会重新跟随' in tip and '看全岛用1×；跟人物看附近用2×' in tip
    top = tk.Toplevel(ui_root)
    top.geometry('360x300+30+80')
    button = tk.Button(top, text='?', width=2)
    button.pack()
    hover_tip(button, tip, '#D6B879', ('Microsoft YaHei UI', 9))
    ui_root.update()
    assert button.winfo_viewable()
    try:
        def bubbles():
            return [w for w in button.winfo_children() if isinstance(w, tk.Toplevel)]
        assert not bubbles()
        button.event_generate('<Enter>', x=3, y=3)
        assert pump(ui_root, lambda: bool(bubbles()), timeout=1.5)
        bubble = bubbles()[0]
        labels = [w for w in bubble.winfo_children() if isinstance(w, tk.Label)]
        assert len(labels) == 1 and labels[0].cget('text') == tip
        ui_root.update_idletasks()
        assert int(labels[0].cget('wraplength')) == 300 and labels[0].winfo_reqwidth() <= 324
        # It must be fully inside the trainer window and above it, not clipped
        # under the owner or below another foreground application.
        left, top_y = top.winfo_rootx(), top.winfo_rooty()
        right, bottom = left + top.winfo_width(), top_y + top.winfo_height()
        bx, by = bubble.winfo_rootx(), bubble.winfo_rooty()
        assert left + 4 <= bx and bx + bubble.winfo_width() <= right - 4
        assert top_y + 4 <= by and by + bubble.winfo_height() <= bottom - 4
        assert int(bubble.attributes('-topmost')) == 1
        button.event_generate('<Leave>')
        assert pump(ui_root, lambda: not bubbles(), timeout=.4)
        assert not bubbles()
    finally:
        top.destroy()
