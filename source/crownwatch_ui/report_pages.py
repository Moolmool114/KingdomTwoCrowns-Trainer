"""Software-only archive and diagnostic workspaces; reuse existing controllers."""
import tkinter as tk
from .window_registry import new_page, show_page, schedule_child, when_opened
from tkinter import ttk

from ui_language import tr
from .dialogs import checkbutton
from .layout import BG, PANEL, INSET, INK, MUTED, GOLD, BLUE, TEAL, GREEN, RED, LINE, face, text, rgb_mix
from .modal_shell import Shell, Panel, Tabs, ScrollArea, action, empty
from .detail_widgets import Flow


def archive(owner):
    from campaign_tools_ui import ArchiveList, ArchiveSheet
    from advisor_hud import QuietScrollbar
    if owner._advisor_alive(owner._campaign_window):
        return show_page(owner._campaign_window)
    top = owner._campaign_window = new_page(owner.root)
    top.title(tr('Crownwatch · 王国档案'))
    top.geometry('1080x740')
    top.minsize(760, 540)
    top.transient(owner.root)
    owner._campaign_view_signature = None
    shell = owner._archive_shell = Shell(top, '王国档案', TEAL, 'book')
    owner._campaign_status = shell.badge()
    owner._campaign_tabs = Tabs(shell.navigation,
        (('vault', '回档箱', 'shield'), ('islands', '跨岛档案', 'map'),
         ('battles', '战斗简报', 'swords'), ('blessings', '祝福状态', 'blessing')),
        owner._campaign_choose_tab, TEAL)
    owner._campaign_tabs.pack(fill='x')
    owner._campaign_buttons = owner._campaign_tabs.buttons
    owner._campaign_switch_row = tk.Frame(shell.body, bg=BG)
    owner._campaign_switch_row.pack(fill='x', pady=(0, 8))
    owner._campaign_save_var = tk.StringVar(top, value='')
    owner._campaign_filter = tk.Frame(shell.body, bg=BG)
    owner._campaign_filter.pack(fill='x')
    body = owner._campaign_body = tk.Frame(shell.body, bg=BG)
    body.pack(fill='both', expand=True)
    body.columnconfigure(0, weight=4, minsize=230)
    body.columnconfigure(1, weight=7, minsize=320)
    body.rowconfigure(0, weight=1)
    index = Panel(body, '记录', TEAL, 'book')
    index.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
    detail = Panel(body, '详情', TEAL, 'info')
    detail.grid(row=0, column=1, sticky='nsew')
    owner._campaign_list = ArchiveList(index.content)
    owner._campaign_list.configure(bg=INSET)
    owner._campaign_list.name_font.configure(size=-15)
    owner._campaign_list.meta_font.configure(size=-13)
    owner._campaign_list.number_font.configure(size=-13)
    bar = QuietScrollbar(index.content, owner._campaign_list.yview)
    bar.pack(side='right', fill='y')
    owner._campaign_list.configure(yscrollcommand=bar.set)
    owner._campaign_list.pack(side='left', fill='both', expand=True)
    owner._campaign_list.bind('<<ListboxSelect>>', lambda event: owner._campaign_pick())
    owner._campaign_sheet = ArchiveSheet(detail.content)
    owner._campaign_sheet.configure(bg=detail.content.cget('bg'))
    bar = QuietScrollbar(detail.content, owner._campaign_sheet.yview)
    bar.pack(side='right', fill='y')
    owner._campaign_sheet.configure(yscrollcommand=bar.set)
    owner._campaign_sheet.pack(side='left', fill='both', expand=True)
    owner._campaign_footer = Flow(shell.actions, gap=7)
    owner._campaign_footer.pack(side='left', fill='x', expand=True, padx=(0, 8))
    action(shell.actions, '关闭', top.destroy, accent=TEAL).pack(side='right')
    owner._campaign_notice = text(shell.footer_notice, '', fg=GOLD, size=13, anchor='w', wraplength=900)
    owner._campaign_notice.pack(fill='x')
    top.bind('<Configure>', lambda event: owner._campaign_notice.configure(wraplength=max(240, event.width-80))
             if event.widget is top else None)
    top.bind('<Escape>', lambda event: top.destroy())
    top.bind('<MouseWheel>', lambda event: 'break')
    owner._campaign_choose_tab(owner._campaign_tab)
    when_opened(top,lambda:owner.campaign_tick(getattr(owner, '_latest_hud_status', None)),after_paint=True)
    return top


def archive_tab(owner, tab):
    from campaign_tools_ui import LABELS
    owner._campaign_tab = tab
    owner._campaign_selection = None
    owner._campaign_view_signature = None
    owner._campaign_tabs.select(tab)
    for frame in (owner._campaign_switch_row, owner._campaign_footer, owner._campaign_filter):
        for child in frame.winfo_children():
            child.destroy()
    owner._campaign_footer.controls.clear()
    owner._campaign_footer.last_layout = None
    key = {'vault': 'auto_backup', 'islands': 'history', 'battles': 'battle', 'blessings': 'blessings'}[tab]
    checkbutton(owner._campaign_switch_row, text=tr(LABELS[key]), variable=owner._campaign_vars[key],
                command=lambda: owner.campaign_option_changed(key), bg=INSET, fg=TEAL,
                font=face(14), padx=10, pady=7).pack(side='left')
    if tab == 'vault':
        text(owner._campaign_switch_row, '20 个轮换 · 8 个固定', fg=MUTED, size=12).pack(side='right')
        for label, command, primary, symbol in (
            ('创建回档点', 'snapshot', True, 'shield'), ('固定 / 取消固定', 'pin', False, 'flag'),
            ('恢复整份存档', 'restore', False, 'clock')):
            owner._campaign_footer.add(action(owner._campaign_footer, label, lambda name=command: owner._campaign_action(name),
                   accent=TEAL, primary=primary, symbol=symbol))
        owner._campaign_footer.layout()
    owner._campaign_refresh()


def sheet(canvas):
    """Render the same archive data into readable, related metric and detail groups."""
    from campaign_tools_ui import archive_lines
    canvas.delete('all')
    if not canvas.data:
        return
    width = max(220, canvas.winfo_width())
    title, subtitle, metrics, groups = canvas.data
    y = 4
    def paragraph(value, font, color=INK, x=8, available=None):
        nonlocal y
        for line in archive_lines(tr(str(value)), font, available or width-24):
            canvas.create_text(x, y, text=line, anchor='nw', font=font, fill=color)
            y += font.metrics('linespace') + 4
    paragraph(title, canvas.heading)
    if subtitle:
        y += 5
        paragraph(subtitle, canvas.meta, MUTED)
    y += 16
    columns = 2 if width >= 360 else 1
    for start in range(0, len(metrics), columns):
        batch = metrics[start:start+columns]
        colwidth = (width-16) / columns
        ends = []
        for col, (label, value, color) in enumerate(batch):
            origin = y
            x = 8 + col*colwidth
            canvas.create_rectangle(x, y, x+colwidth-8, y+80, fill=rgb_mix(PANEL, TEAL, .07), outline=LINE)
            y += 8
            paragraph(label, canvas.meta, MUTED, x+10, colwidth-28)
            paragraph(value, canvas.numeric if str(value)[:1].isdigit() else canvas.body,
                      color if str(value)[:1].isdigit() else TEAL, x+10, colwidth-28)
            ends.append(max(y+10, origin+80))
            y = origin
        y = max(ends) + 12
    for label, value in groups:
        canvas.create_line(8, y, width-8, y, fill=LINE)
        y += 12
        paragraph(label, canvas.meta, TEAL)
        y += 4
        paragraph(value, canvas.body)
        y += 15
    canvas.configure(scrollregion=(0, 0, width, max(y, 100)), yscrollincrement=20)


def diagnostic(window, reason=None):
    owner, top = window.owner, window.top
    top.geometry(f'{min(1080, top.winfo_screenwidth()-40)}x{min(790, top.winfo_screenheight()-70)}')
    top.minsize(min(760, top.winfo_screenwidth()-40), min(540, top.winfo_screenheight()-70))
    shell = window.shell = Shell(top, '故障排查', GOLD, 'radar')
    window.header = shell.mast
    window.summary = text(shell.footer_notice, '正在检测…', fg=MUTED, size=13, anchor='w', justify='left')
    window.summary.pack(fill='x')
    window.reason = text(shell.navigation, '', fg=GOLD, size=13, anchor='w', justify='left', wraplength=900)
    window.set_reason(reason)
    window.tabs = Tabs(shell.navigation, tuple((name, name, symbol) for name, symbol in
        (('需处理', 'signal'), ('基础兼容性', 'shield'), ('全部', 'panels'), ('功能状态', 'controls'), ('HUD 与地图', 'map'))),
        window.select_filter, GOLD)
    window.tabs.pack(fill='x')
    window.filter_frame, window.filters = window.tabs, window.tabs.buttons
    window.footer = shell.footer
    window.buttons = {}
    commands = Flow(shell.actions, gap=7)
    commands.pack(fill='x')
    for name, callback, symbol in (
        ('复制报告', window.copy, 'book'), ('记录现场', window.mark, 'flag'),
        ('查看日志', owner.show_debug_log_window, 'clock'), ('问题反馈', window.feedback, 'signal'),
        ('重新检测', window.refresh, 'cycle'), ('关闭', window.close, 'controls')):
        b = action(commands, name, callback, accent=GOLD, symbol=symbol, primary=name=='重新检测')
        commands.add(b)
        window.buttons[name] = b
    suppress = getattr(owner, 'suppress_diagnostic_popup', None)
    if suppress is not None:
        window.suppress = checkbutton(shell.footer_notice, text='本次不再自动弹出', variable=suppress,
                                     bg=INSET, fg=MUTED, font=face(12), padx=8, pady=4)
        window.suppress.pack(anchor='w', pady=(5, 0))
    window.toast = text(shell.footer_notice, '', fg=MUTED, size=12)
    window.toast.pack(fill='x', pady=(4, 0))
    shell.body.columnconfigure(0, weight=5, minsize=240)
    shell.body.columnconfigure(1, weight=6, minsize=280)
    shell.body.rowconfigure(0, weight=1)
    checks = Panel(shell.body, '检测项目', GOLD, 'radar')
    checks.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
    detail = Panel(shell.body, '项目详情', GOLD, 'info')
    detail.grid(row=0, column=1, sticky='nsew')
    area = ScrollArea(checks.content, accent=GOLD)
    window.canvas, window.rows, window.rows_id = area.canvas, area.body, area.item
    window.canvas.bind('<Configure>', window._resize, add='+')
    window.detail = tk.Text(detail.content, height=6, width=1, bg=INSET, fg=INK, insertbackground=INK,
                            font=face(14), wrap='word', bd=0, highlightthickness=0, padx=12, pady=12)
    scroll = ttk.Scrollbar(detail.content, command=window.detail.yview, style='Crownwatch.Vertical.TScrollbar')
    scroll.pack(side='right', fill='y')
    window.detail.configure(yscrollcommand=scroll.set, state='disabled')
    window.detail.pack(fill='both', expand=True)
    detail_actions = tk.Frame(detail.content, bg=detail.content.cget('bg'))
    detail_actions.pack(side='bottom', fill='x', pady=(8, 0))
    window.repair = action(detail_actions, '以管理员身份重启', lambda: owner.restart_as_admin(), accent=GOLD, symbol='shield')
    window.guide = action(detail_actions, '查看图文指引', lambda: None, accent=GOLD, symbol='book')
    window.detail.bind('<MouseWheel>', window._wheel)
    window.select_filter(window.filter)
    when_opened(top,window.refresh,after_paint=True)
    for key,name in (('logs','show_debug_log_window'),('feedback','open_feedback')):
        callback=getattr(owner,name,None)
        if callable(callback):schedule_child(top,key,callback)


def diagnostic_rows(window):
    from troubleshooting_ui import STATUS, COLORS
    for child in window.rows.winfo_children():
        child.destroy()
    window.row_widgets.clear()
    if not window.report:
        empty(window.rows, '正在检测…', 'radar', GOLD)
        return
    rows = [row for row in window.report['items'] if window.filter == '全部' or
            (window.filter == '需处理' and row['status'] in ('fail', 'pending')) or row['category'] == window.filter]
    for row in rows:
        tone = COLORS[row['status']]
        b = action(window.rows, tr(STATUS[row['status']])+' · '+tr(row['title']),
                   lambda row=row: window.show_detail(row), accent=tone, symbol='signal' if row['status']=='fail' else 'shield')
        b.configure(fg=tone, anchor='w', justify='left', wraplength=max(160, window.canvas.winfo_width()-64))
        b._diagnostic_row_id = row['id']
        b.pack(fill='x', pady=(0, 7))
        window.row_widgets.append(b)
    if rows:
        window.show_detail(rows[0])
    else:
        empty(window.rows, '暂无需处理项', 'shield', GREEN)
        window.show_detail(next(row for row in window.report['items'] if row['id']=='connection'))
    window.canvas.yview_moveto(0)


def diagnostic_filter(window, name):
    window.filter = name
    window.tabs.select(name)
    window.render()
