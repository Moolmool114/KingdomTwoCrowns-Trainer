"""Small adapter to the existing buttons, worker, memory and status observer."""
from advanced_rules import AdvancedRules,LABELS
from workshop_runtime import bind_scene_task
from camp_preference import CampPreference,persistent_preference_path
from feedback import data_directory
import time

DETAILS={
    'pike_durability':('🧱 防御工程与极速建设','长矛的剩余使用次数不再减少；不改变士兵血量。'),
    'ninja_durability':('🧱 防御工程与极速建设','忍者受击时不消耗耐久。'),
    'berserker_durability':('🧱 防御工程与极速建设','狂战士受击时不消耗耐久。'),
    'preserve_camps':('☀️ 环境战术与开发者控制台','砍树后保留难民营与商人营地；开关独立保存。'),
    'catapult_safe':('🧱 防御工程与极速建设','投石与火桶不伤害友方单位和建筑，仍可伤害怪物。'),
    'ruler_no_cooldown':('👑 君主与坐骑 (生存保障)','君主神器与人物技能无需等待冷却。'),
}

def configs():
    return [dict(id=key,name=label,desc=DETAILS[key][1],tab='general',category=DETAILS[key][0],hotkey_name='手动',
                 vk=None,modifiers=(),pill_text='手动',recommended=False,cheat_id=None,custom_rule=True)
            for key,label in LABELS.items()]

def integrate_configs(existing):
    rows=[row for row in existing if row['id'] not in LABELS]
    for row in configs():
        positions=[i for i,item in enumerate(rows) if item.get('tab')==row['tab'] and item.get('category')==row['category']]
        rows.insert(positions[-1]+1 if positions else len(rows),row)
    return rows

class AdvancedRulesUI:
    def sync_specialist_row(self,theme):
        """Reuse existing role state and buttons; display only the map's role."""
        selected={'shogun':'ninja_durability','norse_lands':'berserker_durability'}.get(theme,'pike_durability')
        keys=('pike_durability','ninja_durability','berserker_durability')
        widgets=getattr(self,'cheat_widgets',{})
        rows=[widgets[k]['row'] for k in keys if k in widgets]
        if len(rows)!=3:return
        sections=getattr(self,'_general_sections',None)
        if sections:
            for key in keys:sections.visibility(widgets[key]['row'],key==selected)
            return
        parent=rows[0].master
        # Preserve the original section ordering when an unpacked row returns.
        packed=list(parent.pack_slaves());indices=[packed.index(row) for row in rows if row in packed]
        following=packed[max(indices)+1] if indices and max(indices)+1<len(packed) else None
        for row in rows:row.pack_forget()
        options=dict(fill='x',pady=2)
        if following is not None:options['before']=following
        widgets[selected]['row'].pack(**options)

    def init_camp_preference(self):
        from installation_profile import installation_root
        path=persistent_preference_path() if installation_root() is not None else data_directory()/'camp_preference.json'
        self._camp_preference=CampPreference(path)
        self._camp_reconcile=self._camp_preference.known
        self._camp_restore_due=0.;self._camp_restore_queued=False;self._camp_restore_error=None
        if self._camp_preference.error:self.log('营地开关设置读取失败：'+self._camp_preference.error)

    def sample_camp_preference(self,ready,now):
        store=getattr(self,'_camp_preference',None)
        if not store or not (store.enabled or self._camp_reconcile):return
        if not ready or now<self._camp_restore_due or self._camp_restore_queued:return
        self._camp_restore_due=now+1.
        if 'preserve_camps' in getattr(self,'_rule_jobs',()):return
        service=getattr(self.hooker,'_advanced_rules',None)
        process=(self.hooker.pid,getattr(self.hooker,'_process_generation',0))
        if (store.enabled and not self._camp_reconcile and service and service.bindings
            and service.bindings.scope==process and service.enabled['preserve_camps']):return
        self._camp_restore_queued=True
        def restore():
            self._camp_restore_queued=False
            if not self.running or not self.hooker.h_process:return
            if process!=(self.hooker.pid,getattr(self.hooker,'_process_generation',0)):return
            self.request_advanced_rule('preserve_camps',store.enabled,automatic=True)
        from standalone_runtime import post_ui
        post_ui(self,restore)

    def camp_rules_to_keep(self):
        store=getattr(self,'_camp_preference',None);service=getattr(self.hooker,'_advanced_rules',None)
        if store and store.enabled and service and service.enabled['preserve_camps']:
            patch=service.patches.get('camp')
            if patch and patch.observed() is True:return frozenset({'preserve_camps'})
        return frozenset()

    def rule_service(self):
        value=getattr(self.hooker,'_advanced_rules',None)
        if value is None:value=self.hooker._advanced_rules=AdvancedRules(self.hooker,self._workshop_executor)
        return value

    def request_advanced_rule(self,key,enabled=None,automatic=False,*,audible=True):
        pending=getattr(self,'_rule_jobs',None)
        if pending is None:pending=self._rule_jobs=set()
        if key in pending:self.log('此功能正在更新，请稍候');return False
        store=getattr(self,'_camp_preference',None) if key=='preserve_camps' else None
        desired=(not (store.enabled if store else self.cheat_states.get(key,False))) if enabled is None else bool(enabled)
        if store and not automatic:
            try:store.set_enabled(desired)
            except OSError as error:
                self.log('营地开关未保存：'+str(error));return False
            self._camp_reconcile=True;self._camp_restore_due=0.;self._camp_restore_error=None
        if not self.hooker.h_process:
            if store:
                self.update_cheat_ui(key);self.log('营地保留：'+('等待连接游戏' if desired else '已关闭'))
                if audible and not automatic:
                    from software_sound import play_toggle
                    play_toggle(self,desired)
                return True
            self.log('请先进入可操控地图');return False
        pending.add(key);self._rule_job=True;service=self.rule_service()
        self.hooker._feature_revision=getattr(self.hooker,'_feature_revision',0)+1
        widget=self.cheat_widgets.get(key)
        if widget:widget['button'].configure(state='disabled')
        def operation():return service.set_feature(key,desired)
        def finished(result):
            pending.discard(key);self._rule_job=bool(pending)
            self.hooker._feature_revision=getattr(self.hooker,'_feature_revision',0)+1
            for name in LABELS:
                self.cheat_states[name]=service.enabled[name]
                widget=self.cheat_widgets.get(name)
                if widget:widget['button'].configure(state='disabled' if name in pending else 'normal')
                self.update_cheat_ui(name)
            if isinstance(result,Exception):message=str(result);ok=False
            else:message=result['message'];ok=result['enabled']
            if store:
                if isinstance(result,Exception):self._camp_restore_due=time.monotonic()+30.
                else:self._camp_reconcile=False;self._camp_restore_error=None
                if automatic and isinstance(result,Exception):
                    error=((self.hooker.pid,getattr(self.hooker,'_process_generation',0)),message)
                    if self._camp_restore_error==error:return
                    self._camp_restore_error=error
            self.log(message);self.overlay.notify_workshop(message,ok)
            if audible and not automatic:
                from software_sound import play_toggle, play_ui
                if isinstance(result,Exception):
                    play_ui(self,'error')
                else:
                    play_toggle(self,ok)
        task=bind_scene_task(self.hooker,operation) if desired else operation
        self._workshop_jobs.append((self._workshop_executor.submit(task),finished));return True
