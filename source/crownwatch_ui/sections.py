"""Page content bound to the existing R98 feature owners."""
from types import SimpleNamespace
import tkinter as tk

from basic_ui import ACTION_LABELS, BASIC_ACTIONS
from basic_actions import SPEEDS
from building_card_hud import CARD_FIELDS
from context_hud import build_card_controls, build_context_controls
from map_clock_hud import MAP_MODE_LABELS
from map_icon_assets import ICON_LAYOUTS
from speed_controls import SPEED_PRESETS

from .animated_speed import AnimatedSpeed
from .detail_widgets import Flow, caption_parts, color_transition, control_border, hover_tip, show_art, watch
from .sprite_art import split_hotkey
from .layout import (AMBER, BLUE, CATEGORY_COLORS, CATEGORY_ICONS, GOLD, GREEN, HUD, INK,
                      INSET, LINE, MAP, MINT, MUTED, PANEL, RED, SKY, TAB_COLORS, TAB_LABELS,
                      TEAL, VIOLET, action, bind_wrap, face, rgb_mix, text)


class Sections:
    def make_intro(self, page):
        owner = self.owner
        key = page.key
        color = TAB_COLORS[key]
        intro = tk.Frame(page.intro, bg=rgb_mix(PANEL, color, .05), highlightthickness=1,
                         highlightbackground=LINE)
        intro.pack(fill='x', pady=(1, 7))
        tk.Frame(intro, bg=color, width=3).pack(side='left', fill='y')
        copy = tk.Frame(intro, bg=intro.cget('bg'))
        copy.pack(side='left', fill='x', expand=True, padx=12, pady=9)
        title = text(copy, TAB_LABELS[key], fg=color, size=17, bold=True)
        title.pack(fill='x')
        summaries = dict(general='日常操作 · 速度、生存与资源',
                         overlays='显示、地图与快捷轮盘',
                         campaign='猎犬与隐士保护 · 资源与防御共用通用功能',
                         challenge='伙伴防盗 · 坐骑技能 · 骷髅岛沙漏',
                         devtools='变速、瞬移、时代、神像与环境')
        summary = text(copy, summaries[key], fg=MUTED, size=13)
        summary.pack(fill='x', pady=(2, 0))
        row = tk.Frame(intro, bg=intro.cget('bg'))
        row._software_text_scale_limit = 1.5
        row.pack(side='right', padx=10, before=copy)
        bind_wrap(title, copy, 4)
        bind_wrap(summary, copy, 4)
        if key == 'devtools':
            text(row, textvariable=owner.workshop_controls_var, fg=GOLD, size=13).pack(anchor='e')
            owner.build_workshop_selfcheck(row)
            owner.workshop_status_label = text(page.intro, textvariable=owner.workshop_status_var,
                                               fg=MUTED, size=12, anchor='w')
            owner.workshop_status_label.pack(fill='x', padx=10, pady=(0, 5))
            return
        if key == 'overlays':
            return
        recommended = dict(general='⚡ 通用推荐配置', campaign='🌟 战役保全一键推荐', challenge='⚔️ 挑战岛全套一键推荐')
        action(row, recommended[key], lambda: owner.enable_recommended_tab(key),
               accent=GREEN if key == 'general' else color).pack(side='left', padx=(0, 5))
        action(row, '🔄 全部恢复关闭', lambda: owner.disable_tab(key), accent=RED).pack(side='left', padx=(0, 5))
        if key != 'general':
            guide = owner.show_campaign_guide_dialog if key == 'campaign' else owner.show_challenge_guide_dialog
            action(row, '📜 战役保全科技指南…' if key == 'campaign' else '🏆 官方5大挑战岛指南…',
                   guide, accent=BLUE).pack(side='left')
            owner.build_mode_shared_links(page.intro, key)
            self.skin_native(page.intro, color)

    def features_for(self, page, key):
        cheats = [item for item in self.cheats if item['tab'] == page.key and not item.get('custom_basic')]
        if page.key == 'campaign':
            return [item for item in cheats if ('航海' in item['category']) == (key == 'voyage')]
        if page.key == 'challenge':
            return [item for item in cheats if ('随行' in item['category']) == (key == 'mounts')]
        if page.key != 'general':
            return ()
        def group(item):
            if item['id'] in ('wallet_capacity', 'treasury_link'):
                return 'wallet'
            if item['id'] == 'mouse_pointer':
                return 'interface'
            category = item['category']
            for word, section in (('君主', 'ruler'), ('金币', 'resources'), ('防御', 'defense'), ('环境', 'environment')):
                if word in category:
                    return section
            raise ValueError('Unmapped feature category: ' + category)
        return [item for item in cheats if group(item) == key]

    def fill_section(self, page, key, parent, accent):
        owner = self.owner
        parent._crownwatch_accent = accent
        if page.key == 'devtools':
            names = {'timecam': 'timecam', 'visuals': 'visuals_rules', 'teleport': 'teleport',
                     'unlocks': 'unlocks', 'director': 'director', 'decay': 'decay', 'olympus': 'olympus'}
            if key == 'arena':
                owner.build_arena_section(parent)
            elif key == 'buildings':
                owner.build_building_editor(parent)
            else:
                getattr(owner, 'build_section_' + names[key])(parent)
                self.skin_native(parent, accent)
            owner.build_native_play_section(key, owner.devtool_sections[key], accent)
            return 0
        if key == 'speed':
            self.make_speed(parent)
            return 2
        if key == 'hud':
            self.make_hud(page, parent)
            return 21
        if key == 'navigation':
            self.make_map(page, parent)
            return 25
        if key == 'intelligence':
            self.make_intelligence(page, parent)
            return 12
        if key == 'wheel':
            from radial_editor import WheelEditor
            from .controller_controls import open_controller_settings
            action(parent, '手柄快捷键', lambda: open_controller_settings(self),
                   accent=HUD, glyph='controls').pack(anchor='w', pady=(2, 6))
            self.wheel_editor=WheelEditor(owner,parent)
            return 1
        if key == 'pharaoh':
            from .pharaoh_panel import PharaohCampaignPanel

            self.pharaoh_panel = PharaohCampaignPanel(parent, accent)
            return 0
        if key == 'supply':
            self.make_supply(parent)
            return len(owner._basic_configs)
        features = self.features_for(page, key)
        for item in features:
            self.feature_row(parent, item, accent)
            if item['id'] == 'full_gems':
                settings = Flow(parent, gap=8, refresh_on_text_change=True)
                settings.pack(fill='x', pady=(3, 6))
                limit = owner.resource_limit_35
                switch = self.chip(settings, '35 枚领取上限', limit, None, accent, glyph='lock')
                status = text(settings, '', fg=MUTED, size=13)

                def paint_limit(*_):
                    status.configure(text='开启 · 金币和宝石合计最多 35 枚' if limit.get()
                                     else '关闭 · 按游戏钱袋容量领取')
                    settings.request_text_layout()

                settings.add(switch)
                settings.add(status)
                watch(limit, status, paint_limit)
                paint_limit()
        if key == 'ruler':
            action(parent, '坐骑饱食与专属技能', lambda: owner.open_management('mount'),
                   accent=accent, glyph='horse').pack(anchor='w', pady=(5, 2))
        elif key == 'wallet':
            action(parent, '钱袋模式与实体扩容', lambda: owner.open_management('wallet'),
                   accent=accent, glyph='coin').pack(anchor='w', pady=(5, 2))
        return len(features)

    def make_speed(self, parent):
        owner = self.owner
        for index, (kind, title, modifier, color) in enumerate((
                ('monarch', '君主坐骑移动速度', 'Alt', SKY),
                ('npc', '友方 NPC（工匠 / 弓手）移动速度', 'Ctrl', VIOLET))):
            if index:
                tk.Frame(parent, bg=LINE, height=1).pack(fill='x', pady=6)
            header = self.section_row(parent, title, modifier + '+1–9', color,
                                      glyph='horse' if index==0 else 'villagers')
            caption = header.winfo_children()[0]
            caption._feature_caption = lambda value: split_hotkey(caption_parts(value)[1])[0]
            setattr(owner, 'lbl_' + kind + '_title', caption)
            value_label = text(header, '', fg=color, size=12)
            value_label.pack(side='right', padx=10)
            setattr(owner, 'lbl_' + kind + '_val', value_label)
            variable = getattr(owner, kind + '_speed')
            slider = AnimatedSpeed(parent, variable, getattr(owner, 'on_slider_' + kind + '_speed_change'), color, self.motion)
            slider.configure(bg=INSET, highlightbackground=LINE)
            slider.pack(fill='x', pady=(0, 5))
            setattr(owner, kind + '_slider', slider)
            flow = Flow(parent, gap=4)
            flow.pack(fill='x', pady=(0, 3))
            setter = getattr(owner, 'set_' + kind + '_speed')
            buttons = []
            for number, speed in enumerate(SPEED_PRESETS, 1):
                button = action(flow, f'{speed:g}×  [{modifier}+{number}]',
                                lambda value=speed, control=slider, callback=setter: control.invoke_preset(value, callback),
                                accent=color, pad=7, height=4)
                flow.add(button)
                buttons.append((speed, button))
            def paint(*_, values=buttons, var=variable, tone=color):
                current = float(var.get())
                for speed, button in values:
                    selected = abs(current - speed) < .05
                    button.configure(fg=tone if selected else MUTED,
                                     bg=rgb_mix(PANEL, tone, .24 if selected else .05))
                    control_border(self.motion,button,tone if selected else rgb_mix(LINE, tone, .18))
            watch(variable, slider, paint)
            paint()

    def make_hud(self, page, parent):
        owner = self.owner
        top = tk.Frame(parent, bg=rgb_mix(PANEL, HUD, .06), highlightbackground=rgb_mix(LINE, HUD, .3), highlightthickness=1)
        top.pack(fill='x', pady=(0, 6))
        bar = Flow(top, gap=8, refresh_on_text_change=True)
        bar.pack(fill='x', padx=7, pady=5)
        bar.add(self.chip(bar, 'HUD 总开关  ·  F11', owner.boss_hud_enabled, owner.toggle_master_hud, HUD,
                          key='boss_hud_enabled'))
        rates = tk.Frame(bar, bg=top.cget('bg'))
        text(rates, '刷新率', fg=MUTED, size=13, padx=4).pack(side='left')
        self.choices(rates, owner.hud_refresh_rate, (30, 60, 90, 120, 144, 165, 180), owner.set_hud_refresh_rate,
                     accent=HUD, width=4).pack(side='left')
        bar.add(rates)
        bar.add(self.chip(bar, '自动匹配屏幕', owner.hud_refresh_auto, owner.toggle_hud_refresh_auto, HUD,
                          key='hud_refresh_auto'))
        bar.add(action(bar, '信息卡布局', owner.open_hud_layout_editor, glyph='panels'))
        bar.add(action(bar, '🎯 模拟 HUD 预览', owner.test_boss_overlay, accent=HUD))
        text(parent, textvariable=owner._hud_rate_caption, fg=MUTED, size=12).pack(fill='x')
        owner.lbl_radar_status = text(parent, '突袭雷达 · 等待游戏', fg=MUTED, size=12, pady=3)
        owner.lbl_radar_status.pack(fill='x', pady=(0, 5))
        left, right = self.paired(parent, large_stack_at=650)
        right._crownwatch_accent = GOLD
        groups = (
            ('战斗预警', ('boss_bar_enabled', 'greed_bar_enabled', 'boss_radar_enabled', 'boss_sound_enabled')),
            ('王国与资产', ('citizen_bar_enabled', 'structure_bar_enabled', 'stats_hud_enabled', 'hotkey_deck_enabled')),
            ('君主与环境', ('stamina_bar_enabled', 'clock_enabled', 'minimap_enabled')),
            ('显示行为', ('merge_bars_enabled', 'hud_hide_on_menu','hud_launcher_enabled')))
        labels = {'boss_bar_enabled': 'Boss血条', 'greed_bar_enabled': '贪婪小怪', 'boss_radar_enabled': '突袭雷达',
                  'boss_sound_enabled': '突袭警报音效', 'citizen_bar_enabled': '王国子民', 'structure_bar_enabled': '防御工事',
                  'stats_hud_enabled': '国库看板', 'hotkey_deck_enabled': '快捷看板 [Ctrl+F11]',
                  'stamina_bar_enabled': '坐骑耐力', 'clock_enabled': '当天游戏时钟', 'minimap_enabled': '岛屿小地图',
                  'merge_bars_enabled': '扎堆合并', 'hud_hide_on_menu': '暂停菜单避让',
                  'hud_launcher_enabled':'游戏内唤醒按钮'}
        handlers = {'hotkey_deck_enabled': 'toggle_hotkey_deck_ui', 'clock_enabled': 'toggle_navigation_hud',
                    'minimap_enabled': 'toggle_navigation_hud', 'hud_hide_on_menu': 'toggle_pause_hud',
                    'hud_launcher_enabled':'toggle_hud_launcher'}
        for title, keys in groups:
            entries = []
            for key in keys:
                handler = handlers.get(key, 'toggle_' + key.removesuffix('_enabled'))
                entries.append((labels[key], getattr(owner, key), getattr(owner, handler), key))
            row = self.check_group(left, title, entries, HUD)
            if 'hotkey_deck_enabled' in keys:
                from .shortcut_settings import open_settings
                from .controller_controls import open_controller_settings
                row.add(action(row,'看板内容…',lambda:open_settings(self),accent=HUD,glyph='controls'))
                row.add(action(row,'手柄快捷键',lambda:open_controller_settings(self),accent=HUD,glyph='controls'))
        build_context_controls(owner, left, include_card=False)
        self.skin_native(left, HUD)
        card_heading = self.section_row(right, '建筑信息卡', '田埂预览', GOLD)
        action(card_heading,'全部状态',self.open_card_gallery,accent=GOLD,glyph='panels',pad=6,height=2).pack(side='right')
        from .card_styles import add_style_entry
        add_style_entry(self,right).pack(fill='x',pady=(0,5))
        page.card_canvas = tk.Canvas(right, bg=INSET, height=175, highlightthickness=0, bd=0)
        page.card_canvas._desktop_keep_art = True
        page.card_canvas.pack(fill='x')
        page.card_canvas.bind('<Configure>', lambda _: self.queue_previews('hud'))
        page.card_canvas.bind('<Map>', lambda _: self.queue_previews('hud'))
        page.card_canvas.bind('<Enter>', lambda _: self.simulate_card_interaction(page.card_canvas, True))
        page.card_canvas.bind('<Leave>', lambda _: self.simulate_card_interaction(page.card_canvas, False))
        build_card_controls(owner, right)
        self.skin_native(right, GOLD)

    def make_intelligence(self, page, parent):
        owner = self.owner
        left,right = self.paired(parent,5,6,stack_at=800)
        self.section_row(left, '设施情报', 'Ctrl+I', AMBER)
        def checks(group, title, rows):
            self.check_group(left, title, tuple((label, variable, callback, '')
                                                for label, color, variable, callback in rows), AMBER)
        owner.build_advisor_controls(SimpleNamespace(checks=checks, panels={'kingdom': left}))
        self.check_group(left,'底部文字背景',(('农庄与马厩文字背景',owner.facility_text_background,
            lambda:owner.toggle_footer_text_background('facility_text_background'),'facility_text_background'),),AMBER)
        action(left, '骑士小队', lambda: owner.open_management('squads'),
               accent=AMBER, glyph='knight').pack(anchor='w', pady=(5, 2))
        from .intelligence_preview import IntelligencePreview
        self.section_row(right, '情报预览', '示例地图', AMBER)
        page.intelligence_preview = IntelligencePreview(self,right)
        self.skin_native(left, AMBER)

    def make_supply(self, parent):
        owner = self.owner
        owner._basic_snapshot = None
        owner._basic_job = owner._remote_pending = False
        owner._remote_poll_job = None
        owner._camp_targets = {}
        owner._camp_choice = tk.StringVar(master=self.window, value='最近可招募')
        owner._basic_player = tk.StringVar(master=self.window, value='自动（本机君主）')
        owner._camp_speed = tk.IntVar(master=self.window, value=4)
        owner._basic_status = tk.StringVar(master=self.window, value='刷新查看营地人数、价格和店铺库存；按原生规则购买。')
        self.section_row(parent, '难民生成', color=TEAL)
        speed = tk.Frame(parent, bg=parent.cget('bg'))
        speed.pack(fill='x', pady=(0, 5))
        text(speed, '生成倍率', fg=MUTED, size=13).pack(side='left', padx=(0, 9))
        self.choices(speed, owner._camp_speed, SPEEDS, owner.basic_speed_changed,
                     accent=TEAL, width=4).pack(side='left')
        for item in owner._basic_configs:
            if item['id'] not in BASIC_ACTIONS:
                details = {
                    'fast_beggars': '只缩短营地和居民屋生成间隔；人数上限不变，当前周期可能先走完。',
                    'archers_no_queue': '弓箭手集中守墙，关闭恢复原有站位；射速、射程、箭塔及骑士编队不变。',
                    'worker_courage': '工匠遇敌继续作业；伤害与工作速度不变。',
                    'fast_coins': '连续投币更快，费用与余额规则不变。',
                    'coins_stay_dry': '金币落在地面，避免落水。',
                }
                row = dict(item, desc=details[item['id']])
                if item['id'] == 'fast_coins':
                    row['name'] = '快速投币 · 4倍'
                self.feature_row(parent, row, TEAL)
        self.section_row(parent, '远程招募与购买', color=TEAL)
        action(parent, '营地与居民屋补员', lambda: owner.open_management('staff'),
               accent=TEAL, glyph='camp').pack(anchor='w', pady=(0, 6))
        selection = tk.Frame(parent, bg=parent.cget('bg'))
        selection.pack(fill='x', pady=(0, 6))
        self.choices(selection, owner._basic_player, ('自动（本机君主）', 'P1 君主', 'P2 君主'),
                     owner.refresh_basic_status, accent=TEAL, width=18).pack(side='left')
        action(selection, '刷新营地与库存', owner.refresh_basic_status, accent=TEAL,
               glyph='radar').pack(side='right')
        target = tk.Frame(parent, bg=parent.cget('bg'))
        target.pack(fill='x', pady=(0, 6))
        text(target, '招募地点', fg=MUTED, size=13).pack(side='left', padx=(0, 8))
        owner._camp_menu = self.choices(target, owner._camp_choice, ('最近可招募',), accent=TEAL, width=30)
        owner._camp_menu.pack(side='left', fill='x', expand=True)
        flow = Flow(parent)
        flow.pack(fill='x', pady=3)
        motifs = dict(remote_recruit='camp', remote_house='villagers', remote_bow='archer',
                      remote_hammer='hammer', remote_scythe='scythe', remote_bread='bakery')
        for key, label in ACTION_LABELS.items():
            button = action(flow, label, lambda name=key: owner.toggle_cheat(name), accent=TEAL, glyph=motifs[key])
            flow.add(button)
            owner.cheat_widgets[key] = dict(button=button, row=flow,
                                           cheat=next(item for item in owner._basic_configs if item['id'] == key))
        text(parent, textvariable=owner._basic_status, fg=SKY, size=13, wraplength=900,
             justify='left').pack(fill='x', pady=(6, 2))
        owner.build_commerce_workbench(parent)

    def make_map(self, page, parent):
        owner = self.owner
        bar = Flow(parent, gap=8, refresh_on_text_change=True)
        bar.pack(fill='x', pady=(0, 6))
        bar.add(self.chip(bar, '地图总开关', owner.map_master_enabled, owner.toggle_map_master, MAP,
                          key='map_master_enabled'))
        style = tk.Frame(bar, bg=PANEL)
        text(style, '小地图样式', fg=MUTED, size=13, padx=4).pack(side='left')
        self.choices(style, owner.minimap_mode, tuple(MAP_MODE_LABELS.values()), owner.toggle_navigation_hud,
                     accent=MAP, width=17).pack(side='left')
        bar.add(style)
        zoom = tk.Frame(bar, bg=PANEL)
        text(zoom, '地图缩放', fg=MUTED, size=13, padx=4).pack(side='left', padx=(0, 4))
        for direction, caption, cap, tip in (
            (-1, '－', '−', '地图缩小 · 主键盘 - / 小键盘 −'),
            (1, '＋', '+', '地图放大 · 主键盘 = / 小键盘 +'),
        ):
            button = action(zoom, caption, lambda delta=direction: owner.change_minimap_zoom(delta),
                            accent=MAP, pad=6, height=4, key_hint=cap)
            button.pack(side='left')
            hover_tip(button, tip, MAP, face(12))
            if direction == -1:
                text(zoom, textvariable=owner.minimap_zoom_text, fg=GOLD, size=14, bold=True,
                     width=5, anchor='center').pack(side='left')
        action(zoom, '全岛', lambda: owner.change_minimap_zoom(0), pad=8, height=4).pack(side='left', padx=5)
        help_button=action(zoom,'?',lambda:None,accent=MAP,pad=6,height=4)
        help_button.pack(side='left',padx=(3,0))
        hover_tip(help_button,owner.map_zoom_help_text,MAP,face(12))
        owner.map_zoom_help_button=help_button
        bar.add(zoom)
        left, right = self.paired(parent, 5, 6, large_stack_at=640)
        groups = (
            ('图层与设施', (('实时怪物位置', 'minimap_enemies'), ('设施等级', 'minimap_levels'),
                         ('最前沿城墙耐久', 'minimap_wall_health'), ('工匠位置', 'minimap_workers'),
                         ('农夫位置', 'minimap_farmers'), ('0级建筑', 'minimap_zero_level'), ('树木', 'minimap_trees'),
                         ('防线与经营信息', 'information_enabled'))),
            ('背景', (('地图背景', 'minimap_background'), ('地点名称背景', 'minimap_label_background'),
                    ('信息面板背景', 'information_background'))),
            ('探索与收起', (('防剧透：仅显示已探索', 'minimap_fog'), ('静止8秒收起，移动展开', 'minimap_auto_fold'))))
        for title, items in groups:
            self.check_group(left, title, tuple((label, getattr(owner, key), owner.toggle_information_hud
                                               if key.startswith('information_') else owner.toggle_navigation_hud, key)
                                              for label, key in items), MAP)
        self.check_group(left,'底部文字背景',(('防线与经营文字背景',owner.management_text_background,
            lambda:owner.toggle_footer_text_background('management_text_background'),'management_text_background'),),MAP)
        header = self.section_row(left, '地点分类')
        for label, value in (('清空', False), ('全选', True)):
            action(header, label, lambda v=value: owner.set_minimap_categories(v), pad=6, height=2).pack(side='right', padx=2)
        flow = Flow(left)
        flow.pack(fill='x', pady=(1, 4))
        for label, variable in owner.minimap_categories.items():
            flow.add(self.chip(flow, label, variable, owner.toggle_navigation_hud,
                               CATEGORY_COLORS.get(label, MAP), glyph=CATEGORY_ICONS.get(label, '')))
        self.section_row(right, '岛屿预览', '示例地图', MAP)
        page.map_canvas = tk.Canvas(right, bg=INSET, height=302, highlightthickness=0, bd=0)
        page.map_canvas._desktop_keep_art = True
        page.map_canvas.pack(fill='x')
        page.map_canvas.bind('<Configure>', lambda _: self.queue_previews('navigation'))
        page.map_canvas.bind('<Map>', lambda _: self.queue_previews('navigation'))
        self.section_row(right, '图标排布')
        layout = Flow(right, gap=3, refresh_on_text_change=True)
        layout.pack(fill='x')
        for value, label in ICON_LAYOUTS.items():
            layout.add(self.radio(layout, label, owner.minimap_icon_layout, value, owner.toggle_navigation_hud, MAP))
        owner._build_map_icon_picker(right)
        self.skin_native(right, MAP)
