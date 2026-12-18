"""Bridge the existing Tk HUD artwork to an independent native presenter."""
from collections import OrderedDict
import ctypes as C
from ctypes import wintypes as W
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from time import monotonic, perf_counter
import tkinter as tk
from types import SimpleNamespace
from copy import deepcopy

from building_card_composition import MAX_CARDS, MAX_VISIBLE_BYTES
from hud_viewports import pixel_viewport

ABI = 0x01000009
WARNING_WAVE = 3
MAP_LOCATOR = 4
MAP_LOCATOR_LOCK = 5
TILE_SIDE = 512
TILE_LIMIT = 256
PIXEL_LIMIT = 32 * 1024 * 1024
EMPTY_INPUT = SimpleNamespace(canvas=None, _split_canvases={}, map_popup_bounds=None)
HUD_RENDER_FLAGS = ('--native-hud', '--legacy-hud')


def camera_unavailable_reason(game, status, rect):
    if not rect[0] or not getattr(game,'h_process',None):
        return 'window_or_process_unavailable'
    views = status.get('views',())
    process = status.get('_projection_process')
    if not process or not 1 <= len(views) <= 2 or status.get('_projection_pending'):
        return 'waiting_for_camera'
    if getattr(game,'_camera_layout_key',None)!=process[:2]:
        return 'camera_layout_unverified'
    if any(not view.get('_camera') or not view.get('_camera_native') or
           not view.get('_terrain_band') for view in views):
        return 'incomplete_camera_view'
    return None


class View(C.Structure):
    _fields_ = [('camera', C.c_uint64), ('native', C.c_uint64),
                *[(name, C.c_int) for name in ('x','y','w','h')],
                *[(name, C.c_double) for name in ('left','span','terrain')]]


class Scene(C.Structure):
    _fields_ = [('epoch', C.c_uint64), ('revision', C.c_uint64),
                *[(name, C.c_int) for name in ('x','y','w','h','rate','view_count')],
                ('offset_seconds', C.c_double), ('views', View*2)]


class InputTile(C.Structure):
    _fields_ = [('key', C.c_uint64),
                *[(name, C.c_int) for name in ('view','x','y','w','h','moving')],
                *[(name, C.c_double) for name in ('clamp_low','clamp_high','world_anchor')],
                ('pixels', C.c_char_p), ('actor', C.c_uint64),
                ('actor_native', C.c_uint64), ('actor_x', C.c_double)]


class State(C.Structure):
    _fields_ = [*[(name, C.c_uint64) for name in ('revision','commits','long_gaps','bytes')],
                *[(name, C.c_int32) for name in ('result','visible','running')],
                ('locator_starts', C.c_uint32), ('locator_waves', C.c_uint32),
                ('map_revision',C.c_uint64),('map_commits',C.c_uint64)]


class Trace(C.Structure):
    _fields_ = [('sequence', C.c_uint64), ('revision', C.c_uint64),
                *[(name, C.c_int64) for name in ('tick','sample','expected')],
                ('left', C.c_double), ('span', C.c_double)]


class RasterRect(C.Structure):
    _fields_ = [*[(name,C.c_int) for name in ('x','y','w','h')],('pixels',C.c_void_p)]


def load_native(path):
    backend = C.CDLL(str(Path(path).resolve()))
    prototype = (
        ('HudPresenterVersion', C.c_uint, ()),
        ('HudCreate', C.c_void_p, (W.HWND,W.HANDLE,C.c_int)),
        ('HudDestroy', None, (C.c_void_p,)),
        ('HudSetFocus', None, (C.c_void_p, W.HWND, W.BOOL)),
        ('HudPointerCreate', C.c_void_p, (W.HWND,)),
        ('HudPointerSetInput', None, (C.c_void_p, W.HWND, W.HWND)),
        ('HudPointerDestroy', None, (C.c_void_p,)),
        ('HudInvalidate', None, (C.c_void_p,C.c_uint64)),
        ('HudPublish', C.c_int, (C.c_void_p,C.POINTER(Scene),C.POINTER(InputTile),C.c_uint)),
        ('HudPublishMap', C.c_int, (C.c_void_p,C.POINTER(Scene),C.POINTER(InputTile),C.c_uint)),
        ('HudGetState', None, (C.c_void_p,C.POINTER(State))),
        ('HudTakeTrace', C.c_uint, (C.c_void_p,C.POINTER(Trace),C.c_uint)),
        ('HudRaster', C.c_int, (W.HWND,*[C.c_int]*4,C.c_void_p)),
        ('HudRasterMany', C.c_int, (W.HWND,C.POINTER(RasterRect),C.c_uint)),
    )
    for name, result, arguments in prototype:
        func = getattr(backend, name)
        func.argtypes, func.restype = arguments, result
    if backend.HudPresenterVersion() != ABI:
        raise OSError('Unsupported HUD compositor ABI')
    return backend


class NativePresenter:
    def __init__(self, backend, game_hwnd, process, *, diagnostic=False):
        self.backend = backend
        self.focus = None, True
        self.handle = backend.HudCreate(game_hwnd, process, diagnostic)
        if not self.handle:
            raise OSError('Could not start HUD compositor')

    def invalidate(self, epoch):
        self.backend.HudInvalidate(self.handle, epoch)

    def set_focus(self, hwnd, active):
        if (hwnd, active) != self.focus:
            self.backend.HudSetFocus(self.handle, hwnd, active)
            self.focus = hwnd, active

    def publish(self, scene, tiles):
        values = (InputTile*len(tiles))(*tiles)
        if not self.backend.HudPublish(self.handle, C.byref(scene), values, len(values)):
            raise OSError('HUD frame rejected by compositor')

    def publish_map(self, scene, tiles):
        values=(InputTile*len(tiles))(*tiles)
        if not self.backend.HudPublishMap(self.handle,C.byref(scene),values,len(values)):
            raise OSError('Map frame rejected by compositor')

    def state(self):
        state = State()
        self.backend.HudGetState(self.handle, C.byref(state))
        return state

    def take_trace(self):
        rows = (Trace*4096)()
        count = self.backend.HudTakeTrace(self.handle, rows, len(rows))
        return [tuple(getattr(row, field) for field,_ in Trace._fields_) for row in rows[:count]]

    def close(self):
        if self.handle:
            self.backend.HudDestroy(self.handle)
            self.handle = None


@dataclass(slots=True)
class CardTile:
    image: object
    box: tuple
    clamp: str | None


class CardCollector:
    """The existing card renderer supplies its true premultiplied Alpha artwork."""
    def __init__(self):
        self.surfaces = OrderedDict()
        self.bytes = 0
        self.failed = False

    def begin(self):
        self.surfaces.clear()
        self.bytes = 0

    def show(self, identity, key, image, box, clamp):
        size = image.width * image.height * 4
        if len(self.surfaces) >= MAX_CARDS or self.bytes+size > MAX_VISIBLE_BYTES:
            return False  # same color-key fallback as CardComposition
        self.surfaces[identity] = CardTile(image, box, clamp)
        self.bytes += size
        return True

    def end(self, bounds):
        pass

    def set_origin(self, origin):
        pass

    def move(self, offset):
        return False

    def close(self):
        self.begin()


_TCL = """
namespace eval ::cw_native_hud {
    proc describe {canvas} {
        set result {}
        foreach id [$canvas find all] {
            set state [$canvas itemcget $id -state]
            if {$state eq "hidden"} continue
            set bounds [$canvas bbox $id]
            if {[llength $bounds] != 4} continue
            set tags [$canvas gettags $id]
            set fragment [expr {"kingdom_information_fragment" in $tags ? 1 :
                ("enemy_composition_fragment" in $tags ? 2 : 0)}]
            set plane [expr {"__hud_world" in $tags ? "world" :
                ("__hud_map" in $tags || $fragment ? "map" : "fixed")}]
            if {$plane eq "world"} {
                foreach tag $tags {
                    if {[string match "__hud_ridge_*" $tag] || [string match "__hud_actor_*" $tag]} {set plane $tag; break}
                }
            }
            lappend result [list $id $state $plane $bounds $fragment]
        }
        return $result
    }
    proc conceal {canvas rows} {
        foreach row $rows {$canvas itemconfigure [lindex $row 0] -state hidden}
    }
    proc restore {canvas rows} {
        foreach row $rows {$canvas itemconfigure [lindex $row 0] -state [lindex $row 1]}
    }
}
"""


def _planes(canvas, width=None, height=None):
    if not getattr(canvas._root(), '_native_hud_tcl', False):
        canvas.tk.eval(_TCL)
        canvas._root()._native_hud_tcl = True
    rows = canvas.tk.call('::cw_native_hud::describe', canvas._w)
    if not isinstance(rows, tuple):
        rows = canvas.tk.splitlist(rows)
    if width is not None:
        pad=width//3
        rows = tuple(row for row in rows if row[3][3]>0 and row[3][1]<height and (
            row[3][2]>0 and row[3][0]<width if row[2] in ('fixed','map') else
            row[3][2]>-pad and row[3][0]<width+pad))
    tracked = getattr(canvas,'_native_world_actors',{})
    if tracked and width is not None:
        by_actor = {}
        for item in rows:
            if item[2] in tracked:
                by_actor.setdefault(item[2],[]).append(item[3])
        rejected = set()
        for tag, boxes in by_actor.items():
            bounds = (min(b[0] for b in boxes),min(b[1] for b in boxes),
                      max(b[2] for b in boxes),max(b[3] for b in boxes))
            # Only separate labels that can share the initial raster capture.
            # Dense or overlapping labels retain their original grouping.
            if (bounds[0]<0 or bounds[2]>width or bounds[2]-bounds[0]>TILE_SIDE
                    or bounds[3]-bounds[1]>96
                    or any(item[2]!=tag and _intersects(item[3],bounds) for item in rows)):
                rejected.add(tag)
        if rejected:
            rows = tuple((*item[:2],'world',*item[3:]) if item[2] in rejected else item for item in rows)
    groups = []
    for row in rows:
        plane = row[2]
        if not groups or groups[-1][0] != plane:
            groups.append((plane, []))
        groups[-1][1].append(row)
    return rows, groups


def _sparse_regions(members, left, top, right, bottom):
    width,height = right-left,bottom-top
    # Keep high, mostly empty overlay groups from becoming full window textures.
    if width<=512 and height<=96:
        return ((left,top,right,bottom),)
    bins = {}
    for row in members:
        a,b,c,d = row[3]
        a,b,c,d = max(a,left),max(b,top),min(c,right),min(d,bottom)
        if a>=c or b>=d:
            continue
        for iy in range(b//128,(d-1)//128+1):
            for ix in range(a//512,(c-1)//512+1):
                box=(max(a,ix*512),max(b,iy*128),min(c,(ix+1)*512),min(d,(iy+1)*128))
                prior=bins.get((ix,iy))
                bins[ix,iy]=(min(prior[0],box[0]),min(prior[1],box[1]),max(prior[2],box[2]),max(prior[3],box[3])) if prior else box
    return tuple(bins.values())


def _intersects(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]


class FrameTiles:
    def __init__(self, backend):
        self.backend = backend
        self.tiles = []
        self.bytes = 0

    def image(self, view, x, y, width, height, data, moving, bounds, anchor, actor=None):
        if view not in (0,1) or len(data) != width*height*4:
            raise ValueError('Invalid HUD tile geometry')
        stride = width*4
        low,high = bounds or (0.,0.)
        for a in range(0,height,TILE_SIDE):
            h = min(TILE_SIDE,height-a)
            for b in range(0,width,TILE_SIDE):
                w = min(TILE_SIDE,width-b)
                self.bytes += w*h*4
                if self.bytes > PIXEL_LIMIT or len(self.tiles) >= TILE_LIMIT:
                    raise MemoryError('HUD texture limit reached')
                if (w,h)==(width,height):
                    pixels = data
                elif w==width:
                    pixels = data[a*stride:(a+h)*stride]
                else:
                    pixels = b''.join(data[row*stride+b*4:row*stride+(b+w)*4] for row in range(a,a+h))
                key = int.from_bytes(hashlib.blake2b(pixels,digest_size=8).digest(),'little')
                self.tiles.append(InputTile(key,view,x+b,y+a,w,h,moving,low,high,anchor,pixels,*(actor or (0,0,0.))))

    def canvas(self, index, canvas, width, height, *, layer=None, map_cache=None, description=None):
        if layer=='map':
            rows,_ = description if description is not None else _planes(canvas,width,height)
            self._map_canvas(index,canvas,width,height,rows,map_cache)
            return
        for _ in self._canvas_steps(index,canvas,width,height,layer,description):
            canvas.update_idletasks()

    def split_canvases(self, sources):
        pending=[self._canvas_steps(*source) for source in sources]
        try:
            # Both child canvases share one Tcl event queue. Submit their paint
            # requests together before reading either one back from GDI.
            while pending:
                pending=[step for step in pending if next(step,False)]
                if pending:
                    sources[0][1].update_idletasks()
        finally:
            for step in pending:
                step.close()

    def _canvas_steps(self,index,canvas,width,height,layer,description):
        _,planes = description if description is not None else _planes(canvas,width,height)
        configure = canvas.tk.call
        restore = '::cw_native_hud::restore'
        conceal = '::cw_native_hud::conceal'
        saved = canvas.cget('scrollregion'), canvas.cget('xscrollincrement')
        left_view = canvas.canvasx(0)
        viewport = canvas.winfo_id()
        specifications = []
        groups = []
        for plane,members in planes:
            boxes = [row[3] for row in members]
            bounds = (min(box[0] for box in boxes), min(box[1] for box in boxes),
                      max(box[2] for box in boxes), max(box[3] for box in boxes))
            groups.append((plane,members,bounds))
        shared_regions = []
        for plane,members,bounds in groups:
            if layer=='hud' and plane=='map':
                continue
            world=plane not in ('fixed','map')
            pad=width//3 if world else 0
            left,top,right,bottom=bounds
            left,top=max(-pad,left),max(0,top)
            right,bottom=min(width+pad,right),min(height,bottom)
            regions=_sparse_regions(members,left,top,right,bottom)
            inside=tuple(region for region in regions if 0<=region[0] and region[2]<=width)
            # The backing canvas already contains these pixels. Only mask
            # foreign items that could contribute to this group's capture.
            foreign = []
            for _,other,other_bounds in groups:
                if other is members:
                    continue
                candidates = tuple(region for region in regions if _intersects(region, other_bounds))
                if candidates:
                    foreign.extend(row for row in other
                                   if any(_intersects(region, row[3]) for region in candidates))
            overlaps = tuple(foreign)
            if not overlaps:
                shared_regions.extend(inside)
            before=tuple(region for region in regions if region[0]<0)
            after=tuple(region for region in regions if region[2]>width and region[0]>=0)
            specifications.append((plane,inside,before,after,overlaps))
        hidden = {}
        paint_pending = False
        try:
            shared = self._capture(viewport,tuple(shared_regions))
            for plane,inside,before,after,overlaps in specifications:
                world = plane not in ('fixed','map')
                bounds = getattr(canvas,'_world_boxes',{}).get(plane)
                anchor = getattr(canvas,'_native_world_anchors',{}).get(plane,math.nan)
                actor = getattr(canvas,'_native_world_actors',{}).get(plane)
                if actor and (len(inside)!=1 or before or after):
                    actor = None  # Extended/clipped groups use the common camera layer.
                moving = 2 if bounds else int(world)
                if before or after or (inside and overlaps):
                    # In-window groups with the same mask can read from the
                    # same paint. Groups already in shared need no mask change.
                    wanted = {row[0]: row for row in overlaps}
                    reveal = tuple(row for item,row in hidden.items() if item not in wanted)
                    hide = tuple(row for item,row in wanted.items() if item not in hidden)
                    if reveal:
                        configure(restore,canvas._w,reveal)
                    hidden = wanted
                    if hide:
                        configure(conceal,canvas._w,hide)
                    paint_pending |= bool(reveal or hide)
                if overlaps and inside and paint_pending:
                    yield True
                    paint_pending = False
                normal = self._capture(viewport,inside) if overlaps else shared
                for left,top,right,bottom in inside:
                    data=normal[(left,top,right,bottom)]
                    self.image(index,left,top,right-left,bottom-top,data.raw,moving,
                               bounds[:2] if bounds else None,anchor,actor)
                for extended in (before,after):
                    if extended:
                        yield from self._raster_extended(canvas,viewport,index,width,height,
                                                         extended,moving,bounds,anchor)
                        _restore_view(canvas,saved,left_view)
                        paint_pending = True
            cards = getattr(canvas,'_card_composition',None)
            if isinstance(cards,CardCollector):
                for tile in cards.surfaces.values():
                    image = tile.image
                    bounds = canvas._world_boxes.get(tile.clamp)
                    anchor = getattr(canvas,'_native_world_anchors',{}).get(tile.clamp,math.nan)
                    self.image(index,round(tile.box[0]),round(tile.box[1]),*image.size,
                               image.convert('RGBa').tobytes('raw','BGRa'),
                               2 if bounds else 1,bounds[:2] if bounds else None,anchor)
        finally:
            try:
                if hidden:
                    configure(restore,canvas._w,tuple(hidden.values()))
            finally:
                _restore_view(canvas,saved,left_view)

    def _map_canvas(self,index,canvas,width,height,rows,cache):
        members=[row for row in rows if row[2]=='map']
        if not members:
            if cache is not None:
                cache.clear()
            return
        left=max(0,min(row[3][0] for row in members))
        top=max(0,min(row[3][1] for row in members))
        right=min(width,max(row[3][2] for row in members))
        bottom=min(height,max(row[3][3] for row in members))
        regions=_sparse_regions(members,left,top,right,bottom)
        signatures={}
        ready={}
        if cache is not None:
            pool=getattr(canvas,'_pool',{})
            item_keys=getattr(canvas,'_item_keys',{})
            footer=getattr(canvas,'_kingdom_footer_fragment',None)
            enemies=getattr(canvas,'_enemy_composition_painter',None)
            fragments=(None,footer.get('key') if footer else None,getattr(enemies,'signature',None))
            parts=[]
            for row in members:
                item,state,_,box=row[:4]
                record=pool.get(item_keys.get(item))
                version=fragments[row[4]] if len(row)>4 else None
                if version is not None:
                    payload=(item,state,box,version)
                elif record:
                    payload=(item,state,box,record[1],tuple(record[2].items()))
                else:
                    # Any other raw item can repaint an image in place.
                    payload=None
                parts.append((box,payload))
            for region in regions:
                sig=tuple(part for box,part in parts if _intersects(box,region))
                if None not in sig:
                    signatures[region]=sig
                    hit=cache.get(region)
                    if hit and hit[0]==sig and hit[1].view==index:
                        ready[region]=hit[1]
        dirty=tuple(region for region in regions if region not in ready)
        # Only isolate competing pixels. The world canvas and a small moving
        # map marker should never require two complete Tk paint flushes.
        overlapping=tuple(row for row in rows if row[2]!='map' and
                          any(_intersects(row[3],region) for region in dirty))
        if overlapping:
            canvas.tk.call('::cw_native_hud::conceal',canvas._w,overlapping)
        try:
            if dirty:
                canvas.update_idletasks()
            captured=self._capture(canvas.winfo_id(),dirty)
            current={}
            for region in regions:
                a,b,c,d=region
                if region in ready:
                    self.bytes+=(c-a)*(d-b)*4
                    if self.bytes>PIXEL_LIMIT or len(self.tiles)>=TILE_LIMIT:
                        raise MemoryError('HUD texture limit reached')
                    self.tiles.append(ready[region])
                else:
                    self.image(index,a,b,c-a,d-b,captured[region].raw,0,None,math.nan)
                if region in signatures:
                    current[region]=(signatures[region],self.tiles[-1])
            if cache is not None:
                cache.clear()
                cache.update(current)
        finally:
            if overlapping:
                canvas.tk.call('::cw_native_hud::restore',canvas._w,overlapping)

    def _capture(self, hwnd, regions):
        if not regions:
            return {}
        sizes=[(r-l,b-t) for l,t,r,b in regions]
        if len(sizes)>TILE_LIMIT or sum(w*h*4 for w,h in sizes)>PIXEL_LIMIT-self.bytes:
            raise MemoryError('HUD raster size limit reached')
        # HudRasterMany copies the enclosing bitmap. Don't copy a full screen
        # of empty pixels between the status bar, actors and map. Bound the
        # number of GDI calls even with many labels in a tall viewport.
        batches = [regions]
        if len(regions) > 1:
            ordered = sorted(regions, key=lambda r: r[1])
            cuts = []
            bottom = ordered[0][3]
            for i, (_, top, _, end) in enumerate(ordered[1:], 1):
                if top - bottom >= 96:
                    cuts.append((top - bottom, i))
                bottom = max(bottom, end)
            if cuts:
                edges = [0, *sorted(i for _, i in sorted(cuts, reverse=True)[:3]), len(ordered)]
                batches = [ordered[i:j] for i, j in zip(edges, edges[1:])]
        result = {}
        for batch in batches:
            result.update(self._capture_batch(hwnd, batch))
        return result

    def _capture_batch(self, hwnd, regions):
        sizes = [(r-l, b-t) for l,t,r,b in regions]
        blocks=[C.create_string_buffer(w*h*4) for w,h in sizes]
        requests=(RasterRect*len(regions))(*(RasterRect(l,t,*size,C.addressof(block))
                       for (l,t,_,_),size,block in zip(regions,sizes,blocks)))
        result=self.backend.HudRasterMany(hwnd,requests,len(requests))
        if result!=1:
            rect=W.RECT()
            user=C.WinDLL('user32')
            user.GetClientRect.argtypes=(W.HWND,C.POINTER(W.RECT))
            user.GetClientRect(hwnd,C.byref(rect))
            raise OSError(f'HUD raster {result}; client {rect.right}x{rect.bottom}; '
                          f'request {max(r for _,_,r,_ in regions)}x{max(b for _,_,_,b in regions)}')
        return dict(zip(regions,blocks))

    def _raster_extended(self,canvas,hwnd,index,width,height,boxes,moving,bounds,anchor):
        left = min(box[0] for box in boxes)
        right = max(box[2] for box in boxes)
        region = min(left,0),0,max(right,width),height
        canvas.configure(scrollregion=region,xscrollincrement=1)
        # All vertically separated pieces of this strip can use the same paint.
        # Keep their individual bounds, including artwork the camera can reveal.
        for x in range(left,right,width):
            stop = min(x+width,right)
            crops = [(max(a,x),b,min(c,stop),d) for a,b,c,d in boxes if a<stop and c>x]
            if not crops:
                continue
            origin = min(x,region[2]-width)
            canvas.xview_moveto((origin-region[0])/(region[2]-region[0]))
            actual = round(canvas.canvasx(0))
            if x < actual or stop-actual > width:
                raise ValueError('HUD raster origin no longer matches viewport')
            requests = tuple((a-actual,b,c-actual,d) for a,b,c,d in crops)
            yield True
            captures = self._capture(hwnd,requests)
            for (a,b,c,d),request in zip(crops,requests):
                self.image(index,a,b,c-a,d-b,captures[request].raw,moving,bounds[:2] if bounds else None,anchor)


def _restore_view(canvas, saved, left):
    scrollregion, increment = saved
    if canvas.cget('scrollregion') != scrollregion or canvas.cget('xscrollincrement') != increment:
        canvas.configure(scrollregion=scrollregion,xscrollincrement=increment)
    if not math.isclose(canvas.canvasx(0),left):
        # Scroll back by physical units while the increment is one pixel.
        canvas.configure(xscrollincrement=1)
        canvas.xview_scroll(round(left-canvas.canvasx(0)), 'units')
        canvas.configure(xscrollincrement=increment)


def timing_key(hwnd, rect, rate, build):
    from hud_motion import MonitorInfo
    user = C.WinDLL('user32')
    user.MonitorFromWindow.argtypes = (W.HWND,W.DWORD)
    user.MonitorFromWindow.restype = W.HANDLE
    user.GetMonitorInfoW.argtypes = (W.HANDLE,C.POINTER(MonitorInfo))
    monitor = user.MonitorFromWindow(hwnd,2)
    info = MonitorInfo()
    info.size = C.sizeof(info)
    if not build or not monitor or not user.GetMonitorInfoW(monitor,C.byref(info)):
        return ''
    user.GetDpiForWindow.argtypes = (W.HWND,)
    user.GetDpiForWindow.restype = W.UINT
    dpi = user.GetDpiForWindow(hwnd)
    user.GetWindowLongW.argtypes = (W.HWND,C.c_int)
    user.GetWindowLongW.restype = W.LONG
    style = user.GetWindowLongW(hwnd,-16)&0x80c40000
    return (f'{build}|{info.device}|{info.monitor.right-info.monitor.left}x{info.monitor.bottom-info.monitor.top}'
            f'|{rect[2]}x{rect[3]}|{rate}|{dpi}|{style:08x}')


def calibration(path, key, rate):
    # Machine-local evidence. A profile only applies at the measured geometry
    # and refresh rate; missing timing always uses the newest camera read.
    try:
        if not key or not path.is_file() or path.stat().st_size > 16_384:
            return 0.
        profile = json.loads(path.read_text(encoding='utf-8'))
        offset = float(profile['profiles'].get(key, 0.))
        return offset if 0. < offset <= 3./rate else 0.
    except (OSError,ValueError,TypeError,AttributeError,KeyError):
        return 0.


def input_frame(overlay):
    return getattr(overlay,'_native_input',EMPTY_INPUT) if getattr(overlay,'_native_layout_active',False) else overlay


def _canvas_hits(canvas):
    if canvas is None:
        return None
    copy = SimpleNamespace()
    for key in ('_viewport_geometry','_map_hitboxes','_map_details','_map_gesture_area','_campaign_blessings_hit',
                '_construction_list_hits'):
        value=getattr(canvas,key,None)
        if value is not None:
            setattr(copy,key,tuple(value))
    for key in ('_garrison_card_hit','_campaign_battle_hit','_campaign_battle_pages'):
        setattr(copy,key,deepcopy(getattr(canvas,key,None)))
    if copy._campaign_battle_pages is None:
        copy._campaign_battle_pages=()
    return copy


class FirstFrameTimeout(OSError):
    """A submitted frame could not be shown while the surface was active."""


class HudComposition:
    def __init__(self, library_path, *, diagnostic=False, offset_override=None):
        self.backend = load_native(library_path)
        self.diagnostic, self.offset_override = diagnostic, offset_override
        self.presenter = None
        self.identity = self.scope = self.scene = None
        self.epoch = self.revision = 0
        self.last_published = 0.
        self.focus = None, True
        self.first_revision = None
        self.first_deadline = None
        self.first_presented = False
        self.camera_gap = None
        self.hit_frames = OrderedDict()
        self.active_hit = 0, EMPTY_INPUT
        self.map_frames=OrderedDict()
        self.map_rasters={}
        self.map_revision=0
        self.map_live=False
        self.map_signature=None
        self.active_map_hit=(0,None)
        self._joined_input=(None,None)
        self.display_key = ''
        self.display_due = 0.

    def set_focus(self, hwnd, active):
        if active != self.focus[1] and not self.first_presented:
            self.first_deadline = perf_counter() + 2. if active and self.first_revision is not None else None
        self.focus = hwnd, active
        if self.presenter:
            self.presenter.set_focus(hwnd, active)

    def _reset_first_frame(self):
        self.first_revision = self.first_deadline = None
        self.first_presented = False
        self.camera_gap = None

    def retain_during_camera_gap(self, game, status, rect):
        if not self.presenter or not self.first_presented or not self.scope or not status.get('_projection_pending'):
            return False
        process = game.pid, game.module_base, getattr(game, '_process_generation', 0)
        scene = getattr(game, '_scene_generation', 0)
        views = tuple((view.get('_camera'), view.get('_camera_native'), view.get('rect'))
                      for view in status.get('views', ()))
        if (not game.h_process or status.get('_projection_process') != process or status.get('_projection_scene') != scene
                or self.scope[:3] != ((rect[0], game.pid, process), scene, rect) or self.scope[5] != views):
            return False
        now = perf_counter()
        if self.camera_gap is None:
            self.camera_gap = now
        # The presenter samples the camera itself and suppresses stale world tiles.
        return now - self.camera_gap < .24

    def configure(self, game, status, rect, rate, build, profile_path):
        hwnd,x,y,w,h = rect
        views = status.get('views',())
        process = status.get('_projection_process')
        if camera_unavailable_reason(game,status,rect):
            return False
        self.camera_gap = None
        identity = hwnd, game.pid, process
        if self.identity != identity:
            self.close()
            self.presenter = NativePresenter(self.backend,hwnd,game.h_process,diagnostic=self.diagnostic)
            self.presenter.set_focus(*self.focus)
            self.identity = identity
        display_context = hwnd, rect, rate, build
        if display_context!=getattr(self,'display_context',None) or perf_counter()>=self.display_due:
            self.display_context = display_context
            self.display_key = timing_key(hwnd,(x,y,w,h),rate,build)
            self.display_due = perf_counter()+1.
        state = self.presenter.state()
        if state.result < 0:
            raise OSError(f'HUD compositor returned 0x{state.result&0xffffffff:08X}')
        fresh_scope = (identity,status.get('_projection_scene'),rect,rate,self.display_key,
                       tuple((v['_camera'],v['_camera_native'],v['rect']) for v in views))
        if fresh_scope != self.scope:
            self.scope = fresh_scope
            self.epoch += 1
            self.presenter.invalidate(self.epoch)
            self.hit_frames.clear()
            self.active_hit = 0, EMPTY_INPUT
            self.map_frames.clear()
            self.map_rasters.clear()
            self.active_map_hit=(0,None)
            self._joined_input=(None,None)
            self.map_live=False
            self.map_signature=None
            self._reset_first_frame()
            self.offset = (self.offset_override if self.offset_override is not None else
                           calibration(profile_path,self.display_key,rate))
        elif self.first_revision is not None and state.revision >= self.first_revision:
            self.first_presented = True
            self.first_deadline = None
        elif self.first_deadline is not None and perf_counter() >= self.first_deadline:
            raise FirstFrameTimeout('HUD compositor did not present its submitted frame')
        renders = (View*2)()
        for i,v in enumerate(views):
            viewport = pixel_viewport(v['rect'],w,h) if len(views)==2 else (0,0,w,h)
            renders[i] = View(v['_camera'],v['_camera_native'],*viewport,
                              v['cam_min_x'],v['cam_w'],v['_terrain_band'][1])
        self.scene = Scene(self.epoch,self.revision+1,x,y,w,h,rate,len(views),self.offset,renders)
        self.players = tuple(v['player'] for v in views)
        return True

    def _tiles(self,overlay,layer=None,descriptions=None):
        tiles = FrameTiles(self.backend)
        split_sources=[]
        ribbons = []
        locators = []
        now = monotonic()
        for index,player in enumerate(self.players):
            canvas = overlay.canvas if len(self.players)==1 else overlay._split_canvases[player]
            view = self.scene.views[index]
            fast=getattr(canvas,'_map_fast_layer',False)
            description=descriptions.get(player) if descriptions else None
            if layer=='map':
                if not fast:
                    continue
                tiles.canvas(index,canvas,view.w,view.h,layer='map',
                             map_cache=self.map_rasters.setdefault(player,{}),description=description)
            else:
                draw_layer='hud' if fast else None
                if len(self.players)==2:
                    split_sources.append((index,canvas,view.w,view.h,draw_layer,description))
                else:
                    tiles.canvas(index,canvas,view.w,view.h,layer=draw_layer,description=description)
                if fast:
                    continue
            painter = getattr(canvas,'_warning_wave_painter',None)
            if painter is not None:
                ribbons.extend((index,*tile) for tile in painter.composition_tiles())
            focus = getattr(canvas,'_map_focus_painter',None)
            if focus is not None:
                point=not getattr(getattr(focus,'target',None),'icon',True)
                locators.extend((index,*part,point) for part in focus.composition_tiles(now))
        if split_sources:
            tiles.split_canvases(split_sources)
        ribbon_start = len(tiles.tiles)
        for index,x,y,w,h,pixels,bounds,age in ribbons:
            if len(tiles.tiles)<TILE_LIMIT and tiles.bytes+len(pixels)<=PIXEL_LIMIT:
                tiles.image(index,x,y,w,h,pixels,WARNING_WAVE,bounds,age)
        if len(tiles.tiles)>ribbon_start:
            # The native presenter adds each ordinary visual behind its siblings.
            # Submit the ribbons first so the opaque map cannot cover them.
            tiles.tiles[:]=tiles.tiles[ribbon_start:]+tiles.tiles[:ribbon_start]
        if locators:
            # Native publication reserves one ring and one mark per viewport
            # without reducing the budget of regular HUD artwork or warnings.
            locator_tiles = FrameTiles(self.backend)
            for index,x,y,w,h,pixels,event,lock,point in locators:
                view = self.scene.views[index]
                if x+w>0 and y+h>0 and x<view.w and y<view.h:
                    effect=MAP_LOCATOR_LOCK if lock else MAP_LOCATOR
                    locator_tiles.image(index,x,y,w,h,pixels,effect,(event,float(lock and point)),0.)
            tiles.tiles.extend(locator_tiles.tiles)
        return tiles.tiles

    def publish_map(self,overlay,enabled=True,descriptions=None):
        scene=Scene.from_buffer_copy(self.scene)
        scene.revision=self.map_revision+1
        tiles=HudComposition._tiles(self,overlay,'map',descriptions) if enabled else ()
        popup=overlay.map_popup or {}
        inputs=(_canvas_hits(overlay.canvas),popup.get('_input_bounds',popup.get('_bounds'))) if enabled else None
        # Texture bytes are already represented by a content key. Locator event
        # and hit regions also belong to this revision, even with identical pixels.
        signature=(scene.epoch,enabled,tuple(
            (t.key,t.view,t.x,t.y,t.w,t.h,t.moving,t.clamp_low,t.clamp_high,
             t.world_anchor if math.isfinite(t.world_anchor) else None) for t in tiles),
            (tuple(getattr(inputs[0],key,()) for key in ('_map_hitboxes','_map_details','_map_gesture_area')),
             inputs[1]) if inputs else None)
        if signature==self.map_signature:
            return
        self.presenter.publish_map(scene,tiles)
        self.map_signature=signature
        self.map_revision=scene.revision
        self.map_live=enabled
        if not enabled:
            self.map_rasters.clear()
        self.map_frames[scene.revision]=inputs
        while len(self.map_frames)>8:
            self.map_frames.popitem(last=False)

    def publish(self, overlay):
        canvases=(overlay.canvas,) if len(self.players)==1 else tuple(overlay._split_canvases[p] for p in self.players)
        descriptions={p:_planes(canvas,self.scene.views[index].w,self.scene.views[index].h)
                      for index,(p,canvas) in enumerate(zip(self.players,canvases))
                      if getattr(canvas,'_map_fast_layer',False)}
        fast=bool(descriptions)
        tiles=HudComposition._tiles(self,overlay,descriptions=descriptions)
        if fast or getattr(self,'map_live',False):
            self.publish_map(overlay,fast,descriptions)
        popup = overlay.map_popup or {}
        frame = SimpleNamespace(canvas=_canvas_hits(overlay.canvas),
                                _split_canvases={key:_canvas_hits(overlay._split_canvases[key])
                                                for key in self.players if len(self.players)==2},
                                map_popup_bounds=popup.get('_input_bounds',popup.get('_bounds')))
        self.presenter.publish(self.scene,tiles)
        self.revision = self.scene.revision
        self.last_published = perf_counter()
        if self.first_revision is None:
            self.first_revision = self.revision
            if self.focus[1]:
                self.first_deadline = self.last_published + 2.
        self.hit_frames[self.revision] = frame
        while len(self.hit_frames)>4:
            self.hit_frames.popitem(last=False)

    def shown_inputs(self, state=None):
        if state is None:
            state = self.presenter.state()
        if state.result<0 or not state.visible:
            return EMPTY_INPUT
        frame = self.hit_frames.get(state.revision)
        if frame is not None:
            self.active_hit = state.revision,frame
        if self.active_hit[0]!=state.revision:
            return EMPTY_INPUT
        frame=self.active_hit[1]
        map_revision=getattr(state,'map_revision',0)
        if not map_revision:
            return frame
        if map_revision in self.map_frames:
            self.active_map_hit=(map_revision,self.map_frames[map_revision])
        current=self.active_map_hit[1] if self.active_map_hit[0]==map_revision else None
        if current is None:
            return frame
        key=state.revision,map_revision
        if self._joined_input[0]!=key:
            map_canvas,bounds=current
            joined=SimpleNamespace(**vars(frame.canvas))
            for name in ('_map_hitboxes','_map_details','_map_gesture_area'):
                setattr(joined,name,getattr(map_canvas,name,()))
            self._joined_input=(key,SimpleNamespace(canvas=joined,_split_canvases=frame._split_canvases,
                                                   map_popup_bounds=bounds))
        return self._joined_input[1]

    def close(self):
        self.identity = self.scope = self.scene = None
        self._reset_first_frame()
        self.hit_frames.clear()
        self.active_hit = 0, EMPTY_INPUT
        self.map_frames.clear()
        self.map_rasters.clear()
        self.active_map_hit=(0,None)
        self._joined_input=(None,None)
        self.map_live=False
        self.map_signature=None
        if self.presenter:
            self.presenter.close()
            self.presenter = None
