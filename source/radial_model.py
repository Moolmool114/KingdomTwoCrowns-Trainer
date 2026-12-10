"""Pure wheel configuration, geometry and key gesture state. No game access."""
from dataclasses import dataclass
import math
import re

SLOTS=8
HOTKEYS={'Alt+Q':(0x51,('alt',)), 'Alt+E':(0x45,('alt',)),
         'Alt+R':(0x52,('alt',)), 'Alt+G':(0x47,('alt',)),
         'Ctrl+Q':(0x51,('ctrl',)), 'Ctrl+E':(0x45,('ctrl',))}
DEFAULT_SLOTS=('cheat:infinite_stamina','cheat:free_spend','cheat:invulnerable_walls',
    'cheat:worker_courage','cheat:fast_coins','cheat:treasury_link','hud:master','hud:map')

@dataclass(frozen=True)
class Entry:
    key:str
    label:str
    group:str
    kind:str
    target:str
    icon:str='castle'

HUD_ROWS=(
    ('master','HUD 总开关','boss_hud_enabled','toggle_master_hud','castle'),
    ('launcher','游戏内唤醒按钮','hud_launcher_enabled','toggle_hud_launcher','castle'),
    ('map','小地图总开关','map_master_enabled','toggle_map_master','border'),
    ('minimap','岛屿小地图','minimap_enabled','toggle_navigation_hud','border'),
    ('minimap_greed','实时怪物位置','minimap_enemies','toggle_navigation_hud','rift'),
    ('citizens','子民血条','citizen_bar_enabled','toggle_citizen_bar','camp'),
    ('structures','建筑耐久','structure_bar_enabled','toggle_structure_bar','wall'),
    ('stamina','坐骑耐力条','stamina_bar_enabled','toggle_stamina_bar','steed_spawn'),
    ('boss','首领血条','boss_bar_enabled','toggle_boss_bar','portal'),
    ('radar','突袭雷达','boss_radar_enabled','toggle_boss_radar','rift'),
    ('greed','魔物血条','greed_bar_enabled','toggle_greed_bar','rift'),
    ('merge','血条合并','merge_bars_enabled','toggle_merge_bars','tool_shop'),
    ('stats','人口统计','stats_hud_enabled','toggle_stats_hud','camp'),
    ('deck','快捷看板','hotkey_deck_enabled','toggle_hotkey_deck_ui','castle'),
    ('pause','暂停菜单避让','hud_hide_on_menu','toggle_pause_hud','hourglass'),
    ('upgrade','建筑升级提示','upgrade_hint','','tool_shop'),
    ('hermit','隐士改造提示','hermit_hint','','castle'),
    ('payment','投币不足提示','payment_hint','','treasury'),
    ('clock','时间与季节','clock_enabled','toggle_navigation_hud','hourglass'),
    ('information','防线与经营信息','information_enabled','toggle_information_hud','castle'),
    ('fog','小地图防剧透','minimap_fog','toggle_navigation_hud','border'),
    ('fold','小地图静止收起','minimap_auto_fold','toggle_navigation_hud','border'),
    ('workers','工匠位置','minimap_workers','toggle_navigation_hud','tool_shop'),
    ('farmers','农夫位置','minimap_farmers','toggle_navigation_hud','farm'))
HUD_BY_KEY={row[0]:row for row in HUD_ROWS}
SHORT_LABELS={
    'god_mode':'君主免伤','infinite_stamina':'无限体力','free_spend':'免费消费',
    'invulnerable_walls':'城墙免伤','treasury_link':'国库互通','wallet_capacity':'钱袋容量无限',
    'citizens_invulnerable':'子民免伤','campaign_dog_protect':'伙伴防盗',
    'worker_courage':'工匠不怕怪物','fast_coins':'快速投币','coins_stay_dry':'金币不会掉进水里','fast_beggars':'难民生成加速','archers_no_queue':'弓箭手不排队',
    'super_build':'极速建造与砍树','hermit_protect':'隐士防绑架','skull_island_timer_freeze':'骷髅岛沙漏冻结',
    'day_night_pause':'暂停昼夜','mount_skill_no_cd':'坐骑技能免冷却','mouse_pointer':'游戏鼠标指针'}
ICONS={'infinite_stamina':'steed_spawn','free_spend':'gem_chest','invulnerable_walls':'wall',
    'worker_courage':'tool_shop','fast_coins':'gem_chest','coins_stay_dry':'gem_chest','treasury_link':'castle',
    'wallet_capacity':'gem_chest','fast_beggars':'camp','archers_no_queue':'weapon_shop',
    'preserve_camps':'camp','day_night_pause':'hourglass','ruler_no_cooldown':'statue'}

def clean_label(text):
    text=re.sub(r'\s*\[[^\]]*\]\s*','',str(text)).strip()
    text=re.sub(r'^[^\w\u3400-\u9fff]+','',text).strip()
    return text or '—'

def build_catalog(configs,advisor_labels=(),campaign_labels=(),workshop_labels=()):
    """Explicit reversible entries only. Exclude grants, legacy and alias copies."""
    rows=[];seen=set()
    for row in configs:
        key=row['id']
        if (row.get('deprecated') or 'action_currency' in row or key.startswith('remote_') or
            key in ('unlock_debug','companion_anti_steal','full_coins','full_gems')):continue
        if row.get('cheat_id') is None and not row.get('custom_basic') and not row.get('custom_rule') and key not in ('mouse_pointer','day_night_pause'):continue
        entry=Entry('cheat:'+key,SHORT_LABELS.get(key,clean_label(row['name'])),'基础功能','cheat',key,ICONS.get(key,'castle'))
        rows.append(entry);seen.add(entry.key)
    rows.extend(Entry('hud:'+key,label,'HUD 与地图','hud',key,icon) for key,label,*_,icon in HUD_ROWS)
    rows.append(Entry('card:garrison','卡片 · 城墙驻军','HUD 与地图','card','garrison','wall'))
    rows.extend(Entry('hud:'+key,label,'HUD 与地图','footer',key,icon) for key,label,icon in (
        ('management_text_background','防线与经营文字背景','border'),
        ('facility_text_background','农庄与马厩文字背景','farm')))
    rows.extend(Entry('advisor:'+key,label,'岛屿情报','advisor',key,'statue') for key,label in advisor_labels)
    rows.extend(Entry('campaign:'+key,label,'战况与历史','campaign',key,'castle') for key,label in campaign_labels)
    rows.extend(Entry('workshop:'+key,label,'开发者工坊','workshop',key,'workshop') for key,label in workshop_labels
                if key not in ('DIR_DAY_NIGHT_TOGGLE','WALL_INVULNERABLE','DIR_TIMESCALE_ZERO'))
    result={entry.key:entry for entry in rows}
    if len(result)!=len(rows):raise ValueError('Duplicate wheel entry')
    return result

def normalize_config(raw,known):
    raw=raw if isinstance(raw,dict) else {}
    values=raw.get('slots',DEFAULT_SLOTS)
    if not isinstance(values,(tuple,list)):values=DEFAULT_SLOTS
    slots=[];seen=set()
    for value in values[:SLOTS]:
        if not isinstance(value,str) or value not in known or value in seen:value=''
        slots.append(value)
        if value:seen.add(value)
    slots+=['']*(SLOTS-len(slots))
    enabled=raw.get('enabled',True)
    return dict(schema=1,enabled=enabled if isinstance(enabled,bool) else True,
        hotkey=raw.get('hotkey') if isinstance(raw.get('hotkey'),str) and raw['hotkey'] in HOTKEYS else 'Alt+Q',slots=slots)

def assign_slot(config,index,key):
    """Moving an existing entry swaps slots instead of duplicating a toggle."""
    if not 0<=index<SLOTS:raise IndexError(index)
    result=dict(config,slots=list(config['slots']))
    old=result['slots'][index]
    if key and key in result['slots']:
        other=result['slots'].index(key);result['slots'][other]=old
    result['slots'][index]=key
    return result

def hit_slot(dx,dy,inner=80,outer=270):
    if not all(math.isfinite(v) for v in (dx,dy,inner,outer)):return None
    distance=math.hypot(dx,dy)
    if distance<inner or distance>outer:return None
    return int(((math.atan2(dx,-dy)+math.pi/8)%(2*math.pi))/(math.pi/4))

def ring_points(index,inner,outer,center,gap=.035):
    start=index*math.pi/4-math.pi/8+gap;end=(index+1)*math.pi/4-math.pi/8-gap
    angles=[start+(end-start)*n/16 for n in range(17)]
    return tuple(v for radius,seq in ((outer,angles),(inner,reversed(angles)))
                 for angle in seq for v in (center+math.sin(angle)*radius,center-math.cos(angle)*radius))

class Gesture:
    """Worker-owned edge detector. Cancelled holds stay blocked until key-up."""
    def __init__(self):
        self.down=False;self.active=False;self.token=0;self.scope=None;self.blocked=False

    def step(self,down,allowed,scope,cancel=False):
        prior=self.down;self.down=bool(down)
        if self.active and (cancel or not allowed or scope!=self.scope):
            self.active=False;self.blocked=bool(down)
            return 'cancel',self.token,self.scope
        if self.active and not down:
            self.active=False
            return 'release',self.token,self.scope
        if not down:self.blocked=False
        if cancel and down:self.blocked=True
        if down and not prior and allowed and not self.blocked:
            self.token+=1;self.active=True;self.scope=scope
            return 'open',self.token,scope
        return None

    def cancel(self):
        self.active=False;self.blocked=self.down;self.token+=1
