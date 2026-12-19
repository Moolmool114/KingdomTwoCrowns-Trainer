"""Approved desktop chrome, connected to production actions."""
import tkinter as tk
from tkinter import ttk
from ui_language import current_language, tr
from .layout import *
from .layout import BLUE, GOLD, TAB_COLORS
from .detail_widgets import border_transition
from .sprite_art import CaptionArt

class Shell:
    def make_shell(self):
        w = self.window
        w.title(self.owner.root.title())
        # Icon and title are supplied by the application.
        w.configure(bg=BG)
        w.minsize(1040,650)
        host = self.surface = tk.Frame(w,bg=BG)
        host.place(x=0,y=0,relwidth=1,relheight=1)
        self.arrow_art = tk.PhotoImage(master=w,width=12,height=9)
        for x1,x2,y in ((2,10,3),(3,9,4),(4,8,5),(5,7,6)):
            self.arrow_art.put(MUTED,to=(x1,y,x2,y+1))
        style = ttk.Style(w)
        style.theme_use('clam')
        style.configure('Review.Vertical.TScrollbar',background='#364867',troughcolor=BG,
                        bordercolor=BG,arrowcolor=MUTED,lightcolor='#364867',darkcolor='#364867',arrowsize=13)
        chrome = tk.Frame(host,bg=BG)
        chrome._software_text_scale_limit = 1.4
        chrome.pack(fill='x',padx=15,pady=(10,0))

        def compact_chrome():
            scale = getattr(w, '_software_text_scale_factor', 1.)
            return scale > 1.25 and (w.winfo_height() < 900 or w.winfo_width() < 700 * scale)

        mast = tk.Frame(chrome,bg='#151827',highlightbackground='#6e5931',highlightthickness=1)
        mast.pack(fill='x')
        top = tk.Frame(mast,bg=mast.cget('bg'))
        top.pack(fill='x',padx=10,pady=5)
        brand = tk.Frame(top,bg=top.cget('bg'))
        tools = tk.Frame(top,bg=top.cget('bg'))
        top.columnconfigure(0,weight=1)
        brand.grid(row=0,column=0,sticky='w')
        tools.grid(row=0,column=1,sticky='e')
        self._header_geometry = None
        def layout_header(_=None):
            if not all(widget.winfo_exists() for widget in (top, brand, tools)):
                return
            adaptive = getattr(self, '_layout_scaled_chrome', None)
            if adaptive:
                adaptive()
            size = top.winfo_width(),brand.winfo_reqwidth(),tools.winfo_reqwidth()
            stacked = size[1]+size[2]+12 > size[0]
            if stacked == self._header_geometry:
                return
            self._header_geometry = stacked
            brand.grid_configure(columnspan=2 if stacked else 1)
            tools.grid_configure(row=1 if stacked else 0,column=0 if stacked else 1,
                                 columnspan=2 if stacked else 1,pady=(5,0) if stacked else 0)
        self.layout_header = layout_header
        top.bind('<Configure>',layout_header)
        brand.bind('<Configure>',layout_header)
        tools.bind('<Configure>',layout_header)
        crown = tk.Canvas(brand,width=24,height=24,bg=top.cget('bg'),bd=0,highlightthickness=0)
        crown.pack(side='left',padx=(0,7))
        crown.create_polygon(2,7,7,11,11,4,16,11,22,7,19,19,5,19,fill=GOLD,outline='#fed97a')
        crown.create_line(5,21,19,21,fill=GOLD,width=2)
        wordmark = text(brand,'Crownwatch',fg=GOLD,size=25,bold=True)
        wordmark._software_text_scale_limit = 1.25
        wordmark.pack(side='left')
        text(brand,self.version,fg='#f6c76a',bg='#2d261c',size=12,bold=True,padx=8,pady=3).pack(side='left',padx=(12,8))
        product_name = text(brand,'王国：两位君主 · 多功能辅助工具',fg=MUTED,size=13)
        product_name._software_text_scale_limit = 1.25
        product_name.pack(side='left')
        owner = self.owner
        from .about_page import open_manual
        commands = (
            ('English', owner.change_ui_language), ('使用说明书', lambda:open_manual(w)),
            ('档案', owner.open_campaign_tools), ('记忆', owner.open_feature_memory),
            ('🩺 故障排查', lambda: owner.open_diagnostics_window(None)),
            ('ℹ️ 关于更新', owner.open_about_window),
        )
        for label, callback in reversed(commands):
            button = action(tools,label,callback,accent=GOLD if '故障排查' in label else None,pad=8,height=4)
            button.pack(side='right',padx=(5,0))
            if label == '使用说明书':
                self.easter_egg.attach(tools, button)
            if label == 'English':
                owner._language_button = button
                button._i18n_exempt = True
                button.configure(text='中文' if current_language() == 'en' else 'English')
        if not owner.integrity_ok:
            warning = tk.Frame(chrome,bg='#3D0B12',highlightbackground=RED,highlightthickness=1)
            warning.pack(fill='x',pady=(4,0))
            text(warning,'检测到软件完整性异常',fg=RED,size=13).pack(side='left',padx=8)
            action(warning,'打开维权工具箱',owner.open_rights_protection_toolbox,accent=RED).pack(side='right')
        elif owner.integrity_ok == 'local':
            from local_build import MAINTAINER, LABEL as LOCAL_BUILD_LABEL
            local_note = tk.Frame(chrome,bg=INSET,highlightbackground=LINE,highlightthickness=1)
            local_note.pack(fill='x',pady=(4,0))
            text(local_note,f'{LOCAL_BUILD_LABEL} · {MAINTAINER} 分支维护',fg=MUTED,size=12).pack(side='left',padx=8,pady=3)
        status = tk.Frame(chrome,bg=INSET,highlightbackground=LINE,highlightthickness=1)
        status.pack(fill='x',pady=(9,6))
        status.columnconfigure(0,weight=1)
        connection = tk.Frame(status, bg=INSET)
        settings = tk.Frame(status, bg=INSET)
        connection.grid(row=0,column=0,sticky='ew')
        settings.grid(row=0,column=1,sticky='e',padx=4,pady=2)
        owner.status_dot=text(connection,'○',fg=GOLD,bg=INSET,size=12,padx=8)
        owner.status_dot.pack(side='left')
        owner.status_text=text(connection,'等待游戏启动中... (打开游戏将自动连接)',fg=GOLD,bg=INSET,size=13,bold=True,pady=4)
        owner.status_text.pack(side='left',fill='x',expand=True)
        bind_wrap(owner.status_text, connection, 27)

        motion_controls = tk.Frame(settings, bg=INSET)
        motion_controls.pack(side='left', padx=(0, 4))
        self.chip(motion_controls, '界面动效', self.motion_enabled, self.save_motion, BLUE,
                  key='ui_motion').pack(side='left')
        self.chip(settings,'窗口置顶',owner.ontop_enabled,owner.apply_topmost,BLUE).pack(side='left',padx=4)
        audio = tk.Frame(settings,bg=INSET)
        audio.pack(side='left',padx=(2,3))
        self.chip(audio,'软件音效',owner.sound_enabled,owner.toggle_master_sound,BLUE).pack(side='left')
        from .audio_settings import open_settings
        action(audio,'音效设置',lambda:open_settings(self),accent=BLUE,glyph='controls',
               pad=5,height=3).pack(side='left',padx=(4,0))
        stacked_status = None
        def layout_status(_=None):
            nonlocal stacked_status
            if not all(widget.winfo_exists() for widget in (connection,settings,status)):
                return
            reserve = 235 if compact_chrome() else round(320 * getattr(w, '_software_scale_factor', 1.))
            stacked = reserve+settings.winfo_reqwidth()+12 > status.winfo_width()
            if stacked != stacked_status:
                stacked_status = stacked
                connection.grid_configure(columnspan=2 if stacked else 1)
                settings.grid_configure(row=1 if stacked else 0, column=0 if stacked else 1,
                                        columnspan=2 if stacked else 1)
        status.bind('<Configure>', layout_status, add='+')
        settings.bind('<Configure>', layout_status, add='+')
        dlc = tk.Frame(chrome,bg=BG)
        dlc.pack(fill='x',pady=(2,5))
        civilization = text(dlc,'文明 / DLC',fg=MUTED,size=13,bold=True,padx=4)
        civilization.pack(side='left')
        pick = tk.Frame(dlc,bg=BG)
        pick._software_text_scale_limit = 1.25
        pick.pack(side='left',fill='x',expand=True)
        for index,(key,(label,color)) in enumerate(THEMES.items()):
            pick.columnconfigure(index,weight=1,uniform='themes')
            button = action(pick,label,None,pad=5,height=4,glyph=THEME_ICONS[key])
            button.configure(cursor='arrow', takefocus=False)
            button.grid(row=0,column=index,sticky='ew',padx=(3,0))
            def fit_theme(event, control=button):
                photo = getattr(control, '_review_art', None)
                margin = 2 * control.winfo_pixels(control.cget('padx')) + (photo.width() + 6 if photo else 4)
                wrap = max(30, event.width - margin)
                if control.winfo_pixels(control.cget('wraplength')) != wrap:
                    control.configure(wraplength=wrap)
            getattr(button, '_rim', button).bind('<Configure>', fit_theme, add='+')
            self.theme_tiles[key] = button
            owner.theme_buttons[key] = dict(btn=button,name=label,fg=color,bg=rgb_mix(PANEL,color,.25))
        tabs = tk.Frame(chrome,bg=BG)
        tabs.pack(fill='x',pady=(2,6))
        self.tabs = tabs
        for index,key in enumerate(TAB_LABELS):
            tabs.columnconfigure(index,weight=1,uniform='tabs')
            tile = tk.Frame(tabs,bg=PANEL,highlightbackground=LINE,highlightthickness=1,cursor='hand2',takefocus=True)
            tile.grid(row=0,column=index,sticky='nsew',padx=(0,6 if index+1<len(TAB_LABELS) else 0))
            mark = dict(general='spark',overlays='bars',campaign='castle',challenge='swords',devtools='workshop')[key]
            label = text(tile,TAB_LABELS[key],glyph=mark,art_color=TAB_COLORS[key],bold=True,size=17,anchor='center')
            if mark:
                attach_icon(label,*label._review_symbol)
            label.pack(fill='x',pady=(8,0))
            bind_wrap(label,tile,36)
            subtitle = text(tile,self.tab_subtitles[key],fg=MUTED,size=12,anchor='center')
            subtitle.pack(fill='x',pady=(0,7))
            bind_wrap(subtitle,tile,14)
            for node in (tile,label,subtitle):
                node.bind('<Button-1>',lambda _,k=key:self.switch_tab(k))
            tile.bind('<Return>',lambda _,k=key:self.switch_tab(k))
            tile.bind('<space>',lambda _,k=key:self.switch_tab(k))
            tile.bind('<Configure>',lambda _,k=key:self.move_tab_bar(False) if k==self.active else None,add='+')
            self.tab_tiles[key] = tile,label,subtitle
        self.tab_rail = tk.Canvas(chrome,height=3,bg=PANEL,highlightthickness=0,bd=0)
        self.tab_rail.pack(fill='x',pady=(0,5))
        self.tab_bar = self.tab_rail.create_rectangle(0,0,1,3,fill=BLUE,outline='')
        self.tab_rail.bind('<Configure>',lambda _:self.move_tab_bar(False))

        self.index = tk.Frame(chrome,bg=BG)
        self.index.pack(fill='x',pady=(1,6))
        self.index.columnconfigure(1, weight=1)
        folding = tk.Frame(self.index,bg=BG)
        folding.grid(row=0,column=0,sticky='w')
        action(folding,'全部展开',lambda:self.open_all(True),pad=7,height=4).pack(side='left',padx=(0,4))
        action(folding,'全部收起',lambda:self.open_all(False),pad=7,height=4).pack(side='left')
        search_tools = tk.Frame(self.index,bg=BG)
        search_tools.grid(row=0,column=2,sticky='e')
        search_box = tk.Frame(search_tools,bg=BUTTON,highlightbackground=LINE,highlightthickness=1)
        search_box.pack(side='right',padx=(3,0))
        magnifier = text(search_box,glyph='search',fg=BLUE,bg=BUTTON,size=16,padx=4)
        magnifier.pack(side='left')
        self.search_icon = search_icon = attach_icon(magnifier,*magnifier._review_symbol)
        search_icon.select(False,animate=False)
        self.entry = tk.Entry(search_box,textvariable=self.search,fg=INK,bg=BUTTON,insertbackground=INK,
                              relief='flat',bd=0,font=face(13),width=12)
        self.entry.pack(side='left',pady=4,padx=(1,4))
        from .text_entry import clear_affordance
        self.search_clear = clear_affordance(search_box, self.entry, self.search, background=BUTTON,
                                             foreground=MUTED, font=face(15, True))
        self.search_hint = text(search_box,'搜索功能',fg=MUTED,bg=BUTTON,size=12)
        self.search_hint.bind('<Button-1>',lambda _:self.entry.focus_set())
        magnifier.bind('<Button-1>',lambda _:self.entry.focus_set())
        def search_focus(active):
            if active:
                self.search_hint.place_forget()
            else:
                self.update_search_hint()
            border_transition(self.motion,search_box,BLUE if active else LINE)
            search_icon.select(active)
        self.entry.bind('<FocusIn>',lambda _:search_focus(True))
        self.entry.bind('<FocusOut>',lambda _:search_focus(False))
        self.entry.bind('<Escape>',lambda _:self.search.set(''))
        self.update_search_hint()
        self.workspace_button = action(search_tools,'编辑布局',self.edit_workspace,accent=BLUE,glyph='panels',pad=7,height=4)
        self.workspace_button.pack(side='right',padx=(6,3))
        action(search_tools,'指令 [Ctrl+K]',self.open_commands,pad=7,height=4).pack(side='right',padx=(4,0))
        self.index_mount = tk.Frame(self.index,bg=BG)
        self.index_mount.grid(row=0,column=1,sticky='ew',padx=(8,0))
        index_menu = tk.Menu(self.index, tearoff=False, bg=PANEL, fg=INK, activebackground=BUTTON,
                             activeforeground=INK, font=face(15))

        def open_section_index():
            if self.page is None:
                return
            index_menu.delete(0, 'end')
            for key, caption, *_ in SECTIONS[self.active]:
                index_menu.add_command(label=tr(caption), command=lambda section=key: self.goto(section))
            x = compact_index.winfo_rootx()
            y = compact_index.winfo_rooty() + compact_index.winfo_height()
            index_menu.tk_popup(x, y)
            index_menu.grab_release()

        compact_index = action(self.index, '区块索引 ▾', open_section_index, pad=7, height=4)
        self.search.trace_add('write',self.on_search)
        w.bind('<Control-f>',lambda _:self.entry.focus_set())
        w.bind('<Control-k>',self.open_commands,add='+')
        self.entry.bind('<Return>', lambda _: self.step_search_match(1))
        self.entry.bind('<Shift-Return>', lambda _: self.step_search_match(-1))
        self.search_results = tk.Frame(chrome, bg=BUTTON, highlightthickness=1,
                                       highlightbackground='#775826')
        self.search_count = text(self.search_results, fg=GOLD, bg=BUTTON, size=12, padx=9)
        self.search_count.pack(side='left')
        self.search_excerpt = tk.Text(self.search_results, height=1, width=1, wrap='none',
                                      borderwidth=0, highlightthickness=0, takefocus=False,
                                      bg=BUTTON, fg=INK, padx=6, pady=4, font=face(13))
        self.search_excerpt.pack(side='left', fill='x', expand=True)
        self.search_excerpt.tag_configure('match', background='#eac371', foreground='#251907')
        self.search_excerpt.configure(state='disabled')
        action(self.search_results, '‹', lambda: self.step_search_match(-1), pad=5, height=2).pack(side='left')
        action(self.search_results, '›', lambda: self.step_search_match(1), pad=5, height=2).pack(side='left')
        self.search_matches = ()
        self.search_match_index = 0
        self.search_marker = None

        footer = tk.Frame(host,bg=PANEL,highlightbackground=LINE,highlightthickness=1)
        footer._software_text_scale_limit = 1.4
        footer.pack(side='bottom',fill='x')
        keys = tk.Frame(footer,bg=PANEL)
        keys.pack(side='left',padx=12,pady=6)
        for hotkey,name,color in (('F5','招募',TEAL),('F6','买弓',TEAL),('F10','国库',AMBER),
                                  ('F11','HUD',HUD),('Alt+1–9','君主',SKY),('Ctrl+1–9','NPC',VIOLET)):
            text(keys,f'{hotkey} {name}',fg=MUTED,size=12,padx=0,art_color=color).pack(side='left',padx=(0,10))
        self.footer_result = text(footer,'等待游戏启动',fg=GOLD,size=12,padx=14)
        self.footer_result.pack(side='right')
        owner.log_label=self.footer_result
        owner.log_label.bind('<Configure>',lambda event:owner.log_label.configure(wraplength=max(200,event.width)))

        chrome_state = None
        def layout_scaled_chrome(event=None):
            nonlocal chrome_state
            if event is not None and event.widget not in (w, self.index):
                return
            scale = getattr(w, '_software_text_scale_factor', 1.)
            compact = compact_chrome()
            available = self.index.winfo_width() - folding.winfo_reqwidth() - search_tools.winfo_reqwidth()
            separate_index = scale > 1.25 and available < 470 * min(scale, 1.4)
            use_menu = compact and separate_index
            hide_legend = compact and keys.winfo_reqwidth() + 500 > footer.winfo_width()
            state = compact, separate_index, use_menu, hide_legend
            if state == chrome_state:
                return
            chrome_state = state
            if compact:
                product_name.pack_forget()
                civilization.pack_forget()
            else:
                if not product_name.winfo_manager():
                    product_name.pack(side='left')
                if not civilization.winfo_manager():
                    civilization.pack(side='left', before=pick)
            layout_status()
            for _, label, subtitle in self.tab_tiles.values():
                if compact:
                    subtitle.pack_forget()
                elif not subtitle.winfo_manager():
                    subtitle.pack(fill='x',pady=(0,7))
                label.pack_configure(pady=(0, 4) if compact else (8, 0))
            if use_menu:
                self.index_mount.grid_remove()
                compact_index.grid(row=0, column=1, sticky='w', padx=(8,0))
            else:
                compact_index._rim.grid_remove()
                self.index_mount.grid(row=1 if separate_index else 0, column=0 if separate_index else 1,
                                      columnspan=3 if separate_index else 1,
                                      padx=0 if separate_index else (8,0), pady=(4,0) if separate_index else 0)
            if hide_legend:
                keys.pack_forget()
            elif not keys.winfo_manager():
                keys.pack(side='left',padx=12,pady=6)

        self._layout_scaled_chrome = layout_scaled_chrome
        self.index.bind('<Configure>', layout_scaled_chrome, add='+')
        w.bind('<Configure>', layout_scaled_chrome, add='+')
        scroll = tk.Frame(host,bg=BG)
        scroll.pack(fill='both',expand=True,padx=(15,7))
        self.viewport = w._review_viewport = tk.Frame(scroll,bg=BG)
        self.bar = ttk.Scrollbar(scroll,orient='vertical',style='Review.Vertical.TScrollbar',command=self.scroll_bar)
        self.viewport.pack(side='left',expand=True,fill='both')
        self.bar.pack(side='right',fill='y',padx=(4,0))
        self.bar.bind('<ButtonPress-1>',self.begin_thumb_drag,add='+')
        self.bar.bind('<ButtonRelease-1>',self.finish_thumb_drag,add='+')
        self.bar.bind('<ButtonPress-2>',self.begin_thumb_drag,add='+')
        self.bar.bind('<ButtonRelease-2>',self.finish_thumb_drag,add='+')
        self.viewport.bind('<Configure>',self.resize_viewport)
        w.bind('<Unmap>',self.cancel_thumb_drag,add='+')
        w.bind('<Destroy>',self.cancel_thumb_drag,add='+')
        w.bind('<Deactivate>',self.cancel_thumb_drag,add='+')
        w.bind('<MouseWheel>',self.wheel)
        for key,direction in (('<Prior>',-1),('<Next>',1)):
            w.bind(key,lambda event,sign=direction:self.scroll_page_key(event,sign))
        owner._update_theme_buttons_ui()
        owner.lbl_detected_context=text(chrome,'自动侦测中…',fg=LOW,size=12)
        owner.lbl_detected_context.pack(fill='x',pady=(0,3))
        owner._memory_theme_bar=dlc
        owner._memory_nav=tabs
