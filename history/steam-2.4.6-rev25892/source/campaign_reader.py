"""Optional scoped details and separately enabled battle observations.

Use declared fields and verified native consumers. Wall counts are the selected
wall's own registration counters, not a side-wide total or a claim of arrival.
"""
import hashlib
import struct
import time

from entity_hud import attached_components
from map_site_catalog import native_site
from map_discovery import known_x

CONTRACTS = {
    'battle_stats': (0x81BA50, 464, 'ae38ecadd4131a9bbf228b84422d9ef68a14be2ead3f38b3cf65d9b30e043e4a'),
    'battle_safe': (0x556C90, 32, '3dcfd39267da048bf44c0c88ab6acdc0ec4f7ca11a38f773dcab801375388715'),
    'wall': (0x8A4B50, 384, 'd27fba76fb163da5ade65e26ab76db081e9afd8e30a64cdd4c223b0bf32e6d73'),
    'deity': (0x7AFB70, 144, '30b6608c988fe983cf3059a5631b90c61bed910e38ab38212edac16bfde07ade'),
    'timed': (0x85CE00, 272, '3fa3ce5b0562d8931313a40d90d5e43dea6d0bb4ac7f9c2f0750670f37999056'),
    'hourglass': (0x85A700, 176, '1fda9b50e5e45d10150436b943615a31ff763ae62b1fe1a13c76bbe83fb82858'),
}
DEITIES = {0: '弓手祝福', 1: '工匠祝福', 2: '骑士祝福', 3: '农夫祝福', 4: '时间祝福', 5: '长矛祝福'}
STATUS = {0: '待解锁', 1: '待献币', 2: '已激活'}
ERRORS = (RuntimeError, ValueError, TypeError, KeyError, AttributeError, OSError, struct.error)


class CampaignReader:
    def __init__(self):
        self.scope = None
        self.contracts = {}
        self.rows = {}
        self.cursor = 0
        self.metrics = dict(reads=0, max_batch=0, last_ms=0.)
        self.garrison=None
        self.front_garrison=None
        self.wall_cards=None
        self.blessing_targets=()
        self.battle_counters=None
        self.battle_observer=None

    def close(self):
        if self.battle_observer is not None:self.battle_observer.close()
        self.battle_observer=None
        self.battle_counters=None

    def contract(self, game, name):
        if name not in self.contracts:
            rva, size, expected = CONTRACTS[name]
            raw = game.read_mem(game.module_base + rva, size)
            self.contracts[name] = bool(raw and len(raw) == size and hashlib.sha256(raw).hexdigest() == expected)
        return self.contracts[name]

    def context(self, game, runtime, paused):
        from advisor_reader import number
        identity = getattr(game, '_save_identity_reader', None)
        obj = getattr(identity, 'campaign', 0)
        profile = getattr(identity, 'latest', None)
        if not obj or not profile or runtime.class_name(obj) != 'CampaignSaveData':
            return dict(valid=False)
        land = number(game, runtime, obj, 'currentLand')
        day = number(game, runtime, obj, 'totalGameDays')
        if not isinstance(land, int) or not 0 <= land < 1000:
            return dict(valid=False)
        return dict(valid=True, key=profile['key'], island=land + 1,
                    day=day if isinstance(day, int) and 0 <= day < 10000000 else None,
                    paused=bool(paused), scene=getattr(game, '_scene_generation', 0))

    def battle_phase(self,game,runtime):
        """Read the exact verified IsDangerous predicate; never invoke game code."""
        from advisor_reader import number
        managers=game.get_managers_inst();manager=game.read_ptr(managers+0x38)
        kingdom=game.read_ptr(managers+0x58)
        result=dict(verified=False,dangerous=None,daytime=None)
        if runtime.class_name(manager)!='EnemyManager' or not self.contract(game,'battle_safe'):return result
        raw=game.read_mem(manager+0xF4,9)
        daytime=number(game,runtime,kingdom,'<isDaytime>k__BackingField','<B')
        if not raw or len(raw)!=9 or raw[8] not in (0,1):return result
        attacking=struct.unpack_from('<i',raw)[0]
        if not 0<=attacking<=100000:return result
        return dict(verified=True,dangerous=bool(raw[8] or attacking>0),
                    daytime=bool(daytime) if daytime in (0,1) else None)

    def detail(self, game, runtime, row, options):
        if not row or not (options.get('garrison') or options.get('blessings')):
            return row
        target = row['target'][0]
        before = native_site(game, target)
        if not before:
            return row
        components = attached_components(game, runtime, target)
        components = dict(components) if components else {}
        components.setdefault(runtime.class_name(target), target)
        extra = {}
        wall = components.get('Wall')
        if wall and options.get('garrison'):
            from garrison_reader import GarrisonRoster,CONTRACTS as GUARD_CONTRACTS
            CONTRACTS.update(GUARD_CONTRACTS)
            if self.garrison is None:self.garrison=GarrisonRoster()
            wall_identity=native_site(game,wall)
            if wall_identity:
                extra['garrison']=self.garrison.read(game,runtime,wall,wall_identity,lambda key:self.contract(game,key))
        if options.get('blessings'):
            blessing = self.blessing(game, runtime, components, row['name'], row['x'])
            if blessing:
                extra['blessing'] = blessing
        if native_site(game, target) != before:
            return row
        return dict(row, **extra)

    def blessing(self, game, runtime, components, name, x):
        from advisor_reader import number, pointer
        timer = components.get('TimeStatue')
        if timer:
            state = days = None
            if self.contract(game, 'hourglass'):
                state = number(game, runtime, timer, 'status')
                days = number(game, runtime, timer, '_daysRemaining')
            return dict(name='沙漏', x=x, status={0: '未激活', 1: '运转中', 2: '破裂'}.get(state, '未识别'),
                        days=days if isinstance(days, int) and 0 <= days <= 100000 else None, timed=True)
        statue = components.get('TimedStatue') or components.get('Statue')
        if not statue:
            # The component may be a biome subclass with inherited statue fields.
            statue = next((p for p in components.values() if
                all(k in runtime.fields(p) for k in ('deity', 'MaxCharge', 'charges'))), 0)
        if not statue:
            return None
        deity = number(game, runtime, statue, 'deity')
        if deity not in DEITIES:
            return dict(name=name, x=x, status='未识别', days=None, timed=False)
        state = None
        identity = getattr(game, '_save_identity_reader', None)
        campaign = getattr(identity, 'campaign', 0)
        if self.contract(game, 'deity') and runtime.class_name(campaign) == 'CampaignSaveData':
            array = pointer(game, runtime, campaign, 'deityStatuses')
            count = game.read_int(array + 0x18) if array else -1
            if 0 <= deity < count <= 32:
                raw = game.read_mem(array + 0x20 + 4 * deity, 4)
                state = struct.unpack('<i', raw)[0] if raw and len(raw) == 4 else None
        timed = '_daysLeft' in runtime.fields(statue)
        days = number(game, runtime, statue, '_daysLeft') if timed and self.contract(game, 'timed') else None
        return dict(name=DEITIES[deity], x=x, status=STATUS.get(state, '未识别'),
                    days=days if isinstance(days, int) and 0 <= days <= 100000 and state == 2 else None, timed=timed)

    def read(self, game, runtime, status, options, detail, paused, scope):
        if not any(options.get(k) for k in ('garrison', 'blessings', 'history', 'battle','wall_cards')):
            self.close()
            return detail, {}
        started = time.perf_counter()
        process = scope[:3]
        if self.scope != process:
            self.scope = process
            self.contracts.clear()
            self.rows.clear()
            self.cursor = 0
            self.front_garrison=None
            self.wall_cards=None
            self.blessing_targets=()
            self.battle_counters=None
            if self.battle_observer is not None:self.battle_observer.close()
            self.battle_observer=None
        result = {}
        if options.get('history') or options.get('battle'):
            result['campaign_context'] = self.context(game, runtime, paused)
        if options.get('battle'):
            result['battle_phase']=self.battle_phase(game,runtime)
            from battle_facts import BattleCounters,retreat_summary,roster_snapshot
            result['battle_phase'].update(retreat_summary(game,status))
            if self.battle_counters is None:self.battle_counters=BattleCounters()
            result['battle_counts']=self.battle_counters.read(game,runtime,lambda key:self.contract(game,key))
            result['battle_roster']=roster_snapshot(game)
            from battle_events import BattleObserverReader
            if self.battle_observer is None:self.battle_observer=BattleObserverReader()
            result['battle_events']=self.battle_observer.read(game)
        else:
            self.battle_counters=None
            if self.battle_observer is not None:self.battle_observer.close()
            self.battle_observer=None
        if options.get('garrison_hud') and not paused:
            from garrison_reader import FrontGarrison,CONTRACTS as GUARD_CONTRACTS
            CONTRACTS.update(GUARD_CONTRACTS)
            if self.front_garrison is None:self.front_garrison=FrontGarrison()
            result['front_garrisons']=self.front_garrison.read(game,runtime,status,lambda key:self.contract(game,key))
        else:self.front_garrison=None
        if options.get('wall_cards') and not paused:
            from garrison_reader import WallCardRoster, CONTRACTS as GUARD_CONTRACTS
            CONTRACTS.update(GUARD_CONTRACTS)
            if self.wall_cards is None:self.wall_cards=WallCardRoster()
            result['wall_card_garrisons']=self.wall_cards.read(game,runtime,status,lambda key:self.contract(game,key))
        else:self.wall_cards=None
        detail = self.detail(game, runtime, detail, options)
        if options.get('blessings'):
            # Filter before querying. These optional reads cannot expose a
            # discovered statue's hidden neighbour or any unloaded island.
            nav = status.get('navigation') or {}
            ranges = nav.get('explored_ranges', ())
            if '_targets' in nav:
                self.blessing_targets=tuple(t for t in tuple(nav.get('_targets', ()))[:2048] if
                    len(t) >= 4 and known_x(t[2], ranges) and any(s in str(t[1]) for s in ('神像', '雕像', '沙漏')))[:16]
            # A disabled map never restarts a world scan for these chips. Only
            # previously explored objects from this scene may keep updating.
            targets=self.blessing_targets
            allowed = {tuple(t) for t in targets}
            self.rows = {k: v for k, v in self.rows.items() if k in allowed}
            processed = 0
            for _ in range(min(4, len(targets))):
                target = targets[self.cursor % len(targets)]
                self.cursor += 1
                obj = target[0]
                before = native_site(game, obj)
                if before:
                    components = dict(attached_components(game, runtime, obj) or {})
                    components.setdefault(runtime.class_name(obj), obj)
                    value = self.blessing(game, runtime, components, target[1], target[2])
                    if value and native_site(game, obj) == before:
                        self.rows[tuple(target)] = value
                    else:self.rows.pop(tuple(target),None)
                else:self.rows.pop(tuple(target),None)
                processed += 1
                if time.perf_counter() - started >= .002:
                    break
            result['blessings'] = tuple(dict(r) for r in self.rows.values())
            self.metrics['max_batch'] = max(self.metrics['max_batch'], processed)
        else:self.blessing_targets=();self.rows.clear()
        self.metrics['reads'] += 1
        self.metrics['last_ms'] = (time.perf_counter() - started) * 1000
        runtime.check_scene()
        return detail, result


def detail_relations(row):
    result = []
    garrison = row.get('garrison')
    if garrison is not None:
        value = lambda key: str(garrison[key]) if garrison.get(key) is not None else '未识别'
        if garrison.get('loading'):result.append(('本墙防守分配','读取中'))
        else:
            result.append(('本墙防守分配', '弓箭手  ' + value('archers') + '   /   长矛兵  ' + value('pikemen')+'   /   护卫队  '+value('leaders')))
            result.append(('墙边10米内', '弓箭手  '+value('near_archers')+'   /   长矛兵  '+value('near_pikemen')+'   /   护卫队  '+value('near_leaders')))
    blessing = row.get('blessing')
    if blessing:
        value = blessing['status']
        if blessing.get('days') is not None:
            value += ' · 剩余 ' + str(blessing['days']) + ' 天'
        result.append((blessing['name'], value))
    return tuple(result)
