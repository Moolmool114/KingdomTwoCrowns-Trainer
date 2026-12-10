"""Find, inspect and edit buildings in the current island snapshot."""
import math
import logging
import tkinter as tk

from crownwatch_ui.detail_widgets import Flow, show_art, watch
from crownwatch_ui.dialogs import assets
from crownwatch_ui.layout import AMBER, GOLD, GREEN, INK, INSET, LINE, MUTED, RED, bind_wrap, face, text
from crownwatch_ui.workshop_widgets import (Catalogue, Meter, Quantity, catalogue_header, compact_action,
                                            active_catalogue, editor_columns, generation, operation_busy,
                                            set_caption, set_enabled, tabs)
from map_search import normalize, terms
from standalone_runtime import memory_allowed
from ui_language import tr
from workshop_runtime import WorkshopUnavailable, bind_scene_task


LEVEL_ACTIONS = ('upgrade', 'downgrade', 'demolish')
CONFIRM_ACTIONS = frozenset((*LEVEL_ACTIONS, 'finish', 'cancel_construction'))
ACTIONS = {
    'upgrade': ('升一级', 'altar'), 'downgrade': ('降一级', 'down'), 'demolish': ('拆除', 'hammer'),
    'health': ('应用耐久', ''), 'restore': ('修复至满耐久', 'shield'), 'invulnerable': ('开启单体免伤', 'lock'),
    'progress': ('追加施工量', ''), 'finish': ('立即完工', 'hammer'),
    'cancel_construction': ('撤销施工', 'cycle'),
}
BUILDING_ICONS = {'Wall': 'wall', 'Tower': 'tower', 'Castle': 'castle', 'Farmhouse': 'farm',
                  'Lighthouse': 'dock', 'Boat': 'boat', 'Wharf': 'dock', 'Portal': 'gate',
                  'Cabin': 'hermit', 'Baker': 'bread', 'Ballista': 'workshop', 'FireTower': 'drop',
                  'TowerKnight': 'guard', 'Statue': 'statue', 'BeggarCamp': 'camp', 'PayableShop': 'forge'}
CONVERTED_TOWERS = frozenset(('Baker', 'Ballista', 'FireTower', 'TowerKnight'))


def in_construction(row):
    return row.work is not None and row.work[0] < row.work[1]


def building_matches(query, row):
    if not query:
        return True
    query = query.strip().casefold()
    coordinate = query.removeprefix('x').strip().lstrip(':：').strip()
    if coordinate and coordinate[0] in '+-0123456789' and all(ch in '+-.0123456789' for ch in coordinate):
        return coordinate in f'{row.x:+.1f}'
    needle = normalize(query)
    direct, phonetic = terms(row.label, row.prefab)
    return bool(needle) and (any(needle in label for label in direct)
                             or (needle.isascii() and len(needle) > 1
                                 and any(label.startswith(needle) for label in phonetic)))


def successor(target, rows, action):
    for row in rows:
        if row.identity == target.identity:
            return str(row.go)
    matching = []
    for row in rows:
        if abs(row.x-target.x) >= .05:
            continue
        if action == 'upgrade' and row.prefab.removesuffix('(Clone)') == target.next_name:
            matching.append(row)
        if action in ('downgrade','cancel_construction') and (row.kind == target.kind and target.level is not None
                and row.level == target.level-1 or target.kind in CONVERTED_TOWERS and row.kind == 'Tower'):
            matching.append(row)
    return str(matching[0].go) if len(matching) == 1 else ''


class BuildingLocations(tk.Canvas):
    def __init__(self, parent, select):
        super().__init__(parent, bg=INSET, width=200, height=45, bd=0, highlightthickness=0)
        self._rows = ()
        self._visible = frozenset()
        self._active = ''
        self._select = select
        self._points = ()
        self.bind('<Configure>', self.paint)
        self.bind('<Button-1>', self.pick)
        self.request_text_layout = self.paint

    def show(self, rows, visible, selected):
        values = tuple(rows)
        shown = frozenset(visible)
        if (values, shown, selected) != (self._rows, self._visible, self._active):
            self._rows, self._visible, self._active = values, shown, selected
            self.paint()

    def paint(self, _event=None):
        self.delete('all')
        self._points = ()
        if not self._rows or self.winfo_width() < 80:
            self.configure(cursor='arrow')
            return
        left, right = 14, self.winfo_width()-14
        low, high = min(row.x for row in self._rows), max(row.x for row in self._rows)
        span = max(high-low, 1.)
        self.create_line(left, 17, right, 17, fill=LINE, width=2)
        self.create_text(left, 33, anchor='w', text=tr('左侧'), fill=MUTED, font=face(12))
        self.create_text(right, 33, anchor='e', text=tr('右侧'), fill=MUTED, font=face(12))
        points = tuple((round(left+(right-left)*(row.x-low)/span) if high != low else (left+right)//2, str(row.go))
                       for row in self._rows)
        visible = {x//6*6+3 for x, key in points if key in self._visible}
        self._points = tuple((x, key) for x, key in points if key in self._visible)
        for x in {x//6*6+3 for x, _ in points}:
            self.create_line(x, 14, x, 20, fill=MUTED if x in visible else LINE, width=2)
        active = next((x for x, key in points if key == self._active), None)
        if active is not None:
            self.create_polygon(active, 21, active-6, 11, active+6, 11, fill=GOLD, outline='')
        self.configure(cursor='hand2' if self._points else 'arrow')

    def pick(self, event):
        if self._points:
            location, key = min(self._points, key=lambda pair: abs(event.x-pair[0]))
            if abs(event.x-location) <= 10:
                self._select(key)


class WorkshopBuildingEditorUI:
    def build_building_editor(self, parent):
        panel = tk.Frame(parent, bg=parent.cget('bg'))
        panel.pack(fill='x', padx=9, pady=(7, 4))
        self.devtool_sections['buildings'] = panel
        art, _ = assets(panel)
        self._building_snapshot = None
        self._building_rows = {}
        self._building_busy = False
        self._building_auto_scope = None
        self._building_confirmation = None
        self._building_render_key = None
        self._building_receipt_target = None
        self._building_actions = {}
        self._building_query = tk.StringVar(panel)
        self._building_filter = tk.StringVar(panel, 'all')
        self._building_title = tk.StringVar(panel)
        self._building_description = tk.StringVar(panel)
        self._building_state = tk.StringVar(panel)
        self._building_count = tk.StringVar(panel)
        self._building_receipt = tk.StringVar(panel, '进入岛屿后可读取本岛建筑。')
        self._building_hp = tk.StringVar(panel)
        self._building_points = tk.StringVar(panel, '1')
        library, details = editor_columns(panel)
        search, self._building_refresh = catalogue_header(library, '搜索建筑或 X 坐标', self._building_query,
                                                           '读取本岛', self.refresh_building_editor)
        tabs(library, self._building_filter, (('all', '全部'), ('edit', '可编辑'), ('work', '施工中')))
        map_caption = tk.Frame(library, bg=INSET)
        map_caption.pack(fill='x', padx=10, pady=(3, 0))
        self._building_map = BuildingLocations(library, self.choose_building)
        text(map_caption, '建筑位置', size=12, fg=MUTED).pack(side='left')
        text(map_caption, '', textvariable=self._building_count, size=12, fg=MUTED).pack(side='right')
        self._building_map.pack(fill='x', padx=7, pady=(0, 3))
        self._building_list = Catalogue(library, self.show_building_summary, rows=4, detail_width=74)
        self._building_list.pack(fill='x', padx=9, pady=(0, 9))
        self._building_list.enable_search_keys(search)

        header = tk.Frame(details, bg=details.cget('bg'))
        header.pack(fill='x', pady=(1, 6))
        self._building_icon = tk.Label(header, bg=header.cget('bg'), borderwidth=0)
        self._building_icon.pack(side='left', anchor='n', padx=(1, 9), pady=4)
        self._building_icon_art = art
        copy = tk.Frame(header, bg=header.cget('bg'))
        copy.pack(side='left', fill='x', expand=True)
        name = text(copy, '', textvariable=self._building_title, fg=INK, size=19, bold=True, justify='left')
        name.pack(fill='x')
        bind_wrap(name, copy, 0)
        text(copy, '', textvariable=self._building_description, fg=MUTED, size=13).pack(fill='x', pady=(2, 0))
        self._building_badge = text(header, '', textvariable=self._building_state, size=12, padx=6, pady=4)
        self._building_badge.pack(side='right', anchor='n', padx=(6, 0))

        self._building_tuning_host = tk.Frame(details, bg=details.cget('bg'))
        details = self._building_standard = tk.Frame(details,bg=details.cget('bg'))
        details.pack(fill='x')

        indicators = tk.Frame(details, bg=details.cget('bg'))
        indicators.pack(fill='x', pady=(1, 5))
        indicators.columnconfigure((0, 1), weight=1, uniform='building_metrics')
        self._building_metrics = {}
        for i, (role, label) in enumerate((('health', '耐久'), ('work', '施工进度'))):
            box = tk.Frame(indicators, bg=details.cget('bg'))
            box.grid(row=0, column=i, sticky='ew', padx=(0, 8) if i == 0 else (8, 0))
            title = text(box, label, fg=MUTED, size=12)
            title.pack(side='top', anchor='w')
            reading = tk.StringVar(box, '—')
            text(box, '', textvariable=reading, size=17, bold=True).pack(side='top', anchor='w', pady=(1, 3))
            meter = Meter(box)
            meter.pack(fill='x', side='top', pady=(0, 3))
            self._building_metrics[role] = reading, meter
            if role == 'health':
                self._building_health_caption = title

        self._building_controls = {}
        actions = tk.Frame(details, bg=details.cget('bg'))
        self._building_action_area = actions
        actions.pack(fill='x')
        actions.columnconfigure(0, weight=1)
        action_groups = (('health', ('health', 'restore', 'invulnerable')),
                         ('work', ('progress', 'finish', 'cancel_construction')), ('level', LEVEL_ACTIONS))
        for index, (role, keys) in enumerate(action_groups):
            strip = Flow(actions, gap=4, refresh_on_text_change=True)
            strip.grid(row=index, column=0, sticky='ew', pady=(1, 3))
            strip.grid_remove()
            stepper = None
            if role != 'level':
                value = self._building_hp if role == 'health' else self._building_points
                stepper = Quantity(strip, value, 1_000_000, width=6)
            slots = {}
            for key in keys:
                label, glyph = ACTIONS[key]
                holder = tk.Frame(strip, bg=strip.cget('bg'))
                button = compact_action(holder, label, lambda code=key: self.apply_building_editor(code),
                                        accent=RED if key == 'demolish' else GOLD if key in ('upgrade','health','finish') else None,
                                        glyph=glyph)
                button.pack(fill='both', expand=True)
                self._building_actions[key] = button
                slots[key] = holder
            self._building_controls[role] = strip, stepper, slots

        self._building_tuning = compact_action(details, '造价与工匠',
            lambda: self.open_management('build', self.selected_building()), accent=GOLD, glyph='hammer')
        self._building_tuning.pack(anchor='w', pady=(3, 5))
        self._building_prompt = tk.Frame(details, bg=INSET)
        panel.bind('<Unmap>', lambda event: self.clear_building_prompt() if event.widget == panel else None, add='+')
        self._building_confirm_text = tk.StringVar(self._building_prompt)
        confirm = text(self._building_prompt, '', textvariable=self._building_confirm_text, fg=INK,
                       size=13, justify='left')
        confirm.pack(fill='x', padx=8, pady=(5, 3))
        bind_wrap(confirm, self._building_prompt, 16)
        choices = tk.Frame(self._building_prompt, bg=INSET)
        choices.pack(fill='x', padx=7, pady=(0, 5))
        compact_action(choices, '取消', self.clear_building_prompt).pack(side='left', padx=(0, 5))
        compact_action(choices, '确认操作', self.confirm_building_edit, accent=GOLD).pack(side='left')
        self._building_feedback = text(details, '', textvariable=self._building_receipt, fg=MUTED, size=13, justify='left')
        self._building_feedback.pack(fill='x', pady=(6, 0))
        bind_wrap(self._building_feedback, details, 0)
        watch(self._building_query, panel, self.filter_building_editor)
        watch(self._building_filter, panel, self.filter_building_editor)
        watch(self._building_hp, details, lambda *_: self.paint_building_actions())
        watch(self._building_points, details, lambda *_: self.paint_building_actions())
        self._building_list.on_relayout = self.filter_building_editor
        self.filter_building_editor()

    def show_building_tuning(self):
        self._building_standard.pack_forget()
        self._building_tuning_host.pack(fill='x')

    def close_building_tuning(self):
        self._building_tuning_host.pack_forget()
        self._building_standard.pack(fill='x')

    def building_editor(self):
        from building_editor import BuildingEditor
        service = getattr(self.hooker, '_building_editor', None)
        if service is None:
            service = self.hooker._building_editor = BuildingEditor(self.hooker, self.downgrade_service())
        return service

    def building_status(self, message, color=MUTED, *, target=None):
        self._building_receipt_target = target
        self._building_receipt.set(message)
        self._building_feedback.configure(fg=color)

    def filter_building_editor(self, *_, selected=None, first=True):
        query = self._building_query.get().strip()
        kind = self._building_filter.get()
        buildings = self._building_snapshot[1] if self._building_snapshot else ()
        rows = {str(row.go): row for row in buildings
                if (kind == 'all' or kind == 'edit' and row.actions or kind == 'work' and in_construction(row))
                and building_matches(query, row)}
        self._building_rows = rows
        key = self._building_list.selected() if selected is None else selected
        self._building_count.set(f'{len(rows)} / {len(buildings)} 座' if self._building_snapshot else '')
        self._building_list.set_rows(((key, tr(row.label), f'{row.x:+.1f}', BUILDING_ICONS.get(row.kind, 'castle'),
                                        GOLD if row.actions else MUTED) for key,row in rows.items()),
                                     key, empty='无匹配建筑' if self._building_snapshot else '本岛建筑尚未读取',
                                     first=first, compact=bool(query or kind != 'all' or not buildings))
        self.show_building_summary()

    def choose_building(self, key):
        self._building_list.select(key)
        self.show_building_summary()

    def selected_building(self):
        return self._building_rows.get(self._building_list.selected())

    def clear_building_prompt(self):
        self._building_confirmation = None
        if self._building_prompt.winfo_manager():
            self._building_prompt.pack_forget()
            self._building_action_area.pack(fill='x', before=self._building_feedback)

    def show_building_summary(self):
        row = self.selected_building()
        key = row.identity if row is not None else None
        buildings = self._building_snapshot[1] if self._building_snapshot else ()
        self._building_map.show(buildings, self._building_rows, self._building_list.selected())
        if self._building_render_key != key:
            tuning = getattr(self,'_island_panels',{}).get('build')
            if tuning and tuning.window.winfo_exists():
                tuning.set_target(row)
            self.clear_building_prompt()
            if self._building_receipt_target is not None and self._building_receipt_target != key:
                self.building_status('')
            self._building_render_key = key
            self._building_hp.set(str(row.hp) if row is not None and row.hp is not None else '')
            remaining = math.ceil(row.work[1]-row.work[0]) if row is not None and in_construction(row) else 1
            self._building_points.set(str(min(10, remaining)))
        self._building_title.set(row.label if row is not None else '请选择建筑')
        self._building_description.set(' · '.join(filter(None, (
            f'{row.level} 级' if row.level is not None else '', f'X {row.x:+.1f}',
            '单体免伤' if row.invulnerable is True else '',
        ))) if row is not None else '从列表或位置图选择一个对象。')
        state = ('施工中' if in_construction(row) else '可编辑') if row and row.actions else '只读' if row else ''
        self._building_state.set(state)
        self._building_badge.configure(fg=AMBER if state == '施工中' else GREEN if state == '可编辑' else MUTED)
        glyph = BUILDING_ICONS.get(row.kind, 'castle') if row else 'castle'
        show_art(self._building_icon, self._building_icon_art.icon(glyph, 35, GOLD if row else MUTED))
        hp = (row.hp, row.nominal_hp) if row and row.hp is not None else None
        set_caption(self._building_health_caption, '耐久 · 基础上限' if hp and row.kind == 'Wall' else '耐久')
        self.paint_building_meter('health', hp, RED if hp and hp[0]/hp[1] < .34 else GOLD)
        self.paint_building_meter('work', row.work if row else None, AMBER if row and in_construction(row) else GREEN)
        self.paint_building_actions()

    def paint_building_meter(self, key, pair, color):
        value, meter = self._building_metrics[key]
        value.set(f'{pair[0]:g} / {pair[1]:g}' if pair else '—')
        if pair:
            meter.show((pair[0]/pair[1], color))
        else:
            meter.show()

    def paint_building_actions(self):
        row = self.selected_building()
        available = set(row.actions) if row else set()
        busy = self._building_busy
        set_enabled(self._building_refresh, not busy)
        if hasattr(self, '_building_tuning'):
            set_enabled(self._building_tuning, not busy and row is not None)
        set_caption(self._building_refresh, '刷新本岛' if self._building_snapshot else '读取本岛')
        set_caption(self._building_actions['invulnerable'], '取消单体免伤' if row and row.invulnerable else '开启单体免伤')
        set_caption(self._building_actions['downgrade'], '还原普通箭塔' if row and row.kind in CONVERTED_TOWERS else '降一级')
        for role, (strip, stepper, slots) in self._building_controls.items():
            items = []
            if stepper:
                number_key = 'progress' if role == 'work' else 'health'
                show_number = number_key in available
                if show_number:
                    if role == 'work':
                        stepper.maximum = math.ceil(row.work[1]-row.work[0])
                    else:
                        stepper.maximum = row.nominal_hp if row.kind != 'Wall' else 1_000_000
                stepper.enable(not busy and show_number)
                if show_number:
                    items.append(stepper)
            for code, holder in slots.items():
                enabled = not busy and code in available
                if enabled and code in ('health','progress'):
                    enabled = stepper.number() is not None
                set_enabled(self._building_actions[code], enabled)
                if code in available:
                    items.append(holder)
            if strip.controls != items:
                for child in strip.controls:
                    if child not in items:
                        child.place_forget()
                        strip._placements.pop(child, None)
                strip.controls = items
                strip.last_layout = None
                strip.layout()
            if items and not strip.winfo_manager():
                strip.grid()
            elif not items:
                strip.grid_remove()

    def refresh_building_editor(self):
        expected = generation(self.hooker)

        def finish(result):
            self.clear_building_prompt()
            if expected != generation(self.hooker) or isinstance(result, Exception):
                self._building_snapshot = None
                self.building_status(str(result) if isinstance(result, Exception) else '岛屿已切换，请重新读取。', AMBER)
            else:
                self._building_snapshot = result
                self._building_render_key = None
                self.building_status(f'已读取 {len(result[1])} 座建筑与建设点。', GREEN)
            self.filter_building_editor()

        submitted = self.queue_building_editor('BUILDING_EDITOR_READ', self.read_building_snapshot, finish)
        if submitted:
            self._building_auto_scope = expected
        return submitted

    def read_building_snapshot(self):
        return self.building_editor().snapshot()

    def apply_building_editor(self, key):
        target = self.selected_building()
        if not target or key not in target.actions or self._building_busy:
            return
        stamp = self._building_snapshot[0]
        if stamp[:4] != generation(self.hooker):
            self.invalidate_building_editor()
            return
        argument = None
        if key in ('health', 'progress'):
            controls = self._building_controls['health' if key == 'health' else 'work']
            argument = controls[1].number()
            if argument is None:
                self.building_status('请输入有效的正整数。', AMBER)
                return
        elif key == 'invulnerable':
            argument = not target.invulnerable
        completes_work = key == 'progress' and argument >= math.ceil(target.work[1]-target.work[0])
        if key in CONFIRM_ACTIONS or completes_work:
            self._building_confirmation = target, stamp, key, argument
            label = ACTIONS[key][0] if key != 'downgrade' or target.kind not in CONVERTED_TOWERS else '还原普通箭塔'
            if completes_work:
                label = ACTIONS['finish'][0]
            if key == 'cancel_construction':
                self._building_confirm_text.set(f'撤回「{target.label}」到 Lv.{target.level-1}。原付款未记录，仅撤单。')
            else:
                self._building_confirm_text.set(f'对「{target.label}」执行「{label}」？该变化可能写入存档。')
            self._building_action_area.pack_forget()
            self._building_prompt.pack(fill='x', pady=(3, 0), before=self._building_feedback)
            return
        self.submit_building_edit(target, stamp, key, argument)

    def confirm_building_edit(self):
        request = self._building_confirmation
        self.clear_building_prompt()
        if request and self.selected_building() == request[0] and self._building_snapshot[0] == request[1]:
            self.submit_building_edit(*request)

    def submit_building_edit(self, target, stamp, key, argument):
        if stamp[:4] != generation(self.hooker):
            self.invalidate_building_editor()
            return
        self.clear_building_prompt()
        pid = self.hooker.pid

        def operation():
            service = self.building_editor()
            try:
                result = service.apply(target, stamp, key, argument)
            except WorkshopUnavailable as error:
                result = False, str(error)
            snapshot = None
            if generation(self.hooker) == stamp[:4]:
                try:
                    readback = service.snapshot()
                    if readback[0] == stamp:
                        snapshot = readback
                except WorkshopUnavailable:
                    pass
                except Exception:
                    logging.getLogger('KingdomTrainer').exception('[BUILDING_EDITOR_READBACK_FAILED]')
            return result, snapshot

        def finish(outcome):
            result, snapshot = (outcome, None) if isinstance(outcome, Exception) else outcome
            if isinstance(result, WorkshopUnavailable):
                result = False, str(result)
            self.finish_workshop_action(pid, '建筑编辑', 'BUILDING_EDITOR_APPLY', False, result)
            current = self.selected_building()
            self._building_snapshot = snapshot if generation(self.hooker) == stamp[:4] else None
            self._building_render_key = None
            selected = ''
            if self._building_snapshot:
                rows = self._building_snapshot[1]
                if current is not None and current.identity != target.identity:
                    selected = successor(current, rows, '')
                else:
                    selected = successor(target, rows, key)
            self.filter_building_editor(selected=selected, first=False)
            ok = isinstance(result, tuple) and result[0]
            receipt = self.workshop_status_var.get()
            if ok and not self._building_snapshot:
                receipt += ' 当前建筑列表需重新读取。'
            if current is None or current.identity == target.identity or not self._building_snapshot:
                row = self.selected_building()
                self.building_status(receipt, GREEN if ok else AMBER, target=row.identity if row else None)
            else:
                self.building_status('')
            self._hud_last_signature = None

        self.queue_building_editor('BUILDING_EDITOR_APPLY', operation, finish, writing=True)

    def invalidate_building_editor(self):
        self._building_snapshot = None
        self._building_auto_scope = None
        self.clear_building_prompt()
        self.filter_building_editor(first=False)
        self.building_status('岛屿已切换，请重新读取。', AMBER)

    def update_building_catalogue(self, ready):
        current = generation(self.hooker)
        if self._building_snapshot and (not ready or self._building_snapshot[0][:4] != current):
            self.invalidate_building_editor()
        if (ready and self._building_auto_scope != current and not self._building_snapshot
                and active_catalogue(self, 'buildings') and not operation_busy(self)):
            self.refresh_building_editor()

    def queue_building_editor(self, code, operation, callback, *, writing=False):
        if self._building_busy or not memory_allowed(self) or not self._workshop_ack.get('workshop_ack'):
            return False
        if writing and not self._workshop_ack.get('workshop_risk_ack'):
            self.building_status('请先确认建筑编辑的存档提醒。', AMBER)
            return False
        if operation_busy(self):
            self.building_status('上一项操作正在结算，请稍候。', AMBER)
            return False
        if not self.hooker.pid:
            self.building_status('进入岛屿后可读取本岛建筑。')
            return False

        def run():
            with self.hooker._workshop_lock:
                return operation()

        try:
            future = self._workshop_executor.submit(bind_scene_task(self.hooker, run))
        except RuntimeError as error:
            self.building_status(str(error), AMBER)
            return False
        self._building_busy = True
        self._workshop_pending.add(code)
        self.building_status('正在等待读回…' if writing else '正在读取本岛建筑…', GOLD)
        self.paint_building_actions()

        def done(result):
            self._building_busy = False
            self._workshop_pending.discard(code)
            callback(result)

        self._workshop_jobs.append((future, done))
        return True
