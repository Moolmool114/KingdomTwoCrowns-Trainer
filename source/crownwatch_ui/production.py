"""Production presentation adapter. Gameplay remains owned by TrainerGUI."""
import tkinter as tk
from time import monotonic

from standalone_runtime import memory_allowed

from .building_preview import sample_cards
from .controls import Controls
from .detail_widgets import Motion, OutlinedButton, caption_parts, control_border, show_art, watch
from .icon_motion import attach_icon
from .sprite_art import split_hotkey
from .layout import (BG, GOLD, GREEN, LINE, MUTED, OPEN, PANEL, SECTIONS, TAB_LABELS, THEMES,
                      Layout, action, rgb_mix, text)
from .resize_native import set_main_opacity
from .sections import Sections
from .shell import Shell
from .sprite_art import CaptionArt

PREVIEW_SECTIONS = ('hud','navigation','intelligence')


class MainWindow(Controls, Sections, Shell, Layout):
    def __init__(self, owner, cheats, version, teleports):
        self.owner = owner
        owner._crownwatch_ui = self
        self.window = window = owner.root
        window._crownwatch_ui = self
        self.version, self.cheats = version, cheats
        self.art = getattr(window, '_review_icons', None) or CaptionArt(window)
        self.motion = getattr(window, '_review_motion', None) or Motion(window)
        window._review_icons, window._review_motion = self.art, self.motion
        preferences = owner._load_user_preferences()
        self.motion_enabled = tk.BooleanVar(master=window, value=bool(preferences.get('ui_motion', False)))
        self.motion.set_enabled(self.motion_enabled.get())
        self.wave_enabled = tk.BooleanVar(master=window, value=bool(preferences.get('ui_section_wave', False)))
        self.background_motion_quiet = tk.BooleanVar(master=window, value=bool(preferences.get('ui_background_quiet', True)))
        self.motion.set_background_quiet(self.background_motion_quiet.get())
        self.wheel_target = None
        self.scroll_velocity = 0.
        self.scroll_extent = 1
        self.scroll_top = 0
        self.viewport_height = 1
        self.thumb_fraction = self.thumb_job = self.thumb_range = None
        self.dragging_thumb = False
        self.pages, self.features = {}, {}
        self.page = None
        self.active = ''
        self.section_states = {row[0]: row[0] in OPEN for specs in SECTIONS.values() for row in specs}
        legacy = preferences.get('general_collapsed')
        old_sections = {'speed': ('speed',), 'hud': ('hud', 'intelligence', 'navigation'), 'supply': ('supply',),
                        'cheats_0': ('ruler',), 'cheats_1': ('resources',), 'cheats_2': ('defense',),
                        'cheats_3': ('environment',), 'cheats_4': ('wallet',), 'cheats_5': ('interface',)}
        if isinstance(legacy, list):
            for old_key, new_keys in old_sections.items():
                for key in new_keys:
                    self.section_states[key] = old_key not in legacy
        saved_sections = preferences.get('ui_sections', {})
        if isinstance(saved_sections, dict):
            for key, opened in saved_sections.items():
                if key in self.section_states and type(opened) is bool:
                    self.section_states[key] = opened
        self.ready = False
        self.tab_cover = self.tab_cover_job = None
        self.tab_cover_deadline = 0.
        self.motion_preferences = {}
        self.fold_save_job = None
        self.search_job = self.paint_job = self.view_job = None
        self.preview_pending = set()
        self.preparing_main = False
        self.search = tk.StringVar(master=window)
        self.theme_tiles, self.tab_tiles = {}, {}
        self.index_override = ''
        self.card_gallery = None
        self.command_palette = None
        self.samples = sample_cards()
        self.preview_vars = {name: value for name, value in vars(owner).items()
                             if isinstance(value, tk.Variable)}
        self.preview_vars.update({'minimap_categories.' + key: value
                                  for key, value in owner.minimap_categories.items()})
        self.vars = self.preview_vars
        self.tab_subtitles = dict(general='核心生存 · 双平滑调速',
                                  overlays='像素 HUD · 岛屿导航 · 轮盘',
                                  campaign='战役进度 · 伙伴保护 · 航海与科技',
                                  challenge='5大官方挑战岛 · 伴生物防盗 · 奇刻规则豁免',
                                  devtools='全图瞬移 · 时代神像解锁 · 昼夜导演 · 衰败管控')
        owner.cheat_widgets = {}
        owner.theme_buttons = {}
        owner._basic_configs = [row for row in cheats if row.get('custom_basic')]
        owner.devtool_sections = {}
        owner.devtool_sub_buttons = {}
        owner._devtool_view = owner._devtool_focus = 'all'
        owner.workshop_controls_var = tk.StringVar(master=window, value='流速 待检测   ·   时代 待检测')
        owner.workshop_status_var = tk.StringVar(master=window, value='')
        from .ui_scale import UIScale
        self.scaler = UIScale(self, preferences.get('ui_scale', 100),
                              preferences.get('ui_scale_auto', False))
        from .appearance import Appearance
        from .section_wave import SectionWaves
        self.appearance = Appearance(window, owner, preferences)
        self.waves = SectionWaves(self, enabled=self.wave_enabled.get())
        from .easter_egg import EasterEgg
        self.easter_egg = EasterEgg(self, preferences)
        self.make_shell()
        for key in TAB_LABELS:
            page = self.pages[key] = self.build_page(key)
            page.body._crownwatch_page = page
            owner.content_frames[key] = page.body
            owner.scroll_frames[key] = page.strip
            tile, title, description = self.tab_tiles[key]
            owner.tab_buttons[key] = dict(card=tile, title=title, desc=description)
        owner.init_workshop_controls(self.pages['devtools'].body, teleports)
        owner.sync_specialist_row(owner.current_theme)
        from .workspace import Workspace
        self.workspace = Workspace(self, preferences)
        self.motion.settle()
        window.update_idletasks()
        self.switch_tab('general')
        self.ready = True
        from .scroll_motion import ScrollMotion
        self.scroll_motion = ScrollMotion(self)
        self._install_window_cleanup()
        from .idle_work import IdleWork
        self.idle_work=IdleWork(self)
        from .scroll_dynamic import DynamicScrollCache
        self.scroll_cache = DynamicScrollCache(self)
        from .text_entry import EditFocus
        owner._edit_focus = EditFocus(owner)
        try:
            from .window_resize import ClientResize
            self.resize_controller = ClientResize(self)
        except Exception as error:
            self.resize_controller = None
            self.resize_error = str(error)[:240]
            self.surface.place_configure(width=0,height=0,relwidth=1,relheight=1)
        for key in owner.cheat_widgets:
            owner.update_cheat_ui(key)
        for name, variable in self.preview_vars.items():
            if name.startswith(('minimap_', 'information_')) or name in ('map_master_enabled','management_text_background'):
                watch(variable,self.surface,lambda *_:self.queue_previews('navigation'))
            elif name=='boss_hud_enabled':
                watch(variable,self.surface,lambda *_:self.queue_previews('hud'))
        self.window.after_idle(self.scaler.apply)
        self.window.after_idle(self.prepare_commands)
        # First paint is generated from actual saved display settings.
        self.queue_previews()
        self.appearance.apply_saved()

    @property
    def theme(self):
        return self.owner.current_theme

    def prepare_commands(self):
        if self.command_palette is None and self.window.winfo_exists():
            from .command_palette import CommandPalette
            self.command_palette = CommandPalette(self)

    def open_commands(self, _event=None):
        self.prepare_commands()
        if self.command_palette is not None:
            return self.command_palette.show()

    @property
    def zoom(self):
        return float(self.owner.minimap_zoom.get())

    @property
    def pack(self):
        return self.owner.minimap_icon_pack.get()

    def options(self):
        return self.owner.building_card_options

    def open_card_gallery(self):
        from .building_preview import open_gallery
        return open_gallery(self)

    def _install_window_cleanup(self):
        # The legacy minimize handler is installed later. A separate, local
        # bind tag keeps both handlers without changing application lifecycle.
        tag = 'CrownwatchPresentation' + str(self.window.winfo_id())
        self.window.bindtags((tag,) + self.window.bindtags())
        self.window.bind_class(tag, '<Unmap>', self.cancel_thumb_drag)
        self.window.bind_class(tag, '<Unmap>', self._pause_section_waves, add='+')
        self.window.bind_class(tag, '<Deactivate>', self._pause_section_waves)
        self.window.bind_class(tag, '<Configure>', self._close_tab_cover)
        self.window.bind('<ButtonPress-1>', self.waves.cancel, add='+')
        self.window.bind_class(tag, '<Destroy>', self._close_presentation)

    def _pause_section_waves(self,event):
        if event.widget is self.window:
            self._close_tab_cover()
            self.waves.cancel()

    def _close_presentation(self,event):
        if event.widget is not self.window:
            return
        self._close_tab_cover()
        self.waves.close()
        self.flush_motion_preferences()
        resize = getattr(self,'resize_controller',None)
        if resize is not None:resize.close()
        self.cancel_thumb_drag(event)
        work=getattr(self,'idle_work',None)
        if work is not None:work.close()
        cache=getattr(self,'scroll_cache',None)
        if cache is not None:cache.close()
        for name in ('paint_job','view_job'):
            job = getattr(self,name,None)
            if job is not None:
                self.window.after_cancel(job)
                setattr(self,name,None)

    def switch_tab(self, key):
        if not memory_allowed(self.owner):
            return
        if key==self.active:return
        cache=getattr(self,'scroll_cache',None)
        if cache is not None:cache.invalidate()
        self.waves.cancel()
        work=getattr(self,'idle_work',None)
        if work is not None:work.bump()
        target = self.pages[key]
        if (self.ready and not self.preparing_main and
                (target.strip_origin is None or target.stack_job is not None)):
            self._hold_tab_contents()
        else:
            self._close_tab_cover()
        self.owner.current_tab = key
        try:
            return super().switch_tab(key)
        except Exception:
            self._close_tab_cover()
            raise

    def _hold_tab_contents(self):
        from .resize_native import foreground
        from .scroll_presenter import begin_presenting

        resize = getattr(self, 'resize_controller', None)
        if ((resize is not None and resize.waiting) or
                (not foreground(self.window) and monotonic()>=getattr(self.owner,'_hud_passive_ui_until',0.))
                or float(self.window.attributes('-alpha')) < .995):
            self._close_tab_cover()
            return
        if self.tab_cover is None:
            y = self.surface.winfo_rooty()
            top = max(0, self.index.winfo_rooty() - y - 1)
            bottom = min(self.surface.winfo_height(),
                         self.viewport.winfo_rooty() - y + self.viewport.winfo_height())
            if bottom <= top:
                return
            self.tab_cover = begin_presenting(
                self.window, self.surface, crop=(0, top, self.surface.winfo_width(), bottom),
                click_through=True)
        if self.tab_cover is not None:
            self.tab_cover_deadline = monotonic() + .24
            if self.tab_cover_job is None:
                self.tab_cover_job = self.window.after(12, self._queue_tab_reveal)

    def _queue_tab_reveal(self):
        self.tab_cover_job = self.window.after_idle(self._finish_tab_paint)

    def _finish_tab_paint(self):
        from .idle_work import input_waiting, paint_waiting

        self.tab_cover_job = None
        if self.tab_cover is None:
            return
        # Tk applies the geometry on idle and handles native paints between idle turns.
        if (not input_waiting() and monotonic() < self.tab_cover_deadline and
                (self.view_job is not None or self.page.stack_job is not None or paint_waiting())):
            self.tab_cover_job = self.window.after(12, self._queue_tab_reveal)
        else:
            self._close_tab_cover()

    def _close_tab_cover(self, event=None):
        if event is not None and event.widget is not self.window:
            return
        if self.tab_cover_job is not None:
            self.window.after_cancel(self.tab_cover_job)
            self.tab_cover_job = None
        if self.tab_cover is not None:
            self.tab_cover.close()
            self.tab_cover = None
        motion = getattr(self, 'scroll_motion', None)
        if motion is not None:
            motion.abort()

    def queue_previews(self,section=None):
        self.preview_pending.update(PREVIEW_SECTIONS if section is None else (section,))
        if not self.preparing_main and self.paint_job is None:
            self.paint_job = self.window.after(16,self.paint_previews)

    def warm_page(self,key,callback):
        from .window_registry import prepare
        if self.preparing_main:
            prepare(self.owner,callback)
        else:
            self.idle_work.schedule(key,lambda:prepare(self.owner,callback))

    def start_warmups(self):
        from .audio_settings import open_settings as audio
        from .card_styles import open_styles
        from .shortcut_settings import open_settings as shortcuts
        from .controller_controls import open_controller_settings
        owner=self.owner
        self.warm_page('island-tools', owner.prepare_management_views)
        for key,callback in (
                ('about',owner.open_about_window),('audio',lambda:audio(self)),
                ('diagnostics',owner.open_diagnostics_window),('archive',owner.open_campaign_tools),
                ('memory',owner.open_feature_memory),('workspace',self.edit_workspace),
                ('hud_layout',owner.open_hud_layout_editor),('shortcuts',lambda:shortcuts(self)),
                ('controller_settings',lambda:open_controller_settings(self)),
                ('card_styles',lambda:open_styles(self)),('card_gallery',self.open_card_gallery),
                ('campaign_guide',owner.show_campaign_guide_dialog),
                ('challenge_guide',owner.show_challenge_guide_dialog),('patch',owner.open_patch_manager)):
            self.warm_page(key,callback)
        self.easter_egg.warm_library()

    def show_ready(self):
        """Complete the initial native layout before revealing the main window."""
        root=self.window
        normal_alpha=float(root.attributes('-alpha'))
        selected=self.active
        self.preparing_main=True
        if self.paint_job is not None:
            root.after_cancel(self.paint_job)
            self.paint_job=None
        root.attributes('-alpha',0.)
        try:
            focus = getattr(root, '_crownwatch_game_focus', None)
            if focus is None:
                root.deiconify()
            else:
                focus.reveal(root)
            root.update_idletasks()
            resize=getattr(self,'resize_controller',None)
            if resize is not None:resize.prime()
            root.update_idletasks()
            for key,page in self.pages.items():
                self.switch_tab(key)
                closed=tuple(name for name,row in page.sections.items() if not row['opened'])
                page.batching=True
                for name in closed:self.set_fold(name,True,remember=False,page=page)
                page.batching=False
                self.arrange_sections(page)
                root.update_idletasks()
                if key=='overlays':
                    for name in PREVIEW_SECTIONS:self.prepare_preview(name,actual=True)
                self.search_rows(page)
                if closed:
                    page.batching=True
                    for name in closed:self.set_fold(name,False,remember=False,page=page)
                    page.batching=False
                    self.arrange_sections(page)
                    root.update_idletasks()
            self.switch_tab(selected)
            self.start_warmups()
            self.owner.prepare_advisor_search()
            root.update_idletasks()
            self.preview_pending.clear()
        finally:
            self.preparing_main=False
            cache=getattr(self,'scroll_cache',None)
            if cache is not None:cache.prime()
            set_main_opacity(root, normal_alpha)
            if cache is not None:
                # Revealing the window (and the first auto-scale Configure)
                # can invalidate material captured while it was hidden.
                # Re-seed the actual visible size shortly afterwards so wheel
                # and thumb drags have owned frames from the first gesture.
                def prime_visible():
                    if not cache.closed and not cache.ready:
                        cache.prime()
                root.after(180, prime_visible)

    def prepare_preview(self,section,*,actual=False):
        page=self.pages['overlays']
        row=page.sections[section]
        total=max(400,(row.get('workspace_width') or self.viewport.winfo_width())-52)
        weights={'hud':(4,9),'navigation':(6,11),'intelligence':(6,11)}
        right,both=weights[section]
        width=total if section=='intelligence' and total<800 else round(total*right/both)
        canvas={'hud':page.card_canvas,'navigation':page.map_canvas,
                'intelligence':page.intelligence_preview.canvas}[section]
        if actual and canvas.winfo_width()>160:width=canvas.winfo_width()
        if section=='hud':
            self.paint_card_preview(page.card_canvas,extent=(width,page.card_canvas.winfo_reqheight()))
        elif section=='navigation':
            self.paint_map(page.map_canvas,extent=(width,page.map_canvas.winfo_reqheight()))
        elif page.intelligence_preview is not None:
            preview=page.intelligence_preview
            preview.refresh(extent=(width,preview.canvas.winfo_reqheight()))
        cache=getattr(self,'scroll_cache',None)
        if cache is not None:cache.touch()

    def repaint_scroll_viewport(self, *, flush=False):
        if self.preparing_main:return
        from .resize_native import invalidate_viewport
        invalidate_viewport(self.viewport, flush=flush)

    def set_fold(self, key, opened, remember=True, animate=False, page=None):
        cache=getattr(self,'scroll_cache',None)
        if cache is not None:cache.invalidate()
        if self.ready and remember:self.waves.cancel()
        if animate and self.ready:self.idle_work.bump()
        if self.ready and remember:
            self._close_tab_cover()
        super().set_fold(key, opened, remember, animate, page)
        if remember and self.ready:
            if self.fold_save_job is not None:
                self.window.after_cancel(self.fold_save_job)
            self.fold_save_job = self.window.after(160, self.save_folds)

    def save_folds(self):
        self.fold_save_job = None
        if self.idle_work.busy():
            self.fold_save_job=self.window.after(95,self.save_folds)
            return
        preferences = self.owner._load_user_preferences()
        preferences['ui_sections'] = dict(self.section_states)
        self.owner._save_user_preferences(preferences)

    def paint_previews(self):
        from time import monotonic
        self.paint_job = None
        resize = getattr(self,'resize_controller',None)
        if resize is not None and resize.waiting and not resize.applying:return
        page=self.page
        if page is None or page.key!='overlays':
            self.preview_pending.clear()
            return
        self.preview_pending.intersection_update(key for key in PREVIEW_SECTIONS
            if page.sections[key]['in_view'] and page.sections[key]['opened'])
        if not self.preview_pending:return
        remaining = getattr(self.owner,'_resize_busy_until',0)-monotonic()
        if resize is not None and resize.applying:remaining=0
        else:remaining=max(remaining,getattr(self.owner,'_hud_ui_quiet_until',0)-monotonic())
        work=getattr(self,'idle_work',None)
        if work is not None and work.busy():
            remaining=max(remaining,.045)
        if remaining > 0:
            self.paint_job = self.window.after(max(12,round(remaining*1000)),self.paint_previews)
            return
        ordered=(page.selected_section,*PREVIEW_SECTIONS)
        section=next(key for key in ordered if key in self.preview_pending)
        self.preview_pending.remove(section)
        if section=='intelligence':
            page.intelligence_preview.refresh()
        else:
            canvas=page.card_canvas if section=='hud' else page.map_canvas
            if canvas.winfo_ismapped() and canvas.winfo_width()>160:
                painter=self.paint_card_preview if section=='hud' else self.paint_map
                painter(canvas)
        if self.preview_pending and self.paint_job is None:
            self.paint_job=self.window.after(16,self.paint_previews)

    def edit_workspace(self):
        return self.workspace.edit()

    def save_motion(self):
        on = self.motion_enabled.get()
        self.motion.set_enabled(on)
        self.waves.cancel()
        self.store_motion_preference('ui_motion', on)
        from software_sound import play_toggle
        play_toggle(self.owner,on)

    def save_wave(self):
        on = self.wave_enabled.get()
        self.waves.set_enabled(on)
        self.store_motion_preference('ui_section_wave', on)
        from software_sound import play_toggle
        play_toggle(self.owner, on)

    def save_background_motion(self):
        value = self.background_motion_quiet.get()
        self.motion.set_background_quiet(value)
        self.store_motion_preference('ui_background_quiet', value)
        from software_sound import play_toggle
        play_toggle(self.owner,value)

    def store_motion_preference(self, key, value):
        self.motion_preferences[key] = value
        self.idle_work.schedule('motion-preferences', self.flush_motion_preferences)

    def flush_motion_preferences(self):
        if self.motion_preferences:
            prefs = self.owner._load_user_preferences()
            prefs.update(self.motion_preferences)
            if self.owner._save_user_preferences(prefs) is not False:
                self.motion_preferences.clear()

    def about_controls(self, parent):
        panel = tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        panel.pack(fill='x', pady=(0, 8), padx=(0, 4))
        text(panel, '界面与动效', fg=GOLD, bold=True, size=15).pack(anchor='w', padx=14, pady=(8, 3))
        self.chip(panel, '界面动效', self.motion_enabled, self.save_motion, GOLD,
                  key='ui_motion').pack(side='left', padx=14, pady=(0, 8))
        self.chip(panel, '区块波纹', self.wave_enabled, self.save_wave, GOLD,
                  glyph='radar').pack(side='left', padx=5, pady=(0, 8))
        self.chip(panel, '失焦时停止动效', self.background_motion_quiet, self.save_background_motion, GOLD, key='ui_background_quiet').pack(side='left', padx=5, pady=(0, 8))
        action(panel, '游戏文件补丁…', self.owner.open_patch_manager, accent=MUTED).pack(side='right', padx=14, pady=(0, 8))


class CrownwatchLayout:
    """Keep UI routing separate from the original feature implementation."""
    def setup_ui(self):
        MainWindow(self, self._desktop_cheats, self._desktop_version, self._desktop_teleports)

    def switch_tab(self, tab_id):
        return self._crownwatch_ui.switch_tab(tab_id)

    def fit_page_width(self, tab):
        presentation = getattr(self, '_crownwatch_ui', None)
        if presentation is not None and presentation.page is not None:
            from .detail_widgets import Flow
            def reflow(parent):
                for widget in parent.winfo_children():
                    if isinstance(widget, Flow):
                        widget.layout()
                    reflow(widget)
            reflow(self.root)
            presentation.layout_header()
            presentation.arrange_sections(presentation.page)
            presentation.queue_previews()

    def _defer_resize_paint(self):
        # The approved viewport owns native scrolling and resize composition.
        ui = self._crownwatch_ui
        if not getattr(getattr(ui,'resize_controller',None),'waiting',False):ui.queue_view()

    def _finish_confirmed_close(self):
        presentation = self._crownwatch_ui
        if presentation.fold_save_job is not None:
            self.root.after_cancel(presentation.fold_save_job)
            presentation.save_folds()
        return super()._finish_confirmed_close()

    def _update_theme_buttons_ui(self):
        ui = self._crownwatch_ui
        for key, item in self.theme_buttons.items():
            selected = key == self.current_theme
            color = item['fg']
            button = item['btn']
            button.configure(fg=color if selected else MUTED,
                             bg=rgb_mix(PANEL,color,.25 if selected else .035))
            button._control_accent = color
            control_border(ui.motion,button,color if selected else LINE)
        ui.queue_previews()
        cache=getattr(ui,'scroll_cache',None)
        if cache is not None:cache.invalidate()

    def style_dialog_on_map(self, event):
        super().style_dialog_on_map(event)
        if not isinstance(event.widget, tk.Misc):
            return
        top = event.widget.winfo_toplevel()
        if (not isinstance(top, tk.Toplevel) or top is getattr(self.overlay, 'top', None)
                or getattr(top, '_advisor_interactive', False) or top.overrideredirect()
                or getattr(event.widget, '_crownwatch_palette', False)):
            return
        from .dialogs import theme
        pending=top.__dict__.setdefault('_crownwatch_style_pending',set())
        pending.add(event.widget)
        if getattr(top, '_crownwatch_style_job', None):return
        def apply():
            if top.winfo_exists():
                top._crownwatch_style_job = None
                targets=tuple(pending)
                pending.clear()
                if top in targets or not getattr(top,'_crownwatch_palette',False):
                    theme(top)
                else:
                    theme(top,targets=targets)
        if not getattr(top, '_crownwatch_theme_cleanup', False):
            top._crownwatch_theme_cleanup = True
            def cleanup(event):
                job = getattr(top, '_crownwatch_style_job', None)
                if event.widget is top and job:
                    top.after_cancel(job)
                    top._crownwatch_style_job = None
            top.bind('<Destroy>', cleanup, add='+')
        top._crownwatch_style_job = top.after_idle(apply)

    def update_cheat_ui(self, cheat_id):
        result = super().update_cheat_ui(cheat_id)
        presentation = getattr(self, '_crownwatch_ui', None)
        if presentation is not None:
            presentation.paint_feature(cheat_id)
            cache=getattr(presentation,'scroll_cache',None)
            if cache is not None:cache.touch()
        return result

    def toggle_cheat(self, cheat_id, *args, **kwargs):
        presentation = getattr(self, '_crownwatch_ui', None)
        waves = getattr(presentation, 'waves', None)
        request = None
        if waves is not None and waves.enabled:
            play_beep = args[0] if args else kwargs.get('play_beep', True)
            origin = args[1] if len(args) > 1 else kwargs.get('diagnostic_origin', 'user')
            widget = self.cheat_widgets.get(cheat_id, {}).get('button')
            if play_beep and origin == 'user' and getattr(widget, '_wave_section', None) is not None:
                scene = self._advisor_context()
                request = waves.begin(widget, lambda: bool(self.cheat_states.get(cheat_id)),
                                      scope=lambda: self._advisor_context() == scene)
        result = super().toggle_cheat(cheat_id, *args, **kwargs)
        if result is False and request is not None:
            waves.discard(request)
        elif result is not False and presentation is not None:
            cache=getattr(presentation,'scroll_cache',None)
            if cache is not None:cache.touch()
        return result

    def sync_specialist_row(self, theme):
        result = super().sync_specialist_row(theme)
        ui = getattr(self, '_crownwatch_ui', None)
        workspace = getattr(ui, 'workspace', None)
        if workspace is not None:
            workspace.refresh_specialist()
        cache=getattr(ui,'scroll_cache',None)
        if cache is not None:cache.touch()
        return result

    def switch_devtool_category(self, target_sid):
        self._devtool_view = target_sid
        self._devtool_focus = None
        presentation = self._crownwatch_ui
        cache=getattr(presentation,'scroll_cache',None)
        if cache is not None:cache.invalidate()
        page = presentation.pages['devtools']
        for key, row in page.sections.items():
            row['visible'] = target_sid == 'all' or target_sid == key
        presentation.arrange_sections(page)
        if target_sid != 'all':
            presentation.goto(target_sid)

    def _hud_dark_button(self, parent, caption, command, width):
        presentation = getattr(self, '_crownwatch_ui', None)
        if presentation is None:
            return super()._hud_dark_button(parent, caption, command, width)
        return action(parent, caption, command, accent=self._desktop_accent(parent), pad=8, height=4)

    def _hud_dark_choice(self, parent, variable, values, command=None, width=12):
        presentation = getattr(self, '_crownwatch_ui', None)
        if presentation is None:
            return super()._hud_dark_choice(parent, variable, values, command, width)
        return presentation.choices(parent, variable, values, command, accent=self._desktop_accent(parent), width=width)

    def _desktop_workshop_button(self, parent, **options):
        """Render the original workshop command without changing its callback."""
        mark, caption = caption_parts(options.get('text', ''))
        caption, hotkey = split_hotkey(caption)
        accent = self._desktop_accent(parent)
        options.update(text=caption, bg=rgb_mix(PANEL, accent, .13), fg=accent,
                       activebackground=rgb_mix(PANEL, accent, .26), relief='flat', bd=0,
                       highlightbackground=rgb_mix(LINE, accent, .42), highlightcolor=accent,
                       font=('Microsoft YaHei UI', -13, 'bold'))
        options.pop('width', None)
        widget = OutlinedButton(parent, **options)
        if mark or hotkey:
            show_art(widget, self._crownwatch_ui.art.icon(mark, color=accent, hotkey=hotkey))
            icon = attach_icon(widget, mark or 'badge', accent, 17 if mark else None)
            widget.bind('<ButtonRelease-1>', lambda _: icon.tap(), add='+')
            widget.bind('<KeyPress-space>', lambda _: icon.tap(), add='+')
        return widget

    def _desktop_check(self, parent, **options):
        return self._crownwatch_ui.chip(parent, options['text'], options['variable'],
                                        options.get('command'), self._desktop_accent(parent))

    def _desktop_radio(self, parent, **options):
        return self._crownwatch_ui.radio(parent, options['text'], options['variable'],
                                         options['value'], options.get('command'), self._desktop_accent(parent))

    def paint_basic_button(self, key):
        result = super().paint_basic_button(key)
        ui = getattr(self, '_crownwatch_ui', None)
        if ui is not None:
            ui.paint_feature(key)
            cache=getattr(ui,'scroll_cache',None)
            if cache is not None:cache.touch()
        return result

    def paint_workshop_switch(self, code):
        super().paint_workshop_switch(code)
        selected = self._workshop_states.get(code)
        for button in self._workshop_buttons.get(code, ()):
            icon = getattr(button, '_review_icon', None)
            if icon is not None:
                icon.select(bool(selected))
        ui=getattr(self,'_crownwatch_ui',None)
        cache=getattr(ui,'scroll_cache',None)
        if cache is not None:cache.touch()

    @staticmethod
    def _desktop_accent(parent):
        while parent is not None:
            if hasattr(parent, '_crownwatch_accent'):
                return parent._crownwatch_accent
            parent = parent.master
        return GOLD
