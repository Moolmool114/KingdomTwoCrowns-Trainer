"""Farm/stable footer facts, assembled without game reads or canvas timers.

The minimap keeps its existing height. Callers place these compact tokens next
to farmer management in the existing footer; this module never opens a panel.
"""
from ui_language import current_language

STATIC='#A7ACAA'
VALUE='#ADD6AF'
UNKNOWN='#A7ACAA'


def _count(value):
    return value if isinstance(value,int) and not isinstance(value,bool) and 0<=value<=512 else None


def summary_tokens(rows):
    """Aggregate actual farms/stables; an unreadable member stays unknown.

    Farm capacity is explicitly the base capacity, not an inferred active
    limit. Missing sites produce no token. A real empty collection displays 0.
    Each token retains static/dynamic parts for consistent visual encoding.
    """
    groups={False:[],True:[]};seen=set()
    for row in rows:
        stable=row.get('stable')
        if not isinstance(stable,bool):continue
        uid=(row.get('uid'),row.get('native'))
        if uid[0] is not None:
            if uid in seen:continue
            seen.add(uid)
        groups[stable].append(row)
    result=[];zh=current_language()=='zh'
    for stable,members in groups.items():
        if not members:continue
        counts=tuple(_count(row.get('count')) for row in members)
        capacities=tuple(_count(row.get('capacity')) for row in members)
        count=sum(counts) if None not in counts else None
        capacity=sum(capacities) if None not in capacities else None
        label=('马厩' if stable else '农田') if zh else ('Stable' if stable else 'Plots')
        suffix='' if stable else ('基础' if zh else 'base')
        value=f'{count if count is not None else "?"}/{capacity if capacity is not None else "?"}'
        result.append(dict(kind='stable' if stable else 'farm',icon='stable' if stable else 'farm',
            label=label,value=value,suffix=suffix,caption=' '.join(p for p in (label,value,suffix) if p),
            count=count,capacity=capacity,capacity_kind='current' if stable else 'base',sites=len(members),
            label_color=STATIC,value_color=VALUE if count is not None else UNKNOWN,
            capacity_color=STATIC,known=count is not None and capacity is not None))
    return tuple(result)
