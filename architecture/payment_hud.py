"""Read active native payment slots and draw the missing tail on their bounds."""
import math
import struct

from advisor_reader import pointer
from kingdom_info import collection


# Stock CurrencyIndicator sprites in sharedassets0.assets, at 32 pixels/unit.
# The shade uses a centered pivot; the other sprites sit on their anchor.
SLOT_SPRITES = {0: (10, 10, 0.), 1: (14, 10, 0.), 3: (10, 14, 0.),
                4: (10, 10, .5), 6: (10, 22, 0.), 7: (14, 14, 0.)}
MAX_SLOTS = 32


def _transform_point(point, matrix):
    x, y, z = point[0]*matrix[8], point[1]*matrix[9], point[2]*matrix[10]
    qx, qy, qz, qw = matrix[4:8]
    tx, ty, tz = 2*(qy*z-qz*y), 2*(qz*x-qx*z), 2*(qx*y-qy*x)
    return (matrix[0]+x+qw*tx+qy*tz-qz*ty,
            matrix[1]+y+qw*ty+qz*tx-qx*tz,
            matrix[2]+z+qw*tz+qx*ty-qy*tx)


def _sprite_bounds(game, renderer, sprite):
    native = game.read_ptr(renderer + 0x10)
    go = game.read_ptr(native + 0x20) if native else 0
    header = game.read_mem(go + 0x20, 0x28) if go else None
    if not header or header[0x27] != 1:
        return None
    components = struct.unpack_from('<Q', header)[0]
    transform = game.read_ptr(components + 8) if components else 0
    transform_data = game.read_mem(transform + 0x28, 12) if transform else None
    if not transform_data:
        return None
    hierarchy, index = struct.unpack('<Qi', transform_data)
    hierarchy_data = game.read_mem(hierarchy + 0x18, 16) if hierarchy else None
    if not hierarchy_data:
        return None
    matrices, parents = struct.unpack('<QQ', hierarchy_data)
    if not matrices or not parents:
        return None

    width, height, pivot_y = sprite
    points = [(x*width/64, (y-pivot_y)*height/32, 0.) for x in (-1, 1) for y in (0, 1)]
    visited = set()
    for _ in range(32):
        if not 0 <= index < 1000000 or index in visited:
            return None
        visited.add(index)
        raw = game.read_mem(matrices + index*48, 48)
        parent = game.read_mem(parents + index*4, 4)
        if raw is None or parent is None:
            return None
        matrix = struct.unpack('<12f', raw)
        points = [_transform_point(point, matrix) for point in points]
        index = struct.unpack('<i', parent)[0]
        if index < 0:
            break
    else:
        return None
    if not all(math.isfinite(value) for point in points for value in point):
        return None
    xs, ys, _ = zip(*points)
    left, bottom, right, top = min(xs), min(ys), max(xs), max(ys)
    if .01 <= right-left <= 4 and .01 <= top-bottom <= 4:
        return left, bottom, right, top
    return None


def _slot_renderers(game, runtime, payable, player, price):
    items = collection(game, runtime, pointer(game, runtime, payable, f'_coinIndicatorsP{player}'), MAX_SLOTS)
    for item in items or ():
        if runtime.class_name(item) != 'CurrencyIndicator':
            continue
        identity = game.read_mem(item + 0x50, 16)
        if identity is None or len(identity)!=16:
            continue
        owner, index, player_id = struct.unpack('<Qii', identity)
        if owner != payable or player_id != player-1 or not 0 <= index < price:
            continue
        renderer = pointer(game, runtime, item, '_renderer')
        if renderer:
            yield index, renderer


def has_active_slots(game, runtime, payable, player, price, currency):
    if currency not in SLOT_SPRITES or type(price) is not int or price<=0:
        return False
    for _,renderer in _slot_renderers(game,runtime,payable,player,price):
        native=game.read_ptr(renderer+0x10)
        go=game.read_ptr(native+0x20) if native else 0
        if go and game.read_mem(go+0x47,1)==b'\1':
            return True
    return False


def read_slots(game, runtime, payable, player, price, currency):
    sprite = SLOT_SPRITES.get(currency)
    if sprite is None:
        return ()
    slots = {}
    for index,renderer in _slot_renderers(game,runtime,payable,player,price):
        bounds = _sprite_bounds(game,renderer,sprite)
        if bounds is not None:
            slots[index] = bounds
    return tuple((index, *bounds) for index, bounds in sorted(slots.items()))


def overlaps(box, other, gap=0):
    return (box[0] < other[2]+gap and box[2] > other[0]-gap
            and box[1] < other[3]+gap and box[3] > other[1]-gap)


def _draw_frame(canvas, box):
    left, top, right, bottom = box
    edge = min(right-left, bottom-top)
    corner = max(1, round(edge*.19))
    stroke = max(1, round(edge/12))
    points = (left+corner, top, right-corner, top, right, top+corner, right, bottom-corner,
              right-corner, bottom, left+corner, bottom, left, bottom-corner, left, top+corner)
    canvas.create_polygon(*points, fill='', outline='#D78D70', width=stroke, tags='payment_missing_slot')


def _shortfall(canvas, missing, bounds, last_slot, occupied, viewport, font, scale):
    from hud_layout import world_transform
    from upgrade_hud import text_width

    text = '×'+str(missing)
    face = (font, -15, 'bold')
    label_width = (text_width(canvas, text, face, scale)+4)*scale
    label_height = 20*scale
    left, top, right, bottom = bounds
    center = (last_slot[1]+last_slot[3])/2
    gap = 6*scale
    candidates = ((right+gap, center-label_height/2),
                  (last_slot[2]-label_width, top-gap-label_height),
                  (left-gap-label_width, center-label_height/2),
                  (last_slot[2]-label_width, bottom+gap))
    for x, y in candidates:
        x = max(viewport[0], min(x, viewport[2]-label_width))
        box = (x, y, x+label_width, y+label_height)
        if (y < viewport[1] or box[3] > viewport[3] or box[2] > viewport[2]
                or any(overlaps(box, other, 3) for other in occupied)):
            continue
        baseline = y+label_height/2
        canvas._hud_card_transform = world_transform(x, baseline, scale)
        canvas.create_text(x+2, baseline+1, text=text, anchor='w', font=face, fill='#493026')
        canvas.create_text(x+1, baseline, text=text, anchor='w',
                           font=face, fill='#F5C8A8', tags='payment_shortfall')
        canvas._hud_card_transform = None
        return box
    return None


def draw_payment_cues(canvas, status, width, height, font, occupied=(), bottom=None):
    from hud_layout import world_scale

    span = status.get('cam_w', 0)
    if span <= 0:
        return ()
    scale = max(1., world_scale(canvas, height))
    viewport = (5, 6, width-5, height-6 if bottom is None else bottom)
    reserved = []
    canvas._hud_card_transform = None
    for row in status.get('payment_cues', ()):
        slots = row.get('slots', ())
        projection = row.get('vertical')
        if not slots or not projection:
            continue
        camera_y, world_height = projection
        pixels_x, pixels_y = width/span, height/world_height
        cam_left = status['cam_min_x']
        boxes = []
        last_missing = None
        for index, left, low, right, high in slots:
            box = ((left-cam_left)*pixels_x, height/2+(camera_y-high)*pixels_y,
                   (right-cam_left)*pixels_x, height/2+(camera_y-low)*pixels_y)
            boxes.append(box)
            if index >= row['price']-row['missing'] and overlaps(box, viewport):
                _draw_frame(canvas, box)
                last_missing = box
        group = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                 max(b[2] for b in boxes), max(b[3] for b in boxes))
        if not overlaps(group, viewport):
            continue
        reserved.append(group)
        label = _shortfall(canvas, row['missing'], group, last_missing or group,
                           (*occupied, *reserved), viewport, font, scale)
        if label:
            reserved.append(label)
    return tuple(reserved)
