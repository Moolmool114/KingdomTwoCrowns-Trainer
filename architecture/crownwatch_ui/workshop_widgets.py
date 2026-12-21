"""Native controls shared by the workshop catalogues."""
import cwmodel as tk
from cwmodel import ttk

from .detail_widgets import Flow, hover_tip, watch
from .dialogs import assets, theme
from .layout import BUTTON, GOLD, INK, INSET, LINE, LOW, MUTED, PANEL, action, face, rgb_mix, text
from .text_entry import clear_affordance


def generation(game):
    return (game.pid, getattr(game, '_process_generation', 0), getattr(game, '_scene_generation', 0),
            getattr(game, '_feature_epoch', 0))


def operation_busy(owner):
    return (owner._play_pending or owner._workshop_pending or owner.author_write_busy()
            or getattr(owner, 'wallet_mode_pending', lambda: False)()
            or any(getattr(owner, key, False) for key in ('_memory_busy', '_memory_sampling_paused',
                   '_demolition_busy', '_remote_pending', '_resource_pending', '_capacity_preparing',
                   '_treasury_preparing')))


def active_catalogue(owner, name):
    if not owner.devtool_sections[name].winfo_viewable():
        return False
    ui = getattr(owner, '_crownwatch_ui', None)
    if ui is None:
        return True
    page = ui.page
    return page is not None and page.key == 'devtools' and page.selected_section == name and page.sections[name]['opened']


def editor_columns(parent):
    """Use the same seam for the catalogue and its detail area in both tools."""
    columns = tk.Frame(parent, bg=parent.cget('bg'))
    columns.pack(fill='x')
    columns.columnconfigure(0, weight=2, uniform='workshop')
    columns.columnconfigure(1, weight=3, uniform='workshop')
    catalogue = tk.Frame(columns, bg=INSET)
    details = tk.Frame(columns, bg=parent.cget('bg'))
    catalogue.grid(row=0, column=0, sticky='new', padx=(0, 5))
    details.grid(row=0, column=1, sticky='new', padx=(5, 0))
    stacked = False

    def resize(event):
        nonlocal stacked
        narrow = event.width < 670
        if narrow == stacked:
            return
        stacked = narrow
        columns.columnconfigure(1, weight=0 if narrow else 3, uniform='' if narrow else 'workshop')
        catalogue.grid_configure(padx=0 if narrow else (0, 5))
        details.grid_configure(row=1 if narrow else 0, column=0 if narrow else 1,
                               padx=0 if narrow else (5, 0), pady=(10, 0) if narrow else 0)

    columns.bind('<Configure>', resize)
    return catalogue, details


def compact_action(parent, label, command, *, accent=None, glyph='', pad=8):
    return action(parent, label, command, accent=accent, glyph=glyph, pad=pad, height=4)


def set_enabled(widget, enabled):
    state = 'normal' if enabled else 'disabled'
    if str(widget.cget('state')) != state:
        widget.configure(state=state)


def set_caption(widget, caption):
    if widget.cget('text') != caption:
        widget.configure(text=caption)


def field(parent, variable, *, width=7, justify='left'):
    return tk.Entry(parent, textvariable=variable, width=width, justify=justify, font=face(14),
                    bg=INSET, fg=INK, insertbackground=GOLD, selectbackground=BUTTON,
                    selectforeground=INK, disabledbackground=PANEL, disabledforeground=LOW,
                    highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD,
                    relief='flat', bd=0)


def catalogue_header(parent, title, query, reload_text, reload):
    toolbar = tk.Frame(parent, bg=parent.cget('bg'))
    toolbar.pack(fill='x', padx=9, pady=(7, 5))
    refresh = compact_action(toolbar, reload_text, reload, glyph='cycle', pad=6)
    refresh.pack(side='right', padx=(6, 0))
    search = tk.Frame(toolbar, bg=INSET)
    search.pack(side='left', fill='x', expand=True)
    entry = field(search, query)
    icon = text(search, '', glyph='search', fg=MUTED, padx=4)
    icon.pack(side='left')
    icon.bind('<Button-1>', lambda _: entry.focus_set())
    clear_affordance(search, entry, query, background=INSET, foreground=INK, font=face(15))
    entry.pack(side='left', fill='x', expand=True, ipady=4)
    hint = text(search, title, fg=MUTED, size=13, bg=INSET)

    def hint_state(*_):
        if query.get() or entry.focus_get() == entry:
            hint.place_forget()
        else:
            hint.place(in_=entry, x=4, rely=.5, anchor='w')

    hint.bind('<Button-1>', lambda _: entry.focus_set())
    entry.bind('<FocusIn>', hint_state, add='+')
    entry.bind('<FocusOut>', hint_state, add='+')
    entry.bind('<Escape>', lambda _: query.set('') or 'break')
    watch(query, entry, hint_state)
    hint_state()
    return entry, refresh


def tabs(parent, variable, choices):
    strip = Flow(parent, gap=3, refresh_on_text_change=True)
    strip.pack(fill='x', padx=9, pady=(0, 5))
    buttons = {}
    for value, label in choices:
        button = compact_action(strip, label, lambda key=value: variable.set(key), pad=6)
        strip.add(button)
        buttons[value] = button

    def select(*_):
        chosen = variable.get()
        strip.selected, strip.buttons = chosen, buttons
        for key, button in buttons.items():
            on = key == chosen
            button.configure(bg=rgb_mix(PANEL, GOLD, .21) if on else parent.cget('bg'),
                             fg=GOLD if on else MUTED)

    watch(variable, strip, select)
    select()
    return buttons


class Catalogue(tk.Frame):
    """An accessible native list with stable row keys and the approved sprite art."""

    STYLE = 'Crownwatch.Workshop.Treeview'

    def __init__(self, parent, chosen, *, rows=5, detail_width=80, fixed_width=False):
        super().__init__(parent, bg=INSET, highlightbackground=LINE, highlightcolor=GOLD, highlightthickness=1)
        self._data = ()
        self._stored = {}
        self._visible = set()
        self._icons = {}
        self._rows = rows
        self._selected = ''
        self._detail_width = detail_width
        self._text_scale = None
        self.on_relayout = None
        art, _ = assets(parent)
        self._art = art
        style = ttk.Style(self)
        style.configure(self.STYLE, background=INSET, fieldbackground=INSET, foreground=INK,
                        font=face(14), rowheight=30, borderwidth=0, relief='flat', indent=0)
        style.map(self.STYLE, background=[('selected', rgb_mix(PANEL, GOLD, .22))],
                  foreground=[('selected', INK)])
        style.layout(self.STYLE, [('Treeview.treearea', {'sticky': 'nswe'})])
        self.tree = ttk.Treeview(self, columns=('detail',), show='tree', selectmode='browse',
                                 style=self.STYLE, height=rows, takefocus=True)
        self.tree.column('#0', width=155, minwidth=96, stretch=True)
        self.tree.column('detail', width=detail_width, minwidth=detail_width, stretch=False, anchor='e')
        self.columnconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(self, orient='vertical', style='Crownwatch.Vertical.TScrollbar',
                               command=self.tree.yview, takefocus=False)
        theme(self.winfo_toplevel(), targets=(scroll,))
        scroll.grid(row=0, column=1, sticky='ns')
        if fixed_width:
            self.columnconfigure(1, minsize=scroll.winfo_reqwidth())
        scroll.grid_remove()

        def update_scroll(first, last):
            scroll.set(first, last)
            if float(last)-float(first) > .999:
                scroll.grid_remove()
            elif not scroll.winfo_manager():
                scroll.grid()

        self.tree.configure(yscrollcommand=update_scroll)
        self._empty = text(self, '', fg=MUTED, size=13, bg=INSET, justify='left')
        self.tree.bind('<<TreeviewSelect>>', lambda _: self._selection_event(chosen))
        self.tree.bind('<FocusIn>', lambda _: self._focus_color(True))
        self.tree.bind('<FocusOut>', lambda _: self._focus_color(False))
        self.tree.bind('<ButtonRelease-1>', self._focus_row, add='+')
        self.tree.bind('<Return>', lambda _: chosen() or 'break')
        self.request_text_layout()

    def request_text_layout(self):
        scale = getattr(self._root(), '_software_text_scale_factor', 1.)
        if scale != self._text_scale:
            self._text_scale = scale
            ttk.Style(self).configure(self.STYLE, font=face(round(14*scale)), rowheight=round(30*scale))
            width = round(self._detail_width*min(scale, 1.5))
            self.tree.column('detail', width=width, minwidth=width)
            self._icons.clear()
            for key, _, _, glyph, color in self._stored.values():
                self.tree.item(key, image=self._image(glyph, color))
        if self.on_relayout is not None:
            self.on_relayout()

    def _image(self, glyph, color):
        image_key = glyph, color
        if image_key not in self._icons:
            self._icons[image_key] = self._art.icon(glyph, 18, color)
        return self._icons[image_key]

    def _focus_color(self, focused):
        self.configure(highlightbackground=GOLD if focused else LINE)

    def _focus_row(self, event):
        if self.tree.identify_row(event.y):
            self.tree.focus_set()

    def _selection_event(self, chosen):
        selected = self.selected()
        if selected != self._selected:
            self._selected = selected
            chosen()

    def selected(self):
        return next(iter(self.tree.selection()), '')

    def select(self, key, *, reveal=True):
        if key in self._visible:
            if self.selected() != key:
                self.tree.selection_set(key)
            self.tree.focus(key)
            if reveal:
                self.tree.see(key)
        elif self.tree.selection():
            self.tree.selection_remove(*self.tree.selection())
        self._selected = self.selected()

    def set_rows(self, rows, key='', *, empty='', first=True, compact=False, retain=()):
        content = tuple(rows)
        previous = self.selected()
        changed = content != self._data
        position = self.tree.yview()[0] if changed else 0.
        stored = self._stored
        visible = {row[0] for row in content} if changed else self._visible
        removed = stored.keys() - visible.union(retain)
        if removed:
            self.tree.delete(*removed)
            for row_id in removed:
                stored.pop(row_id)
        if changed:
            keys = tuple(row[0] for row in content)
            for row in content:
                row_id, title, meta, glyph, color = row
                if stored.get(row_id) == row:
                    continue
                options = dict(text=title, values=(meta+' ',), image=self._image(glyph, color))
                if row_id in stored:
                    self.tree.item(row_id, **options)
                else:
                    self.tree.insert('', 'end', row_id, **options)
                stored[row_id] = row
            if keys != self.tree.get_children():
                # Tcl detaches filtered rows by ID, keeping their art and text available.
                self.tree.set_children('', *keys)
            self._data = content
            self._visible = visible
            if previous and previous == key:
                self.tree.yview_moveto(position)
        selected = key if key in visible else content[0][0] if first and content else ''
        if changed or selected != previous:
            self.select(selected)
        height = max(1, min(self._rows, len(content))) if compact else self._rows
        if int(self.tree.cget('height')) != height:
            self.tree.configure(height=height)
        if content:
            self._empty.place_forget()
        else:
            self._empty.configure(text=empty)
            self._empty.place(relx=.5, rely=.5, anchor='center')

    def enable_search_keys(self, entry):
        def browse(_):
            if self.selected():
                self.tree.focus_set()
                return 'break'
        entry.bind('<Down>', browse)
        entry.bind('<Return>', browse)


class Quantity(tk.Frame):
    def __init__(self, parent, variable, maximum, *, width=4):
        super().__init__(parent, bg=parent.cget('bg'))
        self.variable, self.maximum, self.allowed = variable, maximum, True
        self.minimum = 1
        self.minus = compact_action(self, '−', lambda: self.bump(-1), pad=5)
        self.entry = field(self, variable, width=width, justify='center')
        self.plus = compact_action(self, '+', lambda: self.bump(1), pad=5)
        self.minus.pack(side='left')
        self.entry.pack(side='left', fill='y', padx=2)
        self.plus.pack(side='left')
        self.entry.bind('<Up>', lambda _: self.bump(1) or 'break')
        self.entry.bind('<Down>', lambda _: self.bump(-1) or 'break')
        hover_tip(self.minus, '减少 1', GOLD, face(13))
        hover_tip(self.plus, '增加 1', GOLD, face(13))
        watch(variable, self, self.paint)
        self.paint()

    def number(self):
        value = self.variable.get().strip()
        if value.isdecimal() and len(value) <= len(str(self.maximum)):
            number = int(value)
            if self.minimum <= number <= self.maximum:
                return number
        return None

    def bump(self, direction):
        if self.allowed:
            number = self.number()
            self.variable.set(str(max(self.minimum, min(self.maximum,
                                                       (self.minimum if number is None else number)+direction))))

    def enable(self, enabled):
        self.allowed = enabled
        self.paint()

    def paint(self, *_):
        number = self.number()
        set_enabled(self.entry, self.allowed)
        set_enabled(self.minus, self.allowed and number is not None and number > self.minimum)
        set_enabled(self.plus, self.allowed and (number is None or number < self.maximum))


class Meter(tk.Canvas):
    """A data bar that repaints only after an input or width change."""

    def __init__(self, parent, *, height=6, width=80):
        super().__init__(parent, bg=INSET, width=width, height=height, highlightthickness=0, bd=0)
        self._bands = ()
        self.bind('<Configure>', self._paint)

    def show(self, *bands):
        if bands != self._bands:
            self._bands = bands
            self._paint()

    def _paint(self, _event=None):
        self.delete('meter')
        start, width, height = 0, self.winfo_width(), self.winfo_height()
        for fraction, color in self._bands:
            end = min(width, start + round(width*max(0., fraction)))
            if end > start:
                self.create_rectangle(start, 0, end, height, fill=color, outline='', tags='meter')
            start = end
