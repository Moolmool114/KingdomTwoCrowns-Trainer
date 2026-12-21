"""Small action/status helpers; never run an unbounded scan in the HUD loop."""
from game_compatibility import invoke_game, write_slot
from map_site_catalog import native_site
from feature_memory import SaveIdentityReader
import struct

TECH_LABELS={0:'木器',1:'木器',2:'石器',3:'铁器'}
TECH_COMMANDS={0:'TECH_NONE',1:'TECH_NONE',2:'TECH_STONE',3:'TECH_IRON'}

def read_controls(runtime):
    g=runtime.game;scope=g.scene_identity();result={'scope':scope,'speed':None,'age':None,'age_label':'待检测'}
    if not scope:return result
    try:result['speed']=runtime._status_speed_cache if hasattr(runtime,'_status_speed_cache') else runtime.get_float(0x2E37C10)
    except Exception:pass
    try:
        reader=getattr(g,'_save_identity_reader',None)
        if reader is None:
            reader=getattr(runtime,'_controls_identity',None)
            if reader is None:reader=runtime._controls_identity=SaveIdentityReader(g)
        reader.sample();campaign=getattr(reader,'campaign',0)
        if campaign and runtime.class_name(campaign)=='CampaignSaveData':
            offset=runtime.fields(campaign).get('furthestUnlockedTech')
            age=g.read_int(campaign+offset) if offset is not None else None
            if age in TECH_LABELS:result.update(age=age,age_label=TECH_LABELS[age])
    except Exception:pass
    return result if scope==g.scene_identity() else dict(scope=None,speed=None,age=None,age_label='待检测')

class CloudVisibility:
    """Honor the debug switch for instantiated clouds whose prefab opted out."""
    def __init__(self,runtime):self.runtime=runtime;self.records={};self.scope=None;self.owned=False;self.original=False

    def apply(self,desired):
        r=self.runtime;g=r.game
        if not desired:
            count=self.restore();self.owned=False;self.scope=None
            return count
        scope=g.scene_identity()
        same_scope=self.owned and scope==self.scope
        if same_scope:return len(self.records)
        if not same_scope:self.restore();self.scope=scope
        if not scope:return 0
        klass=r.resolve_class_slot(0x3FEF3E8, 'CloudController') if hasattr(r, 'resolve_class_slot') else r.ptr(write_slot(g, 0x3FEF3E8))
        if r.text(r.ptr(klass+0x10))!='CloudController':raise RuntimeError('云雾类型尚未确认')
        managed_type=r.api('il2cpp_type_get_object',r.api('il2cpp_class_get_type',klass))
        objects=r.array(invoke_game(r, 0x2E1DC30,managed_type))
        site=native_site(g,scope[3]);scene=site[1] if site else None
        for obj in objects[:128]:
            if r.class_name(obj)!='CloudController':continue
            identity=native_site(g,obj)
            if not identity or identity[1]!=scene:continue
            fields=r.fields(obj);offset=fields.get('canBeDisabledByDebugSwitch')
            if offset is None:continue
            value=g.read_byte(obj+offset)
            if value not in (0,1):continue
            native=g.read_ptr(obj+0x10)
            previous=self.records.get(obj)
            if not previous or previous[:2]!=(native,offset):self.records[obj]=(native,offset,value)
            self.owned=True
            if value==0:
                g.write_byte(obj+offset,1)
                if g.read_byte(obj+offset)!=1:raise RuntimeError('云雾对象未能切换')
        self.owned=True
        return len(self.records)

    def restore(self):
        g=self.runtime.game;count=0
        for obj,(native,offset,original) in tuple(self.records.items()):
            reader=getattr(g,'read_mem',None)
            if callable(reader):
                raw=reader(obj+0x10,8)
                identity=struct.unpack('<Q',raw)[0] if raw is not None and len(raw)==8 else None
            else:identity=g.read_ptr(obj+0x10)
            if identity is None:continue
            if identity!=native:
                self.records.pop(obj,None);continue
            if callable(reader):
                raw=reader(obj+offset,1);current=raw[0] if raw is not None and len(raw)==1 else None
            else:current=g.read_byte(obj+offset)
            if current is None:continue
            if current==1:
                g.write_byte(obj+offset,original)
                if callable(reader):
                    raw=reader(obj+offset,1);actual=raw[0] if raw is not None and len(raw)==1 else None
                else:actual=g.read_byte(obj+offset)
                if actual!=original:continue
                count+=1
            self.records.pop(obj,None)
        if self.records:raise RuntimeError('云雾恢复尚未完成')
        return count

    def close(self):
        if not self.owned:return
        self.restore()
        r=self.runtime;address=r.static_switch_address('VIS_DISABLE_FOG')
        if r.game.read_byte(address)==1:
            r.game.write_byte(address,int(self.original))
            if r.game.read_byte(address)!=int(self.original):raise RuntimeError('云雾开关恢复尚未完成')
        self.owned=False;self.scope=None
