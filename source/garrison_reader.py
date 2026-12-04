"""On-demand, bounded unit-to-wall assignment, independent of unused counters."""
import struct
import math
import time
from collections import deque

from advisor_reader import number, pointer, job_collection, ERRORS
from map_site_catalog import native_site
from pharaoh_campaign import active_island

BASE_CONTRACTS = {
    'guard': (0x603310, 304, 'f7380a66b520b575d14c8da39fd59761ef4fb1991136e71cd804c9c83db0185e'),
    'archer_guard': (0x4F9EE0, 176, '813c9dea429f76eff7922652c9840343f0fe277f78e5dc2912d96484641fc23a'),
    'pike_assign': (0x6FF5F0, 32, '06221440e83407e55773cd02a3e667a8443f7c328fde76bbc41cdee508915c42'),
    'knight_guard': (0x6310D0, 160, 'f142fe5d9637aa4aad5df5b5cc3d227320888e7d091183dfd39460686e0c3013'),
}
CONTRACTS = {**BASE_CONTRACTS,
    'javelin_assign': (0x5F7D40, 14, 'eb7f0cf56977f65547c44d3f09b0c6685eabe573a7b756c826164a7eb023c55a'),
    'javelin_guard': (0x5F4D90, 452, 'c4fc2708054e6c57f73e7f0f9e516d1b38e1e15d68276d4eb2dc6796b1522297'),
}
BASE_FIELDS = (('_archers','archers'),('_pikemen','pikemen'),('_knights','leaders'))
PHARAOH_FIELDS = (BASE_FIELDS[0],('_javelinThrowers','javelin_throwers'),BASE_FIELDS[2])


def roster_fields(game):
    profile = (getattr(game,'fingerprint_report',None) or {}).get('compatibility',{})
    if profile.get('rule_set') == 'game247' and active_island(game,game.scene_identity()) is not None:
        return PHARAOH_FIELDS
    return BASE_FIELDS


def roster_contracts(fields):
    if fields == PHARAOH_FIELDS:
        return ('guard','archer_guard','knight_guard','javelin_assign','javelin_guard')
    return BASE_CONTRACTS


def roster_items(game,runtime,obj):
    # Empty Mono HashSets may have no allocated slots. The older general reader
    # intentionally reports that shape as unknown; keep it unchanged elsewhere.
    if obj and runtime.class_name(obj)=='HashSet`1':
        version=number(game,runtime,obj,'_version')
        if version is not None and number(game,runtime,obj,'_count')==0 and number(game,runtime,obj,'_version')==version:
            return ()
    return job_collection(game,runtime,obj,2048)


def guard_roster(game,runtime,kingdom,fields):
    result=[]
    for field,role in fields:
        units=roster_items(game,runtime,pointer(game,runtime,kingdom,field))
        if units is None or len(result)+len(units)>2048:return None
        result.extend((role,obj) for obj in units)
    return tuple(result)


def target_game_object(game,runtime,obj):
    if not obj:return 0
    if runtime.class_name(obj)=='GameObject':return game.read_ptr(obj+0x10)
    identity=native_site(game,obj)
    return identity[0] if identity else 0


def guard_mapping(game,runtime,kingdom):
    sides=pointer(game,runtime,kingdom,'intactWall')
    mapping={side:target_game_object(game,runtime,pointer(game,runtime,sides,name))
             for side,name in ((-1,'left'),(1,'right'))}
    override=number(game,runtime,kingdom,'_hasOverrideGuardPosition','<B')
    if override==1:
        target=target_game_object(game,runtime,pointer(game,runtime,kingdom,'_overrideGuardWall'))
        return {-1:target,1:target}
    return mapping if override==0 else None


def assigned_target(game,runtime,obj,role,mapping):
    """Same native assignment rules as the R77 detail reader, shared per HUD roster."""
    fields=runtime.fields(obj)
    if role=='archers':
        names=('_guardSide','_guardDepth','_guardSlot','_knight','_currentFormation')
        if not all(n in fields for n in names):return None
        lo,hi=min(fields[n] for n in names),max(fields[n]+8 for n in names)
        if not 0x10<=lo<hi<0x3000 or hi-lo>512:return None
        raw=game.read_mem(obj+lo,hi-lo)
        if raw is None or len(raw)!=hi-lo:return None
        get=lambda name,fmt:struct.unpack_from(fmt,raw,fields[name]-lo)[0]
        if any(get(n,'<Q') for n in ('_guardSlot','_currentFormation')):return 0
        knight=get('_knight','<Q');side=get('_guardSide','<i')
        if knight:
            side=number(game,runtime,knight,'<side>k__BackingField')
            if (number(game,runtime,knight,'<isCharging>k__BackingField','<B')!=0 or
                pointer(game,runtime,knight,'_currentFormation') or
                number(game,runtime,knight,'summonedToBoat','<B')!=0):return 0
        return mapping.get(side,0) if knight or get('_guardDepth','<i')>=0 else 0
    if role=='pikemen':
        if fields.get('assignedGP')!=0x100:return None
        if pointer(game,runtime,obj,'_currentFormation'):return 0
        return target_game_object(game,runtime,game.read_ptr(obj+0x108))
    if role=='javelin_throwers':
        if (runtime.class_name(obj) != 'JavelinThrower' or fields.get('_guardSide') != 0x1C8 or
            fields.get('_guardDepth') != 0x1CC or fields.get('_currentFormation') != 0x1B0):
            return None
        raw=game.read_mem(obj+0x1C8,8)
        formation=number(game,runtime,obj,'_currentFormation','<Q')
        if not raw or len(raw)!=8 or formation is None:return None
        side,depth=struct.unpack('<ii',raw)
        return mapping.get(side,0) if not formation and depth>=0 else 0
    side=number(game,runtime,obj,'<side>k__BackingField')
    if side not in (-1,1):return None
    if (number(game,runtime,obj,'<isCharging>k__BackingField','<B')!=0 or
        number(game,runtime,obj,'summonedToBoat','<B')!=0 or
        pointer(game,runtime,obj,'_currentFormation')):return 0
    return mapping.get(side,0)


class WallCardRoster:
    """One sliced roster pass shared by the visible walls in both viewports."""
    def __init__(self):
        self.scope=self.pending=None
        self.latest={}
        self.due=self.observed=0.

    def roster(self,game,runtime,kingdom):
        return guard_roster(game,runtime,kingdom,roster_fields(game))

    def read(self,game,runtime,status,verified,now=None):
        now=time.monotonic() if now is None else now
        scope=(game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
        if scope!=self.scope:self.__init__();self.scope=scope
        visible={(row['uid'],row['_native']):row for row in status.get('on_screen_structures',())
                 if row.get('type')=='wall' and row.get('uid') and row.get('_native') and row.get('hp',0)>0}
        if not visible or status.get('_projection_pending'):
            self.pending=None;self.latest={};self.due=0.
            return {}
        fields=roster_fields(game)
        if not all(verified(key) for key in roster_contracts(fields)):
            self.pending=None;self.latest={}
            return {}
        if self.pending is None and now>=self.due:
            kingdom=game.read_ptr(game.get_managers_inst()+0x58)
            mapping=guard_mapping(game,runtime,kingdom)
            roster=self.roster(game,runtime,kingdom) if mapping is not None else None
            targets={}
            for key,row in tuple(visible.items())[:24]:
                obj,native=key
                identity=native_site(game,obj)
                if identity and game.read_ptr(obj+0x10)==native:
                    targets[identity[0]]=(key,identity,row['x'])
            self.due=now+1.
            if targets and roster is not None:
                roles=tuple(role for _,role in fields)
                self.pending=dict(kingdom=kingdom,mapping=mapping,started=now,targets=targets,
                                  signature=roster,units=deque(roster),unknown=set(),near_unknown=set(),
                                  counts={go:dict.fromkeys(roles,0) for go in targets},
                                  near={go:dict.fromkeys(roles,0) for go in targets})
        work=self.pending
        if work is not None:
            scene=next(iter(work['targets'].values()))[1][1]
            started=time.perf_counter()
            for _ in range(min(40,len(work['units']))):
                role,obj=work['units'].popleft()
                try:
                    identity=native_site(game,obj)
                    target=assigned_target(game,runtime,obj,role,work['mapping']) if identity and identity[1]==scene else None
                    if target is None:
                        work['unknown'].add(role)
                    elif target in work['targets']:
                        work['counts'][target][role]+=1
                        x=game.get_transform_x(obj)
                        if isinstance(x,(int,float)) and math.isfinite(x):
                            work['near'][target][role]+=abs(x-work['targets'][target][2])<=10
                        else:work['near_unknown'].add((target,role))
                except ERRORS:
                    work['unknown'].add(role)
                if time.perf_counter()-started>=.002:break
            if not work['units']:
                self.pending=None;self.due=now+2.
                result={}
                if (now-work['started']<=15. and guard_mapping(game,runtime,work['kingdom'])==work['mapping']
                        and self.roster(game,runtime,work['kingdom'])==work['signature']):
                    for go,(key,identity,_) in work['targets'].items():
                        if game.read_ptr(key[0]+0x10)!=key[1] or native_site(game,key[0])!=identity:continue
                        snapshot={}
                        for role,total in work['counts'][go].items():
                            snapshot[role]=total if role not in work['unknown'] else None
                            snapshot['near_'+role]=(work['near'][go][role] if role not in work['unknown']
                                                    and (go,role) not in work['near_unknown'] else None)
                        result[key]=snapshot
                self.latest=result;self.observed=now
            elif now-work['started']>15.:
                self.pending=None
        return {key:value for key,value in self.latest.items() if key in visible} if now-self.observed<=7. else {}


class FrontGarrison:
    """Two fronts share one bounded assignment pass; never scan each wall's army."""
    def __init__(self):
        self.scope=None;self.pending=None;self.latest=();self.due=0.;self.processed=0

    def read(self,game,runtime,status,verified,now=None):
        from map_discovery import known_x
        now=time.monotonic() if now is None else now
        scope=(game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
        if scope!=self.scope:self.__init__();self.scope=scope
        fields=roster_fields(game)
        roles=tuple(role for _,role in fields)
        if not all(verified(k) for k in roster_contracts(fields)):self.pending=None;self.latest=();return ()
        kingdom=game.read_ptr(game.get_managers_inst()+0x58)
        mapping=guard_mapping(game,runtime,kingdom)
        if mapping is None:self.pending=None;self.latest=();return ()
        sides=pointer(game,runtime,kingdom,'intactWall')
        front_mapping={code:target_game_object(game,runtime,pointer(game,runtime,sides,name))
                       for code,name in ((-1,'left'),(1,'right'))}
        # Discover only the two current front objects from their registration.
        nav=status.get('navigation') or {};ranges=nav.get('explored_ranges',())
        fronts=status.get('front_walls') or {};allowed={}
        for side,code in (('左侧',-1),('右侧',1)):
            wall=fronts.get(side) or {}
            if front_mapping.get(code) and known_x(wall.get('x'),ranges):allowed[side]=(front_mapping[code],wall['x'])
        if not allowed:self.pending=None;self.latest=();return ()
        key=tuple((s,*v) for s,v in allowed.items())
        if self.pending and self.pending['front_key']!=key:self.pending=None;self.latest=();self.due=0.
        if self.latest and getattr(self,'front_key',None)!=key:self.latest=();self.due=0.
        self.front_key=key
        if self.pending is None and now>=self.due:
            walls=roster_items(game,runtime,pointer(game,runtime,kingdom,'_walls'))
            targets={}
            for obj in walls or ():
                identity=native_site(game,obj)
                if identity and identity[0] in {v[0] for v in allowed.values()}:
                    x=game.get_transform_x(obj)
                    if isinstance(x,(int,float)) and math.isfinite(x):targets[identity[0]]=(obj,identity,x)
            if not all(go in targets and abs(targets[go][2]-x)<.1 for go,x in allowed.values()):
                self.latest=();return ()
            roster=guard_roster(game,runtime,kingdom,fields)
            if roster is None:self.latest=();return ()
            self.pending=dict(front_key=key,allowed=allowed,targets=targets,mapping=mapping,started=now,
                units=deque(roster),signature=roster,unknown=set(),near_unknown=set(),
                counts={go:dict.fromkeys(roles,0) for go in targets},
                near={go:dict.fromkeys(roles,0) for go in targets})
            self.processed=0
        work=self.pending
        if not work:return self.latest if now-getattr(self,'observed',now)<=8 else ()
        started=time.perf_counter()
        for _ in range(min(32,len(work['units']))):
            role,obj=work['units'].popleft();self.processed+=1
            try:
                identity=native_site(game,obj)
                if not identity or identity[1]!=next(iter(work['targets'].values()))[1][1]:
                    work['unknown'].add(role);continue
                target=assigned_target(game,runtime,obj,role,work['mapping'])
                if target is None:work['unknown'].add(role);continue
                if target in work['counts']:
                    work['counts'][target][role]+=1;x=game.get_transform_x(obj)
                    if isinstance(x,(int,float)) and math.isfinite(x):
                        if abs(x-work['targets'][target][2])<=10:work['near'][target][role]+=1
                    else:work['near_unknown'].add(role)
            except ERRORS:work['unknown'].add(role)
            finally:
                if time.perf_counter()-started>=.002:break
        if work['units']:
            # Keep a recent completed result stable while the next pass builds.
            return self.latest if self.latest and now-getattr(self,'observed',now)<=8 else tuple(
                dict(side=s,x=x,loading=True,**dict.fromkeys((*roles,*('near_'+r for r in roles)),None))
                for s,(go,x) in allowed.items())
        current=guard_roster(game,runtime,kingdom,fields)
        valid=(current==work['signature'] and guard_mapping(game,runtime,kingdom)==work['mapping'] and
               now-work['started']<=15 and all(native_site(game,o)==ident for o,ident,x in work['targets'].values()))
        rows=[]
        if valid:
            for side,(go,x) in allowed.items():
                row=dict(side=side,x=x,loading=False)
                for role in roles:
                    row[role]=work['counts'][go][role] if role not in work['unknown'] else None
                    row['near_'+role]=work['near'][go][role] if role not in work['unknown']|work['near_unknown'] else None
                rows.append(row)
        self.pending=None;self.latest=tuple(rows);self.observed=now;self.due=now+3.
        return self.latest


class GarrisonRoster:
    def __init__(self):
        self.pending = None
        self.scope = None
        self.latest = None
        self.due = 0.
        self.processed = 0

    def read(self, game, runtime, wall, wall_identity, verified, now=None):
        now = time.monotonic() if now is None else now
        scope = (getattr(game, 'pid', 0), getattr(game, '_process_generation', 0),
                 getattr(game, '_scene_generation', 0), wall, wall_identity)
        if scope != self.scope:
            self.scope = scope
            self.pending = self.latest = None
            self.due = 0.
        fields=roster_fields(game)
        roles=tuple(role for _,role in fields)
        empty = dict(loading=False,**dict.fromkeys((*roles,*('near_'+role for role in roles)),None))
        if not all(verified(key) for key in roster_contracts(fields)):
            return empty
        kingdom = game.read_ptr(game.get_managers_inst()+0x58)
        if now >= self.due and self.pending is None:
            mapping=guard_mapping(game,runtime,kingdom)
            roster=guard_roster(game,runtime,kingdom,fields) if mapping is not None else None
            if roster is None:return empty
            self.pending = dict(units=deque(roster), signature=roster, mapping=mapping, started=now,
                counts=dict.fromkeys(roles,0), near=dict.fromkeys(roles,0), unknown=set(),near_unknown=set())
            self.processed = 0
        work = self.pending
        if work is None:
            return dict(self.latest) if self.latest else empty
        wall_x = game.get_transform_x(wall)
        started = time.perf_counter()
        for _ in range(min(32, len(work['units']))):
            role, obj = work['units'].popleft()
            self.processed += 1
            try:
                identity = native_site(game, obj)
                if not identity or identity[1] != wall_identity[1]:
                    work['unknown'].add(role)
                    continue
                target=assigned_target(game,runtime,obj,role,work['mapping'])
                if target is None:
                    work['unknown'].add(role)
                    continue
                if target == wall_identity[0]:
                    work['counts'][role] += 1
                    x = game.get_transform_x(obj)
                    if isinstance(x, (int, float)) and math.isfinite(x) and isinstance(wall_x, (int, float)) and math.isfinite(wall_x):
                        if abs(x-wall_x) <= 10:work['near'][role] += 1
                    else:work['near_unknown'].add(role)
            except ERRORS:
                work['unknown'].add(role)
            finally:
                if time.perf_counter()-started >= .002:
                    break
        if work['units']:
            return dict(empty, loading=True)
        # Recheck roster membership before publishing a batch assembled over
        # several pulses; recruit/death/scene changes cannot create fake totals.
        current=guard_roster(game,runtime,kingdom,fields)
        result = dict(empty)
        if (current == work['signature'] and native_site(game, wall) == wall_identity and
            guard_mapping(game,runtime,kingdom)==work['mapping'] and now-work['started'] <= 15):
            for role in work['counts']:
                if role not in work['unknown']:
                    result[role] = work['counts'][role]
                    if role not in work['near_unknown']:result['near_'+role] = work['near'][role]
        self.pending = None
        self.latest = result
        self.due = now+3.
        return dict(result)
