"""Opt-in event rules; isolated from HUD, economy and legacy patch ownership."""
from game_compatibility import binding, invoke_game
import logging,math,struct,threading,time
from game_native_contracts import WORLD_AUTH_RVA, world_authority_matches
from kingdom_info import collection
from map_site_catalog import native_site
from rule_runtime import RuleBindings,OwnedPatch,create_gate,adopt_gate,qwords
from rule_gates_generated import CAMP_GATE,DAMAGE_GATE,DAMAGE_GATE_251
from rule_contracts import CONTRACTS, contracts_for
from specialist_rules import SpecialistRules,SLOTS as SPECIALIST_KEYS
from workshop_runtime import SCENE_CHANGED, SCENE_LOADING, WorkshopSceneChanged, WorkshopUnavailable

LOG=logging.getLogger('KingdomTrainer')
LABELS={'pike_durability':'长矛使用次数不减','ninja_durability':'忍者耐久不减',
        'berserker_durability':'狂战士耐久不减','preserve_camps':'砍树保留营地',
        'catapult_safe':'投石车无误伤','ruler_no_cooldown':'神器与人物技能免冷却'}
FRIEND_TYPES=('Character','Wall','Player','FriendlyTroll','HelsGhost','WarriorGhost','Catapult','Tower','Hermit','Dog')
CONFIG_FIELDS={'_itemCooldown','cooldown','_cooldownAddPerTroll'}
SKILLS_LOADING = '君主技能正在载入'


class _RulerSkillsLoading(WorkshopSceneChanged):
    """The current scene is valid, but the ruler's live components are still loading."""

def components_on_go(game,runtime,go):
    native=game.read_ptr(go+0x10) if go else 0
    count=game.read_int(native+0x30) if native else 0
    array=game.read_ptr(native+0x20) if native else 0
    raw=game.read_mem(array,count*16) if array and 0<count<=128 else None
    if raw is None or len(raw)!=count*16:return {}
    result={}
    for _,component in struct.iter_unpack('<QQ',raw):
        handle=game.read_ptr(component+0x18) if component else 0
        obj=game.read_ptr(handle) if handle else 0
        if obj and game.read_ptr(obj+0x10)==component:result[runtime.class_name(obj)]=obj
    return result

class AdvancedRules:
    def __init__(self,game,executor=None):
        self.game=game;self.executor=executor;self.lock=threading.RLock()
        self.enabled={key:False for key in LABELS};self.bindings=None;self.patches={};self.records={}
        self.future=None;self.due=0.;self.skill_scope=None;self.authority_scope=None;self.player_cache={}
        self.specialists=None
        self.fire_prefabs=None;self.player_due=0.;self.last_error=0.;self.errors={}
        self.metrics={'passes':0,'last_ms':0.,'writes':0,'ability_discoveries':0}

    def _binding(self):
        key=(self.game.pid,getattr(self.game,'_process_generation',0))
        if self.bindings is None or self.bindings.scope!=key:
            self.bindings=RuleBindings(self.game);self.patches={};self.records={};self.player_cache={}
            self.enabled={name:False for name in LABELS};self.authority_scope=None;self.fire_prefabs=None
            self.skill_scope = None
            self.specialists=None
        return self.bindings

    def _world_auth(self):
        game = self.game
        bindings = self._binding()
        scope = bindings.runtime.refresh_scene()
        if scope != self.authority_scope:
            if not world_authority_matches(game):
                raise WorkshopUnavailable('本项世界权限入口未验证')
            authoritative = invoke_game(bindings.runtime, WORLD_AUTH_RVA)
            self._check_current_scene(scope)
            if not authoritative:
                raise WorkshopUnavailable('此功能需由单人玩家或联机房主操作')
            self.authority_scope = scope
        return scope

    def _check_current_scene(self, expected):
        current = self.game.scene_identity()
        if not current or (expected is not None and current != expected):
            raise WorkshopSceneChanged(SCENE_CHANGED if current else SCENE_LOADING)
        return current

    def _component_query(self):
        b=self._binding();info=b.method_info(b.klass('ForestItem'),'TryGetComponent',2)
        owner=b.runtime.ptr(info+0x20)
        if b.runtime.text(b.runtime.ptr(owner+0x10))!='Component' or b.runtime.text(b.runtime.ptr(owner+0x18))!='UnityEngine':
            raise WorkshopUnavailable('组件查询身份未验证')
        address=b.runtime.ptr(info)
        if self.game.read_mem(address,1) in (None,b'\xE9',b'\xEB',b'\xC3'):
            raise WorkshopUnavailable('组件查询已被外部修改')
        return address,info

    def _prepare_pike(self):
        if 'pike' not in self.patches:
            b=self._binding();at,body,_=b.contract('pike')
            c=contracts_for(self.game)['pike']
            self.patches['pike']=OwnedPatch(b,at,body[:1],b'\xC3',guard=(at,c['size'],c['sha256'],0))
        return (self.patches['pike'],)

    def _specialists(self):
        b=self._binding()
        if self.specialists is None:self.specialists=SpecialistRules(b,self._component_query)
        return self.specialists

    def _prepare_camp(self,adopt_only=False):
        if 'camp' not in self.patches:
            b=self._binding();query,info=self._component_query()
            context=qwords(0,b.managed_type('BeggarCamp'),b.managed_type('MerchantSpawner'),query,info)
            markers=(0x1111222233334444,0x5555666677778888)
            patch=adopt_gate(b,'camp',CAMP_GATE,markers,context)
            if patch is None and not adopt_only:patch=create_gate(b,'camp',CAMP_GATE,markers,context)
            if patch is None:return ()
            self.patches['camp']=patch
        return (self.patches['camp'],)

    def _prepare_damage(self):
        b=self._binding()
        if 'stone' not in self.patches or 'fire' not in self.patches:
            # Validate both before installing either branch.
            b.contract('stone');b.contract('fire');b.contract('pool_query')
            query,info=self._component_query();context=bytearray(256)
            struct.pack_into('<QQQQ',context,0,0,query,info,b.managed_type('Enemy'))
            types=[b.managed_type(name) for name in FRIEND_TYPES]
            struct.pack_into('<Q',context,0x70,len(types))
            context[0x80:0x80+8*len(types)]=qwords(*types)
            pool=b.klass('Pool');shape=b.class_fields(pool)
            primary=shape.get('prefab');secondary=shape.get('_prefab',0)
            if primary is None:raise WorkshopUnavailable('火焰来源字段未验证')
            get_go=b.method(b.klass('DamagingArea'),'get_gameObject',0,parameters=(),
                            owner=('UnityEngine','Component'),returns='UnityEngine.GameObject')
            pool_info=b.method_info(pool,'GetPoolByInstance',1)
            struct.pack_into('<QQQQ',context,0x40,get_go,b.runtime.ptr(pool_info),pool_info,primary)
            struct.pack_into('<Q',context,0x78,secondary)
            is251 = binding(self.game).native_layout == 3
            for key,mode in (('stone',0),('fire',1)):
                if key in self.patches:continue
                struct.pack_into('<Q',context,0x68,mode)
                gate = DAMAGE_GATE_251 if (key == 'fire' and is251) else DAMAGE_GATE
                markers = (0x9999AAAABBBBCCCD,0xDDDDEEEEFFFF1112) if (key == 'fire' and is251) else (0x9999AAAABBBBCCCC,0xDDDDEEEEFFFF1111)
                patch=create_gate(b,key,gate,markers,context)
                self.patches[key]=patch
            fire=self.patches['fire']
            b.write(fire.context+0x60,qwords(fire.region+0x1400))
        return self.patches['stone'],self.patches['fire']

    def _refresh_fire(self):
        g=self.game;b=self._binding();r=b.runtime;scope=g.scene_identity()
        if not scope:raise WorkshopUnavailable('地图尚未准备好')
        shape=r.fields(scope[1]);offset=shape.get('catapults');prefabs=set()
        source=g.read_ptr(scope[1]+offset) if offset is not None else 0
        if source and r.class_name(source)=='Sided`1':
            sides=r.fields(source)
            rows=tuple(g.read_ptr(source+sides[name]) for name in ('left','right')) if all(name in sides for name in ('left','right')) else None
        else:rows=collection(g,r,source,64) if offset is not None else None
        if rows is None:raise WorkshopUnavailable('投石车列表未读取')
        for obj in rows:
            if r.class_name(obj)!='Catapult' or not native_site(g,obj):continue
            field=r.fields(obj).get('barrelPrefab')
            barrel=g.read_ptr(obj+field) if field is not None else 0
            oil=components_on_go(g,r,barrel).get('OilBarrel')
            if not oil:continue
            field=r.fields(oil).get('damagingAreaPrefab')
            prefab=g.read_ptr(oil+field) if field is not None else 0
            if prefab and g.read_ptr(prefab+0x10):prefabs.add(prefab)
        if len(prefabs)>32:raise WorkshopUnavailable('火焰来源超过本项范围')
        value=tuple(sorted(prefabs))
        if value!=self.fire_prefabs:
            fire=self.patches['fire'];at=fire.region+(0x1600 if getattr(self,'_fire_bank',0)==0 else 0x1400)
            b.write(at,qwords(len(value),*value))
            b.write(fire.context+0x60,qwords(at));self._fire_bank=1-getattr(self,'_fire_bank',0);self.fire_prefabs=value

    def _alive(self,obj,native,klass):
        return self.game.read_ptr(obj+0x10)==native and self.game.read_ptr(obj)==klass

    def _float(self,obj,field):
        g=self.game;r=self._binding().runtime;shape=r.fields(obj);offset=shape.get(field)
        if offset is None or not 0x10<=offset<0x2000:raise WorkshopUnavailable('技能字段未验证：'+field)
        raw=g.read_mem(obj+offset,4)
        if raw is None or len(raw)!=4:raise WorkshopUnavailable('技能状态未读取')
        value=struct.unpack('<f',raw)[0]
        if not math.isfinite(value) or not 0<=value<=86400:raise WorkshopUnavailable('技能冷却数值异常')
        return offset,value

    def _zero_config(self,obj,field,scope=None):
        if field not in CONFIG_FIELDS:raise WorkshopUnavailable('此字段不属于技能冷却')
        g=self.game;offset,value=self._float(obj,field);native=g.read_ptr(obj+0x10);klass=g.read_ptr(obj)
        if not native or not klass:
            raise _RulerSkillsLoading(SKILLS_LOADING)
        key=(obj,field);old=self.records.get(key)
        if old and (old['native'], old['klass']) == (native, klass):
            if value == 0.:
                old['scope'] = scope
                return
            original_reloaded = scope is not None and old['scope'] != scope and old['original'] == value
            if not original_reloaded:
                raise WorkshopUnavailable('技能冷却已被外部更改，本项已停止')
        if old is None and len(self.records)>=256:
            raise WorkshopUnavailable('技能对象数量超过本项范围')
        if scope is not None:
            self._check_current_scene(scope)
        self.records[key] = {'obj': obj, 'native': native, 'klass': klass, 'offset': offset,
                             'original': value, 'scope': scope}
        if value!=0.:
            if g.write_float(obj+offset,0.) is False or g.read_mem(obj+offset,4)!=b'\0'*4:
                raise WorkshopUnavailable('技能冷却写入未确认')
            self.metrics['writes']+=1

    def _restore_skills(self):
        g=self.game;failures=[]
        for key,row in list(self.records.items()):
            if self._alive(row['obj'],row['native'],row['klass']):
                address=row['obj']+row['offset'];raw=g.read_mem(address,4)
                if raw==b'\0'*4 and row['original']!=0.:
                    if g.write_float(address,row['original']) is False or g.read_mem(address,4)!=struct.pack('<f',row['original']):failures.append(key);continue
                # An external value is kept; don't restore a stale timer/animation flag.
            self.records.pop(key,None)
        if failures:raise WorkshopUnavailable('部分技能冷却恢复未确认')

    def _children(self,player,name):
        b=self._binding();r=b.runtime;klass=self.game.read_ptr(player)
        # Current Unity exposes (Type, bool) on GameObject, not Component.
        info=b.method_info(klass,'get_gameObject',0,parameters=(),
                           owner=('UnityEngine','Component'),returns='UnityEngine.GameObject')
        game_object=r.managed_info(player,info)
        if not game_object or not self.game.read_ptr(game_object+0x10):
            raise _RulerSkillsLoading(SKILLS_LOADING)
        info=b.method_info(self.game.read_ptr(game_object),'GetComponentsInChildren',2,
                           parameters=('System.Type','System.Boolean'),owner=('UnityEngine','GameObject'))
        array=r.managed_info(game_object,info,b.managed_type(name),True)
        rows=collection(self.game,r,array,64)
        if rows is None:raise WorkshopUnavailable('技能组件列表未读取')
        return rows

    def _refresh_skills(self,force=False,expected=None):
        g=self.game;b=self._binding();r=b.runtime;now=time.monotonic()
        scope = self._check_current_scene(expected)
        if self.skill_scope != scope:
            self.player_cache.clear()
            for key, row in tuple(self.records.items()):
                if not self._alive(row['obj'], row['native'], row['klass']):
                    self.records.pop(key)
        for player in (g.read_ptr(scope[1]+0x80),g.read_ptr(scope[1]+0x88)):
            if not player or not native_site(g,player):continue
            shape=r.fields(player);local=shape.get('hasLocalAuthority')
            if local is None or g.read_mem(player+local,1)!=b'\1':continue
            rider=shape.get('_activeRider');native=g.read_ptr(player+0x10)
            go = g.read_ptr(native + 0x20) if native else 0
            count=g.read_int(go+0x30) if go else 0;array=g.read_ptr(go+0x20) if go else 0
            if not array or not count:
                raise _RulerSkillsLoading(SKILLS_LOADING)
            if not 0 < count <= 128:
                raise WorkshopUnavailable('君主组件结构未读取')
            component_ids=g.read_mem(array,count*16)
            if component_ids is None or len(component_ids)!=count*16:raise _RulerSkillsLoading(SKILLS_LOADING)
            signature=(native,g.read_ptr(player+rider) if rider is not None else 0,component_ids)
            cached=self.player_cache.get(player)
            if force or not cached or cached[0]!=signature or now-cached[1]>=30:
                rows=tuple(dict.fromkeys((*self._children(player,'ItemOfPower'),*self._children(player,'RulerAbility'))))
                self.player_cache[player]=(signature,now,rows);self.metrics['ability_discoveries']+=1
            else:rows=cached[2]
            for obj in rows:
                native = g.read_ptr(obj + 0x10)
                if not native:continue
                fields=r.fields(obj);owner=fields.get('_player',fields.get('<player>k__BackingField'))
                if owner is None:raise WorkshopUnavailable('技能归属字段未验证')
                # Inactive templates and other players' skills never receive writes.
                if g.read_ptr(obj+owner)!=player:continue
                stored = self.records.get((obj, '_itemCooldown')) or self.records.get((obj, 'cooldown'))
                known = stored and stored['scope'] == scope and stored['native'] == native and stored['klass'] == g.read_ptr(obj)
                if '_itemCooldown' in fields:self._zero_config(obj,'_itemCooldown',scope)
                elif 'cooldown' in fields and 'isCooldownAnimationOver' in fields:self._zero_config(obj,'cooldown',scope)
                else:raise WorkshopUnavailable('发现未适配的技能组件')
                if '_cooldownAddPerTroll' in fields:self._zero_config(obj,'_cooldownAddPerTroll',scope)
                # Finish existing cooldown once; don't modify animations, charges or effects.
                deadline=fields.get('_nextActivationTime',fields.get('nextActivationTime'))
                if not known and deadline is not None:
                    self._check_current_scene(scope)
                    if g.write_float(obj+deadline,0.) is False:raise WorkshopUnavailable('技能计时清理未确认')
                    flag=fields.get('isCooldownAnimationOver')
                    if flag is not None and g.write_byte(obj+flag,1) is False:raise WorkshopUnavailable('技能计时状态未确认')
        self.skill_scope = self._check_current_scene(scope)

    def set_feature(self,key,on):
        if key not in LABELS:raise WorkshopUnavailable('未知进阶功能')
        with self.game._workshop_lock,self.lock:
            if not on:
                if key=='preserve_camps' and 'camp' not in self.patches and getattr(self.game,'h_process',None):
                    if not self.game.is_gameplay_ready():raise WorkshopUnavailable('地图载入后关闭营地保护')
                    self._binding().runtime.refresh_scene();self._prepare_camp(adopt_only=True)
                self._disable(key);return {'enabled':False,'message':LABELS[key]+'已关闭'}
            if not self.game.is_gameplay_ready():raise WorkshopUnavailable('请先进入可操控地图')
            scope = self._world_auth()
            self.errors.pop(key, None)
            if self.enabled[key]:return {'enabled':True,'message':LABELS[key]+'已开启'}
            try:
                if key=='pike_durability':patches=self._prepare_pike()
                elif key in SPECIALIST_KEYS:patches=();self._specialists().set(key,True)
                elif key=='preserve_camps':patches=self._prepare_camp()
                elif key=='catapult_safe':patches=self._prepare_damage();self._refresh_fire()
                else:
                    patches=()
                    try:
                        self._refresh_skills(force=True, expected=scope)
                    except _RulerSkillsLoading:
                        # A confirmed request may wait for components on this island.
                        self._check_current_scene(scope)
                        self.skill_scope = None
                for patch in patches:
                    if not getattr(patch,'enabled',False) or patch.observed() is not True:patch.enable()
                self.enabled[key]=True
            except Exception:
                self._disable(key);raise
            message=LABELS[key]+'已开启'
            if key=='catapult_safe' and not self.fire_prefabs:message+=' · 火桶待投石车就绪'
            if key=='ruler_no_cooldown':
                if self.skill_scope is None:message+=' · 等待技能载入'
                elif not self.records:message+=' · 等待装备技能'
            return {'enabled':True,'message':message}

    def _disable(self,key):
        self.enabled[key]=False;errors=[]
        if key in SPECIALIST_KEYS and self.specialists is not None:
            try:self.specialists.set(key,False)
            except WorkshopUnavailable:
                self.enabled[key]=self.specialists.observe()[key] is not False
                raise
        names={'pike_durability':('pike',),'preserve_camps':('camp',),'catapult_safe':('stone','fire')}.get(key,())
        for name in names:
            if name in self.patches:
                try:self.patches[name].disable()
                except WorkshopUnavailable as error:errors.append(str(error))
        if key=='ruler_no_cooldown':
            self.skill_scope = None
            self.player_cache.clear()
            try:self._restore_skills()
            except WorkshopUnavailable as error:errors.append(str(error))
        if errors:
            self.enabled[key]=(bool(self.records) if key=='ruler_no_cooldown' else any(self.patches[name].observed() is not False for name in names if name in self.patches))
            raise WorkshopUnavailable('；'.join(errors))

    def clear_scene(self):
        # Class-based gates remain safe across scenes; no old scene pointers enter them.
        self.authority_scope=None;self.skill_scope=None;self.player_cache.clear();self.fire_prefabs=None
        if self.bindings:self.bindings.runtime.invalidate_scene()
        self._invalidate_fire=True

    def close(self,exclude=()):
        with self.lock:
            if not any(self.enabled.values()) and not self.records and not any(p.enabled for p in self.patches.values()):return
            exclude=set(exclude)
            errors=[]
            if self.bindings and self.bindings.scope==(self.game.pid,getattr(self.game,'_process_generation',0)):
                for key in LABELS:
                    if key in exclude:continue
                    try:self._disable(key)
                    except WorkshopUnavailable as error:errors.append(str(error))
            else:self.enabled={key:False for key in LABELS};self.records.clear()
            if errors:raise WorkshopUnavailable('；'.join(errors))

    def observe(self):
        with self.lock:return self._observe()

    def _observe(self):
        result=dict(self.enabled)
        if self.specialists is not None:result.update(self.specialists.observe())
        for key,names in {'pike_durability':('pike',),'preserve_camps':('camp',),'catapult_safe':('stone','fire')}.items():
            if result[key]:
                values=[self.patches[name].observed() if name in self.patches else False for name in names]
                result[key]=False if False in values else None if None in values else True
        if result['ruler_no_cooldown']:
            if self.skill_scope is None:
                result['ruler_no_cooldown'] = None
            else:
                for row in self.records.values():
                    if row['scope'] != self.skill_scope or not self._alive(row['obj'], row['native'], row['klass']):
                        continue
                    raw = self.game.read_mem(row['obj'] + row['offset'], 4)
                    if raw is None or raw != b'\0' * 4:
                        result['ruler_no_cooldown'] = None if raw is None else False
                        break
        return result

    def _maintain(self):
        with self.game._workshop_lock, self.lock:
            if not any(self.enabled.values()) or not self.game.is_gameplay_ready():return
            started=time.perf_counter()
            try:
                scope = self._world_auth()
                b = self._binding()
            except WorkshopSceneChanged:
                self.authority_scope = self.skill_scope = None
                return
            except Exception:
                for key,on in tuple(self.enabled.items()):
                    if on:
                        try:self._disable(key)
                        except WorkshopUnavailable:pass
                raise
            if getattr(self,'_invalidate_fire',False):
                fire=self.patches.get('fire')
                if fire:
                    b.write(fire.region+0x1400,qwords(0));b.write(fire.context+0x60,qwords(fire.region+0x1400))
                self._invalidate_fire=False
            for key in LABELS:
                if not self.enabled[key]:continue
                try:
                    if key=='catapult_safe':self._refresh_fire()
                    elif key=='ruler_no_cooldown':self._refresh_skills(expected=scope)
                except _RulerSkillsLoading:
                    self.skill_scope = None
                except WorkshopSceneChanged:
                    self.skill_scope = None
                    return
                except Exception as error:
                    self.errors[key]=str(error)
                    try:self._disable(key)
                    except WorkshopUnavailable as cleanup:LOG.warning('[ADVANCED_RULES_CLEANUP] %s',cleanup)
                    LOG.warning('[ADVANCED_RULES] %s: %s',key,error)
            for key,on in self.observe().items():
                if self.enabled[key] and on is False:
                    self.errors[key]='实际状态已变化，本项已停止'
                    try:self._disable(key)
                    except WorkshopUnavailable as error:LOG.warning('[ADVANCED_RULES_CLEANUP] %s',error)
            self.metrics.update(passes=self.metrics['passes']+1,last_ms=(time.perf_counter()-started)*1000)

    def tick(self):
        if not any(self.enabled.values()) or self.executor is None:return
        now=time.monotonic()
        if now<self.due or (self.future and not self.future.done()):return
        if self.future:
            try:self.future.result()
            except Exception as error:
                if now-self.last_error>5:LOG.warning('[ADVANCED_RULES_MAINTAIN] %s',error);self.last_error=now
        self.due=now+1.;self.future=self.executor.submit(self._maintain)
