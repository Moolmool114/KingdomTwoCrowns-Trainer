"""Local exploration and idle presentation. No game calls, writes or new workers."""
import hashlib
import json
import logging
import math
from pathlib import Path
import threading
import time

LOG=logging.getLogger('KingdomTrainer')


def merge_ranges(ranges,bounds):
    lo,hi=bounds;valid=[]
    for a,b in ranges:
        if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in (a,b)):continue
        a,b=max(lo,a),min(hi,b)
        if a<b:valid.append((a,b))
    merged=[]
    for a,b in sorted(valid):
        if merged and a<=merged[-1][1]+.01:merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
        else:merged.append((a,b))
    return tuple(merged)


def known_x(x,ranges):
    return isinstance(x,(int,float)) and math.isfinite(x) and any(a<=x<=b for a,b in ranges)


def disclose_navigation(data,enabled):
    """Filter every source before grouping, nearby text, totals and hit regions."""
    if not enabled or not data or not data.get('bounds'):return data
    ranges=merge_ranges(data.get('explored_ranges',()),data['bounds']);result=dict(data)
    for field,index in (('markers',1),('companions',1),('_targets',2),('hermit_targets',2),('facility_levels',1),
                        ('camp_counts',0),('shop_stocks',0),('structures',0),('enemies',0),('enemy_types',0),('units',0)):
        result[field]=tuple(row for row in data.get(field,()) if known_x(row[index],ranges))
    forests=[]
    for lo,hi in data.get('forests',()):
        forests.extend((max(lo,a),min(hi,b)) for a,b in ranges if max(lo,a)<min(hi,b))
    result['forests']=tuple(forests)
    # Cache the static terrain independently from newly revealed mask edges.
    # The opaque fog is drawn over this terrain before any labels/targets.
    result['_terrain_forests']=data.get('forests',())
    walls=data.get('front_walls',{})
    result['front_walls']={side:row for side,row in walls.items() if row and known_x(row.get('x'),ranges)}
    hidden=[side for side,row in walls.items() if row and side not in result['front_walls']]
    for side,edge in (('左侧',data['bounds'][0]),('右侧',data['bounds'][1])):
        if not walls.get(side) and not known_x(edge,ranges):hidden.append(side)
    result['_undiscovered_walls']=tuple(hidden)
    result['_fog_ranges']=ranges
    return result


def disclosed_popup(popup,data):
    if not popup or '_fog_ranges' not in (data or {}):return popup
    allowed={(row[0],row[2],row[3]) for row in data.get('_targets',())}
    targets=tuple(row for row in popup.get('targets',()) if (row[0],row[2],row[3]) in allowed)
    return dict(popup,targets=targets) if targets else None


class MapRestState:
    def __init__(self):self.scope=None;self.anchor={};self.last_move=0.;self.hold_until=0.;self.collapsed=False
    def wake(self,now=None):
        now=time.monotonic() if now is None else now
        self.last_move=now;self.hold_until=now+8.;self.collapsed=False
    def update(self,navigation,views,enabled,interacting=False,now=None):
        now=time.monotonic() if now is None else now
        if not navigation or not navigation.get('bounds'):
            self.scope=None;self.anchor={};self.collapsed=False;return False
        scope=navigation.get('_scope');positions={}
        for v in views or ():
            x=v.get('player_x')
            if isinstance(x,(int,float)) and math.isfinite(x):positions[v.get('player',1)]=x
        if not positions:
            x=navigation.get('player_x')
            if isinstance(x,(int,float)) and math.isfinite(x):positions[1]=x
        if scope!=self.scope or positions.keys()!=self.anchor.keys():
            self.scope=scope;self.anchor=positions;self.wake(now)
        # Compare against an anchor, not the previous sample: slow walking must
        # accumulate enough displacement to wake too; idle animation must not.
        if any(abs(x-self.anchor.get(p,x))>.04 for p,x in positions.items()):
            self.anchor=positions;self.last_move=now;self.collapsed=False
        if interacting:self.wake(now)
        if not enabled or not positions:
            self.last_move=now;self.collapsed=False;return False
        self.collapsed=now>=max(self.last_move+8.,self.hold_until)
        return self.collapsed


class MapExploration:
    """Save+island exploration; disjoint visits never reveal the intervening gap."""
    def __init__(self,path=None):
        self.path=Path(path) if path is not None else None
        self.records={};self.transient={};self.dirty=False;self.revision=0;self.written=-1
        self.due=0.;self.lock=threading.Lock();self.state_lock=threading.RLock()
        if self.path and self.path.is_file():
            try:
                if self.path.stat().st_size>1024*1024:raise ValueError('oversized exploration file')
                raw=json.loads(self.path.read_text(encoding='utf-8'))
                if not isinstance(raw,dict) or not isinstance(raw.get('records',{}),dict):raise ValueError('invalid exploration history')
                for key,row in list(raw.get('records',{}).items())[-256:]:
                    if len(key)!=64 or any(c not in '0123456789abcdef' for c in key):continue
                    bounds=row.get('bounds',());ranges=row.get('ranges',())
                    if len(bounds)!=2 or len(ranges)>256 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in bounds) or bounds[0]>=bounds[1]:continue
                    self.records[key]={'bounds':list(bounds),'ranges':list(merge_ranges(ranges,bounds))}
            except (OSError,ValueError,TypeError,KeyError,AttributeError):LOG.warning('[MAP_EXPLORATION] Local history unavailable; current visit remains usable')
    def observe(self,navigation,views,profile=None):
        with self.state_lock:return self._observe(navigation,views,profile)
    def _observe(self,navigation,views,profile=None):
        if not navigation or not navigation.get('bounds'):return navigation
        bounds=navigation['bounds'];seed=navigation.get('_island_seed');persistent=False
        if isinstance(profile,str) and len(profile)==24 and all(c in '0123456789abcdef' for c in profile) and isinstance(seed,int):
            key=hashlib.sha256(repr((profile,seed,tuple(round(v,3) for v in bounds))).encode()).hexdigest()
            store=self.records;persistent=True
        else:
            key=navigation.get('_scope');store=self.transient
        row=store.setdefault(key,{'bounds':list(bounds),'ranges':[]});ranges=list(row['ranges'])
        for view in views or ():
            lo,hi=view.get('cam_min_x'),view.get('cam_max_x')
            if all(isinstance(v,(int,float)) and math.isfinite(v) for v in (lo,hi)) and lo<hi:
                # Quantize inward: repeated subpixel motion creates no disk churn.
                ranges.append((math.ceil(lo*4)/4,math.floor(hi*4)/4))
        if not views:
            x=navigation.get('player_x')
            if isinstance(x,(int,float)) and math.isfinite(x):ranges.append((x-8,x+8))
        merged=merge_ranges(ranges,bounds)
        if tuple(map(tuple,row['ranges']))!=merged:
            row['ranges']=list(merged)
            if persistent:self.dirty=True;self.revision+=1
        while len(store)>256:store.pop(next(iter(store)))
        return dict(navigation,explored_ranges=merged)
    def prepare_write(self,now=None,force=False):
        with self.state_lock:return self._prepare_write(now,force)
    def _prepare_write(self,now=None,force=False):
        now=time.monotonic() if now is None else now
        if not self.path or (not self.dirty and not force) or (not force and now<self.due):return None
        self.due=now+15.;self.dirty=False
        return self.revision,json.dumps({'schema':1,'records':self.records},ensure_ascii=True,separators=(',',':'))
    def write_prepared(self,revision,payload):
        try:
            with self.lock:
                if revision<self.written:return
                self.path.parent.mkdir(parents=True,exist_ok=True)
                temporary=self.path.with_suffix('.tmp');temporary.write_text(payload,encoding='utf-8')
                temporary.replace(self.path);self.written=revision
        except OSError:
            self.dirty=True;LOG.warning('[MAP_EXPLORATION] Could not save local history')
