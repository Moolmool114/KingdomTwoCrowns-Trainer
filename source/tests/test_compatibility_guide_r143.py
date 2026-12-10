"""Check guide entry points, local illustrations, and the offline copy."""
import os
from types import SimpleNamespace as NS
from unittest.mock import Mock
import webbrowser

import pytest
from PIL import Image

from compatibility_checks import GUIDES, row
from crownwatch_ui.about_page import open_manual
from crownwatch_ui.compatibility_guide import open_guide
from crownwatch_ui.help_content import asset_directory, guide_content, manual_content, step_figures
from crownwatch_ui.help_figures import marked_picture
from test_window_input_r126 import pump
from troubleshooting import build_report
from troubleshooting_ui import open_troubleshooting
from ui_language import set_language


def test_native_and_offline_guides_cover_every_live_topic():
    guide = guide_content()
    by_id = {topic['id']: topic for topic in guide['topics']}
    assert len(by_id) == len(guide['topics'])
    assert set(by_id) == {*GUIDES.values(), 'compat-start', 'compat-feedback', 'usage-hud', 'usage-shortcuts',
                          'usage-map', 'usage-wallet', 'usage-memory', 'usage-performance'}
    manual = (asset_directory().parent / '使用说明书.html').read_text(encoding='utf-8')
    from tools.render_compatibility_manual import render_chapter, render_manual, render_quickstart, render_walkthroughs

    assert render_chapter(guide) in manual
    assert render_quickstart(guide) in manual
    assert render_walkthroughs(guide) in manual
    chapters = manual_content()
    assert len(chapters) == 9
    assert render_manual(chapters) in manual
    names = [label for chapter in chapters for label, _ in chapter.entries]
    assert len(names) == 281
    purse = next(details for chapter in chapters for label, details in chapter.entries if label == '钱袋模式与实体扩容')
    assert '43、52、70' in purse and '35 枚领取上限' in purse
    assert {'手柄快捷键', '手柄双键直达', '用手柄操作软件与轮盘', '手柄无法连接'} <= set(names)
    assert {'建筑编辑 · 读取本岛建筑', '建筑编辑 · 等级和拆除', '建筑编辑 · 耐久、免伤和施工',
            '斗蛐蛐 · 生成所选', '斗蛐蛐 · 生成编组', '斗蛐蛐 · 移除已生成'} <= set(names)
    assert {'交易与撤单 · 批量采购', '交易与撤单 · 钱袋编辑', '交易与撤单 · 撤单与召回',
            '建筑编辑 · 撤销施工', '斗蛐蛐 · 岛屿落点'} <= set(names)
    assert {'用 AI 修复接口', '一次排查多项', 'HUD 和多项功能都显示基础规则未匹配'} <= set(names)
    assert names.count('回拨战役日历') == 2
    assert '海港皇家灯塔' in names and '备船并调集工匠' in names
    assert {'法老之地 · 七岛进度', '法老之地小地图'} <= set(names)
    for topic in guide['topics']:
        assert len(topic['steps']) >= 3 and all(topic['verify']) and all(topic['followup'])
        if topic.get('image'):
            assert (asset_directory() / (topic['image'] + '.png')).is_file()
            assert 1 <= topic['image_after'] <= len(topic['steps'])


def test_each_tutorial_and_existing_guide_screenshot_has_numbered_marks():
    guide = guide_content()
    assert len(guide['quickstart']) == 7
    walkthroughs = {topic['id']: topic for topic in guide['walkthroughs']}
    assert set(walkthroughs) == {'how-map-search', 'how-building-card', 'how-wheel', 'how-vault', 'how-wallet',
                                'how-treasury', 'how-recruit', 'how-deck', 'how-battle', 'how-history',
                                'how-workspace', 'how-memory-transfer', 'how-sound-settings', 'how-downgrade',
                                'how-demolition', 'how-construction', 'how-front-warning', 'how-facility',
                                'how-hud-layout', 'how-wall-garrison', 'how-minimap-drag', 'how-minimap-teleport',
                                'how-hud-launcher', 'how-map-fog', 'how-appearance', 'how-auto-vault',
                                'how-mount-stamina', 'how-game-clock', 'how-citizen-bars', 'how-map-art',
                                'how-pause-hud', 'how-window-visibility', 'how-shortcut-keys',
                                'how-blessings-status', 'how-map-management', 'how-first-and-exit',
                                'how-get-resources', 'how-ingame-pointer', 'how-companion-skills',
                                'how-hourglass-freeze', 'how-hud-previews', 'how-payment-shortfall',
                                'how-combat-hud', 'how-farm-stable', 'how-map-modes', 'how-memory-switch',
                                'how-feedback-history', 'how-library', 'how-pharaoh-progress', 'how-workshop-camera-time',
                                'how-workshop-decay', 'how-game-file-patch', 'how-game-adaptation', 'how-steam-rollback'}
    topics = [*guide['quickstart'], *guide['walkthroughs'], *guide['topics']]
    assert len({topic['id'] for topic in topics}) == len(topics)
    referenced = {name for topic in topics for name in step_figures(topic).values()}
    referenced.update(topic['effect'] for topic in topics if 'effect' in topic)
    assert set(guide['figures']) == referenced
    for tutorial in walkthroughs.values():
        pictures = step_figures(tutorial)
        assert pictures and all(1 <= step <= len(tutorial['steps']) for step in pictures)
        assert len(pictures) == len(tutorial['pictures']) and all(tutorial['verify'])
    for key in ('how-map-search', 'how-building-card', 'how-wheel', 'how-wallet', 'how-treasury',
                'how-deck', 'how-battle'):
        assert walkthroughs[key]['effect']
    for key in ('how-workspace', 'how-memory-transfer', 'how-sound-settings', 'how-downgrade', 'how-demolition',
                'how-mount-stamina', 'how-game-clock', 'how-citizen-bars', 'how-map-art', 'how-pause-hud',
                'how-window-visibility', 'how-shortcut-keys', 'how-blessings-status',
                'how-map-management', 'how-first-and-exit', 'how-get-resources', 'how-ingame-pointer',
                'how-companion-skills', 'how-hourglass-freeze', 'how-hud-previews', 'how-payment-shortfall',
                'how-combat-hud', 'how-farm-stable', 'how-map-modes', 'how-memory-switch',
                'how-feedback-history', 'how-library', 'how-workshop-camera-time', 'how-workshop-decay',
                'how-game-file-patch', 'how-game-adaptation'):
        tutorial = walkthroughs[key]
        assert set(step_figures(tutorial)) == set(range(1, len(tutorial['steps']) + 1))
    for key, result in {'how-construction': 'live-construction-list', 'how-front-warning': 'live-wall-breach',
                        'how-facility': 'live-facility', 'how-ingame-pointer': 'live-help-pointer'}.items():
        assert walkthroughs[key]['effect'] == result
        assert '实机录屏截帧' in guide['figures'][result]['caption'][0]
    for key, results in {'how-payment-shortfall': {'live-help-payment'},
                         'how-combat-hud': {'live-help-combat-hp', 'live-help-combat-radar', 'live-help-enemy-map'},
                         'how-farm-stable': {'live-help-farm-footer'}}.items():
        pictures = step_figures(walkthroughs[key]).values()
        assert results.issubset(pictures)
        assert all('实机录屏截帧' in guide['figures'][result]['caption'][0] for result in results)
    for key, result in {'how-hud-layout': 'live-hud-layout-applied', 'how-wall-garrison': 'live-garrison-roster',
                        'how-minimap-drag': 'live-minimap-panned', 'how-minimap-teleport': 'live-map-teleport-arrival',
                        'how-map-art': 'live-map-art-changed', 'how-shortcut-keys': 'live-hotkey-deck-hidden',
                        'how-map-management': 'live-management-label-plate'}.items():
        assert walkthroughs[key]['effect'] == result
        assert '实机截图' in guide['figures'][result]['caption'][0]
    assert step_figures(walkthroughs['how-hud-launcher'])[3] == 'live-launcher-rail'
    assert step_figures(walkthroughs['how-hud-launcher'])[4] == 'live-launcher-restored'
    assert len(guide['figures']['live-minimap-drag-start']['marks']) == 2
    assert step_figures(walkthroughs['how-blessings-status'])[2] == 'live-blessing-active-r82'
    assert step_figures(walkthroughs['how-blessings-status'])[3] == 'live-blessing-pending-r82'
    for name in ('live-map-one-x', 'live-map-wall-icon', 'live-map-fog',
                 'live-teleport-combination', 'live-blessing-active-r82', 'live-blessing-pending-r82'):
        assert '实机录屏截帧' in guide['figures'][name]['caption'][0]
    for tutorial in guide['quickstart']:
        assert all(tutorial['verify']) and tutorial['image_after'] == 0 and len(tutorial['steps']) >= 2
    for name, figure in guide['figures'].items():
        width, height = figure['size']
        assert all(figure['caption']) and figure['marks']
        assert all(0 < x < end_x < width and 0 < y < end_y < height
                   for x, y, end_x, end_y in figure['marks'])
        with Image.open(asset_directory() / (name + '.png')) as original:
            assert original.size == (width, height)
            annotated = marked_picture(name, figure)
            assert annotated.size == original.size
            assert annotated.tobytes() != original.convert('RGB').tobytes()
            thumb = marked_picture(name, figure, (292, 300))
            assert thumb.width <= 292 and thumb.height <= 300
            assert (255, 207, 102) in thumb.getdata()


def test_real_troubleshooting_button_opens_single_native_page(ui_root, monkeypatch):
    browser = Mock(side_effect=AssertionError('Opening a native guide must not open a browser'))
    launch = Mock(side_effect=AssertionError('Opening a native guide must not open Explorer'))
    monkeypatch.setattr(webbrowser, 'open', browser)
    monkeypatch.setattr(os, 'startfile', launch)
    owner = NS(root=ui_root, hooker=NS(), _workshop_jobs=[], show_debug_log_window=lambda: None)
    window = open_troubleshooting(owner)
    window.pending = True  # Keep the live game and Windows interfaces outside this UI test.
    failure = row('game_installation', '游戏必需文件', 'fail', 'steam_installation_files', 'GameAssembly.dll', 'missing_files')
    window.report = build_report({}, {'compatibility': {'captured_at': 'test', 'checks': [failure]}})
    try:
        window.select_filter('基础兼容性')
        assert window.guide.winfo_manager() == 'pack'
        window.guide.invoke()
        topic_window = ui_root._software_child_pages['compatibility_guide']
        reader = topic_window.guide_reader
        assert reader.current == 'compat-game'
        result = reader.article.get('1.0', 'end')
        assert 'GameAssembly.dll' in result and '验证游戏文件的完整性' in result
        assert '看到这些就好了' in result and '还不行的话，记下这些' in result
        window.guide.invoke()
        assert ui_root._software_child_pages['compatibility_guide'] is topic_window
        assert pump(ui_root, lambda: reader.picture is not None, timeout=2.)
        reader.actual_size.invoke()
        assert topic_window._software_child_pages['guide_picture'].picture.width() > 0
        assert open_manual(ui_root) is topic_window and reader.mode == 'manual'
        guide_command = window.guide.cget('command')
        window.report = build_report({}, {'hud_options': {'map_master': False}})
        window.select_filter('HUD 与地图')
        assert window.guide.cget('command') == guide_command
        window.guide.invoke()
        assert ui_root._software_child_pages['compatibility_guide'] is topic_window
        assert reader.current == 'usage-map' and '地图总开关' in reader.article.get('1.0', 'end')
        browser.assert_not_called()
        launch.assert_not_called()
    finally:
        top = getattr(ui_root, '_software_child_pages', {}).get('compatibility_guide')
        if top is not None:
            top.destroy()
        window.close()


def test_native_manual_search_filters_and_marks_text(ui_root, monkeypatch):
    launch = Mock(side_effect=AssertionError('Native help should stay in Crownwatch'))
    monkeypatch.setattr(os, 'startfile', launch)
    top = open_manual(ui_root)
    reader = top.guide_reader
    try:
        assert reader.mode == 'manual' and reader.current == 'quick-first'
        assert '点完会看到' in reader.article.get('1.0', 'end')
        assert pump(ui_root, lambda: reader.picture is not None, timeout=2.)
        first = str(reader.picture)
        reader.query.set('把小地图放大')
        assert pump(ui_root, lambda: reader.current == 'quick-map' and reader.picture is not None)
        assert '1.25×' in reader.article.get('1.0', 'end')
        assert first not in ui_root.tk.call('image', 'names')
        reader.query.set('ｃｔｒｌ＋ｆ１０')
        assert pump(ui_root, lambda: reader.current == 'how-wallet')
        assert 's1' in reader.choices
        reader.select('s1')
        assert '钱袋容量无限' in reader.article.get('1.0', 'end')
        matches = reader.article.tag_ranges('match')
        assert [reader.article.get(a, b) for a, b in zip(matches[::2], matches[1::2])] == ['Ctrl+F10']
        reader.query.set('海港皇家灯塔')
        assert pump(ui_root, lambda: reader.current == 's8')
        assert '海边可以建造或升级灯塔' in reader.article.get('1.0', 'end')
        reader.query.set('法老之地七岛')
        assert pump(ui_root, lambda: reader.current == 'how-pharaoh-progress' and reader.picture is not None)
        assert '战役模式专区' in reader.article.get('1.0', 'end')
        reader.query.set('没有这个功能的名字')
        assert pump(ui_root, lambda: reader.current is None)
        assert '没有找到相关内容' in reader.article.get('1.0', 'end')
        reader.clear_search()
        assert pump(ui_root, lambda: len(reader.choices) == 70)
        assert len(reader.contents.get_children('quickstart')) == 7
        assert len(reader.contents.get_children('walkthroughs')) == 54
        assert len(reader.contents.get_children('reference')) == 9
        assert reader.article.cget('state') == 'disabled'
        reader.tabs.buttons['guide'].invoke()
        assert reader.current == 'compat-start'
        assert open_manual(ui_root) is top and reader.mode == 'manual'
        launch.assert_not_called()
    finally:
        top.destroy()


def test_walkthrough_step_images_open_individually_and_are_released(ui_root):
    top = open_manual(ui_root)
    reader = top.guide_reader
    top.geometry('650x525')
    try:
        reader.select('how-map-search')
        expected = ['walk-map-open', 'walk-map-search', 'effect-map-located']
        assert [item.name for item in reader.pictures] == expected
        assert pump(ui_root, lambda: all(item.photo is not None for item in reader.pictures), timeout=2.)
        assert len(reader.article.image_names()) == len(expected)
        assert all(item.photo.width() < reader.article.winfo_width() for item in reader.pictures)
        photos = {str(item.photo) for item in reader.pictures}
        visible = reader.article.get('1.0', 'end')
        assert '点小地图的放大镜' in visible and '游戏里的样子' in visible

        for number in (1, 2):
            link = f'figure_ref_{number}.first'
            reader.article.see(link)
            top.update()
            x, y, width, height = reader.article.bbox(link)
            reader.article.event_generate('<Motion>', x=x + width // 2, y=y + height // 2)
            reader.article.event_generate('<Button-1>', x=x + width // 2, y=y + height // 2)
            enlarged = top._software_child_pages['guide_picture']
            assert enlarged.picture_name == expected[number]
            assert enlarged.picture.width() == reader.figures[expected[number]]['size'][0]

        enlarged.destroy()
        reader.select('s0')
        assert not reader.pictures and not reader.article.image_names()
        assert photos.isdisjoint(ui_root.tk.call('image', 'names'))
    finally:
        top.destroy()


@pytest.mark.parametrize('lang, opening', [('zh', 'Windows 版本与位数'), ('en', 'Windows version and system type')])
def test_guide_is_readable_in_both_languages_and_releases_images(ui_root, lang, opening):
    set_language(ui_root, lang)
    try:
        top = open_guide(ui_root, 'compat-windows')
        top.geometry('630x500')
        reader = top.guide_reader
        assert pump(ui_root, lambda: reader.picture is not None, timeout=2.)
        assert reader.article.get('1.0', '1.end') == opening
        assert (('按顺序操作' if lang == 'zh' else 'Follow these steps') in reader.article.get('1.0', 'end'))
        assert ('使用帮助' if lang == 'zh' else 'Help') in top.title()
        original = str(reader.picture)
        assert reader.picture.width() < reader.article.winfo_width()
        assert open_guide(ui_root, 'compat-feedback') is top
        assert pump(ui_root, lambda: reader.picture is not None, timeout=2.)
        assert str(reader.picture) != original and original not in ui_root.tk.call('image', 'names')
        assert '兼容性检查.json' in reader.article.get('1.0', 'end')
        top.destroy()
        assert 'compatibility_guide' not in ui_root._software_child_pages
    finally:
        set_language(ui_root, 'zh')
