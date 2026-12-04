"""Optional, bounded map-only positions. Never depends on NPC health-bar visibility."""
import math
import time
from basic_actions import collection
from map_site_catalog import native_site


class MapUnitSnapshot:
    def __init__(self):
        self.scope = None
        self.options = None
        self.due = 0.
        self.latest = ()
        self.types = {}
        self.positions_due = 0.
        self.position_stamp = 0.
        self.roster = ()

    def clear(self):
        self.scope = self.options = None
        self.latest = ()
        self.due = 0.
        self.positions_due = 0.
        self.position_stamp = 0.
        self.roster = ()
        self.types.clear()

    def read(self, game, runtime, kingdom, bounds, scene, scope, workers=False, farmers=False, now=None):
        if not (workers or farmers):
            self.clear()
            return ()
        if not bounds or scene is None:
            self.clear()
            return ()
        options = bool(workers), bool(farmers)
        now = time.monotonic() if now is None else now
        if scope != self.scope:
            self.clear()
            self.scope = scope
        if options!=self.options or now>=self.due:
            self.options,self.due=options,now+.25
            self.roster=self.read_roster(game,runtime,kingdom,scene,options)
        elif now<self.positions_due:
            return self.latest
        started=time.perf_counter()
        rows=[]
        for obj,native,role in self.roster:
            if game.read_ptr(obj+0x10)!=native:
                continue
            x=game.get_transform_x(obj)
            if x is not None and math.isfinite(x) and bounds[0]<=x<=bounds[1]:
                rows.append((x,role,obj))
        self.positions_due=now+max(.075,min(.25,(time.perf_counter()-started)*12))
        self.position_stamp=time.perf_counter()
        self.latest=tuple(sorted(rows))
        return self.latest

    def read_roster(self,game,runtime,kingdom,scene,options):
        fields = runtime.fields(kingdom)
        rows = []
        seen = set()
        workers,farmers=options
        for enabled, field, role, base in ((workers, '_workers', 'worker', 'Worker'),
                                           (farmers, '_farmers', 'farmer', 'Farmer')):
            if not enabled or field not in fields:
                continue
            for obj in collection(game, runtime, game.read_ptr(kingdom + fields[field]), 1024):
                if obj in seen:
                    continue
                seen.add(obj)
                klass = game.read_ptr(obj)
                key = klass, base
                valid = self.types.get(key)
                if valid is None:
                    probe = klass
                    valid = False
                    for _ in range(8):
                        if not probe:
                            break
                        if runtime.text(game.read_ptr(probe + 0x10)) == base:
                            valid = True
                            break
                        probe = game.read_ptr(probe + 0x58)
                    if len(self.types) < 128:
                        self.types[key] = valid
                if not valid:
                    continue
                identity = native_site(game, obj)
                if not identity or identity[1] != scene:
                    continue
                native=game.read_ptr(obj+0x10)
                if native:rows.append((obj,native,role))
        return tuple(rows)


def _sprite(canvas, role):
    import tkinter as tk
    cache = getattr(canvas, '_map_unit_sprites', None)
    if cache is None:
        cache = canvas._map_unit_sprites = {}
    if role in cache:
        return cache[role]
    patterns = {
        'worker': ('................', '................', '...11111111.....', '...12222221.....',
                   '...11111111.....', '.......11.......', '.......11.......', '.......11.......',
                   '.......11.......', '.......11.......', '......1111......', '......1221......',
                   '......1111......', '................', '................', '................'),
        'farmer': ('.......11.......', '......1221......', '...11..11..11...', '...121.11.121...',
                   '....12111121....', '.....111111.....', '...11..11..11...', '...121.11.121...',
                   '....12111121....', '.....111111.....', '.......11.......', '.......11.......',
                   '.......11.......', '.......11.......', '................', '................')}
    dark, light = ('#BB873F', '#FFE2A1') if role == 'worker' else ('#559A65', '#C8E8A3')
    image = tk.PhotoImage(master=canvas, width=16, height=16)
    for y, row in enumerate(patterns[role]):
        for x, value in enumerate(row):
            if value != '.':
                image.put(dark if value == '1' else light, (x, y))
    cache[role] = image
    return image


def draw_map_units(canvas, rows, screen, view_lo, view_hi, left, axis):
    """Small hammer/wheat sprites on the map axis; no portraits or threat diamonds."""
    if not rows:
        return
    groups = {}
    for x, role, uid in rows:
        if role not in ('worker', 'farmer') or not math.isfinite(x) or not view_lo <= x <= view_hi:
            continue
        px = screen(x)
        group = groups.setdefault(int((px-left)//28), [])
        group.append((px, role, uid))
    for group in groups.values():
        px = round(sum(row[0] for row in group)/len(group))
        roles = sorted({row[1] for row in group})
        for index, role in enumerate(roles):
            center = px + (index-.5)*16 if len(roles) == 2 else px
            canvas.create_line(px, axis+1, center, axis+7, fill='#728C85', tags='map_units')
            canvas.create_image(center, axis+12, image=_sprite(canvas, role), tags=('map_units', 'map_unit_'+role))
