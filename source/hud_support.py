"""Retained HUD drawing and scan-local reads; no game state is modified here."""
import collections
from bisect import bisect_left
from contextlib import contextmanager
import functools
import marshal
import math
import struct
import threading
import time
import tkinter as tk
import weakref
from entity_health import bar_label
from hud_layout import pixel_font, map_options
from runtime_diagnostics import record_hud_scan
from ui_language import current_language


def snapshot_reads(method):
    @functools.wraps(method)
    def scan(self, *args, **kwargs):
        prepare = getattr(self, '_prepare_hud_runtime', None)
        if prepare is not None:
            prepare()
        if hasattr(self.core, 'Core_BeginHUDScan'):
            started = time.perf_counter()
            self.core.Core_BeginHUDScan()
            try:
                return method(self, *args, **kwargs)
            finally:
                _diagnostic_scan_elapsed = (time.perf_counter()-started)*1000
                self._hud_scan_ms = _diagnostic_scan_elapsed
                self._hud_read_count = self.core.Core_GetHUDReadCount()
                self.core.Core_EndHUDScan()
                record_hud_scan(self,_diagnostic_scan_elapsed)
        if not hasattr(self, '_hud_local'):
            self._hud_local = threading.local()
        self._hud_local.blocks = {}
        try:
            return method(self, *args, **kwargs)
        finally:
            self._hud_local.blocks = None
    return scan


def cached_primitive(reader, address, fmt):
    blocks = getattr(getattr(reader, '_hud_local', None), 'blocks', None)
    if blocks is None:
        return None
    size = struct.calcsize(fmt)
    start = address & ~127
    if address + size > start + 128:
        return None
    if start not in blocks:
        blocks[start] = reader.read_mem(start, 128)
    data = blocks[start]
    return struct.unpack_from(fmt, data, address - start)[0] if data else None


class RoleTally:
    """The original statistics roster, spread over scans; no HUD entity culling."""
    def __init__(self):
        self.scope=None;self.due=0.;self.pending=collections.deque();self.counts=None;self.building={};self.observed=None
        self.complete=False;self._building_complete=False;self.countLimit=2048

    def read(self,reader,registry,now):
        scope=(reader.pid,getattr(reader,'_process_generation',0),getattr(reader,'_scene_generation',0),registry)
        if scope!=self.scope:
            self.__init__();self.scope=scope
        if not self.pending and now>=self.due:
            slots=reader.read_ptr(registry+0x18) if registry else 0
            end=reader.read_int(registry+0x24) if registry else 0
            self._building_complete=0<=end<=self.countLimit
            count=min(2048,max(0,end))
            raw=reader.read_mem(slots+0x20,count*16) if slots and count else b''
            if raw is None or len(raw)!=count*16:return self.counts
            self.pending=collections.deque(p for code,_,p in struct.iter_unpack('<iiQ',raw) if code>=0 and p)
            self.building={};self.due=now+1.
            if not self.pending:
                self.counts={};self.complete=self._building_complete;self.observed=now if self.complete else None
        started=time.perf_counter();n=0
        while self.pending and n<16 and (not n or time.perf_counter()-started<.0006):
            obj=self.pending.popleft();n+=1
            native=reader.read_ptr(obj+0x10);go=reader.read_ptr(native+0x20) if native else 0
            if go:
                role=reader.npc_role(obj,go);self.building[role]=self.building.get(role,0)+1
        if n and not self.pending:
            self.counts=dict(self.building);self.complete=self._building_complete;self.observed=now if self.complete else None
        return self.counts


HUD_RENDER_VARS = (
    'boss_hud_enabled', 'boss_bar_enabled', 'boss_radar_enabled',
    'payment_hint', 'hermit_hint', 'upgrade_hint', 'upgrade_cleared_only',
    'greed_bar_enabled', 'citizen_bar_enabled', 'structure_bar_enabled',
    'stats_hud_enabled', 'stamina_bar_enabled', 'minimap_enabled', 'clock_enabled',
    'hud_refresh_rate', 'hud_refresh_auto', 'hud_hide_on_menu',
)


def bind_render_variables(owner):
    """Read Tk preferences only on change, including variable writes from memory."""
    values = owner._hud_render_values = {}
    for name in HUD_RENDER_VARS:
        variable = getattr(owner, name, None)
        if isinstance(variable, tk.Variable):
            values[name] = variable.get()
            def update(*_, key=name, ref=weakref.ref(variable)):
                current = ref()
                if current is not None:
                    values[key] = current.get()
            variable.trace_add('write', update)


def render_variable(owner, name):
    cached = getattr(owner, '_hud_render_values', None)
    if cached is not None and name in cached:
        return cached[name]
    variable = getattr(owner, name, None)
    return variable.get() if variable is not None else False


def merge_bar_group(items, distance, canvas, font, build, *, name, mode, citizen=False):
    """Keep the exact pixel-based grouping with one pass over each cluster."""
    start, hp, maximum, coins = 0, 0, 0, 0
    uses_known = True
    clusters = []
    measure = getattr(canvas, 'text_width', None)
    for index, item in enumerate(items):
        if index > start and item['sx'] - items[index-1]['sx'] > distance:
            label = bar_label(name(items[start]), index-start, hp, maximum, coins,
                              mode=mode, uses_known=uses_known)
            if measure:
                width = measure(label, font)
            else:
                probe = canvas.create_text(0, -500, text=label, font=font)
                bounds = canvas.bbox(probe)
                canvas.delete(probe)
                width = bounds[2]-bounds[0] if bounds else 126
            if item['sx'] - items[index-1]['sx'] > max(distance, width+24):
                clusters.append(build(items[start:index]))
                start, hp, maximum, coins = index, 0, 0, 0
                uses_known = True
        if mode == 'weapon_uses':
            hp += item['hp']
            maximum += item['max_hp']
            uses_known = uses_known and item.get('weapon_uses_known', False)
        elif mode == 'hp':
            hp += max(0, item.get('hp', 1))
            maximum += max(1, item.get('max_hp', 1))
        if citizen:
            coins += item.get('coins', 0)
    if items:
        clusters.append(build(items[start:]))
    return clusters


class RetainedHUDCanvas(tk.Canvas):
    """Reuse drawing items; preserve exact Canvas bounds for layout measurements."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pool = {}
        self._item_keys = {}
        self._cursor = collections.defaultdict(int)
        self._used = set()
        self._measurements = collections.OrderedDict()
        self._virtual = {}
        self._next_virtual = -1
        self._order = []
        self._last_order = []
        self._last_native_stack = ()
        self._world_group = False
        self._world_count = 0
        self._world_dx = 0
        self._world_dy = 0
        self._world_terrain = None
        self._world_boxes = {}
        self._native_world_anchors = {}
        self._native_world_actors = {}
        self._world_actor_tag = None
        self._world_box_tag = None
        self._world_origin = None
        self._world_alignment = None
        self._world_camera_limits = None
        self._building_camera_limits = None
        self._section = None
        self._section_cache = {}
        self._in_frame = False
        self._stack_pending = False
        self._mutations = []
        self._kind_defaults = {}

    def _flush_mutations(self):
        if not self._mutations:return
        root=self._root()
        name='::crownwatch_hud_apply'
        if not getattr(root,'_hud_batch_installed',False):
            self.tk.call('proc',name,'widget operations','foreach op $operations { $widget {*}$op }')
            root._hud_batch_installed=True
        pending=self._mutations
        # Structured Tcl lists, never interpolated script text. Keep queued work
        # until it succeeds so an interrupted frame can be retried/cleared.
        self.tk.call(name,self._w,tuple(pending))
        self._mutations=[]

    def _change_item(self,item,changes):
        if not changes:return
        if not self._in_frame:return super().itemconfigure(item,**changes)
        if 'text' in changes and hasattr(self,'_i18n_canvas'):
            self._i18n_canvas[item]=changes['text']
        self._mutations.append(('itemconfigure',item,*self._options(changes)))

    def begin_frame(self):
        self._flush_mutations()
        if getattr(self,'_card_composition',None):
            self._card_composition.begin()
        self._in_frame = True
        self._stack_pending = False
        # Adopt the already-presented scroll into the pool's coordinate cache.
        # Do not visibly move bars backwards before rebuilding their content.
        if self._world_dx or self._world_dy:
            for key in self._last_order:
                record=self._pool.get(key)
                if record is None or record[1] is None:
                    continue
                tags = record[2].get('tags',())
                if '__hud_world' in tags:
                    box = self._world_boxes.get(tags[-1])
                    dx = self._world_dx + box[2] if box else self._world_dx
                    record[1]=tuple(v+(dx if i%2==0 else self._world_dy) for i,v in enumerate(record[1]))
        self._world_dx = self._world_dy = 0
        self._world_boxes.clear()
        self._native_world_anchors.clear()
        self._native_world_actors.clear()
        self._world_actor_tag = None
        self._world_box_tag = None
        self._world_count = 0
        self._world_group = False
        self._world_origin = None
        self._world_terrain = None
        self._world_alignment = None
        self._world_camera_limits = None
        self._building_camera_limits = None
        self._cursor.clear()
        self._used.clear()
        self._virtual.clear()
        self._order = []
        self._section = None

    def end_frame(self):
        for key, record in self._pool.items():
            if key not in self._used and record[2].get('state') != 'hidden':
                self._change_item(record[0],dict(state='hidden'))
                record[2]['state'] = 'hidden'
                if '__hud_world' in record[2].get('tags',()):
                    # Tk still moves hidden tagged items. Force coordinates on
                    # reuse rather than translating all inactive cached items.
                    record[1] = None
        self._flush_mutations()
        if self._stack_pending or self._order != self._last_order:
            self._restack_changed_items()
            self._last_order = list(self._order)
        self._in_frame = self._stack_pending = False
        if getattr(self,'_card_composition',None):
            self._card_composition.end(self._world_boxes)
        if getattr(self,'_themed_card_images',None):
            from building_card_themes import end_images
            end_images(self)
        locator=getattr(self,'_map_focus_painter',None)
        if locator is not None:locator.raise_above_map()

    def _restack_changed_items(self):
        """Keep the exact paint order without dirtying every unchanged item.

        Canvas raise/lower also invalidates its item's pixels. Raising the whole
        map when one citizen enters the view causes a large GDI repaint even
        though all of that map's coordinates and artwork are unchanged. Read
        the current stack once, keep its longest ordered subsequence, and move
        only the remaining items. Tagged footer fragments remain one group.
        """
        stack=super().find_all()
        # Includes raw fragment/notice IDs and their order: external raises or
        # recreated footer nodes invalidate this fast path just like pool edits.
        if self._order==self._last_order and stack==self._last_native_stack:return
        owners={};split=set()
        for key in self._order:
            item=self._pool[key][0]
            members=(item,) if isinstance(item,int) else super().find_withtag(item)
            for member in members:owners[member]=key
        actual=[];seen=set();previous=None
        for item in stack:
            key=owners.get(item)
            if key is None:continue
            if key!=previous:
                if key in seen:split.add(key)
                else:actual.append(key);seen.add(key)
            previous=key
        if not split and actual==self._order:
            self._last_native_stack=stack
            return
        positions={key:n for n,key in enumerate(actual) if key not in split}
        tails=[];ends=[];links={}
        for key in self._order:
            if key not in positions:continue
            position=positions[key];at=bisect_left(tails,position)
            links[key]=ends[at-1] if at else None
            if at==len(tails):tails.append(position);ends.append(key)
            else:tails[at]=position;ends[at]=key
        stable=set();key=ends[-1] if ends else None
        while key is not None:
            stable.add(key);key=links[key]
        below=None
        for key in self._order:
            item=self._pool[key][0]
            if key not in stable:
                if below is None:super().tag_lower(item)
                else:super().tag_raise(item,below)
            below=item
        self._last_native_stack=super().find_all()

    def _retained(self, kind, args, options):
        transform=getattr(self,'_hud_card_transform',None)
        if transform is not None and transform!=(1.,0.,0.):args,options=map_options(kind,args,options,transform,self)
        if self._world_group and self._world_alignment is not None:
            # Rasterize the absolute camera once for the entire world group.
            # Keep item fractions; suppress only subpixel camera repaints.
            args=tuple(round(value+self._world_alignment,8) if i%2==0 else value
                       for i,value in enumerate(tk._flatten(args)))
        cursor_key=(self._section,kind) if self._section else kind
        index = self._cursor[cursor_key]
        self._cursor[cursor_key] += 1
        key = (self._section,kind,index) if self._section else (kind,index)
        self._used.add(key)
        self._order.append(key)
        coords = tuple(args)
        opts = dict(options, state='normal')
        if self._section in ('navigation','map_search') and getattr(self,'_map_fast_layer',False):
            tags=opts.get('tags',())
            opts['tags']=tuple(self.tk.splitlist(tags) if isinstance(tags,str) else tags)+('__hud_map',)
        if self._world_group:
            tags = opts.get('tags', ())
            if isinstance(tags, str):
                tags = self.tk.splitlist(tags)
            opts['tags'] = tuple(tags) + ('__hud_world',)
            if self._world_box_tag:
                opts['tags'] += (self._world_box_tag,)
            elif self._world_actor_tag:
                opts['tags'] += (self._world_actor_tag,)
            self._world_count += 1
        record = self._pool.get(key)
        if record is None:
            item = super()._create(kind, args, opts)
            defaults=self._kind_defaults.get(kind)
            if defaults is None:
                defaults={name:spec[3] for name,spec in super().itemconfigure(item).items() if len(spec)==5}
                self._kind_defaults[kind]=defaults
            self._pool[key] = [item, coords, opts, defaults]
            self._item_keys[item] = key
        else:
            item, old_coords, old_opts, defaults = record
            if coords != old_coords:
                if self._in_frame:self._mutations.append(('coords',item,*coords))
                else:super().coords(item,*coords)
                record[1] = coords
            if opts != old_opts:
                changes = {k: v for k, v in opts.items() if old_opts.get(k) != v}
                # Clear styling left behind by a previously different item.
                for k in old_opts.keys() - opts.keys():
                    if k in defaults:
                        changes[k] = defaults[k]
                if changes:
                    if old_opts.keys()-opts.keys():
                        self._flush_mutations()
                        super().itemconfigure(item,**changes)
                    else:self._change_item(item,changes)
            record[2] = opts
        return item

    def begin_cached_section(self,name,signature):
        self._section=name;self._section_start=len(self._order)
        old=self._section_cache.get(name)
        if old and old[0]==signature and all(k in self._pool for k in old[1]):
            for key in old[1]:
                self._used.add(key);self._order.append(key)
                record=self._pool[key]
                if record[2].get('state')=='hidden':
                    self._change_item(record[0],dict(state='normal'));record[2]['state']='normal'
            self._section=None
            return False
        return True

    def end_cached_section(self,name,signature):
        self._section_cache[name]=(signature,tuple(self._order[self._section_start:]))
        self._section=None

    def refresh_map_sections(self,paint):
        """Repaint the map and its search control while leaving world artwork retained."""
        if self._in_frame:
            return False
        order=self._last_order
        prior=[k for k in order if len(k)==3 and k[0] in ('navigation','map_search')]
        if not prior:
            return False
        offset=order.index(prior[0])
        self._in_frame=True
        self._stack_pending=False
        self._used.clear()
        self._cursor.clear()
        self._virtual.clear()
        self._order=[]
        try:
            paint()
            for key in prior:
                if key not in self._used:
                    record=self._pool[key]
                    self._change_item(record[0],dict(state='hidden'))
                    record[2]['state']='hidden'
            self._flush_mutations()
            if self._order!=prior or self._stack_pending:
                previous=set(prior)
                self._order=order[:offset]+self._order+[k for k in order[offset:] if k not in previous]
                self._restack_changed_items()
                self._last_order=list(self._order)
            locator=getattr(self,'_map_focus_painter',None)
            if locator is not None:
                locator.raise_above_map()
            return True
        finally:
            self._flush_mutations()
            self._in_frame=self._stack_pending=False
            self._section=None

    def world_group(self, enabled):
        self._world_group = bool(enabled)
        self._world_alignment = None
        if enabled and self._world_origin:
            _,left,width,pixels=self._world_origin
            camera=left*pixels/width
            self._world_alignment=camera-round(camera)

    def scroll_world(self, offset, vertical=0):
        """Absolute camera displacement; one Tcl move for all visible bars."""
        self._flush_mutations()
        delta = offset - self._world_dx
        dy = vertical - self._world_dy
        layer = getattr(self,'_card_composition',None)
        if not (delta or dy) or not (self._world_count or (layer and layer.surfaces)):
            return False
        if self._world_count:
            super().move('__hud_world', delta, dy)
        for tag, box in self._world_boxes.items():
            minimum, maximum, adjustment = box
            clamp = min(max(offset,minimum),maximum)
            new_adjustment = clamp-offset
            if new_adjustment != adjustment:
                super().move(tag,new_adjustment-adjustment,0)
                box[2] = new_adjustment
        if layer and layer.surfaces:
            layer.move(offset,vertical)
        self._world_dx = offset
        self._world_dy = vertical
        return True

    def configure_card_composition(self, enabled, hwnd=0, origin=(0,0), extent=None):
        layer = getattr(self,'_card_composition',None)
        if enabled:
            from hud_compositor import CardCollector
            wants_native = getattr(self,'_native_card_render',False)
            if layer is not None and isinstance(layer, CardCollector)!=wants_native:
                layer.close()
                layer = None
            if layer is None:
                from building_card_composition import CardComposition
                layer = self._card_composition = CardCollector() if wants_native else CardComposition(hwnd,origin)
            layer.set_origin(origin)
            if not wants_native:
                layer.extent=extent
        elif layer is not None:
            layer.close()
            self._card_composition = None

    @contextmanager
    def world_actor(self, row):
        actor = row.get('_actor_pose')
        track = (actor and getattr(self,'_native_card_render',False)
                 and len(self._native_world_actors)<16)
        old = self._world_actor_tag
        if track:
            tag = f'__hud_actor_{len(self._native_world_actors)}'
            self._native_world_actors[tag] = actor
            self._world_actor_tag = tag
        try:
            yield
        finally:
            self._world_actor_tag = old

    def native_card_anchor(self, world_x):
        if self._world_box_tag:
            self._native_world_anchors[self._world_box_tag] = world_x

    @contextmanager
    def keep_world_box_in_view(self, box, width):
        """Keep the few edge cards readable while their anchors are in view."""
        if not self._world_group or not self._world_origin:
            yield
            return
        left, _, right, _ = box
        tag = '__hud_ridge_' + str(len(self._world_boxes))
        self._world_boxes[tag] = [6-left,width-6-right,0]
        self._world_box_tag = tag
        try:
            yield
        finally:
            self._world_box_tag = None

    def limit_world_anchor(self, x, width, overscan=0):
        """Admit nearby anchors so clipping happens on the rendered card."""
        visible = -overscan<=x<width+overscan
        if self._world_origin:
            lower,upper = self._building_camera_limits or (-math.inf,math.inf)
            _,left,world_width,pixels = self._world_origin
            world_x = left+x*world_width/pixels
            padding=overscan*world_width/pixels
            if visible:
                lower,upper = max(lower,world_x-world_width-padding),min(upper,world_x+padding)
            elif x < -overscan:
                lower = max(lower,world_x+padding)
            else:
                upper = min(upper,world_x-world_width-padding)
            self._building_camera_limits = lower,upper
        return visible

    def world_bar_intersects(self, left, right, width):
        """Remember when a culled bar can enter the viewport on a later pan."""
        if left < width and right > 0:
            return True
        if self._world_camera_limits is not None:
            lower, upper = self._world_camera_limits
            _, camera_left, world_width, pixels = self._world_origin
            units_per_pixel = world_width / pixels
            if left >= width:
                upper = min(upper, camera_left + (left - width) * units_per_pixel)
            else:
                lower = max(lower, camera_left + right * units_per_pixel)
            self._world_camera_limits = lower, upper
        return False

    def tag_lower(self, item, below=None):
        def owner(value):
            if value is None:return None
            key=self._item_keys.get(value)
            if key in self._pool and self._pool[key][0]==value:return key
            # The information footer owns a tagged group outside _retained.
            # Resolve such groups once without rebuilding every item's index.
            for key,record in self._pool.items():
                if record[0]==value:
                    self._item_keys[value]=key;return key
            return None
        key=owner(item);other=owner(below)
        if key in self._order:
            self._order.remove(key)
            self._order.insert(self._order.index(other) if other in self._order else 0, key)
            if self._in_frame and (below is None or other in self._order):
                # Background-before-text requests repeat on every content
                # frame. Finish them once with the final frame stack instead
                # of repainting an already-correct background on each request.
                self._stack_pending = True
                return
        self._flush_mutations()
        return super().tag_lower(item, below) if below is not None else super().tag_lower(item)

    def create_rectangle(self, *args, **kwargs):
        return self._retained('rectangle', args, kwargs)

    def create_line(self, *args, **kwargs):
        return self._retained('line', args, kwargs)

    def create_image(self, *args, **kwargs):
        return self._retained('image', args, kwargs)

    def create_polygon(self, *args, **kwargs):
        return self._retained('polygon', args, kwargs)

    def _measurement(self, key, options):
        box = self._measurements.get(key)
        if box is None:
            probe = super()._create('text', (0, -10000), options)
            try:
                measured = super().bbox(probe) or (0, -10000, 0, -10000)
            finally:
                super().delete(probe)
            box = (measured[0], 0, measured[2], measured[3]-measured[1])
            self._measurements[key] = box
            if len(self._measurements) > 1024:
                self._measurements.popitem(last=False)
        return box

    def text_width(self, text, font):
        font = pixel_font(font)
        key = ('label', current_language(), font, text)
        box = self._measurements.get(key)
        if box is None:
            box = self._measurement(key, {'font': font, 'text': text})
        return box[2]-box[0]

    def create_text(self, *args, **kwargs):
        font=kwargs.get('font')
        if font is not None and not (isinstance(font,tuple) and len(font)>1 and type(font[1]) is int and font[1]<0):
            kwargs['font']=pixel_font(font)
        if len(args) == 2 and args[0] == 0 and args[1] <= 0:
            # Existing layout probes keep their exact Canvas bbox, cached by style.
            key = (current_language(),snapshot_signature(sorted(kwargs.items())))
            box = self._measurement(key, kwargs)
            self._next_virtual -= 1
            self._virtual[self._next_virtual] = box
            return self._next_virtual
        return self._retained('text', args, kwargs)

    def bbox(self, *args):
        if len(args) == 1 and args[0] in self._virtual:
            return self._virtual[args[0]]
        self._flush_mutations()
        box=super().bbox(*args)
        transform=getattr(self,'_hud_card_transform',None)
        if box and transform:
            scale,dx,dy=transform
            return tuple((v-(dx if i%2==0 else dy))/scale for i,v in enumerate(box))
        return box

    def find_withtag(self,tag):
        self._flush_mutations()
        return super().find_withtag(tag)

    def delete(self, *args):
        if len(args) == 1 and isinstance(args[0], int) and args[0] < 0:
            self._virtual.pop(args[0], None)
            return
        if 'all' in args:self._mutations=[]
        else:self._flush_mutations()
        super().delete(*args)
        if 'all' in args:
            self.configure_card_composition(False)
            if getattr(self,'_themed_card_images',None):
                self._themed_card_images.clear()
            self._pool.clear()
            self._item_keys.clear()
            self._order=[];self._used.clear();self._cursor.clear();self._section=None
            self._world_count=0;self._world_dx=self._world_dy=0;self._world_origin=None
            self._world_terrain=None
            self._world_boxes.clear();self._world_box_tag=None
            self._world_camera_limits = None
            self._building_camera_limits = None
            self._last_order = []
            self._last_native_stack = ()
            self._section_cache.clear()


def snapshot_signature(value):
    """Exact, bounded change key for built-in snapshot values; never decoded.

    Format 2 has no shared-object references, so equal snapshots compare the
    same whether their lists/strings were reused or rebuilt by the scanner.
    This replaces float-heavy text formatting on every content frame. The
    existing representation remains available for uncommon custom values.
    """
    try:return marshal.dumps(value,2)
    except (ValueError,TypeError):return repr(value)


def visual_signature(status):
    """Compare visible world state, excluding incidental scan timestamps."""
    if not status:
        return None
    containers=(dict,list,tuple)
    def clean(value,context=None):
        if isinstance(value, dict):
            construction = context in ('construction', 'construction_list')
            # Camera translation has a dedicated, late-sampled move path. It
            # must not invalidate fonts/layout/map artwork on every scroll.
            return {k: clean(v,k) if isinstance(v,containers) else v for k, v in value.items()
                if k not in ('sx','cam_x','cam_min_x','cam_max_x') and not (isinstance(k,str) and k.startswith('_'))
                and not (context=='views' and k in ('player_x','ground_fraction'))
                and not (construction and k in ('observed', 'changed', 'assignment_observed'))}
        if isinstance(value, (list,tuple)):
            return [clean(v,context) if isinstance(v,containers) else v for v in value]
        return value
    return snapshot_signature(clean(status))
