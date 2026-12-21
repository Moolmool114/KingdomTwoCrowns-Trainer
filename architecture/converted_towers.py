"""Explicit Hermit-tower reversion through the game's prefab lifecycle."""
from game_compatibility import invoke_game, known_function, write_slot
import ctypes as C
import math,re,struct,time
from advisor_reader import number
from building_demolition import scope,record_demolition
from entity_hud import attached_components
from map_site_catalog import native_site
from workshop_runtime import WorkshopUnavailable
from rule_runtime import RuleBindings
from converted_tower_fields import FIELDS,INDEX,MAGIC,CONTEXT_SIZE
from converted_tower_generated import CONVERTED_TOWER

BRANCHES={'Baker':'面包塔','Ballista':'弩炮塔','TowerKnight':'骑士塔','FireTower':'火焰塔'}
TAGS={'Baker':'HermitBaker','Ballista':'HermitBallista','TowerKnight':'HermitKnight','FireTower':'HermitFire'}
PERSISTENT_CLASS_SLOT=0x3fe1440
POSTBOX_CLASS_SLOT=0x400e928
ASSET_SWAP_SLOT=0x3fb35b8
INSTANTIATE_SLOT=0x3FCFD60


def era_highest(chain,age):
    """Follow verified forward edges; tech requirements belong to the source."""
    if age not in (0,1,2,3):raise WorkshopUnavailable('当前时代未读取')
    current=chain.get(0)
    if current is None:raise WorkshopUnavailable('普通箭塔地基未读取')
    visited=set()
    while current['level'] not in visited:
        visited.add(current['level']);n=current.get('next')
        if n is None:return current
        if n not in chain or n!=current['level']+1:raise WorkshopUnavailable('普通箭塔升级链不完整')
        if (current['stone'] and age<2) or (current['iron'] and age<3):return current
        current=chain[n]
    raise WorkshopUnavailable('普通箭塔升级链重复')


def string(g,p):
    n=g.read_int(p+16) if p else 0
    if not isinstance(n,int) or not 0<=n<=512:return ''
    raw=g.read_mem(p+20,n*2)
    return raw.decode('utf-16le',errors='replace') if raw is not None and len(raw)==n*2 else ''


def persistent_registry(g,r):
    klass=g.read_ptr(write_slot(g, PERSISTENT_CLASS_SLOT))
    if r.text(g.read_ptr(klass+16))!='IslandSaveData':raise WorkshopUnavailable('岛屿建筑登记尚未就绪')
    registry=g.read_ptr(g.read_ptr(klass+0xB8)+0x48)
    if r.class_name(registry)!='HashSet`1':raise WorkshopUnavailable('岛屿建筑登记未适配')
    slots=g.read_ptr(registry+24);n=g.read_int(registry+36);version=g.read_int(registry+56)
    if not slots or not isinstance(n,int) or not 0<=n<=100000:raise WorkshopUnavailable('岛屿建筑登记正在变化')
    raw=g.read_mem(slots+32,n*16)
    if raw is None or len(raw)!=n*16:raise WorkshopUnavailable('岛屿建筑登记未读取')
    result=tuple(p for code,_,p in struct.iter_unpack('<iiQ',raw) if code>=0 and p)
    if slots!=g.read_ptr(registry+24) or n!=g.read_int(registry+36) or version!=g.read_int(registry+56):raise WorkshopUnavailable('岛屿建筑登记已变化')
    return registry,result


class ConvertedTowers:
    def __init__(self,owner):self.owner=owner;self.game=owner.game;self.pending={};self.regions=[];self.process=None

    def inspect(self,r,p,scene):
        g=self.game;identity=native_site(g,p)
        if not identity or identity[1]!=scene or r.class_name(p)!='Persistent':return None
        if not identity[2].startswith('Tower '):return None
        cs=attached_components(g,r,p);branches=set(cs)&BRANCHES.keys()
        if len(branches)!=1 or not {'Persistent','PrefabID','CRPCStamp','WorkableBuilding','ConstructionBuildingComponent'}<=cs.keys():return None
        branch=next(iter(branches));cc=cs['ConstructionBuildingComponent']
        total=number(g,r,cc,'_buildPoints');done=number(g,r,cc,'_currentBuildPoints','<f')
        if not isinstance(total,int) or total<=0 or not isinstance(done,(int,float)) or not math.isfinite(done) or done<total:return None
        if number(g,r,p,'persistObject','<B')!=1 or number(g,r,p,'_persistInstance','<B')!=1:return None
        x=g.get_transform_x(p)
        if not isinstance(x,(int,float)) or not math.isfinite(x):return None
        return dict(obj=p,native=g.read_ptr(p+16),klass=g.read_ptr(p),go=identity[0],scene=scene,prefab=identity[2],
                    kind='Tower',level=0,x=x,name=BRANCHES[branch],damage=0,converted=branch)

    def rows(self,r,scene):
        g=self.game;_,values=persistent_registry(g,r);result=[]
        for p in values:
            if '/Tower ' not in string(g,g.read_ptr(p+40)):continue
            target=self.inspect(r,p,scene)
            if target:result.append(target)
        return result

    def lower(self,r,target,catalog):
        g=self.game;chain={};converted=[]
        for row in catalog:
            match=re.fullmatch(r'Tower([0-9]+)',row['name'])
            cs=attached_components(g,r,row['obj'])
            if match:
                level=int(match[1]);pay=cs.get('PayableUpgrade');tower=cs.get('Tower')
                if level and (not tower or number(g,r,tower,'level')!=level):raise WorkshopUnavailable('普通箭塔模板等级未确认')
                if not pay and level<6:raise WorkshopUnavailable('普通箭塔重建入口未确认')
                if pay and not {'nextPrefab','requiresStoneTech','requiresIronTech','passengerUpgrades'}<=r.fields(pay).keys():raise WorkshopUnavailable('普通箭塔科技条件未读取')
                next_=g.read_ptr(pay+r.fields(pay)['nextPrefab']) if pay else 0
                native=g.read_ptr(next_+16) if next_ else 0
                links=[v for v in catalog if v['go']==native] if native else []
                nextlevel=None
                if links:
                    if len(links)!=1 or not re.fullmatch(r'Tower[0-9]+',links[0]['name']):raise WorkshopUnavailable('普通箭塔升级链不完整')
                    nextlevel=int(links[0]['name'][5:])
                elif native:raise WorkshopUnavailable('普通箭塔下级模板未读取')
                f=r.fields(pay) if pay else {};off=f.get('passengerUpgrades');a=g.read_ptr(pay+off) if off else 0;n=g.read_int(a+24) if a else 0
                if not isinstance(n,int) or not 0<=n<=32:raise WorkshopUnavailable('隐士转换表未读取')
                for i in range(n):
                    p=g.read_ptr(a+32+i*8);pf=r.fields(p);tag=string(g,g.read_ptr(p+pf.get('tag',0)));v=g.read_ptr(p+pf.get('prefab',0))
                    if tag==TAGS[target['converted']]:converted.extend(vrow for vrow in catalog if vrow['go']==g.read_ptr(v+16))
                if level in chain:raise WorkshopUnavailable('普通箭塔模板重复')
                chain[level]=dict(row,level=level,next=nextlevel,stone=bool(number(g,r,pay,'requiresStoneTech','<B')) if pay else False,iron=bool(number(g,r,pay,'requiresIronTech','<B')) if pay else False)
        cs=attached_components(g,r,target['obj']);prefab=cs['PrefabID'];offset=r.fields(prefab).get('id')
        if offset is None:offset=r.fields(prefab).get('prefabID')
        if offset is None:raise WorkshopUnavailable('隐士塔模板编号未读取')
        ident=g.read_int(prefab+offset)
        proof=[v for v in converted if v['id']==ident and target['converted'] in attached_components(g,r,v['obj'])]
        if not proof:raise WorkshopUnavailable('隐士塔的原生转换链未确认')
        from feature_memory import SaveIdentityReader
        reader=SaveIdentityReader(g);reader.sample();campaign=reader.campaign
        age=number(g,r,campaign,'furthestUnlockedTech') if r.class_name(campaign)=='CampaignSaveData' else None
        lower=era_highest(chain,age)
        if lower['level']<1:raise WorkshopUnavailable('当前时代尚不能建造箭塔')
        return dict(lower,age=age,converted_id=ident)

    def prepare(self,r,kingdom,target,lower):
        """Only called by an explicit downgrade action, never a HUD sample."""
        g=self.game;b=RuleBindings(g);cs=attached_components(g,r,target['obj']);stamp=cs['CRPCStamp']
        if r.fields(stamp).get('parentHeaderRef')!=32:raise WorkshopUnavailable('建筑网络身份未适配')
        header=g.read_ptr(stamp+32);hf=r.fields(header)
        if r.class_name(header)!='CRPCHeader' or hf.get('headerType')!=48 or hf.get('netID')!=16:raise WorkshopUnavailable('建筑网络身份未读取')
        header_type=g.read_int(header+48)
        if header_type!=2:raise WorkshopUnavailable('建筑网络类型未适配')
        postklass=g.read_ptr(write_slot(g, POSTBOX_CLASS_SLOT));postbox=g.read_ptr(g.read_ptr(postklass+0xB8))
        if r.class_name(postbox)!='NetworkPostbox':raise WorkshopUnavailable('建筑网络登记未就绪')
        prefcs=attached_components(g,r,lower['obj']);tower=prefcs['Tower'];construction=prefcs['ConstructionBuildingComponent'];persistent=prefcs['Persistent']
        if r.fields(persistent).get('_persistInstance')!=112 or r.fields(persistent).get('persistObject')!=32:raise WorkshopUnavailable('建筑保存身份未适配')
        registry,_=persistent_registry(g,r);kf=r.fields(kingdom);toff=kf.get('_towers');tower_registry=g.read_ptr(kingdom+toff) if toff else 0
        if not tower_registry:raise WorkshopUnavailable('箭塔防线登记未就绪')
        # Root System.Type objects before native transaction allocation.
        types={key:b.managed_type(key) for key in ('Persistent','Tower','ConstructionBuildingComponent','CRPCStamp')}
        def method(obj,name,count,owner=None,parameters=None,returns=None,rva=None):
            info=b.method_info(g.read_ptr(obj),name,count,owner=owner,parameters=parameters,returns=returns)
            if rva is not None and g.read_ptr(info)!=known_function(g, g.module_base, rva):raise WorkshopUnavailable(name+' 接口未适配')
            return info
        getgo=method(stamp,'get_gameObject',0,('UnityEngine','Component'))
        transform=prefcs.get('Transform')
        if not transform:
            info=method(stamp,'get_transform',0,('UnityEngine','Component'))
            transform=r.managed_info(stamp,info)
        if not transform or r.class_name(transform)!='Transform':raise WorkshopUnavailable('建筑变换类型未读取')
        # get_transform belongs to GameObject; the existing managed references are read from CRPCHeader.
        oldgo=g.read_ptr(header+hf.get('referencedGO',24))
        if r.class_name(oldgo)!='GameObject' or g.read_ptr(oldgo+16)!=target['go']:raise WorkshopUnavailable('建筑网络对象已变化')
        methods=dict(get_go=getgo,get_transform=method(oldgo,'get_transform',0,('UnityEngine','GameObject')),
            get_parent=method(transform,'get_parent',0,('UnityEngine','Transform')),
            set_parent=method(transform,'SetParent',2,('UnityEngine','Transform'),('UnityEngine.Transform','System.Boolean')),
            get_position=method(transform,'get_position',0,('UnityEngine','Transform')),
            set_position=method(transform,'set_position',1,('UnityEngine','Transform'),(('code',0x11),)),
            get_rotation=method(transform,'get_rotation',0,('UnityEngine','Transform')),
            set_rotation=method(transform,'set_rotation',1,('UnityEngine','Transform'),(('code',0x11),)),
            get_scale=method(transform,'get_localScale',0,('UnityEngine','Transform')),
            set_scale=method(transform,'set_localScale',1,('UnityEngine','Transform'),(('code',0x11),)),
            asset_swap=g.read_ptr(write_slot(g, ASSET_SWAP_SLOT)),instantiate=g.read_ptr(write_slot(g, INSTANTIATE_SLOT)),
            register_object=method(postbox,'RegisterObject',2,('','NetworkPostbox'),('UnityEngine.GameObject',('code',0x11)),rva=0x6A4360),
            get_component=method(oldgo,'GetComponent',1,('UnityEngine','GameObject'),('System.Type',)),
            force_complete=method(construction,'ForceComplete',0,('','ConstructionBuildingComponent'),rva=0xA5DA40),
            destroy=method(oldgo,'DestroyImmediate',1,('UnityEngine','Object'),('UnityEngine.Object',)),
            persistent_contains=method(registry,'Contains',1,parameters=('Persistent',)),
            tower_contains=method(tower_registry,'Contains',1,parameters=('Tower',)),
            set_active=method(oldgo,'SetActive',1,('UnityEngine','GameObject'),('System.Boolean',)))
        for key,expected in (('asset_swap',0xC906F0),('instantiate',0xDA4700)):
            if g.read_ptr(methods[key])!=known_function(g, g.module_base, expected):raise WorkshopUnavailable('建筑生成接口未就绪')
        # Link the chosen prefab to a stable dictionary entry, checked again in native code.
        managers=g.get_managers_inst();pm=g.read_ptr(managers+r.fields(managers)['prefabs']);d=g.read_ptr(pm+r.fields(pm)['idPrefabPairs']);entries=g.read_ptr(d+24);count=g.read_int(d+32);df=r.fields(d)
        found=[]
        for i in range(count):
            raw=g.read_mem(entries+32+i*24,24)
            if raw and struct.unpack_from('<i',raw)[0]>=0 and struct.unpack_from('<i',raw,8)[0]==lower['id'] and struct.unpack_from('<Q',raw,16)[0]==lower['obj']:found.append(entries+32+i*24)
        if len(found)!=1:raise WorkshopUnavailable('目标箭塔模板已变化')
        data=dict(magic=MAGIC,version=1,invoke=g.module_base+r.exports()['il2cpp_runtime_invoke'],old=target['obj'],old_class=target['klass'],old_native=target['native'],old_go_native=target['go'],
            carrier=stamp,carrier_class=g.read_ptr(stamp),carrier_native=g.read_ptr(stamp+16),header=header,header_id=header_type,route=0xFFFF,
            stamp=stamp,stamp_class=g.read_ptr(stamp),stamp_native=g.read_ptr(stamp+16),
            prefab=lower['obj'],prefab_class=g.read_ptr(lower['obj']),prefab_native=lower['native'],prefab_go_native=lower['go'],prefab_id=lower['id'],level=lower['level'],
            tower_class=g.read_ptr(tower),persistent_class=g.read_ptr(persistent),construction_class=g.read_ptr(construction),
            level_offset=r.fields(tower)['level'],build_total_offset=r.fields(construction)['_buildPoints'],build_done_offset=r.fields(construction)['_currentBuildPoints'],
            postbox=postbox,postbox_class=postklass,persistents=registry,persistent_type_class=g.read_ptr(registry),tower_registry=tower_registry,kingdom=kingdom,kingdom_class=g.read_ptr(kingdom),tower_registry_offset=toff,
            prefab_dictionary=d,prefab_entries=entries,prefab_entry=found[0],prefab_count=count,prefab_version=g.read_int(d+df['_version']) if '_version' in df else 0,prefab_version_offset=df.get('_version',0),prefab_id_offset=r.fields(lower['obj'])['prefabID'],
            persistent_type=types['Persistent'],construction_type=types['ConstructionBuildingComponent'],tower_type=types['Tower'],stamp_type=types['CRPCStamp'],one=1,**methods)
        stock=[]
        if target['converted']=='Baker':
            shop=cs.get('PayableShop');sf=r.fields(shop);a=g.read_ptr(shop+sf['_items']);n=g.read_int(a+24) if a else 0
            if not isinstance(n,int) or not 0<=n<=32:raise WorkshopUnavailable('面包库存正在变化')
            for i in range(n):
                item=g.read_ptr(a+32+i*8)
                if not item:continue
                if r.class_name(item)!='Droppable' or not native_site(g,item):raise WorkshopUnavailable('面包库存尚未就绪')
                stock.append((item,g.read_ptr(item),g.read_ptr(item+16),i,0,0))
            if stock:data['drop_stock']=method(stock[0][0],'Drop',2,('','Droppable'),(('code',0x11),('code',0x11)),rva=0x546630)
            data.update(stock_shop=shop,stock_array=a,stock_count=len(stock))
        if target['converted']=='FireTower':
            obj=cs['FireTower'];fields=r.fields(obj)
            if fields.get('_fireJarsActiveNum')!=0x130:raise WorkshopUnavailable('火焰塔火罐数量未读取')
            jars=number(g,r,obj,'_fireJarsActiveNum')
            if not isinstance(jars,int) or jars<0:raise WorkshopUnavailable('火焰塔火罐数量未读取')
            if jars:raise WorkshopUnavailable('火焰塔仍有待用火罐')
        return b,data,stock

    def downgrade(self,target,token):
        g=self.game;r,kingdom,scene,current=self.owner._environment()
        if current!=token or self.inspect(r,target['obj'],scene)!=target:raise WorkshopUnavailable('建筑已变化')
        if self.process!=(g.pid,getattr(g,'_process_generation',0)):self.regions=[];self.pending={};self.process=(g.pid,getattr(g,'_process_generation',0))
        self.reconcile(r,kingdom,scene,token)
        if any(row['scope']==token and abs(row['target']['x']-target['x'])<.05 for row in self.pending.values()):raise WorkshopUnavailable('这座建筑的降级尚待确认')
        if len(self.regions)>=8:raise WorkshopUnavailable('降级待确认次数较多，请重启游戏')
        try:api=g.core.Core_RunConvertedTowerSwap
        except (AttributeError,OSError):raise WorkshopUnavailable('当前核心缺少隐士塔降级接口') from None
        from basic_actions import WORLD_AUTH_RVA
        from game_native_contracts import world_authority_matches
        if not world_authority_matches(g) or not invoke_game(r, WORLD_AUTH_RVA):raise WorkshopUnavailable('建筑降级需要单人世界权限')
        from building_downgrade import CONTRACTS,verify_contract
        verify_contract(g,CONTRACTS)
        lower=self.lower(r,target,self.owner.catalog(r));b,data,stock=self.prepare(r,kingdom,target,lower)
        if scope(g)!=token or self.inspect(r,target['obj'],scene)!=target or self.lower(r,target,self.owner.catalog(r))!=lower:raise WorkshopUnavailable('建筑或时代已变化')
        region=b.allocation(known_function(g, g.module_base, 0x6F1C70));self.regions.append(region);context=region+0x1000
        data['stock_data']=context+0x800
        payload=struct.pack('<'+'Q'*len(FIELDS),*(data.get(key,0) for key in FIELDS))
        b.write(region,CONVERTED_TOWER);b.write(context,payload)
        if stock:b.write(context+0x800,b''.join(struct.pack('<6Q',*row) for row in stock))
        old=C.c_ulong()
        if not b.kernel.VirtualProtectEx(b.handle,region,len(CONVERTED_TOWER),0x20,C.byref(old)):raise WorkshopUnavailable('降级指令未就绪')
        b.kernel.FlushInstructionCache(b.handle,region,len(CONVERTED_TOWER))
        api.argtypes=[C.c_uint64,C.c_uint64,C.POINTER(C.c_uint64)];api.restype=C.c_int
        result=C.c_uint64();record_demolition(g,'converted_downgrade_dispatch',target)
        status=api(region,context,C.byref(result));state=self.state(context);stage=state['stage']
        self.last_transaction=dict(status=int(status),result=int(result.value),state=dict(state))
        if status in (-2,-3) or -39<=status<=-20:
            self.regions.remove(region);b.kernel.VirtualFreeEx(b.handle,region,0,0x8000)
            labels={-20:'降级指令版本不匹配',-21:'隐士塔网络身份已变化',-22:'普通箭塔模板已变化',-23:'建筑模板登记已变化',-24:'建筑字段未适配',-25:'建筑保存登记已变化',-26:'建筑接口未适配',-27:'建筑接口未就绪',-28:'降级参数未就绪',-29:'面包库存已变化',-30:'面包库存已变化',-31:'面包库存已变化'}
            raise WorkshopUnavailable(labels.get(status,'隐士塔或接口状态已变化'))
        if status==1 and result.value==1 and stage==4:
            if self.confirm(r,kingdom,scene,target,lower,state):
                self.regions.remove(region);b.kernel.VirtualFreeEx(b.handle,region,0,0x8000)
                record_demolition(g,'converted_downgrade_confirmed',target,effect_verified=True,native_returned=True)
                if state.get('stock_drop_exception'):record_demolition(g,'converted_stock_release_pending',target,error='面包已保留，落地未确认')
                return True,target['name']+' → 箭塔 Lv.'+str(lower['level'])
        if status==1 and stage==-2:
            self.regions.remove(region);b.kernel.VirtualFreeEx(b.handle,region,0,0x8000)
            method=state.get('primary_method',0)
            record_demolition(g,'converted_downgrade_rolled_back',target,effect_verified=False,native_returned=True,native_stage=stage,
                failed_method=FIELDS[method] if 0<=method<len(FIELDS) else str(method),exception=bool(state.get('primary_exception')))
            raise WorkshopUnavailable('隐士塔降级未完成，原建筑已保留')
        self.pending[context]=dict(scope=token,target=dict(target),lower=lower)
        record_demolition(g,'converted_downgrade_pending',target,submitted=True,native_status=status,native_stage=stage,pending_count=len(self.pending))
        raise WorkshopUnavailable('这座建筑的降级尚待确认')

    def state(self,context):
        raw=self.game.read_mem(context,CONTEXT_SIZE)
        if raw is None or len(raw)!=CONTEXT_SIZE:return {}
        data=dict(zip(FIELDS,struct.unpack('<'+'Q'*len(FIELDS),raw)))
        if data['stage']>=2**63:data['stage']-=2**64
        return data

    def confirm(self,r,kingdom,scene,target,lower,state):
        g=self.game;obj=state.get('new_tower',0);p=state.get('new_persistent',0)
        identity=native_site(g,obj);cs=attached_components(g,r,obj) if identity else {}
        if not identity or identity[1]!=scene or not cs.get('Persistent')==p or number(g,r,obj,'level')!=lower['level']:return False
        if g.read_ptr(target['obj']+16):return False
        stamp=cs.get('CRPCStamp');header=g.read_ptr(stamp+32) if stamp else 0
        if not header or header==state.get('header') or g.read_ptr(header+24)!=state.get('new_go') or g.read_int(header+48)!=2:return False
        registry,values=persistent_registry(g,r)
        if p not in values:return False
        # A save can only see one active persistent structure at this site.
        nearby=[value for value in values if '/Tower' in string(g,g.read_ptr(value+40)) and native_site(g,value) and isinstance(g.get_transform_x(value),(int,float)) and abs(g.get_transform_x(value)-target['x'])<.05]
        return len(nearby)==1 and nearby[0]==p and obj in self.owner._registries(r,kingdom)['Tower']

    def reconcile(self,r,kingdom,scene,token):
        for context,row in tuple(self.pending.items()):
            if row['scope']!=token:self.pending.pop(context);continue
            state=self.state(context)
            if state.get('stage')==4 and self.confirm(r,kingdom,scene,row['target'],row['lower'],state):self.pending.pop(context)
            elif state.get('stage')==-2 and self.inspect(r,row['target']['obj'],scene)==row['target']:self.pending.pop(context)
