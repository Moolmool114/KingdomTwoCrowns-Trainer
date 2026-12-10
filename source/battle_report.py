"""Presentation of published battle facts; no game reads or polling."""
from dataclasses import dataclass
import math

from battle_facts import COUNTER_LABELS, ROLE_LABELS
from battle_events import GROUP_LABELS, ITEM_LABELS, PROJECTILE_LABELS, CURRENCY_LABELS, LOOT_LABELS


@dataclass(frozen=True)
class ReportRow:
    label: str
    value: str
    tone: str = 'neutral'
    strong: bool = False


EN = {
    '战果':'Outcome', '人员':'People', '装备补给':'Equipment & supplies', '防线':'Defences',
    '击杀魔物':'Greed slain', '击杀变异体':'Infected slain', '点燃次数':'Ignitions',
    '投入金币':'Coins paid', '补购弓':'Bows bought', '补购锤':'Hammers bought',
    '补购长矛':'Pikes bought', '补购盾':'Shields bought', '招募居民':'Citizens recruited',
    '招募难民':'Beggars recruited', '失去猎犬':'Dogs lost', '失去皇冠':'Crowns lost',
    '子民石化':'Petrified subjects', '受击次数':'Hits received', '受击退职':'Forced retirement',
    '阵亡':'Deaths', '被掳':'Captures', '承受伤害':'Damage received', '掉落装备':'Equipment dropped',
    '受击掉币':'Currency dropped on hit', '投射消耗':'Projectiles used', '被夺物资':'Supplies stolen',
    '弓':'Bow', '锤':'Hammer', '农具':'Scythe', '长矛':'Pike', '盾':'Shield',
    '骑士装备':'Guard equipment', '忍具':'Ninja equipment', '面包':'Bread', '油桶':'Oil barrel',
    '炸弹':'Bomb', '其他装备':'Other equipment', '石弹':'Boulder', '火罐':'Fire jar',
    '火焰弹':'Fire shot', '其他投射物':'Other projectiles', '金币':'Coins', '宝石':'Gems',
    '平民':'Citizen', '难民':'Beggar', '弓箭手':'Archer', '工匠':'Builder', '农夫':'Farmer',
    '骑士':'Knight', '护卫队':'Guard squad', '侍从':'Squire', '长矛兵':'Pikeman', '投矛手':'Javelin thrower', '忍者':'Ninja',
    '狂战士':'Berserker', '隐士':'Hermit', '财政官':'Banker', '商人':'Merchant',
    '马厩管理员':'Stable keeper', '盾兵':'Shield bearer', '英灵':'Ghost warrior',
    '英灵首领':'Ghost leader', '敌群峰值':'Peak enemies', '破墙次数':'Wall breaches',
    '最低耐久':'Lowest durability', '兵力':'Forces', '左侧':'Left', '右侧':'Right',
    '夜间战报':'Battle report', '展开':'Open', '收起':'Fold', '交战结束':'Battle ended',
    '夜间交战结束':'Night battle ended', '敌群撤退':'Enemies retreated', '敌群已撤退':'Enemies retreated',
    '观察中断':'Observation ended', '前沿':'Front',
}


def label(text, language='zh'):
    return EN.get(text, text) if language == 'en' else text


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def figure(value):
    if not _number(value): return '—'
    return f'{int(value):,}' if value == int(value) else f'{value:,.1f}'


def _sum(source):
    if not isinstance(source, dict): return None
    return sum(value for value in source.values() if _number(value))


def sections(row, language='zh'):
    """All details remain addressable; pagination is a renderer concern."""
    row = row if isinstance(row, dict) else {}
    counters = row.get('counters') if isinstance(row.get('counters'), dict) else {}
    events = row.get('events') if isinstance(row.get('events'), dict) else {}
    t = lambda value: label(value, language)
    times = '次' if language == 'zh' else ' times'

    def counter(key, tone='neutral', strong=False):
        value = counters.get(key)
        return ReportRow(t(COUNTER_LABELS[key]), figure(value), tone if _number(value) and value else 'muted', strong)

    outcome = [counter('enemy_kills', 'result', True), counter('infected_kills', 'result'),
               counter('enemies_burned', 'result'), ReportRow(t('敌群峰值'), figure(row.get('peak')))]
    for name, value in (row.get('types') or {}).items():
        if _number(value): outcome.append(ReportRow(t(str(name))+' · '+t('敌群峰值'), figure(value)))

    people = []
    for group, tone in (('dead','loss'), ('captured','loss'), ('demoted','spent'), ('harmed','spent'), ('damage','spent')):
        source = events.get(group)
        total = _sum(source)
        suffix = times if group in ('demoted','harmed') and total is not None else ''
        people.append(ReportRow(t(GROUP_LABELS[group]), figure(total)+suffix,
                                tone if total else 'muted', group in ('dead','captured')))
        if isinstance(source, dict):
            for role, value in sorted(((key,value) for key,value in source.items() if _number(value)), key=lambda item: (-item[1], item[0])):
                if role in ROLE_LABELS and _number(value) and value:
                    people.append(ReportRow(t(GROUP_LABELS[group])+' · '+t(ROLE_LABELS[role]),
                                           figure(value)+(times if group in ('demoted','harmed') else ''), tone))
    people.extend(counter(key, 'loss') for key in ('petrified','dogs_lost','crowns_lost'))
    roster = row.get('roster') if isinstance(row.get('roster'), dict) else {}
    start, end = roster.get('start'), roster.get('end')
    if isinstance(start, dict) and isinstance(end, dict):
        for role in ROLE_LABELS:
            first, last = start.get(role), end.get(role)
            if not (first or last): continue
            change = last-first if _number(first) and _number(last) else None
            delta = '—' if change is None else f'{change:+,}'
            people.append(ReportRow(t('兵力')+' · '+t(ROLE_LABELS[role]),
                figure(first)+' → '+figure(last)+'  ('+delta+')', 'loss' if change is not None and change<0 else 'gain' if change else 'neutral'))
    else:
        people.append(ReportRow(t('兵力'), '—', 'muted'))
    people.extend(counter(key, 'gain') for key in ('citizens_recruited','beggars_upgraded'))

    supplies = []
    for group, names in (('projectiles',PROJECTILE_LABELS), ('equipment_dropped',ITEM_LABELS),
                         ('currency_dropped',CURRENCY_LABELS), ('looted',LOOT_LABELS)):
        source = events.get(group)
        if not isinstance(source, dict):
            supplies.append(ReportRow(t(GROUP_LABELS[group]), '—', 'muted'))
            continue
        present = [(key,value) for key,value in source.items() if key in names and _number(value) and value]
        if present:
            for key, value in sorted(present, key=lambda item: (-item[1], item[0])):
                supplies.append(ReportRow(t(GROUP_LABELS[group])+' · '+t(names[key]),figure(value),
                                          'loss' if group=='looted' else 'spent'))
        else:
            supplies.append(ReportRow(t(GROUP_LABELS[group]),'0','muted'))
    supplies.extend(counter(key, 'neutral') for key in ('coins_spent','bows_bought','hammers_bought','pikes_bought','shields_bought'))

    breaches = row.get('breaches')
    defence = [ReportRow(t('破墙次数'), figure(len(breaches) if isinstance(breaches,(tuple,list)) else None),
                         'loss' if breaches else 'muted', True)]
    if isinstance(breaches,(tuple,list)):
        for side in dict.fromkeys(str(side) for side in breaches):
            defence.append(ReportRow(t(side)+' · '+t('破墙次数'),figure(breaches.count(side)),'loss'))
    walls = row.get('walls')
    if isinstance(walls,dict) and walls:
        for name, value in sorted(((key,value) for key,value in walls.items() if _number(value)), key=lambda item: (item[1], item[0])):
            title=str(name)
            if language=='en': title=title.replace('左侧','Left').replace('右侧','Right')
            defence.append(ReportRow(title+' · '+t('最低耐久'),figure(value)+('%' if _number(value) else ''),
                'loss' if _number(value) and value<35 else 'spent' if _number(value) and value<70 else 'neutral'))
    else:
        defence.append(ReportRow(t('最低耐久'),'—','muted'))
    return tuple(dict(key=key,title=t(title),rows=tuple(values)) for key,title,values in (
        ('outcome','战果',outcome),('people','人员',people),('supplies','装备补给',supplies),('defence','防线',defence)))
