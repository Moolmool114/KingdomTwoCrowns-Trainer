"""Shared read-only enemy snapshots; visible bars retain real Transform positions."""
from collections import deque
import math
import struct
from game_compatibility import binding, hud_slot, hud_function, verify_hud_read
import time
from entity_catalog import enemy_name, map_enemy_type
from hud_viewports import visible_in_views
from entity_health import damage_health
from map_site_catalog import native_site


def _tax_terms(reader,character,wallet,native,role):
    # Static NPC wallet rules, refreshed at most once a second per visible NPC.
    # Balance itself is always current; cache identities never cross a scene.
    scope=(getattr(reader,'pid',0),getattr(reader,'_process_generation',0),getattr(reader,'_scene_generation',0))
    state=getattr(reader,'_hud_tax_terms',None)
    if not state or state[0]!=scope:
        state=(scope,{});reader._hud_tax_terms=state
    cache=state[1];key=(character,native,wallet,role);now=time.monotonic()
    old=cache.get(key)
    if old and now<old[0]:return old[1:]
    threshold=reader.read_mem(wallet+0x28,4);armour=reader.read_mem(character+0x44,1)
    cache[key]=(now+1.,threshold,armour)
    if len(cache)>512:cache.pop(next(iter(cache)))
    return threshold,armour


def citizen_record(reader,character,views,role_hints,role_config):
    x=reader.get_transform_x(character)
    if x is None or not math.isfinite(x) or not visible_in_views(views,x,1.5):return None
    damage=reader.read_ptr(character+0xC8)
    if damage in getattr(reader,'_hud_hostile_damageables',()):return None
    health=damage_health(reader,damage)
    if health['alive'] is False:return None
    native=reader.read_ptr(character+0x10)
    go=reader.read_ptr(native+0x20) if native else 0
    role=reader.npc_role(character,go)
    if role=='citizen':role=role_hints.get(go,'citizen')
    if role.startswith('greed_'):return None
    label,bar,text=role_config.get(role,('平民','#66BB6A','#C8E6C9'))
    wallet=reader.read_ptr(character+0x98)
    coins=reader.wallet_currency(wallet)
    tax_due=False
    if coins and coins>0 and wallet:
        threshold,armour=_tax_terms(reader,character,wallet,native,role)
        tax_due=bool(threshold and len(threshold)==4 and armour==b'\0' and
                     coins>struct.unpack('<i',threshold)[0]>=0)
    return dict(x=x,uid=character,_go=go,role=role,name=label,color=bar,text_color=text,
                _actor_pose=(character,native,x),
                coins=coins or 0,tax_due=tax_due,**health)

BOSS_KINDS=(5,6,8,9,10)
STORY_BOSSES = {
    # Choosing to fight makes Bata targetable before the first hit angers it.
    1: ('BataBull', '巴塔公牛', 'BataBull', (1, 2)),
    5: ('Apesh', '阿佩什', 'ApeshTurtle', (1, 2, 3, 4)),
}

def hashset_items(reader,obj,limit=8192):
    if not obj:return ()
    slots=reader.read_ptr(obj+0x18)
    count=reader.read_int(obj+0x24)
    version=reader.read_int(obj+0x38)
    capacity=reader.read_int(slots+0x18) if slots else 0
    if not slots or not 0<=count<=capacity<=100000:return ()
    raw=reader.read_mem(slots+0x20,min(count,limit)*16)
    if not raw or len(raw)!=min(count,limit)*16 or reader.read_int(obj+0x38)!=version:return ()
    return tuple(value for code,_,value in struct.iter_unpack('<iiQ',raw) if code>=0 and value)

def attached_components(reader,runtime,obj):
    native=reader.read_ptr(obj+0x10)
    go=reader.read_ptr(native+0x20) if native else 0
    count=reader.read_int(go+0x30) if go else 0
    array=reader.read_ptr(go+0x20) if go else 0
    raw=reader.read_mem(array,count*16) if array and 0<count<=96 else None
    result={}
    if raw and len(raw)==count*16:
        for _,component in struct.iter_unpack('<QQ',raw):
            managed=reader.read_ptr(reader.read_ptr(component+0x18))
            if managed and reader.read_ptr(managed+0x10)==component:
                result[runtime.class_name(managed)]=managed
    return result

class StoryBossRoster:
    """Bata and Apesh persist independently of the ordinary Enemy registry."""

    def __init__(self):
        self.scope = None
        self.pending = deque()
        self.actors = {}
        self.found = set()
        self.next_scan = 0.0
        self.next_context = 0.0
        self.spec = None

    def read(self, reader, runtime, scope, managers, kingdom, now):
        if self.scope != scope:
            self.__init__()
            self.scope = scope
        if now >= self.next_context:
            self.next_context = now + .5
            game = reader.read_ptr(managers + 0x80)
            tracker = reader.read_ptr(game + 0xB8) if game else 0
            land = reader.read_int(game + 0x78) if tracker else -1
            spec = (STORY_BOSSES.get(land) if tracker and reader.read_int(tracker + 0x40) == 6
                    and reader.read_int(tracker + 0x44) == 0 else None)
            if spec != self.spec:
                self.spec = spec
                self.pending.clear()
                self.actors.clear()
                self.found.clear()
                self.next_scan = 0.0
        spec = self.spec
        if spec is None:
            return ()
        if not self.pending and now >= self.next_scan:
            self.next_scan = now + 1.0
            klass = reader.read_ptr(hud_slot(reader, 0x3FE1440))
            class_name = reader.read_mem(reader.read_ptr(klass + 0x10), 15) if klass else None
            if class_name == b'IslandSaveData\0':
                statics = reader.read_ptr(klass + 0xB8)
                members = reader.read_ptr(statics + 0x48) if statics else 0
                self.pending.extend(hashset_items(reader, members))
                self.found.clear()
        started = time.perf_counter()
        prefix = spec[2].encode('ascii')
        for _ in range(min(len(self.pending), 48)):
            persistent = self.pending.popleft()
            native = reader.read_ptr(persistent + 0x10)
            go = reader.read_ptr(native + 0x20) if native else 0
            name = reader.read_ptr(go + 0x50) if go else 0
            if name and reader.read_mem(name, len(prefix)) == prefix:
                actor = attached_components(reader, runtime, persistent).get(spec[0], 0)
                player = reader.read_ptr(kingdom + 0x80)
                identity = native_site(reader, actor) if actor else None
                local = native_site(reader, player) if player else None
                if identity and local and identity[1] == local[1]:
                    self.actors[actor] = reader.read_ptr(actor + 0x10)
                    self.found.add(actor)
            if time.perf_counter() - started >= .0006:
                break
        if not self.pending:
            self.actors = {obj: native for obj, native in self.actors.items() if obj in self.found}
        return tuple(obj for obj, native in self.actors.items() if self.active(reader, runtime, obj, native, spec))

    @staticmethod
    def active(reader, runtime, actor, native, spec):
        if not native or reader.read_ptr(actor + 0x10) != native:
            return False
        go = reader.read_ptr(native + 0x20)
        if not go or reader.read_mem(go + 0x47, 1) != b'\x01' or runtime.class_name(actor) != spec[0]:
            return False
        offset = runtime.fields(actor).get('_fsm')
        state = reader.read_ptr(actor + offset) if offset is not None else 0
        return bool(state and reader.read_ptr(state + 0x18) == actor and reader.read_int(state + 0x10) in spec[3])


def wave_layout_verified(reader,runtime,manager):
    """Check the native subtraction once; never invoke a method or hash files."""
    key=(getattr(reader,'pid',0),getattr(reader,'module_base',0),getattr(reader,'_process_generation',0))
    old=getattr(reader,'_enemy_wave_layout',None)
    if old and old[0]==key:return old[1]
    valid=False
    try:
        if binding(reader).hud.attach_layout is not None:
            valid = all(verify_hud_read(reader, key) for key in
                        ('wave_positions', 'wave_center', 'wave_subtract', 'wave_distance'))
        else:
            rva=runtime.method(manager,'UpdateWavePositions',0)
            code=reader.read_mem(hud_function(reader, reader.module_base, rva),2048)
            # Native distance is WaveCenter - worldX. Verify both stores before culling.
            valid=bool(code and code.startswith(b'\x48\x8b\xc4') and b'\xf3\x0f\x11\x47\x6c' in code
                       and b'\xf3\x0f\x5c\x30\xf3\x0f\x11\x77\x68' in code)
    except (AttributeError,KeyError,ValueError,RuntimeError):pass
    reader._enemy_wave_layout=(key,valid)
    return valid

def enemy_snapshot(reader,managers,kingdom,fresh=False):
    process=(getattr(reader,'pid',0),getattr(reader,'module_base',0),getattr(reader,'_process_generation',0))
    scope=(*process,getattr(reader,'_scene_generation',0),managers,kingdom)
    now=time.monotonic()
    old=getattr(reader,'_enemy_frame_snapshot',None)
    if not fresh and old and old['scope']==scope and now-old['time']<=.1:return old
    runtime=reader._get_workshop_runtime()
    em=reader.read_ptr(managers+0x38)
    registered=set(hashset_items(reader,reader.read_ptr(em+0xC8) if em else 0))
    collections=[reader.read_ptr(kingdom+0x238) if kingdom else 0]
    if em:
        try:collections.append(reader.read_ptr(runtime.field(em,'_independentEnemies')))
        except (AttributeError,KeyError,RuntimeError):pass
    objects=registered.copy()
    objects.update(item for hs in collections for item in hashset_items(reader,hs))
    story = ()
    if getattr(reader, 'h_process', None) and kingdom:
        roster = getattr(reader, '_story_boss_roster', None)
        if roster is None:
            roster = reader._story_boss_roster = StoryBossRoster()
        story = roster.read(reader, runtime, scope, managers, kingdom, now)
        objects.update(story)
    story_names = {spec[0]:spec[1] for spec in STORY_BOSSES.values()} if story else {}
    metadata=getattr(reader,'_enemy_metadata',{}) if getattr(reader,'_enemy_metadata_key',None)==process else {}
    reader._enemy_metadata_key=process
    verified=wave_layout_verified(reader,runtime,em) if em and objects else False
    wave_distance_offset, wave_center_offset = (
        (0x78, 0x7C) if binding(reader).hud.attach_layout is not None else (0x68, 0x6C))
    records=[]
    for obj in objects:
        try:
            raw=reader.read_mem(obj,0x78)
            if raw and len(raw)==0x78:
                klass,native=struct.unpack_from('<Q',raw)[0],struct.unpack_from('<Q',raw,0x10)[0]
            else:
                raw=b'';klass,native=reader.read_ptr(obj),reader.read_ptr(obj+0x10)
            if not klass or not native:continue
            meta=metadata.get(klass)
            if meta is None:
                meta=(runtime.fields(obj),runtime.class_name(obj))
                metadata[klass]=meta
            fields,name=meta
            def field_value(key,fmt,default=None):
                offset=fields.get(key)
                if offset is None:return default
                size=struct.calcsize(fmt)
                data=raw[offset:offset+size] if 0<=offset<=len(raw)-size else reader.read_mem(obj+offset,size)
                return struct.unpack(fmt,data)[0] if data and len(data)==size else default
            is_enemy='_type' in fields and 'damageable' in fields
            kind=field_value('_type','<i',13) if is_enemy else 13
            damage=field_value('damageable' if 'damageable' in fields else '_damageable','<Q',0)
            wave_type=field_value('<waveType>k__BackingField','<i') if is_enemy else None
            estimate=None
            if (verified and is_enemy and kind in (0,1,2,3,4,7)
                    and fields.get('<distanceFromWaveCenter>k__BackingField')==wave_distance_offset
                    and fields.get('<WaveCenter>k__BackingField')==wave_center_offset
                    and wave_type is not None and wave_type>0):
                center=field_value('<WaveCenter>k__BackingField','<f')
                distance=field_value('<distanceFromWaveCenter>k__BackingField','<f')
                if center is not None and distance is not None and (center!=0 or distance!=0):
                    value=center-distance
                    if math.isfinite(value) and abs(value)<1000000:estimate=value
            story_name = story_names.get(name) if obj in story else None
            records.append(dict(obj=obj,native=native,kind=kind,boss=bool(story_name) or (is_enemy and kind in BOSS_KINDS),
                fields=fields,name=name,damage=damage,estimate=estimate,
                story_name=story_name,
                retreat=bool(field_value('<shouldRetreat>k__BackingField','<B',0)),
                standalone_spawn=is_enemy and obj in registered and
                (0<=kind<11 or name=='Lurker' or kind==14) and wave_type==0,
                wave=field_value('<waveID>k__BackingField','<i',None)))
        except (ValueError,KeyError,RuntimeError,struct.error):continue
    reader._enemy_metadata=metadata if len(metadata)<=256 else {}
    snapshot=dict(scope=scope,time=now,records=records)
    reader._enemy_frame_snapshot=snapshot
    return snapshot

def real_position(reader,row):
    if 'real_x' not in row:
        x=reader.get_transform_x(row['obj'])
        row['real_x']=x if x is not None and math.isfinite(x) else None
    return row['real_x']

def damage_info(reader,runtime,row):
    if 'hp' not in row:
        damage=row['damage']
        components={}
        if row['kind']==13 or not damage:
            components=attached_components(reader,runtime,row['obj'])
            damage=damage or components.get('Damageable',0)
        health=damage_health(reader,damage)
        if not health['health_known']:
            # Preserve existing numeric-only adapters/read fallbacks. A known
            # death flag always wins; missing new blocks never fabricate HP.
            hp=reader.read_int(damage+0x104) if damage else 0
            maximum=reader.read_int(damage+0x5C) if damage else 0
            if hp>0 and maximum>0:
                health.update(health_known=True,uses_hit_points=True,hp=hp,max_hp=max(hp,maximum))
        row.update(damage=damage,components=components,**health)
    return bool(row['damage'] and row.get('alive') is not False and row['health_known'])

def scan_enemies(reader,managers,kingdom,views,scan_boss,scan_greed,boss_names):
    left,right,on_boss,on_greed=[],[],[],[]
    snapshot=enemy_snapshot(reader,managers,kingdom,fresh=True)
    runtime=reader._get_workshop_runtime()
    camera_x,camera_w=views[0]['cam_x'],views[0]['cam_w']
    min_x,max_x=camera_x-camera_w/2,camera_x+camera_w/2
    seen=set()
    for row in snapshot['records']:
        boss=row['boss']
        if (boss and not scan_boss) or (not boss and not scan_greed) or (boss and row['retreat']):continue
        # Converted citizens, independent IEnemy and uninitialized waves always use real positions.
        if not boss and row['estimate'] is not None and not visible_in_views(views,row['estimate'],12.0):continue
        x=real_position(reader,row)
        if x is None or (not boss and not visible_in_views(views,x,2.0)):continue
        if not damage_info(reader,runtime,row) or row['damage'] in seen:continue
        seen.add(row['damage'])
        label=row.get('story_name') or enemy_name(row['kind'],(row['name'],*row['components']))
        in_tree = row['fields'].get('isInTree') if row['name'] == 'Lurker' else None
        if in_tree is not None and reader.read_mem(row['obj'] + in_tree, 1) == b'\1':
            label += ' · 树上'
        info=dict(uid=row['obj'],ptr=row['obj'],x=x,hp=row['hp'],max_hp=max(row['hp'],row['max_hp']),
            type=row['kind'],name=boss_names.get(row['kind'],label) if boss else label,
            _actor_pose=(row['obj'],row['native'],x),
            health_known=row['health_known'],uses_hit_points=row['uses_hit_points'])
        if boss:
            info['dist']=abs(x-camera_x)
            (on_boss if min_x<=x<=max_x else left if x<min_x else right).append(info)
        else:on_greed.append(info)
    left.sort(key=lambda row:row['dist']);right.sort(key=lambda row:row['dist'])
    reader._hud_hostile_damageables={row['damage'] for row in snapshot['records']
        if row['damage'] and (row['kind'] in (11,12) or row['name'] in ('GreedKnight','GreedArcher'))}
    return left,right,on_boss,on_greed

def map_enemy_positions(reader,managers,kingdom,bounds,type_rows=None,motion_rows=None):
    snapshot=enemy_snapshot(reader,managers,kingdom)
    runtime=reader._get_workshop_runtime()
    result=[];seen=set();motion=[];retreating=0
    for row in snapshot['records']:
        # A wave centre is a culling hint, never a map coordinate. During
        # preparation it can still belong to the previous wave/frontline.
        # The existing four-Hz map schedule bounds the extra Transform reads.
        live=bool(getattr(reader,'h_process',None))
        if live:
            go=reader.read_ptr(row['native']+0x20)
            active=reader.read_mem(go+0x47,1) if go else None
            # Same verified Unity activeInHierarchy cache used by native_site.
            # Pool members and unresolved activation do not represent a spawn.
            if active!=b'\x01':continue
        # A pooled actor can be reactivated between the world-bar scan and
        # this map pass. Reusing row.real_x would then keep its previous life
        # at the front. Refresh only this existing four-Hz map batch.
        x=reader.get_transform_x(row['obj']) if live else real_position(reader,row)
        if x is None or not math.isfinite(x) or not bounds[0]<=x<=bounds[1]:continue
        if live:
            if reader.read_ptr(row['obj']+0x10)!=row['native'] or reader.read_mem(go+0x47,1)!=b'\x01':continue
            offset=row.get('fields',{}).get('<waveID>k__BackingField')
            if offset is not None and row.get('wave') is not None:
                wave=reader.read_mem(row['obj']+offset,4)
                if not wave or len(wave)!=4 or struct.unpack('<i',wave)[0]!=row['wave']:continue
        if not damage_info(reader,runtime,row) or row['damage'] in seen:continue
        seen.add(row['damage']);result.append((x,row['boss']))
        retreating+=row.get('retreat') is True
        kind = map_enemy_type(row['kind'],(row.get('name'),*row.get('components',())))
        if type_rows is not None:type_rows.append((x,row['boss'],kind))
        motion.append(dict(uid=row['obj'],native=row.get('native'),x=x,
            boss=row['boss'],kind=kind,retreat=row.get('retreat',False),wave=row.get('wave'),
            standalone_spawn=row.get('standalone_spawn',False)))
    reader._map_enemy_motion=dict(scope=snapshot['scope'],time=snapshot['time'],rows=tuple(motion),retreating=retreating)
    if motion_rows is not None:motion_rows.extend(motion)
    return tuple(sorted(result))
