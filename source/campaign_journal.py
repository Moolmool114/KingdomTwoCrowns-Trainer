"""Bounded, local observations, never a claim about unloaded islands or kills."""
import copy
import hashlib
import json
import math
from pathlib import Path
import time

from map_discovery import disclose_navigation, known_x
from save_vault import atomic_bytes
from battle_facts import counter_values,clean_counters,roster_values,clean_battle_roster
from battle_events import event_values,clean_battle_events

MAX_SAVES = 24
MAX_ISLANDS = 32
MAX_PLACES = 256
MAX_BATTLES = 40


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class CampaignJournal:
    def __init__(self, path):
        self.path = Path(path)
        self.data = {'schema': 1, 'saves': {}}
        self.revision = 0
        self.written = 0
        self.error = ''
        self.active = None
        self.scope = None
        self.last_sample = None
        self.quiet_since = None
        self.last_flush = 0.
        self.completed=None
        self.completion_serial=0
        self.retreat_since=None
        self.counter_previous=None
        self.retreat_latched=False
        self.event_previous=None
        try:
            if self.path.stat().st_size > 4 * 1024 * 1024:
                raise ValueError('历史档案过大')
            value = json.loads(self.path.read_text(encoding='utf-8'))
            if value.get('schema') != 1 or not isinstance(value.get('saves'), dict):
                raise ValueError('历史档案版本未识别')
            for key, row in list(value['saves'].items())[-MAX_SAVES:]:
                if (len(key) == 24 and all(c in '0123456789abcdef' for c in key) and
                    isinstance(row, dict) and isinstance(row.get('islands'), dict) and
                    isinstance(row.get('battles'), list)):
                    islands={};battles=[]
                    for code,item in list(row['islands'].items())[-MAX_ISLANDS:]:
                        if (not isinstance(item,dict) or not isinstance(item.get('island'),int) or
                            not 1<=item['island']<=1000 or not finite(item.get('observed')) or
                            not isinstance(item.get('places'),list) or item.get('explored') is not True):continue
                        places=[]
                        for p in item['places'][:MAX_PLACES]:
                            if not isinstance(p,dict) or not isinstance(p.get('name'),str) or not finite(p.get('x')):continue
                            place=dict(name=p['name'][:100],x=round(p['x'],1))
                            if isinstance(p.get('level'),int) and 0<=p['level']<=100:place['level']=p['level']
                            places.append(place)
                        islands[str(code)[:80]]=dict(island=item['island'],day=item.get('day') if isinstance(item.get('day'),int) else None,
                            seed=item.get('seed') if isinstance(item.get('seed'),int) else None,observed=item['observed'],places=places,explored=True)
                        fronts=[]
                        for p in item.get('fronts',[])[:2] if isinstance(item.get('fronts',[]),list) else []:
                            if (isinstance(p,dict) and isinstance(p.get('side'),str) and all(finite(p.get(n)) for n in ('hp','maximum')) and
                                0<=p['hp']<=p['maximum'] and p['maximum']>0):fronts.append(dict(side=p['side'][:8],hp=p['hp'],maximum=p['maximum']))
                        if fronts:islands[str(code)[:80]]['fronts']=fronts
                    for item in row['battles'][-MAX_BATTLES:]:
                        if (not isinstance(item,dict) or not isinstance(item.get('island'),int) or
                            not 1<=item['island']<=1000 or not finite(item.get('time')) or
                            not isinstance(item.get('peak'),int) or not isinstance(item.get('seconds'),int) or
                            not isinstance(item.get('walls'),dict) or not isinstance(item.get('types'),dict) or
                            not isinstance(item.get('breaches'),list)):continue
                        clean=lambda values:{str(k)[:80]:v for k,v in list(values.items())[:32] if isinstance(v,int) and 0<=v<=100000}
                        record=dict(island=item['island'],day=item.get('day'),time=item['time'],
                            result=str(item.get('result','观察中断'))[:80],partial=item.get('partial',True) is not False,
                            peak=max(0,min(8192,item['peak'])),seconds=max(0,min(10000000,item['seconds'])),
                            types=clean(item['types']),walls=clean(item['walls']),breaches=[str(x)[:40] for x in item['breaches'][:32]],
                            sides=[str(x)[:20] for x in item.get('sides',[])[:2]])
                        if 'counters' in item:record['counters']=clean_counters(item['counters'])
                        if 'roster' in item:record['roster']=clean_battle_roster(item['roster'])
                        if 'events' in item:record['events']=clean_battle_events(item['events'])
                        battles.append(record)
                    self.data['saves'][key] = dict(label=str(row.get('label', '存档'))[:80],islands=islands,battles=battles)
            self._trim()
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as error:
            self.error = str(error)

    def _trim(self):
        islands=[(r.get('observed',0),save,key) for save in self.data['saves'].values() for key,r in save['islands'].items()]
        total=sum(len(save['islands'][key].get('places',())) for _,save,key in islands)
        count=len(islands)
        for _,save,key in sorted(islands,key=lambda item:item[0]):
            if count<=128 and total<=4096:break
            total-=len(save['islands'][key].get('places',()))
            del save['islands'][key]
            count-=1
        battles=[(r.get('time',0),save,r) for save in self.data['saves'].values() for r in save['battles']]
        for _,save,row in sorted(battles,key=lambda item:item[0])[:max(0,len(battles)-320)]:
            save['battles'].remove(row)

    def _save(self, identity):
        key = identity.get('key', '') if isinstance(identity, dict) else ''
        if len(key) != 24 or any(c not in '0123456789abcdef' for c in key):
            return None
        saves = self.data['saves']
        if key not in saves:
            if len(saves) >= MAX_SAVES:
                saves.pop(next(iter(saves)))
            saves[key] = dict(label=str(identity.get('label', '存档'))[:80], islands={}, battles=[])
        return saves[key]

    def stop(self, reason='停止记录', now=None):
        if self.active:
            self._finish(reason, time.monotonic() if now is None else now, partial=True)
        self.scope = None
        self.last_sample = None
        self.counter_previous=None
        self.retreat_since=None
        self.retreat_latched=False
        self.event_previous=None

    def update(self, identity, context, status, *, history=False, battle=False, now=None, wall_time=None):
        if not history and not battle:
            self.stop()
            return
        now = time.monotonic() if now is None else now
        wall_time = time.time() if wall_time is None else wall_time
        context = context or {}
        # Current save/island comes from the scoped read-only context, not disk's
        # last autosave. A stale context cannot be paired with a new map.
        if not identity or not context.get('valid') or context.get('key') != identity.get('key'):
            self.stop('观察中断', now)
            return
        row = self._save(identity)
        if row is None:
            return
        nav = status.get('navigation') or {}
        seed = nav.get('_island_seed')
        land = context.get('island')
        if not isinstance(land, int) or not 1 <= land <= 1000:
            self.stop('岛屿未识别', now)
            return
        scope = (identity['key'], land, seed, context.get('scene'))
        if self.scope != scope:
            self.stop('切换岛屿或存档', now)
            self.scope = scope
        day = context.get('day')
        # Persist only observed/explored geography, even if the player currently
        # turned fog off. Unknown islands are never inferred from the save file.
        known = disclose_navigation(nav, True) if nav.get('bounds') else {}
        if history and known:
            island_key = str(land) + ':' + str(seed if isinstance(seed, int) else 'unknown')
            islands = row['islands']
            old = islands.get(island_key, {})
            places = {}
            levels={(str(name),round(x,1)):level for name,x,level in known.get('facility_levels',())
                if finite(x) and isinstance(level,int) and 0<=level<=100}
            for marker in tuple(known.get('markers', ()))[:MAX_PLACES]:
                if len(marker) < 2 or not finite(marker[1]):
                    continue
                name, x = str(marker[0])[:100], round(marker[1], 1)
                key = hashlib.sha256(f'{name}:{x}'.encode()).hexdigest()[:16]
                places[key] = dict(name=name, x=x)
                level=levels.get((name,x))
                if level is not None:places[key]['level']=level
            item = dict(island=land, day=day, seed=seed, places=list(places.values()),
                        observed=wall_time, explored=True)
            fronts=[]
            for side,wall in (status.get('front_walls') or {}).items():
                hp,maximum=wall.get('hp'),wall.get('peak_max_hp')
                if known_x(wall.get('x'),known.get('_fog_ranges',())) and finite(hp) and finite(maximum) and maximum>0:
                    fronts.append(dict(side=side,hp=max(0,min(hp,maximum)),maximum=maximum))
            if fronts:item['fronts']=fronts[:2]
            if (old.get('day') != day or old.get('places') != item['places'] or old.get('fronts')!=item.get('fronts') or
                wall_time - old.get('observed', 0) >= 30):
                islands[island_key] = item
                while len(islands) > MAX_ISLANDS:
                    islands.pop(next(iter(islands)))
                self._trim()
                self.revision += 1
        if not battle:
            if self.active:
                self._finish('停止记录', now, partial=True)
            return
        # Absence of a map/enemy feed is a gap, never evidence of victory.
        feed = bool(known and status.get('_campaign_enemy_feed', False))
        if not feed or context.get('paused'):
            if self.active:
                self.active['partial'] = True
                if not context.get('paused'):self.active['_toast_allowed']=False
            self.last_sample = None
            self.quiet_since = None
            self.retreat_since=None
            self.counter_previous=None
            self.event_previous=None
            return
        if self.last_sample is not None and now - self.last_sample > 3 and self.active:
            self.active['partial'] = True
            self.active['_toast_allowed']=False
        gap = self.last_sample is None
        self.last_sample = now
        counters=counter_values(context.get('battle_counts'),now)
        roster=roster_values(context.get('battle_roster'),now)
        events=event_values(context.get('battle_events'),now)
        prior_events=self.event_previous
        self.event_previous=(now,events) if events is not None else None
        prior=self.counter_previous
        self.counter_previous=(now,counters) if counters is not None else None
        enemies = tuple(known.get('enemies', ()))[:8192]
        phase=context.get('battle_phase') or {}
        phase_fresh=bool(phase.get('verified') is True and phase.get('retreat_verified') is True and
            finite(phase.get('retreat_sample_at')) and 0<=now-phase['retreat_sample_at']<=2.5)
        all_retreat=bool(phase_fresh and isinstance(phase.get('active_enemies'),int) and not isinstance(phase['active_enemies'],bool) and
            0<phase['active_enemies']==phase.get('retreating')==len(nav.get('enemies',())))
        if self.retreat_latched:
            if nav.get('enemies') and (all_retreat or not phase_fresh):return
            self.retreat_latched=False
        if enemies and not self.active:
            self.active = dict(save=identity['key'], island=land, day=day, started=now,
                time=wall_time, partial=gap, peak=0, sides=[], types={}, walls={}, breaches=[], _seen=set())
            phase=context.get('battle_phase') or {}
            self.active['_night']=phase.get('daytime') is False
            self.active['_toast_allowed']=True
            if roster is not None:self.active['roster']=dict(start=dict(roster),end=dict(roster))
            if events is not None:
                base=prior_events[1] if prior_events and 0<=now-prior_events[0]<=3 and prior_events[1]['epoch']==events['epoch'] else events
                self.active['_event_base']=base
                self.active['events']={key:{} for key in events['totals']}
            if counters is not None:
                base=prior[1] if prior and 0<=now-prior[0]<=3 else counters
                self.active['_counter_base']=dict(base)
                self.active['_counter_reset']=set()
                self.active['counters']={key:0 for key in base}
        active = self.active
        if not active:
            return
        if roster is not None and 'roster' in active:
            active['roster']['end']=dict(roster)
            active['roster']=clean_battle_roster(active['roster'])
        if events is not None:
            base=active.get('_event_base')
            if base is None:
                base=active['_event_base']=events
                active['_event_late']=True
            if base['epoch']!=events['epoch']:
                active['_event_carry']=clean_battle_events(active.get('events'))
                active['_event_base']=events;active['_event_restart']=True
            else:
                carry=active.get('_event_carry',{})
                totals={group:{key:max(0,count-base['totals'].get(group,{}).get(key,0))+carry.get(group,{}).get(key,0) for key,count in values.items()}
                    for group,values in events['totals'].items()}
                for group,values in carry.items():
                    if group=='coverage':continue
                    for key,count in values.items():totals.setdefault(group,{}).setdefault(key,count)
                coverage={key:max(0,count-base['coverage'].get(key,0)) for key,count in events['coverage'].items() if key!='pending'}
                for key,count in carry.get('coverage',{}).items():
                    if key!='pending':coverage[key]=min(1000000000,coverage.get(key,0)+count)
                coverage['pending']=events['coverage'].get('pending',0)
                if active.get('_event_late'):coverage['late_start']=1
                if active.get('_event_restart'):coverage['observer_restarted']=1
                active['events']=dict(totals,coverage=coverage)
        if '_counter_base' in active:
            for key,base in active['_counter_base'].items():
                value=counters.get(key) if counters is not None else None
                if value is not None and value<base:active['_counter_reset'].add(key)
                if value is None or key in active['_counter_reset']:
                    active['counters'][key]=None
                else:
                    active['counters'][key]=value-base
        if enemies:
            self.quiet_since = None
            active['peak'] = max(active['peak'], len(enemies))
            origin = known.get('player_x', 0)
            for x, *_ in enemies:
                if finite(x) and finite(origin):
                    side = '左侧' if x < origin else '右侧'
                    if side not in active['sides']:
                        active['sides'].append(side)
            from advisor_model import enemy_label
            counts = {}
            for item in tuple(known.get('enemy_types', ()))[:8192]:
                kind=item[2] if len(item)>=3 else item[1]
                label = enemy_label(kind)
                counts[label] = counts.get(label, 0) + 1
            for label, count in counts.items():
                if label in active['types'] or len(active['types'])<32:
                    active['types'][label] = max(active['types'].get(label, 0), count)
                else:active['partial']=True
        elif self.quiet_since is None:
            self.quiet_since = now
        ranges = known.get('_fog_ranges', ())
        for side, wall in (status.get('front_walls') or {}).items():
            x, hp, maximum = wall.get('x'), wall.get('hp'), wall.get('peak_max_hp')
            if known_x(x, ranges) and finite(hp) and finite(maximum) and maximum > 0:
                key = side + ' ' + str(round(x, 1))
                percent = max(0, min(100, round(100 * hp / maximum)))
                if key in active['walls'] or len(active['walls'])<32:
                    active['walls'][key] = min(percent, active['walls'].get(key, 100))
                else:active['partial']=True
        breach = status.get('breach') or {}
        event = (breach.get('time'), breach.get('side'), breach.get('x'))
        if (breach and not breach.get('player_demolition') and known_x(breach.get('x'), ranges) and
            event not in active['_seen'] and len(active['breaches']) < 32):
            active['_seen'].add(event)
            active['breaches'].append(str(breach.get('side', '前沿')))
        phase=context.get('battle_phase')
        retreat=all_retreat
        if retreat:
            if self.retreat_since is None:self.retreat_since=now
            elif now-self.retreat_since>=5:
                self._finish('敌群撤退',now,eligible=active.get('_toast_allowed',False))
                self.retreat_latched=True
                return
        else:self.retreat_since=None
        if self.quiet_since is not None and now - self.quiet_since >= 5:
            if phase is None:
                self._finish('敌群离开观察范围', now)
            elif (phase.get('verified') and phase.get('dangerous') is False and
                  not nav.get('enemies')):
                # An empty explored patch alone cannot end a night: the game's
                # danger predicate and the unfiltered existing enemy feed agree.
                self._finish('夜间交战结束', now,eligible=active.get('_night',False) and active.get('_toast_allowed',False))

    def _finish(self, reason, now, partial=False,eligible=False):
        active = self.active
        self.active = None
        self.quiet_since = None
        self.retreat_since=None
        if not active:
            return
        row = self.data['saves'].get(active.pop('save'))
        active.pop('_seen', None)
        active.pop('_night',None)
        active.pop('_toast_allowed',None)
        active.pop('_counter_base',None)
        active.pop('_counter_reset',None)
        active.pop('_event_base',None)
        active.pop('_event_late',None)
        active.pop('_event_restart',None)
        active.pop('_event_carry',None)
        active['seconds'] = max(0, round(now - active.pop('started')))
        active.update(result=reason, partial=bool(active['partial'] or partial))
        if row is not None:
            row['battles'].append(active)
            del row['battles'][:-MAX_BATTLES]
            self._trim()
            self.revision += 1
            if eligible and not partial:
                self.completion_serial+=1
                self.completed=dict(serial=self.completion_serial,row=dict(active),eligible=True)

    def prepared(self, now=None, force=False):
        now = time.monotonic() if now is None else now
        if self.error or self.written == self.revision or not force and now - self.last_flush < 15:
            return None
        self.last_flush = now
        return copy.deepcopy(self.data), self.revision

    def write(self, value, revision):
        atomic_bytes(self.path, json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        return revision
