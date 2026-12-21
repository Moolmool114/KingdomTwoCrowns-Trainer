"""Reviewed wall card icon strip. Values are at-wall / assigned."""
from functools import lru_cache
from PIL import Image
import cwmodel as ImageTk

ROLES=(('archers','crew_bow'),('pikemen','crew_pike'),('leaders','crew_guard'))
PHARAOH_ROLES=(ROLES[0],('javelin_throwers','crew_javelin'),ROLES[2])
ICONS={
    'crew_bow':('...oo....','..olho...','.olh.o...','olh..o...','ol..o....','oh.d...o.','.od...olo','.....olo.','......o..'),
    'crew_pike':('......ohl','.....ohl.','....ohl..','....od...','...od....','..od.....','.od......','od.......','o........'),
    'crew_javelin':('......o..','.....oho.','....ohlo.','.....lo..','....odo..','.o.odo...','ododo....','.doh.....','..o......'),
    'crew_guard':('..ooooo..','.olllhoo.','ollhdddoo','oldooddho','oldhddhho','.oldddoo.','..ooooo..','....o....'),
}
COLORS={
    'crew_bow':('#172c35','#d5eff8','#88c7df','#4c8da9'),
    'crew_pike':('#26342d','#e1edd1','#a8cb9b','#6e9879'),
    'crew_javelin':('#3e2c22','#fff0c2','#f2c579','#a47646'),
    'crew_guard':('#352a41','#efe0ff','#caadda','#9576a8'),
}
TONES={'crew_heading':'#c8bda7','crew_bow':'#b9dbe7','crew_pike':'#bbd7ae','crew_javelin':'#f6d690','crew_guard':'#d8c1e8'}
PARCHMENT={'crew_heading':'#43392f','crew_bow':'#204a60','crew_pike':'#335a39','crew_javelin':'#7d481f','crew_guard':'#573967'}


def values(record):
    def number(value):
        return str(value) if type(value) is int and value>=0 else '—'
    roles=PHARAOH_ROLES if 'javelin_throwers' in record else ROLES
    return tuple((kind,number(record.get('near_'+name))+'/'+number(record.get(name))) for name,kind in roles)


@lru_cache(maxsize=36)
def sprite(kind,size):
    rows=ICONS[kind];colors=dict(zip('olhd',COLORS[kind]))
    image=Image.new('RGBA',(len(rows[0]),len(rows)))
    image.putdata([tuple(bytes.fromhex(colors[char][1:]))+(255,) if char in colors else (0,0,0,0)
                   for line in rows for char in line])
    return image.resize((size,size),Image.Resampling.NEAREST)


def draw_icon(canvas,x,y,kind,size):
    photos=getattr(canvas,'_wall_crew_photos',None)
    if photos is None:photos=canvas._wall_crew_photos={}
    key=(kind,size)
    if key not in photos:
        if len(photos)>=36:photos.pop(next(iter(photos)))
        photos[key]=ImageTk.PhotoImage(sprite(kind,size),master=canvas)
    canvas.create_image(x,y,image=photos[key],anchor='w',tags='building_card_garrison_icon')
