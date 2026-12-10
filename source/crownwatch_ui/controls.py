"""Tk presentation for existing commands and variables."""
import tkinter as tk

from resource_grants import MAX_GRANT_AMOUNT

from .detail_widgets import (Flow, OutlinedCheckbutton, OutlinedMenubutton, OutlinedRadiobutton,
                             RoundedRow, caption_parts, color_transition, control_border,
                             hover_feedback, keycap, show_art, watch)
from .icon_motion import attach_icon
from .layout import (BLUE, BUTTON, CHIP_ICONS, FEATURE_ICONS, INK, LINE, LOW, MUTED, PANEL,
                      action, bind_wrap, face, rgb_mix, text)
from .sprite_art import split_hotkey
from .workshop_widgets import Quantity


class Controls:
    def chip(self, parent, label, variable, command, accent=BLUE, *, key='', glyph=''):
        mark, caption = caption_parts(label)
        caption, hotkey = split_hotkey(caption)
        widget = OutlinedCheckbutton(parent, text=caption, variable=variable, command=command,
                                     indicatoron=False, relief='flat', bd=0, bg=BUTTON, fg=INK,
                                     activeforeground=INK, highlightcolor=accent, disabledforeground=LOW,
                                     cursor='hand2', font=face(13), padx=9, pady=4)
        motif = mark or glyph or CHIP_ICONS.get(key, '')
        off = self.art.state(MUTED if motif else rgb_mix(MUTED, accent, .44), False, motif, hotkey)
        on = self.art.state(accent, True, motif, hotkey)
        show_art(widget, off)
        icon = attach_icon(widget, motif or 'ring', accent, 18 if motif else 12)
        widget._review_key = hotkey
        widget._crownwatch_variable = variable
        widget._workspace_variable, widget._workspace_caption = variable, label

        def paint(animate):
            selected = bool(variable.get())
            if icon.selection == selected:
                return
            waves=getattr(self,'waves',None)
            if waves is not None:
                waves.observed(widget, selected, selected)
            surface = rgb_mix(parent.cget('bg'), accent, .23 if selected else .037)
            widget.configure(fg=INK if selected else MUTED,
                             activebackground=rgb_mix(surface, accent, .14))
            control_border(self.motion, widget, accent if selected else rgb_mix(LINE, accent, .23))
            icon.select(selected, on if selected else off, animate=animate)
            if animate and widget.winfo_ismapped():
                color_transition(self.motion, widget, surface)
            else:
                widget.configure(bg=surface, selectcolor=surface)
        watch(variable, widget, lambda *_: paint(True))
        paint(False)
        hover_feedback(self.motion, widget, accent)
        if getattr(self,'waves',None) is not None:
            self.waves.attach(widget,lambda:bool(variable.get()))
        return widget

    def choices(self, parent, variable, values, command=None, *, accent=BLUE, width=11):
        rim = rgb_mix(LINE, accent, .30)
        widget = OutlinedMenubutton(parent, textvariable=variable, bg=BUTTON, fg=INK,
                                    activebackground=rgb_mix(BUTTON, accent, .20), activeforeground=INK,
                                    relief='flat', bd=0, highlightbackground=rim, highlightcolor=accent,
                                    font=face(13), width=width * 9 + 10, padx=6, pady=4,
                                    indicatoron=False, image=self.arrow_art, compound='right',
                                    direction='below', takefocus=True, cursor='hand2')
        widget._workspace_variable = variable
        widget._review_art = self.arrow_art
        arrow = attach_icon(widget, 'arrow', accent)
        menu = tk.Menu(widget, tearoff=False, bg=BUTTON, fg=INK, bd=0, font=face(13),
                       activebackground=rgb_mix(BUTTON, accent, .28), activeforeground=INK)

        def selected():
            if command is not None:
                command()
            arrow.tap()
        for value in values:
            menu.add_radiobutton(label=str(value), variable=variable, value=value, command=selected)
        widget.configure(menu=menu)
        hover_feedback(self.motion, widget, accent)
        return widget

    def radio(self, parent, label, variable, value, command, accent):
        widget = OutlinedRadiobutton(parent, text=label, variable=variable, value=value, command=command,
                                     indicatoron=False, relief='flat', bd=0, bg=BUTTON, fg=INK,
                                     activeforeground=INK, highlightcolor=accent, cursor='hand2',
                                     font=face(13), padx=8, pady=4)

        def paint(animate):
            current = variable.get()
            selected = current == value
            if getattr(widget, '_painted_selected', None) == selected:
                return
            waves=getattr(self,'waves',None)
            if waves is not None:
                waves.observed(widget, current, selected)
            widget._painted_selected = selected
            fill = rgb_mix(PANEL, accent, .30) if selected else BUTTON
            widget.configure(fg=INK if selected else MUTED, selectcolor=fill,
                             activebackground=rgb_mix(fill, accent, .18))
            control_border(self.motion, widget, accent if selected else rgb_mix(LINE, accent, .23))
            if animate and widget.winfo_ismapped():
                color_transition(self.motion, widget, fill, 145)
            else:
                widget.configure(bg=fill)
        watch(variable, widget, lambda *_: paint(True))
        paint(False)
        hover_feedback(self.motion, widget, accent)
        if getattr(self,'waves',None) is not None:
            self.waves.attach(widget,variable.get,choice=value)
        return widget

    def check_group(self, parent, title, entries, accent):
        self.section_row(parent, title)
        flow = Flow(parent)
        flow._workspace_title = title
        flow.pack(fill='x', pady=(1, 4))
        for label, variable, command, key in entries:
            flow.add(self.chip(flow, label, variable, command, accent, key=key))
        return flow

    def feature_row(self, parent, cheat, accent):
        owner = self.owner
        key = cheat['id']
        disabled = cheat.get('deprecated', False)
        currency = 'action_currency' in cheat
        tint = rgb_mix(rgb_mix(parent.cget('bg'), accent, .035), '#ffffff', .03)
        edge = rgb_mix(LINE, accent, .22)
        shell = RoundedRow(parent, tint, edge)
        shell.pack(fill='x', pady=3)
        frame = shell.content
        caption = cheat.get('pill_text', cheat['hotkey_name']) or '手动'
        badge = keycap(frame, caption, LOW if disabled else accent, face(12, True))
        badge.pack(side='left', padx=(1, 12), pady=4)
        command = owner.toggle_debug_console_disk_mod if key == 'unlock_debug' else lambda: owner.toggle_cheat(key)
        button = action(frame, '该功能已废弃' if disabled else '未开启', command,
                        accent=accent if currency else None, disabled=disabled)
        if currency:
            button.configure(width=12)
        button.pack(side='right', padx=(10, 2), pady=3)
        if currency:
            Quantity(frame, owner.resource_amounts[key], MAX_GRANT_AMOUNT).pack(side='right', pady=3)
        if key == 'unlock_debug':
            action(frame, '呼出/折叠（已废弃）', owner.action_toggle_debug_menu,
                   disabled=True).pack(side='right', pady=3)
        body = tk.Frame(frame, bg=tint)
        body.pack(side='left', fill='x', expand=True, pady=1)
        mark, title_caption = caption_parts(cheat['name'])
        title_caption, _ = split_hotkey(title_caption)
        title = text(body, title_caption, fg=LOW if disabled else INK, size=15, bold=True,
                     glyph=mark or FEATURE_ICONS.get(key, ''), art_color=accent)
        title._feature_caption = lambda value: split_hotkey(caption_parts(value)[1])[0]
        title.pack(fill='x')
        bind_wrap(title, body, 8)
        desc = text(body, cheat['desc'], fg=MUTED, size=13, justify='left')
        desc.pack(fill='x', pady=(1, 0))
        bind_wrap(desc, body, 12)
        shell._palette_nodes = frame, body, title, desc, badge
        shell._rest_fill, shell._rest_edge, shell._hover = tint, edge, False
        art = attach_icon(title, *title._review_symbol) if hasattr(title, '_review_symbol') else None
        ring = None
        if currency and art is not None:
            def press():
                art.tap()
                command()
            button.configure(command=press)
        elif not disabled:
            show_art(button, self.art.state(rgb_mix(MUTED, accent, .38), False))
            ring = attach_icon(button, 'ring', accent, 12)

            def focus(active):
                shell._hover = active
                self.paint_feature_surface(shell, accent, bool(owner.cheat_states.get(key)), True)
            button.bind('<Enter>', lambda _: focus(True), add='+')
            button.bind('<Leave>', lambda _: focus(False), add='+')
            if getattr(self,'waves',None) is not None:
                self.waves.attach(button)
        owner.cheat_widgets[key] = dict(button=button, row=shell, cheat=cheat, name_lbl=title, desc_lbl=desc)
        if currency:
            owner.paint_resource_button(key)
        shell._search_feature = title, caption
        self.features[key] = (accent, ring, art)
        shell.fit()

    def paint_feature(self, key):
        widgets = self.owner.cheat_widgets.get(key)
        if key not in self.features or not widgets:
            return
        accent, ring, art = self.features[key]
        button, row = widgets['button'], widgets['row']
        state = bool(self.owner.cheat_states.get(key))
        _, caption = caption_parts(button.cget('text'))
        uncertain = str(button.cget('fg')).lower() == '#fbbf24' or key in getattr(self.owner, '_feature_unknown', ())
        on = state and not uncertain
        fill = rgb_mix(PANEL, accent, .30 if on else .055)
        fg = accent if on else button.cget('fg')
        button.configure(text=caption, bg=fill, fg=fg, activebackground=rgb_mix(fill, accent, .22))
        if ring is None:
            return
        waves = getattr(self,'waves',None)
        if not uncertain and waves is not None:
            waves.observed(button, state, on)
        photo = self.art.state(accent if on else rgb_mix(MUTED, accent, .38), on)
        ring.select(on, photo)
        if art is not None:
            art.select(on)
        if getattr(row, '_painted_state', None) != on:
            active_page = self.page is not None and self.page.key == widgets['cheat']['tab']
            self.paint_feature_surface(row, accent, on, active_page and row.winfo_viewable())
            row._painted_state = on

    def skin_native(self, parent, accent):
        """Color native panels that own their existing controls and callbacks."""
        for widget in parent.winfo_children():
            if isinstance(widget, (tk.Menu, tk.Canvas)):
                continue
            if isinstance(widget, tk.Frame) and not getattr(widget, '_crownwatch_styled', False):
                if widget.winfo_reqheight() != 1 or not widget.cget('height'):
                    widget.configure(bg=parent.cget('bg'))
            elif isinstance(widget, tk.Label):
                mark, caption = caption_parts(widget.cget('text'))
                widget.configure(bg=parent.cget('bg'), font=face(13), fg=INK)
                if mark and not widget.cget('image'):
                    widget.configure(text=caption)
                    show_art(widget, self.art.icon(mark, color=accent))
            elif isinstance(widget, (tk.Button, tk.Checkbutton, tk.Radiobutton, tk.Menubutton)):
                self.skin_native_control(widget, accent)
            self.skin_native(widget, accent)

    def skin_native_control(self, widget, accent):
        if getattr(widget, '_crownwatch_styled', False) or hasattr(widget, '_rim'):
            return
        widget._crownwatch_styled = True
        surface = rgb_mix(PANEL, accent, .08)
        widget.configure(bg=surface, fg=INK, activebackground=rgb_mix(surface, accent, .19),
                         activeforeground=INK, relief='flat', bd=0, highlightthickness=1,
                         highlightbackground=rgb_mix(LINE, accent, .37), highlightcolor=accent,
                         font=face(13), padx=6, pady=4)
        if isinstance(widget, (tk.Checkbutton, tk.Radiobutton)):
            variable = str(widget.cget('variable'))
            selected_value = widget.cget('onvalue' if isinstance(widget, tk.Checkbutton) else 'value')
            mark, caption = caption_parts(widget.cget('text'))
            caption, hotkey = split_hotkey(caption)
            off = self.art.state(MUTED, False, mark, hotkey)
            on = self.art.state(accent, True, mark, hotkey)
            widget.configure(text=caption, indicatoron=False, selectcolor=rgb_mix(PANEL, accent, .25))
            show_art(widget, off)
            icon = attach_icon(widget, mark or 'ring', accent, 18 if mark else 12)
            widget._review_key = hotkey
            def paint(animate):
                current=str(widget.getvar(variable))
                selected = current == str(selected_value)
                if icon.selection == selected:
                    return
                waves=getattr(self,'waves',None)
                if waves is not None and waves.observed(widget,current,selected):
                    animate=False
                control_border(self.motion, widget, accent if selected else rgb_mix(LINE, accent, .37))
                icon.select(selected, on if selected else off, animate=animate)
            callback = widget.register(lambda *_: paint(True))
            widget.tk.call('trace', 'add', 'variable', variable, 'write', callback)
            def cleanup(event):
                if event.widget is widget:
                    widget.tk.call('trace', 'remove', 'variable', variable, 'write', callback)
            widget.bind('<Destroy>', cleanup, add='+')
            paint(False)
            if getattr(self,'waves',None) is not None:
                choice=str(selected_value) if isinstance(widget,tk.Radiobutton) else None
                self.waves.attach(widget,lambda:str(widget.getvar(variable)),choice=choice)
        elif isinstance(widget, tk.Button) and not widget.cget('image'):
            mark, caption = caption_parts(widget.cget('text'))
            caption, hotkey = split_hotkey(caption)
            if mark or hotkey:
                # Legacy status handlers continue to own their captions.
                show_art(widget, self.art.icon(mark, color=accent, hotkey=hotkey))
                icon = attach_icon(widget, mark or 'badge', accent, 17 if mark else None)
                widget.bind('<ButtonRelease-1>', lambda _: icon.tap(), add='+')
                widget.bind('<KeyPress-space>', lambda _: icon.tap(), add='+')
        hover_feedback(self.motion, widget, accent)
