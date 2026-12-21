"""Bounded observations of scans that already happened; no timer or game IO."""
from collections import deque
import math,threading,time


class ScanMetrics:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.lock=threading.Lock();self.rows=deque(maxlen=60)
        self.scope=None;self.total=0;self.total_over_budget=0

    def add(self,elapsed,budget=None,scope=None,now=None):
        if not isinstance(elapsed,(int,float)) or not math.isfinite(elapsed) or not 0<=elapsed<60000:return
        now=self.clock() if now is None else now
        if not isinstance(now,(int,float)) or not math.isfinite(now):return
        budget=budget if isinstance(budget,(int,float)) and math.isfinite(budget) and budget>0 else None
        second=int(now)
        with self.lock:
            if scope!=self.scope or self.rows and second<self.rows[-1]['second']:
                self.rows.clear();self.scope=scope
            if not self.rows or self.rows[-1]['second']!=second:
                while self.rows and self.rows[0]['second']<=second-60:self.rows.popleft()
                self.rows.append(dict(second=second,first_at=now,last_at=now,count=0,total_ms=0.,max_ms=0.,
                    over_budget=0,budget_known=0,latencies=deque(maxlen=128)))
            row=self.rows[-1];row['last_at']=now;row['count']+=1;row['total_ms']+=elapsed
            row['max_ms']=max(row['max_ms'],elapsed);row['latencies'].append(elapsed)
            row['budget_known']+=int(budget is not None)
            over=budget is not None and elapsed>budget
            row['over_budget']+=int(over);self.total+=1;self.total_over_budget+=int(over)

    def export(self,now=None):
        now=self.clock() if now is None else now
        with self.lock:
            rows=[dict(r,latencies=list(r['latencies'])) for r in self.rows if r['second']>int(now)-60]
            scope=self.scope;total=self.total;over=self.total_over_budget
        count=sum(r['count'] for r in rows);values=sorted(v for r in rows for v in r['latencies'])
        duration=max(0.,now-rows[0]['first_at']) if rows else 0.
        return dict(source='completed_existing_hud_scan_timers',scope=scope,window_seconds=60,
            bucket_seconds=1,count=count,retained_latencies=len(values),percentiles_complete=len(values)==count,
            mean_ms=round(sum(r['total_ms'] for r in rows)/count,4) if count else None,
            p95_ms=values[math.ceil(len(values)*.95)-1] if values else None,
            max_ms=max(r['max_ms'] for r in rows) if rows else None,
            over_budget_count=sum(r['over_budget'] for r in rows),budget_known_count=sum(r['budget_known'] for r in rows),
            observed_window_s=round(duration,3),observed_scans_per_second=round(count/duration,2) if duration>=1 else None,
            last_scan_age_s=round(max(0.,now-rows[-1]['last_at']),3) if rows else None,
            session_scan_count=total,session_over_budget_count=over,
            notes='Scan attempts including failures; excludes preparing metadata, map/atlas, drawing and game FPS. '
                  'Percentiles use at most 128 measured latencies per second; counts, mean, max and budget totals include every scan.')
