"""Interpolate observed coordinates for the map, with no extra game reads."""
from dataclasses import dataclass
import math


@dataclass(slots=True)
class Sample:
    stamp: float
    rows: tuple
    previous: dict
    period: float


def _coordinate(row,index):
    value=row[index]
    return value if isinstance(value,(int,float)) and math.isfinite(value) else None


class MapMotion:
    def __init__(self):
        self.scope=None
        self.samples={}

    def _positions(self,name,rows,stamp,now,part,id_of,limit):
        sample=self.samples.get(name)
        if sample is not None and stamp==sample.stamp and rows!=sample.rows:
            self.samples[name]=Sample(stamp,rows,{},0.)
            return rows
        if sample is None or stamp!=sample.stamp:
            previous={id_of(row):row[part] for row in sample.rows} if sample else {}
            interval=stamp-sample.stamp if sample else 0.
            if not .008<=interval<=.30:
                previous={}
            sample=self.samples[name]=Sample(stamp,rows,previous,min(.105,max(.012,interval)))
        if not sample.previous or now>=stamp+sample.period:
            return sample.rows
        amount=max(0.,(now-stamp)/sample.period)
        moved=[]
        for row in sample.rows:
            x=_coordinate(row,part)
            old=sample.previous.get(id_of(row))
            if x is not None and isinstance(old,(int,float)) and math.isfinite(old) and 0<abs(x-old)<limit:
                row=(*row[:part],old+(x-old)*amount,*row[part+1:])
            moved.append(row)
        return tuple(moved)

    def frame(self,data,views,now):
        if not data or not data.get('bounds'):
            self.scope=None
            self.samples.clear()
            return data
        scope=(data.get('_scope'),data.get('bounds'),len(views))
        if scope!=self.scope:
            self.scope=scope
            self.samples.clear()
        stamps=data.get('_position_times') or {}
        result=dict(data)
        players=tuple((v['player'],v.get('player_x')) for v in views)
        if players and 'player' in stamps:
            players=self._positions('player',players,stamps['player'],now,1,lambda r:r[0],9.)
            result['players']=players
            result['player_x']=next((x for player,x in players if player==1),data.get('player_x'))
        for field,coordinate,key,stamp,limit in (
                ('hermit_targets',2,lambda r:(r[0],r[3]),'companions',8.),
                ('units',0,lambda r:(r[1],r[2]),'units',8.),
                ('_moving_dogs',1,lambda r:r[3:],'companions',8.),
                ('_moving_enemies',0,lambda r:r[3:],'enemies',12.)):
            if stamp in stamps and field in data:
                result[field]=self._positions(field,data[field],stamps[stamp],now,coordinate,key,limit)
        if '_moving_dogs' in result:
            result['companions']=tuple(r[:3] for r in result['_moving_dogs'])
        if '_moving_enemies' in result:
            rows=result['_moving_enemies']
            result['enemies']=tuple(r[:2] for r in rows)
            if 'enemy_types' in data:
                result['enemy_types']=tuple(r[:3] for r in rows)
        # The helper metadata does not affect navigation artwork cache keys.
        return {k:v for k,v in result.items() if k not in MOTION_METADATA}


MOTION_METADATA=frozenset(('_position_times','_moving_dogs','_moving_enemies'))
MOVING_FIELDS=frozenset(('player_x','players','companions','hermit_targets','enemies','enemy_types','units'))
