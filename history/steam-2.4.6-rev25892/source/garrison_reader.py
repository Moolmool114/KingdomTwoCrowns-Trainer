"""On-demand, bounded unit-to-wall assignment, independent of unused counters."""
import struct
import math
import time
from collections import deque

from advisor_reader import number, pointer, job_collection, ERRORS
from map_site_catalog import native_site

CONTRACTS = {
    'guard': (0x603300, 304, 'dc26a8bfe97f7a650356f81c2148de3551662ee2f8d11060ffb6bd47f336c0a7'),
    'archer_guard': (0x4F9EE0, 176, '011f51ec544d2567e47cb3938526c1aeac777863f4c5f49ab215c9268e1712fe'),
    'pike_assign': (0x6FF2B0, 32, '06221440e83407e55773cd02a3e667a8443f7c328fde76bbc41cdee508915c42'),
    'knight_guard': (0x6310C0, 160, 'ce42a85bab0e5f3bb6c39e55ad49bf2d009163aa4f314f1e670261991a04a052'),
}


def roster_items(game,runtime,obj):
    # Empty Mono HashSets may have no allocated slots. The older general reader
    # intentionally reports that shape as unknown; keep it unchanged elsewhere.
    if obj and runtime.class_name(obj)=='HashSet`1':
        version=number(game,runtime,obj,'_version')
        if version is not None and number(game,runtime,obj,'_count')==0 and number(game,runtime,obj,'_version')==version:
            return ()
    return job_collection(game,runtime,obj,2048)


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
    side=number(game,runtime,obj,'<side>k__BackingField')
    if side not in (-1,1):return None
    if (number(game,runtime,obj,'<isCharging>k__BackingField','<B')!=0 or
        number(game,runtime,obj,'summonedToBoat','<B')!=0 or
        pointer(game,runtime,obj,'_currentFormation')):return 0
    return mapping.get(side,0)


class WallCardRoster:
    """One sliced roster pass shared by the visible walls in both viewports."""
    FIELDS=(('_archers','archers'),('_pikemen','pikemen'),('_knights','leaders'))

    def __init__(self):
        self.scope=self.pending=None
        self.latest={}
        self.due=self.observed=0.

    def roster(self,game,runtime,kingdom):
        result=[]
        for field,role in self.FIELDS:
            units=roster_items(game,runtime,pointer(game,runtime,kingdom,field))
            if units is None or len(result)+len(units)>2048:return None
            result.extend((role,obj) for obj in units)
        return tuple(result)

    def read(self,game,runtime,status,verified,now=None):
        now=time.monotonic() if now is None else now
        scope=(game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
        if scope!=self.scope:self.__init__();self.scope=scope
        visible={(row['uid'],row['_native']):row for row in status.get('on_screen_structures',())
                 if row.get('type')=='wall' and row.get('uid') and row.get('_native') and row.get('hp',0)>0}
        if not visible or status.get('_projection_pending'):
            self.pending=None;self.latest={};self.due=0.
            return {}
        if not all(verified(key) for key in CONTRACTS):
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
                roles=tuple(role for _,role in self.FIELDS)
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
    ROLES=('archers','pikemen','leaders')
    def __init__(self):
        self.scope=None;self.pending=None;self.latest=();self.due=0.;self.processed=0

    def read(self,game,runtime,status,verified,now=None):
        from map_discovery import known_x
        now=time.monotonic() if now is None else now
        scope=(game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
        if scope!=self.scope:self.__init__();self.scope=scope
        if not all(verified(k) for k in CONTRACTS):self.pending=None;self.latest=();return ()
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
            roster=[]
            for field,role in (('_archers','archers'),('_pikemen','pikemen'),('_knights','leaders')):
                values=roster_items(game,runtime,pointer(game,runtime,kingdom,field))
                if values is None or len(roster)+len(values)>2048:self.latest=();return ()
                roster.extend((role,obj) for obj in values)
            self.pending=dict(front_key=key,allowed=allowed,targets=targets,mapping=mapping,started=now,
                units=deque(roster),signature=tuple(roster),unknown=set(),near_unknown=set(),
                counts={go:dict.fromkeys(self.ROLES,0) for go in targets},
                near={go:dict.fromkeys(self.ROLES,0) for go in targets})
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
                dict(side=s,x=x,loading=True,**dict.fromkeys((*self.ROLES,*('near_'+r for r in self.ROLES)),None))
                for s,(go,x) in allowed.items())
        current=[]
        for field,role in (('_archers','archers'),('_pikemen','pikemen'),('_knights','leaders')):
            values=roster_items(game,runtime,pointer(game,runtime,kingdom,field))
            if values is None:self.pending=None;self.latest=();return ()
            current.extend((role,obj) for obj in values)
        valid=(tuple(current)==work['signature'] and guard_mapping(game,runtime,kingdom)==work['mapping'] and
               now-work['started']<=15 and all(native_site(game,o)==ident for o,ident,x in work['targets'].values()))
        rows=[]
        if valid:
            for side,(go,x) in allowed.items():
                row=dict(side=side,x=x,loading=False)
                for role in self.ROLES:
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
        empty = dict(archers=None, pikemen=None, leaders=None, near_archers=None, near_pikemen=None,
                     near_leaders=None, loading=False)
        if not all(verified(key) for key in CONTRACTS):
            return empty
        kingdom = game.read_ptr(game.get_managers_inst()+0x58)
        def target_go(obj):
            if not obj:return 0
            if runtime.class_name(obj)=='GameObject':return game.read_ptr(obj+0x10)
            identity=native_site(game,obj)
            return identity[0] if identity else 0
        if now >= self.due and self.pending is None:
            sides = pointer(game, runtime, kingdom, 'intactWall')
            mapping = {side: target_go(pointer(game, runtime, sides, name)) for side, name in ((-1, 'left'), (1, 'right'))}
            override = number(game, runtime, kingdom, '_hasOverrideGuardPosition', '<B')
            if override == 1:
                target = pointer(game, runtime, kingdom, '_overrideGuardWall')
                mapping = {-1: target_go(target), 1: target_go(target)}
            elif override != 0:
                return empty
            roster = []
            for field, role in (('_archers', 'archers'), ('_pikemen', 'pikemen'), ('_knights', 'leaders')):
                values = roster_items(game, runtime, pointer(game, runtime, kingdom, field))
                if values is None or len(roster) + len(values) > 2048:
                    return empty
                roster.extend((role, obj) for obj in values)
            self.pending = dict(units=deque(roster), signature=tuple(roster), mapping=mapping, started=now,
                counts={role: 0 for role in ('archers', 'pikemen', 'leaders')},
                near={role: 0 for role in ('archers', 'pikemen', 'leaders')}, unknown=set(),near_unknown=set())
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
                fields = runtime.fields(obj)
                target = 0
                if role == 'archers':
                    names = ('_guardSide', '_guardDepth', '_guardSlot', '_knight', '_currentFormation')
                    if not all(name in fields for name in names):
                        work['unknown'].add(role)
                        continue
                    lo, hi = min(fields[n] for n in names), max(fields[n]+8 for n in names)
                    if not 0x10 <= lo < hi < 0x3000 or hi-lo > 512:
                        work['unknown'].add(role)
                        continue
                    raw = game.read_mem(obj+lo, hi-lo)
                    if raw is None or len(raw) != hi-lo:
                        work['unknown'].add(role)
                        continue
                    get = lambda name, fmt: struct.unpack_from(fmt, raw, fields[name]-lo)[0]
                    if not any(get(n, '<Q') for n in ('_guardSlot', '_currentFormation')):
                        knight = get('_knight', '<Q')
                        side = get('_guardSide', '<i')
                        if knight:
                            side = number(game, runtime, knight, '<side>k__BackingField')
                            if (number(game, runtime, knight, '<isCharging>k__BackingField', '<B') != 0 or
                                pointer(game, runtime, knight, '_currentFormation') or
                                number(game, runtime, knight, 'summonedToBoat', '<B') != 0):
                                side = None
                        if knight or get('_guardDepth','<i')>=0:target = work['mapping'].get(side, 0)
                elif role == 'pikemen':
                    offset = fields.get('assignedGP')
                    # Native Assign writes side +0, exact Wall reference +8,
                    # depth +16 into this value field. Not a side heuristic.
                    if offset != 0x100:
                        work['unknown'].add(role)
                        continue
                    if not pointer(game, runtime, obj, '_currentFormation'):
                        target = target_go(game.read_ptr(obj+offset+8))
                else:
                    side = number(game, runtime, obj, '<side>k__BackingField')
                    if side not in (-1, 1):
                        work['unknown'].add(role)
                        continue
                    if (number(game, runtime, obj, '<isCharging>k__BackingField', '<B') == 0 and
                        number(game, runtime, obj, 'summonedToBoat', '<B') == 0 and
                        not pointer(game, runtime, obj, '_currentFormation')):
                        target = work['mapping'].get(side, 0)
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
        current = []
        for field, role in (('_archers', 'archers'), ('_pikemen', 'pikemen'), ('_knights', 'leaders')):
            values = roster_items(game, runtime, pointer(game, runtime, kingdom, field))
            if values is None:
                self.pending = None
                return empty
            current.extend((role, obj) for obj in values)
        result = dict(empty)
        if (tuple(current) == work['signature'] and native_site(game, wall) == wall_identity and
            guard_mapping(game,runtime,kingdom)==work['mapping'] and now-work['started'] <= 15):
            for role in work['counts']:
                if role not in work['unknown']:
                    result[role] = work['counts'][role]
                    if role not in work['near_unknown']:result['near_'+role] = work['near'][role]
        self.pending = None
        self.latest = result
        self.due = now+3.
        return dict(result)
