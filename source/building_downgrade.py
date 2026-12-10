"""Explicit one-tier native prefab replacement. No idle scans or save decoding."""
from game_compatibility import invoke_game, known_function
import math,struct,time
import ctypes as C
from building_swap_generated import BUILDING_SWAP
from building_demolition import BuildingDemolition,scope,verify_contract,record_demolition
from entity_hud import attached_components
from map_site_catalog import native_site
from advisor_reader import number
from rule_runtime import RuleBindings
from workshop_runtime import WorkshopUnavailable

# UpgradeNow delegates to FakePay, which reaches Pay through the verified type.
CONTRACTS=(
    (0x6F2C60,592,'2d10d3ce5df0cc243ca3702c7edb0b19cc6dee277981e48ce8163871e90cf548'),
    (0x6F3300,16,'a5197592d108aff7b8daccec5b373a2180d01b47d90a640250f02f3c300d04ed'),
    (0x6D77C0,416,'dd5d1a0c31f0a69fb1b38140d3e9d2530da4df23fb496c832f2b4362e2dc4a7d'),
    (0x6F1C70,3664,'750c7c6930685efedf73ff7043f814fefcb7df3016646e4f8fcf50b977a147b7'),
    (0xA5DA40,16,'72ca4f2caf2693b8bb31d6399809eb659bb2c1f32111fd85da5e738e78aaafdc'),
    (0x757E10,240,'5fb010bd3186d2b2ec255b9e1ede22dd7f7e729fb380cfe686f4af7f3d3ce7b1'),
)

class NotSubmitted(WorkshopUnavailable):
    """A checked rejection before any native building mutation."""

def building_api(game):
    try:api=game.core.Core_RunBuildingSwap
    except (AttributeError,OSError):
        raise NotSubmitted('核心组件版本不匹配，请使用同一版本的程序和核心文件') from None
    if not callable(api):raise NotSubmitted('当前核心缺少建筑降级接口')
    return api

def prefab_name(g,component):
    native=g.read_ptr(component+0x10);go=g.read_ptr(native+0x20) if native else 0
    pointer=g.read_ptr(go+0x50) if go else 0;raw=g.read_mem(pointer,192) if pointer else None
    return raw.split(b'\0',1)[0].decode('utf8',errors='replace') if raw else ''

def next_prefab_field(b,payable):
    g=b.game;r=b.runtime;klass=g.read_ptr(payable);table=r.ptr(klass+0x80)
    for i in range(256):
        field=table+i*32
        if not table or r.ptr(field+0x10)!=klass:break
        if r.text(r.ptr(field))=='nextPrefab':
            raw=g.read_mem(field+0x18,4)
            if raw==struct.pack('<i',0x150) and b.type_identity(r.ptr(field+8))=='UnityEngine.GameObject':return field
            break
    raise NotSubmitted('建筑升级模板字段未验证')

class BuildingDowngrade(BuildingDemolition):
    def __init__(self,game):
        super().__init__(game);self.inflight=False;self.inflight_scope=None
        self.command_region=None;self.command_process=None
        self.pending={};self.allocations=0
        from converted_towers import ConvertedTowers
        self.converted_towers=ConvertedTowers(self)
        self._swap_attempted=False;self._swap_status=None;self._swap_stage=None

    def snapshot(self):
        snap=super().snapshot();r,kingdom,scene,token=self._environment()
        if token!=snap['scope']:raise WorkshopUnavailable('地图已变化')
        converted=self.converted_towers.rows(r,scene)
        if scope(self.game)!=token:raise WorkshopUnavailable('地图已变化')
        return dict(snap,rows=tuple(sorted(tuple(snap['rows'])+tuple(converted),key=lambda row:row['x'])))

    def reconcile(self,r,kingdom,scene,token):
        """Read-only, on a user action. Pending results belong to one location."""
        registries=None;g=self.game
        for key,row in tuple(self.pending.items()):
            if row['scope']!=token:self.pending.pop(key);continue
            if registries is None:registries=self._registries(r,kingdom)
            target=row['target'];kind=target['kind']
            old_job=row.get('old_job')
            for obj in registries[kind]:
                identity=native_site(g,obj);x=g.get_transform_x(obj)
                if (identity and identity[1]==scene and x is not None and abs(x-target['x'])<.05 and
                    number(g,r,obj,'level')==target['level']-1 and self._inspect(r,obj,kind,scene)):
                    if old_job:
                        from advisor_reader import workers_for_work
                        from workshop_undo import work_is_registered
                        if work_is_registered(r,kingdom,old_job) or workers_for_work(g,r,kingdom,old_job)!=():
                            continue
                    self.pending.pop(key);record_demolition(g,'downgrade_reconciled',target,effect_verified=True,pending_count=len(self.pending));break
            if key not in self.pending:continue
            context=row.get('context');raw=g.read_mem(context+0x50,16) if context else None
            if raw and len(raw)==16:
                exception,stage=struct.unpack('<Qi4x',raw)
                if stage==-2 and exception==0 and (self._inspect(r,target['obj'],kind,scene,construction_pending=True)
                        if old_job else self._inspect(r,target['obj'],kind,scene))==target:
                    cs=attached_components(g,r,target['obj']);p=cs.get('PayableUpgrade',0)
                    offset=r.fields(p).get('nextPrefab') if p else None
                    current=g.read_ptr(p+offset) if offset else 0
                    if offset and (g.read_ptr(current+16) if current else 0)==row['original_go']:
                        self.pending.pop(key);record_demolition(g,'downgrade_rolled_back',target,effect_verified=False)

    def native_swap(self,b,payable,set_info,upgrade_info,target,lower,original):
        g=self.game;r=b.runtime;process=(g.pid,getattr(g,'_process_generation',0))
        api=building_api(g)
        field=next_prefab_field(b,payable);setter=r.exports().get('il2cpp_field_set_value')
        if setter is None:raise NotSubmitted('此构建缺少建筑模板恢复入口')
        original_object=g.read_ptr(payable+0x150)
        if (g.read_ptr(original_object+16) if original_object else 0)!=original['go']:raise NotSubmitted('建筑升级模板已变化')
        if self.command_process!=process:self.allocations=0
        if self.command_region is None or self.command_process!=process:
            if self.allocations>=8:raise NotSubmitted('降级待确认次数较多，请保存并重启游戏后再试')
            region=b.allocation(known_function(g, g.module_base, CONTRACTS[0][0]))
            b.write(region,BUILDING_SWAP);old=C.c_ulong()
            if not b.kernel.VirtualProtectEx(b.handle,region,len(BUILDING_SWAP),0x20,C.byref(old)):raise WorkshopUnavailable('降级指令无法准备')
            b.kernel.FlushInstructionCache(b.handle,region,len(BUILDING_SWAP))
            self.command_region=region;self.command_process=process
            self.allocations+=1
        context=self.command_region+0x1000;payload=bytearray(128)
        struct.pack_into('<6Q',payload,0,g.module_base+r.exports()['il2cpp_runtime_invoke'],set_info,upgrade_info,payable,g.read_ptr(payable),g.read_ptr(payable+16))
        struct.pack_into('<Q',payload,0x40,context+0x48);struct.pack_into('<i',payload,0x48,lower['id']);struct.pack_into('<i',payload,0x60,original['id'])
        struct.pack_into('<3Q',payload,0x68,field,g.module_base+setter,original_object)
        b.write(context,payload)
        r.check_scene()
        api.argtypes=[C.c_uint64,C.c_uint64,C.POINTER(C.c_uint64)];api.restype=C.c_int
        result=C.c_uint64();self._swap_attempted=True
        status=api(self.command_region,context,C.byref(result));self._swap_status=status
        stage=g.read_int(context+0x58);self._swap_stage=stage
        if status in (-2,-3) or (status==1 and stage==-1):
            raise NotSubmitted('建筑或接口状态已变化，本次降级未执行')
        if status!=1:raise WorkshopUnavailable('降级指令未确认完成（状态 %s）；请勿重复操作'%status)
        if result.value!=1 or stage!=3:raise WorkshopUnavailable('建筑降级未确认完成（阶段 %s）'%stage)

    def catalog(self,r):
        g=self.game;m=g.get_managers_inst();off=r.fields(m).get('prefabs')
        manager=g.read_ptr(m+off) if off else 0
        if r.class_name(manager)!='PrefabManager':raise WorkshopUnavailable('建筑模板表尚未就绪')
        off=r.fields(manager).get('idPrefabPairs');d=g.read_ptr(manager+off) if off else 0
        if r.class_name(d)!='Dictionary`2':raise WorkshopUnavailable('建筑模板表未适配')
        shape=r.fields(d)
        if any(shape.get(k)!=v for k,v in {'_entries':24,'_count':32}.items()):raise WorkshopUnavailable('建筑模板表结构未适配')
        count=g.read_int(d+32);entries=g.read_ptr(d+24)
        if not entries or not 0<count<=8192:raise WorkshopUnavailable('建筑模板表正在变化')
        raw=g.read_mem(entries+32,count*24)
        if raw is None or len(raw)!=count*24:raise WorkshopUnavailable('建筑模板表未读取')
        rows=[]
        for hash_,_,ident,obj in struct.iter_unpack('<iii4xQ',raw):
            if hash_<0 or not obj:continue
            if r.class_name(obj)!='PrefabID':raise WorkshopUnavailable('建筑模板条目类型不匹配')
            name=prefab_name(g,obj)
            if name.startswith(('Wall','Tower')):
                rows.append(dict(id=ident,obj=obj,native=g.read_ptr(obj+16),go=g.read_ptr(g.read_ptr(obj+16)+32),name=name))
        if count!=g.read_int(d+32) or entries!=g.read_ptr(d+24):raise WorkshopUnavailable('建筑模板表已变化')
        return rows

    def lower(self,r,target,catalog):
        """A verified ordinary prefab and its forward edge back to this tier."""
        g=self.game;name=target['kind']+str(target['level']-1)
        matches=[row for row in catalog if row['name']==name]
        if len(matches)!=1:raise WorkshopUnavailable('未找到唯一的上一级建筑模板')
        row=matches[0];components=attached_components(g,r,row['obj'])
        if not {'Persistent','PayableUpgrade'}<=components.keys():raise WorkshopUnavailable('降级模板缺少重建入口')
        if target['level']>1:
            obj=components.get(target['kind'])
            if not obj or number(g,r,obj,'level')!=target['level']-1:raise WorkshopUnavailable('建筑模板等级不匹配')
        payable=components['PayableUpgrade'];off=r.fields(payable).get('nextPrefab');next_=g.read_ptr(payable+off) if off else 0
        next_native=g.read_ptr(next_+16) if next_ else 0
        next_rows=[p for p in catalog if p['go']==next_native and p['name']==target['kind']+str(target['level'])]
        if len(next_rows)!=1:raise WorkshopUnavailable('建筑模板的升级关系未验证')
        return dict(row)

    def nearest(self,max_distance=6.):
        snap=self.snapshot();r,kingdom,_,token=self._environment();g=self.game
        player=g.read_ptr(kingdom+0x80);x=g.get_transform_x(player)
        if not isinstance(x,(int,float)) or not math.isfinite(x):raise WorkshopUnavailable('君主位置尚未就绪')
        rows=[row for row in snap['rows'] if abs(row['x']-x)<=max_distance]
        if not rows:raise WorkshopUnavailable('请靠近城墙或箭塔')
        rows.sort(key=lambda row:abs(row['x']-x))
        if len(rows)>1 and abs(abs(rows[0]['x']-x)-abs(rows[1]['x']-x))<.15:raise WorkshopUnavailable('两座建筑距离相近，请靠近要降级的那座')
        return rows[0],token

    def refund_quote(self, target, token):
        g=self.game;r,kingdom,scene,current=self._environment()
        if current!=token:raise WorkshopUnavailable('地图已变化')
        if g.core.Core_GetCheat(25) or g.core.Core_GetCheat(26):
            raise WorkshopUnavailable('退款需使用普通钱袋')
        catalog=self.catalog(r)
        lower=self.converted_towers.lower(r,target,catalog) if target.get('converted') else self.lower(r,target,catalog)
        pay=attached_components(g,r,lower['obj']).get('PayableUpgrade')
        price=number(g,r,pay,'price') if pay else None
        currency=number(g,r,pay,'_currency') if pay else None
        if type(price) is not int or not 0<=price<=256 or currency!=0:
            raise WorkshopUnavailable('该建筑的金币退款金额未确认')
        # Choose the same locally owned player as the one-shot resource route.
        player=next((g.read_ptr(kingdom+off) for off in (0x80,0x88)
            if g.read_ptr(kingdom+off) and g.read_byte(g.read_ptr(kingdom+off)+0x220)),0)
        wallet=g.read_ptr(player+0xF0) if player else 0
        values=[g.wallet_currency(wallet,i) for i in range(8)] if wallet else []
        if len(values)!=8 or any(type(value) is not int or value<0 for value in values):
            raise WorkshopUnavailable('退款钱袋尚未就绪')
        if sum(values)+price>g.read_int(wallet+0x54) or values[0]+values[1]+price>35:
            raise WorkshopUnavailable('钱袋需要留出退款空间')
        return price,player,wallet

    def downgrade(self,target,token,refund=False):
        quote=self.refund_quote(target,token) if refund else None
        result=self._downgrade(target,token)
        if not quote or not quote[0]:return result
        price,player,wallet=quote
        if not result[0]:return result
        try:
            if scope(self.game)!=token or self.game.read_ptr(player+0xF0)!=wallet:
                raise WorkshopUnavailable('地图或钱袋已变化')
            from resource_grants import grant_resource
            receipt=grant_resource(self.game,self.game._get_workshop_runtime(),0,price,_building_refund=True)
            record_demolition(self.game,'downgrade_refunded',target,effect_verified=True)
            return True,result[1]+f' · 返还 {price} 金币'
        except Exception as error:
            # The building has already changed; never resubmit either action.
            record_demolition(self.game,'downgrade_refund_unconfirmed',target,error=error,effect_verified=None)
            return True,result[1]+' · 退款待确认'

    def _downgrade(self,target,token,*,construction_pending=False):
        g=self.game
        if target.get('converted'):return self.converted_towers.downgrade(target,token)
        if self.inflight_scope!=scope(g):self.inflight=False
        if self.inflight:raise WorkshopUnavailable('正在处理建筑降级，请稍候')
        if scope(g)!=token:raise WorkshopUnavailable('地图已变化，降级已取消')
        try:building_api(g)
        except NotSubmitted as error:
            record_demolition(g,'downgrade_not_submitted',target,submitted=False,error=error,error_type=type(error).__name__)
            raise
        r,kingdom,scene,current=self._environment()
        self.reconcile(r,kingdom,scene,token)
        if any(row['scope']==token and row['target']['kind']==target['kind'] and abs(row['target']['x']-target['x'])<.05 for row in self.pending.values()):
            raise WorkshopUnavailable('这座建筑的降级尚待确认，其他建筑可继续操作')
        def current_target():
            return self._inspect(r,target['obj'],target['kind'],scene,construction_pending=True) if construction_pending else self._inspect(r,target['obj'],target['kind'],scene)
        if current!=token or current_target()!=target:raise WorkshopUnavailable('建筑已变化，降级已取消')
        registry=self._registries(r,kingdom)
        if not construction_pending and target['obj'] not in registry[target['kind']]:raise WorkshopUnavailable('建筑已失效')
        verify_contract(g,CONTRACTS)
        from basic_actions import WORLD_AUTH_RVA
        from game_native_contracts import world_authority_matches
        if not world_authority_matches(g) or not invoke_game(r, WORLD_AUTH_RVA):raise WorkshopUnavailable('建筑降级需要单人世界权限')
        catalog=self.catalog(r);lower=self.lower(r,target,catalog)
        cs=attached_components(g,r,target['obj']);payable=cs['PayableUpgrade'];b=RuleBindings(g)
        if construction_pending:
            from advisor_reader import workers_for_work
            from workshop_undo import work_is_registered
            old_job=cs['WorkableBuilding']
            if not work_is_registered(r,kingdom,old_job) or workers_for_work(g,r,kingdom,old_job) is None:
                raise NotSubmitted('工地的原版任务或工匠分配尚未确认。')

        def work_released():
            return (not construction_pending or not work_is_registered(r,kingdom,old_job) and
                    workers_for_work(g,r,kingdom,old_job)==())

        set_info=b.method_info(g.read_ptr(payable),'SetNextPrefab',1,parameters=(('code',8),),owner=('','PayableUpgrade'),returns=('code',1))
        upgrade_info=b.method_info(g.read_ptr(payable),'UpgradeNow',0,parameters=(),owner=('','PayableUpgrade'),returns=('code',1))
        if r.ptr(set_info)!=known_function(g, g.module_base, CONTRACTS[0][0]) or r.ptr(upgrade_info)!=known_function(g, g.module_base, CONTRACTS[1][0]):raise WorkshopUnavailable('建筑降级接口未验证')
        original_next=g.read_ptr(payable+r.fields(payable)['nextPrefab'])
        original=[p for p in catalog if p['go']==g.read_ptr(original_next+16)] if original_next else [dict(id=0,go=0)]
        if len(original)!=1:raise WorkshopUnavailable('建筑的原升级模板未确认')
        target_type=b.managed_type(target['kind'])
        if scope(g)!=token or current_target()!=target or self.lower(r,target,self.catalog(r))!=lower:raise WorkshopUnavailable('建筑状态已变化，降级已取消')
        self.inflight=True;self.inflight_scope=token;record_demolition(g,'downgrade_dispatch',target)
        self._swap_attempted=False;self._swap_status=None;self._swap_stage=None
        marks=getattr(g,'_manual_demolitions',{})
        marks[target['obj']]=dict(scope=token[:3],native=target['native'],klass=target['klass'],damage=target['damage'],until=time.monotonic()+10)
        g._manual_demolitions=marks
        try:
            # Native setter preserves GC/network handling. Never write a managed reference.
            self.native_swap(b,payable,set_info,upgrade_info,target,lower,original[0])
            completed=set()
            # Completion and verification are bounded explicit-action work only.
            for _ in range(20):
                r.check_scene();rows=self._registries(r,kingdom)[target['kind']]
                # An unbuilt replacement is not yet registered as a defense.
                # Discover only during this explicit action, never in HUD ticks.
                discovered=r.array(invoke_game(r, 0x2E1DC30,target_type))
                candidates=[]
                for obj in set(rows)|set(discovered):
                    ident=native_site(g,obj,False);x=g.get_transform_x(obj)
                    if ident and ident[1]==scene and x is not None and abs(x-target['x'])<.05 and number(g,r,obj,'level')==target['level']-1:candidates.append(obj)
                if len(candidates)==1:
                    new=candidates[0];cc=attached_components(g,r,new).get('ConstructionBuildingComponent')
                    if cc and cc not in completed:
                        r.managed_rva(cc,0xA5DA40)
                        completed.add(cc)
                    if new not in self._registries(r,kingdom)[target['kind']] or not native_site(g,new) or not work_released():
                        time.sleep(.05);continue
                    self.inflight=False;record_demolition(g,'downgrade_confirmed',target,native_returned=True,effect_verified=True)
                    return True,f"{target['name']} → Lv.{target['level']-1}"
                if target['level']==1 and target['obj'] not in rows:
                    # Wall0 has no Wall component. Verify the active payable foundation.
                    from advisor_reader import job_collection
                    pm=g.read_ptr(g.get_managers_inst()+0x90)
                    values=job_collection(g,r,g.read_ptr(pm+0x20),4096) or ()
                    for obj in values:
                        identity=native_site(g,obj);x=g.get_transform_x(obj)
                        if (identity and identity[1]==scene and x is not None and abs(x-target['x'])<.05 and
                                identity[2].split('(')[0].split('_')[0]=='Wall0' and work_released()):
                            self.inflight=False;return True,f"{target['name']} → Lv.0"
                time.sleep(.05)
            raise WorkshopUnavailable('降级已提交，结果尚未确认；请核对游戏，勿重复操作')
        except Exception as error:
            submitted=self._swap_attempted and not isinstance(error,NotSubmitted)
            if submitted:
                key=(target['obj'],target['native'],target['level'])
                self.pending[key]=dict(scope=token,target=dict(target),original_go=original[0]['go'],
                    context=self.command_region+0x1000 if self.command_region else None,
                    old_job=old_job if construction_pending else None)
                # A timed-out callback may still refer to this page. Never reuse
                # its context for a different target, even though the UI unlocks.
                self.command_region=None
            else:
                mark=marks.get(target['obj'])
                if mark and mark['native']==target['native']:marks.pop(target['obj'],None)
            record_demolition(g,'downgrade_unconfirmed' if submitted else 'downgrade_not_submitted',target,
                effect_verified=None,error=error,error_type=type(error).__name__,submitted=submitted,
                native_status=self._swap_status,native_stage=self._swap_stage,pending_count=len(self.pending))
            raise
        finally:self.inflight=False
