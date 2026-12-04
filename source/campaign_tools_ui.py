"""Local kingdom archive and optional battle records on the existing worker."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
from functools import wraps
from pathlib import Path
import time
import tkinter as tk
from tkinter import font as tkfont, messagebox

from advisor_hud import (BG, PANEL, TEXT, GOLD, MUTED, RULE, GOOD, WARN, FACE,
                         SearchResults, QuietScrollbar, panel_button, wrapped_lines)
from campaign_journal import CampaignJournal
from save_vault import GameBuild, SaveVault
from ui_language import tr
from campaign_presentation import BattlePresentation,display_preferences
from software_sound import play_toggle, play_ui

from crownwatch_ui.dialogs import panel_button as desktop_panel_button
panel_button = desktop_panel_button

OPTIONS = ('history', 'battle', 'garrison', 'blessings', 'auto_backup')
LABELS = {'history': '跨岛历史记录', 'battle': '战斗简报记录', 'garrison': '城墙驻军详情',
          'blessings': '神像与沙漏状态', 'auto_backup': '自动回档点'}


def date_text(value):
    try:
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(float(value)))
    except (TypeError, ValueError, OverflowError, OSError):
        return tr('时间未知')


def build_text(build):
    if not build.version and not build.revision:
        return tr('未知')
    version = build.version or tr('未知')
    return f'{version} · {tr("构建")} {build.revision}' if build.revision else version


def restore_text(check, created):
    title = tr('恢复整份存档')
    warning = {
        'different': '游戏版本或构建与回档点不一致。回档可能导致无法读档或损坏存档。',
        'unknown': '缺少游戏版本或构建记录，无法核对一致性。回档可能导致无法读档或损坏存档。',
        'same': '游戏版本与构建一致。',
    }[check.status]
    if (check.status == 'different' and check.snapshot.version == check.installed.version
            and check.snapshot.revision == check.installed.revision):
        warning = '版本号相同，但核心游戏文件不同。回档可能导致无法读档或损坏存档。'
    versions = (
        tr('建立回档点时') + '  ' + build_text(check.snapshot),
        tr('当前安装') + '  ' + build_text(check.installed),
    )
    return title, '\n'.join((date_text(created), *versions, '', tr(warning), '',
                              tr('恢复所有战役与挑战槽位？恢复前会保留当前存档。')))


def archive_lines(value,font,width):
    """Prefer whole English words; long hashes and Chinese still wrap fully."""
    result=[]
    for paragraph in str(value).split('\n'):
        if ' ' not in paragraph:
            result.extend(wrapped_lines(paragraph,font,width));continue
        line=''
        for word in paragraph.split(' '):
            candidate=line+' '+word if line else word
            if line and font.measure(candidate)>width:
                result.append(line);line=word
            else:line=candidate
            if font.measure(line)>width:
                pieces=wrapped_lines(line,font,width);result.extend(pieces[:-1]);line=pieces[-1]
        result.append(line)
    return tuple(result)


class ArchiveList(SearchResults):
    """Archive names wrap by words; long states have their own secondary line."""
    def set_rows(self,rows,selected=None):
        rows=tuple(rows[:128]);same=rows==self._rows
        self._rows=rows
        self._selection=selected if selected is not None and 0<=selected<len(rows) else (0 if rows else None)
        if same and self._bounds:self._paint_selection();return
        self._draw(max(220,self.winfo_width()))

    def _draw(self,width):
        self._layout_width=width;self._render_count+=1;self.delete('all');self._bounds=[];self._items=[];self._distances=[]
        self._painted_selection=None;self._distance_values=[]
        self._selection_items=(self.create_rectangle(0,0,0,0,fill='#17344B',outline=''),self.create_line(12,0,12,0,fill=GOLD,width=1))
        y=0
        for row in self._rows:
            secondary=row.get('secondary','');distance=row.get('direction','')
            lane=0 if secondary else 90
            lines=archive_lines(row['name'],self.name_font,max(80,width-lane-44))
            sublines=archive_lines(secondary,self.meta_font,max(80,width-44)) if secondary else ()
            line_height=self.name_font.metrics('linespace')
            height=max(46,(len(lines)+len(sublines))*line_height+20)
            self._bounds.append((y,y+height))
            self._items.append(self.create_text(24,y+10,text='\n'.join(lines),anchor='nw',font=self.name_font,fill=TEXT))
            if secondary:self.create_text(24,y+10+len(lines)*line_height,text='\n'.join(sublines),anchor='nw',font=self.meta_font,fill=row.get('state_color',MUTED))
            self._distances.append(self.create_text(width-16,y+12,text=distance,anchor='ne',font=self.number_font,fill=MUTED))
            self._distance_values.append(distance)
            self.create_line(24,y+height-1,width-16,y+height-1,fill=RULE);y+=height
        if not self._rows:self.create_text(24,24,text=tr('尚无记录'),anchor='nw',font=self.name_font,fill=MUTED)
        self.configure(scrollregion=(0,0,width,max(1,y)),yscrollincrement=23)
        self._paint_selection()


class ArchiveSheet(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, bg=BG, highlightthickness=0, width=1, height=1)
        self.heading = tkfont.Font(self, family=FACE, size=-23, weight='bold')
        self.body = tkfont.Font(self, family=FACE, size=-14)
        self.meta = tkfont.Font(self, family=FACE, size=-14)
        self.numeric = tkfont.Font(self, family='Consolas', size=-25)
        self.data = None
        self.bind('<Configure>', lambda e: self._draw())
        self.bind('<MouseWheel>', lambda e: (self.yview_scroll(-int(e.delta/120), 'units'), 'break')[-1])

    def present(self, title, subtitle='', metrics=(), groups=()):
        value = (title, subtitle, tuple(metrics), tuple(groups))
        if value == self.data:
            return
        self.data = value
        self.yview_moveto(0)
        self._draw()

    def _draw(self):
        from crownwatch_ui.report_pages import sheet
        return sheet(self)


def campaign_close_guard(method):
    @wraps(method)
    def close(owner):
        if not hasattr(owner, '_campaign_options'):
            return method(owner)
        if getattr(owner, '_campaign_closing', False):
            return
        owner._campaign_closing = True
        def finish():
            pending = owner._campaign_future
            if pending and not pending.done():
                owner.root.after(50, finish)
                return
            owner._campaign_drain()
            try:
                return method(owner)
            finally:
                owner._campaign_closing = False
                if getattr(owner,'running',False):owner._advisor_wake()
        return finish()
    return close


class CampaignToolsUI:
    def finish_campaign_on_close(self,finish):
        """Stop and flush only after exit has passed all refusal paths."""
        if not hasattr(self,'_campaign_options'):
            return finish()
        journal=getattr(self,'_campaign_journal',None)
        if not journal:
            return finish()
        try:
            journal.stop('软件关闭')
            prepared=journal.prepared(force=True)
            if prepared and self._campaign_submit('flush',lambda:journal.write(*prepared)):
                def wait_flush():
                    pending=self._campaign_future
                    if pending and not pending.done():
                        self.root.after(50,wait_flush);return
                    self._campaign_drain();finish()
                self.root.after(50,wait_flush)
                return None
        except Exception as error:
            self.log('[王国档案] 关闭时保存未完成：'+str(error))
        return finish()

    def _campaign_capture_context(self):
        if not (getattr(self.hooker,'h_process',0) and getattr(self,'_protected_scene_was_ready',False)):
            return {}
        return dict(getattr(getattr(self,'_save_identity_reader',None),'latest',None) or {})

    def campaign_diagnostic_report(self):
        reader=getattr(getattr(self,'_advisor_reader',None),'campaign',None)
        journal=getattr(self,'_campaign_journal',None)
        vault=getattr(self,'_campaign_vault',None)
        fronts=getattr(reader,'garrison',None)
        observer=getattr(reader,'battle_observer',None);counters=getattr(reader,'battle_counters',None)
        return dict(options=dict(getattr(self,'_campaign_options',{})),pending=getattr(self,'_campaign_future_kind',None),
            presentation=dict(getattr(self,'_campaign_display',{})),
            battle_hud_visible=bool(getattr(getattr(self,'overlay',None),'campaign_battle',None)),
            reader_metrics=dict(getattr(reader,'metrics',{})),history_loaded=journal is not None,
            battle_event_metrics=dict(getattr(observer,'metrics',{})),battle_counter_metrics=dict(getattr(counters,'metrics',{})),
            garrison_metrics=dict(pending=bool(fronts and fronts.pending),processed=getattr(fronts,'processed',0)),
            history_error=bool(journal and journal.error),vault_error=bool(vault and vault.error),
            history_revision=getattr(journal,'revision',None),history_written=getattr(journal,'written',None),
            battle_observing=bool(journal and journal.active),
            scope='counts_and_state_only_no_save_files_or_history_content')

    def init_campaign_tools(self, prefs):
        values = prefs.get('campaign_tools', {})
        values = values if isinstance(values, dict) else {}
        self._campaign_options = {key: values.get(key, False) is True for key in OPTIONS}
        if hasattr(self,'hooker'):self.hooker._battle_observation_requested = False
        self._campaign_vars = {key: tk.BooleanVar(self.root, value=value) for key, value in self._campaign_options.items()}
        self._campaign_window = None
        self._campaign_tab = 'vault'
        self._campaign_vault = self._campaign_journal = None
        self._campaign_future = None
        self._campaign_future_kind = None
        self._campaign_due = 0.
        self._campaign_auto_due = 0.
        self._campaign_rows = []
        self._campaign_selection = None
        self._campaign_note = ''
        self._campaign_deferred=None
        self._campaign_view_signature = None
        self._campaign_save_key = None
        self._campaign_epoch=0
        self._campaign_stop_pending=False
        self._campaign_display=display_preferences(prefs.get('campaign_display'))
        self._campaign_presentation=BattlePresentation()
        self._campaign_blessing_expanded=False;self._campaign_blessing_scope=None
        self._campaign_mode_var=tk.StringVar(self.root,value=self._campaign_display['battle_mode'])
        self._campaign_duration_var=tk.StringVar(self.root,value=str(self._campaign_display['battle_duration']))

    def build_campaign_controls(self, parent):
        row = tk.Frame(parent, bg=parent.cget('bg'))
        row.pack(fill='x', pady=(6, 0))
        for index, key in enumerate(('history', 'battle', 'garrison', 'blessings')):
            getattr(self, '_desktop_check', tk.Checkbutton)(row, text=tr(LABELS[key]), variable=self._campaign_vars[key],
                command=lambda key=key: self.campaign_option_changed(key), fg=TEXT, bg=row.cget('bg'),
                activebackground=row.cget('bg'), activeforeground=GOLD, selectcolor=PANEL,
                font=(FACE, 9)).grid(row=index//2, column=index%2, sticky='w', padx=(0, 18), pady=2)
        from tkinter import ttk
        display=tk.Frame(parent,bg=parent.cget('bg'));display.pack(fill='x',pady=(3,0))
        tk.Label(display,text=tr('战报展示'),bg=display.cget('bg'),fg=MUTED,font=(FACE,9)).pack(side='left',padx=(0,8))
        for value,label in (('button','按钮'),('panel','面板')):
            getattr(self, '_desktop_radio', tk.Radiobutton)(display,text=tr(label),variable=self._campaign_mode_var,value=value,
                command=self.campaign_display_changed,bg=display.cget('bg'),fg=TEXT,selectcolor=PANEL,
                activebackground=display.cget('bg'),font=(FACE,9)).pack(side='left',padx=(0,8))
        tk.Label(display,text=tr('面板时长'),bg=display.cget('bg'),fg=MUTED,font=(FACE,9)).pack(side='left',padx=(4,6))
        from crownwatch_ui.modal_shell import choice
        duration=choice(display,self._campaign_duration_var,(15,30,45,60,90,120),self.campaign_display_changed,width=5)
        duration.pack(side='left')
        tk.Label(display,text=tr('秒'),bg=display.cget('bg'),fg=MUTED,font=(FACE,9)).pack(side='left',padx=(4,0))
        if any(self._campaign_options.get(k) for k in ('history', 'battle', 'blessings','garrison')):
            self._advisor_wake()

    def campaign_option_changed(self, key):
        self._campaign_options[key] = bool(self._campaign_vars[key].get())
        self._campaign_sync_observer()
        self._campaign_epoch+=1
        self._campaign_due=0.
        if key in ('history','battle') and self._campaign_journal is not None:self._campaign_stop_pending=True
        prefs = self._load_user_preferences()
        prefs['campaign_tools'] = dict(self._campaign_options)
        self._save_user_preferences(prefs)
        self._advisor_epoch += 1
        self._advisor_facts = {}
        self._advisor_wake()
        self._campaign_view_signature = None
        self._campaign_sync_hud()
        play_toggle(self,self._campaign_options[key])

    def campaign_display_changed(self):
        try:duration=int(self._campaign_duration_var.get())
        except (ValueError,TypeError):duration=45
        self._campaign_display=display_preferences(dict(battle_mode=self._campaign_mode_var.get(),battle_duration=duration))
        prefs=self._load_user_preferences();prefs['campaign_display']=dict(self._campaign_display);self._save_user_preferences(prefs)

    def _campaign_sync_observer(self):
        if not hasattr(self,'hooker'):return
        enabled=bool(self._campaign_options.get('battle') and
            getattr(self,'_protected_scene_was_ready',False) and getattr(self.hooker,'h_process',0))
        previous=getattr(self.hooker,'_battle_observation_requested',False)
        self.hooker._battle_observation_requested=enabled
        if previous and not enabled:
            reader=getattr(getattr(self,'_advisor_reader',None),'campaign',None)
            if reader is not None:self._workshop_executor.submit(reader.close)

    def _campaign_sync_hud(self,now=None):
        if not hasattr(self,'_campaign_presentation'):return
        self._campaign_sync_observer()
        overlay=getattr(self,'overlay',None)
        if overlay is None:return
        scope=self._advisor_context();facts=getattr(self,'_advisor_facts',{})
        if getattr(self,'_campaign_blessing_scope',None)!=scope:
            self._campaign_blessing_scope=scope;self._campaign_blessing_expanded=False
        ready=bool(getattr(self.hooker,'h_process',0) and getattr(self,'_protected_scene_was_ready',False))
        visible=bool(ready and getattr(overlay,'hud_enabled',False) and getattr(self,'_hud_options',{}).get('hud',True)
            and not getattr(self,'_hud_pause_hidden',False) and getattr(self,'_hud_sampling_visible',True))
        valid=visible and tuple(facts.get('scope',())[:3])==scope[:3]
        state=self._campaign_presentation.value(scope,self._campaign_options['battle'] and ready,now)
        state=state if visible else None
        blessings=tuple(facts.get('blessings',())) if valid and self._campaign_options['blessings'] else ()
        garrisons=()
        overlay.garrison_detail_enabled=bool(self._campaign_options['garrison'])
        if hasattr(self,'sync_garrison_card'):self.sync_garrison_card(facts if valid else {},visible)
        values=(state,blessings,garrisons)
        expanded=bool(blessings and getattr(self,'_campaign_blessing_expanded',False))
        if getattr(overlay,'campaign_blessings_expanded',None)!=expanded:
            overlay.campaign_blessings_expanded=expanded
            overlay.campaign_hud_revision=getattr(overlay,'campaign_hud_revision',0)+1
        if values!=getattr(self,'_campaign_hud_values',None):
            self._campaign_hud_values=values
            overlay.campaign_battle,overlay.campaign_blessings,overlay.campaign_garrisons=values
            overlay.campaign_hud_revision=getattr(overlay,'campaign_hud_revision',0)+1
        self._advisor_pointer_override=bool(state) or bool(blessings) or bool(getattr(overlay,'garrison_card',None)) or any(self._advisor_alive(top) and top.state()!='withdrawn'
            for top in (getattr(self,'_advisor_window',None),getattr(self,'_advisor_search',None)))
        if (visible and hasattr(self,'garrison_active') and self.garrison_active() and
            getattr(self,'_advisor_timer',None) is None):self._advisor_wake()


    def campaign_hud_click(self,x,y,scope):
        if scope!=self._advisor_context() or not getattr(self.overlay,'hud_enabled',False):return False
        if getattr(self,'_hud_pause_hidden',False) or not getattr(self,'_hud_sampling_visible',True):return False
        from campaign_hud import battle_hit,blessing_hit
        from hud_compositor import input_frame
        shown=input_frame(self.overlay)
        if getattr(self.overlay,'campaign_blessings',()) and blessing_hit(shown,x,y):
            self._campaign_blessing_expanded=not getattr(self,'_campaign_blessing_expanded',False)
            self._campaign_sync_hud();self._hud_quick_signature=None;return True
        hit=battle_hit(shown,x,y)
        if not hit:return False
        changed=(self._campaign_presentation.page(hit['section'],hit['delta'],hit['limit'],hit['token'],hit['scope'])
            if hit.get('action')=='page' else self._campaign_presentation.toggle(hit['token'],scope))
        if changed:
            self._campaign_sync_hud();self._hud_quick_signature=None;return True
        return False

    def _campaign_submit(self, kind, operation):
        if self._campaign_future is not None:
            return False
        self._campaign_future_kind = kind
        self._campaign_future = self._workshop_executor.submit(operation)
        return True

    def _load_campaign_store(self):
        if self._campaign_vault is not None:
            return self._campaign_vault, None
        if self._campaign_future is None:
            from feedback import data_directory
            directory = data_directory()
            self._campaign_submit('load', lambda: (SaveVault(directory/'save_vault', build_provider=self._campaign_game_build),
                                                    CampaignJournal(directory/'campaign_journal.json')))
        return None, self._campaign_future if self._campaign_future_kind == 'load' else None

    def _campaign_game_build(self):
        from compatibility_checks import resolve_game_installation
        from game_fingerprint import CORE_FILES
        pid = self.hooker.find_process()
        root, _, process_error = resolve_game_installation(self.game_folder, pid)
        if root is None or (pid and process_error):
            return None
        try:
            report = self.hooker.fingerprint_collector.collect(root)
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        files = report['files']
        if files['KingdomTwoCrowns.exe']['status'] != 'ok':
            return None
        return dict(version=report['game_version'], revision=report['build_info'].get('Revision'),
                    hashes=[files[name].get('sha256') for name in CORE_FILES])

    def _campaign_confirm_restore(self, check, created):
        window = self._campaign_window
        if (getattr(self, '_campaign_closing', False) or not self._advisor_alive(window)
                or getattr(window, '_cw_warmed', False)):
            return
        title, detail = restore_text(check, created)
        self._campaign_restore_prompt_open = True
        try:
            accepted = messagebox.askyesno(title, detail, parent=window, default=messagebox.NO,
                                           icon=messagebox.QUESTION if check.status == 'same' else messagebox.WARNING)
        finally:
            self._campaign_restore_prompt_open = False
        if accepted and self._advisor_alive(window) and not getattr(self, '_campaign_closing', False):
            vault = self._campaign_vault
            self._campaign_submit('restore', lambda: vault.restore(check.key, confirmed=check))

    def _campaign_drain(self):
        future = self._campaign_future
        if not future or not future.done():
            return
        kind = self._campaign_future_kind
        self._campaign_future = None
        self._campaign_future_kind = None
        try:
            result = future.result()
            if kind == 'load':
                self._campaign_vault, self._campaign_journal = result
                self._campaign_note = self._campaign_vault.error or self._campaign_journal.error
            elif kind=='observe':
                if (isinstance(result,dict) and result.get('epoch')==self._campaign_epoch and
                    result.get('scope')==self._advisor_context() and self._campaign_options['battle']):
                    accepted=self._campaign_presentation.accept(result.get('completion'),self._advisor_context(),self._campaign_display)
                    self._campaign_sync_hud()
                    if accepted and getattr(getattr(self,'overlay',None),'campaign_battle',None):
                        play_ui(self,'battle_ready')
            elif kind == 'flush':
                self._campaign_journal.written = result
            elif kind in ('snapshot', 'auto'):
                self._campaign_note = tr('回档点已保存') if result else ''
                if kind=='snapshot' and result:
                    self._campaign_selection=result['id']
                    play_ui(self,'backup_saved')
            elif kind == 'inspect_restore':
                self._campaign_confirm_restore(*result)
            elif kind == 'restore':
                self._campaign_note = tr('整份存档已恢复；恢复前回档点已固定' if result.get('recovery') else '整份存档已恢复（原文件不存在）')
                # Existing exploration/profile state must not silently assert a
                # future state for the restored save. Historical entries keep
                # their observation date and are never presented as live.
                self._campaign_selection = None
            elif kind == 'pin':
                self._campaign_note = tr('固定状态已更新')
        except Exception as error:
            self._campaign_note = str(error)
            self.log('[王国档案] ' + str(error))
            if kind=='auto':self._campaign_auto_due=time.monotonic()+30.
            if kind == 'flush':
                # Retry at the bounded normal interval; never recurse forever
                # during close if the disk is full or the directory is readonly.
                self._campaign_journal.last_flush = time.monotonic()
                if getattr(self, '_campaign_closing', False):
                    self._campaign_journal.error = str(error)
        if kind not in ('observe','flush'):self._campaign_view_signature = None

    def campaign_tick(self, status, now=None):
        if not hasattr(self, '_campaign_options') or getattr(self, '_campaign_closing', False):
            return
        if hasattr(self,'_campaign_presentation'):self._campaign_sync_hud(now)
        opened = self._advisor_alive(self._campaign_window) and not getattr(self._campaign_window,'_cw_warmed',False)
        if not any(self._campaign_options[k] for k in ('history','battle','blessings','auto_backup')) and not opened and self._campaign_future is None and not getattr(self,'_campaign_stop_pending',False) and not getattr(self,'_campaign_deferred',None):
            return
        now = time.monotonic() if now is None else now
        self._campaign_drain()
        if getattr(self, '_campaign_restore_prompt_open', False):
            return
        needs_store=opened or any(self._campaign_options[k] for k in ('history','battle','auto_backup'))
        if self._campaign_vault is None and not needs_store:return
        if self._campaign_vault is None:
            self._load_campaign_store()
            return
        if self._campaign_future is None and self._campaign_deferred:
            action,key=self._campaign_deferred;self._campaign_deferred=None
            if opened or action=='snapshot':self._campaign_action(action,key)
        if self._campaign_options['auto_backup'] and now>=self._campaign_auto_due and self._campaign_future is None:
            self._campaign_auto_due=now+2.
            profile=self._campaign_capture_context()
            self._campaign_submit('auto',lambda:self._campaign_vault.auto_snapshot(profile))
        if now >= self._campaign_due and self._campaign_future is None and (self._campaign_options['history'] or self._campaign_options['battle'] or self._campaign_stop_pending):
            self._campaign_due = now + 1.
            facts = self._advisor_facts
            scope = facts.get('scope', ())
            ready = bool(getattr(self, '_protected_scene_was_ready', False) and self.hooker.h_process and
                         tuple(scope[:3]) == self._advisor_context()[:3])
            context = facts.get('campaign_context', {}) if ready else {}
            status = dict(status or {})
            opts = getattr(self, '_hud_options', {})
            status['_campaign_enemy_feed'] = bool(ready and opts.get('hud', True) and opts.get('map_master', True) and
                opts.get('minimap', True) and opts.get('map_enemies', True) and
                getattr(self, '_hud_sampling_visible', True) and not getattr(self, '_hud_pause_hidden', False))
            identity = getattr(getattr(self, '_save_identity_reader', None), 'latest', None) if ready else None
            journal=self._campaign_journal;epoch=self._campaign_epoch
            history=self._campaign_options['history'];battle=self._campaign_options['battle']
            context=dict(context);identity=dict(identity) if identity else None
            context['battle_phase']=facts.get('battle_phase',dict(verified=False))
            context['battle_counts']=facts.get('battle_counts')
            context['battle_roster']=facts.get('battle_roster')
            context['battle_events']=facts.get('battle_events')
            context['paused']=bool(context.get('paused') or getattr(self,'_hud_pause_hidden',False))
            source_scope=self._advisor_context()
            # No filtering, aggregation, deep copy or file flush on the Tk/
            # drawing thread. Inputs are frozen published snapshots, not reads.
            status['navigation']=dict(status.get('navigation') or {})
            status['front_walls']={key:dict(value) for key,value in (status.get('front_walls') or {}).items()}
            def observe():
                if epoch!=self._campaign_epoch:return
                serial=journal.completion_serial
                journal.update(identity,context,status,history=history,battle=battle,now=now)
                prepared=journal.prepared(now)
                if prepared:journal.written=journal.write(*prepared)
                if journal.completion_serial!=serial:
                    return dict(completion=journal.completed,epoch=epoch,scope=source_scope)
            self._campaign_submit('observe',observe)
            self._campaign_stop_pending=False
        if opened and (now >= getattr(self,'_campaign_view_due',0.) or self._campaign_view_signature is None):
            self._campaign_view_due=now+1.
            self._campaign_refresh()

    def open_campaign_tools(self):
        from crownwatch_ui.report_pages import archive
        return archive(self)

    def _campaign_choose_tab(self, tab):
        from crownwatch_ui.report_pages import archive_tab
        return archive_tab(self, tab)

    def _campaign_pick(self):
        selected = self._campaign_list.curselection()
        if selected and selected[0] < len(self._campaign_rows):
            self._campaign_selection = self._campaign_rows[selected[0]][0]
            self._campaign_show(self._campaign_rows[selected[0]][1])

    def _campaign_refresh(self):
        vault = self._campaign_vault
        journal = self._campaign_journal
        self._campaign_status.configure(text=tr('处理中') if self._campaign_future and self._campaign_future_kind in ('load','snapshot','pin','inspect_restore','restore') else '')
        self._campaign_notice.configure(text=self._campaign_note)
        if self._campaign_note:
            if not self._campaign_notice.winfo_manager():self._campaign_notice.pack(fill='x',padx=20,pady=(0,12))
        else:self._campaign_notice.pack_forget()
        # Do not acquire the vault's file-operation lock on the Tk thread.
        if self._campaign_future and self._campaign_future_kind in ('snapshot','auto','inspect_restore','restore','pin','observe','flush'):
            return
        if vault is None or journal is None:
            self._campaign_sheet.present(tr('正在读取本地档案'))
            return
        tab = self._campaign_tab
        saves = journal.data['saves']
        if tab in ('islands', 'battles'):
            keys = tuple(saves)
            if self._campaign_save_key not in saves:
                self._campaign_save_key = next(iter(saves), None)
            signature = (keys, tuple(r['label'] for r in saves.values()))
            if getattr(self, '_campaign_filter_signature', None) != (tab, signature) or not self._campaign_filter.winfo_children():
                self._campaign_filter_signature = (tab, signature)
                for child in self._campaign_filter.winfo_children():child.destroy()
                if keys:
                    choices = {saves[key]['label']+' · '+key[:6]: key for key in keys}
                    self._campaign_save_var.set(next(name for name, key in choices.items() if key == self._campaign_save_key))
                    def choose(name):
                        self._campaign_save_key = choices[name]
                        self._campaign_selection = None
                        self._campaign_view_signature = None
                        self._campaign_refresh()
                    menu = tk.OptionMenu(self._campaign_filter, self._campaign_save_var, *choices, command=choose)
                    menu.configure(bg=PANEL, fg=TEXT, activebackground=PANEL, activeforeground=GOLD,
                                   bd=0, highlightthickness=0, font=(FACE, -18))
                    menu['menu'].configure(bg=PANEL, fg=TEXT, activebackground=RULE, activeforeground=TEXT, font=(FACE, -18))
                    menu.pack(side='left', pady=(0, 8))
        rows = []
        if tab == 'vault':
            for r in vault.listing():
                stamp=date_text(r['created'])
                caption=stamp[:10]+'\n'+stamp[11:]+'\n'+tr(r['reason'])+('  ◆' if r['pinned'] else '')
                rows.append((r['id'], r, dict(name=caption,
                                             direction=f"{r['size']/1024/1024:.1f} MB")))
        elif tab == 'islands':
            data = saves.get(self._campaign_save_key, {}).get('islands', {})
            for key, r in sorted(data.items(), key=lambda item: item[1].get('observed', 0), reverse=True):
                rows.append((key, r, dict(name=tr('第 {n} 岛').format(n=r['island']), direction=date_text(r['observed'])[5:10])))
        elif tab == 'battles':
            data = saves.get(self._campaign_save_key, {}).get('battles', ())
            for index, r in reversed(tuple(enumerate(data))):
                rows.append((str(index), r, dict(name=tr('第 {n} 岛').format(n=r['island'])+' · '+tr(r['result']), direction=date_text(r['time'])[5:10])))
        else:
            for index, r in enumerate(self._advisor_facts.get('blessings', ())):
                color=GOOD if r['status'] in ('已激活','运转中') else WARN if r['status'] in ('待献币','破裂') else MUTED
                rows.append((str(index), r, dict(name=tr(r['name']), direction='',secondary=tr(r['status']),state_color=color)))
        rows = rows[:128]
        signature = (tab, self._campaign_save_key, tuple((key, str(row)) for key, row, _ in rows))
        if signature == self._campaign_view_signature:
            return
        self._campaign_view_signature = signature
        self._campaign_rows = rows
        index = next((i for i, r in enumerate(rows) if r[0] == self._campaign_selection), 0) if rows else None
        self._campaign_list.set_rows([r[2] for r in rows], selected=index)
        if index is not None:
            self._campaign_selection = rows[index][0]
            self._campaign_show(rows[index][1])
        else:
            label = {'vault': '尚无回档点', 'islands': '尚无已探索岛屿记录', 'battles': '尚无已结束的战斗记录',
                     'blessings': '当前没有已探索的神像或沙漏状态'}[tab]
            self._campaign_sheet.present(tr(label))

    def _campaign_show(self, row):
        tab = self._campaign_tab
        if tab == 'vault':
            self._campaign_sheet.present(date_text(row['created']), tr('空文件备份' if row['size']==0 else '完整存档 · 包含所有战役与挑战槽位'),
                ((tr('大小'), f"{row['size']/1024/1024:.1f} MB", TEXT), (tr('保留'), tr('已固定' if row['pinned'] else '自动轮换'), GOLD)),
                ((tr('创建方式'), tr(row['reason'])), (tr('采集时'), row.get('label', '')),
                 (tr('建立回档点时'), build_text(GameBuild.from_record(row.get('game_build')))),
                 (tr('完整性校验'), row['sha256'])))
        elif tab == 'islands':
            day = row.get('day')
            places = row.get('places', ())
            groups=[]
            if row.get('fronts'):
                groups.append((tr('前沿耐久'),'\n'.join(tr(p['side'])+'  '+f"{p['hp']:g} / {p['maximum']:g}" for p in row['fronts'])))
            groups.extend((p['name']+(' · Lv.'+str(p['level']) if p.get('level') is not None else ''),tr('坐标')+' '+str(p['x'])) for p in places)
            self._campaign_sheet.present(tr('第 {n} 岛').format(n=row['island']), tr('上次记录')+' · '+date_text(row['observed']),
                ((tr('累计天数'), str(day) if day is not None else '—', TEXT), (tr('已探索地点'), str(len(places)), GOLD)),
                tuple(groups) or ((tr('地点'), tr('尚无已探索地点记录')),))
        elif tab == 'battles':
            types = '\n'.join(name+'  '+str(n) for name, n in row.get('types', {}).items()) or tr('未采集分型')
            walls = '\n'.join(side+'  '+str(n)+'%' for side, n in row.get('walls', {}).items()) or tr('未采集前沿耐久')
            self._campaign_sheet.present(tr('第 {n} 岛').format(n=row['island'])+' · '+tr(row['result']),
                date_text(row['time'])+' · '+tr('观察不完整' if row['partial'] else '已观察时段'),
                ((tr('敌群观测峰值'), str(row['peak']), WARN), (tr('记录秒数'), str(row['seconds']), TEXT)),
                ((tr('分型观测峰值'), types), (tr('前沿最低耐久'), walls),
                 (tr('破墙记录'), ' / '.join(row.get('breaches', ())) or tr('未观察到破墙'))))
        else:
            self._campaign_sheet.present(tr(row['name']), tr(row['status']),
                ((tr('剩余天数'), str(row['days']) if row.get('days') is not None else '—', GOLD),),
                ((tr('位置'), tr('坐标')+' '+str(round(row['x'], 1))),))

    def _campaign_action(self, action, selected_key=None):
        selected_key=self._campaign_selection if selected_key is None else selected_key
        if getattr(self, '_campaign_restore_prompt_open', False):
            return
        if self._campaign_future:
            if action == 'restore' and getattr(self, '_campaign_future_kind', None) in ('inspect_restore', 'restore'):
                return
            self._campaign_deferred=(action,selected_key)
            self._campaign_note=tr('等待当前操作完成')
            return
        if self._campaign_vault is None:
            return
        vault = self._campaign_vault
        row = next((r for r in vault.listing() if r['id']==selected_key),None)
        if action == 'snapshot':
            context = self._campaign_capture_context()
            if context:context['island'] = self._advisor_facts.get('campaign_context', {}).get('island')
            self._campaign_submit('snapshot', lambda: vault.snapshot(context=context))
        elif action == 'pin' and row:
            self._campaign_submit('pin', lambda: vault.pin(row['id'], not row['pinned']))
        elif action == 'restore' and row:
            self._campaign_submit('inspect_restore', lambda: (vault.inspect_restore(row['id']), row['created']))
        self._campaign_refresh()
