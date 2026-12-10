"""Bounded battle facts over native counters and published enemy snapshots."""
import math
import struct
import time


# Game 2.4.3 Stat enum, decoded from signed compressed metadata constants.
STAT_IDS = {
    'enemy_kills': 9, 'coins_spent': 23, 'bows_bought': 30, 'hammers_bought': 31,
    'crowns_lost': 67, 'beggars_upgraded': 70, 'infected_kills': 109,
    'citizens_recruited': 158, 'shields_bought': 170, 'dogs_lost': 172,
    'pikes_bought': 185, 'petrified': 188, 'enemies_burned': 189,
}
COUNTER_LABELS = {
    'enemy_kills':'击杀魔物', 'infected_kills':'击杀变异体', 'enemies_burned':'点燃次数',
    'coins_spent':'投入金币', 'bows_bought':'补购弓', 'hammers_bought':'补购锤',
    'pikes_bought':'补购长矛', 'shields_bought':'补购盾', 'citizens_recruited':'招募居民',
    'beggars_upgraded':'招募难民', 'dogs_lost':'失去猎犬', 'crowns_lost':'失去皇冠',
    'petrified':'子民石化',
}
ROLE_LABELS = {'citizen':'平民','beggar':'难民','archer':'弓箭手','worker':'工匠',
    'farmer':'农夫','knight':'护卫队','pikeman':'长矛兵','javelin_thrower':'投矛手','ninja':'忍者',
    'berserker':'狂战士','hermit':'隐士','banker':'财政官','merchant':'商人',
    'stableKeeper':'马厩管理员','shield_user':'盾兵'}


def finite(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def retreat_summary(game,status,now=None):
    """Match the current full map batch, including enemies outside exploration."""
    now=time.monotonic() if now is None else now
    sample=getattr(game,'_map_enemy_motion',None)
    if not isinstance(sample,dict) or not finite(sample.get('time')) or not 0<=now-sample['time']<=1.5:return {}
    scope=(getattr(game,'pid',None),getattr(game,'module_base',None),getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
    if tuple(sample.get('scope',()))[:4]!=scope:return {}
    rows=sample.get('rows');enemies=(status.get('navigation') or {}).get('enemies')
    if not isinstance(rows,(tuple,list)) or not isinstance(enemies,(tuple,list)) or not 0<len(rows)==len(enemies)<=8192:return {}
    count=sample.get('retreating')
    if isinstance(count,int) and not isinstance(count,bool) and 0<=count<=len(rows):
        return dict(retreat_verified=True,retreating=count,active_enemies=len(rows),retreat_sample_at=sample['time'])
    identities=set()
    for row in rows:
        if not isinstance(row,dict) or not row.get('uid') or not row.get('native') or not finite(row.get('x')) or not isinstance(row.get('retreat'),bool):return {}
        identity=(row['uid'],row['native'],row.get('wave'))
        if identity in identities:return {}
        identities.add(identity)
    count=sum(row['retreat'] for row in rows)
    return dict(retreat_verified=True,retreating=count,active_enemies=len(rows),retreat_sample_at=sample['time'])


class BattleCounters:
    """One float-array read on the existing optional information worker."""
    def __init__(self):
        self.due=0.;self.latest=None;self.metrics=dict(reads=0,last_ms=0.)

    def read(self,game,runtime,contract,now=None):
        try:return self._read(game,runtime,contract,now)
        except (RuntimeError,ValueError,TypeError,KeyError,AttributeError,OSError,struct.error):
            self.latest=None;return None

    def _read(self,game,runtime,contract,now=None):
        now=time.monotonic() if now is None else now
        if now<self.due:return self.latest
        self.due=now+.5;started=time.perf_counter();self.latest=None
        if not contract('battle_stats'):return None
        from advisor_reader import pointer
        managers=game.get_managers_inst();stats=pointer(game,runtime,managers,'stats')
        if runtime.class_name(stats)!='Stats' or runtime.fields(stats).get('_newStats')!=0x20:return None
        array=game.read_ptr(stats+0x20)
        if not array or runtime.class_name(array) not in ('Single[]','float[]'):return None
        count=game.read_int(array+0x18)
        if not max(STAT_IDS.values())<count<=4096:return None
        raw=game.read_mem(array+0x20,count*4)
        if not raw or len(raw)!=count*4 or game.read_ptr(stats+0x20)!=array or game.read_int(array+0x18)!=count:return None
        values={}
        for key,index in STAT_IDS.items():
            value=struct.unpack_from('<f',raw,index*4)[0]
            if finite(value) and 0<=value<=1000000000 and abs(value-round(value))<.001:values[key]=round(value)
        self.latest=dict(verified=True,at=now,values=values)
        self.metrics['reads']+=1;self.metrics['last_ms']=(time.perf_counter()-started)*1000
        return self.latest


def counter_values(snapshot,now):
    if not isinstance(snapshot,dict) or snapshot.get('verified') is not True or not finite(snapshot.get('at')) or not 0<=now-snapshot['at']<=2.5:return None
    raw=snapshot.get('values')
    if not isinstance(raw,dict):return None
    return {key:value for key,value in raw.items() if key in STAT_IDS and isinstance(value,int) and not isinstance(value,bool) and 0<=value<=1000000000}


def clean_counters(value):
    if not isinstance(value,dict):return {}
    return {key:number for key,number in value.items() if key in STAT_IDS and
            (number is None or isinstance(number,int) and not isinstance(number,bool) and 0<=number<=1000000000)}


def roster_snapshot(game,now=None):
    """Reuse the completed original full-island tally; no extra memory reads."""
    now=time.monotonic() if now is None else now
    tally=getattr(game,'_hud_role_tally',None)
    scope=(getattr(game,'pid',None),getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
    if not tally or getattr(tally,'complete',False) is not True or tuple(getattr(tally,'scope',()) or ())[:3]!=scope:return None
    observed=getattr(tally,'observed',None);counts=getattr(tally,'counts',None)
    if not finite(observed) or not 0<=now-observed<=3 or not isinstance(counts,dict):return None
    values=clean_roster(counts)
    # A completed tally is exhaustive for its registered Character collection.
    return dict(verified=True,complete=True,countLimit=getattr(tally,'countLimit',2048),at=observed,
        values={key:values.get(key,0) for key in ROLE_LABELS})


def clean_roster(value):
    if not isinstance(value,dict):return {}
    result={}
    for key,number in value.items():
        key='knight' if key=='squire' else key
        if key in ROLE_LABELS and isinstance(number,int) and not isinstance(number,bool) and 0<=number<=100000:
            result[key]=min(100000,result.get(key,0)+number)
    return result


def roster_values(snapshot,now):
    if not isinstance(snapshot,dict) or snapshot.get('verified') is not True or not finite(snapshot.get('at')) or not 0<=now-snapshot['at']<=3:return None
    return clean_roster(snapshot.get('values'))


def clean_battle_roster(value):
    if not isinstance(value,dict):return {}
    result={key:clean_roster(value.get(key)) for key in ('start','end')}
    if result['start'] and result['end']:
        result['change']={key:result['end'][key]-count for key,count in result['start'].items() if key in result['end']}
    return result
