"""Crownwatch workspace layouts shared by software dialogs."""
import tkinter as tk
from tkinter import ttk

from .detail_widgets import Flow, RoundedRow, color_transition, show_art, watch
from .dialogs import assets, button, checkbutton, radiobutton
from .window_registry import when_opened
from .icon_motion import attach_icon
from .layout import (BG, PANEL, INSET, BUTTON, LINE, INK, MUTED, GOLD, GREEN, RED,
                      face, rgb_mix, text, bind_wrap)


def art_label(parent, symbol, color, size=22):
    art, _ = assets(parent)
    label = tk.Label(parent, bg=parent.cget('bg'), bd=0)
    show_art(label, art.icon(symbol, size, color))
    attach_icon(label, symbol, color, size)
    return label


def action(parent, caption, callback, *, accent=GOLD, symbol='', primary=False):
    widget = button(parent, text=caption, command=callback, fg=accent if primary else INK,
                    bg=rgb_mix(PANEL, accent, .24 if primary else .07),
                    activebackground=rgb_mix(PANEL, accent, .27), activeforeground=INK,
                    font=face(13, True), padx=12, pady=7, cursor='hand2')
    if symbol and not widget.cget('image'):
        art, _ = assets(parent)
        show_art(widget, art.icon(symbol, 18, accent))
        icon = attach_icon(widget, symbol, accent, 18)
        widget.configure(command=lambda: (icon.tap(), callback())[-1])
    return widget


class Shell:
    def __init__(self, top, title, accent=GOLD, symbol='panels', subtitle='', *, compact=False):
        self.top, self.accent = top, accent
        self.art, self.motion = assets(top)
        top._crownwatch_accent = accent
        top._initial_text_fit_done = True
        top._crownwatch_workspace = self
        top.configure(bg=BG)
        self.mast = tk.Frame(top, bg='#151827', highlightbackground=rgb_mix(LINE, accent, .5), highlightthickness=1)
        self.mast.pack(fill='x', padx=16, pady=(9 if compact else 14, 0))
        tk.Frame(self.mast, bg=accent, width=3).pack(side='left', fill='y')
        brand = tk.Frame(self.mast, bg=self.mast.cget('bg'))
        brand.pack(fill='x', padx=12 if compact else 15, pady=(6,6) if compact else (10,5))
        version = getattr(top._root(), '_crownwatch_ui', None)
        self.version = text(brand, getattr(version, 'version', ''), fg=MUTED, size=12)
        self.scope = tk.Frame(brand, bg=brand.cget('bg'))
        self.scope.pack(side='right')
        if compact:
            line = brand
        else:
            art_label(brand, 'castle', GOLD, 18).pack(side='left', padx=(0, 7))
            text(brand, 'Crownwatch', fg=GOLD, size=13, bold=True).pack(side='left')
            self.version.pack(side='left', padx=10)
            line = tk.Frame(self.mast, bg=self.mast.cget('bg'))
            line.pack(fill='x', padx=15, pady=(0, 11))
        art_label(line, symbol, accent, 23 if compact else 29).pack(side='left', padx=(0, 9))
        self.title = text(line, title, fg=INK, size=19 if compact else 23, bold=True)
        self.title.pack(side='left')
        self.subtitle = text(line, subtitle, fg=MUTED, size=12)
        if not compact or subtitle:
            self.subtitle.pack(side='left', padx=14)
        self.navigation = tk.Frame(top, bg=BG)
        if not compact:
            self.navigation.pack(fill='x', padx=16, pady=(9, 0))
        self.footer = tk.Frame(top, bg=rgb_mix(PANEL, accent, .025), highlightbackground=LINE, highlightthickness=1)
        self.footer.pack(side='bottom', fill='x', padx=16, pady=(4,6) if compact else (10,14))
        self.footer_notice = tk.Frame(self.footer, bg=self.footer.cget('bg'))
        if not compact:
            self.footer_notice.pack(fill='x', padx=12, pady=(7, 0))
        self.actions = tk.Frame(self.footer, bg=self.footer.cget('bg'))
        self.actions.pack(fill='x', padx=10 if compact else 12, pady=(4,4) if compact else (4,9))
        self.body = tk.Frame(top, bg=BG)
        self.body.pack(fill='both', expand=True, padx=16, pady=(7 if compact else 10,0))
        self._animate_open()
        ui = getattr(top._root(), '_crownwatch_ui', None)
        if ui is not None and hasattr(ui,'appearance'):
            ui.appearance.register(top)
        if ui is not None and hasattr(ui, 'scaler'):
            def apply_scale():
                top._software_scale_job = None
                if top.winfo_exists():ui.scaler.apply(top)
            top._software_scale_job = top.after_idle(apply_scale)
            def scale_cleanup(event):
                if event.widget is top and top._software_scale_job is not None:
                    top.after_cancel(top._software_scale_job);top._software_scale_job=None
            top.bind('<Destroy>',scale_cleanup,add='+')

    def _animate_open(self):
        line = tk.Canvas(self.mast, bg=self.mast.cget('bg'), height=2, highlightthickness=0, bd=0)
        line.pack(fill='x')
        marker = line.create_rectangle(0, 0, 0, 2, fill=self.accent, outline='')
        def paint(progress):
            if line.winfo_exists():
                line.coords(marker, 0, 0, max(1, line.winfo_width()) * progress, 2)
        def opened():
            self.motion.animate(('workspace', self.top),260,paint)
        when_opened(self.top,opened)
        self.top.bind('<Destroy>', lambda event: self.motion.cancel(('workspace', self.top))
                      if event.widget is self.top else None, add='+')

    def badge(self, caption='', *, variable=None, color=None):
        color = color or self.accent
        options = dict(textvariable=variable) if variable is not None else dict(value=caption)
        widget = text(self.scope, fg=color, bg=rgb_mix(PANEL, color, .14) if caption or variable is not None else self.scope.cget('bg'), size=12, bold=True,
                      padx=8, pady=3, **options)
        widget.pack(side='right', padx=(5, 0))
        return widget


class Tabs(Flow):
    def __init__(self, parent, entries, command, accent=GOLD, *, refresh_on_text_change=False):
        super().__init__(parent, gap=5, refresh_on_text_change=refresh_on_text_change)
        self.accent, self.buttons, self.symbols = accent, {}, {}
        self.command, self.selected = command, None
        for key, label, symbol in entries:
            item = action(self, label, lambda name=key: self.command(name), accent=accent, symbol=symbol)
            self.add(item)
            self.buttons[key] = item

    def select(self, key):
        previous = self.selected
        self.selected = key
        _, motion = assets(self)
        for name, item in self.buttons.items():
            if name not in (key, previous) and previous is not None:
                continue
            active = name == key
            fill = rgb_mix(PANEL, self.accent, .23 if active else .035)
            item.configure(fg=self.accent if active else MUTED,
                           highlightbackground=self.accent if active else rgb_mix(LINE, self.accent, .28))
            icon = getattr(item, '_review_icon', None)
            if icon is not None:
                icon.select(active, animate=previous is not None)
            if item.winfo_viewable() and previous is not None:
                color_transition(motion, item, fill)
            else:
                item.configure(bg=fill)


class Panel(tk.Frame):
    def __init__(self, parent, title, accent=GOLD, symbol='panels', *, suffix=''):
        surface = rgb_mix(PANEL, accent, .025)
        super().__init__(parent, bg=surface, highlightbackground=rgb_mix(LINE, accent, .40), highlightthickness=1)
        self._crownwatch_accent = accent
        self.header = tk.Frame(self, bg=rgb_mix(PANEL, accent, .065))
        self.header.pack(fill='x')
        tk.Frame(self.header, bg=accent, width=3).pack(side='left', fill='y')
        self.header_art=art_label(self.header, symbol, accent, 19)
        self.header_art.pack(side='left', padx=(9, 7), pady=7)
        text(self.header, title, fg=accent, size=15, bold=True).pack(side='left', pady=7)
        self.caption = text(self.header, suffix, fg=MUTED, size=12)
        self.caption.pack(side='right', padx=11)
        self.content = tk.Frame(self, bg=surface)
        self.content.pack(fill='both', expand=True, padx=12, pady=10)


def setting(parent, title, variable, command, accent, symbol='controls', subtitle=''):
    fill = rgb_mix(parent.cget('bg'), accent, .045)
    row = RoundedRow(parent, fill, rgb_mix(LINE, accent, .30))
    row.pack(fill='x', pady=(0, 8))
    frame = row.content
    art_label(frame, symbol, accent, 23).pack(side='left', padx=(1, 10))
    copy = tk.Frame(frame, bg=fill)
    copy.pack(side='left', fill='x', expand=True, pady=5)
    heading = text(copy, title, fg=INK, size=15, bold=True, justify='left', wraplength=185)
    heading.pack(fill='x', anchor='w')
    bind_wrap(heading, copy, 0)
    if subtitle:
        description = text(copy, subtitle, fg=MUTED, size=12, justify='left')
        description.pack(fill='x', pady=(2, 0))
        bind_wrap(description, copy, 6)
    control = checkbutton(frame, text='', variable=variable, command=command,
                          bg=fill, fg=accent, font=face(13, True), padx=9, pady=6)
    control.pack(side='right', padx=(12, 2), pady=7)
    def state(*_):
        control.configure(text='已开启' if variable.get() else '已关闭')
        row.itemconfigure(row.surface, outline=accent if variable.get() else rgb_mix(LINE, accent, .30))
        row.itemconfigure(row.indicator, state='normal' if variable.get() else 'hidden', fill=accent)
    watch(variable, control, state)
    state()
    row.fit()
    return row, control


def choice(parent, variable, values, command=None, *, width=10, accent=GOLD):
    ui = getattr(parent._root(), '_crownwatch_ui', None)
    if ui is not None:
        return ui.choices(parent, variable, values, command, accent=accent, width=width)
    from .dialogs import menubutton
    art, _ = assets(parent)
    widget = menubutton(parent, textvariable=variable, bg=BUTTON, fg=INK,
                        font=face(13), padx=8, pady=5, indicatoron=False, cursor='hand2')
    menu = tk.Menu(widget, tearoff=False, bg=BUTTON, fg=INK,
                   activebackground=rgb_mix(PANEL, accent, .25), activeforeground=accent,
                   font=face(13))
    for value in values:
        menu.add_radiobutton(label=str(value), value=str(value), variable=variable, command=command)
    widget.configure(menu=menu)
    return widget


def field(parent, title, variable, *, accent=GOLD):
    text(parent, title, fg=MUTED, size=12).pack(anchor='w', pady=(0, 5))
    widget = tk.Entry(parent, textvariable=variable, bg=INSET, fg=INK, insertbackground=accent,
                      font=face(14), relief='flat', bd=0, highlightthickness=1,
                      highlightbackground=LINE, highlightcolor=accent)
    widget.pack(fill='x', ipady=8)
    return widget


class ScrollArea:
    """Measured local scroll surface with finite wheel transitions."""
    def __init__(self, parent, *, accent=GOLD):
        self.host = tk.Frame(parent, bg=parent.cget('bg'))
        self.host.pack(fill='both', expand=True)
        self.art, self.motion = assets(parent)
        self.canvas = tk.Canvas(self.host, bg=parent.cget('bg'), highlightthickness=0, bd=0,
                                yscrollincrement=1)
        self.bar = ttk.Scrollbar(self.host, orient='vertical', command=self.canvas.yview,
                                  style='Crownwatch.Vertical.TScrollbar')
        self.bar.pack(side='right', fill='y', padx=(7, 0))
        self.canvas.pack(side='left', fill='both', expand=True)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.body = tk.Frame(self.canvas, bg=parent.cget('bg'))
        self.item = self.canvas.create_window(0, 0, window=self.body, anchor='nw')
        self.body.bind('<Configure>', self.fit, add='+')
        self.canvas.bind('<Configure>', self.resize)
        self.target = None
        self.top = parent.winfo_toplevel()
        self.top.bind('<MouseWheel>', self.wheel, add='+')
        self.host.bind('<Destroy>', self.cleanup, add='+')

    def fit(self, _=None):
        self.canvas.configure(scrollregion=self.canvas.bbox(self.item))

    def resize(self, event):
        self.canvas.itemconfigure(self.item, width=max(1, event.width))
        self.fit()

    def wheel(self, event):
        parent = event.widget
        if isinstance(parent, (tk.Text, tk.Listbox, tk.Entry)):
            return
        while parent is not None and parent is not self.host:
            parent = parent.master
        if parent is None:
            return
        height = max(1, self.body.winfo_reqheight())
        limit = max(0, height - self.canvas.winfo_height())
        if not limit:
            return 'break'
        current = self.canvas.canvasy(0)
        end = min(limit, max(0, (self.target if self.target is not None else current) - event.delta / 120 * 84))
        self.target = end
        def paint(progress):
            if self.canvas.winfo_exists():
                self.canvas.yview_moveto((current + (end-current)*progress) / height)
        self.motion.animate(('dialog-scroll', self), 155, paint, lambda: setattr(self, 'target', None))
        return 'break'

    def cleanup(self, event):
        if event.widget is self.host:
            self.motion.cancel(('dialog-scroll', self))


def empty(parent, title, symbol='archive', accent=GOLD, detail=''):
    box = tk.Frame(parent, bg=parent.cget('bg'))
    box.pack(fill='both', expand=True, pady=20)
    art_label(box, symbol, rgb_mix(MUTED, accent, .30), 33).pack(pady=(0, 9))
    text(box, title, fg=INK, size=15, bold=True, anchor='center').pack(fill='x')
    if detail:
        copy = text(box, detail, fg=MUTED, size=12, anchor='center', justify='center')
        copy.pack(fill='x', pady=(6, 0))
        bind_wrap(copy, box, 16)
    return box
