"""Draw numbered outlines over the original screenshots at the displayed size."""
from PIL import Image, ImageDraw, ImageFont

from .help_content import asset_directory


def marked_picture(name, figure, bounds=None):
    with Image.open(asset_directory() / (name + '.png')) as source:
        original_size = source.size
        if original_size != tuple(figure['size']):
            raise ValueError('Help screenshot and annotations have different dimensions')
        picture = source.convert('RGB')
    if bounds is not None:
        picture.thumbnail(bounds, Image.Resampling.LANCZOS)
    sx, sy = (display / original for display, original in zip(picture.size, original_size))
    stroke = max(2, min(4, round(picture.width / 280)))
    radius = max(9, min(14, round(picture.width / 58)))
    high, shadow, ink = '#ffcf66', '#2b2030', '#211623'
    try:
        font = ImageFont.truetype('segoeuib.ttf', radius + 3)
    except OSError:
        font = ImageFont.load_default()
    draw = ImageDraw.Draw(picture)
    corners = []
    for box in figure['marks']:
        left, top, right, bottom = (round(coordinate * scale)
                                    for coordinate, scale in zip(box, (sx, sy, sx, sy)))
        draw.rounded_rectangle((left - 1, top - 1, right + 1, bottom + 1),
                               radius=5, outline=shadow, width=stroke + 1)
        draw.rounded_rectangle((left, top, right, bottom), radius=4, outline=high, width=stroke)
        corners.append((left, top))
    for number, (left, top) in enumerate(corners, 1):
        cx = min(picture.width - radius - 2, max(radius + 2, left))
        cy = max(radius + 2, top - radius // 2)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=high, outline=shadow, width=2)
        draw.text((cx, cy), str(number), fill=ink, font=font, anchor='mm')
    return picture
