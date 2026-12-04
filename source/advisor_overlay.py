"""Bounded edge warnings. Animation never requests a world/map redraw."""
import math
import time
import tkinter as tk
from tkinter import font as tkfont

from ui_language import current_language, tr


def _overlap(a, b):
    return max(0., min(a[2], b[2])-max(a[0], b[0])) * max(0., min(a[3], b[3])-max(a[1], b[1]))


def card_y(x, width, height, viewport_height, preferred, blocked=()):
    """Move only an edge card around existing notices, never move the map.

    The set is bounded by the existing screen notices (normally at most three).
    Full free positions win; an unusually cramped viewport retains the card at
    the least obstructed position instead of silently discarding its warning.
    """
    top=min(32.,max(8.,viewport_height-height-12.))
    bottom=max(top,viewport_height-height-12.)
    preferred=max(top,min(bottom,preferred))
    nearby=[box for box in blocked if box[0]<x+width and box[2]>x]
    if not nearby:return preferred
    candidates={preferred,top,bottom}
    for box in nearby:
        candidates.add(max(top,min(bottom,box[1]-height-8.)))
        candidates.add(max(top,min(bottom,box[3]+8.)))
    def rank(y):
        box=(x,y,x+width,y+height)
        # Include eight pixels of breathing space when there is room.
        intersections=sum(_overlap(box,(r[0]-8,r[1]-8,r[2]+8,r[3]+8)) for r in nearby)
        return intersections,abs(y-preferred),y
    return min(candidates,key=rank)


class FrontlinePainter:
    TAG = 'advisor_frontline'
    SIDES = ('左侧', '右侧')

    def __init__(self, canvas):
        self.canvas = canvas
        self.items = {}
        self._styles = {}
        self.rows = {}
        self.entered = {}
        self.timer = None
        self.width = self.height = 0
        self.font = 'Microsoft YaHei UI'
        self._font_name = None
        self._fonts = {}
        self._text_sizes = {}
        self._signature = None
        self._top_item = None
        self.blocked = ()
        canvas._advisor_frontline_bounds = {}
        canvas.bind('<Destroy>', self._destroyed, add='+')

    def _destroyed(self, event):
        if event.widget is self.canvas:
            self._cancel_timer()

    def _cancel_timer(self):
        if self.timer is not None:
            try:
                self.canvas.after_cancel(self.timer)
            except tk.TclError:
                pass
            self.timer = None

    def update(self, rows, width, height, font, blocked=()):
        # Split-screen callers publish these global directions once in the
        # shared top viewport, never once per player.
        rows = {side: dict(rows[side]) for side in self.SIDES if side in rows}
        blocked=tuple(tuple(box) for box in blocked)
        signature = (rows, width, height, font, current_language(),blocked,getattr(self.canvas,'_hud_layout_revision',0))
        if signature == self._signature:
            if rows and not self._ensure_top():
                self.paint()
            return
        now = time.monotonic()
        for side in rows:
            old = self.rows.get(side)
            if old is None or (old.get('phase', 'urgent') == 'early' and
                               rows[side].get('phase', 'urgent') != 'early'):
                self.entered[side] = now
        for side in self.rows.keys() - rows.keys():
            self._hide(side)
        self.entered = {side: at for side, at in self.entered.items() if side in rows}
        self.rows = rows
        self.width, self.height, self.font = width, height, font
        self.blocked=blocked
        self._signature = signature
        if not rows:
            self.canvas._advisor_frontline_bounds = {}
            self._cancel_timer()
            return
        self.paint(now)

    def _hide(self, side):
        identities = [identity for identity in self.items if identity[0] == side]
        if not identities:
            return
        tk.Canvas.itemconfigure(self.canvas, self.TAG + '_' + side, state='hidden')
        for identity in identities:
            self._styles[identity][1]['state'] = 'hidden'

    def _ensure_top(self):
        """Read the stack; dirty no pixels if warnings are already above it."""
        if self._top_item is None:
            return False
        if not tk.Canvas.type(self.canvas, self._top_item):
            # The parent can clear the canvas while hiding/reopening HUD.
            self.items.clear()
            self._styles.clear()
            self._top_item = None
            return False
        if tk.Canvas.find_above(self.canvas, self._top_item):
            tk.Canvas.tag_raise(self.canvas, self.TAG)
        return True

    def item(self, side, key, kind, coords, **options):
        transform=getattr(self,'_layout_transforms',{}).get(side)
        if transform is not None:
            from hud_layout import map_options
            coords,options=map_options(kind,coords,options,transform,self.canvas)
        identity = side, key
        coords = tuple(coords)
        options = dict(options)
        options.setdefault('state', 'normal')
        item = self.items.get(identity)
        if item is None:
            item = tk.Canvas._create(self.canvas, kind, coords,
                dict(options, tags=(self.TAG, self.TAG + '_' + side)))
            self.items[identity] = self._top_item = item
        else:
            old_coords, old_options = self._styles[identity]
            if coords != old_coords:
                tk.Canvas.coords(self.canvas, item, *coords)
            changes = {key: value for key, value in options.items()
                       if value != old_options.get(key)}
            if changes:
                tk.Canvas.itemconfigure(self.canvas, item, **changes)
        self._styles[identity] = [coords, options]

    def _text_size(self, text, available, bold=False):
        if self._font_name != self.font:
            self._fonts.clear()
            self._text_sizes.clear()
            self._font_name = self.font
        cache_key = text, available, bold
        if cache_key in self._text_sizes:
            return self._text_sizes[cache_key]
        for size in (14, 13, 12) if bold else (12,):
            key = size, bold
            if key not in self._fonts:
                self._fonts[key] = tkfont.Font(root=self.canvas, family=self.font,
                    size=-size, weight='bold' if bold else 'normal')
            if self._fonts[key].measure(text) <= available:
                break
        if len(self._text_sizes) >= 32:
            self._text_sizes.clear()
        self._text_sizes[cache_key] = size
        return size

    def paint(self, now=None):
        now = time.monotonic() if now is None else now
        canvas = self.canvas
        try:
            if self.items:
                self._ensure_top()
            animate = False
            bounds = {}
            self._layout_transforms={}
            for side, row in self.rows.items():
                age = 1. if getattr(canvas,'_static_advisor_preview',False) else max(0, now - self.entered[side])
                progress = min(1, age / .24)
                animate |= age < .6
                # Keep both cards inside even a half-height split viewport.
                w = min(246, max(216, self.width * .22), max(160, self.width / 2 - 24))
                early = row.get('phase', 'urgent') == 'early'
                if early:
                    w = min(216, w)
                h = 52 if early else 84
                left = side == '左侧'
                x = 16 if left else self.width - w - 16
                x += (-1 if left else 1) * 12 * (1 - progress) ** 2
                y = min(max(112, min(220, self.height * .21)), max(8, self.height - h - 12))
                y = card_y(x,w,h,self.height,y,self.blocked)
                box=(x,y,x+w,y+h);layout=getattr(canvas,'_hud_layout',None)
                if layout:
                    key='front_left' if left else 'front_right'
                    self._layout_transforms[side]=layout.transform(key,box,self.width,self.height,getattr(canvas,'_hud_map_height',0))
                    bounds[side]=layout.bounds[key]
                else:bounds[side]=box
                accent = '#F3A57B' if row['low'] else '#E0C17D'
                if age < .6 and int(age / .12) % 2 == 0:
                    accent = '#FFE0AE'
                self.item(side, 'body', 'polygon',
                    (x, y, x+w-8, y, x+w, y+8, x+w, y+h, x+8, y+h, x, y+h-8),
                    fill='#201D20', outline='#715744', width=1)
                self.item(side, 'edge', 'rectangle',
                    (x if left else x+w-3, y+8, x+3 if left else x+w, y+h-8),
                    fill=accent, outline='')
                sx = x+23 if left else x+w-23
                self.item(side, 'shield', 'polygon',
                    (sx-9, y+10, sx+9, y+10, sx+8, y+22, sx, y+29, sx-8, y+22),
                    fill='#3C3029', outline=accent, width=2)
                # Vector directions remain inside their shield on every font,
                # DPI and locale; font chevrons had a platform-dependent baseline.
                arrow = (sx+3, y+15, sx-3, y+19, sx+3, y+23) if left else \
                        (sx-3, y+15, sx+3, y+19, sx-3, y+23)
                self.item(side, 'direction', 'polygon', arrow,
                    fill=accent, outline='')
                tx = x+42 if left else x+w-42
                title = tr(('左防线' if left else '右防线') + ' · ' +
                           ('发现敌群' if early else '耐久告急' if row['low'] else '敌群逼近'))
                size = self._text_size(title, w-58, True)
                self.item(side, 'title', 'text', (tx, y+18), text=title,
                    anchor='w' if left else 'e', fill=accent, font=(self.font, -size, 'bold'))
                ratio = 0 if early else max(0, min(1, row['hp'] / max(1, row['maximum'])))
                # Exact durability sits above its meter. Enemy data has its own
                # line, so long numbers cannot collide in the former shared row.
                value = '' if early else f"{int(row['hp'])}/{int(row['maximum'])}"
                self.item(side, 'hp', 'text', (x+16 if left else x+w-16, y+38),
                    text=value, anchor='w' if left else 'e',
                    fill='#EBD7BC', font=(self.font, -12),
                    state='hidden' if early else 'normal')
                self.item(side, 'track', 'rectangle', (x+16, y+48, x+w-16, y+53),
                    fill='#443731', outline='', state='hidden' if early else 'normal')
                end = x+16+(w-32)*ratio if left else x+w-16
                start = x+16 if left else end-(w-32)*ratio
                self.item(side, 'fill', 'rectangle', (start, y+48, end, y+53),
                    fill=accent, outline='', state='hidden' if early else 'normal')
                distance = row.get('distance')
                known_distance = isinstance(distance, (int, float)) and math.isfinite(distance)
                threat = (f"敌群 {row['enemies']} · {distance:.0f}m" if known_distance else
                          f"敌群 {row['enemies']}") if row['enemies'] else '未见近敌'
                self.item(side, 'threat', 'text', (x+16 if left else x+w-16, y+(38 if early else 69)),
                    text=tr(threat), anchor='w' if left else 'e',
                    fill='#C3B5A6', font=(self.font, -12))
            canvas._advisor_frontline_bounds = bounds
            self._ensure_top()
            if animate and self.timer is None and canvas.winfo_ismapped():
                self.timer = canvas.after(40, self.tick)
            elif not animate:
                self._cancel_timer()
        except tk.TclError:
            self._cancel_timer()

    def tick(self):
        self.timer = None
        if self.canvas.winfo_exists() and self.canvas.winfo_ismapped() and self.rows:
            self.paint()


def draw_frontline(canvas, rows, width, height, font, blocked=()):
    painter = getattr(canvas, '_advisor_frontline_painter', None)
    if painter is None:
        if not rows:
            return
        painter = canvas._advisor_frontline_painter = FrontlinePainter(canvas)
    painter.update(rows, width, height, font,blocked)
