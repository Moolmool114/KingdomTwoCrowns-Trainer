"""Names and statuses for the compatibility UI. Keep tool internals out of the list."""

from functools import lru_cache
import json

from game_fingerprint import CORE_ENTRY_SLOTS, HOOK_FEATURES, RESERVED_CORE_ENTRIES
from game_update_check import BASELINE, EXPORTS


OBSERVATIONS = {
    'same_address': '还是原来的位置', 'moved_exact': '找到了一个匹配',
    'ambiguous': '找到几处，无法确定', 'body_changed_or_missing': '没有匹配',
    'no_function_table': '无法检查此入口',
}
VALIDATION = {'match': '和 AI 说的一样', 'missing': 'AI 的建议没能确认', 'rejected': '和 AI 说的不一样'}
FUNCTIONS = {
    'Pikeman.DecrementPikeUses': '长矛兵消耗', 'Forest.UpdateRegion': '树林范围更新',
    'Boulder.HitObject': '巨石命中', 'DamagingArea.OnTriggerEnter2D': '区域伤害',
    'Pool.GetPoolByInstance': '游戏对象池', 'Banker.Payout': '税官付币',
    'DebugTools.SpawnPrefab': '工坊生成单位', 'NetworkBigBoss.get_HasWorldAuth': '游戏模式检查',
}
FAMILIES = {'ktc-game247-original': '2.4.7 原版规则', 'ktc-game247-relocated': '2.4.7 热修规则'}


@lru_cache(maxsize=1)
def registered_entries():
    titles = {}
    for label, slots in HOOK_FEATURES.values():
        for slot in slots:
            tags = titles.setdefault(slot, [])
            if label not in tags:
                tags.append(label)
    return (
        *((f'core:{slot}', ' / '.join(titles.get(slot, ())) or f'核心入口 #{slot:02}', '核心入口')
          for slot in range(CORE_ENTRY_SLOTS)),
        *((row['symbol'], FUNCTIONS.get(row['symbol'], row['symbol']), '游戏入口')
          for row in json.loads(BASELINE.read_bytes()).get('contracts', ())),
        *((name, name, '公开接口') for name in EXPORTS),
    )


def list_entries(record=None, part='result', core_states=None):
    record = record or {}
    rule = record.get(part) or {}
    family = (rule.get('interfaces') or {}).get('family', '')
    approval = rule.get('approval') or {}
    called = record.get('ai_called', bool(record.get('suggestions')) or record.get('status') == 'api_failed')
    provider = ((record.get('provider') or '本机规则') if called else
                ('作者提供' if approval else '本地检查'))
    source = '作者提供' if approval else '软件自带' if family else provider if record else '软件自带的列表'
    build = approval.get('steam_build') or (record.get('steam_build') if part == 'result' else None) or ''
    observations = (record.get('observations') or {}) if part == 'result' else {}
    checks = (record.get('candidate_status') or {}) if part == 'result' else {}
    investigated = record.get('investigation') or {}
    recovered = (rule.get('entry_rule') or {}).get('entry')
    rows = []
    for key, title, group in registered_entries():
        if group == '核心入口':
            slot = int(key.split(':')[1])
            core = (core_states or {}).get(str(slot))
            status = ('保留位' if slot in RESERVED_CORE_ENTRIES else
                      {0: '没有匹配', 1: '还是原来的位置', 2: '当前已启用', 3: '与其他修改冲突'}.get(core))
        else:
            status = OBSERVATIONS.get(observations.get(key))
        if key == recovered:
            status = '已校验的规则'
        elif part == 'result' and key == investigated.get('entry') and checks.get(key) == 'match':
            status = '找到候选，仍需完整规则'
        row_source = 'AI 查找并经本机校验' if key == recovered else source
        rows.append(dict(key=key, title=title, group=group, status=status or '这次没有单独查',
                         candidate=VALIDATION.get(checks.get(key), ''), source=row_source, family=family,
                         family_name=FAMILIES.get(family, family),
                         build=build, provider=provider, model=(record.get('model') or '') if called else ''))
    return rows
