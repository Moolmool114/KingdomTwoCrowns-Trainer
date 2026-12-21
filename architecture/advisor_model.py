"""Optional information rules over snapshots. No process access or mutation."""
import math
import time
from collections import Counter

from map_discovery import disclose_navigation
from map_visibility import MapVisibility
from map_site_catalog import site_category
from enemy_movement import EnemyMovement, wave_number
from ui_language import tr
from warning_wave import DURATION as WAVE_SECONDS

OPTIONS = ('staff', 'frontline', 'skills', 'enemy_types', 'construction', 'construction_list', 'facilities', 'frontline_effect')
LOCKS = ('条件未识别','当前时段不可用','前置任务未完成','不在可建设范围','没有后续升级',
         '需要隐士解锁','需要石材科技','需要铁器科技','需要弩炮隐士','需要军队招募隐士',
         '需要马厩隐士','需要面包／酿造隐士','需要号角隐士','需要珀耳塞福涅','需要火焰隐士',
         '需要船队','木马缺少车轮','已携带货物','木马缺少王冠','巨蛇仍在入口','缺少金块','未锁定','拉神岛任务未完成')
CURRENCIES = {0:'金币',1:'宝石',2:'王冠',3:'骷髅',4:'幽魂',5:'货物',6:'蜡烛',7:'彩蛋'}
PURPOSES={'城墙':'抵挡敌群','箭塔':'提供弓手驻守位置','农庄':'供农夫耕作','马厩':'保管坐骑',
          '弩炮塔':'由工匠操作弩炮','面包房／酿造塔':'制作吸引流民的补给','军队招募塔':'提供军队招募入口',
          '火焰塔':'提供火焰防御','号角城墙':'召集防线部队','王城':'扩展王国建设与招募'}
ENEMY_LABELS = {'Greed':'贪婪怪','GreedBig':'巨人','GreedBoss':'巨人','GreedFlying':'飞行怪',
    'GreedCrownStealer':'夺冠者','GreedCrab':'螃蟹','GreedBoar':'野猪','GreedFloater':'飞行怪',
    'GreedBreeder':'巨人','GreedMask':'面具怪','GreedSmall':'贪婪怪'}

def finite(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)

def filtered_locations(nav, options, query=''):
    if not options.get('map_master',True) or not options.get('minimap',True) or not nav:return ()
    data=disclose_navigation(nav,options.get('map_fog',False))
    data=MapVisibility().select(data,options.get('map_zero_level',True),options.get('map_trees',True))
    categories=set(options.get('map_categories',())) if 'map_categories' in options else None
    origin=data.get('player_x')
    rows=[]
    for target in data.get('_targets',())[:2048]:
        if len(target)<4 or not finite(target[2]):continue
        name=str(target[1]);category=site_category(name)
        if categories is not None and category not in categories:continue
        distance=target[2]-origin if finite(origin) else None
        rows.append(dict(target=tuple(target[:4]),name=name,x=target[2],distance=distance,
                         scope=data.get('_scope'),category=category))
    rows=tuple(sorted(rows,key=lambda r:(abs(r['distance']) if r['distance'] is not None else 0,r['x'],r['target'][0])))
    if not str(query).strip():return rows
    from map_search import rank_locations
    return rank_locations(rows,query)

def direction_text(distance):
    if distance is None:return '—'
    if abs(distance)<.5:return '当前位置'
    return ('← ' if distance<0 else '→ ')+f'{abs(distance):.0f} m'

def construction_state(done,total,previous=None,now=0.,paused=False,workers=None):
    if not all(finite(v) for v in (done,total)) or total<=0 or not 0<=done<=total:return None
    percent=100 if done==total else min(99,round(done/total*100))
    result=dict(done=done,total=total,percent=percent,observed=now,changed=now,state='施工中')
    if done>=total:result['state']='已完成';return result
    if paused:result['state']='已暂停';return result
    if previous and previous.get('total')==total and previous.get('done')==done:
        result['changed']=previous.get('changed',now)
        if now-result['changed']>=8:
            result['state']='待工匠' if workers==0 else '暂未推进'
    return result

def staff_suggestions(status, facts):
    stats=status.get('stats') or {};nav=status.get('navigation') or {};result=[]
    workers=stats.get('workers',facts.get('workers'))
    building=next((row for row in facts.get('facilities',()) if row.get('construction') and row['construction']['percent']<100),None)
    if building and workers==0:result.append(('staff_work','发现施工 · 暂无工匠'))
    recruits=sum(max(0,n) for _,n in nav.get('camp_counts',()) if isinstance(n,int))
    stocks=nav.get('shop_stocks',())
    idle=stats.get('citizens')
    if recruits or isinstance(idle,int) and idle>0 or facts.get('recent_recruit'):
        for role,label in (('bow','弓'),('hammer','锤')):
            counts=[n for _,r,n in stocks if r==role]
            if counts and all(n is not None for n in counts) and sum(counts)==0:
                context=f'待业 {idle}' if isinstance(idle,int) and idle>0 else ('刚招募子民' if facts.get('recent_recruit') else f'可招募 {recruits}')
                result.append(('staff_'+role,context+f' · {label}库存为空'))
    return tuple(result)

class AdvisorAlerts:
    """State changes only; new wall identities need two stable observations."""
    def __init__(self):
        self.scope=None;self.walls={};self.active=set();self.notified={};self.latest=();self.panels={}
        self.entered=0.;self.staff_pending={};self.recruits=None;self.recruited_at=-1000.
        self.movement=EnemyMovement();self.wave_events={};self.event_serial=0;self.last_motion=None
        self.breach_seen=None;self.wave_panels={};self.numbered_births={}
        self.front_scope=None
        self.recent_fronts={}

    def reset_frontline(self):
        self.walls={};self.panels={};self.wave_panels={};self.wave_events={}
        self.movement.clear();self.last_motion=None;self.numbered_births={}
        self.recent_fronts={}

    def _spawn_events(self,nav,walls,retreat_walls,visible,now):
        if not self.movement.births:return
        camp=next((x for name,x,_ in nav.get('markers',()) if name in ('王城','营火') and finite(x)),None)
        bounds=nav.get('bounds')
        midpoint=(bounds[0]+bounds[1])/2 if bounds and all(finite(x) for x in bounds) else None
        self.numbered_births={key:at for key,at in self.numbered_births.items() if now-at<8.}
        candidates={}
        for row in self.movement.births:
            x=row['x']
            if visible is not None and not visible(x):continue
            side=None
            if camp is not None and x!=camp:side='左侧' if x<camp else '右侧'
            elif camp is None:
                outside=[key for key,wall in walls.items() if (x<=wall[1] if key=='左侧' else x>=wall[1])]
                if len(outside)==1:side=outside[0]
                elif midpoint is not None and x!=midpoint:side='左侧' if x<midpoint else '右侧'
            if side is None:continue
            wave=wave_number(row)
            retreat_wall=retreat_walls.get(side)
            if retreat_wall and wave is not None:
                wall_x,retreat_waves=retreat_wall
                if wave in retreat_waves and (x<=wall_x if side=='左侧' else x>=wall_x):continue
            if wave is not None and (side,wave) in self.numbered_births:continue
            candidates.setdefault(side,set()).add(wave)
        for side,waves in candidates.items():
            # A portal can release several bodies on one tick; the map has one
            # ribbon per side. Preserve independent cave or numbered arrivals.
            for wave in waves:
                if wave is not None and len(self.numbered_births)<128:
                    self.numbered_births[side,wave]=now
            event=self.wave_events.get(side,{})
            if now-event.get('yellow',(0,-1000))[1]<WAVE_SECONDS:continue
            self.event_serial+=1
            self.wave_events[side]=dict(event,yellow=(self.event_serial,now))

    def update(self,status,facts,options,now=None,paused=False):
        now=time.monotonic() if now is None else now
        nav=status.get('navigation') or {}
        process=status.get('_projection_process')
        scope=facts.get('scope') or (process,nav.get('_scope'))
        if scope!=self.scope:
            self.scope=scope;self.active=set();self.notified={};self.entered=now
            self.staff_pending={};self.recruits=None;self.recruited_at=-1000.
        scene=status.get('_projection_scene')
        front_scope=(process,scene) if scene is not None else scope
        if front_scope!=self.front_scope:
            self.front_scope=front_scope
            self.reset_frontline()
            breach=status.get('breach') or {}
            self.breach_seen=(breach.get('side'),breach.get('time'),breach.get('x')) if breach else None
        previous_panels=self.panels
        self.panels={};self.wave_panels={}
        if paused:self.reset_frontline();self.latest=();self.staff_pending={};return ()
        if finite(facts.get('observed')) and now-facts['observed']>5:facts=dict(facts,facilities=())
        rows=[]
        if options.get('staff'):
            nav=status.get('navigation') or {}
            recruits=sum(n for _,n in nav.get('camp_counts',()) if isinstance(n,int) and n>=0) if nav.get('bounds') else None
            if self.recruits is not None and recruits is not None and recruits<self.recruits:self.recruited_at=now
            self.recruits=recruits
            # Tool warnings accompany actual demand, not merely an untouched camp.
            idle=(status.get('stats') or {}).get('citizens')
            daytime=facts.get('daytime') is True
            nearby=bool(status.get('on_screen_greeds'))
            origin=nav.get('player_x')
            if not nearby and finite(origin):
                nearby=any(finite(x) and abs(x-origin)<25 for x,_ in nav.get('enemies',()))
            quiet=not(nearby or status.get('bosses_left') or status.get('bosses_right') or status.get('breach'))
            candidates=staff_suggestions(status,dict(facts,recent_recruit=now-self.recruited_at<60))
            keys=set()
            for key,text in candidates:
                eligible=key=='staff_work' or (daytime and quiet and
                    (isinstance(idle,int) and idle>0 or now-self.recruited_at<60))
                if not eligible:continue
                keys.add(key);since=self.staff_pending.setdefault(key,now)
                if now-self.entered>=6 and now-since>=3:rows.append((key,text))
            self.staff_pending={k:v for k,v in self.staff_pending.items() if k in keys}
        if options.get('frontline'):
            walls=status.get('front_walls') or {}
            sample=status.get('_advisor_enemy_motion')
            self.movement.update(sample,now)
            new_motion=sample is not None and sample.get('time')!=self.last_motion
            if sample:self.last_motion=sample.get('time')
            enemies=status.get('_advisor_enemy_positions',nav.get('enemies',()))
            visible_enemy=None
            if not enemies:enemies=tuple((r['x'],False) for r in status.get('on_screen_greeds',()) if finite(r.get('x')))
            # These are real, live enemies from the existing published cache.
            # Seeing one in the first snapshot means "sighted", not "spawned
            # this frame". Fog also gates this optional off-screen information.
            if options.get('map_fog') or '_fog_ranges' in nav:
                from map_discovery import known_x
                ranges=nav.get('_fog_ranges',nav.get('explored_ranges',()))
                visible_enemy=lambda x:known_x(x,ranges)
                enemies=tuple(row for row in enemies if known_x(row[0],ranges))
            # Validate once for both sides instead of repeating numeric checks
            # for each wall. This is a pure projection of the existing cache.
            enemy_x=tuple(x for x,_ in enemies if finite(x))
            recent_fronts={key:observed for key,observed in self.recent_fronts.items() if now-observed<=2.}
            current={};retreat_walls={}
            for side,wall in walls.items():
                if not wall or not all(finite(wall.get(k)) for k in ('x','hp','peak_max_hp')):continue
                identities=status.get('_advisor_wall_identity',{})
                if '_advisor_wall_identity' in status and not identities.get(side):continue
                key=(side,wall['x'],wall.get('lvl'),identities.get(side));current[side]=key
                if not 0<wall['hp']<=wall['peak_max_hp']:continue
                recent_fronts[side,wall['x']]=now
                if self.walls.get(side)!=key:continue
                if any(abs(row.get('x',1e9)-wall['x'])<.01 and row.get('construction') and
                       row['construction']['percent']<100 for row in facts.get('facilities',())):continue
                # A breach notice describes the former wall, not every live
                # front on the island. Current intact identities have already
                # been validated above; the painter avoids the notice itself.
                low=wall['hp']/wall['peak_max_hp']<.5
                if low:rows.append((('wall',side),side+'前沿 · 耐久偏低'))
                outward=-1 if side=='左侧' else 1
                distances=[outward*(x-wall['x']) for x in enemy_x if outward*(x-wall['x'])>=0]
                motion,retreating=self.movement.side(wall['x'],outward,visible_enemy)
                if retreating:
                    retreat_waves={wave_number(row) for row in motion if row.get('retreat') or
                                   row['speed'] is not None and outward*row['speed']>.15}
                    retreat_walls[side]=(wall['x'],retreat_waves)
                    distances=[]
                closest=min(distances) if distances else None
                # A small release margin prevents a creature idling at the
                # threshold from repeatedly expanding/collapsing the card.
                release=21 if previous_panels.get(side,{}).get('near') else 18
                near=closest is not None and closest<=release
                if near:
                    rows.append((('enemy',side),side+'前沿 · 敌群逼近'))
                elif distances:
                    rows.append((('sighting',side),side+'前沿 · 发现敌群'))
                if low or distances:
                    self.panels[side]=dict(side=side,low=low,hp=wall['hp'],maximum=wall['peak_max_hp'],
                        enemies=len(distances),distance=closest,
                        nearby_count=sum(distance<=18 for distance in distances),
                        phase='urgent' if low or near else 'early',near=near)
                    event=self.wave_events.get(side,{})
                    # Red is an arrival transition, not an already damaged wall
                    # or an existing enemy revealed by enabling the option.
                    previous=previous_panels.get(side,{})
                    if near and previous.get('enemies',0)>0 and not previous.get('near') and not retreating and now-event.get('red_at',-1000)>8:
                        self.event_serial+=1;event=dict(event,red=(self.event_serial,now),red_at=now)
                    self.wave_events[side]=event
            self.walls=current
            self.recent_fronts=recent_fronts
            if new_motion:self._spawn_events(nav,current,retreat_walls,visible_enemy,now)
            breach=status.get('breach') or {}
            identity=(breach.get('side'),breach.get('time'),breach.get('x')) if breach else None
            if identity and identity!=self.breach_seen:
                self.breach_seen=identity
                side=breach.get('side');stamp=breach.get('time')
                if (side in ('左侧','右侧') and finite(stamp) and 0<=time.time()-stamp<8 and
                    finite(breach.get('x')) and any(key==side and abs(breach['x']-x)<.05 for key,x in recent_fronts) and
                    not breach.get('player_demolition') and
                    (visible_enemy is None or finite(breach.get('x')) and visible_enemy(breach['x']))):
                    self.event_serial+=1
                    self.wave_events[side]=dict(self.wave_events.get(side,{}),black=(self.event_serial,now))
            for side,panel in self.panels.items():
                event=self.wave_events.get(side,{})
                panel['waves']=tuple((color,*event[color]) for color in ('yellow','red') if color in event)
            for side,event in self.wave_events.items():
                black=event.get('black')
                if black and 0<=now-black[1]<WAVE_SECONDS:
                    self.wave_panels[side]=dict(side=side,phase='breach',waves=(('black',*black),))
                    continue
                fresh=tuple((color,*event[color]) for color in ('yellow','red') if
                            color in event and 0<=now-event[color][1]<WAVE_SECONDS)
                if fresh:
                    self.wave_panels[side]=dict(side=side,phase='early',waves=fresh)
        else:
            self.reset_frontline()
            breach=status.get('breach') or {}
            self.breach_seen=(breach.get('side'),breach.get('time'),breach.get('x')) if breach else None
        active={key for key,_ in rows};fresh=[]
        for key,text in rows:
            if key not in self.active and now-self.notified.get(key,-1000)>=30:
                fresh.append(text);self.notified[key]=now
        self.active=active;self.latest=tuple(text for _,text in rows)
        return tuple(fresh)

def enemy_label(kind):
    from entity_catalog import ENEMY_TYPES,enemy_name
    if isinstance(kind,int):return enemy_name(kind)
    return ENEMY_TYPES.get(kind,('',ENEMY_LABELS.get(kind,'其他敌人')))[1]

def enemy_group_caption(kinds):
    counts=Counter(enemy_label(kind) for kind in kinds)
    return ' / '.join(f'{tr(name)} {n}' for name,n in sorted(counts.items()))

def draw_skill_status(canvas,status,width,y,font,*,x=None):
    rows=(status.get('advisor') or {}).get('skills',{}).get(status.get('player',1),())
    if not rows:return
    ready=sum(row.get('ready') is True for row in rows);known=sum(row.get('ready') is not None for row in rows)
    text='技能 '+(f'{ready}/{len(rows)} 就绪' if known==len(rows) else '状态未识别')
    canvas.create_text(width//2+175 if x is None else x,y,text=tr(text),anchor='w',font=(font,-12),
        fill='#9BE8BE' if ready else '#D8BD83',tags='advisor_skill')

def construction_rows(status,width):
    from construction_overlay import construction_caption
    lo=status.get('cam_min_x');span=status.get('cam_w')
    if not finite(lo) or not finite(span) or span<=0:return ()
    return tuple(dict(row,sx=width*(row['x']-lo)/span,uid=('construction',row['uid']),
                      label=construction_caption(row))
        for row in (status.get('advisor') or {}).get('construction',())
        if finite(row.get('x')) and lo<=row['x']<lo+span and 0<=row.get('percent',100)<100)

def draw_construction(canvas,rows,tiers,bar_y,font):
    for row,tier in zip(rows,tiers):
        x=row['sx'];y=bar_y(tier);percent=row['percent']
        canvas.create_text(x,y-9,text=tr(row['name']+' · 施工 '+str(percent)+'%'),
            fill='#F4D28C',font=(font,-12),tags='advisor_construction')
        canvas.create_rectangle(x-58,y,x+58,y+6,fill='#302B24',outline='#8E7953',tags='advisor_construction')
        canvas.create_rectangle(x-57,y+1,x-57+114*percent/100,y+5,
            fill='#D9B96E',outline='',tags='advisor_construction')
