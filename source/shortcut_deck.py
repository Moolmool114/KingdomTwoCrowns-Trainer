"""Content preferences and labels for the existing in-game shortcut deck."""
from time import time

from map_discovery import known_x
from ui_language import tr


ORIGINAL_HOTKEYS = (
    ('god_mode','F1','无敌'), ('infinite_stamina','F2','体力'),
    ('free_spend','F3','免费'), ('citizens_invulnerable','F4','子民免伤'),
    ('invulnerable_walls','F7','城墙'), ('super_build','F8','秒建'),
    ('day_night_pause','F9','暂停昼夜'), ('treasury_link','F10','国库互通'),
)
NUMBER_SHORTCUTS = (
    ('worker_courage','Shift+1','工匠不怕怪物'),
    ('fast_coins','Shift+2','快速投币'),
    ('coins_stay_dry','Shift+3','金币不会掉进水里'),
    ('ruler_no_cooldown','Shift+4','神器与人物技能免冷却'),
    ('mount_skill_no_cd','Shift+5','坐骑特技免冷却'),
    ('catapult_safe','Shift+6','投石机友军免伤'),
    ('preserve_camps','Shift+7','保留营地'),
    ('specialist_durability','Shift+8','当前兵种耐久不减'),
    ('hermit_protect','Shift+9','隐士保护'),
    ('campaign_dog_protect','Shift+0','忠犬保护'),
)
SPECIALIST_ROLES = {'shogun':'ninja_durability','norse_lands':'berserker_durability'}
SPECIALIST_DEFAULT = 'pike_durability'
HOTKEYS = (*ORIGINAL_HOTKEYS, *NUMBER_SHORTCUTS,
           ('wallet_capacity','Ctrl+F10','钱袋容量无限'), ('mouse_pointer','Ctrl+M','游戏内鼠标指针'))


def shortcut_target(key, campaign):
    if key == 'specialist_durability':
        return SPECIALIST_ROLES.get(campaign,SPECIALIST_DEFAULT)
    return key


def apply_number_shortcuts(cheats):
    bindings = {key:(cap,ord(cap[-1])) for key,cap,_ in NUMBER_SHORTCUTS}
    specialist = 'specialist_durability'
    for row in cheats:
        target = specialist if row['id'] in (*SPECIALIST_ROLES.values(),SPECIALIST_DEFAULT) else row['id']
        if row['vk'] is None and not row.get('deprecated') and target in bindings:
            cap,vk = bindings[target]
            row.update(vk=vk,modifiers=('shift',),hotkey_name=cap,pill_text=cap,keyboard_target=target)


SECTIONS = (
    ('快捷键状态', tuple((key,label) for key,_,label in HOTKEYS)),
    ('随身状态', (('extra','补充功能状态'), ('ruler_speed','君主速度'),
               ('npc_speed','NPC 速度'), ('hud','HUD 总开关'), ('hide','快捷看板快捷键'))),
    ('边境', (('left','左侧前沿'), ('right','右侧前沿'),
            ('wall','城墙耐久'), ('threat','敌情阶段'), ('count','敌群数量'), ('distance','距城墙'))),
)
DEFAULT_FIELDS = frozenset(key for key,_,_ in ORIGINAL_HOTKEYS) | {key for key,_ in SECTIONS[1][1]} | {
    'wall', 'threat', 'count', 'distance'}
ALL_FIELDS = frozenset(key for _,fields in SECTIONS for key,_ in fields)
ACTIVE = '#E19155'
MUTED = '#C0B8B2'


def selected_fields(value):
    if not isinstance(value, (list, tuple, set, frozenset)):
        return DEFAULT_FIELDS
    return frozenset(key for key in value if isinstance(key,str) and key in ALL_FIELDS)


def deck_items(fields, states, ruler_label, monarch, npc, enabled, status, panels, now=None, *, campaign=''):
    now = time() if now is None else now
    groups = [[] for _ in range(4)]
    for key, hotkey, label in HOTKEYS:
        if key in fields:
            active = bool(states.get(shortcut_target(key,campaign)))
            groups[0].append((f'[{hotkey}]{tr(label)}:{"ON" if active else "OFF"}',
                               ACTIVE if active else '#645449'))
    if 'extra' in fields:
        for key,label in (('anti_steal_coins','无限撒币'),('campaign_dog_protect','忠犬保护')):
            if states.get(key) and key not in fields:
                groups[0].append((f'[{tr(label)}:ON]',ACTIVE))
    if 'ruler_speed' in fields:
        groups[1].append((f'{tr(ruler_label)}:{monarch:.1f}x',ACTIVE))
    if 'npc_speed' in fields:
        groups[1].append((f'NPC:{npc:.1f}x',MUTED))
    if 'hud' in fields:
        groups[2].append((f'[F11]HUD:{"ON" if enabled else "OFF"}',ACTIVE if enabled else '#645449'))
    if 'hide' in fields:
        groups[2].append((tr('[Ctrl+F11]收起'),'#887D75'))

    navigation = status.get('navigation') or {}
    fog_ranges = navigation.get('_fog_ranges')
    for side, label in (('left','左侧'), ('right','右侧')):
        if side not in fields:
            continue
        wall = (status.get('front_walls') or {}).get(label) or {}
        breach = status.get('breach') or {}
        panel = panels.get(label) or {}
        exposed = fog_ranges is None or (wall and known_x(wall['x'],fog_ranges))
        stamp = breach.get('time')
        lost = (breach.get('side') == label and not breach.get('player_demolition') and
                isinstance(stamp,(int,float)) and 0 <= now-stamp < 8 and
                (fog_ranges is None or (breach.get('x') is not None and known_x(breach['x'],fog_ranges))))
        parts = []
        color = '#E2C382'
        if 'wall' in fields and wall and exposed:
            parts.append(f'{wall["hp"]:g}/{wall["peak_max_hp"]:g}')
        if lost and 'threat' in fields:
            parts.append(tr('失守'))
            color = '#FF6968'
        elif panel and exposed:
            enemy_count = panel.get('enemies',0)
            if 'threat' in fields and enemy_count:
                parts.append(tr('抵达前沿' if panel.get('near') else '发现敌群'))
                color = '#F3A263' if panel.get('near') else '#E9CC7F'
            if 'count' in fields and enemy_count:
                parts.append(tr('{count} 敌').format(count=enemy_count))
            distance = panel.get('distance')
            if 'distance' in fields and distance is not None:
                parts.append(f'{distance:.0f} m')
        if parts:
            groups[3].append((tr(label)+' · '+'  '.join(parts),color))
    result = []
    for group in groups:
        if not group:
            continue
        if result:
            result.append(('│','#4D3A2F'))
        result.extend(group)
    return result
