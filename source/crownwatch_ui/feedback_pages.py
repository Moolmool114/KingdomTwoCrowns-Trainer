"""Feedback composition uses the original feedback data, collection and submission."""
import tkinter as tk
from ui_language import tr
from .layout import BG, INSET, PANEL, INK, MUTED, GOLD, TEAL, BLUE, GREEN, LINE, face, text
from .modal_shell import Shell, Panel, Tabs, ScrollArea, action, setting, field


def shell(w):
    w.ui_scale = max(1., min(2.5, float(w.top.tk.call('tk', 'scaling'))/2))
    s, sw, sh = w.ui_scale, w.top.winfo_screenwidth(), w.top.winfo_screenheight()
    w.top.geometry(f'{min(round(1120*s),sw-48)}x{min(round(850*s),sh-80)}')
    w.top.minsize(min(round(760*s),sw-48), min(round(540*s),sh-80))
    w.workspace = Shell(w.top, '反馈与建议', TEAL, 'signal')
    w.heading, w.intro = w.workspace.title, w.workspace.subtitle
    w.footer, w.action_row = w.workspace.footer, w.workspace.actions
    w.status = tk.StringVar(w.top, value='未生成反馈包')
    w.status_label = text(w.workspace.footer_notice, '', textvariable=w.status, fg=MUTED, size=12, anchor='w', justify='left')
    w.status_label.pack(fill='x')
    w.body = w.workspace.body
    w.area = ScrollArea(w.body, accent=TEAL)
    w.scroll, w.scrollbar, w.content, w._content_item = w.area.canvas, w.area.bar, w.area.body, w.area.item
    w._layout_job = None
    def resize(event):
        w.area.resize(event)
        w.status_label.configure(wraplength=max(200, event.width-40))
        if hasattr(w, 'editor'):
            wide = event.width >= 940*s
            w.editor.grid(row=0, column=0, sticky='nsew', padx=(0, 14 if wide else 0))
            w.aside.grid(row=0 if wide else 1, column=1 if wide else 0, sticky='new', pady=(0 if wide else 12, 0))
            w.content.columnconfigure(0, weight=1)
            w.content.columnconfigure(1, weight=0, minsize=round(300*s) if wide else 0)
    w.scroll.bind('<Configure>', resize)
    w._resize_form = resize
    w.top.bind('<MouseWheel>', lambda event: (w.area.wheel(event), 'break')[-1])
    w.top.bind('<Escape>', lambda event: w.close())


def columns(w):
    if getattr(w, '_query_trace', None):
        w.query.trace_remove('write', w._query_trace)
        w._query_trace = None
    for child in w.content.winfo_children():
        child.destroy()
    for child in w.workspace.navigation.winfo_children():
        child.destroy()
    w.editor, w.aside = tk.Frame(w.content, bg=BG), tk.Frame(w.content, bg=BG)
    w.content.columnconfigure(0, weight=1)
    w._resize_form(type('Event', (), {'width': max(1, w.scroll.winfo_width())})())


def description(w, parent, caption):
    from advisor_hud import QuietScrollbar
    w.description_label = text(parent, caption, fg=MUTED, size=12)
    w.description_label.pack(anchor='w', pady=(14, 6))
    frame = tk.Frame(parent, bg=INSET, highlightbackground=LINE, highlightthickness=1)
    frame.pack(fill='both', expand=True)
    w.description = tk.Text(frame, height=8, width=1, wrap='word', bg=INSET, fg=INK, insertbackground=TEAL,
                            font=face(15), relief='flat', bd=0, padx=12, pady=10, undo=True)
    bar = QuietScrollbar(frame, w.description.yview)
    bar.pack(side='right', fill='y')
    w.description.configure(yscrollcommand=bar.set)
    w.description.pack(fill='both', expand=True)


def attachments(w):
    from feedback import CLAIM_CODES_PAUSED

    panel = Panel(w.aside, '截图', TEAL, 'panels')
    panel.pack(fill='x', pady=(0, 12))
    w.shot_count = panel.caption
    w.shot_count.configure(text='0 / 4')
    row = tk.Frame(panel.content, bg=panel.content.cget('bg'))
    row.pack(fill='x', pady=(0, 8))
    action(row, '添加截图', w.add_screenshots, accent=TEAL, symbol='panels').pack(side='left')
    action(row, '清空', w.clear_screenshots, accent=TEAL).pack(side='right')
    w.attachments = tk.Frame(panel.content, bg=panel.content.cget('bg'))
    w.attachments.pack(fill='x')
    diagnostics = Panel(w.aside, '随附信息', TEAL, 'radar')
    diagnostics.pack(fill='x', pady=(0, 12))
    for variable, caption, symbol in ((w.with_logs, '运行诊断与日志', 'book'),
        (w.with_fingerprint, '基础兼容性与游戏指纹', 'shield'), (w.with_device, '匿名设备编号', 'controls')):
        setting(diagnostics.content, caption, variable, None, TEAL, symbol)
    receipt = Panel(w.aside, '反馈回执' if CLAIM_CODES_PAUSED else '认领凭条', TEAL, 'flag')
    receipt.pack(fill='x', pady=(0, 8))
    if not CLAIM_CODES_PAUSED:
        setting(receipt.content, '生成认领码', w.with_claim, None, TEAL, 'flag')
    w.receipt = tk.Frame(receipt.content, bg=receipt.content.cget('bg'))
    w.receipt.pack(fill='x')
    text(w.receipt, '未生成', fg=MUTED, size=12).pack(anchor='w')


def problem(w):
    from feedback import CATEGORIES
    from feedback_form_ui import Choice, change_kind, search, select_match, focus_matches
    columns(w)
    w.page1 = w.editor
    tabs = w.kind_tabs = Tabs(w.workspace.navigation,
        (('问题反馈', '问题反馈', 'signal'), ('功能建议', '功能建议', 'spark')),
        lambda value: change_kind(w, value), TEAL)
    tabs.pack(fill='x')
    w.kind_buttons = []
    topic = Panel(w.editor, '涉及功能', TEAL, 'search')
    topic.pack(fill='x', pady=(0, 12))
    w.query = tk.StringVar(w.top)
    w.search_entry = field(topic.content, '搜索功能', w.query, accent=TEAL)
    w.matches = tk.Listbox(topic.content, height=4, exportselection=False, bg=INSET, fg=INK,
        selectbackground=PANEL, selectforeground=TEAL, highlightthickness=0, relief='flat', font=face(14))
    w._topic_matches = []
    row = tk.Frame(topic.content, bg=topic.content.cget('bg'))
    row.pack(fill='x', pady=(10, 0))
    row.columnconfigure(0, weight=2)
    row.columnconfigure(1, weight=3)
    w.group_choices = Choice(w, row, w.group, tuple(CATEGORIES), w.select_group)
    w.group_choices.grid(row=0, column=0, sticky='ew', padx=(0, 8))
    w.sub_choices = Choice(w, row, w.subtype, CATEGORIES[w.group.get()], lambda: None)
    w.sub_choices.grid(row=0, column=1, sticky='ew')
    w._query_trace = w.query.trace_add('write', lambda *args: search(w))
    w.matches.bind('<<ListboxSelect>>', lambda event: select_match(w))
    w.search_entry.bind('<Down>', lambda event: focus_matches(w))
    content = Panel(w.editor, '反馈内容', TEAL, 'book')
    content.pack(fill='both', expand=True)
    w.title_entry = field(content.content, '标题', w.title, accent=TEAL)
    w.incident_row = tk.Frame(content.content, bg=content.content.cget('bg'))
    text(w.incident_row, '发生时间', fg=MUTED, size=12).pack(side='left', padx=(0, 7))
    from feedback_form_ui import entry
    e = entry(w, w.incident_row, w.incident_time)
    e.configure(width=14)
    e.pack(side='left', ipady=7, padx=(0, 12))
    text(w.incident_row, '频率', fg=MUTED, size=12).pack(side='left', padx=(0, 6))
    Choice(w, w.incident_row, w.frequency, ('不确定', '偶发', '每次'), lambda: None).pack(side='left', fill='x', expand=True)
    description(w, content.content, '问题描述')
    bottom = tk.Frame(content.content, bg=content.content.cget('bg'))
    bottom.pack(fill='x', pady=(12, 0))
    action(bottom, '记录现场', w.mark_issue, accent=TEAL, symbol='flag').pack(side='left')
    w.github_link = text(bottom, 'GitHub 提交', fg=MUTED, size=12, cursor='hand2')
    w.github_link.pack(side='right')
    w.github_link.bind('<Button-1>', lambda event: w.prepare('github'))
    attachments(w)
    actions(w)
    change_kind(w, w.kind.get())


def actions(w, rating=False):
    for child in w.action_row.winfo_children():
        child.destroy()
    w.actions = []
    choices = (('检查评价包', 'preview'), ('保存评价包', 'export'), ('下一步：提交评价', 'online')) if rating else (
        ('检查反馈包', 'preview'), ('保存离线包', 'export'), ('打开提交页', 'online'))
    for title, key in choices:
        b = action(w.action_row, title, lambda key=key: w.prepare(key), accent=TEAL,
                   symbol={'preview': 'search', 'export': 'book', 'online': 'signal'}[key], primary=key=='online')
        b.pack(side='right' if key=='online' else 'left', padx=(0, 8))
        w.actions.append(b)


def rating(w, value):
    from exit_survey import rating_prefill
    r = value.get('context_extra', {}).get('usage_rating', {})
    checked = rating_prefill(r.get('stars'), r.get('opinion', ''))
    w.rating_mode, w._rating_stars = True, r['stars']
    w.kind.set('使用评价')
    w.group.set('使用体验')
    w.subtype.set('评分与意见')
    w.title.set(checked['title'])
    w.with_logs.set(False)
    w.with_fingerprint.set(False)
    w.top.title('使用评价')
    w.heading.configure(text='使用评价')
    for name in ('page1', 'page2'):
        if hasattr(w, name):
            delattr(w, name)
    columns(w)
    card = Panel(w.editor, '本次评分', GOLD, 'crown')
    card.pack(fill='x', pady=(0, 12))
    w.rating_heading = text(card.content, '★'*w._rating_stars+'☆'*(5-w._rating_stars)+f'  {w._rating_stars}/5',
                            fg=GOLD, size=30)
    w.rating_heading.pack(anchor='w', pady=10)
    opinion = Panel(w.editor, '使用感受', TEAL, 'book')
    opinion.pack(fill='both', expand=True)
    description(w, opinion.content, '意见（选填）')
    w.description.insert('1.0', r.get('opinion', ''))
    attachments(w)
    actions(w, True)
    w.status.set('使用评价 · 未提交')
