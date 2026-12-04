"""Shared modal presentation. Commands, variables and widget data stay native."""
import tkinter as tk
from tkinter import ttk

from .detail_widgets import (Motion, OutlinedButton, OutlinedCheckbutton, OutlinedMenubutton,
                             OutlinedRadiobutton, caption_parts, control_border, hover_feedback, show_art)
from .icon_motion import attach_icon
from .layout import (AMBER, BG, BLUE, BUTTON, GOLD, GREEN, INK, LINE, MAP, MUTED, PANEL,
                      RED, TEAL, VIOLET, face, rgb_mix)
from .sprite_art import CaptionArt, split_hotkey


COLORS = {
    '#151d21': BG, '#1c272d': PANEL, '#243138': BUTTON, '#35464c': LINE,
    '#9baeb5': MUTED, '#3a484c': BUTTON, '#35434a': BUTTON,
    '#171d23': BG, '#222a32': PANEL, '#e6e8e8': INK, '#dcc28a': GOLD, '#98a6af': MUTED,
    '#2b383d': BUTTON, '#38474d': BUTTON, '#131517': BG, '#1d2023': PANEL, '#303134': BUTTON,
    '#f2c66d': GOLD, '#f1e9d8': INK, '#a9adb0': MUTED,
    '#12131a': BG, '#151a1b': BG, '#151722': BG, '#161b1e': BG,
    '#1a1c29': PANEL, '#181a26': PANEL, '#20292a': PANEL, '#182124': PANEL,
    '#25293b': BUTTON, '#232736': BUTTON, '#283447': BUTTON, '#263344': BUTTON,
    '#2a2d40': LINE, '#2c2e42': LINE, '#374151': LINE,
    '#e8e5da': INK, '#e4e6df': INK, '#e2e8f0': INK, '#e4e6e7': INK,
    '#94a3b8': MUTED, '#91a1b2': MUTED, '#a2b0aa': MUTED,
    '#f5c86a': GOLD, '#f5dca7': GOLD, '#d6b879': GOLD, '#fbbf24': GOLD,
    '#77c99a': GREEN, '#86efac': GREEN, '#ee8583': RED, '#60a5fa': BLUE,
}


def accent(parent):
    current = parent
    while current is not None:
        if hasattr(current, '_crownwatch_accent'):
            return current._crownwatch_accent
        current = current.master
    title = parent.winfo_toplevel().title()
    for words, color in ((('反馈', 'Feedback', '评价'), TEAL), (('记忆', 'Memory'), VIOLET),
                         (('档案', 'Archive', '驻军'), AMBER), (('布局', 'Layout'), MAP),
                         (('故障', 'Troubleshooting', '诊断'), GOLD), (('轮盘', 'Wheel'), BLUE)):
        if any(word in title for word in words):
            return color
    return GOLD


def assets(parent):
    root = parent._root()
    if not hasattr(root, '_review_motion'):
        root._review_motion = Motion(root)
    if not hasattr(root, '_review_icons'):
        root._review_icons = CaptionArt(root)
    if not hasattr(root, '_review_viewport'):
        root._review_viewport = root
    return root._review_icons, root._review_motion


class Geometry:
    """Keep the native geometry API available around the rounded rim."""
    def pack_forget(self):
        return self._rim.pack_forget()

    forget = pack_forget

    def grid_forget(self):
        return self._rim.grid_forget()

    def grid_remove(self):
        return self._rim.grid_remove()

    def place_forget(self):
        return self._rim.place_forget()

    def pack_info(self):
        return self._rim.pack_info()

    def grid_info(self):
        return self._rim.grid_info()

    def place_info(self):
        return self._rim.place_info()

    def pack_configure(self, *args, **kwargs):
        return self._rim.pack_configure(*args, **kwargs)

    def grid_configure(self, *args, **kwargs):
        return self._rim.grid_configure(*args, **kwargs)

    def place_configure(self, *args, **kwargs):
        return self._rim.place_configure(*args, **kwargs)

    def winfo_manager(self):
        return self._rim.winfo_manager()

    def configure(self, cnf=None, **options):
        def colors(values):
            result = dict(values)
            for key in ('bg', 'background', 'fg', 'foreground', 'activebackground', 'activeforeground', 'selectcolor'):
                if key in result:
                    result[key] = COLORS.get(str(result[key]).lower(), result[key])
            return result
        if isinstance(cnf, dict):
            cnf = colors(cnf)
        return super().configure(cnf, **colors(options))

    config = configure


class Button(Geometry, OutlinedButton):
    pass


class Checkbutton(Geometry, OutlinedCheckbutton):
    pass


class Radiobutton(Geometry, OutlinedRadiobutton):
    pass


class Menubutton(Geometry, OutlinedMenubutton):
    pass


def create(kind, parent, options):
    art, motion = assets(parent)
    tone = accent(parent)
    options = dict(options)
    for key in ('bg', 'background', 'fg', 'foreground', 'activebackground', 'activeforeground', 'selectcolor'):
        if key in options:
            options[key] = COLORS.get(str(options[key]).lower(), options[key])
    options.setdefault('bg', rgb_mix(PANEL, tone, .08))
    options.setdefault('fg', INK)
    options.setdefault('font', face(13, kind is Button))
    options.update(highlightbackground=rgb_mix(LINE, tone, .42), highlightcolor=tone,
                   relief='flat', bd=0)
    options.pop('borderwidth', None)
    mark, caption = caption_parts(str(options.get('text', '')))
    caption, hotkey = split_hotkey(caption)
    options['text'] = caption
    if kind in (Checkbutton, Radiobutton):
        options['indicatoron'] = False
        options.setdefault('selectcolor', rgb_mix(PANEL, tone, .23))
    if kind is not Menubutton:
        options.pop('width', None)
    widget = kind(parent, **options)
    widget._crownwatch_styled = True
    if kind in (Checkbutton, Radiobutton):
        variable = str(widget.cget('variable'))
        selected_value = widget.cget('onvalue' if kind is Checkbutton else 'value')
        off = art.state(MUTED, False, mark, hotkey)
        on = art.state(tone, True, mark, hotkey)
        show_art(widget, off)
        icon = attach_icon(widget, mark or 'ring', tone, 18 if mark else 12)

        def paint(animate):
            selected = str(widget.getvar(variable)) == str(selected_value)
            if icon.selection == selected:
                return
            control_border(motion, widget, tone if selected else rgb_mix(LINE, tone, .42))
            widget.configure(fg=INK if selected else MUTED)
            icon.select(selected, on if selected else off, animate=animate)
        callback = widget.register(lambda *_: paint(True))
        widget.tk.call('trace', 'add', 'variable', variable, 'write', callback)

        def cleanup(event):
            if event.widget is widget:
                widget.tk.call('trace', 'remove', 'variable', variable, 'write', callback)
        widget.bind('<Destroy>', cleanup, add='+')
        paint(False)
    elif (mark or hotkey) and not widget.cget('image'):
        show_art(widget, art.icon(mark, color=tone, hotkey=hotkey))
        icon = attach_icon(widget, mark or 'badge', tone, 17 if mark else None)
        widget.bind('<ButtonRelease-1>', lambda _: icon.tap(), add='+')
        widget.bind('<KeyPress-space>', lambda _: icon.tap(), add='+')
    hover_feedback(motion, widget, tone)
    return widget


def button(parent, **options):
    return create(Button, parent, options)


def checkbutton(parent, **options):
    return create(Checkbutton, parent, options)


def radiobutton(parent, **options):
    return create(Radiobutton, parent, options)


def menubutton(parent, **options):
    return create(Menubutton, parent, options)


def panel_button(parent, label, command, *, primary=False):
    tone = accent(parent)
    return button(parent, text=label, command=command,
                  bg=rgb_mix(PANEL, tone, .24 if primary else .09), fg=tone if primary else INK,
                  padx=11, pady=6, cursor='hand2')


def theme(top, *, targets=None):
    """Style a newly opened software dialog and subsequently created rows."""
    if not top.winfo_exists():
        return
    tone = accent(top)
    prefix = 'Crownwatch' + tone.removeprefix('#')
    style = ttk.Style(top)
    style.configure(prefix+'.Treeview', background=PANEL, fieldbackground=PANEL, foreground=INK,
                    font=face(13), rowheight=29, borderwidth=0)
    style.configure(prefix+'.Treeview.Heading', background=BUTTON, foreground=tone,
                    font=face(13, True), relief='flat')
    style.map(prefix+'.Treeview', background=[('selected', rgb_mix(PANEL, tone, .30))],
              foreground=[('selected', INK)])
    style.configure(prefix+'.TNotebook', background=BG, borderwidth=0)
    style.configure(prefix+'.TNotebook.Tab', background=PANEL, foreground=MUTED, padding=(12, 7), font=face(13, True))
    style.map(prefix+'.TNotebook.Tab', background=[('selected', rgb_mix(PANEL, tone, .22))],
              foreground=[('selected', tone)])
    style.configure('Crownwatch.Vertical.TScrollbar', background='#364867', troughcolor=BG,
                    bordercolor=BG, arrowcolor=MUTED, lightcolor='#364867', darkcolor='#364867', arrowsize=13)
    style.configure('Crownwatch.TCombobox', fieldbackground=BUTTON, background=BUTTON, foreground=INK,
                    arrowcolor=MUTED, bordercolor=LINE, font=face(13))
    style.map('Crownwatch.TCombobox', fieldbackground=[('readonly', BUTTON)],
              foreground=[('readonly', INK)], selectbackground=[('readonly', BUTTON)],
              selectforeground=[('readonly', INK)])

    def visit(widget):
        if not widget.winfo_exists():return
        if not getattr(widget, '_crownwatch_palette', False):
            widget._crownwatch_palette = True
            options = {}
            keys = widget.keys()
            for key in ('bg', 'fg', 'insertbackground', 'selectbackground', 'highlightbackground', 'troughcolor'):
                if key in keys:
                    value = str(widget.cget(key))
                    replacement = COLORS.get(value.lower())
                    if replacement and replacement != value:
                        options[key] = replacement
            if options:
                widget.configure(**options)
            if isinstance(widget, ttk.Treeview):
                widget.configure(style=prefix+'.Treeview')
            if isinstance(widget, ttk.Notebook):
                widget.configure(style=prefix+'.TNotebook')
            if isinstance(widget, ttk.Scrollbar) and str(widget.cget('orient')) == 'vertical':
                widget.configure(style='Crownwatch.Vertical.TScrollbar')
            if isinstance(widget, ttk.Combobox):
                widget.configure(style='Crownwatch.TCombobox')
        if targets is None:
            for child in widget.winfo_children():
                if not isinstance(child, tk.Toplevel):
                    visit(child)
    if targets is None:visit(top)
    else:
        for widget in targets:visit(widget)
