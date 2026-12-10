from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
from runtime_diagnostics import record_diagnostic_event
"""Event-driven profile UI; game writes share the existing serialized worker."""
import logging
import time
import tkinter as tk
from feedback import data_directory
from feature_memory import FeatureMemory,SaveIdentityReader,clean_snapshot,MEMORY_EXEMPT_CHEATS
from game_compatibility import binding
from workshop_runtime import WorkshopUnavailable
from standalone_runtime import post_ui
from dialog_layout import ScrollDialog

LOG=logging.getLogger('KingdomTrainer')
HUD_KEYS=('boss_hud_enabled','boss_bar_enabled','boss_radar_enabled','greed_bar_enabled',
    'citizen_bar_enabled','structure_bar_enabled','stamina_bar_enabled','stats_hud_enabled',
    'merge_bars_enabled','minimap_enabled','clock_enabled','hotkey_deck_enabled','payment_hint','hermit_hint',
    'upgrade_hint','upgrade_cleared_only')
BG='#181A26';FG='#E2E8F0';GOLD='#F5C86A'

class FeatureMemoryUI:
    def init_feature_memory(self):
        self.feature_memory=FeatureMemory(data_directory()/'feature_memory.json')
        self._save_identity_reader=SaveIdentityReader(self.hooker)
        self.hooker._save_identity_reader=self._save_identity_reader
        self._memory_current=None;self._memory_current_key=None;self._memory_ready=False
        self._memory_sampling_paused=False;self._memory_busy=False;self._memory_guard_pending=False
        self._memory_waiting_entry=False;self._memory_choice=None;self._memory_old_snapshot=None
        self._memory_window=None;self._memory_dialog=None;self._memory_restore_queue=[]
        self._memory_engine='external'
        self._memory_deferred_switches=[];self._memory_restore_generation=0
        self._memory_deferred_identity=None;self._memory_transition_identity=None
        self._memory_deferred_attempts=0;self._memory_deferred_due=0.;self._memory_retry_queued=False
        self._memory_cached_snapshot=None;self._memory_cached_key=None;self._memory_cache_pending=False
        self._memory_unapplied=None;self._memory_global_candidate=None;self._memory_restore_active=False
        self._memory_transport=None;self._memory_sailing=False;self._memory_source_key=None
        for name in HUD_KEYS+('monarch_speed','npc_speed','_camp_speed'):
            variable=getattr(self,name,None)
            if variable is not None:variable.trace_add('write',lambda *args:self.cache_feature_memory())
        # The cursor is a UI preference, independent of gameplay profiles.
        if self.feature_memory.error:self.log('记忆配置读取失败，已使用默认设置；其他功能仍可使用。')

    def feature_memory_snapshot(self):
        configs=getattr(self,'_feature_configs',())
        allowed={c['id'] for c in configs if c['id'] not in MEMORY_EXEMPT_CHEATS and c['id']!='mouse_pointer' and not c.get('deprecated') and 'action_currency' not in c
            and not (c.get('custom_basic') and c['id'].startswith('remote_'))}
        touched=set(getattr(self.hooker,'_touched_workshop_switches',()))
        return clean_snapshot({'cheats':{k:bool(v) for k,v in self.cheat_states.items() if k in allowed},
            'workshop':{k:bool(self._workshop_states.get(k)) for k in touched if self._workshop_states.get(k) is not None},
            'hud':{k:bool(getattr(self,k).get()) for k in HUD_KEYS if hasattr(self,k)},
            'monarch_speed':self.applied_monarch_speed,'npc_speed':self.applied_npc_speed,
            'camp_speed':self._camp_speed.get()})

    def cache_feature_memory(self):
        if not hasattr(self,'feature_memory') or self._memory_cache_pending:return
        self._memory_cache_pending=True
        def capture():
            self._memory_cache_pending=False
            if self._memory_current_key and not self._memory_busy and not self._memory_guard_pending:
                self._memory_cached_snapshot=self.feature_memory_snapshot();self._memory_cached_key=self._memory_current_key
        self.root.after_idle(capture)

    def memory_sample(self,ready,now):
        """Called by the existing sampler. No profile reads/writes in this path."""
        if self._memory_sampling_paused:return False
        if not ready:
            if not binding(self.hooker).classic_writes:
                self._save_identity_reader.latest = None
                self._save_identity_reader.campaign = 0
                self._save_identity_reader.due = 0.
                return True
            if self._memory_ready:
                self._memory_ready=False
                if self._memory_current and (self.feature_memory.data['guard'] or self.feature_memory.data['enabled']):
                    self._memory_sampling_paused=True
                    post_ui(self,self.memory_leave)
                    return False
            return True
        identity=None
        try:identity=self._save_identity_reader.sample(now)
        except Exception:
            if now>=getattr(self,'_memory_identity_log_due',0):
                LOG.exception('[FEATURE_MEMORY] Save identity unavailable; no automatic restore')
                self._memory_identity_log_due=now+30
        if not identity or not binding(self.hooker).classic_writes:return True
        if self._memory_current and identity['key']!=self._memory_current['key']:
            if self.feature_memory.data['guard'] or self.feature_memory.data['enabled']:
                self._memory_sampling_paused=True
                post_ui(self,self.memory_leave)
                return False
        if not self._memory_ready or not self._memory_current or identity['key']!=self._memory_current['key']:
            self._memory_ready=True
            post_ui(self,lambda row=identity:self.memory_enter(row))
        elif (getattr(self,'_memory_deferred_switches',()) and not self._memory_busy and
              not getattr(self,'_memory_retry_queued',False) and getattr(self,'_memory_deferred_attempts',0)<5 and
              now>=getattr(self,'_memory_deferred_due',0)):
            self._memory_retry_queued=True
            post_ui(self,lambda:self.retry_memory_deferred())
        return True

    def _memory_persist(self):
        # Small profile files are written only on UI actions/lifecycle events.
        # Snapshot on the UI thread; the worker receives an immutable copy.
        store=self.feature_memory;data,revision=store.prepare_write()
        self._workshop_jobs.append((self._workshop_executor.submit(store.write_prepared,data,revision),lambda result:
            self.log('记忆设置保存失败：'+str(result)) if isinstance(result,Exception) else None))

    def memory_imported(self):
        self._memory_global_candidate=None
        if self._memory_current_key:
            self._memory_unapplied=(self._memory_current_key,self.feature_memory_snapshot())

    def _memory_record(self,snapshot,*,closing=False):
        key=self._memory_current_key
        if not key or getattr(self,'_memory_restore_active',False):return
        pending=getattr(self,'_memory_unapplied',None)
        saved=self.feature_memory.recall(key,self._memory_engine) if pending and pending[0]==key else None
        if saved:
            # Import does not write to the current game. Until the next entry,
            # only user changes made since import supersede the imported values.
            baseline=pending[1]
            live=snapshot
            snapshot=dict(saved)
            for name in ('monarch_speed','npc_speed','camp_speed'):
                if live[name]!=baseline[name]:snapshot[name]=live[name]
            for name in ('cheats','workshop','hud'):
                snapshot[name]=dict(saved[name])
                snapshot[name].update({k:v for k,v in live[name].items() if baseline[name].get(k)!=v})
            if snapshot==saved:return
        if self.feature_memory.remember(key,snapshot,self._memory_engine,commit_global=closing) and not closing:
            self._memory_global_candidate=(key,snapshot,self._memory_engine)

    def memory_leave(self):
        if self._memory_busy or (not self._memory_current and self._memory_waiting_entry):return
        self._memory_busy=True
        try:self._memory_old_snapshot=self.feature_memory_snapshot()
        except Exception as error:
            self._memory_busy=False;self._memory_sampling_paused=False
            self.log('切档前状态读取失败，未自动清理：'+str(error));return False
        if not self.hooker.h_process and self._memory_cached_key==self._memory_current_key and self._memory_cached_snapshot:
            self._memory_old_snapshot=self._memory_cached_snapshot
        record_diagnostic_event(self.hooker,'reset_requested','save_transition',self._memory_old_snapshot['cheats'],MEMORY_EXEMPT_CHEATS)
        self._memory_source_key=self._memory_current['key'] if self._memory_current else None
        transport=self._memory_transport
        try:
            self._memory_sailing=bool(self.hooker.h_process and transport and
                self.hooker.read_ptr(transport[0])==transport[2] and self.hooker.read_byte(transport[0]+transport[1]))
        except Exception:
            self._memory_sailing=False
            LOG.exception('[FEATURE_MEMORY] Sailing state unavailable; keep transition protection')
        from wallet_transit import retain_for_travel
        self._memory_keep_purse=retain_for_travel(self.hooker,True)
        transition_identity=getattr(self.hooker,'_process_identity',None) if self.hooker.h_process else None
        self._memory_transition_identity=None
        self._memory_deferred_attempts=0;self._memory_deferred_due=0.;self._memory_retry_queued=False
        early_failures=[]
        if self._memory_current_key:
            try:FeatureMemoryUI._memory_record(self,self._memory_old_snapshot)
            except Exception as error:early_failures.append('切档前状态保存未完成：'+str(error))
        self._memory_restore_generation+=1;self._memory_restore_queue=[];self._memory_restore_active=False
        self._memory_unapplied=None
        self._memory_current=None;self._memory_current_key=None;self._memory_waiting_entry=True
        self._memory_guard_pending=bool(self.feature_memory.data['guard']) and not self._memory_sailing;self._memory_choice=None
        try:self._memory_persist()
        except Exception as error:early_failures.append('记忆设置未保存：'+str(error))
        # Invalidate queued scene-bound operations before waiting for the worker.
        self.hooker._feature_epoch=getattr(self.hooker,'_feature_epoch',0)+1
        try:self.hooker.clear_scene_caches('feature_memory_transition')
        except Exception as error:early_failures.append('场景状态清理未完成：'+str(error))
        try:self._memory_clear_display()
        except Exception as error:early_failures.append('界面状态更新未完成：'+str(error))
        def close():
            failures=list(early_failures);deferred=[]
            with self.hooker._workshop_lock:
                ready=self.hooker.h_process and self.hooker.is_gameplay_ready()
                for code in self._memory_old_snapshot['workshop']:
                    if not self._memory_old_snapshot['workshop'][code]:continue
                    if ready:
                        try:
                            ok,actual,message=self.hooker.set_workshop_switch(code,False)
                            if not ok or actual is not False:failures.append(message);deferred.append(code)
                        except Exception as error:failures.append(str(error));deferred.append(code)
                    else:deferred.append(code)
                if self._memory_old_snapshot['cheats'].get('infinite_stamina'):
                    try:
                        if not self.hooker.set_cheat(1,False):failures.append('无限体力关闭尚未确认')
                    except Exception as error:failures.append(str(error))
                # Restores all of our native patches and speed/protection records;
                # old executable trampolines stay allocated until process exit.
                rules=getattr(self.hooker,'_advanced_rules',None)
                released=False
                if self._memory_keep_purse or (rules and any(rules.enabled.get(key) for key in MEMORY_EXEMPT_CHEATS)):
                    failures.extend(self._memory_release_except_whitelist(rules))
                else:
                    self.hooker.detach(diagnostic_reason='save_transition')
                    released=not bool(self.hooker.h_process)
                failures.extend(getattr(self.hooker,'_advanced_close_errors',()))
            return failures,deferred,transition_identity if released else None
        def finished(result):
            display_error=None
            try:self._memory_clear_display()
            except Exception as error:display_error='界面状态更新未完成：'+str(error)
            self._save_identity_reader.due=0
            failures=list(early_failures)+[str(result)] if isinstance(result,Exception) else result[0]
            if display_error:failures.append(display_error)
            basic=getattr(self.hooker,'_basic_actions',None)
            if failures and basic:
                unknown=set(getattr(self,'_feature_unknown',()))
                for key,enabled in basic.enabled.items():
                    if enabled:
                        self.cheat_states[key]=True;unknown.add(key)
                        try:self.update_cheat_ui(key)
                        except Exception:LOG.exception('[FEATURE_MEMORY] Could not paint unresolved basic state')
                self._feature_unknown=unknown
            self._memory_deferred_switches=([code for code,enabled in self._memory_old_snapshot['workshop'].items() if enabled]
                if isinstance(result,Exception) else result[1])
            self._memory_deferred_identity=transition_identity if self._memory_deferred_switches else None
            self._memory_transition_identity=None if isinstance(result,Exception) else result[2]
            if self._memory_deferred_switches:failures.append('原生开关将在新地图载入后核对关闭')
            self._memory_close_failures=failures
            # Publish the reconnect token and unresolved state before allowing
            # the connection worker to attach again, including during Tk paint.
            self._memory_busy=False;self._memory_sampling_paused=False
            LOG.info('[FEATURE_MEMORY] Transition released non-exempt features; unresolved=%s',failures)
            if failures and not self._memory_guard_pending:self.log('切档清理未完全确认：'+'；'.join(failures))
            if self._memory_guard_pending:self.show_memory_transition()
        try:self._workshop_jobs.append((self._workshop_executor.submit(close),finished))
        except Exception as error:finished(error)

    def _memory_clear_display(self):
        for key in self.cheat_states:
            if key=='wallet_capacity' and getattr(self.hooker,'_wallet_travel_guard',False):
                self.cheat_states[key]=True
            elif key not in MEMORY_EXEMPT_CHEATS and key!='mouse_pointer':self.cheat_states[key]=False
        for key in self.cheat_states:self.update_cheat_ui(key)
        FeatureMemoryUI._memory_reset_speed_display(self)
        self._latest_hud_status=None
        self.overlay.map_popup=None
        for code in self._workshop_states:self._workshop_states[code]=None;self.paint_workshop_switch(code)

    def _memory_reset_speed_display(self):
        self.applied_monarch_speed=self.applied_npc_speed=1.
        self.monarch_speed.set(1.);self.npc_speed.set(1.)
        for name in ('lbl_monarch_val','lbl_npc_val'):
            label=getattr(self,name,None)
            if label is not None:label.config(text='[ 当前倍速: 1.0x (原速) ]')

    def _memory_release_except_whitelist(self,rules):
        """Keep the live camp gate attached; release every other owned switch.

        Detaching would shut down the process-scoped camp gate and lose its
        ownership. This path runs only on a transition with that gate enabled.
        Engine switches still close every patch. Normal app exit may retain the
        independently saved camp gate; no other feature has that exception.
        """
        game=self.hooker;errors=[];game._advanced_close_errors=[]
        def attempt(label,operation):
            try:
                if operation() is False:errors.append(label+'关闭尚未确认')
            except Exception as error:errors.append(label+'：'+str(error))
        if rules:attempt('进阶辅助',lambda:rules.close(exclude=MEMORY_EXEMPT_CHEATS))
        runtime=getattr(game,'_workshop_runtime',None)
        clouds=getattr(runtime,'_cloud_visibility',None)
        if clouds:attempt('云雾',clouds.close)
        basic=getattr(game,'_basic_actions',None)
        if basic:
            attempt('基础辅助',basic.clear)
            errors.extend(getattr(game,'_basic_close_errors',()))
        for code in range(32):
            if code==26 and getattr(game,'_wallet_travel_guard',False):continue
            if game.core.Core_GetCheat(code) or (code==1 and getattr(game,'_native_stamina_owned',False)):
                attempt('功能'+str(code),lambda code=code:game.set_cheat(code,False))
        attempt('君主速度',game.restore_monarch_speed)
        attempt('子民速度',lambda:game.set_npc_speed(1.))
        game.core.Core_SetProtectedPickups(None,0)
        game._feature_revision=getattr(game,'_feature_revision',0)+1
        return errors

    def memory_enter(self,identity,engine='external'):
        if engine!='external' or self._memory_busy:return
        if self._memory_current and self._memory_current['key']==identity['key'] and not self._memory_deferred_switches:return
        if self._memory_deferred_switches:
            self._memory_deferred_attempts=getattr(self,'_memory_deferred_attempts',0)+1
            self._memory_deferred_due=time.monotonic()+min(8.,.5*2**self._memory_deferred_attempts)
        self._memory_current=dict(identity)
        self._memory_engine=engine
        self._memory_current_key=self.feature_memory.visit(identity,engine)
        if engine=='external':
            try:
                scope=self.hooker.scene_identity();game=scope[2]
                offset=self.hooker._get_workshop_runtime().fields(game).get('_sailedAwayFromIsland')
                self._memory_transport=(game,offset,self.hooker.read_ptr(game)) if offset is not None else None
            except Exception:self._memory_transport=None
        if self._memory_sailing:
            self._memory_sailing=False
            if identity['key']==self._memory_source_key:self._memory_choice='previous'
            elif self.feature_memory.data['guard']:
                self._memory_guard_pending=True;self.show_memory_transition()
        LOG.info('[FEATURE_MEMORY] Entered %s',identity['label'])
        self._memory_persist();self.refresh_memory_rows()
        self.cache_feature_memory()
        if engine=='external' and self._memory_deferred_switches:
            expected=getattr(self,'_memory_deferred_identity',None)
            if expected is None or expected!=getattr(self.hooker,'_process_identity',None):
                self.log('原生开关所属进程无法确认，请手动核对；未自动写入当前游戏。')
                return
            try:scope=self.hooker.scene_identity()
            except Exception as error:
                self.log('地图状态无法确认，原生开关尚未重试：'+str(error));return
            if not scope:
                self.log('地图尚未稳定，原生开关尚未重试。');return
            self._memory_busy=True;codes=tuple(self._memory_deferred_switches)
            generation=getattr(self,'_memory_restore_generation',0)
            def close_deferred():
                errors=[];unresolved=[]
                for index,code in enumerate(codes):
                    if (getattr(self.hooker,'_process_identity',None)!=expected or
                            self.hooker.scene_identity()!=scope):
                        errors.append('地图或游戏进程又发生变化，原生状态关闭尚未确认')
                        unresolved.extend(codes[index:]);break
                    try:
                        ok,actual,message=self.hooker.set_workshop_switch(code,False)
                        if not ok or actual is not False:errors.append(message);unresolved.append(code)
                    except Exception as error:
                        errors.append(str(error));unresolved.append(code)
                return errors,unresolved
            def done(result):
                if generation!=getattr(self,'_memory_restore_generation',0):return
                self._memory_busy=False
                errors,unresolved=([str(result)],list(codes)) if isinstance(result,Exception) else result
                self._memory_deferred_switches=unresolved
                if not unresolved:self._memory_deferred_identity=None
                if errors:self.log('切档后部分原生状态未确认：'+'；'.join(errors))
                if unresolved and self._memory_deferred_attempts>=5:self.log('部分开关尚未关闭，可在“记忆”中重试。')
                self.refresh_memory_rows()
                if not unresolved and (not self._memory_guard_pending or self._memory_choice is not None):self._memory_restore_for_entry()
            try:self._workshop_jobs.append((self._workshop_executor.submit(close_deferred),done))
            except Exception as error:done(error)
            return
        if self._memory_guard_pending and self._memory_choice is None:return
        self._memory_restore_for_entry()

    def retry_memory_deferred(self,manual=False):
        self._memory_retry_queued=False
        if self._memory_busy or not self._memory_current or not self._memory_deferred_switches:return
        if manual:self._memory_deferred_attempts=0;self._memory_deferred_due=0.
        if getattr(self,'_memory_deferred_attempts',0)>=5:return
        self.memory_enter(dict(self._memory_current),self._memory_engine)

    def _memory_restore_for_entry(self):
        if not self._memory_current_key or self._memory_busy or getattr(self,'_memory_deferred_switches',()):return
        if self._memory_choice=='previous':snapshot=self._memory_old_snapshot
        else:snapshot=self.feature_memory.recall(self._memory_current_key,self._memory_engine)
        self._memory_waiting_entry=False;self._memory_choice=None;self._memory_guard_pending=False
        if snapshot:self.restore_feature_snapshot(snapshot)

    def show_memory_transition(self):
        if self._memory_dialog and self._memory_dialog.winfo_exists():self._memory_dialog.lift();return
        layout=ScrollDialog(self.root,'切档保护',BG)
        top=self._memory_dialog=layout.top;top.attributes('-topmost',True)
        top.configure(cursor='arrow');self._memory_pointer_override=True
        failures=getattr(self,'_memory_close_failures',())
        text='目前检测到您正切换存档。开着软件功能切换存档，可能造成部分数据或进度不可逆。\n'
        exempt=any(getattr(self,'cheat_states',{}).get(key) for key in MEMORY_EXEMPT_CHEATS)
        text+=('以下功能关闭尚未确认：\n'+'\n'.join(failures[:3])) if failures else ('已关闭其他修改功能。砍树保留营地保持原状态。' if exempt else '已为您关闭所有修改功能。')
        text+='\n\n以后可在软件右上角「记忆」中调整切档保护和存档记忆。'
        layout.label(text)
        self._memory_dialog_guard=tk.BooleanVar(master=top,value=self.feature_memory.data['guard'])
        def change_guard():
            value=self._memory_dialog_guard.get();self.memory_setting('guard',value)
            variable=getattr(self,'_memory_guard_var',None)
            if variable is not None:variable.set(value)
        desktop_checkbutton(layout.footer,text='关闭此功能',variable=self._memory_dialog_guard,onvalue=False,offvalue=True,command=change_guard,
            bg=BG,fg=GOLD,selectcolor='#263346',activebackground=BG,activeforeground=GOLD).pack(anchor='w',pady=(0,10))
        row=tk.Frame(layout.footer,bg=BG);row.pack(fill='x')
        def choose(choice):
            if choice=='disable':self.feature_memory.data['guard']=False;self._memory_persist()
            self._memory_choice=choice;self._memory_guard_pending=False;top.destroy();self._memory_dialog=None
            self._memory_pointer_override=False
            if not getattr(self,'cheat_states',{}).get('mouse_pointer') and hasattr(self,'mouse_pointer'):self.mouse_pointer.hide()
            if self._memory_current_key:
                if getattr(self,'_memory_deferred_switches',()):self.retry_memory_deferred(manual=True)
                else:self._memory_restore_for_entry()
        for label,choice in (('好的','ok'),('恢复关闭前','previous')):
            desktop_button(row,text=label,command=lambda c=choice:choose(c),bg='#283447',fg=GOLD,relief='flat',padx=16,pady=8).pack(side='left',padx=5)
        top.protocol('WM_DELETE_WINDOW',lambda:choose('ok'))
        layout.show(width=650,height=330)

    def restore_feature_snapshot(self,snapshot):
        snapshot=clean_snapshot(snapshot)
        self._camp_speed.set(int(snapshot['camp_speed']))
        # Replay only reversible switches, through the existing public actions.
        # Currency grants, remote purchases/recruitment and workshop commands
        # are never saved or replayed.
        self._memory_restore_queue=[]
        for key,desired in snapshot['cheats'].items():
            if key=='wallet_capacity' and getattr(self.hooker,'_wallet_travel_guard',False):
                self.hooker._wallet_travel_resume=bool(desired)
                if not desired:continue
            config=next((c for c in self._feature_configs if c['id']==key),None)
            if key in MEMORY_EXEMPT_CHEATS or key=='mouse_pointer' or not config or config.get('deprecated') or 'action_currency' in config or key.startswith('remote_'):continue
            if bool(self.cheat_states.get(key))!=desired:self._memory_restore_queue.append(('cheat',key,desired))
        for code,desired in snapshot['workshop'].items():self._memory_restore_queue.append(('workshop',code,desired))
        self._memory_restore_snapshot=snapshot
        self._memory_restore_scope=self.hooker.scene_identity()
        self._memory_restore_entry_key=self._memory_current_key
        self._memory_restore_process=(getattr(self.hooker,'pid',None),getattr(self.hooker,'_process_generation',0))
        self._memory_restore_scene_generation=getattr(self.hooker,'_scene_generation',0)
        self._memory_restore_deadline=time.monotonic()+2.1
        self._memory_restore_stable_scope=None;self._memory_restore_stable_since=None
        self._memory_restore_started=False;self._memory_restore_failures=[]
        self._memory_restore_basic_pending=None
        self._memory_restore_active=True
        self._memory_restore_generation+=1
        self._memory_restore_step(self._memory_restore_generation)

    def _memory_restore_event(self,kind,**fields):
        LOG.info('[FEATURE_MEMORY_RESTORE] %s %s',kind,fields)
        try:
            diary=getattr(self.hooker,'_runtime_diagnostics',None)
            if diary:diary.event('memory_restore_'+kind,**fields)
        except Exception:pass

    def _memory_restore_cancel(self,reason):
        self._memory_restore_queue=[]
        self._memory_restore_basic_pending=None
        self._memory_restore_active=False
        if getattr(self,'feature_memory',None) and self._memory_current_key==self._memory_restore_entry_key:
            self._memory_unapplied=(self._memory_current_key,self.feature_memory_snapshot())
        self._memory_restore_event('cancelled',reason=reason,started=self._memory_restore_started)
        self.log('记忆恢复已取消：'+reason)

    def _memory_restore_gate(self,generation):
        """Wait briefly for entry to settle; never retry an executed operation."""
        game=self.hooker;now=time.monotonic()
        if (self._memory_current_key!=self._memory_restore_entry_key or
            (getattr(game,'pid',None),getattr(game,'_process_generation',0))!=self._memory_restore_process):
            self._memory_restore_cancel('存档或游戏连接已变化');return False
        scope=game.scene_identity();scene_generation=getattr(game,'_scene_generation',0)
        if self._memory_restore_scope is None:
            self._memory_restore_cancel('进入地图时未取得有效场景')
            self._memory_restore_event('not_ready',reason='进入地图时未取得有效场景',write_attempted=False)
            self.log('部分功能未恢复：地图载入尚未稳定，请稍后手动开启。');return False
        if scope!=self._memory_restore_scope:
            self._memory_restore_cancel('地图对象已变化，剩余功能未继续恢复');return False
        needs_stamina=any(kind=='cheat' and (key=='infinite_stamina' or (key=='mount_skill_no_cd' and desired))
            for kind,key,desired in self._memory_restore_queue[:1 if self._memory_restore_started else len(self._memory_restore_queue)])
        def stamina_ready():
            if not needs_stamina:return True
            from feature_status import native_stamina
            try:return native_stamina(game) is not None
            except Exception:return False
        if self._memory_restore_started:
            if scope!=self._memory_restore_scope or scene_generation!=self._memory_restore_scene_generation:
                self._memory_restore_cancel('地图再次载入，剩余功能未继续恢复');return False
            ready=bool(game.h_process and game.is_gameplay_ready() and scope)
            known=stamina_ready() if ready else False
            if game.scene_identity()!=scope or getattr(game,'_scene_generation',0)!=scene_generation:
                self._memory_restore_cancel('地图再次载入，剩余功能未继续恢复');return False
            if ready and known:return True
            reason='无限体力原生状态尚不可读' if ready else '地图载入尚未稳定'
        else:
            ready=bool(game.h_process and game.is_gameplay_ready() and scope)
            observed=(scene_generation,scope) if ready else None
            if observed!=self._memory_restore_stable_scope:
                self._memory_restore_stable_scope=observed;self._memory_restore_stable_since=now if ready else None
            reason='地图载入尚未稳定'
            if ready and now-self._memory_restore_stable_since>=.3:
                known=stamina_ready()
                if game.scene_identity()!=scope or getattr(game,'_scene_generation',0)!=scene_generation:
                    self._memory_restore_stable_scope=None;self._memory_restore_stable_since=None
                elif known and now<self._memory_restore_deadline:
                    # Accept this scope only after the stable, readable entry gate.
                    self._memory_restore_scene_generation=scene_generation
                    return True
                else:reason='无限体力原生状态尚不可读'
        if now>=self._memory_restore_deadline:
            self._memory_restore_cancel(reason)
            self._memory_restore_event('not_ready',reason=reason,write_attempted=False)
            self.log('部分功能未恢复：'+reason+'，请稍后手动开启。')
            return False
        self.root.after(150,lambda:self._memory_restore_step(generation))
        return False

    def _memory_restore_confirm_basic(self,generation):
        """Confirm an existing async feature request; never replay it."""
        pending=getattr(self,'_memory_restore_basic_pending',None)
        if pending is None:return True
        game=self.hooker
        if (pending['generation']!=generation or self._memory_restore_generation!=generation or
            pending['process']!=(getattr(game,'pid',None),getattr(game,'_process_generation',0)) or
            pending['scope']!=game.scene_identity() or
            pending['scene_generation']!=getattr(game,'_scene_generation',0)):
            self._memory_restore_cancel('功能执行期间地图或连接已变化');return False
        key=pending['key']
        futures=pending.get('futures',())
        busy=(getattr(self,'_basic_job',False) or getattr(self,'_rule_job',False) or
            getattr(self,'_capacity_preparing',False) or getattr(self,'_treasury_preparing',False) or
            bool(getattr(self,'_workshop_pending',())) or any(not future.done() for future in futures))
        if busy:
            if time.monotonic()>=pending['deadline']:
                self._memory_restore_failures.append(str(key))
                self._memory_restore_event('feature_confirmed',feature=key,requested=pending['desired'],
                    accepted=False,reason='async_basic_timeout')
                self._memory_restore_cancel('功能结果尚未确认，剩余功能未继续恢复')
            else:self.root.after(150,lambda:self._memory_restore_step(generation))
            return False
        failed=False
        for future in futures:
            try:result=future.result()
            except Exception:failed=True;continue
            if result is False or (isinstance(result,tuple) and result and result[0] is False):failed=True
            if isinstance(result,dict) and 'enabled' in result and result['enabled']!=pending['desired']:
                failed=True
        actual=self.cheat_states.get(key)
        confirmed=(isinstance(actual,bool) and actual==pending['desired'] and
            key not in getattr(self,'_feature_unknown',()) and not failed)
        if not confirmed:self._memory_restore_failures.append(str(key))
        self._memory_restore_event('feature_confirmed',feature=key,requested=pending['desired'],
            accepted=confirmed,reason='async_basic_completed',actual=actual,
            unknown=key in getattr(self,'_feature_unknown',()))
        self._memory_restore_basic_pending=None
        return True

    def _memory_restore_step(self,generation):
        if not self.running:return
        if generation!=self._memory_restore_generation:return
        if self._memory_busy:
            self._memory_restore_cancel('正在切换存档');return
        if not self._memory_restore_confirm_basic(generation):return
        if not self._memory_restore_gate(generation):return
        if getattr(self,'_capacity_preparing',False) or getattr(self,'_treasury_preparing',False) or getattr(self,'_basic_job',False) or getattr(self,'_rule_job',False) or self._workshop_pending:
            self.root.after(150,lambda:self._memory_restore_step(generation));return
        if self._memory_restore_queue:
            kind,key,desired=self._memory_restore_queue.pop(0)
            self._memory_restore_started=True
            if kind=='cheat':
                if bool(self.cheat_states.get(key))!=desired:
                    prior_jobs={id(future) for future,_ in getattr(self,'_workshop_jobs',())}
                    try:accepted=self.toggle_cheat(key,play_beep=False,diagnostic_origin='memory_restore')
                    except Exception as error:
                        accepted=False;self.log('记忆恢复未完成：'+str(error))
                    if accepted is not True:
                        self._memory_restore_failures.append(str(key))
                    else:
                        from basic_ui import BASIC_FEATURES
                        from advanced_rules import LABELS as ADVANCED_RULE_LABELS
                        futures=tuple(future for future,_ in getattr(self,'_workshop_jobs',()) if id(future) not in prior_jobs)
                        if futures or key in BASIC_FEATURES or key in ADVANCED_RULE_LABELS or key in ('treasury_link','wallet_capacity','day_night_pause'):
                            self._memory_restore_basic_pending=dict(key=key,desired=bool(desired),generation=generation,
                                process=self._memory_restore_process,scope=self._memory_restore_scope,
                                scene_generation=self._memory_restore_scene_generation,futures=futures,
                                deadline=time.monotonic()+(2.1 if key in BASIC_FEATURES else 10.))
                        elif self.cheat_states.get(key) is not desired:
                            self._memory_restore_failures.append(str(key))
                    self._memory_restore_event('feature',feature=key,requested=desired,accepted=accepted is True)
            else:
                from workshop_switches import SWITCH_LABELS
                if key in SWITCH_LABELS:
                    scope=self._memory_restore_scope;scene_generation=self._memory_restore_scene_generation
                    def run(scope=scope,key=key,desired=desired,generation=generation,scene_generation=scene_generation):
                        if (generation!=self._memory_restore_generation or self.hooker.scene_identity()!=scope or
                            getattr(self.hooker,'_scene_generation',0)!=scene_generation):
                            raise WorkshopUnavailable('存档已变化，记忆恢复已取消')
                        return self.hooker.set_workshop_switch(key,desired)
                    def finish(result,code=key,desired=desired,generation=generation,scope=scope):
                        if generation!=self._memory_restore_generation:return
                        if self.hooker.scene_identity()!=scope:
                            self._memory_restore_failures.append(str(code));return
                        failed=isinstance(result,Exception) or not result[0] or bool(result[1])!=bool(desired)
                        if failed:
                            self._memory_restore_failures.append(str(code))
                            self.log('记忆恢复未完成：'+(str(result) if isinstance(result,Exception) else str(result[2])))
                        if not isinstance(result,Exception):self._workshop_states[code]=result[1];self.paint_workshop_switch(code)
                        self._memory_restore_event('feature',feature=code,requested=desired,accepted=not failed)
                    self._workshop_pending.add(key)
                    def done(result,code=key,finish=finish):
                        self._workshop_pending.discard(code);finish(result)
                    self._workshop_jobs.append((self._workshop_executor.submit(run),done))
            self.root.after(150,lambda:self._memory_restore_step(generation));return
        snapshot=self._memory_restore_snapshot
        for key,value in snapshot['hud'].items():
            if key in HUD_KEYS and hasattr(self,key):getattr(self,key).set(value)
        self.sync_all_hud_options();self.toggle_master_hud()
        # Use existing speed controls so original-value tracking and bounds apply.
        self.monarch_speed.set(snapshot['monarch_speed']);self.npc_speed.set(snapshot['npc_speed'])
        self.apply_monarch_speed(snapshot['monarch_speed']);self.apply_npc_speed(snapshot['npc_speed'])
        from feature_memory import restoration_mismatches
        from workshop_switches import SWITCH_LABELS
        failures=self._memory_restore_failures
        effective=snapshot
        if getattr(self.hooker,'_wallet_travel_guard',False) and not snapshot['cheats'].get('wallet_capacity'):
            effective=dict(snapshot,cheats=dict(snapshot['cheats'],wallet_capacity=True))
            self._memory_restore_event('capacity_retained',reason='overflow_protection')
        failures.extend(restoration_mismatches(effective,self._feature_configs,self.cheat_states,
            getattr(self,'_feature_unknown',()),getattr(self,'_workshop_states',{}),SWITCH_LABELS))
        for name,label in (('monarch_speed','君主速度'),('npc_speed','子民速度')):
            actual=getattr(self,'applied_'+name,None)
            if actual is not None and abs(actual-snapshot[name])>.0001:failures.append(label)
        self._memory_restore_failures=failures=list(dict.fromkeys(failures))
        self._memory_restore_active=False
        self._memory_restore_event('finished',failed=list(failures),complete=not failures)
        self.log('部分记忆未恢复：'+'、'.join(failures) if failures else '已按记忆恢复可用开关；单次消费、招募和工坊动作不会自动重放。')
        self.cache_feature_memory()

    def memory_before_close(self):
        if self._memory_busy:self.log('正在关闭切档前的功能，请稍候');return False
        if self._memory_current_key and not self._memory_guard_pending:
            self._memory_record(self.feature_memory_snapshot(),closing=True)
        elif not self._memory_current_key and getattr(self,'_memory_global_candidate',None):
            key,snapshot,engine=self._memory_global_candidate
            self.feature_memory.remember(key,snapshot,engine)
        try:self.feature_memory.flush()
        except OSError as error:self.log('记忆保存失败：'+str(error))
        return True




    def open_feature_memory(self):
        from crownwatch_ui.settings_pages import memory
        return memory(self)

    def memory_setting(self,key,value):
        if key in ('enabled','mode') and self.feature_memory.data[key]!=value:
            self._memory_global_candidate=None
        self.feature_memory.data[key]=value
        if key=='guard':
            for name in ('_memory_guard_var','_memory_dialog_guard'):
                variable=getattr(self,name,None)
                if variable is not None and variable.get()!=bool(value):variable.set(bool(value))
        self._memory_persist()

    def refresh_memory_rows(self):
        from crownwatch_ui.settings_pages import memory_rows
        return memory_rows(self)
