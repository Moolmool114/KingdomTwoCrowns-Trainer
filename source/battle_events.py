"""Bounded consumption of committed native battle observations."""
from collections import OrderedDict
import copy
import ctypes
from functools import lru_cache
import re
import time

from battle_facts import ROLE_LABELS,finite

EVENT_SIZE=256
SCHEMA=1
MAX_BATCH=512
MAX_CONTEXTS=1024
MAX_CHILDREN=48
MAX_PENDING_CHILDREN=2048
MAX_TOTAL=1000000000
KINDS={1:'hit_begin',2:'demote',3:'death',4:'item_drop',5:'currency_drop',
       6:'projectile',7:'captured',8:'hit_end',9:'enemy_loot',10:'grab_begin',11:'grab_end'}
GROUPS=('harmed','demoted','dead','captured','damage','equipment_dropped','currency_dropped','projectiles','looted')
ITEM_LABELS={'bow':'弓','hammer':'锤','scythe':'农具','pike':'长矛','shield':'盾',
    'armor':'骑士装备','ninja':'忍具','bread':'面包','oil':'油桶','bomb':'炸弹','other':'其他装备'}
PROJECTILE_LABELS={'oil':'油桶','stone':'石弹','fire_jar':'火罐','fire':'火焰弹','other':'其他投射物'}
CURRENCY_LABELS={'coin':'金币','gem':'宝石'}
GROUP_LABELS={'harmed':'受击次数','demoted':'受击退职','dead':'阵亡','captured':'被掳',
    'damage':'承受伤害','equipment_dropped':'掉落装备','currency_dropped':'受击掉币',
    'projectiles':'投射消耗','looted':'被夺物资'}
LOOT_LABELS=dict(ITEM_LABELS,coin='金币',gem='宝石',crown='皇冠',other='其他物资')


class NativeEvent(ctypes.LittleEndianStructure):
    _fields_=[('seq',ctypes.c_uint64),('epoch',ctypes.c_uint64),('cause_hit_seq',ctypes.c_uint64),
        ('tsc',ctypes.c_uint64),('actor',ctypes.c_uint64),('actor_native',ctypes.c_uint64),
        ('actor_class',ctypes.c_uint64),('other',ctypes.c_uint64),('other_native',ctypes.c_uint64),
        ('other_class',ctypes.c_uint64),('source_go',ctypes.c_uint64),('kind',ctypes.c_uint32),
        ('amount',ctypes.c_int32),('flags',ctypes.c_uint32),('thread_id',ctypes.c_uint32),
        ('actor_name',ctypes.c_char*48),('other_name',ctypes.c_char*48),('source_name',ctypes.c_char*48),
        ('x',ctypes.c_float),('y',ctypes.c_float)]

assert ctypes.sizeof(NativeEvent)==EVENT_SIZE


def event_dict(record):
    result={name:getattr(record,name) for name,_ in NativeEvent._fields_}
    for name in ('actor_name','other_name','source_name'):
        result[name]=result[name].split(b'\0',1)[0].decode('utf-8',errors='replace')
    return result


def _name(value):
    return re.sub(r'[^a-z0-9]','',str(value).lower().replace('(clone)',''))[:160]


@lru_cache(maxsize=256)
def hostile_name(value):
    name=_name(value)
    return any(token in name for token in ('greed','troll','enemy','infected'))


@lru_cache(maxsize=256)
def role_name(value):
    name=_name(value)
    if any(token in name for token in ('greed','troll','enemy','infected','ghost')):return None
    for tokens,role in ((('berserk','berzerk'),'berserker'),(('pikeman','pikesman'),'pikeman'),
        (('javelinthrower',),'javelin_thrower'),
        (('ninja',),'ninja'),(('archer',),'archer'),(('worker','builder'),'worker'),
        (('farmer',),'farmer'),(('squire',),'knight'),(('knight',),'knight'),
        (('beggar','vagrant'),'beggar'),(('hermit',),'hermit'),(('banker',),'banker'),
        (('merchant',),'merchant'),(('stablekeeper',),'stableKeeper'),
        (('peasant','citizen'),'citizen')):
        if any(token in name for token in tokens):return role
    return None


@lru_cache(maxsize=256)
def item_kind(value):
    name=_name(value)
    for tokens,key in ((('oil','barrel'),'oil'),(('hammer',),'hammer'),(('scythe','hoe'),'scythe'),
        (('bow',),'bow'),(('pike','spear'),'pike'),(('shield',),'shield'),(('armor','armour'),'armor'),
        (('ninja','shuriken'),'ninja'),(('bread','cake'),'bread'),(('bomb',),'bomb')):
        if any(token in name for token in tokens):return key
    return 'other'


@lru_cache(maxsize=256)
def projectile_kind(value):
    name=_name(value)
    if 'oil' in name or 'barrel' in name:return 'oil'
    if 'firejar' in name:return 'fire_jar'
    if 'fire' in name:return 'fire'
    if 'boulder' in name or 'stone' in name or 'rock' in name:return 'stone'
    return 'other'


def empty_totals():return {key:{} for key in GROUPS}


def _keys(group):
    return ROLE_LABELS if group in ('harmed','demoted','dead','captured','damage') else (
        ITEM_LABELS if group=='equipment_dropped' else CURRENCY_LABELS if group=='currency_dropped' else
        LOOT_LABELS if group=='looted' else PROJECTILE_LABELS)


def clean_totals(values):
    if not isinstance(values,dict):return {}
    result={}
    for group in GROUPS:
        source=values.get(group)
        if not isinstance(source,dict):continue
        result[group]={key:value for key,value in source.items() if key in _keys(group) and
            isinstance(value,int) and not isinstance(value,bool) and 0<=value<=MAX_TOTAL}
    return result


class BattleEvents:
    def __init__(self):
        self.epoch=None;self.sequence=0;self.totals=empty_totals()
        self.hits=OrderedDict();self.captures=OrderedDict();self.replaced=OrderedDict();self.captured=OrderedDict()
        self.grabs=OrderedDict()
        self.pending_children=0
        self.diagnostics=dict(gaps=0,lost=0,contexts_lost=0,unclassified_items=0,invalid=0,capture_drops_untracked=0)

    def _add(self,group,key,amount=1):
        if key not in _keys(group):return
        data=self.totals[group];data[key]=min(MAX_TOTAL,data.get(key,0)+max(0,min(MAX_TOTAL,amount)))

    def _role(self,event,hints,other=False):
        prefix='other' if other else 'actor'
        if 'ghost' in _name(event.get(prefix+'_name','')):return None
        if hostile_name(event.get(prefix+'_name','')):return None
        identity=event.get(prefix+'_native')
        role=hints.get(identity)
        if role in ROLE_LABELS:return role
        # Captured prefab names survive pooling and identify the old profession.
        return role_name(event.get(prefix+'_name',''))

    def _prune(self):
        while len(self.hits)>MAX_CONTEXTS:
            _,hit=self.hits.popitem(last=False);self.pending_children-=len(hit['children']);self.diagnostics['contexts_lost']+=1
        while len(self.captures)>MAX_CONTEXTS:self.captures.popitem(last=False)
        while self.captures and self.sequence-next(iter(self.captures.values()))['seq']>256:self.captures.popitem(last=False)
        while len(self.replaced)>MAX_CONTEXTS:self.replaced.popitem(last=False)
        while len(self.captured)>MAX_CONTEXTS:self.captured.popitem(last=False)
        while self.grabs and (len(self.grabs)>MAX_CONTEXTS or self.sequence-next(iter(self.grabs.values()))['seq']>256):
            _,grab=self.grabs.popitem(last=False);self.pending_children-=len(grab['children']);self.diagnostics['contexts_lost']+=1
        # An unmatched callback cannot remain pending indefinitely.
        while self.hits and self.sequence-next(iter(self.hits))>16384:
            _,hit=self.hits.popitem(last=False);self.pending_children-=len(hit['children']);self.diagnostics['contexts_lost']+=1

    def consume(self,events,epoch,*,lost=0,hints=None):
        if not isinstance(epoch,int) or not 0<epoch<2**64:return
        if self.epoch!=epoch:self.__init__();self.epoch=epoch
        if isinstance(lost,int):self.diagnostics['lost']=max(self.diagnostics['lost'],max(0,lost))
        hints=hints or {}
        for event in events[:MAX_BATCH*4]:
            if not isinstance(event,dict):continue
            seq=event.get('seq');kind=event.get('kind');flags=event.get('flags',0)
            if (not isinstance(seq,int) or isinstance(seq,bool) or seq<=0 or event.get('epoch')!=epoch or
                not isinstance(flags,int) or kind not in KINDS):
                self.diagnostics['invalid']+=1;continue
            if seq<=self.sequence:continue
            if seq>self.sequence+1:self.diagnostics['gaps']+=seq-self.sequence-1
            self.sequence=seq
            amount=event.get('amount',0)
            if not isinstance(amount,int) or isinstance(amount,bool) or not 0<=amount<=MAX_TOTAL:
                self.diagnostics['invalid']+=1;continue
            role=self._role(event,hints)
            cause=event.get('cause_hit_seq')
            if kind==2 and flags&32 and not flags&256:
                old=event.get('actor_native');new=event.get('other_native')
                chain=self.captures.pop(old,None)
                if new and (role or chain):self.captures[new]=chain or dict(role=role,demoted=role not in ('beggar','citizen'),seq=seq)
            if kind in (1,10):
                self.replaced.pop(event.get('actor_native'),None)
                self.captured.pop(event.get('actor_native'),None)
                self.captures.pop(event.get('actor_native'),None)
                self.hits[seq]=dict(event=event,role=role,children=[])
            elif kind==11:
                hit=self.hits.pop(cause,None)
                if hit:
                    valid=(hit['event']['kind']==10 and flags&16 and flags&256 and
                        event.get('actor_native')==hit['event'].get('actor_native') and event.get('other_native'))
                    if valid:
                        key=event['actor_native'];old=self.grabs.pop(key,None)
                        if old:self.pending_children-=len(old['children'])
                        self.grabs[key]=dict(hit,seq=seq,other_native=event['other_native'])
                    else:
                        self.pending_children-=len(hit['children']);self.diagnostics['contexts_lost']+=1
            elif kind==8:
                hit=self.hits.pop(cause,None)
                if hit:self.pending_children-=len(hit['children'])
                if hit and hit['event']['kind']==1 and flags&16 and event.get('actor_native')==hit['event'].get('actor_native'):
                    if hit['role']:
                        self._add('harmed',hit['role'])
                        self._add('damage',hit['role'],hit['event'].get('amount',0))
                    for child,child_role in hit['children']:self._commit(child,child_role)
            elif kind in (2,4,5) and flags&1:
                hit=self.hits.get(cause)
                if hit:
                    if len(hit['children'])<MAX_CHILDREN and self.pending_children<MAX_PENDING_CHILDREN:
                        hit['children'].append((event,role or hit['role']));self.pending_children+=1
                    else:self.diagnostics['contexts_lost']+=1
                else:self.diagnostics['contexts_lost']+=1
            elif kind==2 and flags&32:
                self._replacement(event)
            elif kind==7 and flags&16 and flags&64:
                grab=self.grabs.pop(event.get('actor_native'),None)
                if grab:self.pending_children-=len(grab['children'])
                tracked=bool(grab and grab['other_native']==event.get('other_native'))
                chain=self.captures.pop(event.get('other_native'),None) or self.captures.pop(event.get('actor_native'),None)
                if chain and seq-chain['seq']>256:chain=None
                if tracked:
                    role=grab['role'] or role
                    if role and any(child['kind']==2 for child,_ in grab['children']):self._add('demoted',role)
                    for child,child_role in grab['children']:
                        if child['kind'] in (4,5):self._commit(child,child_role or role)
                        elif child['kind']==2:self._replacement(child)
                elif chain:
                    role=chain['role']
                    if chain['demoted']:self._add('demoted',role)
                if role:self._add('captured',role)
                if event.get('actor_native'):self.captured[event['actor_native']]=seq
                if event.get('other_native'):self.captured[event['other_native']]=seq
                if not tracked:self.diagnostics['capture_drops_untracked']+=1
            elif flags&16 and kind in (3,6):self._commit(event,role)
            elif kind==9 and flags&16 and flags&64:
                name=_name(event.get('actor_name',''))
                currency=(flags>>16)&255
                key={0:'coin',1:'gem'}.get(currency)
                if key is None:key='gem' if 'gem' in name else 'coin' if 'coin' in name else 'crown' if 'crown' in name else item_kind(name)
                self._add('looted',key,amount)
                if key=='other':self.diagnostics['unclassified_items']+=amount
            self._prune()

    def _commit(self,event,role):
        kind=event['kind'];amount=event.get('amount',1)
        if kind==2 and role:
            if not event.get('flags',0)&32:self._add('demoted',role)
            self._replacement(event)
        elif kind==3 and role:
            native=event.get('actor_native');cause=event.get('cause_hit_seq',0)
            replacement=self.replaced.get(native)
            # The callback can replace a professional by a live peasant before
            # Damageable marks the obsolete professional object dead.
            if replacement and (not cause or cause==replacement['cause']):return
            if native in self.captured:return
            self._add('dead',role)
        elif kind==4 and role:
            key=item_kind(event.get('other_name',''))
            self._add('equipment_dropped',key,amount)
            if key=='other':self.diagnostics['unclassified_items']+=amount
        elif kind==5 and role:
            key={0:'coin',1:'gem'}.get((event.get('flags',0)>>16)&255)
            if key:self._add('currency_dropped',key,amount)
        elif kind==6:self._add('projectiles',projectile_kind(event.get('other_name','')),amount)

    def _replacement(self,event):
        old=event.get('actor_native');new=event.get('other_native')
        if old and new and old!=new:
            self.replaced[old]=dict(seq=event['seq'],cause=event.get('cause_hit_seq',0),new=new)

    def snapshot(self,now=None):
        return dict(verified=self.epoch is not None,at=time.monotonic() if now is None else now,
            epoch=self.epoch,sequence=self.sequence,totals=copy.deepcopy(self.totals),
            coverage=dict(self.diagnostics,pending=len(self.hits)))


class BattleObserverReader:
    """One bounded ring drain per second on the optional information worker."""
    def __init__(self):
        self.scope=None;self.epoch=0;self.due=0.;self.core=None;self.accumulator=BattleEvents();self.latest=None
        self._last_epoch=0
        self.metrics=dict(drains=0,events=0,last_ms=0.,state='off',last_code=0)

    def close(self):
        stopped=True
        if self.core is not None and self.epoch:
            try:
                code=self.core.Core_BattleObserverConfigure(0,self.epoch)
                stopped=code>0;self.metrics['last_code']=int(code)
            except (AttributeError,RuntimeError,OSError,ValueError):stopped=False
        self.scope=None;self.core=None;self.epoch=0;self.latest=None
        self.accumulator=BattleEvents()
        self.metrics['state']='off' if stopped else 'stop_failed'
        return stopped

    def read(self,game,now=None):
        now=time.monotonic() if now is None else now
        if getattr(game,'_battle_observation_requested',False) is not True:
            self.close();return None
        from game_compatibility import binding
        profile = binding(game)
        if not profile.classic_writes or (profile.native_layout == 3 and profile.native_attach_layout not in (4, 5, 6, 7)):
            self.close()
            self.metrics['state'] = 'unavailable'
            return None
        core=getattr(game,'core',None)
        if core is None or not hasattr(core,'Core_BattleObserverConfigure') or not hasattr(core,'Core_BattleObserverDrain'):
            self.metrics['state']='unavailable';return None
        scope=(getattr(game,'pid',None),getattr(game,'module_base',None),getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
        if now<self.due and self.scope==scope:return self.latest
        self.due=now+1.;started=time.perf_counter()
        try:
            core.Core_BattleObserverConfigure.argtypes=[ctypes.c_int,ctypes.c_uint64]
            core.Core_BattleObserverConfigure.restype=ctypes.c_int
            core.Core_BattleObserverDrain.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.POINTER(ctypes.c_uint64),ctypes.c_int]
            core.Core_BattleObserverDrain.restype=ctypes.c_int
            if self.scope!=scope:
                self.close();self.core=core;self.scope=scope
                # Two scope changes can occur within the same Windows clock tick.
                self.epoch=max(self._last_epoch+1,time.monotonic_ns())
                self._last_epoch=self.epoch
                self.accumulator=BattleEvents()
                code=core.Core_BattleObserverConfigure(1,self.epoch);self.metrics['last_code']=int(code)
                if code<=0:self.scope=None;self.metrics['state']='unavailable';return None
            events=[];lost=0
            for _ in range(4):
                batch=(NativeEvent*MAX_BATCH)();info=(ctypes.c_uint64*8)()
                code=core.Core_BattleObserverDrain(batch,MAX_BATCH,info,8)
                self.metrics['last_code']=int(code)
                if code<0 or info[0]!=SCHEMA or info[1]!=self.epoch or not 0<=info[6]<=MAX_BATCH or not info[7]:
                    self.latest=None;self.metrics['state']='error';return None
                count=int(info[6]);lost=max(lost,int(info[3]));events.extend(event_dict(batch[i]) for i in range(count))
                self.metrics['drains']+=1
                if count<MAX_BATCH:break
            hints={}
            for key,value in list(getattr(game,'_npc_component_roles',{}).items())[:2048]:
                if (isinstance(key,tuple) and len(key)==2 and isinstance(value,tuple) and len(value)==2 and
                    finite(value[0]) and 0<=now-value[0]<=3 and value[1] in ROLE_LABELS):hints[key[1]]=value[1]
            self.accumulator.consume(events,self.epoch,lost=lost,hints=hints)
            self.latest=self.accumulator.snapshot(now)
            self.metrics['state']='gaps' if any(self.latest['coverage'].get(k) for k in ('gaps','lost','contexts_lost')) else 'ready'
            self.metrics['events']+=len(events);self.metrics['last_ms']=(time.perf_counter()-started)*1000
            return self.latest
        except (AttributeError,RuntimeError,OSError,TypeError,ValueError,OverflowError):
            self.latest=None;self.metrics['state']='error';return None


def event_values(snapshot,now):
    if (not isinstance(snapshot,dict) or snapshot.get('verified') is not True or not finite(snapshot.get('at')) or
        not 0<=now-snapshot['at']<=3 or not isinstance(snapshot.get('epoch'),int)):return None
    return dict(epoch=snapshot['epoch'],totals=clean_totals(snapshot.get('totals')),
        coverage=clean_coverage(snapshot.get('coverage')))


def clean_coverage(value):
    if not isinstance(value,dict):return {}
    return {key:number for key,number in value.items() if key in ('gaps','lost','contexts_lost','unclassified_items','invalid','pending','observer_restarted','late_start','capture_drops_untracked') and
        isinstance(number,int) and not isinstance(number,bool) and 0<=number<=MAX_TOTAL}


def clean_battle_events(value):
    if not isinstance(value,dict):return {}
    result=clean_totals(value)
    result['coverage']=clean_coverage(value.get('coverage'))
    return result
