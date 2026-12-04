"""Optional, bounded read-only management information; no game methods or writes.

Information is assembled off the drawing path, in small batches on the existing
HUD sampler. Existing purchasing classifiers and NPC/bar pipelines are untouched.
"""
from collections import deque
import math
import re
import struct
import time

from entity_hud import attached_components
from map_site_catalog import native_site
from shop_catalog import shop_stock

EQUIPMENT = {'pike': ('长矛', '#B3E5FC'), 'javelin': ('投矛', '#F6D690'), 'ninja': ('忍具', '#D1C4E9'),
             'armor': ('骑士装备', '#F3E5F5')}
SIDE_LABELS = {-1: '左防线', 1: '右防线'}
HASHSET_HEADER = struct.Struct('<QQiii12xi')
CATAPULT_STATES = {0: '停用', 1: '移动', 2: '就绪', 3: '发射', 4: '装填'}
UNIT_SOURCES = (('_archers', 'archer'), ('_pikemen', 'pikeman'), ('_javelinThrowers', 'javelin_thrower'),
                ('_knights', 'leader'), ('_farmers', 'farmer'), ('_berserkers', 'berserker'))
UNIT_CLASSES = {'archer':'Archer','pikeman':'Pikeman','javelin_thrower':'JavelinThrower',
                'leader':'Knight','farmer':'Farmer','berserker':'Berserker'}
UNIT_LABELS = {'archer':'弓手','pikeman':'长矛兵','javelin_thrower':'投矛手','ninja':'忍者',
               'squire':'侍从','knight':'骑士','berserker':'狂战士'}
UNIT_COLORS = {'archer':'#80DEEA','pikeman':'#B3E5FC','javelin_thrower':'#F6D690','ninja':'#D1C4E9',
               'squire':'#D5B6E8','knight':'#F3C9EE','berserker':'#FFAC9F'}
CHALLENGES = {0:'战役',1:'骷髅岛',2:'瘟疫岛',3:'恐怖岛',4:'贸易之路',5:'每日挑战',6:'周年挑战',7:'春季挑战'}
BIOMES = {0:'经典',1:'幕府',2:'死亡之地',3:'北欧',4:'奥林匹斯',5:'奥林匹斯',6:'法老之地'}
ERRORS = (AttributeError, KeyError, ValueError, TypeError, RuntimeError, struct.error)


def equipment_role(prefab, item_class=''):
    """Display-only classifier: never expands the set of purchasable actions."""
    if item_class == 'DroppableArmor':
        return 'armor'
    name = re.sub(r'[ _\-]', '', prefab.replace('(Clone)', '')).lower()
    if name.startswith(('shoppike', 'pikeleft', 'pikeright')):
        return 'pike'
    if name.startswith('shopjavelin'):
        return 'javelin'
    if name.startswith(('shopninja', 'ninjaleft', 'ninjaright')):
        return 'ninja'
    return None


def collection(game, runtime, obj, limit=8192):
    if not obj:
        return ()
    kind = runtime.class_name(obj)
    if kind == 'HashSet`1':
        header_address = obj + 0x10
        header = game.read_mem(header_address, HASHSET_HEADER.size)
        if not header or len(header) != HASHSET_HEADER.size:
            return None
        buckets, slots, count, end, free, _version = HASHSET_HEADER.unpack(header)
        if not slots:
            # A new HashSet does not allocate arrays until the first insertion.
            stable = header == game.read_mem(header_address, HASHSET_HEADER.size)
            return () if stable and not (buckets or count or end) and free == -1 else None
        capacity = game.read_int(slots + 0x18)
        if not 0 <= count <= end <= min(capacity, limit) or capacity > 100000:
            return None
        raw = game.read_mem(slots + 0x20, end * 16) if end else b''
        if (raw is None or len(raw) != end * 16
                or game.read_mem(header_address, HASHSET_HEADER.size) != header):
            return None
        return tuple(p for code, _, p in struct.iter_unpack('<iiQ', raw) if code >= 0 and p)
    if kind == 'List`1':
        count = game.read_int(obj + 0x18)
        array = game.read_ptr(obj + 0x10)
        capacity = game.read_int(array + 0x18) if array else -1
        if not array or not 0 <= count <= min(capacity, limit) or capacity > 100000:
            return None
        raw = game.read_mem(array + 0x20, count * 8) if count else b''
        if raw is None or len(raw) != count * 8:return None
        return tuple(p for p, in struct.iter_unpack('<Q', raw) if p)
    if kind.endswith('[]'):
        count = game.read_int(obj + 0x18)
        raw = (game.read_mem(obj + 0x20, count * 8) if count else b'') if 0 <= count <= limit else None
        if raw is None or len(raw) != count * 8:
            return None
        return tuple(p for p, in struct.iter_unpack('<Q', raw) if p)
    return None


class KingdomInfoSnapshot:
    INTERVAL = 1.0
    BATCH_SIZE = 16
    BUDGET_SECONDS = .00065

    def __init__(self):
        self.scope = None
        self.latest = None
        self.pending = deque()
        self.next_read = 0.
        self.current = None
        self.retry_runtime_after = 0.
        self.metrics = {'passes': 0, 'objects': 0, 'max_batch': 0, 'last_ms': 0.}

    def clear(self):
        self.scope = None
        self.latest = None
        self.pending.clear()
        self.current = None
        self.next_read = 0.
        self.retry_runtime_after = 0.

    def read_game(self, game, now=None):
        """Keep optional runtime discovery failures outside the existing HUD path."""
        now = time.monotonic() if now is None else now
        if now < self.retry_runtime_after:return None
        try:
            managers = game.get_managers_inst()
            kingdom = game.read_ptr(managers + 0x58)
            return self.read(game, game._get_workshop_runtime(), managers, kingdom, now=now)
        except ERRORS:
            self.clear()
            self.retry_runtime_after = now + 2.
            return None

    def _number(self, game, obj, fields, names, fmt='<i'):
        key = next((name for name in names if name in fields), None)
        if key is None:
            return None
        offset = fields[key]
        if not isinstance(offset, int) or not 0x10 <= offset < 0x2000:
            return None
        size = struct.calcsize(fmt)
        raw = game.read_mem(obj + offset, size)
        return struct.unpack(fmt, raw)[0] if raw is not None and len(raw) == size else None

    def _live(self, game, obj):
        identity = native_site(game, obj)
        return identity if identity and identity[1] == self.scene else None

    def _side(self, game, runtime, obj, fields=None):
        fields = runtime.fields(obj) if fields is None else fields
        side = self._number(game, obj, fields, ('<side>k__BackingField', 'side', '_guardSide'))
        return side if side in SIDE_LABELS else None

    def _context(self,game,runtime,managers):
        # TimePlayedTracker's GameplayMode is single/local/online, NOT challenge.
        # Resolve each actual field on its owning type; never use UI skin or saves.
        result={'biome':None,'challenge':None,'players':None}
        fields=runtime.fields(managers)
        address=fields.get('game')
        if address is None:return result
        obj=game.read_ptr(managers+address)
        if runtime.class_name(obj)!='Game':return result
        offset=runtime.fields(obj).get('_timePlayedTracker')
        tracker=game.read_ptr(obj+offset) if offset is not None else 0
        if runtime.class_name(tracker)!='TimePlayedTracker':return result
        fields=runtime.fields(tracker)
        for key,name,valid in (('biome','_currentBiome',BIOMES),('challenge','_currentChallenge',CHALLENGES),
                               ('players','_activeGameplayMode',(0,1,2))):
            value=self._number(game,tracker,fields,(name,))
            if value in valid:result[key]=value
        return result

    def _start(self, game, runtime, managers, kingdom, scope, now):
        self.scope = scope
        self.next_read = now + self.INTERVAL
        self.current = {'units': {side: {key: 0 for key in UNIT_LABELS}
                                  for side in (-1, 1)},
                        'unassigned': 0, 'farmers': {'assigned': 0, 'unassigned': 0, 'unknown': 0},
                        'equipment': (), 'catapults': (), '_scope': scope,'context':self._context(game,runtime,managers),
                        'present_roles':set()}
        self.equipment = []
        self.catapults = []
        self.incoming = {}
        self.seen = set()
        player = game.read_ptr(kingdom + 0x80)
        player_identity = native_site(game, player)
        if not player_identity:
            self.current = None
            return
        self.scene = player_identity[1]
        fields = runtime.fields(kingdom)
        for field, role in UNIT_SOURCES:
            rows = collection(game, runtime, game.read_ptr(kingdom + fields[field])) if field in fields else None
            if rows is None:
                for side in (-1, 1):
                    for key in (('squire', 'knight') if role == 'leader' else (role,)):
                        if key in self.current['units'][side]:self.current['units'][side][key] = None
                if role == 'farmer':self.current['farmers'] = None
                continue
            self.pending.extend(('unit', role, obj) for obj in dict.fromkeys(rows))
        # The normal statistics pass has already classified these Characters.
        # Use that cache, rather than scanning every unit's components again.
        char_offset = fields.get('_characters')
        chars = collection(game, runtime, game.read_ptr(kingdom + char_offset)) if char_offset is not None else None
        role_cache = getattr(game, '_npc_component_roles', {})
        known = {character: role for (character, _), (_, role) in role_cache.items()}
        if chars is None or any(obj not in known for obj in chars):
            for side in (-1, 1):self.current['units'][side]['ninja'] = None
        if chars:
            self.pending.extend(('ninja', 'ninja', obj) for obj in chars if known.get(obj) == 'ninja')
        payables = game.read_ptr(managers + 0x90)
        if runtime.class_name(payables) == 'PayableManager':
            rows = collection(game, runtime, game.read_ptr(payables + 0x20))
            if rows is not None:self.pending.extend(('facility', '', obj) for obj in dict.fromkeys(rows))
        if 'catapults' in fields:
            source=game.read_ptr(kingdom+fields['catapults'])
            if runtime.class_name(source)=='Sided`1':
                shape=runtime.fields(source)
                rows=tuple(game.read_ptr(source+shape[name]) for name in ('left','right') if name in shape)
            else:rows=collection(game,runtime,source) or ()
            for obj in rows:
                self.pending.append(('catapult', '', obj))

    def _unit(self, game, runtime, obj, role):
        identity = self._live(game, obj)
        if not identity:return
        if (role, identity[0]) in self.seen:return
        self.seen.add((role, identity[0]))
        expected=UNIT_CLASSES.get(role)
        if expected and runtime.class_name(obj)!=expected:
            for side in (-1,1):
                for key in (('squire','knight') if role=='leader' else (role,)):
                    if key in self.current['units'][side]:self.current['units'][side][key]=None
            return
        fields = runtime.fields(obj)
        character=self._number(game,obj,fields,('_character','character'),'<Q')
        cached=getattr(game,'_npc_component_roles',{}).get((character,identity[0]))
        if cached and cached[1].startswith('greed_'):return
        damage=self._number(game,obj,fields,('_damageable','damageable'),'<Q')
        if damage and damage in getattr(game,'_hud_hostile_damageables',()):return
        if role == 'ninja':
            obj = attached_components(game, runtime, obj).get('Ninja', 0)
            if not obj or runtime.class_name(obj)!='Ninja':return
            fields = runtime.fields(obj)
        if role == 'farmer':
            farmers = self.current['farmers']
            if farmers is None:return
            farmland = self._number(game, obj, fields, ('_farmland',), '<Q')
            status = 'unknown' if farmland is None else 'unassigned' if not farmland else 'assigned' if self._live(game, farmland) else 'unknown'
            farmers[status] += 1
            return
        side = self._side(game, runtime, obj, fields)
        if role == 'archer':
            leader = self._number(game, obj, fields, ('_knight',), '<Q')
            if leader and self._live(game, leader):side = self._side(game, runtime, leader)
        if role == 'leader':
            needs_armor = self._number(game, obj, fields, ('_needsArmor',), '<B')
            if needs_armor not in (0, 1):
                for target in (-1, 1):
                    self.current['units'][target]['squire'] = self.current['units'][target]['knight'] = None
                return
            role = 'squire' if needs_armor else 'knight'
        self.current['present_roles'].add(role)
        if side is None:
            self.current['unassigned'] += 1
        elif self.current['units'][side][role] is not None:
            self.current['units'][side][role] += 1

    def _catapult(self, game, runtime, obj):
        if not obj or ('catapult', obj) in self.seen or runtime.class_name(obj) != 'Catapult':return
        identity = self._live(game, obj)
        if not identity:return
        self.seen.add(('catapult', obj))
        fields = runtime.fields(obj)
        state = self._number(game, obj, fields, ('_state',))
        queued = self._number(game, obj, fields, ('queuedOilBarrels',))
        loaded = self._number(game, obj, fields, ('currentLaunchableIsOil',), '<B')
        if queued is not None and not 0 <= queued <= 10000:queued = None
        self.catapults.append({'_object': obj, 'side': self._side(game, runtime, obj, fields),
                              'state': CATAPULT_STATES.get(state, '—'),
                              'oil': queued, 'loaded_oil': loaded if loaded in (0, 1) else None})

    def _facility(self, game, runtime, obj):
        kind = runtime.class_name(obj)
        if kind not in ('PayableShop', 'PayableSidedShop', 'PayableWorkshop', 'PayableWorkshopBarrel'):return
        identity = self._live(game, obj)
        if not identity:return
        fields = runtime.fields(obj)
        if kind == 'PayableWorkshopBarrel':
            shop = self._number(game,obj,fields,('catapultCounterpart',),'<Q')
            if shop and self._live(game,shop):
                catapult = self._number(game,shop,runtime.fields(shop),('_catapult',),'<Q')
                barrels = self._number(game,obj,fields,('_activeBarrels',),'<Q')
                rows = collection(game,runtime,barrels) if barrels is not None else None
                if catapult:self.incoming[catapult]=sum(bool(self._live(game,p)) for p in rows) if rows is not None else None
            return
        if kind == 'PayableWorkshop':
            catapult = self._number(game, obj, fields, ('_catapult',), '<Q')
            if catapult:self._catapult(game, runtime, catapult)
            return
        item = self._number(game, obj, fields, ('itemPrefab',), '<Q')
        role = equipment_role(identity[2], runtime.class_name(item) if item else '')
        if role is None:return
        x = game.get_transform_x(obj)
        if x is None or not math.isfinite(x):return
        count = shop_stock(game, runtime, obj, lambda r, p: collection(game, r, p, 128), self.scene,
                           lambda item: self._live(game, item))
        self.equipment.append((x, role, count, self._side(game, runtime, obj, fields)))

    def read(self, game, runtime, managers, kingdom, enabled=True, now=None):
        # The caller does not even create this reader until the switch is on.
        if not enabled:
            self.clear()
            return None
        now = time.monotonic() if now is None else now
        scope = (getattr(game, 'pid', 0), getattr(game, '_process_generation', 0),
                 getattr(game, '_scene_generation', 0), managers, kingdom)
        if scope != self.scope:self.clear()
        started = time.perf_counter()
        try:
            if not self.pending and now >= self.next_read:
                self._start(game, runtime, managers, kingdom, scope, now)
            count = 0
            while self.pending and count < self.BATCH_SIZE:
                if count and time.perf_counter() - started >= self.BUDGET_SECONDS:break
                action, role, obj = self.pending.popleft()
                if action in ('unit', 'ninja'):self._unit(game, runtime, obj, role)
                elif action == 'catapult':self._catapult(game, runtime, obj)
                else:self._facility(game, runtime, obj)
                count += 1
            if (getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0)) != (scope[1],scope[2]):
                self.clear()
                return None
            if self.current is not None and not self.pending:
                for row in self.catapults:
                    if row['_object'] in self.incoming:row['incoming_oil']=self.incoming[row['_object']]
                self.current.update(equipment=tuple(self.equipment), catapults=tuple(self.catapults))
                self.current['present_roles']=tuple(sorted(self.current['present_roles']))
                self.latest = self.current
                self.current = None
                self.next_read = now + self.INTERVAL
            self.metrics.update(passes=self.metrics['passes'] + 1, objects=self.metrics['objects'] + count,
                                max_batch=max(self.metrics['max_batch'], count),
                                last_ms=(time.perf_counter() - started) * 1000)
        except ERRORS:
            # A new diagnostic must never suppress pre-existing bars or maps.
            self.pending.clear()
            self.current = None
            self.latest = None
            self.next_read = now + 2.
        return self.latest


def info_lines(data):
    if not data:return [('防线与经营 · 读取中', '#94A3B8')]
    show = lambda value: '—' if value is None else str(value)
    lines = []
    for side in (-1, 1):
        units = data['units'][side]
        lines.append((SIDE_LABELS[side] + '  ' + '  '.join(role_label(data,key) + show(units.get(key)) for key in visible_roles(data)), '#C9DBE8'))
        stocks = [row for row in data.get('equipment', ()) if row[3] == side]
        values = []
        for key, (label, _) in EQUIPMENT.items():
            counts = [row[2] for row in stocks if row[1] == key]
            if counts:values.append(label + show(None if None in counts else sum(counts)))
        if values:lines.append(('装备  ' + '  '.join(values), '#DDC8EF'))
        cats = [row for row in data.get('catapults', ()) if row['side'] == side]
        for row in cats:
            oil = '火桶' + show(row['oil'])
            if 'incoming_oil' in row:oil += ' · 在途' + show(row['incoming_oil'])
            if row.get('loaded_oil'):oil += ' · 已装火弹'
            lines.append(('投石车 ' + row['state'] + '  ' + oil, '#F5C86A'))
    farmers = data.get('farmers')
    if farmers is None:lines.append(('农夫分配 —', '#B8DFAB'))
    else:
        text = f"农夫 已分配{farmers['assigned']} / 未分配{farmers['unassigned']}"
        if farmers['unknown']:text += f" / 待确认{farmers['unknown']}"
        lines.append((text, '#B8DFAB'))
    if data.get('unassigned'):lines.append((f"兵员未分防线 {data['unassigned']}", '#94A3B8'))
    remaining = [row for row in data.get('equipment', ()) if row[3] not in (-1, 1)]
    if remaining:
        totals=[]
        for key,(label,_) in EQUIPMENT.items():
            counts=[row[2] for row in remaining if row[1]==key]
            if counts:totals.append(label+show(None if None in counts else sum(counts)))
        lines.append(('其他装备  '+'  '.join(totals), '#DDC8EF'))
    return lines


def visible_roles(data):
    """Optional units require observed actors or their actual island shop."""
    units=data.get('units',{});present=set(data.get('present_roles',()))
    stocks={row[1] for row in data.get('equipment',())}
    roles=['archer','squire','knight']
    for key,stock in (('pikeman','pike'),('javelin_thrower','javelin'),('ninja','ninja'),('berserker',None)):
        positive=any(isinstance(units.get(side,{}).get(key),(int,float)) and units[side][key]>0 for side in (-1,1))
        if key in present or positive or (stock is not None and stock in stocks):roles.append(key)
    return tuple(roles)


def role_label(data,key):
    biome=(data.get('context') or {}).get('biome')
    if key in ('squire','knight'):
        if biome==1:return '浪人' if key=='squire' else '武士'
        if biome in (3,4,5):return '队长' if key=='squire' else '精锐队长'
    return UNIT_LABELS[key]


def draw_information(canvas, data, width, height, family, bottom=None):
    """A compact, independent text block; original bar and map layout stays intact."""
    from map_interaction import label_font
    from map_layout import wrap_label
    top = getattr(canvas, '_stats_panel_bottom', 0) + 20
    bottom = height - 48 if bottom is None else min(height - 24,bottom)
    if bottom < max(24,top)+18:return
    raw_lines = tuple(info_lines(data))
    key=(width,height,family,bottom,top,raw_lines)
    cached=getattr(canvas,'_information_layout',None)
    if cached is None or cached[0]!=key:
        face = label_font(canvas, family, 13)
        available = max(120, width - 350)
        rows = max(1,int((bottom-max(24,top))/19))
        columns = min(3,max(1,math.ceil(len(raw_lines)/rows)),max(1,int(available/310)))
        maximum = max(120,min(560,available/columns-16))
        x=25;y=max(24,top);used_bottom=y;items=[]
        for text, color in raw_lines:
            for line in wrap_label(text, maximum, face.measure).split('\n'):
                if y + 18 > bottom:
                    if x+maximum+32>=25+available:break
                    x+=maximum+24;y=max(24,top)
                items.append((x,y,line,color))
                y += 19;used_bottom=max(used_bottom,y)
        cached=canvas._information_layout=(key,items,used_bottom)
    _,items,used_bottom=cached
    for x,y,line,color in items:
        canvas.create_text(x,y,text=line,anchor='w',fill=color,
                           font=(family,-13),tags='kingdom_information')
    canvas._information_panel_bottom = used_bottom


def camp_target_caption(target, data):
    """Add a local count only in the popup, keeping map names/layout unchanged."""
    counts = dict(data.get('camp_counts', ()))
    if target[1].split(' ·')[0] not in ('流民营', '居民屋'):
        return target[1]
    count = counts.get(target[2])
    return target[1] + (f' · 可招募{count}人' if count is not None else '')
