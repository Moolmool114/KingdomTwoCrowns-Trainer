"""Owned local-player payment interval; native payment and prices stay intact."""
import logging,math,struct
from game_compatibility import binding, game_switch, known_function, matches_contract
from workshop_runtime import WorkshopUnavailable
from rule_runtime import RuleBindings
from map_site_catalog import native_site

FACTOR=4.
LABEL='快速投币'
PAYMENT=(0x70EB00, 2544, '3fc3fb7cde40ec1a28c81aa718212c49732f922cab2f9bcffa42bbf68f575415')
LOG=logging.getLogger('KingdomTrainer')

class QuickPay:
    def __init__(self,game):
        self.game=game;self.enabled=False;self.records={};self.process=None
        self.runtime=None;self.verified=None;self.writes=0

    def _process(self):return (self.game.pid,getattr(self.game,'_process_generation',0))

    def _identity(self,obj):
        g=self.game
        return (g.read_ptr(obj),g.read_ptr(obj+16))

    def _restore(self,keep=()):
        g=self.game
        if not self.records:return
        if self.process!=self._process():self.records.clear();return
        for obj,row in tuple(self.records.items()):
            if obj in keep:continue
            raw=g.read_mem(obj+row['offset'],4) if self._identity(obj)==row['identity'] else None
            if raw==row['written']:
                if not g.write_mem(obj+row['offset'],row['original']):raise WorkshopUnavailable('投币间隔恢复失败，请保持游戏连接后重试')
                self.writes+=1
            self.records.pop(obj,None)

    def refresh(self):
        g=self.game
        if not self.enabled or not binding(g).classic_writes or not g.is_gameplay_ready():return
        process=self._process()
        if self.process!=process:
            self.records.clear();self.process=process;self.runtime=None;self.verified=None
        scope=g.scene_identity()
        if not scope:return
        r=self.runtime or g._get_workshop_runtime();self.runtime=r;r.refresh_scene()
        players=[g.read_ptr(scope[1]+off) for off in (0x80,0x88)]
        locals_=[]
        for obj in players:
            if not obj or r.class_name(obj)!='Player' or not g.read_byte(obj+0x220):continue
            identity=native_site(g,obj)
            if identity:locals_.append(obj)
        if not locals_:raise WorkshopUnavailable('未找到本机控制的君主')
        self._restore(locals_)
        for obj in locals_:
            klass=g.read_ptr(obj);key=(process,klass)
            if self.verified!=key:
                b=RuleBindings(g)
                info=b.method_info(klass,'UpdatePayState',3,parameters=('System.Boolean',)*3,owner=('','Player'),returns=('code',1))
                rva,size,digest=PAYMENT;address=r.ptr(info);body=g.read_mem(address,size)
                if address!=known_function(g, g.module_base, rva) or not matches_contract(g,body,digest):
                    raise WorkshopUnavailable('投币流程入口未验证或已被其他模组修改')
                if r.fields(obj).get('timeBetweenCoins')!=0x40:raise WorkshopUnavailable('投币间隔结构未适配')
                self.verified=key
            identity=self._identity(obj);raw=g.read_mem(obj+0x40,4)
            row=self.records.get(obj)
            if row and row['identity']!=identity:self.records.pop(obj);row=None
            if row:
                if raw not in (row['written'],row['original']):raise WorkshopUnavailable('投币间隔被其他组件修改，未覆盖')
            else:
                if raw is None or len(raw)!=4:raise WorkshopUnavailable('投币间隔未读取')
                value=struct.unpack('<f',raw)[0]
                if not math.isfinite(value) or not .03<=value<=4.:raise WorkshopUnavailable('投币间隔超出已验证范围')
                row=dict(identity=identity,offset=0x40,original=raw,written=struct.pack('<f',max(.025,value/FACTOR)))
                self.records[obj]=row
            if scope!=g.scene_identity():raise WorkshopUnavailable('地图已变化，快速投币设置已取消')
            if raw!=row['written']:
                if not g.write_mem(obj+0x40,row['written']):raise WorkshopUnavailable('投币间隔设置失败')
                self.writes+=1

    def set_enabled(self,enabled):
        if not binding(self.game).classic_writes:
            process=self._process()
            if enabled or (self.enabled and self.process==process):
                if game_switch(self.game,'fast_coins',enabled) is not enabled:
                    raise WorkshopUnavailable('投币间隔未确认，请在单人地图中重试')
            self.process=process if enabled else None
            self.enabled=enabled
            return dict(enabled=enabled,count=int(enabled),factor=4)
        if enabled:
            self.enabled=True
            try:self.refresh()
            except Exception:
                self._restore();self.enabled=False;raise
            if not self.records:
                self.enabled=False;raise WorkshopUnavailable('请先进入可操控地图')
        else:
            self._restore();self.enabled=False
        LOG.info('[QUICK_PAY] enabled=%s local_players=%s factor=4 writes=%s',self.enabled,len(self.records),self.writes)
        try:
            diary=getattr(self.game,'_runtime_diagnostics',None)
            if diary:diary.event('quick_pay',enabled=self.enabled,local_players=len(self.records),factor=4)
        except Exception:pass
        return dict(enabled=self.enabled,count=len(self.records),factor=4)

    def observed(self):
        if not self.enabled:return False
        if self.process!=self._process():return False
        if not binding(self.game).classic_writes:return game_switch(self.game,'fast_coins')
        if not self.records:return None
        for obj,row in self.records.items():
            if self._identity(obj)!=row['identity'] or self.game.read_mem(obj+row['offset'],4)!=row['written']:return None
        return True

    def close(self):return self.set_enabled(False)
