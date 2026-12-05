"""Compatibility inventory from recorded checks and already collected game data."""

from dataclasses import dataclass
from functools import lru_cache

from game_adaptation_catalog import registered_entries
from game_entry_evidence import CAMP_CALLEE, ENTRY_LABELS, ENTRY_VALIDATORS, game_files
from game_fingerprint import CORE_FILES, RESERVED_CORE_ENTRIES
from game_update_check import RUNTIME_EXPORTS
from rule_contracts import CONTRACTS
from workshop_commands import COMMAND_METHODS
from workshop_switches import STATIC_SWITCHES, SWITCH_LABELS


BASE = 'binding:game'
HUD = 'HUD 读取'
READY = {'matched', 'active', 'observed', 'sampled', 'scheduled', 'selected'}
ISSUES = {'blocked', 'dependency', 'missing', 'conflict', 'invalid', 'moved'}
WAITING = {'unchecked', 'scene', 'disabled', 'no_sample', 'located'}
STATUS = {
    'matched': '已匹配', 'active': '核心已接管', 'observed': '已在文件中找到',
    'sampled': '已读到游戏数据', 'scheduled': '已校验，待重新连接', 'selected': '规则已选用',
    'missing': '未匹配', 'conflict': '有冲突或多处匹配', 'invalid': '未读到必要数据',
    'blocked': '基础规则未匹配', 'dependency': '依赖未接通', 'moved': '找到新位置，待核对', 'unchecked': '待检查',
    'located': '已找到候选位置，待校验',
    'scene': '等待游戏地图', 'disabled': 'HUD 已关闭', 'no_sample': '还没有实机读数',
    'reserved': '保留位',
}


@dataclass(frozen=True)
class Entry:
    key: str
    title: str
    group: str
    detail: str = ''
    terms: str = ''


# These rows follow the game's data sources as they fan out into multiple HUD
# drawings. A summary, a screen-space card and a minimap label may share a row.
HUD_ENTRIES = (
    ('hud:scene', 'HUD 连接与地图', '场景、君主和 HUD 主读取通道。', 'Managers Kingdom Game Player'),
    ('hud:camera', 'HUD 相机与分屏', '相机视野、世界坐标和 P1 / P2 的屏幕范围。', '_mainCamera _secondCamera Transform'),
    ('hud:npc', '子民、隐士与持币', '职业、血量、携币和应上缴的金币。', 'Character Damageable Wallet'),
    ('hud:enemies', '敌群、Boss 与雷达', '敌人分型、世界血条、小地图敌群和 Boss 方位。', 'EnemiesManager Greed Boss'),
    ('hud:walls', '城墙耐久与前线', '城墙当前血量、满血量、前线位置和失守事件。', 'Wall Damageable frontline'),
    ('hud:buildings', '建筑耐久与信息卡', '建筑、城门、传送门和洞穴的耐久与状态。', 'Building Damageable Portal'),
    ('hud:construction', '施工进度与屏外清单', '工地现场进度条，以及移出屏幕后保留的施工清单。', 'ConstructionBuildingComponent Construction'),
    ('hud:garrison', '城墙驻军详情', '城墙卡、小地图和建筑详情使用的驻军与容量。', 'garrison wall crew'),
    ('hud:upgrade', '建筑升级与隐士改造', '下一级、升级费用、限制和可用的隐士。', 'Payable Hermit Upgrade'),
    ('hud:payment', '投币槽与缺币提示', '当前投币目标、原版槽位与实付金额。', 'Payable CurrencySlot'),
    ('hud:map', '小地图与岛屿地点', '岛屿边界、可搜索地点、跟随的单位和定位坐标。', 'World Map Transform'),
    ('hud:time', '岛屿时钟与季节', '时间、天数、季节及战役状态。', 'Director Calendar Campaign'),
    ('hud:mount', '坐骑体力与技能', '体力、饱食和坐骑技能冷却。', 'Steed stamina ability'),
    ('hud:economy', '国库、税官与人口', '税官、人口统计、钱袋和国库余额。', 'Banker Wallet Kingdom'),
    ('hud:story', '战役、神像与沙漏', '战役和地图身份、神像、挑战沙漏与奥林匹斯任务。', 'Statue Hourglass Campaign'),
    ('hud:advisor', '经营建议与农庄马厩', '经营建议使用的农庄、马厩和工位数据。', 'Farm Stable facility'),
    ('hud:waves', '前沿预警波与战报', '敌人抵达、城墙失守和战斗事件使用的游戏读数。', 'enemy motion breach battle'),
)

CORE_NAMES = {
    7: '旧版补金币入口', 8: '旧版补钻石入口', 10: '工匠快速施工', 11: '一击砍树', 12: '阻止进入夜晚',
    14: 'NPC 移动速度', 15: '场景管理入口', 17: '旧版防抢币检查', 18: '旧版防抢币搜索',
    29: '原版调试菜单检查', 31: '开发者工坊主线程开关',
}
RUNTIME_ENTRIES = (
    ('runtime:capacity', '无限钱袋', '检查钱袋扩容与恢复用到的游戏入口。', 'Wallet Capacity'),
    ('runtime:grant', '领取金币和钻石', '一次性往君主的钱袋加金币或钻石。', 'Wallet AddCurrency'),
    ('runtime:treasury', '国库互通与税官', '钱袋的支出、国库出入账与税官接管。', 'Banker Wallet'),
    ('runtime:monarch_speed', '君主移动速度', '修改当前君主和坐骑的移动速度。', 'Player Steed Speed'),
    ('runtime:skills', '神器与人物技能免冷却', '人物与神器的组件和技能冷却字段。', 'Ability GetComponentsInChildren'),
    ('runtime:building', '建筑降级、拆除与退款', '判断建筑类型与阶段，再调用相应的游戏逻辑。', 'Building Payable'),
    ('runtime:forest_building', '保留树木建造', '让符合条件的城墙和箭塔仍能投币派工。', 'Forest Wall Tower Construction'),
    ('runtime:calendar', '快进和回拨战役日期', '读取战役天数与累计游玩天数。', 'Director totalGameDays playTimeDays'),
    ('runtime:teleport', '君主瞬移与运镜', '移动角色、重定位相机与恢复跟随。', 'Player Camera Transform'),
    ('runtime:workshop', '工坊调用通道', '检查原版方法调用所需的场景、权限和数据类型。', 'DebugTools WorkshopRuntime'),
)

# These names come from Crownwatch's existing readers, not from AI output.
DEPENDENCY_NAMES = {
    'hud:scene': ('Managers', 'Kingdom', 'Game', 'playerOne'),
    'hud:camera': ('Game', 'Kingdom', '_mainCamera', '_mainCameraComponent', '_secondCamera',
                   '_secondCameraComponent', 'playerOne', 'playerTwo'),
    'hud:npc': ('Character', 'Wallet', 'Damageable'),
    'hud:enemies': ('EnemyManager', 'Damageable'),
    'hud:walls': ('Wall', 'Damageable'),
    'hud:buildings': ('Portal', 'Damageable', 'Payable'),
    'hud:construction': ('ConstructionBuildingComponent', 'Construction'),
    'hud:garrison': ('Wall', 'Archer', 'Knight'),
    'hud:upgrade': ('Payable', 'Hermit'),
    'hud:payment': ('Payable', 'Wallet'),
    'hud:map': ('Managers', 'Kingdom', 'Portal'),
    'hud:time': ('Director', 'landCycleData', 'LandData'),
    'hud:mount': ('Steed',),
    'hud:economy': ('Banker', 'Wallet', 'Kingdom'),
    'hud:story': ('CampaignSaveData', 'LandData'),
    'hud:advisor': ('Payable', 'ConstructionBuildingComponent'),
    'hud:waves': ('EnemyManager', 'Damageable', 'Wall'),
    'runtime:capacity': ('Wallet', 'Player'),
    'runtime:grant': ('Wallet', 'AddCurrency'),
    'runtime:treasury': ('Banker', 'Wallet', 'Payout'),
    'runtime:monarch_speed': ('Player', 'Steed'),
    'runtime:skills': ('GetComponentsInChildren',),
    'runtime:building': ('Payable', 'Damageable', 'Wall'),
    'runtime:forest_building': ('Forest', 'Wall', 'ConstructionBuildingComponent'),
    'runtime:calendar': ('Director', 'totalGameDays', 'playTimeDays'),
    'runtime:teleport': ('Player', 'Transform', '_mainCamera'),
    'runtime:workshop': ('DebugTools', 'Managers'),
}
BASE_EXPORTS = ('il2cpp_domain_get', 'il2cpp_class_from_name', 'il2cpp_runtime_invoke')


@lru_cache(maxsize=1)
def inventory_by_key():
    return {entry.key: entry for entry in inventory_entries()}


@lru_cache(maxsize=256)
def entry_dependencies(key):
    """Describe only names registered by a Crownwatch feature."""
    item = inventory_by_key().get(key)
    if item is None:
        return (), ()
    if key == BASE:
        return ('Managers', 'Kingdom', 'Game'), RUNTIME_EXPORTS
    if key in RUNTIME_EXPORTS:
        return (), (key,)
    if key in DEPENDENCY_NAMES:
        return DEPENDENCY_NAMES[key], BASE_EXPORTS if item.group == HUD else ()
    if item.group not in ('游戏入口', '工坊入口'):
        return (), ()
    owner, _, name = key.partition('.')
    names = [owner, name.split('/')[0]]
    for contract in CONTRACTS.values():
        if owner == contract['klass'] and name == contract['method'] and contract.get('callee'):
            names.extend(contract['callee'])
    return tuple(dict.fromkeys(names)), ()


@lru_cache(maxsize=1)
def inventory_entries():
    rows = {BASE: Entry(BASE, '游戏连接基础规则', '连接', '核对游戏构建和字段布局。HUD 与游戏修改都依赖这个检查。')}
    rows.update((key, Entry(key, name, HUD, detail, terms)) for key, name, detail, terms in HUD_ENTRIES)
    for key, name, group in registered_entries():
        if key not in RUNTIME_EXPORTS:
            if key.startswith('core:'):
                name = CORE_NAMES.get(int(key[5:]), name)
            rows[key] = Entry(key, ENTRY_LABELS.get(key, name), group)
    rows.update((name, Entry(name, name, '公开接口')) for name in RUNTIME_EXPORTS)
    rows[CAMP_CALLEE] = Entry(CAMP_CALLEE, '树林中物件的移除', '游戏入口', '砍树保留营地依赖的游戏入口。')
    for contract in CONTRACTS.values():
        symbols = [(contract['klass'], contract['method'])]
        if contract.get('callee'):
            symbols.append(contract['callee'])
        for owner, method in symbols:
            key = f'{owner}.{method}'
            rows.setdefault(key, Entry(key, key, '游戏入口'))
    by_method = {}
    for code, (method, count) in COMMAND_METHODS.items():
        by_method.setdefault((method, count), []).append(SWITCH_LABELS.get(code, code))
    for (method, count), names in by_method.items():
        key = f'DebugTools.{method}/{count}'
        rows[key] = Entry(key, method, '工坊入口', terms=' '.join(names))
    for code, (_, _, _, owner, member) in STATIC_SWITCHES.items():
        key = f'{owner}.{member}'
        rows[key] = Entry(key, SWITCH_LABELS[code], '工坊入口')
    rows.update((key, Entry(key, name, '运行时接口', detail, terms)) for key, name, detail, terms in RUNTIME_ENTRIES)
    return tuple(rows.values())


def complete_files(files):
    return all(files.get(name) for name in CORE_FILES)


def same_inspection(record, fingerprint):
    inspection = (record or {}).get('inspection') or {}
    files = inspection.get('files') or {}
    if not fingerprint or not complete_files(files):
        return False
    return inspection.get('installation') == fingerprint.get('installation') and files == game_files(fingerprint)


def _scanned_state(checks, key):
    if checks.get('status') != 'checked':
        return 'unchecked'
    states = checks.get('all_states')
    if states is None:
        states = {slot: value for row in (checks.get('features') or {}).values() for slot, value in row['hooks'].items()}
    state = states.get(key)
    count = (checks.get('all_match_counts') or {}).get(key)
    if state == 0 and count and count > 1:
        return 'conflict'
    return {0: 'invalid' if count == 1 else 'missing', 1: 'matched', 2: 'active', 3: 'conflict'}.get(state, 'unchecked')


def _sampled_hud(snapshot, facts):
    structures = snapshot.get('on_screen_structures') or ()
    nav = snapshot.get('navigation') or {}
    advisor = snapshot.get('advisor') or {}
    return {
        'hud:scene': bool(snapshot.get('views')),
        'hud:camera': bool(snapshot.get('views')),
        'hud:npc': bool(snapshot.get('on_screen_citizens')),
        'hud:enemies': any(snapshot.get(key) for key in ('on_screen_greeds', 'on_screen_bosses', 'bosses_left', 'bosses_right')),
        'hud:walls': any(row.get('type') == 'wall' for row in structures),
        'hud:buildings': any(row.get('type') != 'wall' for row in structures),
        'hud:construction': bool(advisor.get('construction') or advisor.get('construction_list')),
        'hud:garrison': bool(snapshot.get('wall_card_garrisons') or facts.get('wall_card_garrisons')),
        'hud:upgrade': bool(snapshot.get('upgrade_cues') or snapshot.get('hermit_cues')),
        'hud:payment': bool(snapshot.get('payment_cues')),
        'hud:map': bool(nav.get('bounds')),
        'hud:time': bool(nav.get('clock') or snapshot.get('clock')),
        'hud:mount': bool(snapshot.get('steed') or advisor.get('skills')),
        'hud:economy': bool(snapshot.get('wallet_balances') or any((snapshot.get('stats') or {}).values())),
        'hud:story': bool(facts.get('blessings') or facts.get('campaign_context')),
        'hud:advisor': bool(advisor.get('facility_stock') or facts.get('facility_stock')),
        'hud:waves': bool(snapshot.get('breach') or snapshot.get('_advisor_enemy_positions') or facts.get('battle_events')),
    }


def hud_states(owner):
    """Read the existing snapshots. This never queues a game read or HUD redraw."""
    reader = owner.hooker
    if not getattr(owner, '_hud_options', {}).get('hud', True):
        return {'default': 'disabled'}
    if not getattr(reader, 'h_process', None):
        return {'default': 'unchecked'}
    if not getattr(owner, '_protected_scene_was_ready', False):
        return {'default': 'scene'}
    process = reader.pid, reader.module_base, getattr(reader, '_process_generation', 0)
    scene = getattr(reader, '_scene_generation', 0)
    snapshot = getattr(owner, '_latest_hud_status', None) or {}
    if (snapshot.get('_projection_process'), snapshot.get('_projection_scene')) == (process, scene):
        facts = getattr(owner, '_advisor_facts', {})
        if tuple((facts.get('scope') or ())[:3]) != (reader.pid, process[2], scene):
            facts = {}
        return {'default': 'no_sample', **{key: 'sampled' for key, seen in _sampled_hud(snapshot, facts).items() if seen}}
    failure = getattr(reader, '_hud_view_failure', None)
    if failure and failure[:2] == (process, scene):
        if failure[2] == 'layout':
            return {'default': 'dependency', 'hud:scene': 'invalid', 'hud:camera': 'invalid'}
        return {'default': 'scene', 'hud:scene': 'matched'}
    return {'default': 'no_sample'}


def interface_rows(record=None, part='result', *, fingerprint=None, hud=None, selected_rule=None,
                   connected=False, selection_loaded=False, deep=False):
    record = record or {}
    inspection = record.get('inspection') or {}
    observations = record.get('observations') or {}
    exports = inspection.get('exports') or {}
    relocations = set(inspection.get('expected_relocations') or ())
    historical = part == 'previous'
    now = fingerprint or {}
    compat = now.get('compatibility') or {}
    rule = record.get(part) or {}
    checks = (now.get('feature_checks') or {}) if connected else {}
    if historical:
        base = 'matched' if rule else 'unchecked'
        observations, exports, checks, hud, relocations = {}, {}, {}, {}, set()
    elif compat.get('verified') or inspection.get('status') in ('compatible', 'verified') or (rule and not inspection):
        base = 'matched'
    elif inspection.get('status') == 'unverified' or (complete_files(game_files(now)) and compat.get('verified') is False):
        base = 'blocked'
    elif inspection.get('status') == 'incomplete':
        base = 'invalid'
    else:
        base = 'unchecked'
    selected_rule = selected_rule or {}
    recovered = (selected_rule.get('entry_rule') or {}).get('entry')
    result_entry = (rule.get('entry_rule') or {}).get('entry')
    investigation = (record.get('investigation') or {}) if not historical else {}
    candidate = investigation.get('entry')
    batch_searches = (investigation.get('batch') or {}).get('searches', {})
    validation = record.get('candidate_status') or {}
    hud = hud or {}
    rows = []
    for entry in inventory_entries():
        key = entry.key
        if key == BASE:
            state = base
        elif entry.group == HUD:
            if base == 'blocked':
                state = 'blocked'
            elif now.get('attach_error') and not connected:
                state = 'invalid' if key == 'hud:scene' else 'dependency'
            else:
                state = hud.get(key, hud.get('default', 'unchecked'))
        elif key.startswith('core:'):
            slot = key.split(':')[1]
            state = 'reserved' if int(slot) in RESERVED_CORE_ENTRIES else _scanned_state(checks, slot)
            if state == 'unchecked' and base == 'blocked':
                state = 'blocked'
        elif key in exports:
            state = 'observed' if exports[key] else 'missing'
        elif key in relocations:
            state = 'observed'
        elif entry.group in ('工坊入口', '运行时接口') and base == 'blocked':
            state = 'blocked'
        else:
            state = {'same_address': 'observed', 'moved_exact': 'moved', 'ambiguous': 'conflict',
                     'body_changed_or_missing': 'missing'}.get(observations.get(key), 'unchecked')
        if not historical and key == recovered:
            state = 'selected' if selection_loaded else 'scheduled'
        elif key == result_entry:
            state = 'matched'
        elif state not in READY and ((key == candidate and validation.get(key) == 'match')
                                     or batch_searches.get(key, {}).get('position_found')):
            state = 'located'
        action = ''
        if not historical and state not in READY and state != 'reserved':
            if key in ENTRY_VALIDATORS and base != 'blocked':
                action = 'repair'
            elif key in ENTRY_LABELS:
                action = 'research'
            elif (deep or key == BASE) and any(entry_dependencies(key)) and state != 'disabled':
                action = 'diagnose'
            elif state in ISSUES:
                action = 'rules'
        rows.append((entry, state, action))
    return rows
