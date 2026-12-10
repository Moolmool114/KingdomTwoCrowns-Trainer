"""Settings workspaces. Feature models and execution stay with their owners."""
import time
import tkinter as tk
from .window_registry import new_page, show_page, when_opened
from tkinter import ttk

from ui_language import tr
from .dialogs import checkbutton, radiobutton
from .layout import BG, INSET, INK, MUTED, GOLD, BLUE, MAP, TEAL, VIOLET, LINE, face, text
from .modal_shell import Shell, Panel, ScrollArea, action, setting, empty, field
from .detail_widgets import watch


def memory(owner):
    existing = owner._memory_window
    if existing and existing.winfo_exists():
        return show_page(existing)
    top = owner._memory_window = new_page(owner.root)
    top.title('Crownwatch · 功能记忆与切档保护')
    top.geometry('900x760')
    top.minsize(740, 560)
    shell = Shell(top, '功能记忆', VIOLET, 'book')
    owner._memory_guard_var = tk.BooleanVar(master=top, value=owner.feature_memory.data['guard'])
    owner._memory_enabled_var = tk.BooleanVar(master=top, value=owner.feature_memory.data['enabled'])
    owner._memory_mode_var = tk.StringVar(master=top, value=owner.feature_memory.data['mode'])
    mode_badge = shell.badge()
    watch(owner._memory_mode_var, mode_badge,
          lambda *_: mode_badge.configure(text=tr('全局' if owner._memory_mode_var.get() == 'global' else '分存档')))
    mode_badge.configure(text=tr('全局' if owner._memory_mode_var.get() == 'global' else '分存档'))
    action(shell.actions, '关闭', top.destroy, accent=VIOLET).pack(side='right')
    area = ScrollArea(shell.body, accent=VIOLET)
    protection = Panel(area.body, '切档保护', VIOLET, 'shield')
    protection.pack(fill='x', pady=(0, 12))
    setting(protection.content, '切换存档时关闭功能并提醒', owner._memory_guard_var,
            lambda: owner.memory_setting('guard', owner._memory_guard_var.get()), VIOLET, 'shield')
    remember = Panel(area.body, '功能记忆', VIOLET, 'controls')
    remember.pack(fill='x', pady=(0, 12))
    setting(remember.content, '记住开关与倍速', owner._memory_enabled_var,
            lambda: owner.memory_setting('enabled', owner._memory_enabled_var.get()), VIOLET, 'controls')
    modes = tk.Frame(remember.content, bg=remember.content.cget('bg'))
    modes.pack(fill='x', pady=(3, 5))
    text(modes, '记忆范围', fg=MUTED, size=12).pack(side='left', padx=(0, 14))
    for label, value in (('全局', 'global'), ('分存档', 'save')):
        radiobutton(modes, text=label, variable=owner._memory_mode_var, value=value,
                    command=lambda: owner.memory_setting('mode', owner._memory_mode_var.get()),
                    fg=VIOLET, bg=INSET, padx=16, pady=7, font=face(14, True)).pack(side='left', padx=(0, 7))
    transfer = Panel(area.body, '导入与导出', VIOLET, 'archive')
    transfer.pack(fill='x', pady=(0,12))
    receipt = text(transfer.content, '', fg=VIOLET, size=12)
    def export_memory():
        from tkinter import filedialog, messagebox
        from memory_exchange import export_file
        path = filedialog.asksaveasfilename(parent=top, title=tr('导出记忆'), defaultextension='.json',
            initialfile='Crownwatch-memory.json', filetypes=[('JSON', '*.json')])
        if not path:return
        try:count=export_file(owner.feature_memory,path)
        except (OSError, ValueError, TypeError) as error:messagebox.showerror(tr('导出记忆'),str(error),parent=top);return
        receipt.configure(text=tr('已导出')+' · '+str(count)+tr('份存档记忆'))
    def apply_import(path):
        from tkinter import messagebox
        from memory_exchange import import_file
        try:count=import_file(owner.feature_memory,path)
        except (OSError, ValueError, TypeError) as error:messagebox.showerror(tr('导入记忆'),str(error),parent=top);return
        owner.memory_imported()
        owner._memory_guard_var.set(owner.feature_memory.data['guard'])
        owner._memory_enabled_var.set(owner.feature_memory.data['enabled'])
        owner._memory_mode_var.set(owner.feature_memory.data['mode'])
        owner.refresh_memory_rows()
        receipt.configure(text=tr('已导入')+' · '+str(count)+tr('份存档记忆'))
    def import_memory():
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=top,title=tr('导入记忆'),filetypes=[('JSON','*.json')])
        if path:apply_import(path)
    action(transfer.content,'导出记忆',export_memory,accent=VIOLET,symbol='book').pack(side='left',padx=(0,8))
    action(transfer.content,'导入记忆',import_memory,accent=VIOLET,symbol='archive').pack(side='left',padx=(0,8))
    from memory_exchange import legacy_path
    legacy=legacy_path(owner.feature_memory)
    if legacy:
        action(transfer.content,'导入旧版记忆',lambda: apply_import(legacy),accent=VIOLET,symbol='archive').pack(side='left')
    receipt.pack(side='right')
    records = Panel(area.body, '存档记忆' , VIOLET, 'book')
    records.pack(fill='x', pady=(0, 4))
    owner._memory_record_caption = records.caption
    owner._memory_rows = records.content
    # Populate cached rows in the withdrawn window. Reconcile current rows
    # after the shell is visible, when the input queue is quiet.
    owner.refresh_memory_rows()
    when_opened(top,owner.refresh_memory_rows,after_paint=True)
    return top


def memory_rows(owner):
    parent = getattr(owner, '_memory_rows', None)
    if parent is None or not parent.winfo_exists():
        return
    for child in parent.winfo_children():
        child.destroy()
    if getattr(owner, '_memory_deferred_switches', ()):
        action(parent, '重试关闭未确认功能', lambda: owner.retry_memory_deferred(manual=True),
               accent=GOLD, symbol='shield').pack(anchor='w', pady=(0, 8))
    rows = {key: row for key, row in owner.feature_memory.data['profiles'].items()
            if row.get('engine', 'external') == 'external' and key.startswith('external:')}
    owner._memory_row_vars = []
    owner._memory_record_caption.configure(text=str(len(rows)))
    if not rows:
        empty(parent, '尚无存档记忆', 'book', VIOLET)
    for key, row in sorted(rows.items(), key=lambda item: item[1].get('updated', 0), reverse=True):
        variable = tk.BooleanVar(master=owner.root, value=row['enabled'])
        owner._memory_row_vars.append(variable)
        current = ' · 当前' if key == owner._memory_current_key else ''
        date = time.strftime('%m-%d %H:%M', time.localtime(row.get('updated', 0)))
        def update(identity=key, flag=variable):
            owner.feature_memory.data['profiles'][identity]['enabled'] = flag.get()
            owner._memory_persist()
        setting(parent, row['label'] + current, variable, update, VIOLET, 'flag', date + ' · ' + key[-6:])


def wheel(editor):
    from radial_editor import FeatureList
    from radial_model import HOTKEYS
    from radial_view import WheelCanvas
    from advisor_hud import QuietScrollbar
    from .detail_widgets import Flow
    parent = editor.parent
    accent = getattr(parent,'_crownwatch_accent',BLUE)
    bg = parent.cget('bg')
    tools = Flow(parent, gap=6)
    tools.pack(fill='x',pady=(0,8))
    control = checkbutton(tools, text='启用轮盘', variable=editor.enabled, bg=INSET,
                          fg=accent, font=face(13, True), padx=10, pady=4)
    tools.add(control)
    tools.add(action(tools, '应用', editor.save, accent=accent, symbol='shield', primary=True))
    tools.add(action(tools, '恢复上次应用', editor.revert, accent=accent))
    tools.add(action(tools, '恢复默认', editor.defaults, accent=accent, symbol='controls'))
    editor.receipt = text(tools, '', fg=GOLD, size=12, padx=4)
    tools.add(editor.receipt)
    body = tk.Frame(parent,bg=bg)
    body.pack(fill='x')
    body.columnconfigure(0, weight=5)
    preview = Panel(body, '轮盘预览', accent, 'cycle')
    responsive_layout = None
    class PreviewWheel(WheelCanvas):
        def fit_preview(self, extent):
            if extent == self.size:
                return
            rows, hotkey, selected = self.rows, getattr(self, 'hotkey', ''), self.selected
            self._icons.clear()
            self._build(extent)
            self.rows = ()
            self.configure(width=extent, height=extent)
            self.set_rows(rows, hotkey)
            self.selected = None
            self.select(selected)
    editor.wheel = PreviewWheel(preview.content, 270, preview=True)
    editor.wheel.configure(bg=preview.content.cget('bg'))
    editor.wheel.pack(pady=(0, 5))
    editor.wheel.bind('<Button-1>', editor.slot_clicked)
    row = tk.Frame(preview.content, bg=preview.content.cget('bg'))
    row.pack(fill='x',pady=(0,7),before=editor.wheel)
    text(row, '唤出按键', fg=MUTED, size=12).pack(side='left')
    editor.keys = editor.choice(row, editor.hotkey, tuple(HOTKEYS), width=11)
    editor.keys.pack(side='right')
    def fit_wheel(event):
        extent = max(190, min(290, event.width-4))
        editor.wheel.fit_preview(extent)
    preview.content.bind('<Configure>', fit_wheel, add='+')
    catalog = Panel(body, '功能目录', accent, 'search')
    def arrange(event):
        nonlocal responsive_layout
        narrow = event.width < 630
        if event.widget is not body or event.width <= 1 or narrow == responsive_layout:
            return
        responsive_layout = narrow
        body.columnconfigure(1,weight=0 if narrow else 6)
        preview.grid(row=0,column=0,sticky='nsew',padx=(0,0 if narrow else 10),pady=(0,8 if narrow else 0))
        catalog.grid(row=int(narrow),column=int(not narrow),sticky='nsew')
    body.bind('<Configure>',arrange,add='+')
    preview.grid(row=0,column=0,sticky='nsew',padx=(0,10))
    catalog.grid(row=0,column=1,sticky='nsew')
    body.columnconfigure(1,weight=6)
    selected = tk.Frame(catalog.content,bg=INSET,highlightbackground=LINE,highlightthickness=1)
    selected.pack(fill='x',pady=(0,8))
    editor.position = text(selected,'',fg=accent,size=12,bold=True)
    editor.position.pack(side='left',padx=8,pady=6)
    remove = action(selected,'移除',editor.remove,accent=accent)
    remove.configure(padx=7,pady=3)
    remove.pack(side='right',padx=5,pady=4)
    editor.assigned = text(selected,'',fg=INK,size=14,bold=True,justify='left')
    editor.assigned.pack(side='left',fill='x',expand=True,pady=5)
    from .layout import bind_wrap
    bind_wrap(editor.assigned,editor.assigned,4)
    editor.input = field(catalog.content, '查找功能', editor.search, accent=accent)
    editor.groups = ('全部功能',*dict.fromkeys(entry.group for entry in editor.owner._radial_catalog.values()))
    editor.group_caption = tk.StringVar(catalog,value=tr('全部功能'))
    editor.group_input = editor.choice(catalog.content, editor.group, editor.groups)
    editor.group_input.configure(textvariable=editor.group_caption)
    editor.group_input.pack(fill='x', pady=(6,6))
    results = tk.Frame(catalog.content, bg=INSET)
    results.pack(fill='both', expand=True)
    scroll = QuietScrollbar(results, lambda *args: editor.list.yview(*args))
    editor.list = FeatureList(results,height=133,yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    editor.list.pack(side='left', fill='both', expand=True)
    editor.list.bind('<Double-Button-1>', lambda event: editor.assign())
    editor.list.bind('<Return>', lambda event: editor.assign())
    def scroll_list(event):
        editor.list.yview_scroll(-1 if event.delta > 0 else 1, 'units')
        return 'break'
    editor.list.bind('<MouseWheel>', scroll_list)
    editor.apply_button = action(catalog.content, '放入此位置', editor.assign, accent=accent, symbol='cycle')
    editor.apply_button.pack(fill='x',pady=(6,0))
    editor.traces = ((editor.search, editor.search.trace_add('write', lambda *args: editor.filter())),
                     (editor.group, editor.group.trace_add('write', lambda *args: editor.filter())),
                     (editor.hotkey, editor.hotkey.trace_add('write',editor.key_changed)),
                     (editor.enabled, editor.enabled.trace_add('write',lambda *_:editor.receipt.configure(text=''))))
    editor.filter()
    editor.redraw()


def layout(editor):
    from hud_layout import CARDS
    shell = editor.shell = Shell(editor.top, '信息卡布局', MAP, 'panels')
    editor.top.minsize(min(960, editor.top.winfo_screenwidth()-48), min(640, editor.top.winfo_screenheight()-80))
    editor.size_label = shell.badge(f'{editor.width} × {editor.height}')
    action(shell.actions, '恢复默认', editor.reset_all, accent=MAP, symbol='controls').pack(side='left')
    action(shell.actions, '撤销', editor.restore_step, accent=MAP, symbol='clock').pack(side='left', padx=7)
    action(shell.actions, '应用布局', editor.save, accent=MAP, symbol='shield', primary=True).pack(side='right')
    action(shell.actions, '关闭', editor.close, accent=MAP).pack(side='right', padx=7)
    editor.message = text(shell.footer_notice, '', fg=MUTED, size=12)
    editor.message.pack(fill='x')
    body = shell.body
    rail = Panel(body, '信息卡', MAP, 'panels')
    preview = Panel(body, '布局预览', MAP, 'map')
    inspector = Panel(body, '显示比例', MAP, 'controls')
    body.columnconfigure(0, minsize=170, weight=0)
    body.columnconfigure(1, minsize=240, weight=1)
    body.columnconfigure(2, minsize=220, weight=0)
    body.rowconfigure(0, weight=1)
    rail.grid(row=0, column=0, sticky='nsew', padx=(0, 10))
    preview.grid(row=0, column=1, sticky='nsew', padx=(0, 10))
    inspector.grid(row=0, column=2, sticky='nsew')
    editor.list = tk.Listbox(rail.content, height=8, width=17, bg=INSET, fg=INK,
                             selectbackground='#17345B', selectforeground=MAP, relief='flat', bd=0,
                             highlightthickness=0, font=face(14), exportselection=False, activestyle='none')
    editor.list.pack(fill='both', expand=True)
    for name, _ in CARDS.values():
        editor.list.insert('end', tr(name))
    from tkinter import font as tkfont
    measure = tkfont.Font(editor.list, editor.list.cget('font'))
    body.columnconfigure(0, minsize=max(170, max(measure.measure(tr(name)) for name, _ in CARDS.values())+38))
    editor.list.select_set(0)
    editor.list.bind('<<ListboxSelect>>', editor.choose)
    editor.selected_caption = preview.caption
    editor.canvas = tk.Canvas(preview.content, width=1, height=1, bg=INSET, highlightthickness=0)
    editor.canvas.pack(fill='both', expand=True)
    editor.canvas.bind('<Configure>', lambda event: editor.paint())
    editor.canvas.bind('<ButtonPress-1>', editor.press)
    editor.canvas.bind('<B1-Motion>', editor.move)
    editor.canvas.bind('<ButtonRelease-1>', editor.release)
    for key, dx, dy in (('Left',-1,0), ('Right',1,0), ('Up',0,-1), ('Down',0,1)):
        editor.canvas.bind('<'+key+'>', lambda event, dx=dx, dy=dy: editor.nudge(dx, dy))
    text(inspector.content, '卡片大小', fg=MUTED, size=12).pack(anchor='w')
    editor.size = tk.IntVar(master=editor.top, value=100)
    editor.slider = tk.Scale(inspector.content, from_=100, to=200, resolution=5, orient='horizontal', variable=editor.size,
                             bg=inspector.content.cget('bg'), fg=INK, troughcolor=INSET, highlightthickness=0,
                             activebackground=MAP, font=face(13), command=editor.resize)
    editor.slider.pack(fill='x', pady=(3, 8))
    action(inspector.content, '重置选中卡片', editor.reset_card, accent=MAP, symbol='controls').pack(fill='x', pady=(0, 14))
    editor.auto = tk.BooleanVar(master=editor.top, value=editor.profile['auto'])
    checkbutton(inspector.content, text='按分辨率适配', variable=editor.auto, command=editor.automatic,
                fg=MAP, bg=INSET, font=face(13)).pack(fill='x', pady=(0, 18))
    text(inspector.content, '对象血条大小', fg=MUTED, size=12).pack(anchor='w', pady=(0, 6))
    editor.world_size = tk.StringVar(master=editor.top, value=str(round(editor.profile['world_size']*100))+'%')
    choice = tk.OptionMenu(inspector.content, editor.world_size, '100%', '125%', '150%', '175%', '200%', command=editor.resize_world)
    choice.configure(bg=INSET, fg=INK, activebackground=INSET, relief='flat', highlightthickness=1, highlightbackground=LINE, font=face(13))
    choice['menu'].configure(bg=INSET, fg=INK, font=face(13))
    choice.pack(fill='x')
    def responsive(event):
        if event.widget is not body:
            return
        narrow = event.width < 850
        signature = narrow
        if signature == getattr(editor, '_workspace_narrow', None):
            return
        editor._workspace_narrow = signature
        if narrow:
            body.columnconfigure(2, minsize=0)
            inspector.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(10, 0))
        else:
            body.columnconfigure(2, minsize=220)
            inspector.grid(row=0, column=2, columnspan=1, sticky='nsew', pady=0)
    body.bind('<Configure>', responsive, add='+')
    editor.top.update_idletasks()
    editor.paint()
