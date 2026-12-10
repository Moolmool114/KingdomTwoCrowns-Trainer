"""Hand-drawn pixel sprites for the terrain cards and their native previews."""
from PIL import Image, ImageTk


ICONS = {
    'up': (
        '...............', '......ooo......', '.....ohdlo.....',
        '....ohdddlo....', '...ohddoddlo...', '..ohddo.odddo..',
        '..oddo...ollo..', '...oo.ooo.oo...', '.....ohdlo.....',
        '....ohdddlo....', '...ohddoddlo...', '..ohddo.odddo..',
        '..oddo...ollo..', '...oo.....oo...', '...............',
    ),
    'coin': (
        '...............', '.....ooooo.....', '...oohhhhdoo...',
        '..ohhddddddlo..', '..ohdoooooolo..', '.ohdoldddhdllo.',
        '.ohdoldodhdolo.', '.ohdoldoddoolo.', '.oddoohdhodolo.',
        '.odloldhddlolo.', '..odloooooolo..', '..odddllllllo..',
        '...oollllloo...', '.....ooooo.....', '...............',
    ),
    'gem': (
        '...............', '...............', '....ooooooo....',
        '...ohhhdhdlo...', '..ohhhhdhddlo..', '.ohhhdddddddlo.',
        '.oddooooooodlo.', '..odlldhddllo..', '...odldhdllo...',
        '....oddhdlo....', '.....odddo.....', '......odo......',
        '.......o.......', '...............', '...............',
    ),
    'hermit': (
        '...............', '.....oooo......', '....ohhhdo.....',
        '...ohddhdlo....', '...ohdldddlo...', '..ohdlssddllo..',
        '..ohdlsasddlo..', '..ohdlsssddlo..', '...odllllllo...',
        '..oohdlllodo...', '.oohldolooolo..', '.ohhdlo.dlddo..',
        '.oddhddodddllo.', '.ooooooooooooo.', '...............',
    ),
    'work': (
        '...............', '.......ooo.....', '......ohhdoo...',
        '.....ohhhddlo..', '....ohdhddddlo.', '....olddddddlo.',
        '.....ollllllo..', '......ooooolo..', '.....osso.oo...',
        '....osso.......', '...osso........', '..osso.........',
        '.osso..........', '.olo...........', '..o............',
    ),
    'gate': (
        '...............', '.....ooooo.....', '....ohdddlo....',
        '...ohdoo.dlo...', '...ohlo..olo...', '...ohlo..olo...',
        '..ooooooooooo..', '..ohhhhhddllo..', '..ohddddddllo..',
        '..ohddssddllo..', '..odddslddllo..', '..odddloddllo..',
        '..odllllllloo..', '..ooooooooooo..', '...............',
    ),
    'shield': (
        '...............', '..ooooooooooo..', '..ohhhhdhhdlo..',
        '..ohdddddddlo..', '..ohddhddldlo..', '..ohhhhldddlo..',
        '..ohddhlldllo..', '..odddhldlllo..', '...odddddllo...',
        '...oddddlllo...', '....odddllo....', '.....odllo.....',
        '......olo......', '.......o.......', '...............',
    ),
    'shortfall': (
        '...............', '...............', '..oo.......oo..',
        '.ohdo.....odho.', '..ohdo...odlo..', '...ohdo.odlo...',
        '....ohdodlo....', '.....odddo.....', '....odlodlo....',
        '...odlo.odlo...', '..odlo...odlo..', '.odlo.....odlo.',
        '..oo.......oo..', '...............', '...............',
    ),
}
ICON_PALETTES = {
    'up': ('#241910', '#fce2a9', '#d5a159', '#986132'),
    'coin': ('#382319', '#ffe5a2', '#dfae54', '#a5672d'),
    'gem': ('#202133', '#def7ef', '#83cdc7', '#427480'),
    'hermit': ('#221c2a', '#d8bbe6', '#ae8dc3', '#735a87'),
    'work': ('#251f1b', '#e9e2cf', '#ada8a3', '#656169'),
    'gate': ('#1d232a', '#dce5e7', '#a0adb5', '#656e85'),
    'shield': ('#1b1d1e', '#edf0df', '#adb5af', '#626d69'),
    'shortfall': ('#391b16', '#f8c0a0', '#e7856d', '#ae554a'),
}
ACCENTS = {'hermit': {'s': '#eac8a7', 'a': '#372637'}, 'work': {'s': '#bd8a54'}, 'gate': {'s': '#454a59'}}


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
        palette.update(ACCENTS.get(key, {}))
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
