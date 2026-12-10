"""Read-only feature observation on the existing one-second worker queue."""

from game_compatibility import binding, game_switch

def stamina_address(game):
    cached=getattr(game,'_native_stamina_layout',None)
    scope=game.scene_identity()
    if not scope:
        if not cached or cached[0][:2]!=(game.pid,getattr(game,'_process_generation',0)):return 0
        klass=cached[0][2]
        static=game.read_ptr(klass+0xB8)
        return static+cached[1] if static else 0
    player=scope[3];klass=game.read_ptr(player)
    key=(game.pid,getattr(game,'_process_generation',0),klass)
    if not cached or cached[0]!=key:
        runtime=game._get_workshop_runtime()
        if runtime.class_name(player)!='Player':return 0
        offset=runtime.fields(player).get('DebugInfiniteStamina')
        if offset is None:return 0
        cached=game._native_stamina_layout=(key,offset)
    static=game.read_ptr(klass+0xB8)
    return static+cached[1] if static else 0

def native_stamina(game):
    if not binding(game).classic_writes:
        return game_switch(game, 'infinite_stamina')
    address=stamina_address(game)
    value=game.read_mem(address,1) if address else None
    return value==b'\x01' if value in (b'\x00',b'\x01') else None

def restore_native_stamina(game):
    """An explicit OFF also clears the game's independent debug switch."""
    address=stamina_address(game)
    value=game.read_mem(address,1) if address else None
    if value==b'\x01':return bool(game.write_byte(address,0) and game.read_mem(address,1)==b'\x00')
    return value==b'\x00' or not address

def set_native_stamina(game,enabled):
    """Set and confirm the actual game rule; no refill worker or fatigue hooks."""
    import logging
    evidence=dict(requested=bool(enabled),stage='resolve',reason=None,before=None,after=None,
        write_attempted=False,write_returned=None,scope_unchanged=None,address_unchanged=None,
        process_generation=getattr(game,'_process_generation',0),scene_generation=getattr(game,'_scene_generation',0))
    def scope():
        return (getattr(game,'pid',None),getattr(game,'_process_generation',0),
            getattr(game,'_scene_generation',0),game.scene_identity())
    def finish(result,stage,reason):
        evidence.update(stage=stage,reason=reason,success=result)
        game._native_stamina_last_result=evidence.copy()
        # One bounded action receipt, using the existing diagnostic buffer. No
        # additional polling, raw addresses or game reads in the logger.
        try:
            diary=getattr(game,'_runtime_diagnostics',None)
            if diary:diary.event('native_stamina_operation',**evidence)
            logging.getLogger('KingdomTrainer').info('[NATIVE_STAMINA_OPERATION] %s',evidence)
        except Exception:pass
        return result
    try:
        initial=scope();address=stamina_address(game)
        evidence['address_resolved']=bool(address)
        value=game.read_mem(address,1) if address else None
        evidence['before']=value==b'\1' if value in (b'\0',b'\1') else None
        if value not in (b'\0',b'\1'):return finish(None,'read_before','native_flag_unreadable')
        evidence['scope_unchanged']=scope()==initial
        if not evidence['scope_unchanged']:return finish(None,'validate_before','scope_changed_before_write')
        evidence['address_unchanged']=stamina_address(game)==address
        if not evidence['address_unchanged']:return finish(None,'validate_before','address_changed_before_write')
        evidence['scope_unchanged']=scope()==initial
        if not evidence['scope_unchanged']:return finish(None,'validate_before','scope_changed_before_write')
        desired=b'\1' if enabled else b'\0'
        if value!=desired:
            evidence['write_attempted']=True
            evidence['write_returned']=bool(game.write_byte(address,int(bool(enabled))))
            if not evidence['write_returned']:return finish(False,'write','native_write_failed')
        evidence['scope_unchanged']=scope()==initial
        if not evidence['scope_unchanged']:return finish(False,'validate_after','scope_changed_after_write')
        evidence['address_unchanged']=stamina_address(game)==address
        if not evidence['address_unchanged']:return finish(False,'validate_after','address_changed_after_write')
        after=game.read_mem(address,1)
        evidence['after']=after==b'\1' if after in (b'\0',b'\1') else None
        # The readback itself may race a scene change. Never report the old
        # map's byte as confirmation of the newly loaded map.
        evidence['scope_unchanged']=scope()==initial
        if not evidence['scope_unchanged']:return finish(False,'validate_after','scope_changed_during_readback')
        evidence['address_unchanged']=stamina_address(game)==address
        if not evidence['address_unchanged']:return finish(False,'validate_after','address_changed_during_readback')
        evidence['scope_unchanged']=scope()==initial
        if not evidence['scope_unchanged']:return finish(False,'validate_after','scope_changed_during_readback')
        return finish(after==desired,'read_after','confirmed' if after==desired else 'native_readback_mismatch')
    except Exception as error:
        evidence['error_type']=type(error).__name__
        return finish(False if evidence['write_attempted'] else None,'exception','native_stamina_exception')

def native_wall_state(game):
    # The export returns a TypeInfo SLOT, matching Core_SetCheat's dereference.
    slot=getattr(game.core,'Core_GetWallClassPtr',lambda:0)()
    klass=game.read_ptr(slot) if slot else 0
    if not klass:return None
    key=(game.pid,getattr(game,'_process_generation',0),klass)
    if getattr(game,'_wall_status_class',None)!=key:
        runtime=game._get_workshop_runtime()
        if runtime.text(game.read_ptr(klass+0x10))!='Wall':return None
        game._wall_status_class=key
    static=game.read_ptr(klass+0xB8);value=game.read_mem(static,1) if static else None
    return value==b'\1' if value in (b'\0',b'\1') else None

def query_features(game,configs):
    if not game.h_process or not game.is_gameplay_ready():return None
    revision=getattr(game,'_feature_revision',0);scope=game.scene_identity();states={}
    rules = binding(game)
    if not rules.classic_writes:
        if not rules.supports_write('infinite_stamina'):
            return None
        native = native_stamina(game)
        basic = getattr(game, '_basic_actions', None)
        readings = {'infinite_stamina': native}
        mount_control = getattr(game.core, 'Core_Game251MountCooldown', None)
        if rules.supports_write('mount_skill_no_cd') and mount_control is not None:
            state = mount_control(-1)
            readings['mount_skill_no_cd'] = bool(state) if state in (0, 1) else None
        for key, name in (('archers_no_queue', 'Core_Game251ArcherSpacing'), ('fast_beggars', 'Core_Game251CampRate')):
            setting = getattr(game.core, name, None)
            if rules.supports_write(key) and setting is not None:
                state = setting(-1)
                readings[key] = bool(state) if state >= 0 else None
                if basic is not None and state >= 0:
                    basic.enabled[key] = bool(state)
        for name, attr in (('coins_stay_dry', 'coins_stay_dry'), ('fast_coins', 'quick_pay')):
            if rules.supports_write(name):
                control = getattr(basic, attr, None)
                readings[name] = control.observed() if control else False
        if revision != getattr(game, '_feature_revision', 0) or scope != game.scene_identity():
            return None
        return dict(scope=scope, revision=revision, states={name: state for name,state in readings.items() if state is not None},
                    native_stamina=native, unknown=[name for name,state in readings.items() if state is None])
    for row in configs:
        if row.get('deprecated') or 'action_currency' in row:continue
        code=row.get('cheat_id')
        if code is not None:states[row['id']]=bool(game.core.Core_GetCheat(code))
    native=native_stamina(game)
    legacy=states.get('infinite_stamina',False)
    unknown=[]
    mount=getattr(game,'_mount_cooldown',None)
    if mount and mount.enabled and getattr(mount,'error',None):
        states.pop('mount_skill_no_cd',None);unknown.append('mount_skill_no_cd')
    if native is None and not legacy:
        states.pop('infinite_stamina',None);unknown.append('infinite_stamina')
    else:states['infinite_stamina']=bool(legacy or native)
    basic=getattr(game,'_basic_actions',None)
    for name in ('fast_beggars','archers_no_queue'):
        states[name]=bool(basic and basic.enabled.get(name))
    courage=getattr(basic,'worker_courage',None)
    value=courage.observed() if courage is not None else (None if basic and basic.enabled.get('worker_courage') else False)
    if value is None:unknown.append('worker_courage')
    else:
        states['worker_courage']=value
        if basic and 'worker_courage' in basic.enabled:basic.enabled['worker_courage']=value
    quick=getattr(basic,'quick_pay',None)
    dry=getattr(basic,'coins_stay_dry',None)
    value=dry.observed() if dry is not None else False
    if value is None:unknown.append('coins_stay_dry')
    else:
        states['coins_stay_dry']=value
        if basic and 'coins_stay_dry' in basic.enabled:basic.enabled['coins_stay_dry']=value
    value=quick.observed() if quick is not None else (None if basic and basic.enabled.get('fast_coins') else False)
    if value is None:unknown.append('fast_coins')
    else:
        states['fast_coins']=value
        if basic and 'fast_coins' in basic.enabled:basic.enabled['fast_coins']=value
    from advanced_rules import LABELS
    rules=getattr(game,'_advanced_rules',None)
    for name,value in (rules.observe() if rules else {name:False for name in LABELS}).items():
        if value is None:unknown.append(name)
        else:states[name]=value
    # The native wall flag and pause switch also have independent game state.
    wall=native_wall_state(game)
    if wall is not None:states['invulnerable_walls']=bool(states.get('invulnerable_walls') or wall)
    runtime=game._get_workshop_runtime();director=game.read_ptr(scope[0]+0x30)
    if director:
        offset=runtime.fields(director).get('_playing')
        value=game.read_mem(director+offset,1) if offset is not None else None
        if value in (b'\0',b'\1'):states['day_night_pause']=value==b'\0'
    if revision!=getattr(game,'_feature_revision',0) or scope!=game.scene_identity():return None
    return dict(scope=scope,revision=revision,states=states,native_stamina=native,unknown=unknown)

class FeatureStatusUI:
    def poll_feature_status(self):
        import time
        now=time.monotonic()
        if now<getattr(self,'_feature_poll_due',0) or getattr(self,'_feature_polling',False):return
        if not self.hooker.h_process or getattr(self,'_memory_busy',False) or getattr(self,'_memory_guard_pending',False):return
        if getattr(self,'_capacity_preparing',False) or getattr(self,'_treasury_preparing',False) or getattr(self,'_basic_job',False) or getattr(self,'_rule_job',False):return
        self._feature_poll_due=now+1.;self._feature_polling=True
        future=self._workshop_executor.submit(query_features,self.hooker,self._feature_configs)
        self._workshop_jobs.append((future,self.finish_feature_status))

    def finish_feature_status(self,result):
        self._feature_polling=False
        if isinstance(result,Exception) or not result:return
        if getattr(self,'_memory_busy',False) or getattr(self,'_memory_guard_pending',False):return
        if result['revision']!=getattr(self.hooker,'_feature_revision',0) or result['scope']!=self.hooker.scene_identity():return
        from runtime_diagnostics import record_observed_features
        record_observed_features(self.hooker,result['states'],result.get('unknown',()))
        new_scope=getattr(self,'_feature_observed_scope',None)!=result['scope']
        self._feature_observed_scope=result['scope']
        old_unknown=getattr(self,'_feature_unknown',set());self._feature_unknown=set(result.get('unknown',()))
        for name in (old_unknown^self._feature_unknown)|(self._feature_unknown if new_scope else set()):
            if name in self.cheat_states:self.update_cheat_ui(name)
        for name,value in result['states'].items():
            if name in self.cheat_states and (self.cheat_states[name]!=value or new_scope):
                self.cheat_states[name]=value;self.update_cheat_ui(name)
