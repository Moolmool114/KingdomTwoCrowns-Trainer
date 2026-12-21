"""N05/06/08/09: bounded optional reads, off the render/sampling paths.

Verified method bodies pin the upgrade and skill formulas. The 2.5.1
skill reader uses the same Unity clock directly from its backing data.
No price, resource, capacity, damage, progress or cooldown fields are written.
"""
import ctypes as C
import struct
import time

from game_compatibility import (HUD_ONLY_ACTION, binding, hud_function, matches_contract, matches_hud_contract,
                                read_hud_method, verify_hud_read)
from advisor_model import construction_state, finite
from entity_hud import attached_components
from kingdom_info import collection
from map_site_catalog import native_site, resolve_site
from shop_catalog import prefab_name
from workshop_runtime import WorkshopUnavailable
from hud_pause import MenuVisibility

LOCK_CONTRACTS = {
    0x507A80: (16, '605a2712323fb453553bc77c415f0e81ecc59f2ab2f2a409c5683e58b4d93767'),
    0x5B8870: (256, '541193f15bbccfe2ca304490f9d893d666a6520010f14b689f51f0ffcb58d2ce'),
    0x6E0510: (208, '0fb4959a4355622e9e8edfd5ce4d01dfdb22dc1192e4214fcedf9b59b0123fd9'),
    0x6F14E0: (800, '4151c94922c26c7ec50487cfecb756271ce38b12947fee56386106e70bf61990'),
    0x717200: (64, 'e0c978c7443969a30b77088ab80d3091c974428b0dd81e77bd48312795525243'),
    0x8DE270: (240, '5eac6e2db1d7efb3e4c2122d3a031ab30a25cbf4622ff79b65e43d10e6d9063f'),
    0x961530: (736, '870341ecf072686dc0b0aa89d55aeb081766a5763115866ec0ca875df897a0b1'),
}
_TRIVIAL_LOCK_251 = (52, '54619f602ad7ef3dd2b02a3471a44b56791b0c2948f72ddb4955a9166cae4532')
LOCK_CONTRACTS_251 = {
    **{rva: _TRIVIAL_LOCK_251 for rva in (
        0x19CE700, 0x1AA5BA0, 0x1B5F0A0, 0x1B48680, 0x1B4BBB0, 0x1B4F500, 0x1B7CA50,
        0x1D65CE0, 0x1D777C0, 0x1D6D4C0, 0x1D886E0, 0x1D8A040, 0x1E902E0, 0x1E9BF20,
        0x1E8C810, 0x1E8EEB0, 0x1E81A90, 0x1EB0E20, 0x1EB5B70, 0x1EC9020, 0x1EE72C0,
        0x1F28590, 0x1F7D150, 0x1F832D0, 0x1F9A100, 0x1FE7910, 0x2068A00, 0x22EE100,
    )},
    0x1B2B700: (549, 'd4b3d06a8f915edf88d8794dc97cd84b5cb74b57931ce9f4584e309ea2ba54b1'),
    0x1D87340: (153, 'd4e81b0278917c79c8ae514b84a873c9a45d1b91d96fe6a04f1793c43bf62683'),
    0x1DA4E20: (1829, 'da70518e2cc4b1e259d99bcdde0f0aae05af9a2a3f0db4e347b84a0e5a19ee6f'),
    0x1DF17D0: (266, '47e0fab3f8423e53c70bcc66118e1534264280ed8749b192a6a119b487cc7df2'),
    0x1E87670: (197, '2d510564586ef71ac3de3fc66098673ca590852c8d12048059d5dc83e3fd98fd'),
    0x217EE80: (615, '0c482a55f632d42e120b9f2723ba44be705fe84a1a42e76b55f23b0a8ab708d1'),
    0x22A5830: (1711, '6ab9db4594f3c723873be56d1c9adb00771e91aa7b12b44aa9e2469c05eb7e44'),
}
READY_CONTRACT = (0x82EB20,80,'7c02dde383af8eb527f5be2b15d4b2c27464ea18ffd6fad09faf14533e3c3f76')
BUILD_READS = {
    0xA5EDC0: 'construction_more_work',
    0x8C0940: 'worker_assign_job',
    0x8C4BD0: 'worker_current_work',
    0x4DC200: 'payable_price',
    0x500B70: 'payable_currency',
}
ERRORS=(RuntimeError,ValueError,KeyError,TypeError,AttributeError,struct.error,OSError)

def number(game,runtime,obj,name,fmt='<i'):
    offset=runtime.fields(obj).get(name) if obj else None
    if not isinstance(offset,int) or not 0x10<=offset<0x3000:return None
    size=struct.calcsize(fmt);raw=game.read_mem(obj+offset,size)
    return struct.unpack(fmt,raw)[0] if raw and len(raw)==size else None

def pointer(game,runtime,obj,name):return number(game,runtime,obj,name,'<Q') or 0

def job_collection(game,runtime,obj,limit=2048):
    """Read the work roster with its declared version, not a fixed free-list slot.

    Keep the existing shared collection reader unchanged. A changing/unreadable
    roster is unknown, rather than an empty list of completed construction.
    """
    if not obj:return ()
    if runtime.class_name(obj)!='HashSet`1':return collection(game,runtime,obj,limit)
    before=number(game,runtime,obj,'_version')
    if not isinstance(before,int):return None
    values=collection(game,runtime,obj,limit)
    return values if values is not None and number(game,runtime,obj,'_version')==before else None

def workers_for_work(game, runtime, kingdom, work):
    """Confirm the current and queued work references during an explicit action."""
    roster = pointer(game, runtime, kingdom, '_workers')
    workers = job_collection(game, runtime, roster) if roster else None
    if workers is None:
        return None
    assigned = []
    for worker in workers:
        native = game.read_ptr(worker + 0x10)
        fields = runtime.fields(worker)
        if not native or (fields.get('_currentWork'), fields.get('_queuedWork')) != (0xC0, 0xC8):
            return None
        raw = game.read_mem(worker + 0xC0, 16)
        if not raw or len(raw) != 16 or game.read_ptr(worker + 0x10) != native:
            return None
        if work in struct.unpack('<QQ', raw):
            assigned.append(worker)
    if job_collection(game, runtime, roster) != workers:
        return None
    return tuple(assigned)

def verified_method(game,runtime,obj,name,count,contracts):
    info=runtime.method_info(obj,name,count);rva=runtime.ptr(info)-runtime.base
    layout = binding(game)
    if layout.hud.attach_layout is not None:
        if contracts is LOCK_CONTRACTS and layout.native_layout == 3:
            reference = layout.layout_reference(rva)
            contract = LOCK_CONTRACTS_251.get(reference)
            if not contract or layout.layout_rva(reference) != rva:
                raise WorkshopUnavailable('详情查询接口未适配')
            size, expected = contract
            body = runtime.read(runtime.base + rva, size)
            if len(body) != size or not matches_contract(game, body, expected):
                raise WorkshopUnavailable('详情查询入口已改变')
            return info
        # The same managed getter can be recompiled without preserving its
        # relative address. Pin the resolved getter to this build's proof.
        for original in contracts:
            key=BUILD_READS.get(original)
            current=read_hud_method(game,key) if key else None
            if current and current[0]==runtime.base+rva:
                return info
        raise WorkshopUnavailable('详情查询入口已改变')
    contract=contracts.get(binding(game).hud.original_rva(rva))
    if not contract:raise WorkshopUnavailable('详情查询接口未适配')
    size,expected=contract;body=runtime.read(runtime.base+rva,size)
    if len(body)!=size or not matches_hud_contract(game,body,expected):
        raise WorkshopUnavailable('详情查询入口已改变')
    return info

def validate_lock_types(runtime,info):
    if runtime.core.Core_ReadByte(runtime.ptr(info+0x28)+0xA)!=2:
        raise WorkshopUnavailable('锁定查询返回类型未验证')
    parameters=runtime.ptr(info+0x30)
    first=runtime.ptr(parameters);second=runtime.ptr(parameters+8)
    if (runtime.core.Core_ReadByte(first+0xA)!=0x12 or
        runtime.core.Core_ReadByte(second+0xA) not in (0x11,0x08) or
        not runtime.core.Core_ReadInt(second+8)&0x20000000):
        raise WorkshopUnavailable('锁定查询参数未验证')
    types=getattr(runtime,'_advisor_parameter_types',None)
    if types is None:types=runtime._advisor_parameter_types={}
    for kind,expected in ((first,'Player'),(second,'LockReason')):
        if kind not in types:
            klass=runtime.api('il2cpp_class_from_type',kind)
            types[kind]=runtime.text(runtime.ptr(klass+0x10)) if klass else ''
        if types[kind]!=expected:raise WorkshopUnavailable('锁定查询参数未验证')

def _lock_reason(game, reason):
    # Keep the HUD's established index 21 for "unlocked" across builds.
    if binding(game).id in ('ktc-game254','ktc-game255'):
        if reason == 21:
            return 22  # RaIslandQuestNotCompleted
        if reason == 22:
            return 21  # NotLocked
    if 0 <= reason <= 21:
        return reason
    raise WorkshopUnavailable('锁定原因未识别')


def locked_query(game,runtime,obj,player):
    """Read bool plus out-enum. Timeout storage stays alive; no retry in process."""
    if not binding(game).classic_writes:
        raise WorkshopUnavailable(HUD_ONLY_ACTION)
    process=(game.pid,getattr(game,'_process_generation',0))
    if getattr(game,'_advisor_query_timeout',None)==process:
        raise WorkshopUnavailable('详情查询等待游戏重启')
    info=verified_method(game,runtime,obj,'IsLocked',2,LOCK_CONTRACTS)
    validate_lock_types(runtime,info);runtime.check_scene()
    if not native_site(game,obj) or not native_site(game,player):raise WorkshopUnavailable('交互目标已失效')
    kernel=C.windll.kernel32
    kernel.VirtualAllocEx.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t,C.c_ulong,C.c_ulong]
    kernel.VirtualAllocEx.restype=C.c_void_p
    kernel.VirtualFreeEx.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t,C.c_ulong]
    handle=runtime.core.Core_GetProcessHandle();buf=kernel.VirtualAllocEx(handle,None,128,0x3000,4)
    if not buf:raise WorkshopUnavailable('无法准备详情查询')
    submitted=False;finished=False
    try:
        data=bytearray(128);struct.pack_into('<QQi',data,0,player,buf+64,-1)
        struct.pack_into('<i',data,64,-1)
        if not runtime.core.Core_WriteProcessMem(buf,C.create_string_buffer(bytes(data)),128):
            raise WorkshopUnavailable('无法准备详情参数')
        result=C.c_uint64();submitted=True
        state=runtime.core.Core_CallMainThreadMethod4(runtime.exports()['il2cpp_runtime_invoke'],info,obj,buf,buf+120,C.byref(result))
        if state!=1:
            game._advisor_query_timeout=process;runtime.record_failure('advisor_lock_query',state)
            raise WorkshopUnavailable('详情查询尚未完成')
        finished=True
        if runtime.ptr(buf+120) or not result.value:raise WorkshopUnavailable('详情查询未返回结果')
        raw=runtime.read(result.value+0x10,1);out=runtime.read(buf+64,4)
        if raw not in (b'\0',b'\1') or len(out)!=4:raise WorkshopUnavailable('详情查询结果无效')
        reason = _lock_reason(game, struct.unpack('<i', out)[0])
        runtime.check_scene()
        return bool(raw[0]),reason
    finally:
        if finished or not submitted:kernel.VirtualFreeEx(handle,buf,0,0x8000)

def ability_query(game,runtime,obj):
    process=(game.pid,getattr(game,'_process_generation',0))
    if getattr(game,'_advisor_query_timeout',None)==process:return None
    rva,size,sha=READY_CONTRACT
    info=verified_method(game,runtime,obj,'get_IsAbilityReady',0,{rva:(size,sha)})
    try:boxed=runtime.managed_info(obj,info)
    except RuntimeError:
        game._advisor_query_timeout=process
        raise
    raw=runtime.read(boxed+0x10,1) if boxed else None
    return bool(raw[0]) if raw in (b'\0',b'\1') else None

def read_skill_clock(game, runtime):
    address = getattr(runtime, '_skill_clock_pointer', 0)
    if not address:
        if not verify_hud_read(game, 'skill_clock'):
            return None
        method = read_hud_method(game, 'skill_clock_native', indirect=True)
        if not method:
            return None
        entry, code = method
        # Unity's getter loads the TimeManager pointer with RIP-relative mov.
        address = runtime._skill_clock_pointer = entry + 7 + struct.unpack_from('<i', code, 3)[0]
    clock = game.read_ptr(address)
    raw = game.read_mem(clock + 0xF0, 16) if clock else None
    if not raw or len(raw) != 16:
        return None
    ticks, denominator, numerator = struct.unpack('<qII', raw)
    if ticks < 0 or denominator == 0 or numerator == 0:
        return None
    seconds = float(ticks) * (float(numerator) / denominator)
    return struct.unpack('<f', struct.pack('<f', seconds))[0] if seconds < 1e10 else None


def skill_clock(game,runtime):
    """One game-clock query shared by every ability; never eight boxed invokes."""
    if binding(game).hud.attach_layout is not None:
        return read_skill_clock(game, runtime)
    process=(game.pid,getattr(game,'_process_generation',0))
    if getattr(game,'_advisor_query_timeout',None)==process:return None
    address = hud_function(game, runtime.base, 0x2E37C70)
    raw=runtime.read(address,48)
    if not matches_hud_contract(game, raw, '52edda7b302f83d4112ef2b2de77ccae6dc0ea90b92e2ff930658db9eb5bf890'):return None
    runtime.check_scene();value=C.c_float()
    result=runtime.core.Core_CallMainThreadGetFloat(address-runtime.base,0,C.byref(value))
    if result!=1:
        game._advisor_query_timeout=process;runtime.record_failure('advisor_clock_query',result);return None
    runtime.check_scene()
    return value.value if finite(value.value) and 0<=value.value<1e10 else None

def skill_readiness(game,runtime,obj,clock):
    use_hud_read = binding(game).hud.attach_layout is not None
    if use_hud_read:
        rules = binding(game).hud.reads
        if clock is None or 'skill_ready' not in rules:
            return None
        rva, _, _ = rules['skill_ready']
        if runtime.method(obj, 'get_IsAbilityReady', 0) != rva:
            return None
        if not getattr(runtime, '_skill_ready_verified', False):
            if not all(verify_hud_read(game, key) for key in ('skill_ready', 'skill_stamina')):
                return None
            runtime._skill_ready_verified = True
    else:
        rva,size,sha=READY_CONTRACT
        verified_method(game,runtime,obj,'get_IsAbilityReady',0,{rva:(size,sha)})
    steed=pointer(game,runtime,obj,'_steed')
    stamina=number(game,runtime,steed,'<Stamina>k__BackingField','<f')
    cost=number(game,runtime,obj,'_staminaCost','<f')
    deadline=number(game,runtime,obj,'_nextActivationTime','<f')
    active=number(game,runtime,obj,'_isAbilityActive','<B')
    if not all(finite(v) for v in (stamina,cost,deadline,clock)) or active not in (0,1):return None
    timer_ready = clock >= deadline if use_hud_read else clock > deadline
    return stamina >= cost and timer_ready and active == 0

def prefab_caption(game,runtime,obj):
    if not obj:return None
    kind=runtime.class_name(obj)
    if kind=='GameObject':
        native=game.read_ptr(obj+0x10);address=game.read_ptr(native+0x50) if native else 0
        raw=game.read_mem(address,192) if address else b''
        name=raw.split(b'\0')[0].decode('utf-8',errors='replace') if raw else ''
        row=resolve_site('',name)
    else:
        name=prefab_name(game,obj);row=resolve_site(kind,name)
    return row[0] if row else name.replace('(Clone)','') or kind or None

def managed_string(game,obj):
    count=game.read_int(obj+0x10) if obj else -1
    raw=game.read_mem(obj+0x14,count*2) if 0<count<=128 else None
    return raw.decode('utf-16-le',errors='replace') if raw and len(raw)==count*2 else ''

def building_component(runtime,components,field):
    for name in ('WorkableBuilding','Wall','Tower','Castle','Farmhouse','Lighthouse','Wharf','Boat','Baker','Ballista','FireTower'):
        obj=components.get(name)
        if obj and field in runtime.fields(obj):return obj
    return 0

def payable_component(runtime,obj,components):
    for candidate in dict.fromkeys((obj,*components.values())):
        fields=runtime.fields(candidate)
        if 'price' in fields and '_currency' in fields:return candidate
    return 0


def farm_component(runtime,obj,components):
    # Includes biome-specific subclasses; the selected Payable and building
    # are often different components on the same validated GameObject.
    for value in dict.fromkeys((obj,*components.values())):
        fields=runtime.fields(value)
        if 'isStable' in fields and 'maxFarmlands' in fields and 'stabledSteeds' in fields:return value
    return 0


def farm_snapshot(game,runtime,farm):
    stable=number(game,runtime,farm,'isStable','<B')
    if stable not in (0,1):return None
    fields=runtime.fields(farm);key='stabledSteeds' if stable else '<farmlands>k__BackingField'
    capacity=number(game,runtime,farm,'maxNumSteeds' if stable else 'maxFarmlands')
    # A missing field/null registry is unknown, not a fabricated empty stable.
    obj=pointer(game,runtime,farm,key) if key in fields else 0
    values=job_collection(game,runtime,obj,512) if obj else None
    count=len(values) if values is not None else None
    if capacity is not None and not 0<=capacity<=512:capacity=None
    return dict(stable=bool(stable),count=count,capacity=capacity,capacity_kind='current' if stable else 'base')


def facility_stock_snapshot(game,runtime,target,scene,now):
    """Thin farm/stable read; no price getter, selection query or game method.

    Reuse the existing island roster. A Payable and its biome-specific Farmhouse
    can be different components, so validate both actual native identities.
    """
    obj,name,x,native=target
    identity=native_site(game,obj)
    if not identity or identity[1]!=scene or game.read_ptr(obj+0x10)!=native:return None
    # A level-zero site has capacity fields on its prefab but is not a farm.
    from map_site_catalog import resolve_site
    site=resolve_site(runtime.class_name(obj),identity[2])
    if site and site[0]=='农舍建设点':return None
    direct=farm_component(runtime,obj,{})
    farm=direct or farm_component(runtime,obj,attached_components(game,runtime,obj))
    if not farm:return None
    farm_identity=identity if farm==obj else native_site(game,farm)
    if not farm_identity or farm_identity[0]!=identity[0] or farm_identity[1]!=scene:return None
    stock=farm_snapshot(game,runtime,farm)
    if stock is None:return None
    if native_site(game,obj)!=identity or (farm!=obj and native_site(game,farm)!=farm_identity):return None
    return dict(uid=obj,name=name,x=x,native=native,identity=identity,observed=now,**stock)


class FacilityStocks:
    """Optional one-Hz bounded batches; publish complete rosters atomically.

    No thread or timer is created. Disabled calls do no game or runtime reads.
    Current island targets are already available from the minimap sampler.
    """
    INTERVAL=1.
    BATCH=12
    BUDGET=.002

    def __init__(self):
        self.scope=None;self.signature=None;self.latest=();self.pending=None;self.due=0.
        self.metrics={'passes':0,'objects':0,'max_batch':0,'last_ms':0.}

    def clear(self):
        self.scope=None;self.signature=None;self.latest=();self.pending=None;self.due=0.

    def read(self,game,runtime,targets,scope,scene,now,enabled=False,paused=False):
        if not enabled:
            self.clear();return ()
        if scope!=self.scope:
            self.clear();self.scope=scope
        from map_site_catalog import canonical_icon
        # Filtering immutable labels costs no process reads. The component
        # fields, active GameObject and scene still determine the actual type.
        candidates=tuple(sorted(set(tuple(t[:4]) for t in targets[:2048]
            if len(t)>=4 and canonical_icon(str(t[1]))=='农庄' and finite(t[2])
            and isinstance(t[0],int) and t[0]>0 and isinstance(t[3],int) and t[3]>0),
            key=lambda t:(t[0],t[3],t[1],t[2])))
        if candidates!=self.signature:
            self.signature=candidates;self.latest=();self.pending=None;self.due=0.
        if not candidates:
            self.latest=();self.pending=None;return ()
        if paused or now<self.due:return self.latest
        started=time.perf_counter();processed=0;self.due=now+self.INTERVAL
        if self.pending is None:self.pending=dict(cursor=0,rows=[],started=now)
        pending=self.pending
        while pending['cursor']<len(candidates) and processed<self.BATCH and (
                not processed or time.perf_counter()-started<self.BUDGET):
            target=candidates[pending['cursor']];pending['cursor']+=1;processed+=1
            try:
                row=facility_stock_snapshot(game,runtime,target,scene,now)
                if row is not None:pending['rows'].append(row)
            except ERRORS:pass
        if pending['cursor']>=len(candidates):
            # A slowly changing scene cannot publish arbitrarily old counts.
            freshness=max(5.,min(60.,len(candidates)+2.))
            self.latest=tuple(pending['rows']) if now-pending['started']<=freshness else ()
            self.pending=None
        self.metrics.update(passes=self.metrics['passes']+1,objects=self.metrics['objects']+processed,
            max_batch=max(processed,self.metrics['max_batch']),last_ms=(time.perf_counter()-started)*1000)
        return self.latest


def frontline_enemy_snapshot(game,status,enabled,map_enemies_visible=True,now=None):
    """Reuse the map's positions, or the same enemy cache when that layer is off.

    This is the alert's own explicitly enabled 2 Hz read; it never starts the
    map/terrain/personnel backend when the minimap is powered off.
    """
    if not enabled:
        game._advisor_front_enemies=None
        return ()
    nav=status.get('navigation') or {}
    if map_enemies_visible and nav.get('bounds'):
        return tuple(nav.get('enemies',()))
    now=time.monotonic() if now is None else now
    scope=(game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0),game.scene_identity())
    old=getattr(game,'_advisor_front_enemies',None)
    if old and old[0]==scope and now-old[1]<.5:return old[2]
    from entity_hud import map_enemy_positions
    managers=game.get_managers_inst();kingdom=game.read_ptr(managers+0x58)
    values=map_enemy_positions(game,managers,kingdom,(-100000.,100000.))
    if game.scene_identity()!=scope[3]:return ()
    game._advisor_front_enemies=(scope,now,values)
    return values

class ConstructionAssignments:
    """Optional, atomic worker-to-job snapshot; no distance-based inference.

    AssignJob writes _queuedWork; SetCurrentWork writes _currentWork. Only the
    verified contracts below are interpreted. A partial/unreadable roster is
    unknown, never zero workers. The reader runs on the existing advisor worker.
    """
    BATCH=64
    BUDGET=.001
    CONTRACTS={
        'AssignJob':(0x8C0940,384,'4eb8cce1820d16b57fc1a852cfbebbd33367a616d57a7ab5edac706f2043629e'),
        'SetCurrentWork':(0x8C4BD0,288,'496dbe578c7df56bf604edbfbfe03ed053994bd3d2df9c32572e134f7829d8a1')}

    def __init__(self):
        self.scope=None;self.latest={};self.latest_identities={};self.observed=0.;self.pending=None
        self.contracts={};self.due=0.;self.metrics={'scanned':0,'max_batch':0,'last_ms':0.}

    def clear(self):
        self.latest={};self.latest_identities={};self.observed=0.;self.pending=None;self.due=0.

    def _shape(self,game,runtime,obj):
        klass=game.read_ptr(obj)
        if not klass:return None
        if klass in self.contracts:return self.contracts[klass]
        shape=None
        try:
            fields=runtime.fields(obj)
            if (fields.get('_currentWork'),fields.get('_queuedWork'))!=(0xC0,0xC8):
                raise WorkshopUnavailable('施工分配字段未验证')
            for name,(rva,size,sha) in self.CONTRACTS.items():
                verified_method(game,runtime,obj,name,1,{rva:(size,sha)})
            shape=(0xC0,0xC8)
        except ERRORS:pass
        if len(self.contracts)<128:self.contracts[klass]=shape
        return shape

    def read(self,game,runtime,kingdom,scope,jobs,now,scene):
        if scope!=self.scope:
            self.clear();self.contracts={};self.scope=scope
        if not jobs:
            self.clear();return {}
        identities={row['target'][0]:row['target'][3] for row in jobs if row.get('construction')}
        if not identities:
            self.clear();return {}
        started=time.perf_counter();processed=0
        if self.pending is None and now>=self.due:
            fields=runtime.fields(kingdom)
            registry=pointer(game,runtime,kingdom,'_workers') if '_workers' in fields else 0
            values=job_collection(game,runtime,registry,2048) if registry else None
            if values is None:
                self.latest={};self.latest_identities={};self.observed=0.;self.due=now+1.
            else:
                self.pending=dict(registry=registry,roster=tuple(dict.fromkeys(values)),cursor=0,started=now,
                    counts={job:[set(),set()] for job in identities},identities=identities,invalid=False)
        pending=self.pending
        if pending is not None:
            # Restart after the target identity changes. Re-used managed pointers
            # must not inherit an earlier building's worker counts.
            if pending['identities']!=identities:
                self.pending=None;self.latest={};self.latest_identities={};self.observed=0.;self.due=now
            else:
                roster=pending['roster']
                while pending['cursor']<len(roster) and processed<self.BATCH and (
                        not processed or time.perf_counter()-started<self.BUDGET):
                    worker=roster[pending['cursor']];pending['cursor']+=1;processed+=1
                    try:
                        native=game.read_ptr(worker+0x10)
                        shape=self._shape(game,runtime,worker) if native else None
                        raw=game.read_mem(worker+shape[0],16) if shape else None
                        if not raw or len(raw)!=16 or game.read_ptr(worker+0x10)!=native:
                            pending['invalid']=True;continue
                        current,queued=struct.unpack('<QQ',raw)
                        if current in identities or queued in identities:
                            identity=native_site(game,worker)
                            if not identity or identity[1]!=scene:
                                pending['invalid']=True;continue
                        if current in identities:pending['counts'][current][0].add(worker)
                        if queued in identities:pending['counts'][queued][1].add(worker)
                    except ERRORS:pending['invalid']=True
                if pending['cursor']>=len(roster):
                    check=job_collection(game,runtime,pending['registry'],2048)
                    if check is not None and tuple(dict.fromkeys(check))==roster and not pending['invalid'] and now-pending['started']<=5:
                        self.latest={job:dict(assigned=len(current|queued),current_workers=len(current),
                            queued_workers=len(queued-current),assignment_observed=now)
                            for job,(current,queued) in pending['counts'].items()}
                        self.latest_identities=dict(identities)
                        self.observed=now
                    else:self.latest={};self.latest_identities={};self.observed=0.
                    self.pending=None;self.due=now+1.
        self.metrics.update(scanned=self.metrics['scanned']+processed,
            max_batch=max(processed,self.metrics['max_batch']),last_ms=(time.perf_counter()-started)*1000)
        # Never reinterpret stale or unknown results as unassigned workers.
        fresh=max(5.,min(60.,len(identities)+5.))
        if now-self.observed>fresh:return {}
        return {job:value for job,value in self.latest.items()
            if job in identities and self.latest_identities.get(job)==identities[job]}

class AdvisorReader:
    BATCH=12
    BUDGET=.002
    def __init__(self):
        self.scope=None;self.rows={};self.cursor=0;self.last={};self.error=''
        self.menu=MenuVisibility();self.paused=False;self.pause_known=False
        self.metrics={'passes':0,'max_batch':0,'last_ms':0.,'calls':0}
        self.assignments=ConstructionAssignments()
        self.stocks=FacilityStocks()
        self.campaign=None
        self.upgrade_eligibility=None

    def facility(self,game,runtime,target,scene,now,workers=None,full=True):
        obj,name,x,native=target;identity=native_site(game,obj,full)
        if not identity or game.read_ptr(obj+0x10)!=native or identity[1]!=scene:return None
        # A registered construction job already is the WorkableBuilding (or a
        # subclass). Re-enumerating every sibling component for a progress-only
        # read wastes most of the small worker budget.
        direct=not full and '_constructionBuilding' in runtime.fields(obj)
        components={} if direct else attached_components(game,runtime,obj)
        row=dict(target=tuple(target),name=name,x=x,observed=now,identity=identity,
                 price=None,currency=None,construction=None,farm=None,upgrades=())
        payable=payable_component(runtime,obj,components) if full else 0
        row['payable']=payable
        # Payable getters currently return these fields, not assumed for overrides.
        try:
            if not full:raise WorkshopUnavailable('construction only')
            verified_method(game,runtime,payable,'get_Price',0,{0x4DC200:(16,'427848b75622ffd28e0a0f67d6ad6ce08bb7cfc650fe5f77416faddc686427ff')})
            row['price']=number(game,runtime,payable,'price')
            verified_method(game,runtime,payable,'get_Currency',0,{0x500B70:(16,'613a169476a9140ebe925ba7baaf304de8980b592316dc21e3f10f9cca3ffa1e')})
            row['currency']=number(game,runtime,payable,'_currency')
        except RuntimeError:pass
        if row['price'] is not None and not 0<=row['price']<=100000:row['price']=None
        next_obj=pointer(game,runtime,payable,'nextPrefab') if full else 0
        row['next']=prefab_caption(game,runtime,next_obj)
        from advisor_model import PURPOSES
        row['next_purpose']=PURPOSES.get(row['next'])
        upgrades=collection(game,runtime,pointer(game,runtime,payable,'passengerUpgrades'),16) if full else ()
        if upgrades:
            variants=[]
            for upgrade in upgrades:
                tag=managed_string(game,pointer(game,runtime,upgrade,'tag'))
                hermit=next((value for name,value in (('Ballista',2),('Knight',4),('Horse',0),('Baker',3),('Horn',1),('Persephone',5),('Fire',6)) if name.casefold() in tag.casefold()),None)
                prefab=pointer(game,runtime,upgrade,'prefab')
                # Actual nested PassengerUpgrade fields; missing names stay unknown.
                if prefab:variants.append((hermit,prefab_caption(game,runtime,prefab)))
            row['upgrades']=tuple(variants)
        workable=obj if direct else building_component(runtime,components,'_constructionBuilding')
        construction=pointer(game,runtime,workable,'_constructionBuilding')
        if construction and runtime.class_name(construction)=='ConstructionBuildingComponent':
            # Game getter converts int _buildPoints to float before comparison.
            # Current progress is float; interpreting both as float loses every build.
            try:
                verified_method(game,runtime,construction,'get_NeedsMoreWork',0,
                    {0xA5EDC0:(16,'b36a723047f4d3dff7e3c9081d6ec79380d5d7b60034b9bfad0c660ab26eda0b')})
                done=number(game,runtime,construction,'_currentBuildPoints','<f')
                total=number(game,runtime,construction,'_buildPoints')
                old=self.rows.get(tuple(target),{}).get('construction')
                row['construction']=construction_state(done,total,old if self.pause_known else None,now,self.paused,workers)
                if row['construction']:
                    row['construction'].update(assigned=None,current_workers=None,queued_workers=None,assignment_observed=None)
            except ERRORS:pass
        farm=farm_component(runtime,obj,components) if full else 0
        if farm:
            row['farm']=farm_snapshot(game,runtime,farm)
        return row if native_site(game,obj,full)==identity else None

    def read(self,game,status,options,request=None,query_lock=False,now=None):
        started=time.perf_counter();now=time.monotonic() if now is None else now
        runtime=game._get_workshop_runtime();runtime.refresh_scene();scope=game.scene_identity()
        was_paused=self.paused;self.paused=self.menu.read(game,True,now);self.pause_known=self.menu.layout is not None
        scope=(game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0),scope)
        if scope!=self.scope:self.scope=scope;self.rows={};self.cursor=0;self.last={}
        if options.get('reset_progress') or (was_paused and not self.paused):self.rows={}
        kingdom=game.read_ptr(game.get_managers_inst()+0x58)
        players=[]
        for index,field in enumerate(('playerOne','playerTwo'),1):
            player=pointer(game,runtime,kingdom,field)
            if player and number(game,runtime,player,'hasLocalAuthority','<B')==1:
                identity=native_site(game,player)
                if identity:players.append((index,player,identity[1]))
        if not players:
            self.stocks.clear()
            return dict(scope=scope,facilities=(),facility_stock=(),skills={},detail=None,error='未找到本机君主')
        nav=status.get('navigation') or {};targets=tuple(nav.get('_targets',()))[:2048]
        workers=(status.get('stats') or {}).get('workers')
        if workers is None and (options.get('staff') or options.get('construction') or options.get('construction_list')):
            registry=pointer(game,runtime,kingdom,'_workers')
            value=number(game,runtime,registry,'_count')
            if isinstance(value,int) and 0<=value<=100000:workers=value
        daytime=number(game,runtime,kingdom,'<isDaytime>k__BackingField','<B')
        detail=None
        if request:
            target,player_index=request
            player=next((p for p in players if p[0]==player_index),None)
            # Explicit target comes from filtered current-island snapshot, not a stale pointer.
            if player and tuple(target) in targets:
                detail=self.facility(game,runtime,target,player[2],now,workers)
                if detail and query_lock and not self.paused:
                    try:
                        detail['locked'],detail['lock_reason']=locked_query(game,runtime,detail['payable'],player[1]);self.metrics['calls']+=1
                    except ERRORS as error:detail['lock_error']=str(error)
        # Resolve proximity only after the HUD panel is opened. No dormant
        # selected-Payable polling, nearest-object scan or facility query.
        if options.get('detail') and not request:
            player=next((p for p in players if p[0]==options.get('player',1)),players[0])
            player_x=game.get_transform_x(player[1])
            candidates=[tuple(t[:4]) for t in targets if len(t)>=4 and finite(t[2]) and finite(player_x) and abs(t[2]-player_x)<=12]
            obj=pointer(game,runtime,player[1],'<selectedPayable>k__BackingField')
            identity=native_site(game,obj) if obj else None;x=game.get_transform_x(obj) if identity else None
            if identity and identity[1]==player[2] and finite(x) and finite(player_x) and abs(x-player_x)<=12:
                target=next((t for t in candidates if t[0]==obj),None)
                if target is None:candidates.append((obj,prefab_caption(game,runtime,obj),x,game.read_ptr(obj+0x10)))
            if candidates:
                target=min(candidates,key=lambda t:(abs(t[2]-player_x),t[0]!=obj,t[0]))
                detail=self.facility(game,runtime,target,player[2],now,workers)
                if detail and query_lock and not self.paused:
                    try:detail['locked'],detail['lock_reason']=locked_query(game,runtime,detail['payable'],player[1]);self.metrics['calls']+=1
                    except ERRORS as error:detail['lock_error']=str(error)
        processed=0
        watch_work = options.get('staff') or options.get('construction') or options.get('construction_list')
        if watch_work and not self.paused:
            # Paid construction unregisters its Payable. The authoritative work
            # tracker retains the actual building, including new foundations.
            tracker=pointer(game,runtime,kingdom,'workTracker')
            jobs=job_collection(game,runtime,pointer(game,runtime,tracker,'_totalJobs'),2048)
            batch_started=time.perf_counter()
            if jobs is not None:
                valid_jobs=set(jobs)
                # Advance only slots actually inspected, including invalid jobs.
                # Slow first jobs must not starve all later buildings. Transform
                # and caption reads are included in the same soft time budget.
                while processed<min(len(jobs),self.BATCH) and (not processed or time.perf_counter()-batch_started<self.BUDGET):
                    obj=jobs[self.cursor%len(jobs)];self.cursor+=1;processed+=1
                    if '_constructionBuilding' not in runtime.fields(obj):
                        self.rows={key:value for key,value in self.rows.items() if key[0]!=obj}
                        continue
                    native=game.read_ptr(obj+0x10)
                    x=game.get_transform_x(obj) if native else None
                    if not finite(x):
                        self.rows={key:value for key,value in self.rows.items() if key[0]!=obj}
                        continue
                    old=next((key for key in self.rows if key[0]==obj and key[3]==native),None)
                    target=(obj,old[1] if old else prefab_caption(game,runtime,obj),x,native)
                    self.rows={key:value for key,value in self.rows.items() if key[0]!=obj or key==target}
                    try:
                        row=self.facility(game,runtime,target,players[0][2],now,workers,full=False)
                        if old and old!=target:self.rows.pop(old,None)
                        if row and row.get('construction') and row['construction']['done']<row['construction']['total']:self.rows[target]=row
                        else:self.rows.pop(target,None)
                    except ERRORS:self.rows.pop(target,None)
                self.cursor=self.cursor%len(jobs) if jobs else 0
                # A still-registered job is not complete merely because a large
                # roster takes more than five seconds to revisit. Removal from
                # the authoritative set still removes its display immediately.
                freshness=max(5.,min(60.,len(jobs)+2.))
                self.rows={key:value for key,value in self.rows.items()
                    if key[0] in valid_jobs and now-value['observed']<=freshness}
            else:
                self.rows={key:value for key,value in self.rows.items() if now-value['observed']<=5}
        elif not watch_work:
            self.rows={key:value for key,value in self.rows.items() if detail and key==tuple(detail['target'])}
        if options.get('construction_list') and not self.paused:
            allocations=self.assignments.read(game,runtime,kingdom,scope,tuple(self.rows.values()),now,players[0][2])
            for row in self.rows.values():
                if row.get('construction'):
                    row['construction'].update(allocations.get(row['target'][0],
                        dict(assigned=None,current_workers=None,queued_workers=None,assignment_observed=None)))
        else:self.assignments.clear()
        skills={}
        if options.get('skills') and not self.paused:
            clock=None;clock_read=False
            for index,player,scene in players:
                steed=pointer(game,runtime,player,'_steed')
                if not native_site(game,steed):continue
                abilities=collection(game,runtime,pointer(game,runtime,steed,'steedAbilities'),16)
                if abilities is None:continue
                values=[]
                for obj in abilities[:4]:
                    if not native_site(game,obj):continue
                    try:
                        if not clock_read:
                            clock=skill_clock(game,runtime);clock_read=True;self.metrics['calls']+=1
                        ready=skill_readiness(game,runtime,obj,clock)
                    except ERRORS:ready=None
                    active=number(game,runtime,obj,'_isAbilityActive','<B')
                    values.append(dict(name=runtime.class_name(obj),ready=ready,active=active==1))
                skills[index]=tuple(values)
        facility_stock=self.stocks.read(game,runtime,targets,scope,players[0][2],now,
            enabled=bool(options.get('facilities')),paused=self.paused)
        runtime.check_scene()
        if detail:
            selected=next((p for p in players if p[0]==options.get('player',1)),players[0])
            detail['player']=selected[0];detail['player_x']=game.get_transform_x(selected[1])
            key=(tuple(detail['target']),options.get('player',1))
            if query_lock and 'lock_reason' in detail:
                self.last[key]=dict(locked=detail['locked'],lock_reason=detail['lock_reason'],lock_observed=now)
                if len(self.last)>16:self.last.pop(next(iter(self.last)))
            elif key in self.last and now-self.last[key]['lock_observed']<=15:
                detail.update(self.last[key])
            # Keep progress history for a selected facility even without N03.
            self.rows[tuple(detail['target'])]=detail
        campaign={}
        if not options.get('battle') and self.campaign is not None:self.campaign.close()
        if any(options.get(k) for k in ('garrison','blessings','history','battle','wall_cards')):
            from campaign_reader import CampaignReader
            if self.campaign is None:self.campaign=CampaignReader()
            try:
                detail,campaign=self.campaign.read(game,runtime,status,options,detail,self.paused,scope)
            except ERRORS as error:campaign={'campaign_error':str(error)}
        upgrades=()
        if options.get('upgrades') and not self.paused:
            from upgrade_hud import UpgradeEligibility
            if self.upgrade_eligibility is None:self.upgrade_eligibility=UpgradeEligibility()
            before_queries=self.upgrade_eligibility.calls
            upgrades=self.upgrade_eligibility.read(game,runtime,status,players,now)
            self.metrics['calls']+=self.upgrade_eligibility.calls-before_queries
        elif self.upgrade_eligibility:self.upgrade_eligibility.clear()
        self.metrics.update(passes=self.metrics['passes']+1,max_batch=max(processed,self.metrics['max_batch']),
                            last_ms=(time.perf_counter()-started)*1000)
        facilities=tuple(self.rows.values())
        if watch_work and self.paused:
            facilities=tuple(dict(row,construction=dict(row['construction'],state='已暂停'))
                             if row.get('construction') else row for row in facilities)
        return dict(scope=scope,facilities=facilities,facility_stock=facility_stock,skills=skills,detail=detail,observed=now,upgrade_cues=upgrades,
                    workers=workers,daytime=bool(daytime) if daytime in (0,1) else None,paused=self.paused,error='',**campaign)
