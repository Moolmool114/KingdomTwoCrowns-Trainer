"""Read the configured lunar calendar, never trigger a moon/event or game call."""
import math
import struct
import time


def next_blood_day(years,day):
    """Actual year/season cycle spans; the game's final year repeats."""
    if not years or day<0:return None
    offset=0
    for index,cycles in enumerate(years):
        total=sum(sum(c) for c in cycles)
        if total<=0:return None
        if index==len(years)-1 and day>=offset+total:
            offset+=(day-offset)//total*total
        for regular,boss,recovery in cycles:
            start,end=offset+regular,offset+regular+boss
            candidate=max(day,start,2)  # Calendar day 1 has a special first-day type.
            if boss and candidate<end:return candidate
            offset+=regular+boss+recovery
    # Looking ahead across the repeat boundary only needs one final-year pass.
    for _ in range(2):
        for regular,boss,recovery in years[-1]:
            start,end=offset+regular,offset+regular+boss
            candidate=max(day,start,2)
            if boss and candidate<end:return candidate
            offset+=regular+boss+recovery
    return None


class BloodMoonSnapshot:
    def __init__(self,game):self.game=game;self.key=None;self.due=0.;self.latest=None
    def read(self,r,managers,director,scope):
        now=time.monotonic();key=(scope,director)
        if key==self.key and now<self.due:return self.latest
        self.key=key;self.due=now+1.;self.latest=None
        try:self.latest=self._read(r,managers,director)
        except (KeyError,ValueError,TypeError,RuntimeError,AttributeError,struct.error):pass
        return self.latest
    def _read(self,r,managers,director):
        g=self.game;mf=r.fields(managers);ef={};enemy=0
        if 'enemies' in mf:
            enemy=g.read_ptr(managers+mf['enemies']);ef=r.fields(enemy) if enemy else {}
        red=ef.get('<isRedMoon>k__BackingField')
        if red is not None and g.read_byte(enemy+red):return {'text':'血月中','urgent':True}
        endless=ef.get('isEndlessNight')
        if endless is not None and g.read_byte(enemy+endless):return {'text':'永夜','urgent':True}
        f=r.fields(director)
        if any(n not in f for n in ('_currentLevelConfig','_startDay','_islandDays')):return None
        if 'forceDay' in f and g.read_int(director+f['forceDay']):return None
        day=g.read_int(director+f['_startDay'])+g.read_int(director+f['_islandDays'])
        network=f.get('_networkDaysInReign')
        if network is not None and g.read_int(director+network)>0:day=g.read_int(director+network)
        if not 0<=day<=100000:return None
        config=g.read_ptr(director+f['_currentLevelConfig']);cf=r.fields(config)
        field='landCycleData'
        if '_usingAlternateLandData' in f and g.read_byte(director+f['_usingAlternateLandData']):field='alternateLandCycleData'
        land=g.read_ptr(config+cf[field]);lf=r.fields(land)
        if r.class_name(land)!='LandData' or 'yearData' not in lf:return None
        cache_key=(self.key,land)
        if cache_key==getattr(self,'calendar_key',None) and time.monotonic()<getattr(self,'calendar_due',0):
            years=self.years
        else:
            years=self.calendar(r,land,lf)
            self.calendar_key=cache_key;self.calendar_due=time.monotonic()+5.;self.years=years
        upcoming=next_blood_day(years,day)
        if upcoming is None:return None
        days=upcoming-day
        return {'text':'今夜血月' if days==0 else ('明夜血月' if days==1 else (f'血月 {days}天' if days<=99 else '血月>99天')),
                'days':days,'urgent':days==0}
    def calendar(self,r,land,lf):
        g=self.game;years=[]
        for year in self.items(r,g.read_ptr(land+lf['yearData']),128):
            yf=r.fields(year);cycles=[]
            for name in ('summerData','autumnData','winterData','springData'):
                season=g.read_ptr(year+yf[name]) if name in yf else 0
                if not season:continue
                sf=r.fields(season)
                if r.class_name(season)!='SeasonData' or 'cycleData' not in sf:return None
                for cycle in self.items(r,g.read_ptr(season+sf['cycleData']),2048):
                    shape=r.fields(cycle)
                    if r.class_name(cycle)!='CycleData':return None
                    counts=tuple(g.read_int(cycle+shape[n]) for n in ('numRegularDays','numBossDays','numRecoveryDays'))
                    if any(not 0<=v<=100000 for v in counts):return None
                    if sum(counts):cycles.append(counts)
            if not cycles:return None
            years.append(cycles)
        return years
    def items(self,r,obj,limit):
        g=self.game
        if r.class_name(obj)!='List`1':return ()
        count=g.read_int(obj+0x18);array=g.read_ptr(obj+0x10)
        capacity=g.read_int(array+0x18) if array else -1
        if not 0<=count<=capacity<=max(limit,4096) or count>limit:return ()
        raw=g.read_mem(array+0x20,count*8) if count else b''
        return tuple(row[0] for row in struct.iter_unpack('<Q',raw)) if raw is not None and len(raw)==count*8 else ()
