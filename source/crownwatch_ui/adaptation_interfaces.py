"""The searchable interface inventory on the Game Compatibility landing page."""
import tkinter as tk
from tkinter import font as tkfont, ttk

from game_entry_evidence import game_files
from game_fingerprint import installation_key
from game_interface_status import (BASE, HUD, ISSUES, READY, STATUS, WAITING, complete_files,
                                   hud_states, interface_rows, same_inspection)
from ui_language import tr
from .detail_widgets import Flow, watch
from .dialogs import theme
from .help_content import search_key
from .layout import BLUE, GOLD, GREEN, INK, INSET, LINE, MUTED, PANEL, RED, bind_wrap, face, rgb_mix
from .modal_shell import Panel, action, choice, field, text


FILTERS = ('全部接口', 'HUD', '有问题', '建议用 AI', '可用 AI', '待核对')
METHODS = {'repair': 'AI 修复', 'research': 'AI 查找', 'diagnose': 'AI 诊断', 'rules': '需要新版规则'}
AI_ACTIONS = ('repair', 'research', 'diagnose')
SEARCH_DEPTHS = ('深度查找', '快速查找')
SHORT_STATUS = {'invalid': '缺少数据', 'conflict': '冲突或歧义', 'moved': '位置变动',
                'located': '已找到，待校验',
                'sampled': '已读到数据', 'no_sample': '待实机读数', 'scheduled': '已校验，待重连'}
PREVIOUS = '检查前的规则'


class InterfaceList:
    def __init__(self, tool, parent):
        self.tool = tool
        self.record = None
        self.origin = 'interfaces'
        self.rows = None
        self.refresh_key = None
        self.ai_recommended = 0
        self.visible = {}
        self.poll_id = None
        self.saved = None
        self.selection = None
        self.display_record = None

        panel = Panel(parent, '接口列表', BLUE, 'bars')
        panel.pack(fill='x')
        summary = panel.content
        self.summary = text(summary, '', size=14, fg=INK, bold=True, justify='left')
        self.summary.pack(fill='x')
        bind_wrap(self.summary, summary, 4)
        self.totals = text(summary, '', size=12, fg=MUTED, justify='left')
        self.totals.pack(fill='x', pady=(3, 0))
        bind_wrap(self.totals, summary, 4)
        self.context = text(summary, '', size=12, fg=MUTED, justify='left')
        self.context.pack(fill='x', pady=(3, 0))
        bind_wrap(self.context, summary, 4)
        toolbar = Flow(summary, gap=6, refresh_on_text_change=True)
        toolbar.pack(fill='x', pady=(8, 0))
        self.check = tool.add_job_button(toolbar, '检查接口', lambda: tool.run_check('interfaces'), accent=BLUE, symbol='search')
        self.batch = tool.add_job_button(toolbar, '排查所有缺项', tool.start_batch_ai, accent=GOLD, primary=True)
        self.repair = action(toolbar, '只查所选功能', self.start_selected, accent=BLUE)
        self.api = action(toolbar, 'API 设置', tool.open_settings, accent=BLUE)
        self.home = action(toolbar, '最近一次记录', self.home_view, accent=BLUE)
        self.depth = tk.StringVar(tool.top, value=SEARCH_DEPTHS[0])
        self.depth_button = choice(toolbar, self.depth, SEARCH_DEPTHS, self.depth_changed, width=12, accent=BLUE)
        for item in (self.check, self.batch, self.repair, self.depth_button, self.api, self.home):
            toolbar.add(item)
        self.cancel = action(summary, '停止查找', tool.stop_repair, accent=RED)

        area = tk.Frame(summary, bg=summary.cget('bg'))
        area.pack(fill='x', pady=(10, 0))
        tool.message(summary, 'interfaces', before=area)
        self.count = panel.caption
        search = tk.Frame(area, bg=area.cget('bg'))
        search.pack(fill='x', pady=(0, 7))
        self.query = tk.StringVar(tool.top)
        search_box = tk.Frame(search, bg=search.cget('bg'))
        search_box.pack(side='left', fill='x', expand=True)
        self.search_field = field(search_box, '按功能或接口名称搜索', self.query, accent=BLUE)
        self.search_field.pack_configure(ipady=6)
        self.search_field.bind('<Escape>', self.escape)
        self.search_field.bind('<Down>', self.focus_results)
        filters = tk.Frame(search, bg=search.cget('bg'))
        filters.pack(side='right', anchor='s', padx=(6, 0))
        self.filter_value = tk.StringVar(tool.top, value=FILTERS[0])
        choice(filters, self.filter_value, FILTERS, self.filter, width=11, accent=BLUE).pack(side='left')
        self.clear_button = action(filters, '清除搜索', self.clear, accent=BLUE)
        self.clear_button.pack(side='left', padx=(5, 0))
        self.source = tk.StringVar(tool.top, value='这次检查')
        self.source_row = tk.Frame(area, bg=area.cget('bg'))
        choice(self.source_row, self.source, ('这次检查', PREVIOUS), self.refresh, width=17, accent=BLUE).pack(anchor='w')

        self.grid = tk.Frame(area, bg=INSET)
        self.grid.pack(fill='x')
        self.grid.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(self.grid, columns=('interface', 'state', 'action'), show='headings', height=6,
                                 selectmode='browse', style='Crownwatch.Interfaces.Treeview')
        self.tree.column('interface', width=280, minwidth=110)
        self.translate_headings()
        scroll = ttk.Scrollbar(self.grid, orient='vertical', command=self.tree.yview, style='Crownwatch.Vertical.TScrollbar')
        theme(tool.top, targets=(scroll,))
        self.hscroll = ttk.Scrollbar(self.grid, orient='horizontal', command=self.tree.xview)
        scroll.grid(row=0, column=1, sticky='ns')
        self.tree.grid(row=0, column=0, sticky='nsew')
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=self.scroll_width)
        self.tree.bind('<<TreeviewSelect>>', self.detail)
        self.tree.bind('<MouseWheel>', self.scroll)
        self.tree.bind('<Return>', self.start_selected)
        self.tree.bind('<ButtonRelease-1>', self.click_row)

        self.entry_name = text(area, '', fg=INK, size=14, bold=True, justify='left')
        self.entry_name.pack(fill='x', pady=(7, 2))
        bind_wrap(self.entry_name, area, 4)
        self.detail_text = text(area, '', fg=MUTED, size=12, justify='left')
        self.detail_text.pack(fill='x')
        bind_wrap(self.detail_text, area, 4)
        self.official_action = action(area, '官方规则', tool.open_official_rules, accent=BLUE)
        self.rule_action = action(area, '使用这套规则', self.choose, accent=BLUE)
        tool.top._software_refresh_typography = self.style
        self.style()
        watch(self.query, self.search_field, lambda *_: self.filter())

    @property
    def deep(self):
        return self.depth.get() == SEARCH_DEPTHS[0]

    def depth_changed(self):
        self.refresh(force=True)

    def style(self, scale=None):
        if scale is None:
            scale = getattr(self.tool.top._root(), '_software_text_scale_factor', 1.)
        self.appearance = getattr(getattr(self.tool.top._root(), '_crownwatch_ui', None), 'appearance', None)
        colours = self.appearance.colour if self.appearance else lambda value, _: value
        style = ttk.Style(self.tool.top)
        name = 'Crownwatch.Interfaces.Treeview'
        style.configure(name, background=colours(INSET, 'surface'), fieldbackground=colours(INSET, 'surface'),
                        foreground=colours(INK, 'ink'), font=face(round(13 * scale)),
                        rowheight=round(28 * scale), borderwidth=0)
        style.configure(name + '.Heading', background=colours(PANEL, 'surface'), foreground=colours(BLUE, 'ink'),
                        font=face(round(12 * scale), True), relief='flat')
        style.map(name, background=[('selected', colours(rgb_mix(PANEL, BLUE, .28), 'surface'))],
                  foreground=[('selected', colours(INK, 'ink'))])
        for tag, color in (('ok', GREEN), ('issue', RED), ('wait', MUTED)):
            self.tree.tag_configure(tag, foreground=colours(color, 'ink'))
        font = tkfont.Font(root=self.tool.top, font=face(round(13 * scale)))
        for column, captions in (('state', (SHORT_STATUS.get(key, label) for key, label in STATUS.items())),
                                 ('action', METHODS.values())):
            width = max(font.measure(tr(label)) for label in captions) + 15
            self.tree.column(column, width=width, minwidth=width, stretch=False)

    def translate_headings(self):
        for column, label in (('interface', '接口'), ('state', '状态'), ('action', '处理方式')):
            self.tree.heading(column, text=tr(label), anchor='w')

    def scroll(self, event):
        self.tree.yview_scroll(-1 if event.delta > 0 else 1, 'units')
        return 'break'

    def scroll_width(self, left, right):
        self.hscroll.set(left, right)
        overflow = float(right) - float(left) < .999
        if overflow and not self.hscroll.winfo_manager():
            self.hscroll.grid(row=1, column=0, sticky='ew')
        elif not overflow:
            self.hscroll.grid_remove()

    def part(self):
        return 'previous' if self.origin == 'history' and self.source.get() == PREVIOUS else 'result'

    def home_view(self):
        if self.origin == 'history':
            self.tool.open_interfaces(None, 'interfaces')
        elif self.display_record:
            self.tool.open_history_record(self.display_record)

    def open(self, record, origin):
        historical = origin == 'history'
        changed = self.origin != origin or self.record != record
        self.origin, self.record = origin, record
        if changed:
            self.source.set('这次检查')
            self.query.set('')
            self.filter_value.set(FILTERS[0])
        self._snapshot_rule()
        self.refresh(force=changed)

    def _snapshot_rule(self):
        self.selection = self.tool.history.selected()
        self.saved = self.tool.history.saved_rule(self.selection) if self.selection else None

    def refresh_rule(self):
        self._snapshot_rule()
        self.refresh(force=True)

    def begin_updates(self):
        self.pause_updates()
        self.refresh_rule()
        self.poll_id = self.tool.top.after(1200, self.poll)

    def pause_updates(self):
        if self.poll_id is not None:
            self.tool.top.after_cancel(self.poll_id)
            self.poll_id = None

    def poll(self):
        self.poll_id = None
        if self.tool.top.winfo_viewable() and self.tool.view == 'interfaces' and self.origin != 'history':
            self.refresh()
            self.poll_id = self.tool.top.after(1200, self.poll)

    def choose(self):
        self.tool.select_rule(self.display_record, self.part(), 'interfaces')

    def clear(self):
        self.query.set('')
        self.search_field.focus_set()
        return 'break'

    def escape(self, _):
        return self.clear() if self.query.get() else self.tool.escape()

    def focus_results(self, _):
        self.tree.focus_set()
        return 'break'

    def _current(self):
        folder = self.tool.directory.get().strip()
        folder_key = installation_key(folder) if folder else None
        record = self.tool.inventory_by_folder.get(folder_key) if folder_key else self.tool.inventory_record
        live = self.tool.owner.hooker.fingerprint_report or {}
        if folder_key and live.get('installation') != folder_key:
            live = {}
        if record and complete_files(game_files(live)) and not same_inspection(record, live):
            inspection = record.get('inspection') or {}
            if (inspection.get('collected_ns') or 0) > (live.get('collected_ns') or 0):
                return record, {}, False
            return None, live, True
        return record, live, False

    def refresh(self, force=False):
        history = self.origin == 'history'
        part = self.part()
        if history:
            record, live, stale = self.record, {}, False
        else:
            record, live, stale = self._current()
        self.display_record = record
        connected = bool(live and getattr(self.tool.owner.hooker, 'h_process', None))
        files = game_files(live) if complete_files(game_files(live)) else ((record or {}).get('inspection') or {}).get('files', {})
        saved = self.saved if not history and self.saved and complete_files(files) and files == self.saved.get('files') else None
        enabled = getattr(self.tool.owner, '_hud_options', {}).get('hud', True)
        runtime = hud_states(self.tool.owner) if connected or not enabled else None
        loaded = (live.get('compatibility') or {}).get('rule_selection') or {}
        selection_loaded = bool(connected and saved and loaded.get('record_id') == self.selection['id']
                                and loaded.get('part') == self.selection['part'])
        rows = interface_rows(record, part, fingerprint=live, hud=runtime, selected_rule=saved, connected=connected,
                              selection_loaded=selection_loaded, deep=self.deep)
        key = history, part, stale, (record or {}).get('id')
        if not force and key == self.refresh_key and rows == self.rows:
            return
        self.refresh_key = key
        if stale:
            context = tr('这份检查属于另一构建。请点「检查接口」。')
        elif record:
            context = self.tool.record_caption(record)
            if record.get('steam_build'):
                context += '  ·  Steam ' + record['steam_build']
        else:
            context = tr('点「检查接口」核对文件。游戏连接后，这里也会显示实际读数。')
        self.context.configure(text=context)
        self.home.configure(text='返回接口总览' if history else '最近一次记录',
                            state='normal' if history or record else 'disabled')
        if history and record and record.get('previous'):
            if not self.source_row.winfo_manager():
                self.source_row.pack(fill='x', pady=(0, 8), before=self.grid)
        else:
            self.source_row.pack_forget()
        base, hud = rows[0][1], rows[1][1]
        if history:
            heading, accent = '历史记录中的接口', BLUE
        elif base == 'blocked':
            heading, accent = 'HUD 未连接 · 基础规则未匹配', RED
        elif hud == 'invalid' or rows[2][1] == 'invalid':
            heading, accent = 'HUD 未连接 · 读取地图或相机失败', RED
        elif hud == 'sampled':
            heading, accent = 'HUD 已读到地图数据', GREEN
        elif hud == 'disabled':
            heading, accent = 'HUD 已关闭', MUTED
        else:
            heading, accent = 'HUD 等待实机读数', BLUE
        self.summary.configure(text=heading, fg=accent)
        affected = sum(state in ISSUES for _, state, _ in rows)
        self.ai_recommended = sum(state in ISSUES and method in AI_ACTIONS for _, state, method in rows)
        pending = sum(state in WAITING for _, state, _ in rows)
        self.totals.configure(text=tr('有问题 {}   ·   建议用 AI {}   ·   待核对 {}').format(affected, self.ai_recommended, pending))
        if force or rows != self.rows:
            self.rows = rows
            self.filter()
        else:
            self.paint_buttons(self.tool.job is None)

    def filter(self):
        selected = self.tree.selection()
        previous = selected[0] if selected else None
        words = search_key(self.query.get()).split()
        mode = self.filter_value.get()
        yview = self.tree.yview()
        self.tree.delete(*self.tree.get_children())
        self.visible.clear()
        for entry, state, method in self.rows or ():
            include = (mode == FILTERS[0] or (mode == 'HUD' and entry.group == HUD)
                       or (mode == '有问题' and state in ISSUES)
                       or (mode in ('可用 AI', '建议用 AI') and method in AI_ACTIONS
                           and (mode == '可用 AI' or state in ISSUES))
                       or (mode == '待核对' and state in WAITING))
            caption = tr(entry.title)
            fields = (caption, tr(SHORT_STATUS.get(state, STATUS[state])), tr(METHODS.get(method, '')))
            if entry.key == BASE and method == 'diagnose':
                fields = (*fields[:2], tr('排查所有缺项'))
            terms = search_key(' '.join((*fields, tr(STATUS[state]), entry.title, entry.key, entry.group, entry.terms)))
            if include and all(word in terms for word in words):
                self.visible[entry.key] = entry, state, method
                tag = 'ok' if state in READY else 'issue' if state in ISSUES else 'wait'
                self.tree.insert('', 'end', iid=entry.key, values=fields, tags=(tag,))
        if self.visible:
            key = previous if previous in self.visible else next(iter(self.visible))
            self.tree.selection_set(key)
            self.tree.focus(key)
            if previous == key and yview:
                self.tree.yview_moveto(yview[0])
            self.tree.see(key)
        self.clear_button.configure(state='normal' if words else 'disabled')
        self.count.configure(text=tr('显示 {} / {} 项').format(len(self.visible), len(self.rows or ())))
        self.detail()

    def selected(self):
        chosen = self.tree.selection()
        return self.visible.get(chosen[0]) if chosen else None

    def reveal(self, key):
        if key not in self.visible:
            self.filter_value.set(FILTERS[0])
            self.filter()
        if key in self.visible:
            self.tree.selection_set(key)
            self.tree.focus(key)
            self.tree.see(key)
            self.detail()

    def detail(self, _=None):
        row = self.selected()
        if row is None:
            self.entry_name.configure(text='没有符合条件的接口')
            self.detail_text.configure(text='试试选「全部接口」或换个词。')
        else:
            entry, state, method = row
            self.entry_name.configure(text=f'{tr(entry.title)}  ·  {tr(STATUS[state])}')
            note = [tr(entry.group), tr(entry.detail) if entry.detail else entry.key]
            if method == 'research':
                note.append(tr('AI 可以找位置。启用前还需要核对这项功能的完整规则。'))
            elif method == 'diagnose' and entry.key == BASE:
                note.append(tr('先查基础连接，再查其他功能。缺基础规则时还会检查官方更新。'))
            elif method == 'diagnose':
                note.append(tr('深度查找可以核对这项功能的名称和依赖。查到的线索会留在历史记录。'))
            elif method == 'rules':
                note.append(tr('这项依赖新版规则，可在「检查游戏」里查看官方规则。'))
            elif method == 'repair':
                note.append(tr('软件先备份，自己校验 AI 的结果。通过才选用新规则。'))
            elif state == 'no_sample':
                note.append(tr('进地图并开启相应 HUD 后，需要实际出现相关对象或事件。'))
            record = self.display_record or {}
            investigation = record.get('investigation') or {}
            if self.part() == 'result' and (batch := investigation.get('batch')):
                declaration = (batch.get('declarations') or {}).get(entry.key)
                if declaration:
                    note.append(tr({'found': '工坊方法名、所属类型和参数个数相符，实际调用仍待验证。',
                                    'missing': '游戏里没有找到同名且参数个数相符的工坊方法。',
                                    'class_missing': '未找到工坊所在的游戏类型。',
                                    'ambiguous': '工坊内有多个同名且参数个数相同的方法。'}[declaration]))
                if item := batch['searches'].get(entry.key):
                    label = ('批量排查已校验' if item['status'] == 'matched' else
                             '批量排查已找到候选位置' if item['position_found'] else '批量排查已检查此项')
                    note.append(tr(label))
                    if item.get('validation') == 'needs_base_rules':
                        note.append(tr('这项功能自身的入口已校验，仍需基础连接规则。'))
                    elif item.get('validation') == 'ambiguous':
                        note.append(tr('找到多个候选，无法确定用哪一个。'))
                if evidence := batch['sources'].get(entry.key):
                    note.append(tr('依赖已找到 {} 项，缺少 {} 项，未确认 {} 项').format(*evidence))
                elif entry.key in batch.get('no_offline_check', ()):
                    note.append(tr('此项暂无离线核对方法'))
                elif (batch.get('items') or {}).get(entry.key) == 'queued':
                    note.append(tr('这次排查尚未轮到此项。'))
            if self.part() == 'result' and investigation.get('entry') == entry.key:
                outcome = record.get('status')
                last = {'candidate_rejected': '上次 AI 的结果没通过检查', 'api_failed': '上次未能完成 AI 查询',
                        'reviewed': '上次找到位置，仍需要完整规则', 'cancelled': '上次查找已停止',
                        'waiting_evidence': '上次查到这里，仍在等待证据'}.get(outcome)
                if outcome != 'waiting_evidence':
                    last = {'review_only': '上次找到线索，仍需进一步核对', 'ambiguous': '上次找到多处相符的位置',
                            'limit': '上次已达到查找范围',
                            'no_candidate': '上次本机没有找到候选'}.get(investigation.get('validation'), last)
                if last:
                    note.append(tr(last))
            self.detail_text.configure(text='  ·  '.join(note))
        self.paint_buttons(self.tool.job is None)

    def paint_buttons(self, ready):
        self.check.configure(state='normal' if ready and self.origin != 'history' else 'disabled')
        self.batch.configure(state='normal' if ready and self.origin != 'history' else 'disabled')
        self.depth_button.configure(state='normal' if ready and self.origin != 'history' else 'disabled')
        row = self.selected()
        method = row[2] if row else ''
        ai_available = method in AI_ACTIONS and self.origin != 'history'
        self.repair.configure(state='normal' if ready and ai_available and row[0].key != BASE else 'disabled')
        base_blocked = row and row[0].key == BASE and row[1] == 'blocked' and self.origin != 'history'
        if base_blocked and not self.official_action.winfo_manager():
            self.official_action.pack(anchor='w', pady=(6, 0))
        elif not base_blocked:
            self.official_action.pack_forget()
        record = self.display_record
        has_rule = bool(self.origin == 'history' and record and record.get(self.part()))
        self.rule_action.configure(state='normal' if ready and has_rule else 'disabled')
        if has_rule and not self.rule_action.winfo_manager():
            self.rule_action.pack(anchor='w', pady=(6, 0))
        elif not has_rule:
            self.rule_action.pack_forget()
        if self.tool.repair_cancel is not None and self.origin != 'history':
            self.cancel.configure(state='disabled' if self.tool.repair_cancel.is_set() else 'normal')
            if not self.cancel.winfo_manager():
                self.cancel.pack(anchor='w', pady=(5, 0))
        else:
            self.cancel.pack_forget()

    def click_row(self, event):
        if self.tree.identify_column(event.x) != '#3' or self.tree.identify_region(event.x, event.y) != 'cell':
            return None
        key = self.tree.identify_row(event.y)
        if key in self.visible:
            self.tree.selection_set(key)
            return self.start_selected()
        return 'break'

    def start_selected(self, _=None):
        row = self.selected()
        if row and row[2] in AI_ACTIONS and self.origin != 'history' and self.tool.job is None:
            self.tool.start_ai_for(row[0].key)
        return 'break'
