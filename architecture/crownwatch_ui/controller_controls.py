"""Controller binding editor and the controller-only shortcut menu."""
from collections import defaultdict
import ctypes as C
import cwmodel as tk
from cwmodel import ttk

from gamepad_shortcuts import BUTTONS, MENU_BUTTONS, pair
from ui_language import tr

from .dialogs import checkbutton, theme
from .layout import AMBER, BG, GOLD, INK, INSET, MUTED, PANEL, bind_wrap, face, text
from .modal_shell import Panel, Shell, action
from .window_registry import hide_on_close, new_page, preparing, show_page, when_opened
from .workshop_widgets import Catalogue, field, set_enabled


GROUP_ART = {'HUD 与地图': 'panels', '王国功能': 'castle', '君主速度': 'horse',
             'NPC 速度': 'hourglass', '软件工具': 'controls'}
SCOPE_LABELS = {'attached': '连接游戏后可用', 'game': '仅游戏前台', 'island': '仅可操控岛屿',
                'pointer': '需要游戏中的指针', 'either': '游戏或软件前台', 'app': '在支持此操作的窗口可用'}
ROW_COUNT = 5


def open_controller_settings(ui):
    previous = getattr(ui, 'controller_settings', None)
    if previous is not None and previous.top.winfo_exists():
        return show_page(previous.top)
    ui.controller_settings = ControllerSettings(ui)
    return ui.controller_settings.top


class ControllerSettings:
    def __init__(self, ui):
        self.controller = ui.owner._controller
        self.top = top = new_page(ui.window)
        top.title(tr('手柄快捷键'))
        top.transient(ui.window)
        top.geometry('890x575')
        top._software_refresh_typography = self.resize_for_type
        self.resize_for_type(1.)
        self.enabled = tk.BooleanVar(top)
        self.status = tk.StringVar(top)
        self.slot = tk.StringVar(top)
        self.display = tk.StringVar(top)
        self.summary = tk.StringVar(top)
        self.feedback = tk.StringVar(top)
        self.query = tk.StringVar(top)
        self.first = tk.StringVar(top)
        self.second = tk.StringVar(top)
        self._timer = None
        self._selected_key = ''
        self._capture = None
        self.hwnd = None
        dismiss = hide_on_close(top)
        shell = Shell(top, '手柄快捷键', AMBER, 'controls', compact=True)
        shell.badge(variable=self.status, color=AMBER)

        profile = Panel(shell.body, '手柄输入', AMBER, 'controls')
        profile.pack(fill='x', pady=(0, 8))
        header = tk.Frame(profile.content, bg=PANEL)
        header.pack(fill='x')
        checkbutton(header, text='启用手柄快捷键', variable=self.enabled, command=self.change_profile,
                    bg=PANEL, fg=INK, font=face(14), padx=4).pack(side='left')
        self.slot_picker = self.choice(header, self.slot, ('1', '2', '3', '4'), width=4)
        self.slot_picker.pack(side='right')
        self.slot_picker.bind('<<ComboboxSelected>>', lambda _: self.change_profile())
        text(header, '手柄编号', fg=MUTED).pack(side='right', padx=7)
        guidance = text(profile.content, '同时按下 LS + RS 打开快捷操作。右摇杆选择，按下 RS 执行，按下 LS 返回。',
                        fg=MUTED, size=12, justify='left')
        guidance.pack(fill='x', pady=(5, 0))
        bind_wrap(guidance, profile.content, 4)

        columns = tk.Frame(shell.body, bg=BG)
        columns.pack(fill='both', expand=True)
        columns.columnconfigure(0, weight=6, minsize=350)
        columns.columnconfigure(1, weight=4, minsize=230)
        columns.rowconfigure(0, weight=1)

        inventory = Panel(columns, '可用动作', AMBER, 'bars')
        inventory.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        self.search = field(inventory.content, self.query, width=24)
        self.search.pack(fill='x', pady=(0, 6), ipady=4)
        hint = text(inventory.content, '搜索功能名称、分组或键盘快捷键', fg=MUTED, size=12)
        hint.pack(fill='x', pady=(0, 5))
        self.results = Catalogue(inventory.content, self.select, rows=ROW_COUNT, detail_width=144)
        self.results.pack(fill='both', expand=True)

        side = Panel(columns, '双键直达', AMBER, 'flag')
        side.grid(row=0, column=1, sticky='nsew')
        name = text(side.content, textvariable=self.display, fg=INK, size=16, bold=True, justify='left')
        name.pack(fill='x', pady=(0, 4))
        bind_wrap(name, side.content, 4)
        summary = text(side.content, textvariable=self.summary, fg=MUTED, size=12, justify='left')
        summary.pack(fill='x', pady=(0, 9))
        bind_wrap(summary, side.content, 4)
        pick = tk.Frame(side.content, bg=PANEL)
        pick.pack(fill='x')
        self.first_picker = self.choice(pick, self.first, ('', *BUTTONS), width=7)
        self.first_picker.pack(side='left')
        text(pick, '+', fg=GOLD, bold=True).pack(side='left', padx=4)
        self.second_picker = self.choice(pick, self.second, ('', *BUTTONS), width=7)
        self.second_picker.pack(side='left')
        self.first_picker.bind('<<ComboboxSelected>>', lambda _: self.binding_hint())
        self.second_picker.bind('<<ComboboxSelected>>', lambda _: self.binding_hint())

        controls = tk.Frame(side.content, bg=PANEL)
        controls.pack(fill='x', pady=(8, 4))
        self.record = action(controls, '录入按键', self.record_buttons, accent=AMBER)
        self.record.pack(side='left', padx=(0, 4))
        self.save_button = action(controls, '保存组合', self.apply, accent=AMBER, primary=True)
        self.save_button.pack(side='left')
        receipt = tk.Frame(side.content, bg=PANEL)
        receipt.pack(fill='x', pady=(0, 7))
        self.clear_button = action(receipt, '清除组合', self.clear, accent=AMBER)
        self.clear_button.pack(side='left', anchor='n', padx=(0, 6))
        self.feedback_text = feedback = text(receipt, textvariable=self.feedback, fg=GOLD, size=12, justify='left')
        feedback.pack(side='left', fill='both', expand=True)
        bind_wrap(feedback, feedback, 4)

        navigation = text(shell.actions, '软件前台  ·  方向键移动  ·  A 确认  ·  B 返回  ·  LB / RB 切焦点',
                          fg=MUTED, size=12, justify='left')
        navigation.pack(side='left', fill='x', expand=True)
        bind_wrap(navigation, shell.actions, 120)
        action(shell.actions, '关闭', dismiss, accent=AMBER).pack(side='right')
        top.bind('<Control-f>', lambda _: self.search.focus_set())
        top.bind('<Map>', self.mapped, add='+')
        top.bind('<Unmap>', self.stop, add='+')
        top.bind('<Destroy>', self.stop, add='+')
        self.query.trace_add('write', lambda *_: self.fill())
        when_opened(top, self.refresh, repeat=True)

    def resize_for_type(self, factor):
        height = min(round(520 + 360*max(0, factor-1)), max(500, self.top.winfo_screenheight()-80))
        self.top.minsize(720, height)

    def choice(self, parent, variable, values, *, width):
        field = ttk.Combobox(parent, textvariable=variable, values=values, width=width,
                             state='readonly', style='Crownwatch.TCombobox', font=face(13))
        theme(self.top, targets=(field,))
        return field

    def refresh(self):
        config = self.controller.preferences
        self.enabled.set(config['enabled'])
        self.slot.set(str(config['slot'] + 1))
        self.fill()
        if self._timer is None:
            self.tick()

    def mapped(self, event):
        if event.widget is self.top and not preparing(self.top):
            self.hwnd = C.windll.user32.GetAncestor(self.top.winfo_id(), 2)
            self.controller.editor_hwnd = self.hwnd

    def tick(self):
        self._timer = None
        self.status.set(tr(self.controller.status))
        set_enabled(self.record, self.controller.status == '手柄已连接' and bool(self._selected_key))
        if self._capture is not None:
            if self.controller.status != '手柄已连接':
                self.cancel_capture()
                self.feedback.set(tr('手柄已断开，录入已取消'))
            elif self.controller.capture_request is not self._capture:
                self.cancel_capture()
                self.feedback.set(tr('已离开录入窗口，录入已取消'))
            elif self.controller.captured_pair and self.controller.captured_pair[0] is self._capture:
                first, second = self.controller.captured_pair[1]
                self.first.set(first)
                self.second.set(second)
                self.cancel_capture()
                self.binding_hint()
        self._timer = self.top.after(180, self.tick)

    def stop(self, event):
        if event.widget is self.top:
            if self._timer is not None:
                self.top.after_cancel(self._timer)
                self._timer = None
            if self.controller.editor_hwnd == self.hwnd:
                self.controller.editor_hwnd = None
            self.cancel_capture()

    def change_profile(self):
        self.cancel_capture()
        config = dict(self.controller.preferences, enabled=bool(self.enabled.get()), slot=int(self.slot.get()) - 1)
        saved = self.controller.save(config)
        self.refresh()
        self.feedback.set(tr('已保存' if saved else '设置未保存，请重试'))

    def fill(self):
        query = self.query.get().casefold().split()
        bindings = self.controller.preferences['bindings']
        rows = [(item.key, tr(item.label), item.keyboard + '  ·  ' + (' + '.join(bindings[item.key]) if item.key in bindings else tr('菜单')),
                 GROUP_ART[item.group], AMBER)
                for item in self.controller.catalogue.values()
                if all(term in ' '.join((item.label, tr(item.label), item.group, tr(item.group), item.keyboard)).casefold()
                       for term in query)]
        self.results.set_rows(rows, self.results.selected(), empty='没有匹配的快捷操作')
        self.select()

    def select(self):
        self.cancel_capture()
        self._selected_key = self.results.selected()
        item = self.controller.catalogue.get(self._selected_key)
        self.display.set(tr(item.label) if item else tr('选择一个动作'))
        self.summary.set(f'{tr("键盘")} {item.keyboard}  ·  {tr(SCOPE_LABELS[item.scope])}' if item else '')
        first, second = self.controller.preferences['bindings'].get(self._selected_key, ('', ''))
        self.first.set(first)
        self.second.set(second)
        self.binding_hint()

    def cancel_capture(self):
        self._capture = None
        self.controller.capture_request = None
        self.controller.captured_pair = None

    def record_buttons(self):
        if not self._selected_key or self.controller.status != '手柄已连接':
            return
        self._capture = object()
        self.controller.captured_pair = None
        self.controller.capture_request = self._capture
        self.feedback.set(tr('松开手柄按键后，同时按下两个键'))

    def binding_hint(self):
        if self._capture is not None:
            self.cancel_capture()
        key = self._selected_key
        first, second = self.first.get(), self.second.get()
        mask = pair(first, second)
        bindings = self.controller.preferences['bindings']
        duplicate = next((item for item, names in bindings.items() if item != key and pair(*names) == mask), None)
        set_enabled(self.save_button, bool(key and mask and duplicate is None))
        set_enabled(self.clear_button, key in bindings)
        if duplicate:
            self.feedback.set(tr('已分配给 {0}').format(tr(self.controller.catalogue[duplicate].label)))
        elif first and second and not mask:
            reserved = BUTTONS[first] | BUTTONS[second] == MENU_BUTTONS
            self.feedback.set(tr('LS + RS 已用于打开快捷操作' if reserved else '请选择两个不同的按键'))
        elif key:
            self.feedback.set(tr('组合按键也会传给游戏，请避开常用的移动和投币键。'))
        else:
            self.feedback.set('')

    def apply(self):
        self.update_binding([self.first.get(), self.second.get()])

    def clear(self):
        self.update_binding(None)

    def update_binding(self, names):
        key = self._selected_key
        if not key:
            return
        config = self.controller.preferences
        assignments = dict(config['bindings'])
        if names is None:
            assignments.pop(key, None)
        else:
            mask = pair(*names)
            if not mask or any(other != key and pair(*old) == mask for other, old in assignments.items()):
                return
            assignments[key] = names
        if self.controller.save(dict(config, bindings=assignments)):
            self.fill()
            self.feedback.set(tr('已保存组合' if names is not None else '已清除组合，仍可通过快捷操作打开'))
        else:
            self.feedback.set(tr('设置未保存，请重试'))


class ControllerMenu:
    """The HUD-style menu leaves the active game or software window in focus."""
    def __init__(self, root, api):
        self.api = api
        self.top = top = tk.Toplevel(root, bg=BG)
        top._advisor_interactive = True;top._display_layer=True;top._controller_menu=self
        top.withdraw()
        top.overrideredirect(True)
        top.attributes('-alpha', 0.)
        top.title(tr('手柄快捷操作'))
        self.visible = False
        self.selection = None
        self._item = self._group = 0
        plate = tk.Frame(top, bg=PANEL, highlightbackground=GOLD, highlightthickness=1)
        plate.pack(fill='both', expand=True)
        header = tk.Frame(plate, bg=PANEL)
        header.pack(fill='x', padx=18, pady=(11, 4))
        text(header, '手柄快捷操作', fg=INK, size=21, bold=True, glyph='controls', art_color=GOLD).pack(side='left')
        self.page_caption = text(header, '', fg=GOLD, size=13, bold=True, padx=4)
        self.page_caption.pack(side='right')
        self.rows = []
        for _ in range(ROW_COUNT):
            line = tk.Frame(plate, bg=INSET)
            line.pack(fill='both', expand=True, padx=17, pady=2)
            detail = text(line, '', fg=MUTED, bg=INSET, size=12, padx=9)
            detail.pack(side='right', fill='y')
            caption = text(line, '', fg=INK, bg=INSET, size=14, justify='left', padx=9, pady=4)
            caption.pack(side='left', fill='both', expand=True)
            bind_wrap(caption, caption, 10)
            self.rows.append((line, caption, detail))
        self.reason = text(plate, '', fg=AMBER, size=12, justify='left')
        self.reason.pack(fill='x', padx=15, pady=(5, 2))
        bind_wrap(self.reason, plate, 36)
        hints = text(plate, '右摇杆  ↑↓ 选择  ←→ 换组  ·  RS 执行  ·  LS 返回',
                     fg=MUTED, size=12, justify='left')
        hints.pack(fill='x', padx=15, pady=(0, 8))
        self.groups = ()

    @property
    def selected(self):
        return self.groups[self._group][1][self._item]

    def show(self, rect, actions, bindings, reason):
        _, x, y, width, height = rect
        if width < 365 or height < 335:
            return False
        groups = defaultdict(list)
        for entry in actions:
            groups[entry.group].append(entry)
        self.groups = tuple(groups.items())
        if not self.groups:
            return False
        self.bindings = bindings
        self.unavailable = reason
        self._item = self._group = 0
        self.paint()
        self.top.update_idletasks()
        w, h = min(655, width - 16), min(max(330, 114+len(self.rows)*38), height - 14)
        left, top = x + (width-w)//2, y + (height-h)//2
        self.top.geometry(f'{w}x{h}{left:+d}{top:+d}')
        # The layered, click-through tool window cannot take foreground input.
        for mapped in (False, True):
            if mapped:
                self.top.deiconify()
                self.top.update_idletasks()
            hwnd = self.api.GetAncestor(self.top.winfo_id(), 2)
            style = self.api.GetWindowLongW(hwnd, -20)
            self.api.SetWindowLongW(hwnd, -20, style | 0x080800A0)
        self.api.SetWindowPos(hwnd, -1, left, top, w, h, 0x0210)
        self.top.attributes('-alpha', .98)
        self.visible = True
        return True

    def paint(self):
        group, actions = self.groups[self._group]
        first = self._item // ROW_COUNT * ROW_COUNT
        self.page_caption.configure(text=f'{tr(group)}  ·  {self._group+1}/{len(self.groups)}')
        for index, (line, caption, detail) in enumerate(self.rows):
            position = index + first
            selected = position == self._item
            label = shortcut = ''
            if position < len(actions):
                entry = actions[position]
                label = tr(entry.label)
                shortcut = ' + '.join(self.bindings.get(entry.key, ())) or entry.keyboard
            fill = '#483c26' if selected else INSET
            color = GOLD if selected else MUTED
            line.configure(bg=fill)
            caption.configure(text=label, fg=INK, bg=fill)
            detail.configure(text=shortcut, fg=color, bg=fill)
        self.show_reason(self.unavailable(self.selected))
        self.selection = self.selected

    def move(self, x, y):
        if x:
            self._group = (self._group + x) % len(self.groups)
            self._item = 0
        else:
            self._item = (self._item - y) % len(self.groups[self._group][1])
        self.paint()

    def show_reason(self, reason):
        self.reason.configure(text=tr(reason or '按下 RS 执行选中的操作'))
        if self.visible:self.top.update_idletasks()

    def hide(self):
        if self.visible:
            self.visible = False
            self.top.withdraw()
            self.top.attributes('-alpha', 0.)
