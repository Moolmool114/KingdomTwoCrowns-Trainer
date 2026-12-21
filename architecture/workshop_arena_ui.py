"""Browse original units and arrange the next spawn in the workshop."""
from threading import Event
from types import SimpleNamespace
import cwmodel as tk

from crownwatch_ui.detail_widgets import Flow, hover_tip, show_art, watch
from crownwatch_ui.dialogs import assets
from crownwatch_ui.layout import (AMBER, BLUE, GOLD, GREEN, INK, INSET, MUTED, PANEL, RED, TEAL,
                                  bind_wrap, face, rgb_mix, text)
from crownwatch_ui.workshop_widgets import (Catalogue, Meter, Quantity, catalogue_header, compact_action,
                                            active_catalogue, editor_columns, generation, operation_busy,
                                            set_caption, set_enabled, tabs)
from map_icon_assets import ICON_KEYS
from map_search import normalize, terms
from standalone_runtime import memory_allowed
from ui_language import current_language, tr
from workshop_runtime import WorkshopUnavailable, bind_scene_task
from workshop_spawn import ARENA_POINTS, ArenaPoint, CATEGORIES, MAX_BATCH, MAX_ROWS, validate_roster


POSITIONS = (('君主身边', 'crown'), ('镜头中央', 'waypoint'))
CATEGORY_ART = {'敌方': ('beast', RED), '王国': ('villagers', TEAL), '动物': ('hound', BLUE),
                '坐骑': ('horse', BLUE), '物件与其他': ('workshop', MUTED)}
FACTIONS = (('王国', TEAL), ('敌方', RED), ('其他', BLUE))
UNIT_ART = {'弓箭手': 'archer', '骑士': 'guard', '工匠': 'hammer', '农夫': 'farm',
            '财政官': 'treasury', '流民': 'camp', '标枪兵': 'swords', '长矛兵': 'guard',
            '骷髅狮鹫': '狮鹫', '瘟疫战马': '战马', '魔物弓箭手': 'archer', '魔物骑士': 'guard',
            '大黑猫': '大黑猫解锁点', '法老战车': '法老战车解锁点', '骷髅马': '骷髅马解锁点'}


def arena_caption(row):
    return row[3] if current_language() == 'en' else row[2]


def arena_match(query, row):
    names, spellings = terms(row[2], row[3])
    return any(query in name for name in names) or (query.isascii() and len(query) >= 2
                                                    and any(name.startswith(query) for name in spellings))


def unit_art(row):
    glyph, color = CATEGORY_ART[row[1]]
    name = row[2].partition('（')[0]
    return UNIT_ART.get(name, name if name in ICON_KEYS else glyph), color


def roster_key(key, at_camera):
    label = int(at_camera) if type(at_camera) is bool else f'{at_camera.kind}:{at_camera.x}'
    return f'{label}:{key}'


def placement_name(point):
    if type(point) is bool:
        return tr(POSITIONS[point][0])
    if point.kind == 'map':
        return f'X {point.x:+.1f}'
    return tr(ARENA_POINTS[point.kind])


def group_spawns(roster, catalogue):
    by_position = [{name: 0 for name, _ in FACTIONS} for _ in POSITIONS]
    for key, count, at_camera in roster:
        if type(at_camera) is not bool:
            continue
        category = catalogue[key][1]
        by_position[at_camera][category if category in ('敌方', '王国') else '其他'] += count
    return by_position


class WorkshopArenaUI:
    def build_arena_section(self, parent):
        panel = tk.Frame(parent, bg=parent.cget('bg'))
        panel.pack(fill='x', padx=9, pady=(7, 4))
        self.devtool_sections['arena'] = panel
        art, _ = assets(panel)
        self._arena_catalog = ()
        self._arena_by_key = {}
        self._arena_scope = None
        self._arena_auto_scope = None
        self._arena_request = None
        self._arena_run = None
        self._arena_roster = []
        self._arena_drafts = []
        self._arena_group = tk.StringVar(panel, CATEGORIES[0])
        self._arena_search = tk.StringVar(panel)
        self._arena_count = tk.StringVar(panel, '1')
        self._arena_position = tk.StringVar(panel, POSITIONS[0][0])
        self._arena_map_point = None
        self._arena_bad_point = None
        self._arena_map_cursor = None
        self._arena_map_message = tk.StringVar(panel)
        self._arena_geometry = None
        self._arena_anchor_buttons = {}
        self._arena_name = tk.StringVar(panel)
        self._arena_category = tk.StringVar(panel)
        self._arena_catalog_count = tk.StringVar(panel)
        self._arena_total = tk.StringVar(panel)
        self._arena_status = tk.StringVar(panel, '进入岛屿后可读取生成清单。')

        library, details = editor_columns(panel)
        search, self._arena_refresh_button = catalogue_header(library, '搜索名称', self._arena_search,
                                                               '读取清单', self.arena_refresh)
        tabs(library, self._arena_group, ((name, '物件' if name == CATEGORIES[-1] else name) for name in CATEGORIES))
        self._arena_library = Catalogue(library, self.arena_selection_changed, rows=5, detail_width=66, fixed_width=True)
        self._arena_library.pack(fill='x', padx=9)
        self._arena_library.enable_search_keys(search)
        text(library, '', textvariable=self._arena_catalog_count, fg=MUTED, size=12).pack(fill='x', padx=10, pady=(6, 7))

        header = tk.Frame(details, bg=details.cget('bg'))
        header.pack(fill='x', pady=(1, 6))
        self._arena_art = art
        self._arena_icon = tk.Label(header, bg=header.cget('bg'), borderwidth=0)
        self._arena_icon.pack(side='left', padx=(1, 9), pady=2)
        self._arena_badge = text(header, '', textvariable=self._arena_category, fg=MUTED, size=13)
        self._arena_badge.pack(side='right', padx=(8, 0))
        copy = tk.Frame(header, bg=header.cget('bg'))
        copy.pack(side='left', fill='x', expand=True)
        name = text(copy, '', textvariable=self._arena_name, size=19, bold=True, justify='left')
        name.pack(fill='x')
        bind_wrap(name, copy, 0)

        controls = Flow(details, gap=5, refresh_on_text_change=True)
        controls.pack(fill='x', pady=(0, 4))
        controls.add(text(controls, '数量', fg=MUTED, size=13, padx=1, pady=6))
        self._arena_quantity = Quantity(controls, self._arena_count, MAX_BATCH)
        controls.add(self._arena_quantity)
        self._arena_spawn_button = compact_action(controls, '生成所选', lambda: self.arena_spawn(False),
                                                   glyph='villagers', accent=GOLD)
        self._arena_despawn_button = compact_action(controls, '移除已生成', self.arena_despawn, accent=RED)
        hover_tip(self._arena_despawn_button, '按数量移除本次连接在本岛生成的所选单位。', GOLD, face(13))
        self._arena_add_button = compact_action(controls, '加入编组', self.arena_add)
        controls.add(self._arena_spawn_button)
        controls.add(self._arena_despawn_button)
        controls.add(self._arena_add_button)
        controls.add(compact_action(controls, '岛屿落点', self.toggle_arena_map, glyph='waypoint'))

        placement = tk.Frame(details, bg=details.cget('bg'))
        placement.pack(fill='x', pady=(0, 4))
        placement.columnconfigure((0, 1), weight=1, uniform='arena_positions')
        self._arena_placements = []
        for i, (point, glyph) in enumerate(POSITIONS):
            card = tk.Frame(placement, bg=INSET)
            card.grid(row=0, column=i, sticky='nsew', padx=(0, 4) if i == 0 else (4, 0))
            title = tk.Frame(card, bg=INSET)
            title.pack(fill='x', padx=5, pady=(3, 1))
            control = compact_action(title, point, lambda label=point: self.select_arena_default(label), glyph=glyph, pad=5)
            control.pack(side='left')
            count = tk.StringVar(card)
            text(title, '', textvariable=count, fg=INK, size=14, bold=True).pack(side='right', padx=1)
            meter = Meter(card, height=5)
            meter.pack(fill='x', padx=7, pady=(1, 3))
            legend = tk.StringVar(card)
            label = text(card, '', textvariable=legend, fg=MUTED, size=12, justify='left')
            label.pack(fill='x', padx=7, pady=(0, 4))
            bind_wrap(label, card, 14)
            self._arena_placements.append((control, count, meter, legend))

        roster_heading = tk.Frame(details, bg=details.cget('bg'))
        roster_heading.pack(fill='x', pady=(0, 3))
        self._arena_roster_heading = roster_heading
        self._arena_map_area = tk.Frame(details, bg=INSET)
        self._arena_map_before = roster_heading
        map_buttons = Flow(self._arena_map_area, gap=3, refresh_on_text_change=True)
        map_buttons.pack(fill='x', padx=3, pady=2)
        for kind in ('castle','left','right'):
            button = compact_action(map_buttons, ARENA_POINTS[kind], lambda key=kind: self.select_arena_point(key), pad=5)
            self._arena_anchor_buttons[kind] = button
            map_buttons.add(button)
        self._arena_map = tk.Canvas(self._arena_map_area, width=408, height=45, bg=INSET, highlightthickness=0, takefocus=True)
        self._arena_map.pack(fill='x', padx=5, pady=(0, 4))
        self._arena_map.bind('<Configure>', lambda _: self.paint_arena_map())
        self._arena_map.bind('<Button-1>', self.pick_arena_map)
        for key in ('Left', 'Right', 'Home', 'End', 'Return', 'space'):
            self._arena_map.bind(f'<{key}>', self.navigate_arena_map)
        self._arena_map.bind('<FocusIn>', lambda _: self.paint_arena_map())
        self._arena_map.bind('<FocusOut>', lambda _: self.paint_arena_map())
        hover_tip(self._arena_map, '方向键移动落点，按回车确认。', GOLD, face(13))
        self._arena_map_error = text(self._arena_map_area, '', textvariable=self._arena_map_message,
                                     fg=AMBER, size=12, justify='left')
        bind_wrap(self._arena_map_error, self._arena_map_area, 12)
        text(roster_heading, '出场编组', size=14, bold=True).pack(side='left')
        self._arena_batch_slot = tk.Frame(roster_heading, bg=roster_heading.cget('bg'))
        self._arena_stop_slot = tk.Frame(roster_heading, bg=roster_heading.cget('bg'))
        self._arena_batch_slot.pack(side='right', padx=(6, 0))
        self._arena_batch_button = compact_action(self._arena_batch_slot, '生成编组', lambda: self.arena_spawn(True),
                                                   glyph='forward', accent=GOLD)
        self._arena_batch_button.pack(fill='x')
        self._arena_stop_button = compact_action(self._arena_stop_slot, '停止剩余生成', self.arena_cancel,
                                                  glyph='pause', accent=RED)
        self._arena_stop_button.pack(fill='x')
        self._arena_total_label = text(roster_heading, '', textvariable=self._arena_total, fg=MUTED, size=12)
        self._arena_total_label.pack(side='right')
        self._arena_roster_tools = Flow(details, gap=3, refresh_on_text_change=True)
        self._arena_less = compact_action(self._arena_roster_tools, '−1', lambda: self.arena_adjust(-1), pad=4)
        self._arena_more = compact_action(self._arena_roster_tools, '+1', lambda: self.arena_adjust(1), pad=4)
        self._arena_move = compact_action(self._arena_roster_tools, '更改落点', self.arena_move, pad=5)
        self._arena_remove_button = compact_action(self._arena_roster_tools, '移出编组', self.arena_remove, pad=5)
        self._arena_undo_button = compact_action(self._arena_roster_tools, '撤销编组改动', self.arena_undo,
                                                 glyph='cycle', pad=5)
        hover_tip(self._arena_move, '把所选编组行移到当前落点', GOLD, face(13))
        hover_tip(self._arena_undo_button, '恢复上一步编组草稿 · Ctrl+Z', GOLD, face(13))
        for control in (self._arena_less, self._arena_more, self._arena_move, self._arena_remove_button,
                        self._arena_undo_button):
            self._arena_roster_tools.add(control)
        self._arena_progress = Meter(details, height=4)
        self._arena_feedback = text(details, '', textvariable=self._arena_status, fg=MUTED, size=13, justify='left')
        self._arena_feedback.pack(fill='x', pady=(0, 3))
        bind_wrap(self._arena_feedback, details, 0)
        self._arena_list = Catalogue(details, self.arena_buttons, rows=2, detail_width=129)
        self._arena_list.pack(fill='x')
        self._arena_list.tree.bind('<Delete>', lambda _: self.arena_remove() or 'break')
        self._arena_list.tree.bind('<Control-z>', lambda _: self.arena_undo() or 'break')
        watch(self._arena_group, panel, self.arena_filter)
        watch(self._arena_search, panel, self.arena_filter)
        watch(self._arena_count, panel, lambda *_: self.arena_buttons())
        watch(self._arena_position, panel, lambda *_: self.paint_arena_placements())
        self._arena_library.on_relayout = self.arena_filter
        self._arena_list.on_relayout = self.paint_arena_roster
        self.arena_filter()
        self.paint_arena_roster()

    def arena_receipt(self, message, color=MUTED):
        self._arena_status.set(message)
        self._arena_feedback.configure(fg=color)

    def arena_filter(self, *_):
        group = self._arena_group.get()
        query = normalize(self._arena_search.get())
        visible = tuple(row for row in self._arena_catalog if (group == CATEGORIES[0] or group == row[1])
                        and (not query or arena_match(query, row)))
        rows = ((row[0], arena_caption(row), tr('物件' if row[1] == CATEGORIES[-1] else row[1]),
                 *unit_art(row)) for row in visible)
        self._arena_library.set_rows(rows,
                                     self._arena_library.selected(), empty='没有匹配的单位' if self._arena_scope else '生成清单尚未读取',
                                     compact=not self._arena_catalog,
                                     retain=self._arena_by_key)
        count = f'{len(visible)} / {len(self._arena_catalog)} 种' if self._arena_scope else ''
        if count != self._arena_catalog_count.get():
            self._arena_catalog_count.set(count)
        self.arena_selection_changed()

    def arena_selection_changed(self):
        row = self._arena_by_key.get(self._arena_library.selected())
        glyph, color = unit_art(row) if row else ('villagers', MUTED)
        image = self._arena_art.icon(glyph, 35, color)
        if image is not getattr(self._arena_icon, '_review_art', None):
            show_art(self._arena_icon, image)
        name = arena_caption(row) if row else '请选择单位'
        if name != self._arena_name.get():
            self._arena_name.set(name)
        category = row[1] if row else ''
        if category != self._arena_category.get():
            self._arena_category.set(category)
        if color != self._arena_badge.cget('fg'):
            self._arena_badge.configure(fg=color)
        self.arena_buttons()

    def arena_roster_index(self):
        picked = self._arena_list.selected()
        return next((i for i, (key, _, at_camera) in enumerate(self._arena_roster)
                     if picked == roster_key(key, at_camera)), None)

    def arena_buttons(self):
        busy = self._arena_request is not None
        amount = self._arena_quantity.number()
        unit = self._arena_library.selected()
        destination = self.arena_at_camera()
        selected = unit in self._arena_by_key and amount is not None and destination is not None
        index = self.arena_roster_index()
        row = self._arena_roster[index] if index is not None else None
        total = sum(count for _, count, _ in self._arena_roster)
        can_add = selected and total+amount <= MAX_BATCH and (
            len(self._arena_roster) < MAX_ROWS or any(key == unit and point == destination
                                                      for key, _, point in self._arena_roster))
        self._arena_quantity.enable(not busy and bool(self._arena_library.selected()))
        set_caption(self._arena_refresh_button, '刷新清单' if self._arena_scope else '读取清单')
        has_draft = bool(self._arena_drafts)
        if (row is not None or has_draft) and not self._arena_roster_tools.winfo_manager():
            self._arena_roster_tools.pack(after=self._arena_roster_heading, fill='x', pady=(0, 4))
        elif row is None and not has_draft:
            self._arena_roster_tools.pack_forget()
        if self._arena_run is not None and not self._arena_stop_slot.winfo_manager():
            self._arena_batch_slot.pack_forget()
            self._arena_stop_slot.pack(side='right', padx=(6, 0), before=self._arena_total_label)
        elif self._arena_run is None and not self._arena_batch_slot.winfo_manager():
            self._arena_stop_slot.pack_forget()
            self._arena_batch_slot.pack(side='right', padx=(6, 0), before=self._arena_total_label)
        for button, enabled in (
                (self._arena_refresh_button, not busy),
                (self._arena_spawn_button, not busy and selected),
                (self._arena_despawn_button, not busy and unit in self._arena_by_key and amount is not None),
                (self._arena_add_button, not busy and can_add),
                (self._arena_batch_button, not busy and bool(self._arena_roster)),
                (self._arena_remove_button, not busy and row is not None),
                (self._arena_less, not busy and row is not None and row[1] > 1),
                (self._arena_more, not busy and row is not None and total < MAX_BATCH),
                (self._arena_move, not busy and row is not None and destination is not None and row[2] != destination),
                (self._arena_undo_button, not busy and has_draft),
                (self._arena_stop_button, self._arena_run is not None and not self._arena_run.stop.is_set())):
            set_enabled(button, bool(enabled))

    def arena_at_camera(self):
        if self._arena_position.get() == '岛屿落点':
            return self._arena_map_point
        return self._arena_position.get() == POSITIONS[1][0]

    def select_arena_default(self, label):
        self._arena_bad_point = None
        self._arena_map_cursor = None
        self._arena_map_message.set('')
        self._arena_map_error.pack_forget()
        self._arena_position.set(label)

    def toggle_arena_map(self):
        if self._arena_map_area.winfo_manager():
            self._arena_map_area.pack_forget()
            if self._arena_bad_point is not None:
                self.arena_receipt(self._arena_map_message.get(), AMBER)
            return
        if not self.arena_current():
            return
        expected = self._arena_scope

        def finish(result):
            if isinstance(result, Exception):
                self.arena_receipt(str(result), AMBER)
            elif self._arena_scope == expected and expected[1] == result[0]:
                self._arena_geometry = result[1:]
                self._arena_map_area.pack(fill='x', pady=(0, 4), before=self._arena_map_before)
                self.paint_arena_map()
                self.arena_receipt('')

        self.arena_submit('ARENA_GEOMETRY', self.hooker.read_workshop_arena_map, finish)

    def select_arena_point(self, kind, x=None):
        if self._arena_request or not self._arena_geometry or not self.arena_current():
            return
        point = ArenaPoint(kind, x)
        expected = self._arena_scope

        def finish(result):
            if expected != self._arena_scope:
                return
            if isinstance(result, Exception):
                self._arena_bad_point = point
                self._arena_map_message.set(tr(str(result)))
                self._arena_map_error.pack(fill='x', padx=6, pady=(0, 3))
                self.paint_arena_map()
                self.arena_receipt('' if self._arena_map_area.winfo_manager() else str(result), AMBER)
            else:
                self._arena_map_point = point
                self.paint_arena_placements()
                self.arena_receipt(f'当前落点 · {placement_name(point)}', GOLD)

        if self.arena_submit('ARENA_POINT', lambda: self.hooker.check_workshop_arena_point(point, expected[1]), finish):
            self._arena_map_point = self._arena_bad_point = None
            self._arena_map_cursor = x
            self._arena_map_message.set('')
            self._arena_map_error.pack_forget()
            self._arena_position.set('岛屿落点')

    def pick_arena_map(self, event):
        if not self._arena_geometry:
            return
        width = self._arena_map.winfo_width()
        if width <= 28:
            return
        (low, high), _ = self._arena_geometry
        fraction = (min(width-14, max(14, event.x)) - 14) / (width-28)
        point = low + (high-low) * fraction
        self._arena_map.focus_set()
        self.select_arena_point('map', float(point))

    def navigate_arena_map(self, event):
        if not self._arena_geometry or self._arena_request:
            return 'break'
        (low, high), _ = self._arena_geometry
        step = (high-low)/80
        cursor = self._arena_map_cursor if self._arena_map_cursor is not None else (low+high)/2
        key = event.keysym
        if key in ('Return', 'space'):
            self.select_arena_point('map', cursor)
        else:
            goal = {'Home': low+step, 'End': high-step, 'Left': cursor-step, 'Right': cursor+step}[key]
            self._arena_map_cursor = min(high-step, max(low+step, goal))
            self.paint_arena_map()
        return 'break'

    def paint_arena_map(self):
        if not self._arena_map_area.winfo_manager() or not self._arena_geometry:
            return
        canvas = self._arena_map
        (low, high), anchors = self._arena_geometry
        width = canvas.winfo_width()
        if width <= 28:
            return
        canvas.delete('all')
        canvas.create_line(14, 24, width-14, 24, fill=MUTED)

        def pixel(x):
            return round(14 + (width-28) * (x-low)/(high-low))

        active = self.arena_at_camera()
        captions = {}
        for kind, button in self._arena_anchor_buttons.items():
            set_enabled(button, kind in anchors and not self._arena_request)
            if kind in anchors:
                captions[pixel(anchors[kind])] = ARENA_POINTS[kind]
        for x, name in captions.items():
            canvas.create_line(x, 21, x, 28, fill=MUTED)
            canvas.create_text(x, 37, text=tr(name), fill=MUTED, font=face(12))
        points = {}
        for key, count, point in self._arena_roster:
            if type(point) is not bool:
                x = point.x if point.kind == 'map' else anchors.get(point.kind)
                if x is not None:
                    spot = pixel(x)
                    buckets = points.setdefault(spot, {})
                    group = self._arena_by_key[key][1]
                    color = dict(FACTIONS).get(group, BLUE)
                    buckets[color] = buckets.get(color, 0) + count
        for x, buckets in points.items():
            width_needed = 27 * len(buckets)
            start = max(8, min(width-width_needed-4, x-width_needed//2))
            for i, (color, count) in enumerate(buckets.items()):
                offset = start + 27*i
                canvas.create_oval(offset, 6, offset+6, 12, fill=color, outline='')
                canvas.create_text(offset+15, 9, text=str(count), fill=color, font=face(12))
            canvas.create_line(x, 16, x, 23, fill=MUTED)
        if type(active) is ArenaPoint:
            x = active.x if active.kind == 'map' else anchors.get(active.kind)
            if x is not None:
                center = pixel(x)
                canvas.create_polygon(center, 29, center-5, 22, center+5, 22, fill=GOLD)
        bad = self._arena_bad_point
        if bad is not None:
            x = bad.x if bad.kind == 'map' else anchors.get(bad.kind)
            if x is not None:
                center = pixel(x)
                canvas.create_line(center-4, 19, center+4, 27, fill=RED, width=2)
                canvas.create_line(center+4, 19, center-4, 27, fill=RED, width=2)
        if canvas.focus_get() == canvas:
            cursor = self._arena_map_cursor if self._arena_map_cursor is not None else (low+high)/2
            center = pixel(cursor)
            canvas.create_oval(center-7, 17, center+7, 31, outline=BLUE, dash=(2, 2))

    def paint_arena_placements(self):
        buckets = group_spawns(self._arena_roster, self._arena_by_key)
        for i, (control, total, meter, legend) in enumerate(self._arena_placements):
            selected = (i == self.arena_at_camera())
            control.configure(bg=rgb_mix(PANEL, GOLD, .23) if selected else INSET, fg=GOLD if selected else INK)
            bucket = buckets[i]
            number = sum(bucket.values())
            total.set(f'{number} objects' if current_language() == 'en' else f'{number} 个')
            meter.show(*((bucket[name]/MAX_BATCH, color) for name,color in FACTIONS if bucket[name]))
            legend.set(' · '.join(f'{name} {bucket[name]}' for name, _ in FACTIONS if bucket[name]) or '尚未安排')
        self.arena_buttons()
        self.paint_arena_map()

    def paint_arena_roster(self, key=None):
        def rows():
            for unit, count, at_camera in self._arena_roster:
                row = self._arena_by_key[unit]
                yield (roster_key(unit, at_camera), arena_caption(row), f'{count} ×  {placement_name(at_camera)}',
                       *unit_art(row))

        count = sum(amount for _, amount, _ in self._arena_roster)
        if self._arena_run is None:
            self._arena_total.set(f'{len(self._arena_roster)} / {MAX_ROWS} 行  ·  {count} / {MAX_BATCH} 个')
        self._arena_list.set_rows(rows(), self._arena_list.selected() if key is None else key,
                                  empty='从单位库加入编组', compact=True)
        self.paint_arena_placements()

    def arena_selected(self):
        row = self._arena_by_key.get(self._arena_library.selected())
        count = self._arena_quantity.number()
        destination = self.arena_at_camera()
        if row is None or count is None:
            raise WorkshopUnavailable(f'请选择对象，数量填写 1–{MAX_BATCH}。')
        if destination is None:
            raise WorkshopUnavailable('请选择可用的落点。')
        return row[0], count, destination

    def arena_refresh(self):
        expected = generation(self.hooker)

        def finish(result):
            if expected != generation(self.hooker) or isinstance(result, Exception):
                self.invalidate_arena(str(result) if isinstance(result, Exception) else '岛屿已切换，请重新读取。')
                self._arena_auto_scope = expected
                return
            scope, rows = result
            if self._arena_scope != (expected, scope):
                self._arena_roster.clear()
                self._arena_drafts.clear()
                self._arena_geometry = self._arena_map_point = None
                self._arena_map_area.pack_forget()
                self.select_arena_default(POSITIONS[0][0])
            self._arena_scope = expected, scope
            self._arena_catalog = rows
            self._arena_by_key = {row[0]: row for row in rows}
            self._arena_roster = [row for row in self._arena_roster if row[0] in self._arena_by_key]
            self._arena_drafts = [(draft,key) for draft,key in self._arena_drafts
                                  if all(row[0] in self._arena_by_key for row in draft)]
            self.arena_filter()
            self.paint_arena_roster()
            self.arena_receipt(f'已读取 {len(rows)} 种生成对象。', GREEN)

        submitted = self.arena_submit('ARENA_CATALOG', self.hooker.execute_workshop_arena, finish)
        if submitted:
            self._arena_auto_scope = expected
        return submitted

    def arena_add(self):
        if self._arena_request or not self.arena_current():
            return
        try:
            key, count, at_camera = self.arena_selected()
            self.change_arena_roster(self._arena_roster, key, count, at_camera)
        except WorkshopUnavailable as error:
            self.arena_receipt(str(error), AMBER)

    def change_arena_roster(self, prior, key, count, at_camera):
        draft = list(prior)
        index = next((i for i, row in enumerate(draft) if row[0] == key and row[2] == at_camera), None)
        if index is None:
            draft.append((key, count, at_camera))
        else:
            draft[index] = key, draft[index][1]+count, at_camera
        validate_roster(draft)
        self.set_arena_draft(draft, roster_key(key,at_camera))

    def arena_remove(self):
        index = self.arena_roster_index()
        if index is not None and not self._arena_request and self.arena_current():
            draft = list(self._arena_roster)
            del draft[index]
            self.set_arena_draft(draft)

    def arena_adjust(self, step):
        index = self.arena_roster_index()
        if index is None or self._arena_request or not self.arena_current():
            return
        key, count, at_camera = self._arena_roster[index]
        draft = list(self._arena_roster)
        draft[index] = key, count+step, at_camera
        try:
            validate_roster(draft)
        except WorkshopUnavailable as error:
            self.arena_receipt(str(error), AMBER)
            return
        self.set_arena_draft(draft)

    def set_arena_draft(self, draft, selection=None):
        self._arena_drafts.append((tuple(self._arena_roster),self._arena_list.selected()))
        del self._arena_drafts[:-16]
        self._arena_roster = draft
        self.paint_arena_roster(selection)
        self.arena_receipt('编组已更新。', GREEN)

    def arena_undo(self):
        if self._arena_request or not self._arena_drafts or not self.arena_current():
            return
        draft, selection = self._arena_drafts.pop()
        self._arena_roster = list(draft)
        self.paint_arena_roster(selection)
        self.arena_receipt('已恢复上一步编组。', GREEN)

    def arena_move(self):
        index = self.arena_roster_index()
        if index is None or self._arena_request or not self.arena_current():
            return
        draft = list(self._arena_roster)
        key, count, was_at_camera = draft.pop(index)
        at_camera = self.arena_at_camera()
        if at_camera is not None and at_camera != was_at_camera:
            self.change_arena_roster(draft, key, count, at_camera)

    def arena_current(self):
        valid = self._arena_scope and self._arena_scope[0] == generation(self.hooker)
        if not valid:
            self.invalidate_arena('岛屿已切换，请重新读取。')
            return False
        return True

    def arena_spawn(self, grouped):
        if self._arena_request or not self.arena_current():
            return
        try:
            roster = tuple(self._arena_roster) if grouped else (self.arena_selected(),)
            total = validate_roster(roster)
        except WorkshopUnavailable as error:
            self.arena_receipt(str(error), AMBER)
            return
        scope = self._arena_scope[1]
        pid = self.hooker.pid
        run = SimpleNamespace(stop=Event(), total=total, confirmed=0, shown=-1)

        def confirmed(count):
            run.confirmed = count

        def finish(result):
            if isinstance(result, WorkshopUnavailable):
                result = False, str(result)
            self.finish_workshop_action(pid, '斗蛐蛐', 'ARENA_SPAWN', False, result)
            self._arena_progress.pack_forget()
            self.paint_arena_roster()
            self.arena_receipt(self.workshop_status_var.get(), GREEN if isinstance(result, tuple) and result[0] else AMBER)

        self.arena_submit('ARENA_SPAWN', lambda: self.hooker.execute_workshop_arena(roster, scope, run.stop, confirmed),
                          finish, run)

    def arena_cancel(self):
        if self._arena_run is not None:
            self._arena_run.stop.set()
            self.arena_receipt('正在停止剩余生成…', AMBER)
            self.arena_buttons()

    def arena_despawn(self):
        if self._arena_request or not self.arena_current():
            return
        key = self._arena_library.selected()
        count = self._arena_quantity.number()
        if key not in self._arena_by_key or count is None:
            return
        scope = self._arena_scope[1]
        pid = self.hooker.pid

        def finish(result):
            if isinstance(result, WorkshopUnavailable):
                result = False, str(result)
            self.finish_workshop_action(pid, '斗蛐蛐', 'ARENA_REMOVE', False, result)
            self.arena_receipt(self.workshop_status_var.get(), GREEN if isinstance(result, tuple) and result[0] else AMBER)

        self.arena_submit('ARENA_REMOVE', lambda: self.hooker.remove_workshop_arena_instances(key, count, scope), finish)

    def invalidate_arena(self, message='岛屿已切换，请重新读取。'):
        if self._arena_run is not None:
            self._arena_run.stop.set()
        self._arena_auto_scope = None
        self._arena_scope = None
        self._arena_catalog = ()
        self._arena_by_key = {}
        self._arena_geometry = None
        self._arena_map_point = None
        self._arena_map_area.pack_forget()
        self._arena_roster.clear()
        self._arena_drafts.clear()
        self.select_arena_default(POSITIONS[0][0])
        self.arena_filter()
        self.paint_arena_roster()
        self.arena_receipt(message, AMBER)

    def update_arena_catalogue(self, ready):
        current = generation(self.hooker)
        if self._arena_scope and (not ready or self._arena_scope[0] != current):
            self.invalidate_arena()
        if not self.devtool_sections['arena'].winfo_viewable():
            return
        self.paint_arena_progress()
        if (ready and not self._arena_scope and self._arena_auto_scope != current
                and active_catalogue(self, 'arena') and not operation_busy(self)):
            self.arena_refresh()

    def paint_arena_progress(self):
        run = self._arena_run
        if run is None or run.confirmed == run.shown or run.stop.is_set():
            return
        run.shown = run.confirmed
        self._arena_progress.show((run.shown/run.total, GOLD))
        if not self._arena_progress.winfo_manager():
            self._arena_progress.pack(fill='x', pady=(0, 3), before=self._arena_feedback)
        self._arena_total.set(f'已确认 {run.shown} / {run.total} 个')
        self.arena_receipt(f'正在生成 · 已确认 {run.shown} / {run.total} 个', GOLD)

    def arena_submit(self, code, operation, callback, run=None):
        if not memory_allowed(self) or not self._workshop_ack.get('workshop_ack'):
            return False
        if not self._workshop_ack.get('workshop_risk_ack'):
            self.arena_receipt('请先确认生成单位与存档提醒。', AMBER)
            return False
        if self._arena_request or operation_busy(self):
            self.arena_receipt('上一项操作仍在结算，请稍等。', AMBER)
            return False
        if not self.hooker.pid:
            self.arena_receipt('进入岛屿后可读取生成清单。')
            return False
        job = bind_scene_task(self.hooker, operation)
        self._arena_request = self._play_pending = code
        self._workshop_pending.add(code)
        self._arena_run = run
        message = '正在移除所选单位…' if code == 'ARENA_REMOVE' else (
            '正在读取生成清单…' if run is None else '等待游戏确认…')
        self.arena_receipt(message, GOLD)
        self.arena_buttons()

        def finish(result):
            self._arena_request = self._play_pending = self._arena_run = None
            self._workshop_pending.discard(code)
            callback(result)
            self.arena_buttons()

        try:
            future = self._workshop_executor.submit(job)
        except RuntimeError as error:
            finish(error)
            return False
        self._workshop_jobs.append((future, finish))
        if run is not None:
            self.paint_arena_progress()
        return True
