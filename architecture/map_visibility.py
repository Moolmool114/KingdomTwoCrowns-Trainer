"""Presentation filters over existing map snapshots; never reads game memory."""
from map_site_catalog import canonical_icon

FOUNDATIONS={'城墙地基','箭塔地基','农舍建设点'}

class MapVisibility:
    def __init__(self):self.sources=();self.flags=None;self.fields={}

    def select(self,data,zero_level=True,trees=True):
        if not data or zero_level and trees:return data
        sources=tuple(data.get(key,()) for key in ('markers','facility_levels','_targets','forests','_terrain_forests'))
        flags=(bool(zero_level),bool(trees))
        if flags!=self.flags or len(sources)!=len(self.sources) or any(a is not b for a,b in zip(sources,self.sources)):
            hidden=set()
            if not zero_level:
                hidden={(name,x) for name,x,level in data.get('facility_levels',())
                        if level==0 and (name in FOUNDATIONS or canonical_icon(name) in ('城墙','箭塔','农庄'))}
                hidden.update((name,x) for name,x,*_ in data.get('markers',()) if name in FOUNDATIONS)
            self.fields={
                'markers':tuple(row for row in data.get('markers',()) if (row[0],row[1]) not in hidden),
                'facility_levels':tuple(row for row in data.get('facility_levels',()) if (row[0],row[1]) not in hidden),
                '_targets':tuple(row for row in data.get('_targets',()) if (row[1],row[2]) not in hidden)}
            if not trees:self.fields.update(forests=(),_terrain_forests=())
            self.sources=sources;self.flags=flags
        return dict(data,**self.fields)

def visible_popup(popup,data):
    if not popup:return popup
    allowed={(row[0],row[2],row[3]) for row in (data or {}).get('_targets',())}
    targets=tuple(row for row in popup.get('targets',()) if (row[0],row[2],row[3]) in allowed)
    return dict(popup,targets=targets) if targets else None
