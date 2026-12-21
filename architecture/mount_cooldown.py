"""Supplement base readiness hooks for abilities with inlined cooldown checks."""
import math,struct,time,threading
from workshop_runtime import WorkshopUnavailable

class MountCooldowns:
    def __init__(self,game):
        self.game=game;self.enabled=False;self.process=None;self.records={};self.due=0.
        self.lock=threading.RLock()
        self.metrics={'passes':0,'writes':0}

    def _process(self):return (self.game.pid,getattr(self.game,'_process_generation',0))

    def _identity(self,obj):
        raw=self.game.read_mem(obj,24)
        if raw is None or len(raw)!=24:raise WorkshopUnavailable('坐骑技能状态尚未读取')
        return struct.unpack_from('<Q',raw)[0],struct.unpack_from('<Q',raw,16)[0]

    def _restore(self,keep=()):
        if self.process!=self._process():self.records.clear();return
        for obj,row in tuple(self.records.items()):
            if obj in keep:continue
            if self._identity(obj)==row['identity']:
                raw=self.game.read_mem(obj+0x2C,4)
                if raw is None:raise WorkshopUnavailable('坐骑冷却恢复待确认')
                if raw==b'\0'*4 and row['original']!=raw:
                    if not self.game.write_mem(obj+0x2C,row['original']) or self.game.read_mem(obj+0x2C,4)!=row['original']:
                        raise WorkshopUnavailable('坐骑冷却恢复待确认')
                    self.metrics['writes']+=1
            self.records.pop(obj,None)

    def refresh(self,now=None):
        with self.lock:return self._refresh(now)

    def _refresh(self,now=None):
        if not self.enabled:return
        now=time.monotonic() if now is None else now
        if now<self.due:return
        self.due=now+.5;g=self.game
        if not g.is_gameplay_ready():return
        if self.process!=self._process():self.records.clear();self.process=self._process()
        r=g._get_workshop_runtime();r.refresh_scene();scope=g.scene_identity()
        if not scope:return
        targets=[]
        for off in (0x80,0x88):
            player=g.read_ptr(scope[1]+off)
            if not player or g.read_mem(player+0x220,1)!=b'\1':continue
            native=g.read_ptr(player+0x10);go=g.read_ptr(native+0x20) if native else 0
            if not go or g.read_mem(go+0x47,1)!=b'\1':continue
            steed=g.read_ptr(player+0x1B8)
            if not steed:continue
            if r.fields(steed).get('steedAbilities')!=0x400:raise WorkshopUnavailable('坐骑技能列表尚未适配')
            array=g.read_ptr(steed+0x400)
            if not array:continue
            count=g.read_int(array+0x18)
            if not 0<=count<=32:raise WorkshopUnavailable('坐骑技能列表尚未读取')
            raw=g.read_mem(array+0x20,count*8) if count else b''
            if raw is None or len(raw)!=count*8:raise WorkshopUnavailable('坐骑技能列表尚未读取')
            for obj, in struct.iter_unpack('<Q',raw):
                if not obj or not g.read_ptr(obj+16):continue
                fields=r.fields(obj)
                if any(fields.get(k)!=v for k,v in {'_cooldown':0x2C,'_steed':0x38,'_rider':0x40,'_nextActivationTime':0x54}.items()):
                    raise WorkshopUnavailable('坐骑技能冷却结构尚未适配')
                if g.read_ptr(obj+0x38)!=steed or g.read_ptr(obj+0x40)!=player:continue
                targets.append(obj)
        if scope!=g.scene_identity():raise WorkshopUnavailable('地图已变化')
        self._restore(targets)
        for obj in dict.fromkeys(targets):
            identity=self._identity(obj);raw=g.read_mem(obj+0x2C,4);row=self.records.get(obj)
            if row and row['identity']!=identity:self.records.pop(obj);row=None
            if row is None:
                if raw is None or len(raw)!=4:raise WorkshopUnavailable('坐骑冷却尚未读取')
                value=struct.unpack('<f',raw)[0]
                if not math.isfinite(value) or not 0<=value<=86400:raise WorkshopUnavailable('坐骑冷却数值未验证')
                row=dict(identity=identity,original=raw);self.records[obj]=row
                # Clear a running deadline once; never change active state,
                # ghost holders, summon lifespan, stamina or animation flags.
                if not g.write_float(obj+0x54,0.) or g.read_mem(obj+0x54,4)!=b'\0'*4:
                    raise WorkshopUnavailable('坐骑冷却计时待确认')
            elif raw not in (row['original'],b'\0'*4):raise WorkshopUnavailable('坐骑冷却已变化')
            if raw!=b'\0'*4:
                if not g.write_mem(obj+0x2C,b'\0'*4) or g.read_mem(obj+0x2C,4)!=b'\0'*4:
                    raise WorkshopUnavailable('坐骑冷却设置待确认')
                self.metrics['writes']+=1
        self.error=None;self.metrics['passes']+=1

    def set_enabled(self,enabled):
        with self.lock:
            if enabled:
                self.enabled=True;self.due=0.;self.refresh()
            else:self._restore();self.enabled=False
            return True

    def close(self):return self.set_enabled(False)


def set_mount_cooldown(game,enabled):
    service=getattr(game,'_mount_cooldown',None)
    if service is None:service=game._mount_cooldown=MountCooldowns(game)
    with service.lock:
        if not enabled:
            service.close()
            return bool(game.core.Core_SetCheat(20,0))
        try:
            service.set_enabled(True)
            if game.core.Core_SetCheat(20,1):return True
        except Exception:
            service.close();raise
        service.close();return False
