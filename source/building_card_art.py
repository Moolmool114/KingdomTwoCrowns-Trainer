"""Shared pixel art for building information cards and their previews."""
from PIL import Image, ImageTk


ICONS = {
    'up': (
        '....oo....', '...ohho...', '..ohddho..', '.ohd..dho.', 'ohd.oo.dho',
        'od.ohho.do', '..ohddho..', '.ohd..dho.', 'ohd....dho', 'od......do',
    ),
    'coin': (
        '..oooooo..', '.ohhhhhdo.', 'ohdddddldo', 'ohdhhddldo', 'ohdhdddldo',
        'ohdhdddldo', 'ohdhhddldo', 'odlllllldo', '.oddddddo.', '..oooooo..',
    ),
    'gem': (
        '...oooo...', '..ohhhdo..', '.ohdhhddo.', 'ohddhddldo', 'ohddhddldo',
        '.odddddlo.', '..odhllo..', '...odlo...', '....oo....',
    ),
    'hermit': (
        '...oooo...', '..ohhhdo..', '.ohddlddo.', '.ohlslddo.', 'ohlsasldlo',
        'odlssldllo', 'oddddddllo', '.odhhddlo.', '.odddlllo.', 'oooooooooo',
    ),
    'work': (
        '...ooooo..', '..ohhhldo.', '.ohddddldo', '.ooooooddo', '.....oloo.',
        '....ohlo..', '...ohlo...', '..ohlo....', '.ohlo.....', '.ooo......',
    ),
    'gate': (
        '...oooo...', '..ohhdlo..', '..oh.dlo..', '..oh.dlo..', '.ooooooool',
        'ohddddddlo', 'ohddooldlo', 'ohddooldlo', 'odddddddlo', 'oooooooooo',
    ),
}
ICON_PALETTES = {
    'up': ('#211a10', '#ffe2a3', '#e6af4e', '#a17135'),
    'coin': ('#382419', '#ffe39a', '#efb854', '#ab743b'),
    'gem': ('#211e32', '#d4f6ff', '#80d7df', '#467b9f'),
    'hermit': ('#272032', '#edd6fb', '#ad8fc4', '#765982'),
    'work': ('#2d2016', '#ffe3a1', '#dea664', '#986349'),
    'gate': ('#202535', '#e1edf9', '#a2bbd7', '#61778c'),
}


def draw_icon(canvas, x, y, key, size=20):
    art = ICONS.get(key)
    if art is None:
        return
    cache = getattr(canvas, '_building_icons', None)
    if cache is None:
        cache = canvas._building_icons = {}
    identity = key, size
    if identity not in cache:
        palette = dict(zip('ohdl', ICON_PALETTES[key]))
        palette.update(s='#efc5a4', a='#292235')
        pixels = Image.new('RGBA', (len(art[0]), len(art)))
        for row_index, row in enumerate(art):
            for col_index, shade in enumerate(row):
                if shade in palette:
                    color = palette[shade]
                    pixels.putpixel((col_index,row_index),
                                    tuple(bytes.fromhex(color[1:])) + (255,))
        ratio = size / max(pixels.size)
        dimensions = tuple(max(1,round(length * ratio)) for length in pixels.size)
        resized = pixels.resize(dimensions, Image.Resampling.NEAREST)
        cache[identity] = ImageTk.PhotoImage(resized, master=canvas)
        if len(cache)>96:
            cache.pop(next(iter(cache)))
    canvas.create_image(x,y,anchor='w',image=cache[identity],tags=('building_card_icon', key))
