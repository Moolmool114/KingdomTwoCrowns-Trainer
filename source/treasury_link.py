"""Conservative single-player treasury transfers, committed on Unity's thread."""
from game_compatibility import hud_slot, invoke_game
import ctypes as C
import time
import struct
from wallet_audit import CURRENCIES
from map_site_catalog import native_site
from rule_runtime import RuleBindings
from workshop_runtime import WorkshopUnavailable

CONFLICTS = ('free_spend',)

class TreasuryLink:
    def __init__(self, game):
        self.game = game
        self.scene = None
        self.bank = self.bank_native = 0
        self.next_tick = 0
        self.cursor = 0
        self.status = '已关闭'
        self.overflow_blocked = False
        self.empty_since = None
        self.recovery_until = 0
        self.retry_at = 0
        self.retry_delay = 3
        game.core.Core_SetTreasuryOverflowContext.argtypes = [C.POINTER(C.c_uint64)]
        game.core.Core_SetTreasuryOverflowContext.restype = C.c_int
        game.core.Core_GetTreasuryOverflowTotal.argtypes = []
        game.core.Core_GetTreasuryOverflowTotal.restype = C.c_uint64
        self.stored_overflow = game.core.Core_GetTreasuryOverflowTotal()
        game.core.Core_GetPurseOverflowCount.argtypes = []
        game.core.Core_GetPurseOverflowCount.restype = C.c_int
        self.overflow_count = game.core.Core_GetPurseOverflowCount()
        game.core.Core_TransferTreasury.argtypes = [C.POINTER(C.c_uint64), C.POINTER(C.c_uint64)]
        game.core.Core_TransferTreasury.restype = C.c_int

    def find_bank(self, runtime, *, preview=False):
        g = self.game
        runtime.refresh_scene()
        scene = g.scene_identity()
        if scene == self.scene and self.bank and g.read_ptr(self.bank+0x10) == self.bank_native:
            g._scene_banker = self.bank
            return self.bank
        self.scene, self.bank, self.bank_native = scene, 0, 0
        if not preview:
            g.core.Core_SetTreasuryOverflowContext(None)
        self.stored_overflow = g.core.Core_GetTreasuryOverflowTotal()
        self.overflow_blocked = False
        self.empty_since = None
        self.recovery_until = 0
        self.retry_at = 0
        self.retry_delay = 3
        self.overflow_count = g.core.Core_GetPurseOverflowCount()
        if invoke_game(runtime, 0x662880):
            raise WorkshopUnavailable('国库互通目前仅支持单人地图，双人时暂停')
        player = native_site(g, scene[3])
        if not player:
            raise WorkshopUnavailable('地图尚未就绪')

        def scene_banker(candidates):
            for candidate in candidates:
                if not candidate or runtime.class_name(candidate) != 'Banker':
                    continue
                identity = native_site(g, candidate, require_active=False)
                if not identity or identity[1] != player[1]:
                    continue
                fields = runtime.fields(candidate)
                if fields.get('_stashedCoins') != 0xB0 or fields.get('_wallet') != 0x78:
                    raise WorkshopUnavailable('当前游戏版本的国库结构不受支持')
                return candidate
            return 0

        offset = runtime.fields(scene[1]).get('banker')
        registered = g.read_ptr(scene[1] + offset) if offset is not None else 0
        bank = scene_banker((registered,))
        if not bank:
            # Type indices move. Check the class name and constrain the result to this scene.
            bindings = RuleBindings(g)
            bindings.runtime.refresh_scene()
            klass = bindings.klass('Banker')
            kind = runtime.api('il2cpp_type_get_object', runtime.api('il2cpp_class_get_type', klass))
            bank = scene_banker(runtime.array(invoke_game(runtime, 0x2E1DC30, kind))) if kind else 0
        runtime.check_scene()
        native = g.read_ptr(bank + 0x10) if bank else 0
        if not native:
            raise WorkshopUnavailable('本岛尚无税官和国库；建立国库后再开启')
        self.bank, self.bank_native = bank, native
        g._scene_banker = bank
        return self.bank

    def entry(self, wallet):
        g = self.game
        amounts = g.read_ptr(wallet+0x60)
        mapping = g.read_ptr(amounts+0x30)
        entries = g.read_ptr(mapping+0x18)
        count = g.read_int(mapping+0x20)
        if not entries or not 0 < count <= 128:
            return None
        for index in range(count):
            entry = entries+0x20+index*16
            if g.read_int(entry) >= 0 and g.read_int(entry+8) == 0:
                return mapping, entries, entry
        return None

    def map_amount(self, amounts, currency):
        values=self.map_values(amounts)
        return None if values is None else values.get(currency,0)

    def map_values(self, amounts):
        g = self.game
        if not amounts:return None
        mapping = g.read_ptr(amounts+0x30)
        if not mapping:return None
        read=getattr(g,'read_mem',None)
        if callable(read):
            header=read(mapping+0x18,12)
            if header is None or len(header)!=12:return None
            entries,count=struct.unpack('<Qi',header)
        else:
            entries = g.read_ptr(mapping+0x18)
            count = g.read_int(mapping+0x20)
        if not 0 <= count <= 128:
            return None
        if count == 0:
            return {}
        if not entries:
            return None
        raw=read(entries+0x20,count*16) if callable(read) else None
        if callable(read) and (raw is None or len(raw)!=count*16):return None
        values={}
        for index in range(count):
            slot = entries+0x20+index*16
            hashed,_,kind,value=struct.unpack_from('<4i',raw,index*16) if raw is not None else (g.read_int(slot),0,g.read_int(slot+8),g.read_int(slot+12))
            if hashed<0:continue
            if not 0<=kind<len(CURRENCIES) or not 0<=value<=99999999 or kind in values:return None
            values[kind]=value
        return values

    def other_purse_units(self,wallet):
        g=self.game;bag=g.read_ptr(wallet+0x70)
        if not bag:return None
        current=self.map_values(g.read_ptr(bag+0x70));pending=self.map_values(g.read_ptr(bag+0x78))
        if current is None or pending is None:return None
        units=sum(value for kind,value in current.items() if kind>1)+sum(value for kind,value in pending.items() if kind!=0)
        self.purse_evidence=dict(getattr(self,'purse_evidence',{}),other_resource_units=units)
        return units

    def purse_empty(self, wallet, coins, gems):
        if coins != 0 or gems is None or gems < 0:
            return False
        g = self.game
        bag = g.read_ptr(wallet+0x70)
        if not bag or not g.read_ptr(bag+0x10):
            return False
        objects = g.read_ptr(bag+0x60)
        if not objects:
            return False
        count, array = g.read_int(objects+0x18), g.read_ptr(objects+0x10)
        if not 0 <= count <= 128 or (count and not array):
            return False
        for index in range(count):
            icon = g.read_ptr(array+0x20+index*8)
            if not icon or g.read_int(icon+0x30) != 1:
                return False  # a physical coin or unknown icon is still present
        return all(self.map_amount(g.read_ptr(bag+offset),0) == 0 for offset in (0x70,0x78))

    def purse_settled(self, wallet, coins, gems):
        """Retry only when bag presentation has caught up, without requiring zero coins."""
        evidence=dict(coins=coins,gems=gems)
        def reject(reason):
            self.purse_evidence=dict(evidence,settled=False,reason=reason)
            return False
        if coins is None or gems is None or not 0<=coins<10 or not 0<=gems<=128:return reject('balance_not_ready_or_not_low')
        g=self.game;bag=g.read_ptr(wallet+0x70)
        if not bag or not g.read_ptr(bag+0x10):return reject('bag_not_ready')
        objects=g.read_ptr(bag+0x60)
        if not objects:return reject('icon_list_not_ready')
        read=getattr(g,'read_mem',None)
        if callable(read):
            header=read(objects+0x10,12)
            if header is None or len(header)!=12:return reject('icon_list_unreadable')
            array,count=struct.unpack('<Qi',header)
        else:count,array=g.read_int(objects+0x18),g.read_ptr(objects+0x10)
        if not 0<=count<=128 or (count and not array):return reject('icon_list_invalid')
        evidence['physical_count']=count
        pointers=read(array+0x20,count*8) if callable(read) and count else None
        if callable(read) and count and (pointers is None or len(pointers)!=count*8):return reject('icon_list_unreadable')
        actual=[0]*len(CURRENCIES)
        for index in range(count):
            icon=struct.unpack_from('<Q',pointers,index*8)[0] if pointers is not None else g.read_ptr(array+0x20+index*8)
            if not icon:return reject('icon_not_ready')
            if callable(read):
                raw=read(icon+0x30,4)
                if raw is None or len(raw)!=4:return reject('icon_currency_unreadable')
                kind=struct.unpack('<i',raw)[0]
            else:kind=g.read_int(icon+0x30)
            if not 0<=kind<len(actual):
                evidence['unknown_currency']=kind
                return reject('unknown_currency')
            actual[kind]+=1
        current,pending=g.read_ptr(bag+0x70),g.read_ptr(bag+0x78)
        displayed,waiting=self.map_values(current),self.map_values(pending)
        evidence['physical_currencies']={CURRENCIES[i]:n for i,n in enumerate(actual) if n}
        if displayed is None or waiting is None:return reject('presentation_balances_unreadable')
        evidence['pending_currencies']={CURRENCIES[i]:n for i,n in waiting.items() if n}
        stable=actual[:2]==[coins,gems] and all(
            displayed.get(currency,0)==amount and waiting.get(currency,0)==0
            for currency,amount in enumerate(actual))
        self.purse_evidence=dict(evidence,settled=stable,reason='settled' if stable else 'presentation_not_settled')
        return stable

    def transfer(self, runtime, owner, wallet, mode, target, *, physical_limit=0):
        g = self.game
        item = self.entry(wallet)
        if not item or not self.bank:
            return 0
        runtime.check_scene()
        values = (self.bank,self.bank_native,wallet,g.read_ptr(wallet+0x10),*item,
                  owner,g.read_ptr(owner+0x10),mode | (target<<32))
        payload = (C.c_uint64*10)(*values)
        moved = C.c_uint64()
        transfer = g.core.Core_TransferTreasury
        if physical_limit:
            native = getattr(g.core, 'Core_StorePhysicalPurseOverflow', None)
            if native is None or mode != 2:
                raise WorkshopUnavailable('当前核心尚未提供实体钱袋转存。')
            native.argtypes = [C.POINTER(C.c_uint64), C.c_uint32, C.POINTER(C.c_uint64)]
            native.restype = C.c_int
        elif mode == 2:
            transfer = g.core.Core_StoreCapacityOverflow
            transfer.argtypes = [C.POINTER(C.c_uint64),C.POINTER(C.c_uint64)]
            transfer.restype = C.c_int
        elif mode == 3:
            transfer = g.core.Core_ReturnCapacityOverflow
            transfer.argtypes = [C.POINTER(C.c_uint64),C.POINTER(C.c_uint64)]
            transfer.restype = C.c_int
        result = native(payload, physical_limit, C.byref(moved)) if physical_limit else transfer(payload,C.byref(moved))
        if result != 1:
            runtime.record_failure('treasury_transfer', result)
            raise WorkshopUnavailable('国库存取已暂停：场景变化、游戏暂停或金币功能冲突')
        return moved.value

    def tick(self, runtime, states):
        if time.monotonic() < self.next_tick:
            return
        self.next_tick = time.monotonic()+.35
        if any(states.get(key) for key in CONFLICTS):
            self.game.core.Core_SetTreasuryOverflowContext(None)
            self.status = '金币功能冲突，暂停存取'
            return
        g = self.game
        try:
            self.find_bank(runtime)
        except Exception:
            g.core.Core_SetTreasuryOverflowContext(None)
            raise
        overflow = g.core.Core_GetPurseOverflowCount()
        if overflow != self.overflow_count:
            self.overflow_blocked = True
            self.empty_since = None
            self.recovery_until = 0
            self.retry_at = time.monotonic()+self.retry_delay
            self.retry_delay = min(30,self.retry_delay*2)
        self.overflow_count = overflow
        if invoke_game(runtime, 0x662880):
            g.core.Core_SetTreasuryOverflowContext(None)
            self.status = '双人模式，暂停国库存取'
            return
        fields = g.read_ptr(g.read_ptr(hud_slot(g, 0x3FF6940))+0xB8)
        if fields and g.read_byte(fields):
            g.core.Core_SetTreasuryOverflowContext(None)
            self.status = '原生无限金币开启，暂停国库存取'
            return
        bank_before = g.read_int(self.bank+0xB0)
        kingdom, player = self.scene[1], self.scene[3]
        player_wallet = g.read_ptr(player+0xF0)
        coop_offset=runtime.fields(self.scene[0]).get('COOP_ENABLED')
        if coop_offset is None:
            g.core.Core_SetTreasuryOverflowContext(None)
            raise WorkshopUnavailable('无法确认单人状态，国库互通已暂停')
        coop_fields=g.read_ptr(g.read_ptr(self.scene[0])+0xB8)
        context = (C.c_uint64*9)(self.bank,self.bank_native,player,g.read_ptr(player+0x10),
                                player_wallet,g.read_ptr(player_wallet+0x10),self.scene[0],kingdom,coop_fields+coop_offset)
        if not g.core.Core_SetTreasuryOverflowContext(context):
            raise WorkshopUnavailable('钱袋溢出回存暂未就绪；本次国库互通暂停')
        total = g.core.Core_GetTreasuryOverflowTotal()
        overflow_deposit = max(0,total-self.stored_overflow)
        self.stored_overflow = total
        characters = g.read_ptr(kingdom+0x1F8)
        slots = g.read_ptr(characters+0x18)
        count = g.read_int(characters+0x24)
        deposited, withdrawn = overflow_deposit, 0
        # Bounded round-robin keeps large armies from monopolizing the bridge.
        if slots and 0 < count < 4096:
            for _ in range(min(count,24)):
                index = self.cursor % count
                self.cursor += 1
                slot = slots+0x20+index*16
                if g.read_int(slot) < 0:
                    continue
                character = g.read_ptr(slot+8)
                native = g.read_ptr(character+0x10)
                if not native or g.read_byte(character+0x44):
                    continue  # coin armour remains untouched
                go = g.read_ptr(native+0x20)
                role = g.npc_role(character,go)
                if role not in ('citizen','worker','archer','farmer','pikeman','javelin_thrower','ninja'):
                    continue
                citizen_wallet = g.read_ptr(character+0x98)
                if (g.wallet_currency(citizen_wallet) or 0) > 1:
                    deposited += self.transfer(runtime,character,citizen_wallet,0,1)
        coins, gems = g.wallet_currency(player_wallet), g.wallet_currency(player_wallet,1)
        now = time.monotonic()
        if self.overflow_blocked:
            if self.purse_settled(player_wallet,coins,gems):
                if self.empty_since is None:
                    self.empty_since = now
                elif now-self.empty_since >= 1.5 and now >= self.retry_at:
                    self.overflow_blocked = False
                    self.recovery_until = now+2
                    self.empty_since = None
            else:
                self.empty_since = None
        if not self.overflow_blocked and coins is not None and gems is not None and coins < 10:
            other=self.other_purse_units(player_wallet)
            if other is None:
                self.status='钱袋显示正在更新，稍后补给'
                return (bank_before,deposited,0) if deposited else None
            target = min(10,max(0,35-gems-other),g.read_int(player_wallet+0x54))
            if now < self.recovery_until:
                target = min(target,coins+1)  # one coin even when a few coins remain
            else:
                target = min(target,coins+4)  # avoid a sudden burst into a obstructed purse
                self.retry_delay = 3
            if target > coins:
                withdrawn = self.transfer(runtime,player,player_wallet,1,target)
                if withdrawn:
                    runtime.managed(player_wallet,'ShowCurrencyBag')
        self.status = ('钱袋溢出，补币暂停；溢出金币自动入库，宝石按原规则处理。清理袋口后自动试补'
                       if self.overflow_blocked else '正在试补1枚金币；确认稳定后恢复补给'
                       if now < self.recovery_until else '居民余币与钱袋溢出金币入库；钱袋不足时按国库实际余额分批补给')
        if deposited or withdrawn:
            g._hud_stats_cache = None
            return bank_before,deposited,withdrawn
