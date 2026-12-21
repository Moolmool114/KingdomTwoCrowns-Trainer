"""Bounded motion evidence from already-published real enemy snapshots.

No game reads, prediction, timers, camera-relative positions or mutation.
"""
import math
from statistics import median


def wave_number(row):
    wave=row.get('wave')
    return wave if type(wave) is int and wave>=0 and not row.get('standalone_spawn') else None


class EnemyMovement:
    def __init__(self):self.clear()

    def clear(self):
        self.scope=None;self.observed=None;self.history={};self.rows=();self.births=()

    def update(self,sample,now):
        if not sample or not isinstance(sample.get('time'),(int,float)):
            self.rows=();self.births=();return self
        at=sample['time'];scope=sample.get('scope')
        if not math.isfinite(at) or not 0<=now-at<=2:
            self.rows=();self.births=();return self
        if scope!=self.scope or self.observed is not None and not 0<=at-self.observed<=3:
            self.clear();self.scope=scope
        if at==self.observed:return self
        baseline=self.observed is None
        previous=self.history;current={};rows=[];born=[]
        for raw in sample.get('rows',())[:8192]:
            x=raw.get('x');uid=(raw.get('uid'),raw.get('native'))
            if not uid[0] or not isinstance(x,(int,float)) or not math.isfinite(x):continue
            old=previous.get(uid);speed=None
            standalone=raw.get('standalone_spawn') is True
            wave=None if standalone else raw.get('wave')
            if (old and old[2]!=wave and type(old[2]) is int and old[2]>=0 and type(wave) is int and wave>=0):
                old=None
            if old and .08<=at-old[1]<=2:
                delta=x-old[0]
                if abs(delta)<=30*(at-old[1]):speed=delta/(at-old[1])
            row=dict(raw,speed=speed);rows.append(row);current[uid]=(x,at,wave)
            # A newly observed *active, living* wave member after the initial
            # baseline is evidence of emergence. Opening HUD/zoom/fog is not.
            if (not baseline and old is None and not row.get('retreat') and
                    (standalone or type(wave) is int and wave>=0)):
                born.append(row)
        # A momentarily unreadable active transform is not a second spawn.
        if len(current)<8192 and current.keys()!=previous.keys():
            for uid,row in previous.items():
                if len(current)>=8192:break
                if uid not in current and at-row[1]<=1.25:current[uid]=row
        self.history=current;self.rows=tuple(rows);self.births=tuple(born);self.observed=at
        return self

    def side(self,wall_x,outward,visible=None):
        rows=tuple(r for r in self.rows if outward*(r['x']-wall_x)>=0 and (visible is None or visible(r['x'])))
        if not rows:return rows,False
        fleeing=sum(r.get('retreat') is True for r in rows)
        speeds=[outward*r['speed'] for r in rows if r.get('speed') is not None]
        # A few moving stragglers do not label an otherwise stationary or
        # approaching group as retreating. Explicit native retreat is stronger.
        retreat=(fleeing/len(rows)>=.6 or len(speeds)>=max(1,len(rows)*.6)
                 and median(speeds)>.25 and sum(v>.15 for v in speeds)/len(rows)>=.6)
        return rows,bool(retreat)
