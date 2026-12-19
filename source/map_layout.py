"""Bounded interval packing for landmarks and live actor labels."""
import math
from ui_language import tr,current_language

PRIORITY = {'王城':0,'传送门':1,'隐士屋':2,'神像':3,'沙漏':4,'宝石箱':5,'前沿':6}
ZOOM_LEVELS = (1.0, 1.25, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0)


def retain_camp_names(name,entries,suffix):
    camps=[kind for kind in ('流民营','居民屋')
           if kind not in name and any(p[0].split(' ·')[0]==kind for p in entries)]
    return ' / '.join((name,*camps))+suffix


def normalized_zoom(value):
    try:
        value = float(value)
    except (ValueError, TypeError):
        return 1.0
    return min(ZOOM_LEVELS,key=lambda level:abs(level-value)) if math.isfinite(value) else 1.0


def stepped_zoom(value, direction):
    index = ZOOM_LEVELS.index(normalized_zoom(value))
    return ZOOM_LEVELS[max(0,min(len(ZOOM_LEVELS)-1,index+direction))]


def map_view(bounds, player, zoom, pixel_width):
    """Follow the monarch at >1x, clamped to the actual island, on pixel steps."""
    lo,hi = bounds
    zoom = normalized_zoom(zoom)
    if zoom == 1:
        return lo,hi
    span = (hi-lo)/zoom
    center = player if isinstance(player,(int,float)) and math.isfinite(player) else (lo+hi)/2
    start = min(hi-span,max(lo,center-span/2))
    step = (hi-lo)/max(1,pixel_width*zoom)
    start = min(hi-span,max(lo,lo+round((start-lo)/step)*step))
    return start,start+span


def content_view_bounds(bounds, data):
    """Fit the 1x panorama to the currently mapped island content.

    The level bounds also include empty, not-yet-revealed coastline.  Mapping
    that rectangle literally made the known map look compressed into the left
    side after a window resize.  Keep the world positions intact; only trim
    the unused ends (plus a small margin) when enough mapped content exists.
    """
    if not data:
        return bounds
    lo, hi = bounds
    if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
        return bounds
    xs = []

    def add(value):
        if isinstance(value, (int, float)) and math.isfinite(value) and lo <= value <= hi:
            xs.append(float(value))

    rows = data.get('markers', ()) or ()
    for row in rows:
        try:
            add(row[1])
        except (IndexError, TypeError):
            pass
    for row in data.get('structures', ()) or ():
        try:
            add(row[0])
        except (IndexError, TypeError):
            pass
    for row in data.get('_targets', ()) or ():
        try:
            add(row[2])
        except (IndexError, TypeError):
            pass
    for row in data.get('camp_counts', ()) or ():
        try:
            add(row[0])
        except (IndexError, TypeError):
            pass
    for row in data.get('forests', ()) or ():
        try:
            add(row[0])
            add(row[1])
        except (IndexError, TypeError):
            pass
    # R176: player/camera/companions/units/hermits are moving actors, not map
    # geography.  Including them re-fit (and therefore shifted) the whole
    # overview as they walked.  Only fixed sites, structures, camps, targets
    # and mapped forests may establish the island extent.
    if not xs:
        return bounds
    low, high = min(xs), max(xs)
    span, raw_span = high - low, hi - lo
    # A lone marker or a tiny fragment should not turn the overview into a
    # close-up.  Fall back to the real level bounds until enough is mapped.
    if span < raw_span * 0.25:
        return bounds
    margin = max(0.25, span * 0.01)
    return max(lo, low - margin), min(hi, high + margin)


def wrap_label(label, width, measure, *, max_lines=None):
    """Wrap complete names using the actual selected font, never ellipses."""
    label=tr(label)
    lines=[]
    remaining=label
    while remaining:
        if max_lines is not None and len(lines)==max_lines:
            return None
        whole_width = measure(remaining)
        if whole_width<=width:
            lines.append(remaining.rstrip());break
        if (max_lines is not None and len(lines) + 1 == max_lines
                and len(remaining) > 1 and not remaining[-1].isspace()):
            # Any shorter prefix would leave a nonblank character for a line
            # the card cannot display. The caller can try its next font size.
            return None
        lo,hi=1,len(remaining)
        while lo<hi:
            mid=(lo+hi+1)//2
            if measure(remaining[:mid])<=width:lo=mid
            else:hi=mid-1
        boundary=remaining.rfind(' ',0,lo+1)
        if boundary>0 and measure(remaining[:boundary])>=width*.5:lo=boundary
        lines.append(remaining[:lo].rstrip())
        remaining=remaining[lo:].lstrip()
    if not lines:lines.append('')
    return '\n'.join(lines)


def single_row_landmarks(markers, project, left, right, measure, icon_width=0,
                         measure_size=None, line_height=None, max_text_height=None,
                         min_icon_width=32):
    """One geographic row, bounded whole portraits and centered complete labels.

    The minimum picture, every child of a composite picture, and the actual
    selected text font all participate in collision detection. Shrink before
    merging; no neighbor's empty space may move a label off its own picture.
    """
    points=sorted(((name,project(x),color) for name,x,color in markers
        if isinstance(x,(int,float)) and math.isfinite(x)),key=lambda p:p[1])
    groups=[[p] for p in points]
    def center(group):return (group[0][1]+group[-1][1])/2
    minimum=max(32,min_icon_width) if icon_width else 32
    preferred=max(minimum,icon_width or minimum)
    measure_size=measure_size or (lambda text,size:measure(text)*size/14)
    line_height=line_height or (lambda size:size+2)
    def visual_center(group):return min(right-minimum/2,max(left+minimum/2,center(group)))

    def fit_text(text, available):
        best = None
        line_limit = 3
        for size in (14,13,12):
            height = line_height(size)
            limit = line_limit if max_text_height is None else min(line_limit, int(max_text_height // height))
            if limit < 1:
                continue
            display = wrap_label(text, available, lambda label: measure_size(label,size), max_lines=limit)
            if display is None:
                continue
            lines = display.count('\n') + 1
            if lines > limit:
                continue
            best = size, display, lines * height
            # A smaller size only wins if it takes fewer lines.
            line_limit = lines - 1
            if not line_limit:
                break
        return best

    def make_cards():
        cards=[]
        for i,entries in enumerate(groups):
            target=center(entries);px=visual_center(entries)
            previous=visual_center(groups[i-1]) if i else None
            following=visual_center(groups[i+1]) if i+1<len(groups) else None
            # Symmetric ownership around the actual portrait. Midpoint cells
            # with asymmetric spacing used to move names to unrelated icons.
            width=max(minimum,min(2*(px-left),2*(right-px),
                px-previous-4 if previous is not None else float('inf'),
                following-px-4 if following is not None else float('inf')))
            representative=min(entries,key=lambda p:(PRIORITY.get(p[0].split(' ·')[0],8),p[1]))
            name,_,color=representative
            kinds=list(dict.fromkeys(p[0] for p in entries))
            label=(name+('×'+str(len(entries)) if len(entries)>1 else '')) if len(kinds)==1 else ' / '.join(kinds)
            available=max(1,width-6)
            text = fit_text(label, available)
            collapsed = text is None and len(entries)>1
            caption = label
            if collapsed:
                caption = retain_camp_names(name,entries,f' 等{len(entries)}处')
                text = fit_text(caption, available)
            fits = text is not None
            if fits:
                text_size,display,text_height = text
            else:
                text_size = 12
                display, text_height = '', 0
                # A rejected card is only used to select the next merge.
                # Keep the full fallback label if this is the final group.
                if len(groups) == 1:
                    display = wrap_label(caption, available, lambda s: measure_size(s,text_size))
                    text_height = (display.count('\n') + 1) * line_height(text_size)
            size=max(minimum,min(preferred,width-2))
            # A collection of readable child pictures occupies its entire
            # strip, not just the width of one child. Otherwise use the real
            # representative; the member dots and click targets remain intact.
            child_size=min(48,preferred,int((width-4*(len(kinds)-1))/max(1,len(kinds))))
            composite=icon_width>0 and len(kinds)>1 and child_size>=minimum
            displayed=kinds if composite else [name]
            span=child_size*len(kinds)+4*(len(kinds)-1) if composite else size
            cards.append(dict(entries=entries,icon=name,icons=kinds,label=label,color=color,
                representative=representative,full_label=label,display_label=display,
                caption=caption,collapsed=collapsed,
                text_size=text_size,text_height=text_height,text_fits=fits,
                width=width,target=target,center=px,left=px-width/2,right=px+width/2,
                label_center=px,lane=0,icon_limit=size,display_icons=displayed,
                child_size=child_size if composite else 0,icon_span=span))
        return cards
    # Merge only neighboring geographic groups when their minimum readable
    # pictures or fully measured 12px labels cannot fit. No global row packing.
    while len(groups)>1:
        collisions=[i for i in range(len(groups)-1)
            if visual_center(groups[i+1])-visual_center(groups[i])<minimum+2]
        if collisions:
            pairs=collisions
        else:
            cards=make_cards()
            crowded=[i for i,c in enumerate(cards) if not c['text_fits']]
            if not crowded:
                return cards
            pairs=sorted({j for i in crowded for j in (i-1,i) if 0<=j<len(groups)-1})
        # Independent neighboring collisions resolve together. Re-measuring
        # every unchanged name after each single merge caused quadratic work.
        selected=[];used=set()
        for i in sorted(pairs,key=lambda j:(center(groups[j+1])-center(groups[j]),j)):
            if i not in used and i+1 not in used:
                selected.append(i);used.update((i,i+1))
        for i in sorted(selected,reverse=True):groups[i].extend(groups.pop(i+1))
    return make_cards()


def anchored_landmarks(markers,project,left,right,measure,icon_width=32):
    """Never merge different places or move an icon away from its true X.

    Three independent vertical lanes; excess density keeps its exact dot.
    """
    lanes=[[] for _ in range(3)];cards=[]
    def importance(point):
        name=point[0].split(' ·')[0]
        return (2 if name.endswith(('地基','建设点')) else (0 if name in ('王城','流民营','隐士屋','传送门') else 1),point[1])
    for name,x,color in sorted(markers,key=importance):
        if not isinstance(x,(int,float)) or not math.isfinite(x):continue
        px=project(x);label=name
        limit=min(112,right-left)
        width=max(icon_width+8,min(limit,measure(label)+8))
        a,b=px-width/2,px+width/2
        lane=next((i for i,spans in enumerate(lanes) if all(b+5<=lo or a>=hi+5 for lo,hi in spans)),None)
        if lane is not None:lanes[lane].append((a,b))
        cards.append(dict(entries=[(name,px,color)],representative=(name,px,color),icon=name,icons=[name],
            label=label,color=color,width=width,target=px,center=px,left=a,right=b,lane=lane,anchored=True))
    return sorted(cards,key=lambda card:card['target'])


def overview_landmarks(markers,project,left,right,measure,icon_width=0):
    """At 1x only, local groups stay at the midpoint of their actual endpoints.

    Bounded geographic cells prevent a chain of nearby buildings collapsing the
    entire island into a single center card. One representative has one target.
    """
    cell=max(84,icon_width+16)
    groups={}
    for name,x,color in markers:
        if not isinstance(x,(int,float)) or not math.isfinite(x):continue
        px=project(x)
        groups.setdefault(int((px-left)//cell),[]).append((name,px,color))
    groups=list(groups.values())
    index=0
    while index<len(groups)-1:
        a,b=groups[index],groups[index+1]
        amid=(min(p[1] for p in a)+max(p[1] for p in a))/2
        bmid=(min(p[1] for p in b)+max(p[1] for p in b))/2
        combined=a+b
        if bmid-amid<cell and max(p[1] for p in combined)-min(p[1] for p in combined)<=cell*2:
            groups[index]=combined;groups.pop(index+1);index=max(0,index-1)
        else:index+=1
    cards=[]
    for entries in groups:
        entries.sort(key=lambda p:p[1])
        representative=min(entries,key=lambda r:(PRIORITY.get(r[0].split(' ·')[0],8),r[1]))
        name,_,color=representative
        center=(entries[0][1]+entries[-1][1])/2
        label=retain_camp_names(name,entries,f' 等{len(entries)}处' if len(entries)>1 else '')
        width=min(cell-6,max(icon_width+12,measure(label)+14))
        short=name
        suffix=f' 等{len(entries)}处' if len(entries)>1 else ''
        while current_language()!='en' and not any(p[0].split(' ·')[0] in ('流民营','居民屋') for p in entries) and len(short)>2 and measure(label)>width*1.6:
            short=short[:-1];label=short+'…'+suffix
        cards.append(dict(entries=entries,representative=representative,icon=name,icons=[name],
            label=label,color=color,width=width,target=center,center=center,left=center-width/2,right=center+width/2,lane=0,overview=True))
    return cards


def arrange_landmarks(markers, project, left, right, measure, rows=3, icons=True, cluster=True):
    """Exclusive card intervals; preserve every true position when grouping."""
    clusters = {}
    for name,x,color in markers:
        if not isinstance(x,(float,int)) or not math.isfinite(x):
            continue
        px = project(x)
        key=round(px/12) if cluster else len(clusters)
        clusters.setdefault(key,[]).append((name,px,color))
    cards, occupied = [], [[] for _ in range(rows)]
    for entries in sorted(clusters.values(),key=lambda e:(min(PRIORITY.get(r[0],8) for r in e),e[0][1])):
        entry = min(entries,key=lambda r:PRIORITY.get(r[0],8))
        target = sum(row[1] for row in entries)/len(entries)
        same=all(row[0]==entry[0] for row in entries)
        suffix=f'×{len(entries)}' if same and len(entries)>1 else (f'等{len(entries)}处' if len(entries)>1 else '')
        card_width = min(right-left,max(94 if icons else 76,measure(entry[0]+suffix)+10))
        slot = None
        for delta in (0,-18,18,-36,36,-54,54,-72,72,-94,94,-118,118):
            center = min(right-card_width/2,max(left+card_width/2,target+delta))
            for lane, spans in enumerate(occupied):
                a,b = center-card_width/2,center+card_width/2
                if all(b+4 <= other[0] or a >= other[1]+4 for other in spans):
                    slot = lane,center,a,b
                    break
            if slot:
                break
        if slot is None:
            if cards:
                min(cards,key=lambda c:abs(c['center']-target))['entries'].extend(entries)
            continue
        lane,center,a,b = slot
        occupied[lane].append((a,b))
        cards.append({'lane':lane,'center':center,'left':a,'right':b,'entries':list(entries)})
    for card in cards:
        entries = card['entries']
        name,px,color = min(entries,key=lambda r:PRIORITY.get(r[0],8))
        icon=name;count=len(entries)
        same=all(row[0]==name for row in entries)
        suffix = f'×{count}' if same and count>1 else (f'等{count}处' if count>1 else '')
        text=retain_camp_names(name,entries,suffix)
        while current_language()!='en' and not any(p[0].split(' ·')[0] in ('流民营','居民屋') for p in entries) and name and measure(text)>card['right']-card['left']-4:
            name=name[:-1];text=name+'…'+suffix
        card.update(label=text,icon=icon,color=color)
    return cards

def classic_combination_landmarks(markers,project,left,right,measure,icon_width=0):
    """Preserved R21 single-row grouping, independent of current readability rules."""
    points=sorted(((name,project(x),color) for name,x,color in markers if isinstance(x,(int,float)) and math.isfinite(x)),key=lambda p:p[1])
    groups=[]
    for point in points:
        if groups and point[1]-groups[-1][-1][1]<=8:groups[-1].append(point)
        else:groups.append([point])
    def make_card(entries):
        name,_,color=min(entries,key=lambda r:PRIORITY.get(r[0].split(' ·')[0],8))
        icon_name=name;count=len(entries);same=all(row[0]==name for row in entries)
        kinds=list(dict.fromkeys(row[0] for row in entries))
        suffix='×'+str(count) if same and count>1 else ''
        label=name+suffix if same else ' / '.join(kinds)
        width=min(right-left,max(icon_width+12,measure(label)+14))
        while current_language()!='en' and same and name and measure(label)>width-6:name=name[:-1];label=name+'…'+suffix
        return dict(entries=entries,icon=icon_name,icons=kinds,label=label,color=color,width=width,target=sum(r[1] for r in entries)/count,lane=0)
    while groups:
        cards=[make_card(group) for group in groups];edge=left
        for card in cards:
            card['center']=max(card['target'],edge+card['width']/2);edge=card['center']+card['width']/2+6
        edge=right
        for card in reversed(cards):
            card['center']=min(card['center'],edge-card['width']/2);edge=card['center']-card['width']/2-6
        total=sum(c['width'] for c in cards)+max(0,len(cards)-1)*6
        displaced=[i for i,c in enumerate(cards) if abs(c['center']-c['target'])>36]
        if len(cards)==1 or (total<=right-left and not displaced):
            for c in cards:
                c['center']=max(left+c['width']/2,min(right-c['width']/2,c['center']))
                c['left'],c['right']=c['center']-c['width']/2,c['center']+c['width']/2
            return cards
        pairs=range(len(cards)-1)
        if total<=right-left:pairs=[i for i in pairs if i in displaced or i+1 in displaced]
        i=min(pairs,key=lambda j:cards[j+1]['target']-cards[j]['target']-(cards[j]['width']+cards[j+1]['width'])/2)
        groups[i].extend(groups.pop(i+1))
    return []
