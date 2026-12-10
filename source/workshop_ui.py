"""Confirmed switch UI, persisted acknowledgement masks, and asynchronous jobs."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
import concurrent.futures
import time
import tkinter as tk
from tkinter import ttk
from workshop_switches import SWITCH_LABELS, HIGH_RISK_COMMANDS
from workshop_runtime import CAPACITY_BLOCKED_COMMANDS, bind_scene_task, WorkshopSceneChanged, WorkshopUnavailable
from workshop_author_ui import WorkshopAuthorUI
from workshop_arena_ui import WorkshopArenaUI
from workshop_building_ui import WorkshopBuildingEditorUI
from software_sound import play_toggle, play_ui

WORKSHOP_NOTICE_VERSION=3
_STALE_WORKSHOP_POLL = object()


def _workshop_poll_scope(game):
    # Cached lifecycle fields only: status polling adds no remote memory reads.
    return (game.pid, getattr(game, '_process_generation', 0), getattr(game, '_scene_generation', 0))


def _query_workshop_scope(game, codes, scope):
    if _workshop_poll_scope(game) != scope:
        return _STALE_WORKSHOP_POLL
    result = game.query_workshop_switches(codes)
    if _workshop_poll_scope(game) != scope:
        return _STALE_WORKSHOP_POLL
    return result


class WorkshopUI(WorkshopAuthorUI, WorkshopArenaUI, WorkshopBuildingEditorUI):
    def build_demolition_controls(self,parent):
        self._demolition_snapshot=None;self._demolition_busy=False
        self._demolition_choices={};self._demolition_choice=tk.StringVar(master=self.root,value='请选择建筑')
        row=tk.Frame(parent,bg='#1E1627');row.pack(fill='x',pady=(4,2))
        tk.Label(row,text='建筑降级',bg='#1E1627',fg='#E8D4ED',font=('Microsoft YaHei UI',9,'bold')).pack(side='left',padx=(0,8))
        self._demolition_menu=self._hud_dark_choice(row,self._demolition_choice,('请选择建筑',),width=36)
        self._demolition_menu.pack(side='left',fill='x',expand=True)
        self._demolition_refresh=self._hud_dark_button(row,'刷新建筑',self.refresh_demolition,10)
        self._demolition_refresh.pack(side='left',padx=6)
        self._demolition_button=self._hud_dark_button(row,'降低一级',self.confirm_demolition,10)
        self._demolition_button.configure(fg='#F1B4AA');self._demolition_button.pack(side='left')
        self._downgrade_refund=tk.BooleanVar(master=self.root,value=bool(self._load_user_preferences().get('downgrade_refund',False)))
        def remember_refund():
            preferences=self._load_user_preferences();preferences['downgrade_refund']=self._downgrade_refund.get();self._save_user_preferences(preferences)
            play_toggle(self,self._downgrade_refund.get())
        desktop_checkbutton(parent,text='降级返还金币',variable=self._downgrade_refund,command=remember_refund,
            bg='#1E1627',fg='#E8D4ED',padx=8,pady=5).pack(anchor='w',pady=(2,5))
        tk.Label(parent,text='Ctrl+Z · 附近建筑降低一级',bg='#1E1627',fg='#B4A8BC',
                 font=('Microsoft YaHei UI',8),anchor='w').pack(fill='x',pady=(0,4))

    def _demolition_ready(self):
        from standalone_runtime import memory_allowed
        if not memory_allowed(self) or getattr(self,'_demolition_busy',False):return False
        if getattr(self,'_memory_busy',False) or getattr(self,'_memory_sampling_paused',False) or getattr(self,'_remote_pending',False):
            self.workshop_status_var.set('正在处理其他操作，请稍后再试');return False
        if not getattr(self,'_workshop_ack',{}).get('workshop_ack'):
            self.switch_tab('devtools');return False
        return True

    def _demolition_queue(self,operation,callback):
        self._demolition_busy=True
        for button in (self._demolition_button,self._demolition_refresh):button.configure(state='disabled')
        def run():
            with self.hooker._workshop_lock:return operation()
        future=self._workshop_executor.submit(bind_scene_task(self.hooker,run))
        def finish(result):
            self._demolition_busy=False
            for button in (self._demolition_button,self._demolition_refresh):
                if button.winfo_exists():button.configure(state='normal')
            if isinstance(result,Exception):
                self.log('[建筑降级失败] '+str(result))
                self.workshop_status_var.set(str(result));self.overlay.notify_workshop(str(result),False)
                self.overlay.workshop_notice=(str(result),False,time.monotonic()+8.)
                return
            callback(result)
        self._workshop_jobs.append((future,finish))

    def refresh_demolition(self):
        if not self._demolition_ready():return
        service=self.downgrade_service()
        self.workshop_status_var.set('正在读取可降级建筑…')
        def finish(value):
            from building_demolition import scope
            if scope(self.hooker)!=value['scope']:
                self._demolition_snapshot=None;self._demolition_choices={}
                self.workshop_status_var.set('地图已变化，请重新刷新建筑');return
            self._demolition_snapshot=value
            self._demolition_choices={f"{row['name']}   X {row['x']:+.1f}":row for row in value['rows']}
            # Distinct tier/position normally disambiguates; retain an ordinal
            # for multiple native objects at an identical rounded location.
            if len(self._demolition_choices)!=len(value['rows']):
                self._demolition_choices={f"{i+1}. {row['name']}   X {row['x']:+.1f}":row for i,row in enumerate(value['rows'])}
            values=tuple(self._demolition_choices) or ('暂无可降级建筑',)
            menu=self._demolition_menu
            options=menu.nametowidget(str(menu.cget('menu')))
            options.delete(0,'end')
            for label in values:options.add_radiobutton(label=label,variable=self._demolition_choice,value=label)
            self._demolition_choice.set(values[0])
            self.workshop_status_var.set(f"可降级建筑 {len(self._demolition_choices)} 处")
        self._demolition_queue(service.snapshot,finish)

    def confirm_demolition(self):
        if not self._demolition_ready():return
        if not self._workshop_ack.get('workshop_risk_ack'):
            self.workshop_status_var.set('请先确认工坊高风险操作');return
        target=self._demolition_choices.get(self._demolition_choice.get());snapshot=self._demolition_snapshot
        if not target or not snapshot:
            self.workshop_status_var.set('请先刷新并选择建筑');return
        from building_demolition import scope
        if scope(self.hooker)!=snapshot['scope']:
            self.workshop_status_var.set('地图已变化，请重新刷新建筑');return
        from tkinter import messagebox
        if not messagebox.askyesno('建筑降级',f"{target['name']} → Lv.{target['level']-1}\n\n"+('返还金币' if self._downgrade_refund.get() else '不退款'),parent=self.root,default='no'):return
        if not self._demolition_ready():return
        service=self.downgrade_service();token=snapshot['scope'];target=dict(target)
        self.workshop_status_var.set('正在降级，等待游戏确认…')
        self._demolition_snapshot=None;self._demolition_choices={};self._demolition_choice.set('请重新刷新建筑')
        def finish(result):
            ok,message=result
            self.workshop_status_var.set(message);self.overlay.notify_workshop(message,ok)
            self._workshop_refresh_due=0.;self._hud_last_signature=None
            self.log('[建筑降级] '+message)
            play_ui(self,'downgraded' if ok else 'error')
        refund=self._downgrade_refund.get()
        self._demolition_queue(lambda:service.downgrade(target,token,refund=refund),finish)

    def downgrade_service(self):
        from building_downgrade import BuildingDowngrade
        service=getattr(self.hooker,'_building_downgrade',None)
        if service is None:service=self.hooker._building_downgrade=BuildingDowngrade(self.hooker)
        return service

    def downgrade_nearby(self):
        if not self._demolition_ready():return
        if not self._workshop_ack.get('workshop_risk_ack'):
            self.overlay.notify_workshop('请先在工坊确认高风险操作',False);return
        service=self.downgrade_service()
        refund=self._downgrade_refund.get()
        def operation():
            target,token=service.nearest()
            return service.downgrade(target,token,refund=refund)
        def finish(result):
            ok,message=result;self.workshop_status_var.set(message)
            self.overlay.notify_workshop(message,ok);self.log('[建筑降级] '+message)
            play_ui(self,'downgraded' if ok else 'error')
            self._demolition_snapshot=None;self._demolition_choices={}
            self._demolition_choice.set('请重新刷新建筑')
            self._workshop_refresh_due=0.;self._hud_last_signature=None
        self._demolition_queue(operation,finish)

    def workshop_scrollbar(self,parent,command):
        # Copy only this scrollbar's elements; leave the app's current theme intact.
        style=ttk.Style(parent);name='KingdomWorkshop.Vertical.TScrollbar'
        for part in ('trough','thumb'):
            element=f'KingdomWorkshop.Vertical.Scrollbar.{part}'
            if element not in style.element_names():style.element_create(element,'from','clam',f'Vertical.Scrollbar.{part}')
        style.layout(name,[('KingdomWorkshop.Vertical.Scrollbar.trough',{'sticky':'ns','children':[
            ('KingdomWorkshop.Vertical.Scrollbar.thumb',{'expand':1,'sticky':'nswe'})]})])
        style.configure(name,background='#343B50',troughcolor='#12131A',bordercolor='#12131A',
            lightcolor='#343B50',darkcolor='#343B50',borderwidth=0,width=12)
        style.map(name,background=[('active','#46536B'),('pressed','#5C6B87')])
        return ttk.Scrollbar(parent,orient='vertical',command=command,style=name,takefocus=False)

    def layout_devtool_tabs(self,width):
        columns=8 if width>=1360 else 4 if width>=680 else 2 if width>=340 else 1
        if columns==getattr(self,'_devtool_nav_columns',None):return
        self._devtool_nav_columns=columns
        inner=self._devtool_nav_inner
        for i in range(8):inner.grid_columnconfigure(i,weight=1 if i<columns else 0,uniform='devnav')
        for i,row in enumerate(self.devtool_sub_buttons.values()):row['btn'].grid(row=i//columns,column=i%columns,sticky='ew')

    def paint_devtool_tabs(self,focus):
        if focus==getattr(self,'_devtool_focus',None):return
        self._devtool_focus=focus
        for sid,row in self.devtool_sub_buttons.items():
            row['btn'].configure(bg=row['bg'] if sid==focus else '#1E2235',fg='#FFFFFF' if sid==focus else row['fg'])

    def devtool_scrolled(self,scrollbar,first,last):
        scrollbar.set(first,last)
        if getattr(self,'_devtool_scroll_pending',False):return
        self._devtool_scroll_pending=True
        def update():
            self._devtool_scroll_pending=False
            if getattr(self,'_devtool_view','all')!='all' or not getattr(self,'devtool_sections',None):return
            canvas=self.canvases.get('devtools');box=getattr(self,'devtool_content_box',None)
            if not canvas or not box or not canvas.winfo_exists():return
            y=canvas.canvasy(0)+min(80,canvas.winfo_height()*.15);focus='all'
            for code,frame in self.devtool_sections.items():
                if frame.winfo_manager() and frame.winfo_y()+box.winfo_y()<=y:focus=code
            self.paint_devtool_tabs(focus)
        self.root.after_idle(update)

    def register_workshop_switch(self, button, code):
        if code not in SWITCH_LABELS:
            if code.startswith('TECH_') or code in ('TIME_INCREMENT','TIME_DECREMENT','TIME_RESET_NORMAL'):
                if not hasattr(self,'_workshop_control_buttons'):self._workshop_control_buttons={}
                self._workshop_control_buttons.setdefault(code,[]).append((button,button.cget('text'),button.cget('bg'),button.cget('fg')))
            return
        if not hasattr(self, '_workshop_buttons'):
            self._workshop_buttons = {}
            self._workshop_states = {}
            self._workshop_pending = set()
        self._workshop_buttons.setdefault(code, []).append(button)
        self.paint_workshop_switch(code)

    def paint_workshop_switch(self, code):
        if hasattr(self,'feature_memory'):self.cache_feature_memory()
        value = self._workshop_states.get(code)
        pending = code in self._workshop_pending
        text = '正在切换…' if pending else ('未检测' if value is None else ('开' if value else '关'))
        if code == 'CAM_MERGE_CAMS' and value is None and not pending:
            text = '仅双人 / 待检测'
        bg = '#4A3520' if pending else ('#163B2B' if value else '#282433')
        fg = '#FBBF24' if pending or value is None else ('#86EFAC' if value else '#CBD5E1')
        if code == 'DIR_DAY_NIGHT_TOGGLE' and 'day_night_pause' in getattr(self, 'cheat_widgets', {}):
            button = self.cheat_widgets['day_night_pause']['button']
            if pending or value is None:
                button.configure(text='正在切换…' if pending else '等待检测', state='disabled')
        for button in self._workshop_buttons.get(code, []):
            if button.winfo_exists():
                button.configure(text=f'{SWITCH_LABELS[code]}  【{text}】', bg=bg, fg=fg,
                    disabledforeground=fg, state='disabled' if pending or value is None else 'normal')

    def init_workshop_controls(self, outer, teleport_codes=()):
        self._workshop_teleports = set(teleport_codes)
        self._workshop_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix='workshop')
        self._workshop_jobs = []
        self._workshop_polling = False
        self._workshop_refresh_due = 0.0
        self._workshop_masks = {}
        self._workshop_ack = self._load_user_preferences()
        if self._workshop_ack.get('workshop_notice_version', 0) < WORKSHOP_NOTICE_VERSION:
            self._workshop_ack = dict(self._workshop_ack, workshop_ack=False, workshop_risk_ack=False)
        self.add_workshop_mask(outer, 'workshop_ack',
            '开发者工坊 · 使用前须知',
            '这些功能调用游戏的开发者工具，可能造成画面、人物或战役状态异常。'
            '建议新开专用测试存档，不要使用自己的旧档。部分操作不可逆，'
            '不稳定时还可能造成坏档；使用前请备份存档。')
        for section in ('unlocks', 'director', 'decay'):
            self.add_workshop_mask(self.devtool_sections[section], 'workshop_risk_ack',
                '战役与存档风险提醒',
                '伐木、摧毁传送门、解锁、出航和衰败模拟会永久改变战役进度。'
                '建议新开测试存档，不要使用自己的旧档。跳过正常流程可能造成'
                '不可逆的进度变化或存档损坏。请先备份存档，'
                '确认后再使用；关闭开关不能撤销这些操作。')
        editor = self.devtool_sections.get('buildings')
        if editor is not None:
            self.add_workshop_mask(editor, 'workshop_risk_ack', '建筑编辑与存档',
                '等级、施工和拆除可能写入存档。请使用已备份的单人测试档。')
        arena = self.devtool_sections.get('arena')
        if arena is not None:
            self.add_workshop_mask(arena, 'workshop_risk_ack', '生成单位与存档',
                '原版可能保存已生成的对象。请使用已备份的测试存档。停止批次只会取消尚未生成的对象。')
        self._workshop_tick_after=self.root.after(100, self.workshop_tick)

    def add_workshop_mask(self, parent, key, title, message):
        if self._workshop_ack.get(key, False):
            return
        mask = tk.Frame(parent, bg='#18120E', highlightbackground='#784B2E', highlightthickness=2)
        mask.place(x=0, y=0, relwidth=1, relheight=1)
        mask.lift()
        inner = tk.Frame(mask, bg='#18120E')
        inner.place(relx=.5, rely=.5, anchor='center', relwidth=.92)
        tk.Label(inner, text=title, font=('Microsoft YaHei UI', 12, 'bold'),
                 fg='#FBBF24', bg='#18120E').pack(pady=(0, 8))
        label = tk.Label(inner, text=message, font=('Microsoft YaHei UI', 9),
                        fg='#E2D4C5', bg='#18120E', justify='left', wraplength=700)
        label.pack(fill='x', pady=(0, 8))
        inner.bind('<Configure>', lambda event: label.configure(wraplength=max(180, event.width-12)))
        accepted = tk.BooleanVar(master=self.root, value=False)
        desktop_checkbutton(inner, text='已知晓，不再提示', variable=accepted,
            command=lambda: self.accept_workshop_mask(key, accepted.get()),
            font=('Microsoft YaHei UI', 10, 'bold'), bg='#18120E', fg='#FDE68A',
            activebackground='#18120E', activeforeground='#FFFFFF', selectcolor='#382418').pack()
        mask.ack_var = accepted
        self._workshop_masks.setdefault(key, []).append(mask)

    def accept_workshop_mask(self, key, accepted):
        if not accepted:
            return
        acknowledged=dict(self._workshop_ack);acknowledged[key]=True
        prefs = self._load_user_preferences()
        prefs[key] = True
        prefs['workshop_ack'] = bool(acknowledged.get('workshop_ack'))
        prefs['workshop_risk_ack'] = bool(acknowledged.get('workshop_risk_ack'))
        prefs['workshop_notice_version'] = WORKSHOP_NOTICE_VERSION
        if self._save_user_preferences(prefs) is False:
            import logging
            logging.getLogger('KingdomTrainer').warning('[WORKSHOP_NOTICE_SAVE_FAILED]')
            for mask in self._workshop_masks.get(key,()):mask.ack_var.set(False)
            if hasattr(self,'workshop_status_var'):self.workshop_status_var.set('设置未保存，请重试')
            return False
        self._workshop_ack=acknowledged
        for mask in self._workshop_masks.pop(key, []):
            if mask.winfo_exists():
                mask.destroy()
        self._workshop_refresh_due = 0.0

    def workshop_tick(self):
        self._workshop_tick_after=None
        if not getattr(self, 'running', True):
            if not getattr(self,'_close_waiting',False):
                self._workshop_executor.shutdown(wait=False, cancel_futures=True)
            return
        backlog=False
        try:
            from standalone_runtime import drain_ui
            from crownwatch_ui.idle_work import input_waiting
            backlog=drain_ui(self)
            if not getattr(self,'running',True):return
            if input_waiting():
                backlog=True
                return
            deadline=time.perf_counter()+.004
            for future, callback in list(self._workshop_jobs):
                if future.done():
                    if time.perf_counter()>=deadline or input_waiting():
                        backlog=True
                        break
                    self._workshop_jobs.remove((future, callback))
                    try:
                        result = future.result()
                    except Exception as error:
                        result = error
                        if not future.cancelled():
                            import logging
                            logger=logging.getLogger('KingdomTrainer')
                            if isinstance(error,WorkshopUnavailable):
                                logger.info('[WORKSHOP_UNAVAILABLE] callback=%s reason=%s',getattr(callback,'__name__','callback'),error)
                            else:
                                logger.error('[WORKSHOP_TASK_FAILED] callback=%s',getattr(callback,'__name__','callback'),
                                             exc_info=(type(error),error,error.__traceback__))
                    try:callback(result)
                    except Exception:
                        import logging
                        logging.getLogger('KingdomTrainer').exception('[WORKSHOP_CALLBACK_FAILED] Background queue remains active')
            visible = getattr(self, 'current_tab', None)
            from standalone_runtime import memory_allowed
            if hasattr(self, 'invalidate_management_views'):
                self.invalidate_management_views()
            if not memory_allowed(self):
                self._workshop_tick_paused = True
                return
            if hasattr(self, 'tick_management'):
                self.tick_management()
            general = visible == 'general' and memory_allowed(self)
            runtime = getattr(getattr(self,'hooker',None), '_workshop_runtime', None)
            clouds = getattr(runtime, '_cloud_visibility', None)
            cloud_owned = bool(clouds and clouds.owned)
            all_switches = visible == 'devtools' and self._workshop_ack.get('workshop_ack')
            if all_switches and self._workshop_ack.get('workshop_risk_ack'):
                ready = getattr(self, '_protected_scene_was_ready', False)
                if 'buildings' in self.devtool_sections:
                    self.update_building_catalogue(ready)
                if 'arena' in self.devtool_sections:
                    self.update_arena_catalogue(ready)
            if hasattr(self,'poll_feature_status'):self.poll_feature_status()
            if not getattr(self,'_memory_busy',False) and (general or all_switches or cloud_owned) and not self._workshop_polling:
                if time.monotonic() >= self._workshop_refresh_due and not self._workshop_pending:
                    self._workshop_polling = True
                    pid = self.hooker.pid
                    codes = None if all_switches else (
                        (('DIR_DAY_NIGHT_TOGGLE', 'SYS_SHOW_FPS', 'BUILD_ALL_AUTO') if general else ()) +
                        (('VIS_DISABLE_FOG',) if cloud_owned else ()))
                    scope = _workshop_poll_scope(self.hooker)
                    future = self._workshop_executor.submit(_query_workshop_scope, self.hooker, codes, scope)
                    self._workshop_jobs.append((future, lambda result: self.finish_workshop_poll(pid, result, scope)))
        except Exception:
            import logging
            logging.getLogger('KingdomTrainer').exception('[WORKSHOP_TICK_FAILED]')
        finally:
            if getattr(self, 'running', True):
                self._workshop_tick_after=self.root.after(20 if backlog else 100,self.workshop_tick)

    def finish_workshop_poll(self, pid, values, scope=None):
        self._workshop_polling = False
        self._workshop_refresh_due = time.monotonic() + 1.0
        if values is _STALE_WORKSHOP_POLL or (scope is not None and scope != _workshop_poll_scope(self.hooker)):
            return
        if pid != self.hooker.pid or isinstance(values, Exception):
            if isinstance(values, Exception):
                self.workshop_status_var.set('状态检测未完成，请保持战役地图运行后稍候。')
                self.workshop_status_label.configure(fg='#FBBF24')
            values = {code: None for code in self._workshop_buttons}
        controls=values.pop('_controls',None)
        if controls and controls.get('scope')==self.hooker.scene_identity():self.paint_workshop_controls(controls)
        for code, value in values.items():
            if code not in self._workshop_pending:
                self._workshop_states[code] = value
                self.paint_workshop_switch(code)
        self.sync_general_workshop_switches()

    def paint_workshop_controls(self,controls):
        from workshop_state import TECH_COMMANDS
        if controls==getattr(self,'_workshop_controls',None):return
        self._workshop_controls=controls
        speed=controls.get('speed');age=controls.get('age');selected=TECH_COMMANDS.get(age)
        speed_text='待检测' if speed is None else f'{speed:g}×'
        variable=getattr(self,'workshop_controls_var',None)
        if variable is not None:variable.set(f'流速 {speed_text}   ·   {controls.get("age_label","待检测")}')
        for code,rows in getattr(self,'_workshop_control_buttons',{}).items():
            for button,label,bg,fg in rows:
                if not button.winfo_exists():continue
                active=code==selected if code.startswith('TECH_') else code=='TIME_RESET_NORMAL' and speed is not None and abs(speed-1)<.001
                text=label
                if code=='TIME_INCREMENT':text='⏩ 快进  ·  '+speed_text
                elif code=='TIME_DECREMENT':text='⏪ 慢放  ·  '+speed_text
                elif code.startswith('TECH_'):text=label+('  ✓ 当前' if active else '')
                button.configure(text=text,bg='#164532' if active else bg,fg='#86EFAC' if active else fg)

    def sync_general_workshop_switches(self):
        if self._workshop_states.get('BUILD_ALL_AUTO') and self.cheat_states.get('super_build'):
            self.cheat_states['super_build'] = bool(self.hooker.core.Core_GetCheat(7))
            self.update_cheat_ui('super_build')
        actual = self._workshop_states.get('DIR_DAY_NIGHT_TOGGLE')
        if actual is not None:
            self.cheat_states['day_night_pause'] = actual
            self.update_cheat_ui('day_night_pause')
        elif 'day_night_pause' in self.cheat_widgets:
            self.cheat_widgets['day_night_pause']['button'].configure(text='等待检测', state='disabled')
        active = bool(self._workshop_states.get('SYS_SHOW_FPS'))
        before = bool(getattr(self, '_workshop_fps_active', False))
        self._workshop_fps_active = active
        if active and not before:
            self.update_workshop_fps()
        elif not active:
            self.workshop_fps_var.set('游戏帧率显示已关闭')
            if getattr(self, '_workshop_fps_after', None):
                self.root.after_cancel(self._workshop_fps_after)
                self._workshop_fps_after = None

    def map_teleport_action(self,target,scope):
        code=f'MAP_POINT:{target[0]}'
        if code in self._workshop_pending:return
        self._map_point_requests={code:(target,scope)}
        self.workshop_action(target[1],code)

    def build_workshop_calendar(self, parent):
        from calendar_rewind import PROMPT_PREFERENCE
        from crownwatch_ui.layout import AMBER, GREEN, INK, INSET, LINE, MUTED, face, text
        from crownwatch_ui.modal_shell import action
        from workshop_calendar import MAX_ADVANCE_DAYS

        calendar = tk.Frame(parent, bg=parent.cget('bg'))
        calendar.grid(row=0, column=0, columnspan=4, sticky='ew', padx=2, pady=(0, 5))

        def day_row(title, caption, code, color, detail):
            row = tk.Frame(calendar, bg=calendar.cget('bg'), highlightbackground=LINE, highlightthickness=1)
            row.pack(fill='x', pady=(0, 5))
            fields = tk.Frame(row, bg=row.cget('bg'))
            fields.pack(fill='x', padx=9, pady=(6, 3))
            text(fields, title, fg=color, size=14, bold=True).pack(side='left', padx=(0, 7))
            value = tk.StringVar(master=self.root, value='1')
            value._i18n_exempt = True
            entry = tk.Entry(fields, textvariable=value, width=5, justify='center', font=face(14), bg=INSET,
                             fg=INK, insertbackground=INK, relief='flat', bd=0, highlightbackground=LINE,
                             highlightcolor=color, highlightthickness=1)
            entry.pack(side='left', ipady=5)
            submit = lambda: self.action_execute_devtool_cmd(title, code)
            entry.bind('<Return>', lambda event: (submit(), 'break')[-1])
            text(fields, '天', fg=MUTED, size=13).pack(side='left', padx=6)
            action(fields, caption, submit, accent=color, primary=True).pack(side='right')
            description = text(row, detail, fg=MUTED, size=12, justify='left', anchor='w', wraplength=405)
            description.pack(fill='x', padx=9, pady=(0, 6))
            description.bind('<Configure>', lambda event: description.configure(wraplength=max(85, event.width)))
            return row, value

        _, self._workshop_day_count = day_row('推进天数', '推进', 'DIR_SKIP_DAY', GREEN,
            f'1–{MAX_ADVANCE_DAYS} 天。先保存游戏，再在回档箱留下推进前的存档。')
        rewind, self._workshop_rewind_days = day_row('回拨战役日历', '回拨', 'DIR_REWIND_DAY', AMBER,
            f'1–{MAX_ADVANCE_DAYS} 天。白天无怪潮时可用，最早回到本任君主首次登上本岛的那一天。')
        self._rewind_adjust_decay = tk.BooleanVar(master=self.root, value=False)
        self._rewind_ask_point = tk.BooleanVar(master=self.root,
            value=self._load_user_preferences().get(PROMPT_PREFERENCE) is not True)
        for caption, variable, command in (
                ('同时减少离岛衰败计时', self._rewind_adjust_decay, None),
                ('回拨前询问是否留回档点', self._rewind_ask_point, self._remember_rewind_prompt)):
            desktop_checkbutton(rewind, text=caption, variable=variable, command=command,
                                bg=rewind.cget('bg'), fg=INK, padx=3, pady=3).pack(anchor='w', padx=7)

    def _remember_rewind_prompt(self):
        from calendar_rewind import PROMPT_PREFERENCE
        prefs = self._load_user_preferences()
        prefs[PROMPT_PREFERENCE] = not self._rewind_ask_point.get()
        if self._save_user_preferences(prefs) is False:
            self._rewind_ask_point.set(True)
            self.workshop_status_var.set('没能保存回档提示设置，下次仍会询问。')

    def _choose_rewind_point(self, days, adjust_decay):
        from crownwatch_ui.layout import AMBER, INK, MUTED, text
        from crownwatch_ui.modal_shell import Shell, action
        from ui_language import tr

        if not self._rewind_ask_point.get():
            return False
        top = tk.Toplevel(self.root)
        top.title(tr('回拨前留个回档点？'))
        top.transient(self.root)
        shell = Shell(top, '回拨前留个回档点？', accent=AMBER, symbol='archive', compact=True)
        text(shell.body, f'本次回拨 {days} 天。回档点可以把游戏恢复到回拨前。', size=14,
             fg=INK, anchor='w', justify='left', wraplength=440).pack(fill='x', pady=(5, 5))
        if adjust_decay:
            text(shell.body, '本次也会减少用于计算离岛衰败的累计天数。', fg=MUTED,
                 anchor='w', justify='left', wraplength=440).pack(fill='x', pady=(0, 6))
        skip_next = tk.BooleanVar(master=top, value=False)
        desktop_checkbutton(shell.body, text='下次不再询问，也不自动留回档点', variable=skip_next,
                            bg=shell.body.cget('bg'), fg=INK).pack(anchor='w', pady=(3, 8))
        result = None

        def choose(make_point):
            nonlocal result
            result = make_point
            if skip_next.get():
                self._rewind_ask_point.set(False)
                self._remember_rewind_prompt()
            top.destroy()

        cancel = action(shell.actions, '取消', top.destroy, accent=AMBER)
        cancel.pack(side='left')
        action(shell.actions, '留回档点并回拨', lambda: choose(True), accent=AMBER, primary=True).pack(side='right')
        action(shell.actions, '直接回拨', lambda: choose(False), accent=AMBER).pack(side='right', padx=7)
        top.bind('<Escape>', lambda event: top.destroy())
        top.protocol('WM_DELETE_WINDOW', top.destroy)
        top.grab_set()
        cancel.focus_set()
        self.root.wait_window(top)
        return result

    def build_forest_construction_controls(self, parent):
        from crownwatch_ui.layout import GOLD, MUTED, face, text
        from forest_construction import COMMAND

        row = tk.Frame(parent, bg=parent.cget('bg'))
        row.pack(fill='x', pady=(1, 6))
        label = SWITCH_LABELS[COMMAND]
        control = self._desktop_workshop_button(
            row, text=label, command=lambda: self.action_execute_devtool_cmd(label, COMMAND),
            font=face(13, True), fg=GOLD, bg='#34264B', padx=8, pady=5, cursor='hand2')
        control.pack(side='left', padx=(0, 9))
        self.register_workshop_switch(control, COMMAND)
        description = text(row, '本岛现有的树林城墙与箭塔地基。投币后，由工匠按原版流程施工。',
                           fg=MUTED, size=12, anchor='w', justify='left', wraplength=410)
        description.pack(side='left', fill='x', expand=True)
        description.bind('<Configure>', lambda event: description.configure(wraplength=max(90, event.width)))

    def workshop_action(self, name, code, *, audible=True):
        from game_compatibility import HUD_ONLY_ACTION, binding
        if not binding(self.hooker).supports_write(code):
            self.workshop_status_var.set(HUD_ONLY_ACTION)
            return False
        if self.author_write_busy():
            self.log('开发者实机自检正在切换功能，请等这一轮完成。');return False
        if getattr(self, '_play_pending', None):
            self.workshop_status_var.set('工坊正在等待游戏确认上一项操作。');return False
        if getattr(self,'_memory_busy',False) or getattr(self,'_memory_sampling_paused',False):
            self.log('正在关闭切档前的功能，请稍候');return False
        from standalone_runtime import memory_allowed
        if not memory_allowed(self):
            return False
        if getattr(self,'_remote_pending',False):
            self.workshop_status_var.set('远程交易正在等待游戏确认，请完成后再执行工坊操作。')
            return False
        if code in CAPACITY_BLOCKED_COMMANDS and (getattr(self, '_capacity_preparing', False) or getattr(self, 'cheat_states', {}).get('wallet_capacity')):
            self.workshop_status_var.set('容量无限正在使用或切换，请先关闭它，再使用这项钱袋功能。')
            return False
        if not getattr(self, '_workshop_ack', {}).get('workshop_ack'):
            self.switch_tab('devtools')
            return
        guarded = HIGH_RISK_COMMANDS | {'DIR_DAY_NIGHT_TOGGLE', 'DIR_MELT_SNOW',
            'DIR_DEFEAT_GREED_NOW', 'DIR_RETREAT_ENEMIES', 'DIR_START_RED_MOON', 'DIR_ENDLESS_NIGHT',
            'DECAY_TOGGLE_OFF', 'DECAY_RESET_ORIGINAL', 'WALL_INVULNERABLE',
            'DISTRIBUTE_ARCHERS', 'REASSIGN_WORKERS', 'DECAY_ADD_10', 'DECAY_ADD_100',
            'DECAY_SUB_10', 'DECAY_SUB_100', 'DECAY_CLEAR_LOSS'}
        if code in guarded and not self._workshop_ack.get('workshop_risk_ack'):
            self.workshop_status_var.set('请先勾选高风险区域的“已知晓，不再提示”，操作尚未执行。')
            return
        if code in self._workshop_pending:
            return
        calendar_codes = ('DIR_SKIP_DAY', 'DIR_SKIP_HOUR', 'DIR_REWIND_DAY')
        if code in calendar_codes and self._workshop_pending.intersection(calendar_codes):
            return False
        switch = code in SWITCH_LABELS
        pid = self.hooker.pid
        if switch:
            current = self._workshop_states.get(code)
            if current is None:
                return
            desired = not current
            operation = lambda: self.hooker.set_workshop_switch(code, desired) if self.hooker.pid == pid else (False, None, '游戏连接已变化')
            aliases = ('TIME_TOGGLE_PAUSE', 'DIR_TIMESCALE_ZERO') if code in ('TIME_TOGGLE_PAUSE', 'DIR_TIMESCALE_ZERO') else (code,)
            for alias in aliases:
                self._workshop_pending.add(alias)
                self.paint_workshop_switch(alias)
        else:
            if code.startswith('MAP_POINT:'):
                target,scope=self._map_point_requests[code]
                operation=lambda:self.hooker.execute_map_teleport(target,scope) if self.hooker.pid==pid else (False,'游戏连接已变化')
            elif code in ('DIR_SKIP_DAY', 'DIR_REWIND_DAY'):
                from workshop_calendar import parse_days
                rewind = code == 'DIR_REWIND_DAY'
                entry = self._workshop_rewind_days if rewind else getattr(self, '_workshop_day_count', None)
                try:
                    days = parse_days(entry.get() if entry is not None else 1)
                except ValueError as error:
                    self.workshop_status_var.set(str(error))
                    self.workshop_status_label.configure(fg='#FBBF24')
                    return False
                adjust_decay = rewind and self._rewind_adjust_decay.get()
                make_point = True
                if rewind:
                    rewind_scope = bind_scene_task(self.hooker, lambda: True)
                    make_point = self._choose_rewind_point(days, adjust_decay)
                    if make_point is None:
                        return False
                    try:
                        rewind_scope()
                    except WorkshopUnavailable as error:
                        self.workshop_status_var.set(str(error))
                        return False
                vault = loading = context = None
                if make_point:
                    vault, loading = self._load_campaign_store()
                    if vault is None and loading is None:
                        self.workshop_status_var.set('回档箱正在处理其他操作，请稍后再回拨。' if rewind else
                                                     '回档箱正在处理其他操作，请稍后再推进。')
                        return False
                    context = self._campaign_capture_context()
                    if context:
                        context['island'] = getattr(self, '_advisor_facts', {}).get('campaign_context', {}).get('island')
                def operation():
                    active_vault = loading.result()[0] if loading is not None else vault
                    options = {'adjust_decay': adjust_decay, 'rewind_point': make_point} if rewind else {}
                    return self.hooker.execute_devtool_cmd(code, day_count=days, day_vault=active_vault,
                                                          day_context=context, **options)
            else:
                operation = lambda: self.hooker.execute_devtool_cmd(code) if self.hooker.pid == pid else (False, '游戏连接已变化')
            self._workshop_pending.add(code)
        if code == 'DIR_SKIP_DAY':
            status = '正在保存游戏和推进前回档点…'
        elif code == 'DIR_REWIND_DAY':
            status = '正在保存回档点并回拨日历…' if make_point else '正在回拨战役日历…'
        else:
            status = f'{SWITCH_LABELS.get(code, name)}：正在执行，等待游戏确认…'
        self.workshop_status_var.set(status)
        self.workshop_status_label.configure(fg='#FBBF24')
        future = self._workshop_executor.submit(bind_scene_task(self.hooker, operation))
        self._workshop_jobs.append((future, lambda result: self.finish_workshop_action(pid, name, code, switch, result, audible=audible)))
        return True

    def finish_workshop_action(self, pid, name, code, switch, result, *, audible=True):
        aliases = ('TIME_TOGGLE_PAUSE', 'DIR_TIMESCALE_ZERO') if code in ('TIME_TOGGLE_PAUSE', 'DIR_TIMESCALE_ZERO') else (code,)
        for alias in aliases:
            self._workshop_pending.discard(alias)
        if pid == self.hooker.pid and isinstance(result, WorkshopSceneChanged):
            ok, actual, message = False, None, str(result)
        elif isinstance(result, Exception) or pid != self.hooker.pid:
            ok, actual, message = False, None, '游戏连接发生变化或执行失败，请等待状态重新检测'
        elif switch:
            ok, actual, message = result
        else:
            ok, message = result
            actual = None
        if switch:
            for alias in aliases:
                self._workshop_states[alias] = actual
                self.paint_workshop_switch(alias)
            if ok:
                self.overlay.notify_workshop(message, actual)
            if code == 'BUILD_ALL_AUTO' and actual:
                self.cheat_states['super_build'] = False
                self.update_cheat_ui('super_build')
            self.sync_general_workshop_switches()
        elif ok:
            self.overlay.notify_workshop(message,True)
        if not ok:self.overlay.notify_workshop(message,False)
        self.workshop_status_var.set(message)
        self.workshop_status_label.configure(fg='#86EFAC' if ok else '#FBBF24')
        self.log(f'{"🟢" if ok else "⚠️"} [开发者工坊] {message}')
        import logging
        logging.getLogger('KingdomTrainer').info('[WORKSHOP_ACTION] code=%s ok=%s actual=%s pid=%s message=%s', code, ok, actual, pid, message)
        if hasattr(self, 'teleport_status_var') and (code == 'TELEPORT_RESET' or code in self._workshop_teleports):
            self.teleport_status_var.set(message)
            self.teleport_status_label.configure(fg='#86EFAC' if ok else '#FBBF24')
        self._workshop_refresh_due = 0.0
        if audible and pid==self.hooker.pid:
            if not ok:
                play_ui(self,'error')
            elif switch:
                play_toggle(self,actual)
            else:
                teleport=code.startswith('MAP_POINT:') or code.startswith('TELEPORT_') or code in getattr(self,'_workshop_teleports',{})
                play_ui(self,'teleport' if teleport and code!='TELEPORT_RESET' else 'confirm')
