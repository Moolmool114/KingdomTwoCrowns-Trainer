"""Read-only NPC coverage across unit registries, camps and independent actors.

Ordinary units use the existing live Character pipeline. Extra scene objects are
indexed incrementally, never with a full scene walk or a Unity method call.
"""
import math
import logging
import struct
import time
from collections import deque
from entity_catalog import ROLE_COMPONENTS,component_role
from entity_health import damage_health
from entity_hud import citizen_record,hashset_items,attached_components
from game_compatibility import binding, hud_slot
from hud_viewports import visible_in_views
from map_site_catalog import native_site,hermit_name
from pike_hud import PikeUses

ROLE_SOURCES=(('_archers','archer'),('_workers','worker'),('_knights','knight'),
    ('_farmers','farmer'),('_beggars','beggar'),('_pikemen','pikeman'),
    ('_javelinThrowers','javelin_thrower'),
    ('_berserkers','berserker'),('_stableKeepers','stableKeeper'),('hermits','hermit'))
INDEPENDENT={name:role for name,role in ROLE_COMPONENTS.items() if not role.startswith('greed_')}


class BankerHudReader:
    """Observe the live banker and its wallet, even with treasury link disabled."""
    def __init__(self):
        self.scope = None
        self.missing_since = None
        self.present = False

    def observe(self, game, managers, kingdom):
        # Reuse the citizen HUD's bounded census. Advance it if the counter
        # is enabled by itself and still has no confirmed banker.
        if self.present and self.scope == npc_scope(game, kingdom):
            return
        census = npc_snapshot(game)
        census.set_scope(kingdom)
        census.scene_index(game._get_workshop_runtime(), managers, find_banker=True)

    def read(self, game, kingdom, roster_ready, now):
        scope = npc_scope(game, kingdom)
        if scope != self.scope:
            self.scope, self.missing_since = scope, None
        self.present = False
        try:
            reader = game._get_workshop_runtime()
            offset = reader.fields(kingdom).get('banker')
            data = game.read_mem(kingdom+offset, 8) if offset is not None else None
            registered = struct.unpack('<Q', data)[0] if data is not None and len(data) == 8 else None
            existing = getattr(game, '_scene_banker', 0)
            npc = getattr(game, '_npc_snapshot', None)
            npc = npc if npc is not None and npc.scope == scope else None
            indexed = tuple(getattr(npc,'bankers',{}).values())
            roles = (ptr for ptr, role, _, _ in npc.roles if role == 'banker') if npc is not None else ()
            for candidate in dict.fromkeys((registered, existing, *roles, *indexed)):
                if not candidate or not game.read_ptr(candidate+0x10):
                    continue
                fields = reader.fields(candidate)
                wallet_offset, coins_offset = fields.get('_wallet'), fields.get('_stashedCoins')
                if wallet_offset is None or coins_offset is None:
                    continue
                if candidate != registered:
                    identity = native_site(game,candidate,require_active=False)
                    scene = getattr(npc,'scene',None)
                    if not scene or not identity or scene != identity[1]:
                        continue
                self.missing_since = None
                self.present = True
                wallet = game.read_ptr(candidate+wallet_offset)
                on_hand = game.wallet_currency(wallet) if wallet else None
                stash = game.read_mem(candidate+coins_offset, 4)
                coins = struct.unpack('<i', stash)[0] if stash is not None and len(stash) == 4 else None
                return on_hand, coins if coins is not None and 0 <= coins <= 99999999 else None, True
            if (roster_ready and registered == 0 and not existing and not indexed and
                    npc is not None and npc.index_complete):
                if self.missing_since is None:
                    self.missing_since = now
                elif now-self.missing_since >= 1.:
                    return None, None, False
            else:
                self.missing_since = None
        except (AttributeError, ValueError, RuntimeError, struct.error):
            self.missing_since = None
        return None, None, None


def npc_scope(game, kingdom):
    return (game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0),kingdom)


def npc_snapshot(game):
    snapshot = getattr(game,'_npc_snapshot',None)
    if snapshot is None:
        snapshot = game._npc_snapshot = NPCSnapshot(game)
    return snapshot


def list_items(g,p,limit=100000):
    if not p:return ()
    count=g.read_int(p+0x18);array=g.read_ptr(p+0x10)
    capacity=g.read_int(array+0x18) if array else 0
    if not array or not 0<=count<=capacity<=limit:return ()
    data=g.read_mem(array+0x20,count*8) if count else b''
    return tuple(v[0] for v in struct.iter_unpack('<Q',data)) if data is not None and len(data)==count*8 else ()


class NPCSnapshot:
    def __init__(self,g):
        self.g=g;self.scope=None;self.due=0.;self.roles=();self.hints={};self.camps=();self.houses=()
        self.house_centers={}
        self.scene=None;self.layer=0;self.layout=None;self.nodes={};self.pending=deque();self.round_robin=deque()
        self.bankers={}
        self.banker_pending=deque()
        self.component_classes={}
        self.current=set()
        self.index_valid=False
        self.pike_uses=PikeUses(g)

    def set_scope(self,kingdom):
        scope=npc_scope(self.g,kingdom)
        if scope!=self.scope:
            self.__init__(self.g);self.scope=scope
            self.scene=self.player_scene(kingdom)

    @property
    def index_complete(self):
        return bool(self.index_valid and self.current and not self.pending)

    def player_scene(self,kingdom):
        for offset in (0x80,0x88):
            identity=native_site(self.g,self.g.read_ptr(kingdom+offset))
            if identity:return identity[1]
        return None

    def collection(self,r,p):
        kind=r.class_name(p)
        if kind=='HashSet`1':return hashset_items(self.g,p,100000)
        if kind=='List`1':return list_items(self.g,p)
        if kind.endswith('[]'):
            count=self.g.read_int(p+0x18)
            raw=self.g.read_mem(p+0x20,count*8) if 0<=count<=100000 else None
            return tuple(v[0] for v in struct.iter_unpack('<Q',raw) if v[0]) if raw else ()
        return ()

    def native_components(self,r,go):
        g=self.g;array=g.read_ptr(go+0x20);count=g.read_int(go+0x30)
        raw=g.read_mem(array,count*16) if array and 0<count<=128 else None
        result={}
        for _,native in struct.iter_unpack('<QQ',raw or b''):
            managed=g.read_ptr(g.read_ptr(native+0x18))
            if managed and g.read_ptr(managed+0x10)==native:
                klass=g.read_ptr(managed)
                label=self.component_classes.get(klass)
                if label is None:
                    label=r.class_name(managed)
                    if klass and label and len(self.component_classes)<512:
                        self.component_classes[klass]=label
                result[label]=managed
        return result

    def verify_children(self,r,transform):
        """Validate the two loaded native accessors once. Read, never invoke."""
        if self.layout is True:return True
        now=time.monotonic()
        if now<getattr(self,'layout_due',0):return False
        self.layout_due=now+2.
        g=self.g;self.layout=False
        try:
            def target(name,args):
                code=g.read_mem(g.module_base+r.method(transform,name,args),112)
                at=code.find(b'\x48\x8b\x05') if code else -1
                if at<0:return b''
                address=g.module_base+r.method(transform,name,args)+at
                function=g.read_ptr(address+7+struct.unpack_from('<i',code,at+3)[0])
                return g.read_mem(function,48) if function else b''
            if binding(g).hud.attach_layout is not None:
                count_at = g.read_ptr(hud_slot(g, 0x42884C8))
                child_at = g.read_ptr(hud_slot(g, 0x4288518))
                count = g.read_mem(count_at, 48) if count_at else None
                child = g.read_mem(child_at, 48) if child_at else None
            else:
                count=target('get_childCount',0);child=target('GetChild',1)
            # Match both accessors before reading any child. Require the
            # verified 2.5.4 and 2.5.5 Unity layout. The getter checks below still apply.
            children = 0x48 if binding(g).id in ('ktc-game254','ktc-game255') else 0x60
            size = children + 16
            if (count and child and count.startswith(bytes((0x8b, 0x41, size, 0xc3)))
                    and bytes((0x3b, 0x51, size)) in child
                    and bytes((0x48, 0x8b, 0x41, children, 0x48, 0x63, 0xd2, 0x48, 0x8b, 0x1c, 0xd0)) in child):
                self.children_offset = children
                self.layout = True
        except (AttributeError,KeyError,RuntimeError,ValueError,struct.error):pass
        return self.layout

    def scene_index(self,r,managers,*,find_banker=False):
        """Refresh a compact GameLayer child table; examine at most 12 new roots.

        No traversal into trees, terrain, effects, pools or child decorations.
        Previously rejected roots are rechecked in small batches for reuse.
        """
        g=self.g;now=time.monotonic()
        if now>=getattr(self,'index_due',0):
            self.index_due=now+.8
            self.index_valid=False
            if not self.scene:
                self.scene=self.player_scene(self.scope[-1])
            world=g.read_ptr(managers+0x20);fields=r.fields(world)
            off=fields.get('<gameLayer>k__BackingField')
            layer=g.read_ptr(world+off) if off is not None else 0
            if r.class_name(layer)!='Transform':return
            native=g.read_ptr(layer+0x10)
            if native!=self.layer:
                self.layer=native;self.nodes={};self.pending.clear();self.round_robin.clear()
                self.bankers.clear()
                self.banker_pending.clear()
                self.current.clear()
            if not native or not self.verify_children(r,layer):return
            children = native + self.children_offset
            array = g.read_ptr(children)
            count = g.read_int(children + 16)
            data=g.read_mem(array,count*8) if array and 0<=count<=32768 else None
            if data is None or len(data)!=count*8:return
            layer_scene=native_site(g,layer,require_active=False)
            self.index_valid=bool(layer_scene and self.scene and layer_scene[1]==self.scene)
            ordered=tuple(v[0] for v in struct.iter_unpack('<Q',data) if v[0])
            current=set(ordered)
            for t in self.nodes.keys()-current:self.nodes.pop(t,None)
            for t in self.bankers.keys()-current:self.bankers.pop(t,None)
            queued=set(self.pending)
            self.pending.extend(t for t in current if t not in self.nodes and t not in queued)
            # Recently spawned actors are usually at the end of GameLayer.
            # The prefab name only prioritizes candidates. The Banker component
            # and its scene are still verified before using wallet data.
            for t in ordered:
                if t not in self.current:
                    self.banker_pending.appendleft(t)
            if len(self.banker_pending)>2*len(ordered)+64:
                self.banker_pending=deque(t for t in self.banker_pending if t in current)
            self.current=current
            if not hasattr(self,'recheck_due'):self.recheck_due=now+30.
            if now>=self.recheck_due and not self.round_robin and not self.pending:
                self.round_robin.extend(current);self.recheck_due=now+30.
        if not self.layout:return
        if now<getattr(self,'work_due',0):return
        self.work_due=now+.033
        if find_banker and not self.bankers and self.banker_pending:
            self.prioritize_banker(r)
        started=time.perf_counter();work=0
        while work<12 and time.perf_counter()-started<.00035:
            if self.pending:t=self.pending.popleft()
            elif self.round_robin:t=self.round_robin.popleft()
            else:break
            if t not in getattr(self,'current',()):continue
            work+=1;go=g.read_ptr(t+0x20)
            components=self.native_components(r,go)
            banker=components.get('Banker')
            if banker:
                self.bankers[t]=banker
            else:
                self.bankers.pop(t,None)
            role=component_role(components)
            selected=next((p for name,p in components.items() if name in INDEPENDENT),0)
            if 'Character' in components:selected=components['Character']
            house=components.get('CitizenHousePayable',0)
            self.nodes[t]=(selected,role,house,go) if selected or house else None
        self.index_work=work

    def prioritize_banker(self,r):
        g=self.g;deadline=time.perf_counter()+.00060
        for _ in range(32):
            if not self.banker_pending or time.perf_counter()>=deadline:
                break
            t=self.banker_pending.popleft()
            if t not in self.current or t in self.nodes:
                continue
            go=g.read_ptr(t+0x20)
            name=g.read_ptr(go+0x50) if go else 0
            prefix=g.read_mem(name,8) if name else None
            if prefix and prefix.startswith((b'Banker(',b'Banker\0')):
                banker=self.native_components(r,go).get('Banker')
                if banker:
                    self.bankers[t]=banker
                    break

    def refresh(self,r,managers,kingdom):
        g=self.g
        self.set_scope(kingdom)
        now=time.monotonic()
        if now>=self.due:
            self.due=now+.8;fields=r.fields(kingdom);roles=[]
            self.scene=self.player_scene(kingdom)
            for name,role in ROLE_SOURCES:
                off=fields.get(name)
                if off is not None:
                    for p in self.collection(r,g.read_ptr(kingdom+off)):
                        native=g.read_ptr(p+0x10);go=g.read_ptr(native+0x20) if native else 0
                        pf=r.fields(p);co=pf.get('_character',pf.get('character'))
                        character=g.read_ptr(p+co) if co is not None else 0
                        if go:roles.append((p,role,go,character))
            banker=fields.get('banker')
            if banker is not None:
                obj=g.read_ptr(kingdom+banker)
                if obj:
                    native=g.read_ptr(obj+0x10);go=g.read_ptr(native+0x20) if native else 0
                    if go:roles.append((obj,'banker',go,0))
            self.roles=tuple(roles)
            self.hints={go:role for _,role,go,_ in roles}
            off=fields.get('<BeggarCamps>k__BackingField')
            self.camps=self.collection(r,g.read_ptr(kingdom+off)) if off is not None else ()
            payables=g.read_ptr(managers+0x90)
            if payables:
                array=g.read_ptr(payables+0x20);count=g.read_int(payables+0x30);capacity=g.read_int(array+0x18) if array else 0
                data=g.read_mem(array+0x20,capacity*8) if array and 0<=count<=capacity<=100000 else None
                members=(v[0] for v in struct.iter_unpack('<Q',data or b''))
                self.houses=tuple(p for p in members if p and r.class_name(p)=='CitizenHousePayable')
                centers={}
                for p in self.houses:
                    try:
                        offset=r.fields(p).get('<IsMoveable>k__BackingField')
                        if offset is None or g.read_byte(p+offset)==0:centers[p]=g.get_transform_x(p)
                    except (AttributeError,KeyError,RuntimeError,ValueError,struct.error):continue
                self.house_centers=centers
        self.scene_index(r,managers)

    def independent(self,r,obj,role,views,config):
        g=self.g
        if not obj or not g.read_ptr(obj+0x10):return None
        x=g.get_transform_x(obj)
        if x is None or not math.isfinite(x) or not visible_in_views(views,x,1.5):return None
        components=attached_components(g,r,obj)
        character=components.get('Character')
        if character:return citizen_record(g,character,views,{},config)
        identity=native_site(g,obj)
        if not identity or identity[1]!=self.scene:return None
        actual=component_role(components)
        if actual.startswith('greed_'):return None
        if actual!='citizen':role=actual
        damage=components.get('Damageable',0);health=damage_health(g,damage)
        if health['alive'] is False:return None
        if not damage:health.update(health_known=True,uses_hit_points=False,alive=True)
        fields=r.fields(obj);wallet=next((g.read_ptr(obj+fields[k]) for k in ('_wallet','wallet') if k in fields),components.get('Wallet',0))
        coins=g.wallet_currency(wallet) if wallet else 0
        label,bar,text=config.get(role,config['citizen'])
        return dict(uid=obj,_go=identity[0],x=x,role=role,name=label,color=bar,text_color=text,
                    _actor_pose=(obj,g.read_ptr(obj+0x10),x),coins=coins or 0,source='independent',**health)

    def house(self,r,obj,views,config):
        g=self.g;x=self.house_centers.get(obj)
        if x is None:x=g.get_transform_x(obj)
        if x is None or not math.isfinite(x) or not visible_in_views(views,x,3.):return ()
        identity=native_site(g,obj)
        if not identity or identity[1]!=self.scene:return ()
        fields=r.fields(obj)
        if 'citizens' not in fields or '<_numberOfAvailableCitizens>k__BackingField' not in fields:return ()
        available=g.read_int(obj+fields['<_numberOfAvailableCitizens>k__BackingField'])
        if not 0<available<=1024:return ()
        members=list_items(g,g.read_ptr(obj+fields['citizens']),1024);rows=[]
        for model in members:
            if len(rows)>=available:break
            if r.class_name(model)!='GameObject':continue
            go=g.read_ptr(model+0x10)
            if not go or g.read_byte(go+0x47)!=1:continue
            components=self.native_components(r,go);transform=components.get('Transform')
            if not transform:continue
            px=g.get_transform_x(transform)
            if px is None or not math.isfinite(px) or not visible_in_views(views,px,1.5):continue
            character=components.get('Character')
            if character:
                row=citizen_record(g,character,views,{go:'beggar'},config)
                if row is not None:rows.append(row)
                continue
            # Current house citizens are decorative SpriteRenderer models, not
            # independently damageable units. Never invent a life bar for them.
            damage=components.get('Damageable')
            if not damage:continue
            health=damage_health(g,damage)
            if health['alive'] is False:continue
            label,bar,text=config['beggar']
            rows.append(dict(uid=model,_go=go,x=px,role='beggar',name=label,color=bar,text_color=text,coins=0,
                _actor_pose=(transform,g.read_ptr(transform+0x10),px),source='house_resident',**health))
        return rows


def scan_citizens(g,managers,kingdom,views,hints,config):
    r=g._get_workshop_runtime();snapshot=npc_snapshot(g)
    failures=[]
    def safe(phase,operation,default=None):
        try:return operation()
        except (AttributeError,KeyError,RuntimeError,ValueError,struct.error) as error:
            failures.append((phase,type(error).__name__))
            return default
    safe('registry_refresh',lambda:snapshot.refresh(r,managers,kingdom))
    rows=[];seen=set()
    hermits={go:obj for obj,role,go,_ in snapshot.roles if role=='hermit'}
    def append(row):
        if row is None:return
        go=row.get('_go')
        if not go or go in seen:return
        if row.get('role')=='hermit':
            obj=hermits.get(go)
            if obj is None and row.get('source')=='independent':obj=row['uid']
            if obj:
                row['name']=safe('hermit_type',lambda:hermit_name(g,r,obj),row['name'])
        seen.add(go);rows.append(row)
    # Preserve the registry's stable slot order for overlapping bar placement.
    characters=hashset_items(g,g.read_ptr(kingdom+0x1F8),100000)
    character_ids=set(characters)
    role_hints={**snapshot.hints,**hints} if hints else snapshot.hints
    for ch in characters:append(citizen_record(g,ch,views,role_hints,config))
    for obj,role,go,character in snapshot.roles:
        if character not in character_ids and go not in seen:append(safe('profession',lambda:snapshot.independent(r,obj,role,views,config)))
    for camp in snapshot.camps:
        off=safe('camp',lambda:r.fields(camp).get('_beggars'))
        if off is None:continue
        for obj in safe('camp_registry',lambda:snapshot.collection(r,g.read_ptr(camp+off)),()):
            fields=safe('camp_member',lambda:r.fields(obj))
            if fields is None:continue
            co=fields.get('_character',fields.get('character'))
            if co is not None and g.read_ptr(obj+co) in character_ids:continue
            native=g.read_ptr(obj+0x10);go=g.read_ptr(native+0x20) if native else 0
            if go and go not in seen:append(safe('camp_member',lambda:snapshot.independent(r,obj,'beggar',views,config)))
    for house in snapshot.houses:
        for row in safe('house',lambda:snapshot.house(r,house,views,config),()):append(row)
    known_houses=set(snapshot.houses)
    for candidate in tuple(snapshot.nodes.values()):
        if not candidate:continue
        obj,role,house,go=candidate
        if house and house not in known_houses:
            for row in safe('scene_house',lambda:snapshot.house(r,house,views,config),()):append(row)
        elif obj:
            if go and obj not in character_ids and go not in seen:append(safe('independent',lambda:snapshot.independent(r,obj,role,views,config)))
    safe('pike_counter',lambda:snapshot.pike_uses.enrich(r,rows,snapshot.roles))
    if failures and time.monotonic()>=getattr(snapshot,'failure_due',0):
        snapshot.failure_due=time.monotonic()+5.
        logging.getLogger('KingdomTrainer').warning('[NPC_SOURCE_READ_FAILED] %s',sorted(set(failures)))
    g._npc_diagnostics=dict(registered=len(characters),displayed=len(rows),housing=len(snapshot.houses),
        scene_index_verified=snapshot.layout,index_pending=len(snapshot.pending),source_failures=sorted(set(failures)))
    if time.monotonic()>=getattr(snapshot,'summary_due',0):
        snapshot.summary_due=time.monotonic()+15.
        logging.getLogger('KingdomTrainer').info('[NPC_HUD_COVERAGE] %s',g._npc_diagnostics)
    return rows
