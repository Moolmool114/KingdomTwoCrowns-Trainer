"""Explicit, scene-bound native ruin transition for ordinary walls/archer towers.

No background work, save decoding, Unity Destroy, refund or building relocation.
The native game releases guard slots, updates defenses and replaces persistence.
"""
from game_compatibility import invoke_game, known_function, matches_contract
import json
import logging
import math
import re
import time

from advisor_reader import number,job_collection
from entity_hud import attached_components
from map_site_catalog import native_site,resolve_site
from rule_runtime import RuleBindings
from workshop_runtime import WorkshopUnavailable

ENTRY='IDestructiblePlayerStructure.DestroyPlayerStructure'
CONTRACTS={
 'Wall':((0x8A5D50,32,'66a3ef0a61761a47a4c5351682fc4dd094345d2d00a11a89e6bc4fbb258938c0'),
         (0x8A5100,1232,'1d38ec26b51af793756d55b0f9b3ffe4a0629d31024573d6d1c523538679563c')),
 'Tower':((0x863910,16,'68cf85f14af48bbf3b34236107789eca4d6dc7fee780acc16dcf6ecdaf17e70a'),
          (0x863400,1088,'6826a673ed68d91537f49932fc342b1f36af0d573014692ac24f9b88df334c0c')),
 'Kingdom':((0x6004B0,96,'c0ec27f4115452b1e907a518ac94fabae407f0459ff5ea6528b6ce074b8a5b59'),
            (0x600510,192,'6fdaecf0ae27327771394acd10d0ecd1f4e9845b4ae1b2ae88de840495984a79')),
}

def scope(game):
    return (game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0),
            getattr(game,'_feature_epoch',0),game.scene_identity())

def ordinary_prefab(kind,name):
    # Exact ordinary tier family; biome suffixes are allowed, role conversions
    # still need both native classification and component checks below.
    if kind not in ('Wall','Tower') or not isinstance(name,str):return False
    if any(word in name.lower() for word in ('horn','baker','bread','mead','knight','ballista','fire','stable','berserk','castle','rubble','wreck')):return False
    return re.fullmatch(kind+r'[1-9](?:_[A-Za-z0-9]+)*\(Clone\)',name,re.I) is not None

def verify_contract(game,rows):
    for rva,size,digest in rows:
        raw=game.read_mem(known_function(game, game.module_base, rva), size)
        if not matches_contract(game,raw,digest):
            raise WorkshopUnavailable('拆除入口未适配或已被其他模组修改')

def record_demolition(game,stage,target,*,native_returned=None,effect_verified=None,error=None,**details):
    """A building event, never a remote-shop currency receipt. No raw pointers."""
    try:
        data=dict(stage=stage,kind=target['kind'],level=target['level'],x=target['x'],
            native_returned=native_returned,effect_verified=effect_verified,
            scene_generation=getattr(game,'_scene_generation',0),error=str(error or '')[:240])
        data.update({key:value for key,value in details.items() if key in
            ('native_status','native_stage','error_type','submitted','pending_count')})
    except Exception:return
    # Each evidence sink is independent: a damaged diary must not hide the log.
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary:diary.event('building_demolition',**data)
    except Exception:pass
    try:logging.getLogger('KingdomTrainer').info('[BUILDING_DEMOLITION] %s',json.dumps(data,ensure_ascii=False,separators=(',',':')))
    except Exception:pass

class BuildingDemolition:
    def __init__(self,game):
        self.game=game;self.attempted=set();self.confirmed=set();self.attempt_scope=None

    def _environment(self):
        g=self.game
        if not g.is_gameplay_ready():raise WorkshopUnavailable('请先进入可操控的地图')
        token=scope(g)
        if not token[-1]:raise WorkshopUnavailable('地图正在切换')
        r=g._get_workshop_runtime();r.refresh_scene()
        kingdom=g.read_ptr(g.get_managers_inst()+0x58)
        identity=native_site(g,kingdom)
        if not identity or r.class_name(kingdom)!='Kingdom':raise WorkshopUnavailable('王国尚未就绪')
        # First candidate is intentionally single player. Native destruction
        # has a network path, but its player-to-player behavior is not certified.
        from kingdom_info import collection
        players_field=r.fields(kingdom).get('_activePlayers')
        players=collection(g,r,g.read_ptr(kingdom+players_field),8) if players_field else None
        if players is None or len(players)!=1:raise WorkshopUnavailable('建筑拆除目前仅支持单人地图')
        return r,kingdom,identity[1],token

    def _registries(self,r,kingdom):
        g=self.game;shape=r.fields(kingdom);result={}
        for kind,key in (('Wall','_walls'),('Tower','_towers')):
            offset=shape.get(key)
            if not isinstance(offset,int):raise WorkshopUnavailable('建筑登记表未适配')
            values=job_collection(g,r,g.read_ptr(kingdom+offset),512)
            if values is None:raise WorkshopUnavailable('建筑登记正在变化，请稍后刷新')
            result[kind]=frozenset(values)
        return result

    def _inspect(self,r,obj,kind,scene,*,construction_pending=False):
        g=self.game
        def site():
            return native_site(g,obj,False) if construction_pending else native_site(g,obj)
        identity=site()
        if not identity or identity[1]!=scene or r.class_name(obj)!=kind:return None
        if not ordinary_prefab(kind,identity[2]):return None
        components=attached_components(g,r,obj)
        if components.get(kind)!=obj or not {'Persistent','WorkableBuilding','ConstructionBuildingComponent','PayableUpgrade'}<=components.keys():return None
        if set(components)&{'Castle','Baker','Ballista','FireTower','Farmhouse','PayableHorn'}:return None
        label=resolve_site(kind,identity[2])
        if not label or label[0] not in ('城墙','箭塔'):return None
        level=number(g,r,obj,'level')
        if not isinstance(level,int) or not 1<=level<=9:return None
        construction=components['ConstructionBuildingComponent']
        total=number(g,r,construction,'_buildPoints');done=number(g,r,construction,'_currentBuildPoints','<f')
        if not isinstance(total,int) or total<=0 or not isinstance(done,(int,float)) or not math.isfinite(done):return None
        if construction_pending:
            if (not 0<=done<total or number(g,r,construction,'_hasStarted','<B')!=1 or
                    not g.read_ptr(construction+0x58)):return None
        elif done<total:
            return None
        damage=components.get('Damageable',0)
        if kind=='Wall':
            if number(g,r,obj,'destructionHandled','<B')!=0 or number(g,r,obj,'isHornUpgrade','<B')!=0:return None
            offset=r.fields(obj).get('wreckPrefab')
            if not offset or not g.read_ptr(obj+offset):return None
            hp=number(g,r,damage,'_hitPoints') if damage else None
            if not isinstance(hp,int) or hp<=0:return None
        x=g.get_transform_x(obj)
        if not isinstance(x,(int,float)) or not math.isfinite(x):return None
        native=g.read_ptr(obj+0x10);klass=g.read_ptr(obj)
        if site()!=identity or not native:return None
        return dict(obj=obj,native=native,klass=klass,go=identity[0],scene=scene,prefab=identity[2],
                    kind=kind,level=level,x=x,name=label[0]+f' Lv.{level}',damage=damage)

    def snapshot(self):
        r,kingdom,scene,token=self._environment();registries=self._registries(r,kingdom)
        rows=[]
        for kind,objects in registries.items():
            for obj in sorted(objects):
                row=self._inspect(r,obj,kind,scene)
                if row:rows.append(row)
        if scope(self.game)!=token:raise WorkshopUnavailable('地图已变化，请重新刷新建筑')
        # Explicit refresh may offer a rebuilt pooled actor again, but never
        # unlock a dispatch whose previous outcome is still uncertain.
        if self.attempt_scope!=token:self.attempt_scope=token;self.attempted.clear();self.confirmed.clear()
        self.attempted.difference_update(self.confirmed);self.confirmed.clear()
        return dict(scope=token,rows=tuple(sorted(rows,key=lambda row:row['x'])))

    def demolish(self,target,token):
        g=self.game
        if scope(g)!=token:raise WorkshopUnavailable('地图已变化，请重新选择建筑')
        r,kingdom,scene,current=self._environment()
        if current!=token:raise WorkshopUnavailable('地图已变化，请重新选择建筑')
        if self.attempt_scope!=token:self.attempt_scope=token;self.attempted.clear();self.confirmed.clear()
        key=(target['obj'],target['native'],target['klass'],target['level'])
        if key in self.attempted:raise WorkshopUnavailable('该建筑已提交过拆除，请核对游戏；不会重复执行')
        registries=self._registries(r,kingdom)
        if target.get('kind') not in registries or target['obj'] not in registries[target['kind']]:raise WorkshopUnavailable('建筑已失效')
        actual=self._inspect(r,target['obj'],target['kind'],scene)
        if actual!=target:raise WorkshopUnavailable('建筑状态已变化，请刷新后重新选择')
        verify_contract(g,CONTRACTS[target['kind']]);verify_contract(g,CONTRACTS['Kingdom'])
        from basic_actions import WORLD_AUTH_RVA
        from game_native_contracts import world_authority_matches
        if not world_authority_matches(g):raise WorkshopUnavailable('世界权限入口未适配')
        if not invoke_game(r, WORLD_AUTH_RVA):raise WorkshopUnavailable('建筑拆除需要单人世界权限')
        b=RuleBindings(g)
        info=b.method_info(target['klass'],ENTRY,1,parameters=('System.Boolean',),owner=('',target['kind']),returns=('code',1))
        if r.ptr(info)!=known_function(g, g.module_base, CONTRACTS[target['kind']][0][0]):raise WorkshopUnavailable('拆除目标入口未验证')
        if scope(g)!=token or self._inspect(r,target['obj'],target['kind'],scene)!=target:raise WorkshopUnavailable('建筑或地图已变化，拆除已取消')
        # Mark before dispatch, so the existing wall scanner cannot mislabel
        # this exact actor's native transition as an enemy breach.
        marks=getattr(g,'_manual_demolitions',{})
        now=time.monotonic()
        marks={obj:row for obj,row in marks.items() if row['scope']==token[:3] and now<row['until']}
        if target['kind']=='Wall':marks[target['obj']]=dict(scope=token[:3],native=target['native'],klass=target['klass'],damage=target['damage'],until=now+10.)
        g._manual_demolitions=marks
        self.attempted.add(key)  # At most once even if the bridge later times out.
        returned=False
        record_demolition(g,'dispatch',target)
        try:
            # The 2.4.6 interface takes reset; false selects native ruins.
            r.managed_info(target['obj'],info,False)
            returned=True
            if scope(g)!=token:raise WorkshopUnavailable('拆除已提交，但地图已变化；请核对游戏，勿重复操作')
            remaining=self._registries(r,kingdom)[target['kind']]
            after=native_site(g,target['obj'])
            gone=target['obj'] not in remaining and (after is None or g.read_ptr(target['obj']+0x10)!=target['native'])
            if not gone and target['kind']=='Wall':gone=number(g,r,target['obj'],'destructionHandled','<B')==1
            if gone:self.confirmed.add(key)
            record_demolition(g,'confirmed' if gone else 'unconfirmed',target,native_returned=True,effect_verified=True if gone else None)
            return (True,'已拆除：'+target['name']+'；保留原生残骸／地基。') if gone else (False,'拆除已提交，结果暂未确认；请核对游戏，勿重复操作。')
        except Exception as error:
            record_demolition(g,'unconfirmed',target,native_returned=returned,effect_verified=None,error=error)
            raise

def is_manual_wall_destruction(game,obj,previous):
    record=getattr(game,'_manual_demolitions',{}).get(obj)
    if not record:return False
    return (record['scope']==(game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0)) and
        time.monotonic()<record['until'] and record['native']==previous.get('native') and
        record['klass']==previous.get('class') and record['damage']==previous.get('damageable'))
