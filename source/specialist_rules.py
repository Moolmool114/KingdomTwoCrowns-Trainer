"""Two independent switches sharing a single, owned combat call-site gate."""
import struct
from rule_runtime import create_gate,qwords
from rule_gates_generated import SPECIALIST_GATE
from workshop_runtime import WorkshopUnavailable

SLOTS={'ninja_durability':8,'berserker_durability':16}

class SpecialistRules:
    def __init__(self,bindings,component_query):
        self.bindings=bindings;self.component_query=component_query;self.patch=None

    def prepare(self):
        if self.patch is not None:return self.patch
        b=self.bindings
        b.contract('specialist_hp')
        shape=b.class_fields(b.klass('Damageable'))
        expected={'useHitPoints':0x58,'_hitPoints':0x104,'<isDead>k__BackingField':0x109}
        if any(shape.get(name)!=offset for name,offset in expected.items()):
            raise WorkshopUnavailable('兵种耐久结构尚未验证')
        query,info=self.component_query()
        context=qwords(0,0,0,query,info,b.managed_type('Enemy'),b.managed_type('Ninja'),b.managed_type('Berserker'))
        self.patch=create_gate(b,'specialist_hp',SPECIALIST_GATE,
                               (0x13579BDF2468ACE0,0x2468ACE013579BDF),context)
        return self.patch

    def set(self,key,on):
        slot=SLOTS[key];patch=self.prepare() if on else self.patch
        if patch is None:return
        b=self.bindings
        original=b.game.read_mem(patch.context+slot,8)
        if original not in (qwords(0),qwords(1)):raise WorkshopUnavailable('兵种耐久状态尚未读取')
        b.write(patch.context+slot,qwords(int(on)))
        try:
            flags=b.game.read_mem(patch.context+8,16)
            if flags is None or len(flags)!=16:raise WorkshopUnavailable('兵种耐久状态尚未读取')
            if any(struct.unpack('<QQ',flags)):
                if not patch.enabled or patch.observed() is not True:patch.enable()
            else:patch.disable()
        except Exception:
            b.write(patch.context+slot,original)
            # A failed first installation must not leave an active role behind.
            if original==qwords(0) and b.game.read_mem(patch.context+8,16)==qwords(0,0):patch.disable()
            raise

    def observe(self):
        if self.patch is None:return {key:False for key in SLOTS}
        active=self.patch.observed()
        if active is not True:return {key:active for key in SLOTS}
        raw=self.bindings.game.read_mem(self.patch.context+8,16)
        if raw is None or len(raw)!=16:return {key:None for key in SLOTS}
        flags=struct.unpack('<QQ',raw)
        return {key:bool(value) if value in (0,1) else None for key,value in zip(SLOTS,flags)}
