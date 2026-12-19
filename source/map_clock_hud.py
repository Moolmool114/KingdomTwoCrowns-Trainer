"""Read-only, scene-scoped island navigation and Director time snapshots."""
import math
from collections import OrderedDict
import logging
import struct
import time
import tkinter.font as tkfont
from PIL import Image, ImageTk
from pixel_map_art import make_landscape, landmark_sprite
from map_layout import arrange_landmarks, single_row_landmarks, overview_landmarks,anchored_landmarks,classic_combination_landmarks,map_view, normalized_zoom, content_view_bounds
from map_icon_assets import normalized_layout, normalized_pack, marker_color, PREFRAMED_PACKS
from map_site_catalog import DIRECT, resolve_site, native_site,site_category,normalized_categories,hermit_name
from map_site_catalog import pharaoh_landmark, pharaoh_prefab
from pharaoh_campaign import ISLAND_SAVE_DATA, ISLANDS, active_island, read_progress, stage_label, static_fields
from shop_catalog import shop_role,shop_stock,prefab_name,SHOP_NAMES
from map_interaction import draw_colored_label,draw_detail_popup,draw_map_totals,GroupLabel
from map_discovery import disclose_navigation,disclosed_popup
from blood_moon import BloodMoonSnapshot
from kingdom_panel import panel_layout,draw_panel,hide_panel
from map_visibility import MapVisibility,visible_popup
from hud_support import snapshot_signature

MAP_MODE_LABELS = {'panorama':'像素全景', 'icons':'地点图鉴', 'text':'文字地图', 'real':'实景缩略图（已探索）','atlas':'定位图谱','classic_combo':'经典组合'}
SEASON_NAMES={1:'夏',2:'秋',4:'冬',8:'春'}

def clock_caption(clock):
    return f"{clock['day']}日 {clock['text']}"+(' '+clock['season_text'] if clock.get('season_text') else '')

LABELS = {
    'Cabin': ('隐士屋', '#D8A8EF'), 'Statue': ('神像', '#D8A8EF'),
    'TimeStatue': ('沙漏', '#F5C86A'),
    'SteedSpawn': ('坐骑', '#91C58A'), 'DogSpawn': ('伙伴招募点', '#91C58A'),
    'Portal': ('传送门', '#DE8791'), 'BeggarCamp': ('流民营', '#91C58A'),
    'PayableGemChest': ('宝石箱', '#74CDD4'), 'Boat': ('船', '#A3BFC9'),
    'Lighthouse': ('灯塔', '#F5C86A'), 'Wharf': ('码头', '#A3BFC9'),
    'Teleporter': ('传送台', '#74CDD4'), 'TeleporterRift': ('裂隙', '#74CDD4'),
    'PayableShop': ('工具铺', '#A3BFC9'), 'PayableSidedShop': ('兵器铺', '#A3BFC9'),
    'PayableWorkshop': ('工坊', '#A3BFC9'), 'PayableBorder': ('前沿', '#F5C86A'),
    'PayableTeleporter': ('传送台', '#74CDD4'), 'BoatSummoningBell': ('召船钟', '#A3BFC9'),
    'BoatSailPosition': ('登船点', '#A3BFC9'),
}


class MapClockSnapshot:
    def __init__(self, game):
        self.game = game
        self.scope = None
        self.due = 0
        self.markers = ()
        self.bounds = None
        self.read_due = 0
        self.latest = None
        self.options = None
        self.forests = ()
        self.structures = ()
        self.season = 0
        self.enemy_due = 0
        self.enemies = ()
        self.targets = ()
        self.camp_counts = ()
        self.native_scene = None
        self.facility_levels = ()
        self.shop_stocks = ()
        self.blood_moon=BloodMoonSnapshot(game)
        self.island_seed=None
        self.unit_reader=None
        self.clock_due=0.
        self.clock=None
        self.companion_due=0.
        self.companion_roster=()
        self.enemy_tracks=()
        self.position_times={}

    def season_summary(self,r,director):
        now=time.monotonic();key=(self.scope,director)
        if now<getattr(self,'_season_read_due',0) and key==getattr(self,'_season_key',None):return self._season_text
        self._season_key=key;self._season_read_due=now+1
        self._season_text=self._read_season_summary(r,director)
        return self._season_text

    def _read_season_summary(self,r,director):
        """Actual configured year/season cycles; no hardcoded 16-day calendar."""
        g=self.game
        fields=r.fields(director) if hasattr(r,'fields') else {}
        required=('_currentSeason','_currentLevelConfig','_currentYear','<CurrentSeasonStartDay>k__BackingField','_startDay','_islandDays')
        if any(key not in fields for key in required):return ''
        season=g.read_int(director+fields['_currentSeason'])
        label=SEASON_NAMES.get(season,'')
        if not label:return ''
        config=g.read_ptr(director+fields['_currentLevelConfig'])
        cf=r.fields(config) if config else {};field='landCycleData'
        if fields.get('_usingAlternateLandData') is not None and g.read_byte(director+fields['_usingAlternateLandData']):
            alternate=g.read_ptr(config+cf.get('alternateLandCycleData',0)) if cf.get('alternateLandCycleData') else 0
            if r.class_name(alternate)=='LandData':field='alternateLandCycleData'
        if field not in cf:return label
        land=g.read_ptr(config+cf[field]);lf=r.fields(land) if land else {}
        if r.class_name(land)!='LandData' or 'yearData' not in lf:return label
        years=self.objects(r,g.read_ptr(land+lf['yearData']))
        year_index=g.read_int(director+fields['_currentYear'])
        if not years or not 0<=year_index<len(years):return label
        year=years[year_index];yf=r.fields(year);records=[]
        for key in ('summerData','autumnData','winterData','springData'):
            if key not in yf:continue
            data=g.read_ptr(year+yf[key])
            if r.class_name(data)!='SeasonData':continue
            sf=r.fields(data)
            if 'season' not in sf or 'cycleData' not in sf:continue
            code=g.read_int(data+sf['season']);duration=0;valid=True
            # Init expands numCycles into this list. TotalNumDays sums the
            # three actual day counts for each cycle; multiplying again is wrong.
            cycles=self.objects(r,g.read_ptr(data+sf['cycleData']))
            for cycle in cycles:
                names=r.fields(cycle)
                if r.class_name(cycle)!='CycleData' or any(k not in names for k in ('numRegularDays','numBossDays','numRecoveryDays')):
                    valid=False;break
                counts=[g.read_int(cycle+names[k]) for k in ('numRegularDays','numBossDays','numRecoveryDays')]
                if any(not 0<=v<=100000 for v in counts):valid=False;break
                duration+=sum(counts)
            if valid and duration>0 and code in SEASON_NAMES:records.append((code,duration))
        if not records:return label
        if len({code for code,_ in records})==1:return label+'·固定'
        matches=[i for i,(code,_) in enumerate(records) if code==season]
        if len(matches)!=1:return label
        index=matches[0];next_code=records[(index+1)%len(records)][0]
        if index==len(records)-1 and year_index+1<len(years):
            next_year=years[year_index+1];next_fields=r.fields(next_year)
            for key in ('summerData','autumnData','winterData','springData'):
                if key not in next_fields:continue
                data=g.read_ptr(next_year+next_fields[key])
                if r.class_name(data)!='SeasonData':continue
                data_fields=r.fields(data)
                if 'season' in data_fields:
                    candidate=g.read_int(data+data_fields['season'])
                    if candidate in SEASON_NAMES:next_code=candidate;break
        if next_code==season:return label
        start=g.read_int(director+fields['<CurrentSeasonStartDay>k__BackingField'])
        calendar=g.read_int(director+fields['_startDay'])+g.read_int(director+fields['_islandDays'])
        network=fields.get('_networkDaysInReign')
        if network is not None and g.read_int(director+network)>0:calendar=g.read_int(director+network)
        remaining=start+records[index][1]-calendar
        if not 0<=remaining<=100000:return label
        return f'{label}→{SEASON_NAMES[next_code]}{remaining}天'

    def facility_level(self,r,obj,identity):
        if r.class_name(obj) not in ('Wall','Tower','Farmhouse','Castle','PayableUpgrade','PayableShop','PayableSidedShop'):return None
        candidates=[obj]
        for _,native in struct.iter_unpack('<I4xQ',identity[3]):
            managed=self.game.read_ptr(self.game.read_ptr(native+0x18))
            if managed and self.game.read_ptr(managed+0x10)==native:candidates.append(managed)
        for candidate in candidates:
            kind=r.class_name(candidate)
            if kind not in ('Wall','Tower','Farmhouse','Castle'):continue
            offset=r.fields(candidate).get('level')
            if offset is None:continue
            level=self.game.read_int(candidate+offset)
            if 0<=level<=100:return level+1 if kind=='Castle' else level
        return None

    def site_identity(self,obj):
        # Offline mock readers retain their collection fixtures; the live reader
        # requires a valid, active native object and scene identity.
        if not hasattr(self.game,'read_byte'):return obj,0,'',b''
        return native_site(self.game,obj)

    def site_values(self,r,obj,kind):
        g=self.game;fields=r.fields(obj) if hasattr(r,'fields') else {};values={}
        for name in ('hermitType','_hermitType','deity','steedType'):
            if name in fields:values['hermitType' if name=='_hermitType' else name]=g.read_int(obj+fields[name])
        for name in ('isStable','isHornUpgrade'):
            if name in fields:values[name]=bool(g.read_byte(obj+fields[name]))
        if kind=='SteedSpawn' and 'steeds' in fields:
            array=g.read_ptr(obj+fields['steeds']);count=g.read_int(array+0x18) if array else 0
            raw=g.read_mem(array+0x20,count*8) if 0<count<=64 and r.class_name(array)=='Steed[]' else None
            if raw and len(raw)==count*8:
                values['steeds']=tuple(self.site_values(r,p,'Steed').get('steedType')
                    for p, in struct.iter_unpack('<Q',raw) if p and r.class_name(p)=='Steed')
        if kind in ('PayableShop','PayableSidedShop') and 'itemPrefab' in fields:
            item=g.read_ptr(obj+fields['itemPrefab'])
            if item:values['itemType']=r.class_name(item)
        return values

    def resolve_object(self,r,obj,identity):
        kind=r.class_name(obj);raw=identity[2]
        values=self.site_values(r,obj,kind)
        # Generic upgrade targets carry the real building components on the same
        # GameObject. Never classify using a future upgrade or a nearby building.
        if kind=='PayableUpgrade':
            for _,native in struct.iter_unpack('<I4xQ',identity[3]):
                managed=self.game.read_ptr(self.game.read_ptr(native+0x18))
                if not managed or self.game.read_ptr(managed+0x10)!=native:continue
                attached=r.class_name(managed)
                if attached in DIRECT and attached not in ('Hermit','Steed'):
                    result=resolve_site(attached,raw,self.site_values(r,managed,attached))
                    if result:return result
        result=resolve_site(kind,raw,values)
        if result is None and hasattr(r,'text'):
            klass=self.game.read_ptr(obj)
            for _ in range(12):
                if not klass:break
                if r.text(self.game.read_ptr(klass+0x10))=='Payable':
                    values['is_payable']=True;result=resolve_site(kind,raw,values);break
                klass=self.game.read_ptr(klass+0x58)
        return result

    def pharaoh_site(self, runtime, obj, identity):
        return pharaoh_landmark(self.game, runtime, obj, identity)

    def pharaoh_persistents(self):
        from entity_hud import hashset_items

        game = self.game
        static = static_fields(game, ISLAND_SAVE_DATA, b'IslandSaveData')
        return hashset_items(game, game.read_ptr(static + 0x48)) if static else ()

    def record_pharaoh_site(self, runtime, obj, scene, bounds, records, audit):
        """Return the named component, even if another registry found the site."""
        identity = self.site_identity(obj)
        if not identity or identity[1] != scene:
            return 0
        story = self.pharaoh_site(runtime, obj, identity)
        if not story:
            return 0
        found, (label, _, color) = story
        x = self.game.get_transform_x(found)
        if x is not None and math.isfinite(x) and bounds[0] <= x <= bounds[1]:
            if identity[0] not in records or records[identity[0]][0] < 2:
                records[identity[0]] = (2, (label,x,color), (found,label,x,self.game.read_ptr(found+0x10)))
                audit.append((runtime.class_name(found),identity[2],label,round(x,3)))
        return found

    def read_enemies(self, managers):
        """Bounded, read-only snapshot of the registered enemies, across the island."""
        from entity_hud import map_enemy_positions
        motion=[]
        result=map_enemy_positions(self.game,managers,self.game.read_ptr(managers+0x58),self.bounds,motion_rows=motion)
        self.enemy_tracks=tuple((r['x'],r['boss'],r['kind'],r['uid'],r['native'],r['wave']) for r in motion)
        self.enemy_types=tuple(r[:3] for r in self.enemy_tracks) if getattr(self,'advisor_types',False) else ()
        return result

    def read_companions(self,r,kingdom,now):
        g=self.game
        if now>=self.companion_due:
            self.companion_due=now+.24
            roster=[]
            for offset,kind in ((0x170,'Hermit'),(0xA0,'Dog')):
                for obj in self.objects(r,g.read_ptr(kingdom+offset))[:64]:
                    native=g.read_ptr(obj+0x10) if obj else 0
                    if not native or r.class_name(obj)!=kind:continue
                    if kind=='Hermit':
                        identity=self.site_identity(obj)
                        if not identity or identity[1]!=self.native_scene:continue
                        name=hermit_name(g,r,obj)
                    else:
                        dog_kind=g.read_int(obj+0x110)
                        if dog_kind==0:continue
                        name='狼崽' if dog_kind==1 else '伙伴'
                    roster.append((obj,native,kind,name))
            self.companion_roster=tuple(roster)
        dogs,hermits=[],[]
        for obj,native,kind,name in self.companion_roster:
            if g.read_ptr(obj+0x10)!=native:continue
            x=g.get_transform_x(obj)
            if x is None or not math.isfinite(x) or not self.bounds[0]<=x<=self.bounds[1]:continue
            if kind=='Hermit':hermits.append((obj,name,x,native))
            else:dogs.append((name,x,'#91C58A',obj,native))
        return tuple(dogs),tuple(hermits)

    def objects(self, runtime, obj):
        g = self.game
        kind = runtime.class_name(obj)
        if kind == 'List`1':
            count, array = g.read_int(obj+0x18), g.read_ptr(obj+0x10)
            if array and 0 <= count <= 512:
                return [g.read_ptr(array+0x20+i*8) for i in range(count)]
        elif kind == 'HashSet`1':
            count, slots = g.read_int(obj+0x24), g.read_ptr(obj+0x18)
            if slots and 0 <= count <= 512:
                return [g.read_ptr(slots+0x28+i*16) for i in range(count)
                        if g.read_int(slots+0x20+i*16) >= 0]
        elif kind in DIRECT or kind in LABELS or kind=='PayableUpgrade':
            return [obj]
        elif kind.endswith('[]') and (kind[:-2] in DIRECT or kind[:-2] in ('Payable','PayableUpgrade')):
            count = g.read_int(obj+0x18)
            if 0 <= count <= 4096:
                raw = g.read_mem(obj+0x20,count*8)
                if raw is not None and len(raw) == count*8:
                    return [row[0] for row in struct.iter_unpack('<Q',raw) if row[0]]
        return []

    def _scan_map_roster(self,r,managers,kingdom,scope):
        g=self.game
        world = g.read_ptr(managers+0x20)
        self.island_seed=None
        try:
            mf=r.fields(managers);level=g.read_ptr(managers+mf['_level']);lf=r.fields(level)
            if r.class_name(level)=='Level':self.island_seed=g.read_int(level+lf['<cachedCurrentLevelSeed>k__BackingField'])
        except (KeyError,RuntimeError,AttributeError):pass
        bounds = g.read_ptr(world+0x78)
        left, right = g.read_float(bounds+0x10), g.read_float(bounds+0x14)
        if not (math.isfinite(left) and math.isfinite(right) and -100000 < left < right < 100000):
            self.bounds, self.markers = None, ()
        else:
            self.bounds = (left, right)
            markers = []
            targets, camp_counts = [], []
            facility_levels=[];shop_stocks=[]
            site_audit=[]
            player_identity=self.site_identity(scope[3])
            current_scene=player_identity[1] if player_identity else None
            self.native_scene=current_scene
            site_records={}
            ridden={g.read_ptr(scope[3]+0x1B8)}
            castle = g.read_ptr(kingdom+0x360)
            castle_x = g.get_transform_x(castle) if castle and g.read_ptr(castle+0x10) else None
            if castle_x is not None and math.isfinite(castle_x) and left <= castle_x <= right:
                markers.append(('王城',castle_x,'#F5C86A'))
                targets.append((castle,'王城',castle_x,g.read_ptr(castle+0x10)))
                castle_identity=self.site_identity(castle)
                if castle_identity:
                    level=self.facility_level(r,castle,castle_identity)
                    if level is not None:facility_levels.append(('王城',castle_x,level))
            seen = set()
            collections = [g.read_ptr(kingdom+offset) for offset in
                (0x168,0x178,0x180,0x188,0x190,0x198,0x1A0,0x1A8,0x1D0,0x278,0x290,0x298,0x2A0,0x2B8,0x2C0)]
            # These two sites must come from their own current-island registries,
            # rather than inferring the kind from proximity, artwork or a bucket.
            fields=r.fields(kingdom) if hasattr(r,'fields') else {}
            for name in ('dogSpawns','<BeggarCamps>k__BackingField'):
                offset=fields.get(name)
                if offset is not None:collections.append(g.read_ptr(kingdom+offset))
            for name,offset in fields.items():
                if any(token in name.lower() for token in ('chest','statue','cabin','monument','puzzle','portal','shrine','steedspawn')):
                    collections.append(g.read_ptr(kingdom+offset))
            payable_manager = g.read_ptr(managers+0x90)
            if r.class_name(payable_manager) == 'PayableManager':
                collections.append(g.read_ptr(payable_manager+0x20))
            pharaoh = active_island(g, scope) is not None
            # Registered current-island collections, including multiple camps/portals.
            for collection in collections:
                for obj in self.objects(r,collection):
                    yield
                    if obj in seen or not g.read_ptr(obj+0x10):
                        continue
                    seen.add(obj)
                    kind = r.class_name(obj)
                    if kind=='Hermit':continue  # Moving hermits are refreshed below.
                    # These are parallax backdrop decorations, unlike payables
                    # on the walking plane. Their X changes with the camera.
                    if kind in ('Monument','MonumentVolcano','SpringEdictMonument'):continue
                    if kind=='Steed' and obj in ridden:continue
                    identity=self.site_identity(obj)
                    if not identity or current_scene is None or identity[1]!=current_scene:continue
                    story=self.pharaoh_site(r,obj,identity) if pharaoh else None
                    site_obj,result=story if story else (obj,self.resolve_object(r,obj,identity))
                    if not result:continue
                    label,icon,color=result
                    x = g.get_transform_x(obj)
                    if x is not None and math.isfinite(x) and left <= x <= right:
                        priority=2 if story else 0 if kind=='PayableUpgrade' else 1
                        previous=site_records.get(identity[0])
                        if previous is None or priority>previous[0]:
                            site_records[identity[0]]=(priority,(label,x,color),(site_obj,label,x,g.read_ptr(site_obj+0x10)))
                        site_audit.append((kind,identity[2],label,round(x,3)))
                        level=self.facility_level(r,obj,identity)
                        if level is not None:facility_levels.append((label,x,level))
                        if kind=='BeggarCamp':
                            field=r.fields(obj).get('_beggars')
                            if field is not None:
                                candidates=self.objects(r,g.read_ptr(obj+field))
                                count=0
                                for p in set(candidates):
                                    if not p or not g.read_ptr(p+0x10):continue
                                    member=self.site_identity(p)
                                    if member and member[1]==current_scene:count+=1
                                camp_counts.append((x,count))
                        elif kind=='CitizenHousePayable':
                            offset=r.fields(obj).get('<_numberOfAvailableCitizens>k__BackingField')
                            if offset is not None:
                                count=g.read_int(obj+offset)
                                if 0<=count<=1000:camp_counts.append((x,count))
                        elif kind in ('PayableShop','PayableSidedShop'):
                            fields=r.fields(obj);item=g.read_ptr(obj+fields['itemPrefab']) if 'itemPrefab' in fields else 0
                            role=shop_role(identity[2],prefab_name(g,item),r.class_name(item))
                            if role:
                                count=shop_stock(g,r,obj,self.objects,current_scene,self.site_identity)
                                shop_stocks.append((x,role,count))
            if pharaoh and current_scene is not None:
                for persistent in self.pharaoh_persistents():
                    yield
                    native = g.read_ptr(persistent + 0x10)
                    go = g.read_ptr(native + 0x20) if native else 0
                    if not go or go in site_records and site_records[go][0] == 2:
                        continue
                    name = g.read_ptr(go + 0x50)
                    if not name or not pharaoh_prefab(r.text(name)):
                        continue
                    obj = self.record_pharaoh_site(r, persistent, current_scene, (left, right), site_records, site_audit)
                    if obj and r.class_name(obj) in ('SphinxPuzzleController', 'DuatKeyPuzzleController'):
                        offset = r.fields(obj).get('<puzzleShards>k__BackingField')
                        shard_list = g.read_ptr(obj + offset) if offset is not None else 0
                        for shard in self.objects(r, shard_list)[:8]:
                            self.record_pharaoh_site(r, shard, current_scene, (left, right), site_records, site_audit)
            for _,marker,target in site_records.values():
                # The authoritative castle marker may already be present.
                if not any(m[0]==marker[0] and abs(m[1]-marker[1])<.01 for m in markers):
                    markers.append(marker);targets.append(target)
            self.markers = tuple(sorted(markers,key=lambda row:row[1]))
            self.targets, self.camp_counts = tuple(targets), tuple(camp_counts)
            self.facility_levels=tuple(dict.fromkeys(facility_levels))
            self.shop_stocks=tuple(dict.fromkeys(shop_stocks))
            audit_logger=logging.getLogger('KingdomTrainer')
            if audit_logger.isEnabledFor(logging.DEBUG):
                # Moving mounts are not changes to the island's static sites.
                static_audit=tuple(row for row in site_audit if not any(str(v)=='Steed' for v in row))
                audit=(scope,static_audit)
                if audit!=getattr(self,'_site_audit',None):
                    audit_logger.debug('[MAP_SITES] static=%s',static_audit)
                    self._site_audit=audit
            # Forest's linked list is ordered by world X. Read its two ends,
            # never traverse thousands of trees or manipulate the camera.
            forests = []
            for forest in self.objects(r,g.read_ptr(world+0x68)):
                yield
                if r.class_name(forest) != 'Forest':
                    continue
                items = g.read_ptr(forest+0x28)
                if r.class_name(items) != 'LinkedList`1' or not 0 < g.read_int(items+0x18) < 100000:
                    continue
                first = g.read_ptr(items+0x10)
                last = g.read_ptr(first+0x20)
                rects = [g.read_ptr(node+0x28) for node in (first,last)]
                if not all(r.class_name(item)=='ForestItem' for item in rects):
                    continue
                starts = [g.read_float(item+0x48) for item in rects]
                ends = [g.read_float(item+0x48)+g.read_float(item+0x50) for item in rects]
                a,b = max(left,min(starts)),min(right,max(ends))
                if math.isfinite(a) and math.isfinite(b) and a < b:
                    forests.append((a,b))
            self.forests = tuple(forests)
            structures = []
            for offset,label,kind in ((0x278,'城墙','Wall'),(0x298,'箭塔','Tower'),
                                      (0x290,'农庄','Farmhouse')):
                for obj in self.objects(r,g.read_ptr(kingdom+offset))[:256]:
                    yield
                    if not g.read_ptr(obj+0x10) or r.class_name(obj)!=kind:
                        continue
                    if kind=='Wall' and g.read_int(obj+0x50) <= 0:
                        continue
                    if kind=='Tower' and g.read_int(obj+0x20) <= 0:
                        continue
                    x = g.get_transform_x(obj)
                    if x is not None and math.isfinite(x) and left <= x <= right:
                        structures.append((x,label))
            self.structures = tuple(structures)
            self.season = g.read_int(world+0x128)

    def _advance_map_roster(self,r,managers,kingdom,scope):
        """Publish complete rosters atomically; never block a frame for all sites."""
        import copy
        now=time.monotonic();budget=getattr(self,'scan_budget_ms',0)
        if not getattr(self,'_map_scan_job',None) and now>=self.due:
            staged=copy.copy(self)
            self._map_scan_staged=staged
            self._map_scan_job=staged._scan_map_roster(r,managers,kingdom,scope)
        job=getattr(self,'_map_scan_job',None)
        if job is None:return
        started=time.perf_counter();steps=0
        try:
            while not budget or not steps or (time.perf_counter()-started)*1000<budget:
                next(job);steps+=1
        except StopIteration:
            staged=self._map_scan_staged
            for name in ('markers','bounds','targets','camp_counts','facility_levels','shop_stocks',
                         'forests','structures','season','island_seed','native_scene','_site_audit'):
                if hasattr(staged,name):setattr(self,name,getattr(staged,name))
            self._map_scan_job=self._map_scan_staged=None;self.due=time.monotonic()+2
        self.scan_last_ms=(time.perf_counter()-started)*1000

    def read(self, managers, kingdom, show_map=True, show_clock=True, show_enemies=True, show_workers=False, show_farmers=False):
        g = self.game
        scope = g.scene_identity()
        if not scope:
            return None
        if scope != self.scope:
            self._map_scan_job=self._map_scan_staged=None
            self.scope, self.due, self.markers, self.bounds = scope, 0, (), None
            self.read_due, self.latest = 0, None
            self.clock_due,self.clock=0.,None
            self.companion_due,self.companion_roster=0.,()
            self.forests, self.structures = (), ()
            self.enemy_due, self.enemies = 0, ()
            self.enemy_tracks=()
            self.position_times={}
            self.targets, self.camp_counts = (), ()
            self.native_scene = None
            self.facility_levels = ()
            if self.unit_reader is not None:self.unit_reader.clear()
        if show_map:
            self._advance_map_roster(g._get_workshop_runtime(),managers,kingdom,scope)
        else:self._map_scan_job=self._map_scan_staged=None
        options = (show_map,show_clock,show_enemies,show_workers,show_farmers,getattr(self,'advisor_types',False))
        now = time.perf_counter()
        if now < self.read_due and options == self.options:
            return self.latest
        changed=options!=self.options
        work_started=time.perf_counter()
        self.options = options
        r = g._get_workshop_runtime()
        if show_clock and (changed or now>=self.clock_due):
            self.clock_due=now+.1
            clock=None
            director = g.read_ptr(managers+0x30)
            if r.class_name(director) == 'Director':
                hour, day = g.read_float(director+0xB8), g.read_int(director+0xA8)
                if math.isfinite(hour) and 0 <= hour <= 24 and 0 <= day < 100000:
                    minutes = int(hour*60)%1440
                    clock = {'day': day, 'text': f'{minutes//60:02d}:{minutes%60:02d}'}
                    clock['season_text']=self.season_summary(r,director)
                    moon=self.blood_moon.read(r,managers,director,scope)
                    if moon:clock['blood_moon']=moon
            self.clock=clock
        player_x = g.get_transform_x(scope[3]) if show_map else None
        if show_map and show_enemies and self.bounds:
            if changed or now >= self.enemy_due:
                enemy_started=time.perf_counter()
                self.enemies = self.read_enemies(managers)
                self.position_times['enemies']=time.perf_counter()
                self.enemy_due=now+max(.08,min(.25,(time.perf_counter()-enemy_started)*12))
        else:
            self.enemy_due, self.enemies = 0, ()
            self.enemy_tracks=()
            self.position_times.pop('enemies',None)
        units=()
        if show_map and (show_workers or show_farmers) and self.bounds:
            from map_units import MapUnitSnapshot
            if self.unit_reader is None:self.unit_reader=MapUnitSnapshot()
            units=self.unit_reader.read(g,r,kingdom,self.bounds,self.native_scene,scope,show_workers,show_farmers,now)
            self.position_times['units']=self.unit_reader.position_stamp
        elif self.unit_reader is not None:self.unit_reader.clear()
        companions=hermits=()
        if show_map and self.bounds:
            if changed:self.companion_due=0.
            companions,hermits=self.read_companions(r,kingdom,now)
            self.position_times['companions']=time.perf_counter()
        if g.scene_identity() != scope:
            self.scope, self.markers, self.bounds = None, (), None
            return None
        self.read_due=now+(max(.034,min(.10,(time.perf_counter()-work_started)*6)) if show_map else .1)
        self.latest = {'clock':self.clock if show_clock else None, 'bounds':self.bounds if show_map else None,
                'markers':self.markers if show_map else (), 'player_x':player_x,
                'forests':self.forests if show_map else (), 'structures':self.structures if show_map else (),
                'season':self.season, 'companions':tuple(r[:3] for r in companions), 'hermit_targets':hermits,
                'enemies':self.enemies if show_map and show_enemies else (), '_scope':scope}
        if show_map:
            self.latest.update(_position_times=dict(self.position_times),_moving_dogs=companions,
                               _moving_enemies=self.enemy_tracks)
            progress = read_progress(g, scope)
            if progress is not None:
                self.latest['pharaoh_progress'] = (progress.island, progress.quests[progress.island])
        if units:self.latest['units']=units
        self.latest['_island_seed']=self.island_seed
        self.latest.update(camp_counts=self.camp_counts if show_map else (),_targets=self.targets if show_map else ())
        self.latest['facility_levels']=self.facility_levels if show_map else ()
        self.latest['shop_stocks']=self.shop_stocks if show_map else ()
        return self.latest


def navigation_height(width,mode='panorama',zoom=1,compact=False,collapsed=False):
    if collapsed:return 24
    # Three complete readable lines need a real band; the HUD uses this same
    # height to reserve the mount stamina and shortcut area above the map.
    if mode in ('panorama','icons','real'):return 272 if compact else 302
    if compact:return 316 if mode=='atlas' else (180 if mode=='text' else 216)
    return 344 if mode=='atlas' else (200 if mode=='text' else 282)


def draw_clock(canvas,clock,width,font):
    if clock:
        clock_y=max(48,getattr(canvas,'_stats_panel_bottom',0)+8)
        from hud_layout import card
        with card(canvas,'clock',(max(8,width-298),clock_y,width-12,clock_y+32),width,
                getattr(canvas,'_hud_view_height',1080),getattr(canvas,'_hud_map_height',0)):
            canvas.create_rectangle(width-212,clock_y,width-12,clock_y+32,fill='#262A31',outline='#B99359',width=2)
            canvas.create_text(width-112,clock_y+16,text=clock_caption(clock),fill='#F5DCA7',font=(font,-14),width=184)
            moon=clock.get('blood_moon')
            if moon:
                color='#FF8A80' if moon.get('urgent') else '#E4AAA5'
                canvas.create_rectangle(max(8,width-298),clock_y,width-220,clock_y+32,fill='#321E26',outline='#8E5257',width=1,tags='blood_moon')
                canvas.create_text(max(47,width-259),clock_y+16,text=moon['text'],fill=color,font=(font,-12),tags='blood_moon')


def draw_navigation(canvas,data,width,height,font,*args,focus=None,native_focus=False,**kwargs):
    """Reuse an unchanged map independently of moving world HP bars."""
    from map_focus_hud import draw_map_focus
    cached=hasattr(canvas,'begin_cached_section')
    if not cached:
        _draw_navigation_frame(canvas,data,width,height,font,*args,**kwargs)
        draw_map_focus(canvas,focus,canvas._map_focus_projection,native=native_focus)
        return
    from ui_language import current_language
    mode=kwargs.get('mode',args[2] if len(args)>2 else 'panorama')
    stable=data
    if data and mode!='real':
        stable={k:v for k,v in data.items() if k not in ('cam_x','cam_w','camera_views') and
                not(k=='players' and len(v)<=1)}
    signature=(width,height,font,current_language(),getattr(canvas,'_map_fast_layer',False),
               snapshot_signature((stable,args,kwargs)))
    attributes=('_map_hitboxes','_map_details','_map_remaining_counts','_information_panel_bounds','_map_gesture_area',
                '_minimap_wave_bounds','_map_focus_projection')
    if not canvas.begin_cached_section('navigation',signature):
        for name,value in getattr(canvas,'_navigation_section_outputs',{}).items():setattr(canvas,name,value)
    else:
        try:
            _draw_navigation_frame(canvas,data,width,height,font,*args,**kwargs)
            canvas._navigation_section_outputs={name:getattr(canvas,name,None) for name in attributes}
            canvas.end_cached_section('navigation',signature)
        except BaseException:
            canvas._section=None;canvas._section_cache.pop('navigation',None)
            raise
    draw_map_focus(canvas,focus,canvas._map_focus_projection,native=native_focus)


def _draw_navigation_frame(canvas,data,width,height,font,show_map,show_clock,mode='panorama',theme='classic',zoom=1.0,icon_layout='classic',icon_pack='builtin',background=True,show_enemies=True,categories=None,show_levels=True,show_wall_health=True,pan_center=None,detail_popup=None,fog=False,collapsed=False,information=False,management=...,information_background=True,label_background=True,show_zero_level=True,show_trees=True,enemy_types=False,facility_stock=(),garrisons=(),garrison_details=False,*,management_text_background=True,facility_text_background=True):
    if show_map and data and (not show_zero_level or not show_trees):
        visibility=getattr(canvas,'_map_visibility',None)
        if visibility is None:visibility=canvas._map_visibility=MapVisibility()
        data=visibility.select(data,show_zero_level,show_trees)
        detail_popup=visible_popup(detail_popup,data)
    if data and enemy_types:data=dict(data,_enemy_type_display=True)
    if fog and data:
        from map_discovery import known_x
        ranges=data.get('_fog_ranges',data.get('explored_ranges',()))
        facility_stock=tuple(r for r in facility_stock if known_x(r['x'],ranges))
    footer=(information and management is not ... or bool(facility_stock)) and not (show_map and collapsed)
    original=data
    if data and garrisons:data=dict(data,_front_garrisons=tuple(garrisons))
    if data and garrison_details:data=dict(data,_garrison_details=True)
    if footer and data:data=dict(data,_information_footer=True)
    _draw_navigation(canvas,data,width,height,font,show_map,show_clock,mode,theme,zoom,icon_layout,icon_pack,
        background,show_enemies,categories,show_levels,show_wall_health,pan_center,detail_popup,fog,collapsed,information,label_background)
    canvas._information_panel_bounds=None
    if not footer:hide_panel(canvas)
    if footer:
        visible=disclose_navigation(original,fog)
        plan=panel_layout(canvas,management if information else None,visible,width,bool((data or {}).get('_compact')),font,
            facilities=facility_stock,supplies_only=not information)
        draw_panel(canvas,plan,height-plan['height'],width,information_background,
                   management_text_background=management_text_background,
                   facility_text_background=facility_text_background)


def _draw_navigation(canvas,data,width,height,font,show_map,show_clock,mode='panorama',theme='classic',zoom=1.0,icon_layout='classic',icon_pack='builtin',background=True,show_enemies=True,categories=None,show_levels=True,show_wall_health=True,pan_center=None,detail_popup=None,fog=False,collapsed=False,information=False,label_background=True):
    if information and data:data=dict(data,_information=True)
    canvas._map_hitboxes=[]
    canvas._map_details=[]
    canvas._map_gesture_area=None
    canvas._map_remaining_counts=None
    canvas._minimap_wave_bounds=None
    canvas._map_focus_projection=None
    if not data: return
    data=disclose_navigation(data,fog)
    detail_popup=disclosed_popup(detail_popup,data)
    compact=data.get('_compact',False)
    clock=data.get('clock')
    if show_clock:draw_clock(canvas,clock,width,font)
    bounds=data.get('bounds')
    if not show_map or not bounds: return
    if collapsed:
        draw_folded_navigation(canvas,data,width,height,font,background)
        return
    x0,y0=6,height-navigation_height(width,mode,zoom,compact)
    left,right=x0+16,width-22
    canvas._minimap_wave_bounds=(left,y0+59,right,y0+91)
    plot_width=max(1,round(right-left))
    zoom=normalized_zoom(zoom)
    icon_layout=normalized_layout(icon_layout)
    icon_pack=normalized_pack(icon_pack)
    if background:
        canvas.create_rectangle(x0,y0,width-6,height-4,fill='#17272E',outline='#B99359',width=2)
    heading = canvas.create_text(x0+12,y0+14,text='岛屿导览 · '+MAP_MODE_LABELS.get(mode,'像素全景')+f' · {zoom:g}×',anchor='w',fill='#F5DCA7',font=(font,-16))
    # R177: zoom is a multiplier of the same static overview bounds at every
    # level.  Previously 1x fitted visible content while >1x silently jumped
    # back to raw level bounds, making 1x/2x/4x inconsistent steps.
    if zoom>1 or (zoom==1 and mode in ('panorama','icons','classic_combo')):
        bounds=content_view_bounds(bounds,data)
    lo,hi=bounds
    player=data.get('player_x')
    view_lo,view_hi=map_view(bounds,pan_center if pan_center is not None else player,zoom,plot_width)
    canvas._map_gesture_area=(x0,max(0,y0),width-6,height-4,left,right,view_lo,view_hi,zoom,data.get('_scope'))
    def screen(x):return round(left+(x-view_lo)/(view_hi-view_lo)*(right-left))
    garrison_widths={}
    wall_labels={}
    if show_wall_health or data.get('_front_garrisons'):
        for side, px, anchor in (('左侧',left,'w'),('右侧',right,'e')):
            wall=data.get('front_walls',{}).get(side)
            text=f'{side}前沿  {wall["hp"]}/{wall["peak_max_hp"]}' if wall else f'{side}前沿  '+('未探索' if side in data.get('_undiscovered_walls',()) else '无城墙')
            ratio=wall['hp']/max(1,wall['peak_max_hp']) if wall else 1
            color='#FFB4A8' if ratio<.35 else '#F5DCA7'
            if show_wall_health:
                canvas.create_text(px,y0+37,text=text,anchor=anchor,fill=color,
                    font=(font,-12 if compact else -14),tags='map_front_wall_health')
                wall_labels[side]=text
            row=next((r for r in data.get('_front_garrisons',()) if r.get('side')==side and wall and
                abs(r.get('x',1e9)-wall.get('x',-1e9))<.1),None)
            if row:
                from campaign_hud import front_row
                garrison_widths[side]=front_row(canvas,row,px,y0+((54 if compact else 57) if show_wall_health else 37),anchor,font,(right-left)/2-12)
    def within(row):return row[0]!='猎犬' and view_lo<=row[1]<=view_hi
    selected=normalized_categories(categories)
    all_markers=[row for row in data.get('markers',()) if row[0]!='猎犬' and site_category(row[0]) in selected and isinstance(row[1],(int,float)) and math.isfinite(row[1])]
    if zoom>1 and width>=900:
        west=sum(row[1]<view_lo for row in all_markers)
        east=sum(row[1]>view_hi for row in all_markers)
        canvas._map_remaining_counts=(west,east)
        count_y=y0+(54 if compact else 57) if show_wall_health else y0+37
        for side,px,anchor,count,caption in (('left',left,'w',west,f'← {west}处'),('right',right,'e',east,f'{east}处 →')):
            shift=garrison_widths.get('左侧' if side=='left' else '右侧',0)
            canvas.create_text(px+(shift+12 if shift else 0)*(1 if side=='left' else -1),count_y,text=caption,anchor=anchor,fill='#A3BFC9',
                font=(font,-12),tags=('map_remaining_sites','map_remaining_'+side))
    companions=[row for row in data.get('companions',()) if row[0]!='猎犬' and site_category(row[0]) in selected and isinstance(row[1],(int,float)) and math.isfinite(row[1])]
    hermits=tuple(target for target in data.get('hermit_targets',()) if view_lo<=target[2]<=view_hi
                   and site_category(target[1]) in selected)
    phase = data.get('pharaoh_progress')
    nearby_right = width - 60
    if phase and '神像与任务' in selected:
        from ui_language import tr

        index, state = phase
        stage = tr(stage_label(index, state))
        caption = tr(ISLANDS[index][0]) + ' · ' + stage
        heading_box = canvas.bbox(heading)
        phase_font = getattr(canvas, '_pharaoh_phase_font', None)
        if phase_font is None or canvas._pharaoh_phase_font_name != font:
            phase_font = canvas._pharaoh_phase_font = tkfont.Font(root=canvas, font=(font, -13, 'bold'))
            canvas._pharaoh_phase_font_name = font
        room = nearby_right - (heading_box[2] if heading_box else left) - 24
        if phase_font.measure(caption) > room:
            caption = stage
        if phase_font.measure(caption) <= room:
            item = canvas.create_text(nearby_right,y0+14,text=caption,anchor='e',
                fill='#B7D9A3' if state and state[1] else '#F5C86A',font=phase_font,tags='pharaoh_quest_progress')
            phase_box = canvas.bbox(item)
            if phase_box:
                nearby_right = phase_box[0] - 22
    if width>=900 and player is not None and math.isfinite(player):
        nearest=[]
        for row in sorted(all_markers+companions+[(t[1],t[2]) for t in hermits],key=lambda row:abs(row[1]-player)):
            if row[0] not in nearest: nearest.append(row[0])
            if len(nearest)==3: break
        if nearby_right == width - 60:
            canvas.create_text(nearby_right,y0+14,text='附近：'+' · '.join(nearest),anchor='e',fill='#A3BFC9',font=(font,-14))
        else:
            heading_box = canvas.bbox(heading)
            for count in range(len(nearest), 0, -1):
                hint = canvas.create_text(nearby_right,y0+14,text='附近：'+' · '.join(nearest[:count]),
                    anchor='e',fill='#A3BFC9',font=(font,-14))
                if canvas.bbox(hint)[0] >= heading_box[2] + 16:
                    break
                canvas.delete(hint)
    metrics=getattr(canvas,'_navigation_font_metrics',None)
    if metrics is None or getattr(canvas,'_navigation_font_name',None)!=font:
        metrics=canvas._navigation_font_metrics=tkfont.Font(root=canvas,font=(font,-14))
        canvas._navigation_font_name=font
        canvas._navigation_label_widths={}
    def measure(label):
        widths=canvas._navigation_label_widths
        if label not in widths: widths[label]=metrics.measure(label)
        return widths[label]
    sized_fonts=getattr(canvas,'_navigation_sized_fonts',None)
    if sized_fonts is None or getattr(canvas,'_navigation_sized_font_name',None)!=font:
        sized_fonts=canvas._navigation_sized_fonts={size:tkfont.Font(root=canvas,font=(font,-size)) for size in (12,13,14)}
        canvas._navigation_sized_font_name=font
        canvas._navigation_sized_widths=OrderedDict()
        canvas._navigation_line_heights={size:face.metrics('linespace') for size,face in sized_fonts.items()}
    def measure_size(label,size):
        widths=canvas._navigation_sized_widths;key=size,label
        if key not in widths:widths[key]=sized_fonts[size].measure(label)
        value=widths[key];widths.move_to_end(key)
        if len(widths)>8192:widths.popitem(last=False)
        return value
    line_heights=canvas._navigation_line_heights
    icons=mode!='text' and (mode!='real' or icon_layout!='classic')
    readable=mode not in ('atlas','classic_combo')
    content_y=y0+(76 if compact else 94)
    if readable and icons and icon_layout=='ground':content_y+=56 if compact else 30
    art_height=80 if compact else 112
    icon_size=(56,72) if zoom<2 else ((72,80) if zoom<4 else (80,84))
    if icon_layout=='ground':
        icon_size=(40,44) if zoom<2 else ((52,56) if zoom<4 else (60,60))
    elif icon_layout=='framed':
        side=36 if zoom<2 else (40 if zoom<4 else 48)
        if readable and icon_pack not in PREFRAMED_PACKS:side=max(40,side)
        icon_size=(side,side) if icon_pack in PREFRAMED_PACKS else (side-8,side-8)
    if compact:
        icon_size=(min(40,icon_size[0]),min(40,icon_size[1]))
        if icon_layout=='framed':side=min(40,side)
    if mode in ('panorama','icons','classic_combo') and background:
        axis=content_y+art_height-24
        # Paint the complete static terrain once at this zoom. Moving only crops
        # that bitmap; the atlas is bounded to avoid giant ultrawide allocations.
        source_width=min(16384,max(plot_width,round(plot_width*zoom)))
        terrain_forests=data.get('_terrain_forests',data.get('forests',())) or ()
        key=(source_width,mode,theme,bounds,terrain_forests,data.get('season'),art_height)
        if key!=getattr(canvas,'_navigation_art_key',None):
            canvas._navigation_terrain=make_landscape(dict(data,bounds=bounds,forests=terrain_forests),source_width,'panorama' if mode=='classic_combo' else mode,theme,art_height)
            canvas._navigation_art_key=key
        crop_key=(key,plot_width,view_lo,view_hi)
        if crop_key!=getattr(canvas,'_navigation_crop_key',None):
            box=((view_lo-lo)/(hi-lo)*source_width,0,(view_hi-lo)/(hi-lo)*source_width,art_height)
            visible=canvas._navigation_terrain.resize((plot_width,art_height),Image.Resampling.NEAREST,box)
            canvas._navigation_art=ImageTk.PhotoImage(visible,master=canvas)
            canvas._navigation_crop_key=crop_key
        canvas.create_image(left,content_y,image=canvas._navigation_art,anchor='nw')
    elif mode=='real' and background:
        axis=content_y+art_height-24
        key=(plot_width,data.get('scene_revision'),data.get('_scope'),view_lo,view_hi)
        if key!=getattr(canvas,'_real_art_key',None):
            scene=data.get('_scene_image')
            if scene is None: scene=Image.new('RGB',(2048,96),'#111C23')
            box=((view_lo-lo)/(hi-lo)*scene.width,0,(view_hi-lo)/(hi-lo)*scene.width,scene.height)
            canvas._real_art=ImageTk.PhotoImage(scene.resize((plot_width,64 if compact else 88),Image.Resampling.BILINEAR,box),master=canvas)
            canvas._real_art_key=key
        canvas.create_image(left,content_y,image=canvas._real_art,anchor='nw')
        camera_views=data.get('camera_views') or ((1,data.get('cam_x'),data.get('cam_w')),)
        for number,cx,cw in camera_views:
            if cx is not None and cw and cx+cw/2>=view_lo and cx-cw/2<=view_hi:
                canvas.create_rectangle(screen(max(view_lo,cx-cw/2)),content_y,screen(min(view_hi,cx+cw/2)),axis,outline='#F5DCA7' if number==1 else '#9BD9EE',width=1)
    else:
        axis=content_y+(8 if mode=='text' else art_height-24)
    # Mask artwork too, before labels/targets are made. Transparent-background
    # mode keeps the game visible and uses only a dim dashed exploration rail.
    if '_fog_ranges' in data:
        cursor=view_lo;hidden=[]
        for a,b in data['_fog_ranges']:
            a,b=max(view_lo,a),min(view_hi,b)
            if a>=b:continue
            if cursor<a:hidden.append((cursor,a))
            cursor=max(cursor,b)
        if cursor<view_hi:hidden.append((cursor,view_hi))
        for a,b in hidden:
            x1,x2=screen(a),screen(b)
            if background:canvas.create_rectangle(x1,content_y,x2,content_y+art_height,fill='#0C171D',outline='',tags='map_unexplored')
            canvas.create_line(x1,axis,x2,axis,fill='#536365',dash=(3,5),tags='map_unexplored')
            if x2-x1>90:canvas.create_text((x1+x2)/2,content_y+art_height/2,text='未探索',fill='#728789',font=(font,-12),tags='map_unexplored')
    precise=mode=='atlas'
    if precise:axis=y0+(236 if compact else 246)
    canvas.create_line(left,axis,right,axis,fill='#8D9B86',width=2)
    marker_rows=list(all_markers)
    if mode in ('panorama','classic_combo'):
        marker_rows += [(kind,x,'#9EBAAC') for x,kind in data.get('structures',())
            if site_category(kind) in selected and not any(name==kind and abs(px-x)<.01 for name,px,_ in marker_rows)]
    marker_rows=[row for row in marker_rows if within(row)]
    camps=dict(data.get('camp_counts',()))
    stocks={x:(role,count) for x,role,count in data.get('shop_stocks',())}
    levels={(name,x):level for name,x,level in data.get('facility_levels',())}
    decorated=[]
    for name,x,color in marker_rows:
        label=name
        if show_levels and (name,x) in levels:label+=f' ·Lv.{levels[(name,x)]}'
        decorated.append((label,x,color))
    marker_rows=decorated
    marker_rows=[(name,x,marker_color(name,color,icon_layout) if icons else color) for name,x,color in marker_rows]
    # Keep the existing height. An enabled unit strip precedes below-axis labels;
    # grass layouts already keep all labels above the axis.
    unit_band=20 if data.get('units') and not (icons and icon_layout=='ground' and not precise) else 0
    camp_band=8+unit_band
    if precise:
        icon_size=(32,32)
        side=32
    layout_key=(width,mode,font,zoom,view_lo,view_hi,icon_layout,icon_pack,compact,unit_band,repr(marker_rows))
    if layout_key!=getattr(canvas,'_landmark_layout_key',None):
        icon_width=(side if icon_layout=='framed' else icon_size[0]) if icons else 0
        layout=(overview_landmarks if zoom==1 else classic_combination_landmarks) if mode=='classic_combo' else (anchored_landmarks if precise else single_row_landmarks)
        if readable:
            ground=icons and icon_layout=='ground'
            budget=axis-y0-90-4-8-32 if ground else height-57-axis-camp_band
            minimum=40 if icons and icon_layout=='framed' and icon_pack not in PREFRAMED_PACKS else 32
            canvas._landmark_layout=layout(marker_rows,screen,left,right,measure,icon_width,
                measure_size=measure_size,line_height=line_heights.__getitem__,
                max_text_height=max(14,budget),min_icon_width=minimum)
        else:
            canvas._landmark_layout=layout(marker_rows,screen,left,right,measure,icon_width)
        canvas._landmark_layout_key=layout_key
    cards=canvas._landmark_layout
    ground_style=icons and icon_layout=='ground' and not precise
    label_y=axis-icon_size[1]-18 if ground_style else axis+(18 if compact else (36 if zoom==1 else 26))
    # Separate icon and label bands. Colored squares always mark the true X;
    # the muted leader links a grouped card to its individual locations.
    for card in cards:
        for name,x,color in card['entries']:
            if precise:
                if card['lane'] is not None:
                    canvas.create_line(x,axis,x,axis-card['lane']*60,fill='#547078')
            elif ground_style:
                canvas.create_line(x,axis+5,x,axis+11,card['center'],axis+11,card['center'],axis+3,fill='#547078')
            else:
                canvas.create_line(x,axis+5,x,axis+10,card['center'],axis+17,fill='#547078')
            canvas.create_rectangle(x-4,axis-4,x+4,axis+4,fill=color,outline='#17272E',width=1)
    actors=[row for row in companions if within(row)]
    rulers=data.get('players',())
    if len(rulers)>1:
        ruler_rows=[(f'P{number}',px,'#F5DCA7' if number==1 else '#9BD9EE') for number,px in rulers]
    else:ruler_rows=[('君主',player,'#F5DCA7')]
    for label,px,color in ruler_rows:
        if px is not None and math.isfinite(px):
            if view_lo<=px<=view_hi:
                x=screen(px)
            elif zoom==1:
                # R176 overview geography is fixed.  A player walking beyond
                # the currently mapped extent still has a visible indicator,
                # pinned to the edge until newly mapped content extends it.
                x=left if px<view_lo else right
                px=view_lo if px<view_lo else view_hi
            else:
                continue
            actors.insert(0,(label,px,color))
            canvas.create_line(x,y0+56,x,axis-7,fill=color,dash=(2,4))
            canvas.create_polygon(x-7,axis+1,x,axis-6,x+7,axis+1,x,axis+8,fill=color,outline='#FFFFFF')
    photos=getattr(canvas,'_landmark_photos',None)
    photo_scope=(theme,icon_pack)
    if photos is None or photo_scope!=getattr(canvas,'_landmark_photo_scope',None):
        photos=canvas._landmark_photos={}
        canvas._landmark_photo_scope=photo_scope
    map_axis=axis
    locator_icons={}
    original_icon_size,original_side=icon_size,side if icon_layout=='framed' else 0
    for card_index,card in enumerate(cards):
        axis=map_axis
        icon_size=original_icon_size
        if 'icon_limit' in card:
            limit=card['icon_limit'];ratio=min(1,limit/original_icon_size[0])
            icon_size=(max(32,round(original_icon_size[0]*ratio)),max(32,round(original_icon_size[1]*ratio)))
            side=min(original_side,limit) if original_side else 0
        if readable and icons and icon_layout=='framed':
            side=round(card['icon_limit'])
            inset=0 if icon_pack in PREFRAMED_PACKS else 8
            icon_size=(side-inset,side-inset)
        if readable and ground_style:
            # Keep the label band below actors/threats. Scale the picture before
            # stealing vertical space from another HUD function.
            max_icon_height=max(32,axis-y0-90-4-8-card['text_height'])
            ratio=min(1,max_icon_height/icon_size[1])
            icon_size=(max(32,round(icon_size[0]*ratio)),max(32,round(icon_size[1]*ratio)))
        if readable:
            text_half=card['text_height']/2
            label_y=(axis-icon_size[1]-4-8-text_half) if ground_style else axis+camp_band+text_half
        # Exact location dots remain individually clickable when portraits are merged.
        candidates=[target for target in data.get('_targets',()) if view_lo<=target[2]<=view_hi
            and any(target[1]==entry[0].split(' ·')[0] and abs(screen(target[2])-entry[1])<=1 for entry in card['entries'])]
        for target in candidates:
            px=screen(target[2]);canvas._map_hitboxes.append((px-7,axis-7,px+7,axis+7,target,data.get('_scope')))
        if precise:
            if card['lane'] is None:continue
            axis=map_axis-card['lane']*60
            label_y=axis+18+(unit_band if card['lane']==0 else 0)
        representative=card.get('representative') or min(card['entries'],key=lambda p:(p[0]!=card['icon'],abs(p[1]-card['target'])))
        representative_target=next((target for target in candidates if target[1]==representative[0].split(' ·')[0] and abs(screen(target[2])-representative[1])<=1),None)
        if icons:
            kinds=card.get('display_icons',card.get('icons',[card['icon']]))
            if not readable and mode!='classic_combo' and len(kinds)>1 and card['width']<len(kinds)*34:
                kinds=[card['icon']]
            if len(kinds)>1:
                mini=card['child_size'] if readable else max(12 if mode=='classic_combo' else 32,min(36 if mode=='classic_combo' else 48,int((card['right']-card['left']-8)/len(kinds))))
                for index,name in enumerate(kinds):
                    name=name.split(' ·')[0]
                    px=card['center']+(index-(len(kinds)-1)/2)*(mini+(4 if readable else 0))
                    if readable:
                        inset=8 if icon_layout=='framed' and icon_pack not in PREFRAMED_PACKS else 0
                        child=dict(card,center=px,icon=name)
                        icon_box=draw_single_landmark(canvas,child,photos,theme,(mini-inset,mini-inset),icon_pack,icon_layout,
                            mini if icon_layout=='framed' else 0,axis,tags=('map_landmark_icon',f'map_card_{card_index}'))
                    else:
                        key=name,theme,(mini,mini),icon_pack
                        if key not in photos:photos[key]=ImageTk.PhotoImage(landmark_sprite(name,theme,(mini,mini),icon_pack),master=canvas)
                        canvas.create_image(px,axis-6,image=photos[key],anchor='s')
                        icon_box=(px-mini/2,axis-6-mini,px+mini/2,axis-6)
                    matches=[target for target in candidates if target[1]==name]
                    if len(matches)==1:
                        locator_icons[tuple(matches[0])]=icon_box
                # No representative-only picture that could mislabel the other sites.
            else:
                icon_box=draw_single_landmark(canvas,card,photos,theme,icon_size,icon_pack,icon_layout,side if icon_layout=='framed' else 0,axis,
                    tags=('map_landmark_icon',f'map_card_{card_index}') if readable else ())
                if len(candidates)==1 and representative_target is not None:
                    locator_icons[tuple(representative_target)]=icon_box
        white_label=icons and icon_layout!='classic'
        available=max(24,card['right']-card['left']-6)
        display_label=card.get('display_label',card['label'])
        wrap=0 if readable else (available if measure(card['label'])>available else 0)
        if not readable:text_half=max(10,math.ceil(measure(card['label'])/available)*8+2) if wrap else 10
        text_center=card.get('label_center',card['center'])
        if ground_style and not readable and mode!='classic_combo':label_y=axis-icon_size[1]-text_half-10
        if unit_band and not readable and not precise and not ground_style:
            label_y=max(label_y,axis+24+text_half)
        if ground_style:
            label_width=max(measure_size(line,card['text_size']) for line in display_label.split('\n')) if readable else measure(card['label'])
            half=min((card['right']-card['left'])/2-3,(label_width+10)/2)
            if label_background:
                canvas.create_rectangle(text_center-half,label_y-text_half,text_center+half,label_y+text_half,fill='#111B22',outline='',tags='map_landmark_label_background')
            canvas.create_line(text_center-half,label_y+text_half+2,text_center+half,label_y+text_half+2,fill=card['color'],width=2)
        tags=('map_landmark_label',f'map_card_{card_index}') if readable else ()
        recruitable=tuple((name,'#FF5252') for name in dict.fromkeys(target[1] for target in candidates
            if target[1] in ('流民营','居民屋') and (camps.get(target[2]) or 0)>0))
        draw_colored_label(canvas,text_center,label_y,display_label,font,card.get('text_size',14),'#F2F1E8' if white_label else card['color'],tags,wrap,white_label and not ground_style,highlights=recruitable)
        if representative_target is not None:
            # Use the final text position, including the preserved grass layout.
            half=text_half+2
            top=min(axis-icon_size[1]-6,label_y-half) if icons else min(axis-7,label_y-half)
            region=(card['left'],top,card['right'],max(axis+7,label_y+half))
            canvas._map_hitboxes.append((*region,representative_target,data.get('_scope')))
            # All merged cards have a list, even when their full name fits.
            if len(card['entries'])>1 or (information and any(t[1].split(' ·')[0] in ('流民营','居民屋') for t in candidates)):
                detail=GroupLabel(card.get('full_label',card['label']),candidates,(text_center,label_y-half))
                canvas._map_details.append((card['left'],label_y-half,card['right'],label_y+half,detail,data.get('_scope')))
    axis=map_axis
    if data.get('units'):
        from map_units import draw_map_units
        draw_map_units(canvas,data['units'],screen,view_lo,view_hi,left,map_axis)
    # Live companions retain their correct names, separately from unlock sites.
    actor_cards=arrange_landmarks(actors,screen,left,right,measure,1,False,cluster=False)
    for card in actor_cards:
        canvas.create_text(card['center'],y0+36,text=card['label'],fill=card['color'],font=(font,-14))
        for name,x,color in card['entries']:
            canvas.create_line(x,y0+51,card['center'],y0+51,fill=color)
            canvas.create_polygon(x-6,y0+51,x,y0+45,x+6,y0+51,x,y0+57,fill=color,outline='')
    if hermits:
        from map_companions import draw_hermits
        size=12 if compact else 14
        west=measure_size(wall_labels.get('左侧',''),size)+6
        east=measure_size(wall_labels.get('右侧',''),size)+6
        wall_blocks=[(left,left+west),(right-east,right)]
        wall_blocks.extend((c['left']-3,c['right']+3) for c in actor_cards)
        draw_hermits(canvas,hermits,screen,left,right,y0+36,font,lambda label:measure_size(label,13),
                     data.get('_scope'),wall_blocks)
    canvas._map_focus_projection=(data.get('_scope'),data.get('_targets',()),selected,view_lo,view_hi,left,right,axis,locator_icons)
    if show_enemies:
        # An independent threat lane: no overlap with names, portraits or the monarch.
        groups = {}
        off_left = off_right = 0
        for ex,boss in data.get('enemies',()):
            if not math.isfinite(ex): continue
            if ex < view_lo: off_left += 1; continue
            if ex > view_hi: off_right += 1; continue
            px=screen(ex)
            key=int((px-left)//24)
            group=groups.setdefault(key,[])
            group.append((px,boss))
        type_groups={}
        if data.get('_enemy_type_display'):
            for ex,_,kind in data.get('enemy_types',()):
                if math.isfinite(ex) and view_lo<=ex<=view_hi:type_groups.setdefault(int((screen(ex)-left)//24),[]).append(kind)
        lane=y0+65
        for group_key,group in groups.items():
            px=round(sum(row[0] for row in group)/len(group))
            boss=any(row[1] for row in group)
            size=7 if boss else 5
            color='#F5C86A' if boss else '#FF777D'
            kinds=type_groups.get(group_key,())
            if kinds and not boss:
                if 7 in kinds:color='#D7A3F4'
                elif 4 in kinds:color='#83D4F3'
                elif 11 in kinds or 12 in kinds:color='#ACE190'
            canvas.create_polygon(px-size,lane,px,lane-size,px+size,lane,px,lane+size,
                fill=color,outline='#7C202B' if boss else '#251017',width=2,tags='map_enemy')
            if kinds:
                # Composition text is formatted only when clicked, not each HUD frame.
                canvas._map_hitboxes.append((px-11,lane-8,px+11,lane+20,('enemy',tuple(kinds),0,0,'enemy_info'),data.get('_scope')))
            if len(group)>1 and not kinds:
                canvas.create_text(px,lane+12,text=str(len(group)),fill='#FFB1AD',font=(font,-11),tags='map_enemy')
        if off_left:
            canvas.create_text(left,lane,text=f'◀ {off_left}',anchor='w',fill='#FF777D',font=(font,-12),tags='map_enemy')
        if off_right:
            canvas.create_text(right,lane,text=f'{off_right} ▶',anchor='e',fill='#FF777D',font=(font,-12),tags='map_enemy')
        if type_groups:
            from enemy_map_hud import draw_enemy_composition
            draw_enemy_composition(canvas,groups,type_groups,left,right,lane,font,data.get('_scope'))
        elif getattr(canvas,'_enemy_composition_painter',None) is not None:
            from enemy_map_hud import hide_enemy_composition
            hide_enemy_composition(canvas)
    caption=data.get('scene_note','等待实景采集 · 未经过区域留空') if mode=='real' else '＋ 放大 / － 缩小 · '+('全岛概览' if zoom==1 else '跟随君主 · 缩小查看全岛')
    if mode=='real': caption='＋ / － 缩放 · '+caption
    if zoom>1:
        from ui_language import tr
        caption=tr('＋ / － 缩放 · 拖动或 , / . 移图 · 8秒后跟随君主')
    if mode!='real' and any(len(card['entries'])>1 for card in cards): caption+=' · 放大展开密集地点'
    if any(card.get('collapsed') for card in cards):caption='＋ / － 缩放 · 放大展开 · 单击组合看全名'
    hidden=sum(card.get('anchored',False) and card['lane'] is None for card in cards)
    if hidden:caption+=f' · 密集{hidden}处保留定位点，可放大或筛选'
    if mode=='real' and not background: caption='背景已隐藏 · 开启地图背景以查看实景'
    if compact:caption+=' · 双击瞬移P1'
    if fog:caption+=' · 仅已探索'
    footer=data.get('_information_footer',False)
    if not footer:
        draw_map_totals(canvas,data,x0+12,height-42,font)
        canvas.create_text(x0+12,height-18,text=caption,anchor='w',fill='#90A59E',font=(font,-13))
    draw_detail_popup(canvas,detail_popup,data,width,height,font)


def draw_folded_navigation(canvas,data,width,height,font,background):
    left,right=22,width-22;y=height-12;lo,hi=data['bounds']
    if background:canvas.create_rectangle(6,height-24,width-6,height-3,fill='#17272E',outline='#7F724E',width=1,tags='map_folded')
    canvas.create_line(left,y,right,y,fill='#758A85',width=2,tags='map_folded')
    if '_fog_ranges' in data:
        for a,b in data['_fog_ranges']:
            canvas.create_line(left+(a-lo)/(hi-lo)*(right-left),y,left+(b-lo)/(hi-lo)*(right-left),y,fill='#D6B879',width=3,tags='map_folded')
    rulers=data.get('players') or ((1,data.get('player_x')),)
    for number,x in rulers:
        if x is None or not math.isfinite(x):continue
        px=left+(x-lo)/(hi-lo)*(right-left)
        canvas.create_polygon(px-5,y,px,y-5,px+5,y,px,y+5,fill='#F5DCA7' if number==1 else '#9BD9EE',outline='',tags='map_folded')
    canvas.create_text(right-40,y-7,text='移动展开',anchor='e',fill='#A3BFC9',font=(font,-11),tags='map_folded')


def draw_single_landmark(canvas,card,photos,theme,icon_size,icon_pack,icon_layout,side,axis,tags=()):
    icon_name=card['icon'].split(' ·')[0]
    key=icon_name,theme,icon_size,icon_pack
    if key not in photos:photos[key]=ImageTk.PhotoImage(landmark_sprite(icon_name,theme,icon_size,icon_pack),master=canvas)
    if icon_layout=='framed' and icon_pack not in PREFRAMED_PACKS:
        canvas.create_rectangle(card['center']-side/2,axis-side-6,card['center']+side/2,axis-6,fill='#111B22',outline=card['color'],width=1,tags=tags)
    offset=6 if icon_layout=='framed' and icon_pack in PREFRAMED_PACKS else (10 if icon_layout=='framed' else 4)
    canvas.create_image(card['center'],axis-offset,image=photos[key],anchor='s',tags=tags)
    size=side if icon_layout=='framed' and side else icon_size[0]
    bottom=axis-(6 if icon_layout=='framed' and icon_pack not in PREFRAMED_PACKS else offset)
    height=size if icon_layout=='framed' and side else icon_size[1]
    return (card['center']-size/2,bottom-height,card['center']+size/2,bottom)
