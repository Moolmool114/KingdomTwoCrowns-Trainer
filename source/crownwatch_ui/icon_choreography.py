"""Small, clipped gestures for Crownwatch's existing icon art."""
import math

from PIL import Image, ImageDraw

from .detail_widgets import ease_in_out, mix
from .icon_scores import Mark, NEUTRAL, Part, SCORES


RAMP = .34


def rhythm(t):
    """Angular distance and normalized velocity, with a long approach and brake."""
    if t > 1 - RAMP:
        distance, velocity = rhythm(1 - t)
        return 1 - distance, velocity
    if t < RAMP:
        angle = math.pi * t / RAMP
        distance = .5 * (t - RAMP * math.sin(angle) / math.pi)
        return distance / (1 - RAMP), .5 * (1 - math.cos(angle))
    return (t - RAMP / 2) / (1 - RAMP), 1.


def posed(sprite, bounds, shift_x, shift_y, degrees, scale_x, scale_y):
    width, height = sprite.size
    left, top, right, bottom = bounds
    center_x, center_y = (left + right) / 2, (top + bottom) / 2
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    body_width, body_height = (right - left) * scale_x, (bottom - top) * scale_y
    fit = min(1., (width - 2 * abs(shift_x)) / (abs(c) * body_width + abs(s) * body_height),
              (height - 2 * abs(shift_y)) / (abs(s) * body_width + abs(c) * body_height))
    scale_x, scale_y = scale_x * fit, scale_y * fit
    xx, xy, yx, yy = c / scale_x, s / scale_x, -s / scale_y, c / scale_y
    cx, cy = center_x + shift_x, center_y + shift_y
    matrix = (xx, xy, center_x - xx * cx - xy * cy, yx, yy, center_y - yx * cx - yy * cy)
    return sprite.transform(sprite.size, Image.Transform.AFFINE, matrix, Image.Resampling.BICUBIC)


def pose_at(poses, t):
    for (start, before), (end, after) in zip(poses, poses[1:]):
        if t<=end:
            weight = ease_in_out((t-start)/(end-start))
            return tuple(a+(b-a)*weight for a,b in zip(before,after))
    return poses[-1][1]


def point_at(points, t):
    step = t*(len(points)-1)
    index = min(len(points)-2,int(step))
    return tuple(a+(b-a)*(step-index) for a,b in zip(points[index],points[index+1]))


def paint_mark(draw, mark, t, color, scale):
    fraction = (t-mark.start)/(mark.end-mark.start)
    q = ease_in_out(fraction)
    alpha = round(245*math.sin(math.pi*fraction)**.72)
    ink = (*color,alpha)
    width,height = scale

    def pixel(point):
        return round(point[0]*width),round(point[1]*height)

    if mark.kind=='stroke':
        tail = max(0.,q-.35)
        draw.line([pixel(point_at(mark.points,tail+(q-tail)*i/4)) for i in range(5)],fill=ink)
    elif mark.kind=='dot':
        x,y = pixel(point_at(mark.points,q))
        draw.point((x,y),fill=ink)
        draw.point(((x-1,y),(x+1,y),(x,y-1),(x,y+1)),fill=(*color,alpha//2))
    elif mark.kind=='ring':
        center,inner,outer = mark.points
        x,y = pixel(center)
        radius = max(1,round((inner+(outer-inner)*q)*min(width,height)))
        draw.ellipse((x-radius,y-radius,x+radius,y+radius),outline=ink)
    else:
        center,*tips = mark.points
        for tip in tips:
            start = point_at((center,tip),q*.68)
            end = point_at((center,tip),.31+.69*q)
            draw.line((*pixel(start),*pixel(end)),fill=ink)


def play_score(sprite, bounds, score, accent, t):
    if t<=0. or t>=1.:
        return sprite
    art = sprite.copy()
    left,top,right,bottom = bounds
    part_scale = (right-left)/16,(bottom-top)/16
    layers = []
    for cue in score:
        if not isinstance(cue,Part):
            continue
        move = pose_at(cue.poses,t)
        if move==NEUTRAL:
            continue
        x0,y0,x1,y1 = cue.box
        sx,sy = part_scale
        box = (round(left+x0*sx),round(top+y0*sy),round(left+x1*sx),round(top+y1*sy))
        if box[2]<=box[0] or box[3]<=box[1]:
            continue
        layer = Image.new('RGBA',sprite.size)
        layer.paste(sprite.crop(box),box[:2])
        dx,dy,turn,stretch_x,stretch_y = move
        art.paste((0,0,0,0),box)
        layers.append(posed(layer,box,dx*sx,dy*sy,turn,stretch_x,stretch_y))
    for layer in layers:
        art.alpha_composite(layer)
    marks = [cue for cue in score if isinstance(cue,Mark) and cue.start<t<cue.end]
    if marks:
        light = Image.new('RGBA',sprite.size)
        draw = ImageDraw.Draw(light)
        color = tuple(bytes.fromhex(mix(accent,'#fff5dc',.64)[1:]))
        scale = tuple((size-1)/16 for size in sprite.size)
        for mark in marks:
            paint_mark(draw,mark,t,color,scale)
        art.alpha_composite(light)
    return art


def radar_sprite(size, accent, phase, velocity, closing, t):
    """Periodic sweep with a separate reverse-and-park gesture."""
    width, height = size
    scale = 3
    art = Image.new('RGBA', (width * scale, height * scale))
    draw = ImageDraw.Draw(art)
    center_x, center_y = (width * scale - 1) / 2, (height * scale - 1) / 2
    fold = ease_in_out(max(0., (t - .56) / .44)) if closing else 0.
    radius = (min(width, height) * scale - 2) * (.5 - .25 * fold)

    def circle(part):
        r = part * radius
        return center_x - r, center_y - r, center_x + r, center_y + r

    heading = -36 + 360 * (phase % 1.)
    angle = math.radians(heading)
    rim = mix(accent, '#fff4f6', .60)
    background = mix('#171322', accent, .18)
    line = mix(accent, '#fff6ef', .90)
    width_of_tail = (31 + 67 * velocity) * (1 - .68 * fold)
    side = 1 if closing else -1
    draw.ellipse(circle(1), fill=background, outline=rim, width=4)
    draw.ellipse(circle(.61), outline=mix(background, accent, .65), width=2)
    for fraction, warmth in ((1., .36), (.44, .69)):
        other = heading + side * width_of_tail * fraction
        draw.pieslice(circle(.83), min(other, heading), max(other, heading),
                      fill=mix(background, accent, warmth))
    end_x = center_x + math.cos(angle) * radius * .83
    end_y = center_y + math.sin(angle) * radius * .83
    draw.line((center_x, center_y, end_x, end_y), fill=line, width=4)
    draw.ellipse(circle(.14), fill=rim)
    age = ((heading - 153) * (-1 if closing else 1)) % 360
    echo = ease_in_out(max(0., min(1., age / 16, (80 - age) / 64)))
    x = center_x - radius * (.59 - .29 * fold)
    y = center_y + radius * (.31 - .14 * fold)
    reach = (2.3 + 2.3 * echo) * (1 - .45 * fold)
    draw.ellipse((x - reach, y - reach, x + reach, y + reach), fill=mix(accent, '#fff4f6', .15 + .8 * echo))
    return art.resize(size, Image.Resampling.LANCZOS)


def ring_sprite(size, accent, phase, closing):
    art = Image.new('RGBA', size)
    d = ImageDraw.Draw(art)
    width, height = size
    x, y = width // 2, height // 2
    beat = math.sin(math.pi * phase) ** 2
    r = round(4 + 1.2 * beat)
    bounds = (x - r, y - r, x + r, y + r)
    base = mix('#162033', accent, .59)
    d.ellipse(bounds, outline=base)
    heading = -90 + 360 * phase * (-1 if closing else 1)
    d.arc(bounds, heading - 44, heading + 44, fill=mix(base, '#ffffff', .57 * beat), width=1)
    core = round((1 - phase) * 2) if closing else round(1 + 1.2 * beat)
    if core:
        d.ellipse((x - core, y - core, x + core - 1, y + core - 1), fill=accent)
    return art


def key_glint(sprite, bounds, accent, phase, beat):
    left, top, right, bottom = bounds
    x = round(left + 2 + (right - left - 5) * phase)
    overlay = Image.new('RGBA', sprite.size)
    d = ImageDraw.Draw(overlay)
    red, green, blue = tuple(bytes.fromhex(mix(accent, '#fff5dd', .66)[1:]))
    ink = (red, green, blue, round(242 * beat))
    for y in (top, bottom - 1):
        d.line((max(left + 2, x - 3), y, min(right - 3, x + 3), y), fill=ink)
    return Image.alpha_composite(sprite, overlay)


def gesture(sprite, bounds, motif, accent, mode, t, phase, velocity):
    closing = mode == 'off'
    if motif == 'radar':
        return radar_sprite(sprite.size, accent, phase, velocity, closing, t)
    step = phase % 1.
    if motif == 'ring':
        return ring_sprite(sprite.size, accent, step, closing)
    if motif == 'badge':
        beat = .5 - .5 * math.cos(math.tau * step)
        return key_glint(sprite, bounds, accent, 1 - step if closing else step, beat)
    return play_score(sprite,bounds,SCORES[motif],accent,1-step if closing else step)
