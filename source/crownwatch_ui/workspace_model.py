"""Bounded, data-only desktop layouts. No function states or executable values."""
from copy import deepcopy

SCHEMA = 1
MAX_HISTORY = 24
GAP = 10
WIDE = frozenset(('hud', 'navigation', 'timecam', 'visuals', 'arena', 'buildings', 'teleport', 'unlocks', 'director', 'decay', 'olympus'))


def ordered(values, known):
    """Keep every known item exactly once, including newly added controls."""
    known = tuple(known)
    allowed = set(known)
    result = []
    if isinstance(values, list):
        for value in values[:len(known)*2+8]:
            if isinstance(value, str) and value in allowed and value not in result:
                result.append(value)
    return result + [key for key in known if key not in result]


def clean(value, pages, groups=()):
    value = value if isinstance(value, dict) and value.get('schema') == SCHEMA else {}
    raw_pages = value.get('pages')
    raw_pages = raw_pages if isinstance(raw_pages, dict) else {}
    result = {'schema': SCHEMA, 'pages': {}, 'groups': {}}
    for page, keys in pages.items():
        raw = raw_pages.get(page)
        if page == 'overlays' and raw is None:
            raw = raw_pages.get('general')
        raw = raw if isinstance(raw, dict) else {}
        blocks = raw.get('blocks')
        blocks = blocks[:len(keys)*2+8] if isinstance(blocks, list) else []
        lookup = {}
        for block in blocks:
            if isinstance(block, dict) and isinstance(block.get('id'), str) and block['id'] in keys and block['id'] not in lookup:
                lookup[block['id']] = block
        rows = []
        for key in ordered(list(lookup), keys):
            block = lookup.get(key, {})
            lane, span = block.get('lane', 0), block.get('span', 2 if key in WIDE else 1)
            rows.append({'id': key, 'lane': lane if type(lane) is int and lane in (0, 1) else 0,
                         'span': span if type(span) is int and span in (1, 2) else (2 if key in WIDE else 1)})
        result['pages'][page] = {'columns': 2 if type(raw.get('columns')) is int and raw['columns'] == 2 else 1,
                                 'blocks': rows}
    raw_groups = value.get('groups')
    raw_groups = raw_groups if isinstance(raw_groups, dict) else {}
    for group, keys in dict(groups).items():
        prior='general/'+group.removeprefix('overlays/') if group.startswith('overlays/') else group
        result['groups'][group] = ordered(raw_groups.get(group,raw_groups.get(prior)), keys)
    return result


def block_order(profile, page):
    return tuple(block['id'] for block in profile['pages'][page]['blocks'])


def move_block(profile, page, key, before=None, lane=None):
    rows = profile['pages'][page]['blocks']
    row = next(item for item in rows if item['id'] == key)
    if lane in (0, 1):
        row['lane'] = lane
    if before == key:
        return
    rows.remove(row)
    index = next((i for i, item in enumerate(rows) if item['id'] == before), len(rows))
    rows.insert(index, row)


def move_item(profile, group, key, before=None):
    rows = profile['groups'][group]
    if before == key:
        return
    rows.remove(key)
    index = rows.index(before) if before in rows else len(rows)
    rows.insert(index, key)


def plan(rows, width, columns, heights, *, minimums=None, gap=GAP):
    """Pack into left/right lanes, full-width blocks synchronize both lanes."""
    width = max(1, int(width))
    columns = 2 if columns == 2 and width >= 900 else 1
    half = (width-gap)//2
    ends = [0, 0]
    result = {}
    minimums = minimums or {}
    for block in rows:
        key = block['id']
        if key not in heights:
            continue
        height = max(1, int(heights[key]))
        full = columns == 1 or block['span'] == 2 or half < minimums.get(key, 420)
        lane = 0 if full else block['lane']
        top = max(ends) if full else ends[lane]
        x = 0 if full or lane == 0 else width-half
        w = width if full else half
        result[key] = (x, top, w, height)
        ends[lane] = top+height+6
        if full:
            ends[1] = ends[0]
    return result, max(1, *ends), columns


class History:
    def __init__(self, value):
        self.value = deepcopy(value)
        self.undo = []
        self.redo = []

    def push(self, value):
        if value == self.value:
            return False
        self.undo.append(self.value)
        self.undo = self.undo[-MAX_HISTORY:]
        self.redo.clear()
        self.value = deepcopy(value)
        return True

    def back(self):
        if self.undo:
            self.redo.append(self.value)
            self.value = self.undo.pop()
            return True
        return False

    def forward(self):
        if self.redo:
            self.undo.append(self.value)
            self.value = self.redo.pop()
            return True
        return False
