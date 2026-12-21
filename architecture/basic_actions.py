"""Scene-scoped camp timing, archer spacing and native paid remote purchases."""
from game_compatibility import HUD_ONLY_ACTION, binding, invoke_game
import ctypes as C
import logging
import math
import struct
import threading
import time
from map_site_catalog import native_site
from shop_catalog import shop_role,shop_stock,SHOP_NAMES,COMMERCE_NAMES,SIDED_COMMERCE_ROLES
from workshop_runtime import WorkshopRuntime,WorkshopUnavailable
from runtime_diagnostics import record_receipt

from game_native_contracts import (PLAYER_COMPLETING_PAYABLE_OFFSET, PLAYER_PAY_STATE_OFFSET,
                                   WORLD_AUTH_PREFIX, WORLD_AUTH_RVA, world_authority_entry,
                                   world_authority_matches)

LOG=logging.getLogger('KingdomTrainer')
SPEEDS=(2,4,8,12,24)
MONEY_FEATURES={'free_spend','wallet_capacity','treasury_link','full_coins','full_gems'}
ERRORS={-2:'此构建的交易入口或对象布局未验证，本次未执行',-3:'地图或对象已变化，本次已取消',
    -10:'金币不足，本次未招募或购买',-11:'营地无人、店铺已满、正在建造或当前不可购买',
    -12:'价格已变化，请刷新后重试',-13:'远程交易需由单人玩家或联机房主操作',
    -14:'君主正在投币，请松开投币键后重试',-20:'原生检查异常，本次未执行招募或购买',
    -21:'动作结果未确认，未继续扣款；请核对人数或库存，勿重复点击',
    -22:'动作已执行，但扣款未确认；请核对余额，勿重复点击',
    -30:'游戏主线程未运行，排队请求已取消；请取消暂停后重试'}

def collection(game,runtime,obj,maximum=4096):
    if not obj:return []
    kind=runtime.class_name(obj)
    if kind=='HashSet`1':
        count=game.read_int(obj+0x24);array=game.read_ptr(obj+0x18)
        if not array or not 0<=count<=maximum:return []
        data=game.read_mem(array+0x20,count*16)
        if data is None or len(data)!=count*16:return []
        return [p for hash_code,_,p in struct.iter_unpack('<iiQ',data) if hash_code>=0 and p]
    if kind=='List`1':count=game.read_int(obj+0x18);array=game.read_ptr(obj+0x10)
    elif kind.endswith('[]'):count=game.read_int(obj+0x18);array=obj
    else:return []
    if not array or not 0<=count<=maximum:return []
    data=game.read_mem(array+0x20,count*8)
    return [p for p, in struct.iter_unpack('<Q',data) if p] if data is not None and len(data)==count*8 else []

def object_name(game,obj):
    native=game.read_ptr(obj+0x10);go=game.read_ptr(native+0x20) if native else 0
    pointer=game.read_ptr(go+0x50) if go else 0
    data=game.read_mem(pointer,128) if pointer else b''
    return data.split(b'\0')[0].decode('utf-8',errors='replace') if data else ''

class BasicActions:
    def __init__(self,game,executor=None):
        self.game=game;self.executor=executor;self.lock=threading.RLock()
        self.enabled={'fast_beggars':False,'archers_no_queue':False,'worker_courage':False,'fast_coins':False,'coins_stay_dry':False};self.multiplier=4
        self.coins_stay_dry=None
        self.records={};self.scope=None;self.authority_scope=None;self.authoritative=False
        self.next_tick=0.;self.future=None;self.last_error=0.;self.pending=None
        self.latest=None;self.metrics={'passes':0,'last_ms':0.,'writes':0}
        self.worker_runtime=None
        self.worker_courage=None
        self.quick_pay=None
        core=game.core
        core.Core_RemoteCommerce.argtypes=[C.POINTER(C.c_uint64),C.POINTER(C.c_uint64)];core.Core_RemoteCommerce.restype=C.c_int
        core.Core_GetRemoteCommerceResult.argtypes=[C.c_uint64,C.POINTER(C.c_uint64)];core.Core_GetRemoteCommerceResult.restype=C.c_int

    def _runtime(self):
        if not self.game.is_gameplay_ready():raise WorkshopUnavailable('请先进入可操控的地图')
        r=self.game._get_workshop_runtime();r.refresh_scene();return r

    def _has_world_auth(self,r):
        # Guard the only fixed RVA before calling it; a fingerprint warning
        # must not become permission to jump into another build's unrelated code.
        if not world_authority_matches(self.game):
            raise WorkshopUnavailable('此构建的世界权限入口未验证，本次基础操作未执行')
        return bool(invoke_game(r, WORLD_AUTH_RVA))

    def _player(self,r,number=0):
        scope=self.game.scene_identity()
        if not scope:raise WorkshopUnavailable('地图正在切换')
        g=self.game;k=scope[1];candidates=[g.read_ptr(k+offset) for offset in (0x80,0x88)]
        indexed=tuple(enumerate(candidates,1))
        selected=indexed[number-1:number] if number in (1,2) else indexed
        player=next((p for index,p in selected if p and g.read_ptr(p+0x10) and g.read_byte(p+0x220)
                     and (index==1 or native_site(g,p))),0)
        if not player:raise WorkshopUnavailable('所选君主未在本机控制；请选自动或本机君主')
        return player

    def _objects(self,r):
        g=self.game;scope=g.scene_identity()
        if not scope:return []
        manager=g.read_ptr(scope[0]+0x90)
        if r.class_name(manager)!='PayableManager':raise WorkshopUnavailable('地图购买设施尚未准备好')
        values=collection(g,r,g.read_ptr(manager+0x20))
        fields=r.fields(scope[1]);offset=fields.get('<BeggarCamps>k__BackingField')
        if offset is not None:values+=collection(g,r,g.read_ptr(scope[1]+offset))
        return list(dict.fromkeys(values))

    def _identity(self,obj,scene):
        result=native_site(self.game,obj)
        return result if result and result[1]==scene else None

    def inspect(self,player_number=0):
        with self.game._workshop_lock:
            r=self._runtime();g=self.game;scope=g.scene_identity();player=self._player(r,player_number)
            identity=native_site(g,player)
            if not identity:raise WorkshopUnavailable('君主所在场景尚未准备好')
            scene=identity[1];px=g.get_transform_x(player);camps=[];shops=[]
            for obj in self._objects(r):
                kind=r.class_name(obj)
                special = kind in ('PayableShield','PayableWorkshopBarrel','PayableForge')
                if kind not in ('BeggarCamp','CitizenHousePayable','PayableShop','PayableSidedShop') and not special:
                    continue
                site=self._identity(obj,scene)
                if not site:continue
                fields=r.fields(obj);x=g.get_transform_x(obj)
                if x is None or not math.isfinite(x):continue
                if kind=='BeggarCamp':
                    if not {'_beggars', 'spawnInterval', 'maxBeggars'} <= fields.keys():
                        continue
                    members=collection(g,r,g.read_ptr(obj+fields['_beggars']))
                    live=[p for p in members if r.class_name(p)=='Beggar' and self._identity(p,scene)]
                    camps.append(dict(key=obj,kind=kind,x=x,count=len(live),price=1,members=live,name='流民营',
                        interval=g.read_float(obj+fields['spawnInterval']),maximum=g.read_int(obj+fields['maxBeggars'])))
                elif kind=='CitizenHousePayable':
                    if not {'<_numberOfAvailableCitizens>k__BackingField', 'price', '_cooldownOfSpawning', 'citizens'} <= fields.keys():
                        continue
                    count=g.read_int(obj+fields['<_numberOfAvailableCitizens>k__BackingField'])
                    camps.append(dict(key=obj,kind=kind,x=x,count=max(0,count),price=g.read_int(obj+fields['price']),members=[],name='居民屋',
                        interval=g.read_float(obj+fields['_cooldownOfSpawning']),maximum=len(collection(g,r,g.read_ptr(obj+fields['citizens'])))))
                elif special:
                    if binding(g).native_layout != 3 or not {'price', '_currency'} <= fields.keys():
                        continue
                    if kind == 'PayableShield':
                        if fields.get('_status') is None or g.read_int(obj+fields['_status']) != 0:
                            continue
                        role = 'shield'
                    elif kind == 'PayableWorkshopBarrel':
                        if fields.get('_catapultActive') is None or not g.read_byte(obj+fields['_catapultActive']):
                            continue
                        role = 'barrel'
                    else:
                        if fields.get('side') is None or g.read_int(obj+fields['side']) != -1:
                            continue
                        armor = g.read_ptr(obj+fields['armorPrefab']) if fields.get('armorPrefab') else 0
                        if r.class_name(armor) != 'DroppableArmor':
                            continue
                        role = 'iron_sword'
                    shops.append(dict(key=obj,kind=kind,x=x,role=role,stock=0,maximum=1,
                        price=g.read_int(obj+fields['price']),currency=g.read_int(obj+fields['_currency']),
                        native=g.read_ptr(obj+0x10),name=COMMERCE_NAMES[role]))
                else:
                    limit_field = '_limitedNumItems' if '_limitedNumItems' in fields else 'maxItems'
                    if not {'itemPrefab', 'price', '_currency', limit_field} <= fields.keys():
                        continue
                    name=object_name(g,obj).lower();item=g.read_ptr(obj+fields['itemPrefab']);item_name=object_name(g,item).lower()
                    # Full prefab tags distinguish bows/hammers from pikes, shields and armor in every biome.
                    role=shop_role(name,item_name,r.class_name(item))
                    if kind=='PayableSidedShop' and binding(g).native_layout==3 and 'sidedShopType' in fields:
                        role=SIDED_COMMERCE_ROLES.get(g.read_int(obj+fields['sidedShopType']),role)
                    if not role and binding(g).native_layout==3 and ('ironsword' in item_name or 'iron sword' in item_name):
                        role='iron_sword'
                    if not role:continue
                    stock=shop_stock(g,r,obj,lambda runtime,items:collection(g,runtime,items,128),scene,
                                     lambda item:self._identity(item,scene))
                    if stock is None:continue
                    limit=g.read_int(obj+fields[limit_field])
                    shops.append(dict(key=obj,kind=kind,x=x,role=role,stock=stock,maximum=limit,
                        price=g.read_int(obj+fields['price']),currency=g.read_int(obj+fields['_currency']),
                        native=g.read_ptr(obj+0x10), name=COMMERCE_NAMES[role]+'铺'))
            result={'scope':scope,'player':player,'player_number':g.read_int(player+0x2A4)+1,'player_x':px or 0.,
                'coins':g.wallet_currency(g.read_ptr(player+0xF0),0),'camps':sorted(camps,key=lambda p:p['x']),
                'shops':sorted(shops,key=lambda p:p['x'])}
            self.latest=result;return result

    def _apply(self,r,obj,field,key,scene):
        g=self.game;shape=r.fields(obj);offset=shape.get(field)
        if offset is None:raise WorkshopUnavailable('此构建缺少 '+field+' 字段')
        identity=self._identity(obj,scene)
        if not identity:return
        native=g.read_ptr(obj+0x10);record_key=(obj,field);value=self._read_owned_value(obj+offset,'<f','read_float')
        if value is None:raise WorkshopUnavailable('基础设置的当前值尚未读取成功')
        minimum=-86400 if field=='_guardRandomOffset' else 0
        if not math.isfinite(value) or not minimum<=value<=86400:return
        old=self.records.get(record_key)
        if old is None or old['native']!=native:
            old=self.records[record_key]={'obj':obj,'native':native,'offset':offset,'original':value,'last':value,'key':key}
        desired=max(.2,old['original']/self.multiplier) if key=='fast_beggars' else 0.
        if abs(value-desired)>.00001:
            if g.write_float(obj+offset,desired) is False:raise WorkshopUnavailable('无法设置 '+field)
            old['last']=desired;self.metrics['writes']+=1

    def _read_owned_value(self,address,fmt,fallback):
        read=getattr(self.game,'read_mem',None)
        if read is None:return getattr(self.game,fallback)(address) # Minimal synthetic game fixtures.
        data=read(address,struct.calcsize(fmt))
        if data is None or len(data)!=struct.calcsize(fmt):return None
        return struct.unpack(fmt,data)[0]

    def _restore(self,key=None):
        g=self.game
        failures=[]
        for record_key,record in list(self.records.items()):
            if key and record['key']!=key:continue
            obj=record['obj']
            # Restore only live identities still holding our value. Respect another mod's later edits.
            native=self._read_owned_value(obj+0x10,'<Q','read_ptr')
            if native is None:failures.append(record_key);continue
            value=self._read_owned_value(obj+record['offset'],'<f','read_float') if native==record['native'] else None
            if native==record['native'] and (value is None or not math.isfinite(value)):
                failures.append(record_key);continue
            if native==record['native'] and abs(value-record['last'])<.00001:
                address=obj+record['offset']
                written=g.write_float(address,record['original'])
                value=self._read_owned_value(address,'<f','read_float')
                if written is False or value is None or not math.isfinite(value) or abs(value-record['original'])>=.00001:
                    failures.append(record_key);continue
            self.records.pop(record_key,None)
        if failures:raise WorkshopUnavailable('部分基础设置恢复尚未确认，请重试关闭')

    def set_feature(self,key,enabled,multiplier=None):
        if key not in self.enabled:raise WorkshopUnavailable('未知基础功能')
        if multiplier is not None and multiplier not in SPEEDS:raise WorkshopUnavailable('生成速度不受支持')
        with self.game._workshop_lock,self.lock:
            if key=='coins_stay_dry':
                from coins_stay_dry import CoinsStayDry
                if self.coins_stay_dry is None:self.coins_stay_dry=CoinsStayDry(self.game)
                try:return self.coins_stay_dry.set_enabled(bool(enabled))
                finally:self.enabled[key]=self.coins_stay_dry.enabled
            if key=='fast_coins':
                from quick_pay import QuickPay
                if self.quick_pay is None:self.quick_pay=QuickPay(self.game)
                try:return self.quick_pay.set_enabled(bool(enabled))
                finally:self.enabled[key]=self.quick_pay.enabled
            rules = binding(self.game)
            if key in ('archers_no_queue', 'fast_beggars') and not rules.classic_writes:
                is_camp = key == 'fast_beggars'
                name = 'Core_Game251CampRate' if is_camp else 'Core_Game251ArcherSpacing'
                setting = getattr(self.game.core, name, None)
                if not rules.supports_write(key) or setting is None:
                    raise WorkshopUnavailable(HUD_ONLY_ACTION)
                desired = int(bool(enabled))
                if enabled and is_camp:
                    desired = self.multiplier if multiplier is None else multiplier
                actual = setting(desired)
                if actual != desired:
                    readback = setting(-1)
                    self.enabled[key] = readback > 0
                    if is_camp and readback in SPEEDS:
                        self.multiplier = readback
                    label = '难民生成速度' if is_camp else '弓箭手站位'
                    raise WorkshopUnavailable(f'{label}未确认，请在可操控君主的单人地图内重试。')
                self.enabled[key] = bool(actual)
                if is_camp and enabled:
                    self.multiplier = actual
                return {'enabled': bool(actual), 'multiplier': self.multiplier}
            if key=='worker_courage':
                from worker_courage import WorkerCourage
                if self.worker_courage is None:self.worker_courage=WorkerCourage(self.game)
                try:
                    result=self.worker_courage.set_enabled(bool(enabled))
                    record_receipt(self.game,'worker_courage',dict(result,status='confirmed',implementation='worker_flee_branch'))
                    LOG.info('[WORKER_COURAGE] enabled=%s; worker-only decision branch',result['enabled'])
                    return result
                finally:self.enabled[key]=self.worker_courage.enabled
            if not enabled:self._restore(key);self.enabled[key]=False;return {'enabled':False,'count':0}
            r=self._runtime();scope=self.game.scene_identity()
            if not self._has_world_auth(r):raise WorkshopUnavailable('生成加速和弓手队列需由单人玩家或联机房主操作')
            self.authority_scope=scope;self.authoritative=True
            previous_multiplier=self.multiplier
            if multiplier is not None:self.multiplier=multiplier
            self.enabled[key]=True
            try:self._maintain()
            except Exception:
                try:self._restore(key)
                finally:
                    self.enabled[key]=any(record['key']==key for record in self.records.values())
                    self.multiplier=previous_multiplier
                raise
            return {'enabled':True,'count':sum(x['key']==key for x in self.records.values()),'multiplier':self.multiplier}

    def _maintain(self):
        started=time.perf_counter();g=self.game
        if not g.is_gameplay_ready():return
        if self.enabled.get('fast_coins') and getattr(self,'quick_pay',None):self.quick_pay.refresh()
        if not binding(g).classic_writes:return
        if not any(self.enabled.get(k) for k in ('fast_beggars','archers_no_queue')):return
        scope=g.scene_identity()
        r=self.worker_runtime
        if r is None or r.pid!=g.pid or r.base!=g.module_base:
            r=self.worker_runtime=WorkshopRuntime(g)
        r.refresh_scene()
        if scope!=self.scope:self._restore();self.scope=scope
        if scope!=self.authority_scope:
            with g._workshop_lock:self.authoritative=self._has_world_auth(r)
            self.authority_scope=scope
        if not self.authoritative:return
        player=self._player(r);identity=native_site(g,player)
        if not identity:return
        scene=identity[1]
        if self.enabled['fast_beggars']:
            for obj in self._objects(r):
                kind=r.class_name(obj)
                if kind=='BeggarCamp':self._apply(r,obj,'spawnInterval','fast_beggars',scene)
                elif kind=='CitizenHousePayable':self._apply(r,obj,'_cooldownOfSpawning','fast_beggars',scene)
        if self.enabled['archers_no_queue']:
            offset=r.fields(scope[1]).get('_archers')
            if offset is not None:
                for obj in collection(g,r,g.read_ptr(scope[1]+offset)):
                    if r.class_name(obj)=='Archer':
                        # Both terms feed GetWallTargetPos; leaving random offset
                        # active still spreads otherwise unqueued archers.
                        for field in ('_unitSpacingAtWall','_guardRandomOffset'):
                            self._apply(r,obj,field,'archers_no_queue',scene)
        self.metrics['passes']+=1;self.metrics['last_ms']=(time.perf_counter()-started)*1000

    def tick(self):
        # Called by the existing sampler. Disabled: no memory I/O. Active: submit at 1Hz.
        if not any(self.enabled.get(key,False) for key in ('fast_beggars','archers_no_queue','fast_coins')) or self.executor is None:return
        if not binding(self.game).classic_writes and not self.enabled['fast_coins']:return
        now=time.monotonic()
        if now<self.next_tick or (self.future and not self.future.done()):return
        if self.future:
            try:self.future.result()
            except Exception as error:
                if now-self.last_error>5:LOG.warning('[BASIC_MAINTAIN] %s',error);self.last_error=now
        self.next_tick=now+1
        scope=self.game.scene_identity()
        def work():
            # Steady passes only read metadata/write independent floats; no
            # global lock that could stall HUD/treasury sampling behind us.
            with self.lock:
                if self.game.scene_identity()!=scope:return
                self._maintain()
        self.future=self.executor.submit(work)

    def clear(self,restore=True):
        with self.lock:
            self.game._basic_close_errors=[]
            dry=getattr(self,'coins_stay_dry',None)
            if dry is not None:
                try:
                    if restore:dry.close()
                except Exception as error:self.game._basic_close_errors.append(str(error))
                self.enabled['coins_stay_dry']=dry.enabled
            quick=getattr(self,'quick_pay',None)
            if quick is not None:
                try:
                    if restore:quick.close()
                except Exception as error:
                    self.game._basic_close_errors.append(str(error));LOG.warning('[QUICK_PAY] close not confirmed: %s',error)
                self.enabled['fast_coins']=quick.enabled
            courage=getattr(self,'worker_courage',None)
            if courage is not None:
                try:
                    if restore:courage.close()
                except Exception as error:
                    self.game._basic_close_errors.append(str(error))
                    LOG.warning('[WORKER_COURAGE] close not confirmed: %s',error)
                self.enabled['worker_courage']=courage.enabled
            if restore and self.game.h_process:self._restore()
            if restore and self.game.h_process and not binding(self.game).classic_writes:
                spacing = getattr(self.game.core, 'Core_Game251ArcherSpacing', None)
                if spacing is not None and spacing(0) != 0:
                    self.game._basic_close_errors.append('弓箭手站位恢复未确认')
                camp_rate = getattr(self.game.core, 'Core_Game251CampRate', None)
                if camp_rate is not None and camp_rate(0) != 0:
                    self.game._basic_close_errors.append('难民生成速度恢复未确认')
            for key in ('fast_beggars','archers_no_queue'):self.enabled[key]=False
            self.records.clear();self.scope=self.authority_scope=None;self.latest=None;self.pending=None;self.worker_runtime=None
            self._undo_receipts = {}
            self._undo_scope = None
            self._undo_attempts = None
            self._wallet_edit = None

    def execute(self,action,target=0,player_number=0,expected_price=None,*,quote=None):
        with self.game._workshop_lock,self.lock:
            if self.pending:raise WorkshopUnavailable('上一笔交易尚未确认，请保持地图运行后刷新')
            if getattr(self, '_wallet_edit', None) is not None:
                from workshop_commerce import wallet_edit_pending
                if wallet_edit_pending(self):
                    raise WorkshopUnavailable('余额修改待确认，请先刷新钱袋。')
            state=self.inspect(player_number);r=self._runtime();g=self.game;player=state['player'];scene=state['scope']
            if action in ('recruit','house'):
                candidates=[p for p in state['camps'] if p['count']>0 and (action!='house' or p['kind']=='CitizenHousePayable')]
            elif action in (COMMERCE_NAMES if quote else SHOP_NAMES):
                candidates=[p for p in state['shops'] if p['role']==action and p['currency']==0 and p['stock']<p['maximum']]
            else:raise WorkshopUnavailable('未知远程交易')
            if target:candidates=[p for p in candidates if p['key']==target]
            if not candidates:raise WorkshopUnavailable('所选营地无人可招募；居民屋招募需选择居民屋或最近可招募' if action in ('recruit','house') else '店铺未建成、库存已满或本岛没有对应店铺')
            chosen=min(candidates,key=lambda p:abs(p['x']-state['player_x']))
            if expected_price is not None and chosen['price']!=expected_price:raise WorkshopUnavailable(ERRORS[-12])
            if quote and (state['scope']!=quote['scope'] or player!=quote['player'] or
                          chosen.get('native')!=quote['native'] or chosen['stock']!=quote['stock'] or
                          chosen['maximum']!=quote['maximum']):
                raise WorkshopUnavailable('店铺、库存或君主已变化，请刷新购物清单。')
            obj=chosen['members'][0] if chosen['kind']=='BeggarCamp' else chosen['key'];kind=1 if chosen['kind']=='BeggarCamp' else 2 if action in ('recruit','house') else 3
            fields=r.fields(obj);wallet=g.read_ptr(player+0xF0)
            if not wallet or not g.read_ptr(wallet+0x10):raise WorkshopUnavailable('钱袋尚未准备好')
            payload=[player,g.read_ptr(player+0x10),wallet,g.read_ptr(wallet+0x10),obj,g.read_ptr(obj+0x10),
                g.module_base+r.exports()['il2cpp_runtime_invoke'],r.method_info(wallet,'GetCurrency',1),
                r.method_info(wallet,'RemoveCurrency',2),r.method_info(player,'SendWalletCurrencyCount',1),
                r.method_info(obj,'CanPay',1) if kind!=1 else 0,
                r.method_info(obj,'HandleOnPickupPlayerCurrency',1) if kind==1 else r.method_info(obj,'PerformPay',0),
                r.method_info(obj,'set_interactingPlayer',1) if kind!=1 else 0,
                r.method_info(wallet,'get_InfiniteMoney',0),obj+fields['price'] if kind!=1 else 0,
                obj+fields['_interactingPlayer'] if kind!=1 else 0,
                g.read_ptr(obj+fields['_interactingPlayer']) if kind!=1 else 0,
                world_authority_entry(g),player+PLAYER_PAY_STATE_OFFSET,
                player+PLAYER_COMPLETING_PAYABLE_OFFSET,chosen['price'],kind,0,0]
            if kind!=1 and payload[16] not in (0,player):raise WorkshopUnavailable('另一位君主正在使用该设施，请稍后再试')
            if g.scene_identity()!=scene:raise WorkshopUnavailable('地图已变化，本次未执行')
            before_items=None
            if quote or (kind == 3 and binding(g).native_layout == 3):
                from workshop_undo import purchase_state
                try:
                    before_items = purchase_state(r, g, chosen)
                except WorkshopUnavailable:
                    if quote:
                        raise
            if quote:
                if before_items is None:
                    raise WorkshopUnavailable('尚未读到交易前的库存，未提交订单。')
                if (g.read_ptr(player+0xF0)!=wallet or state['coins']!=quote['coins'] or
                        g.wallet_currency(wallet,0)!=quote['coins']):
                    raise WorkshopUnavailable('君主的金币余额已变化，请刷新购物清单。')
                if bool(g.core.Core_GetCheat(2))!=quote['free']:
                    raise WorkshopUnavailable('免费消费状态已变化，请刷新购物清单。')
            r.check_scene();receipt=(C.c_uint64*6)()
            status=g.core.Core_RemoteCommerce((C.c_uint64*24)(*payload),receipt)
            result={'action':action,'target':chosen,'status':status,'token':int(receipt[0]),'scope':scene,
                'before':C.c_int64(receipt[2]).value,'after':C.c_int64(receipt[3]).value,'stage':int(receipt[4]),
                'free':bool(receipt[5]),'player':state['player_number']}
            if before_items is not None:
                result.update(payer=player, payer_native=payload[1])
            LOG.info('[REMOTE_COMMERCE] %s',result)
            record_receipt(g,'remote_commerce',result)
            if status==0 and receipt[0]:
                self.pending=result
                self._pending_rack=before_items
                return result
            if status<=0:raise WorkshopUnavailable(ERRORS.get(status,'交易未提交；请保持地图运行后刷新'))
            self._record_rack_receipt(result,before_items)
            return result

    def _record_rack_receipt(self,result,before_items):
        if before_items is None:
            return
        from workshop_undo import remember_purchase
        try:
            result['rack_confirmed']=bool(remember_purchase(self,result,before_items))
        except WorkshopUnavailable:
            result['rack_confirmed']=False
            LOG.info('[REMOTE_COMMERCE] rack identity not confirmed; no refund receipt')

    def resolve_pending(self):
        if not self.pending:raise WorkshopUnavailable('游戏连接已变化，交易未确认；请核对余额与库存，勿重复点击')
        with self.game._workshop_lock,self.lock:
            result=self.pending;receipt=(C.c_uint64*6)()
            status=self.game.core.Core_GetRemoteCommerceResult(result['token'],receipt)
            if status==0:return None
            self.pending=None;result.update(status=status,before=C.c_int64(receipt[2]).value,
                after=C.c_int64(receipt[3]).value,stage=int(receipt[4]),free=bool(receipt[5]))
            record_receipt(self.game,'remote_commerce_confirmation',result)
            if status<=0:raise WorkshopUnavailable(ERRORS.get(status,'交易结果未确认，请核对余额与库存'))
            before_items=getattr(self,'_pending_rack',None)
            self._pending_rack=None
            self._record_rack_receipt(result,before_items)
            return result
