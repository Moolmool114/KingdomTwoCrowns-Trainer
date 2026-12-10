"""Owned coin-only CurrencyConfig toggle; no object scan or periodic work."""
import struct
from game_compatibility import binding, game_switch
from workshop_runtime import WorkshopUnavailable


class CoinsStayDry:
    def __init__(self,game):
        self.game=game;self.enabled=False;self.record=None
        self.native_process=None

    def set_enabled(self,enabled):
        g=self.game
        rules=binding(g)
        process=(g.pid,getattr(g,'_process_generation',0))
        if not rules.classic_writes:
            if enabled or self.native_process==process:
                if game_switch(g,'coins_stay_dry',enabled) is not enabled:
                    raise WorkshopUnavailable('金币落水设置未确认，请在单人地图中重试')
            self.native_process=process if enabled else None
            self.enabled=enabled
            return dict(enabled=enabled,count=int(enabled))
        if self.native_process is not None:
            self.native_process=None
            self.enabled=False
        if not enabled:
            if self.record:
                obj,klass,native,old,identity=self.record
                if (g.pid,getattr(g,'_process_generation',0))==identity and g.read_ptr(obj)==klass and g.read_ptr(obj+16)==native:
                    actual=g.read_mem(obj+0x50,1)
                    if actual not in (old,b'\0'):raise WorkshopUnavailable('金币落水设置已变化')
                    if actual!=old and (not g.write_mem(obj+0x50,old) or g.read_mem(obj+0x50,1)!=old):
                        raise WorkshopUnavailable('金币落水设置恢复未完成')
            self.record=None;self.enabled=False
            return dict(enabled=False,count=0)
        if self.enabled:
            actual=self.observed()
            if actual is True:return dict(enabled=True,count=1)
            if actual is None:raise WorkshopUnavailable('金币落水状态未读取')
            self.set_enabled(False)
        r=g._get_workshop_runtime();r.refresh_scene()
        manager=g.read_ptr(g.get_managers_inst()+0x50)
        if r.class_name(manager)!='CurrencyManager' or r.fields(manager).get('_currencyMapping')!=0x20:
            raise WorkshopUnavailable('货币配置尚未就绪')
        items=g.read_ptr(manager+0x20);count=g.read_int(items+0x18);array=g.read_ptr(items+0x10)
        if not array or not 0<count<=32:raise WorkshopUnavailable('货币配置尚未就绪')
        raw=g.read_mem(array+0x20,count*16)
        if raw is None or len(raw)!=count*16:raise WorkshopUnavailable('货币配置尚未读取')
        configs=[obj for kind,obj in struct.iter_unpack('<i4xQ',raw) if kind==0]
        if len(configs)!=1:raise WorkshopUnavailable('金币配置不唯一')
        obj=configs[0];fields=r.fields(obj)
        if r.class_name(obj)!='CurrencyConfig' or fields.get('CurrencyType')!=0x18 or fields.get('CanDropInWater')!=0x50 or g.read_int(obj+0x18)!=0:
            raise WorkshopUnavailable('金币落水配置未验证')
        old=g.read_mem(obj+0x50,1)
        if old not in (b'\0',b'\1'):raise WorkshopUnavailable('金币落水状态未读取')
        r.check_scene();self.record=(obj,g.read_ptr(obj),g.read_ptr(obj+16),old,(g.pid,getattr(g,'_process_generation',0)))
        if old!=b'\0' and (not g.write_mem(obj+0x50,b'\0') or g.read_mem(obj+0x50,1)!=b'\0'):
            self.enabled=True
            raise WorkshopUnavailable('金币落水设置待确认')
        self.enabled=True
        return dict(enabled=True,count=1)

    def close(self):return self.set_enabled(False)

    def observed(self):
        if not self.enabled:return False
        if self.native_process is not None:
            process=(self.game.pid,getattr(self.game,'_process_generation',0))
            return game_switch(self.game,'coins_stay_dry') if self.native_process==process else False
        obj,klass,native,_,identity=self.record
        if (self.game.pid,getattr(self.game,'_process_generation',0))!=identity:return False
        if self.game.read_ptr(obj)!=klass or self.game.read_ptr(obj+16)!=native:return None
        value=self.game.read_mem(obj+0x50,1)
        return value==b'\0' if value in (b'\0',b'\1') else None
