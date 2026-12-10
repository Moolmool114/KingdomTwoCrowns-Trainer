"""Shared, conservative shop identity and stock reads for map and purchases."""
import struct
SHOP_NAMES={'bow':'弓','hammer':'锤','scythe':'农具','bread':'面包'}
COMMERCE_NAMES={**SHOP_NAMES, 'pike':'长矛', 'ninja':'忍者装备', 'javelin':'投枪',
                'shield':'骑士旗帜', 'iron_sword':'铁剑', 'barrel':'投石车油桶'}
SIDED_COMMERCE_ROLES={7:'ninja',8:'ninja',9:'pike',10:'pike',16:'javelin'}
SHOP_COLORS={'bow':'#7DD3FC','hammer':'#F5C86A','scythe':'#B8F18A','bread':'#FFB7D2'}

def prefab_name(game,obj):
    native=game.read_ptr(obj+0x10) if obj else 0
    go=game.read_ptr(native+0x20) if native else 0
    pointer=game.read_ptr(go+0x50) if go else 0
    data=game.read_mem(pointer,128) if pointer else b''
    return data.split(b'\0')[0].decode('utf-8',errors='replace') if data else ''

def shop_role(prefab, item_name='', item_class=''):
    text=(' '+prefab+' '+item_name+' '+item_class+' ').lower()
    for role, tags in (
        ('bread',('bread','bakery','bakeshop','cake')),
        ('scythe',('scythe','sickle','farmshop','farmer shop','toolfarmer','farmer')),
        ('bow',('archer','bowshop','bow shop','toolbow','tool bow')),
        ('hammer',('worker','hammer','toolworker'))):
        if any(tag in text for tag in tags):return role
    return None

def shop_items(game,runtime,obj,objects):
    """Shop stock is a Droppable[], not a map-site array; bound every read."""
    kind=runtime.class_name(obj) if hasattr(runtime,'class_name') else ''
    if kind.endswith('[]'):
        count=game.read_int(obj+0x18)
        if not 0<=count<=128:return None
        if not count:return []
        raw=game.read_mem(obj+0x20,count*8)
        if raw is None or len(raw)!=count*8:return None
        return [p for p, in struct.iter_unpack('<Q',raw) if p]
    return objects(runtime,obj)


def item_picked_up(game,runtime,item):
    """Droppable._pickedUp is HagletValue<bool>, not a boolean or pointer byte."""
    shape=runtime.fields(item)
    if '_pickedUp' in shape:
        wrapper=game.read_ptr(item+shape['_pickedUp'])
        # Current game instantiates the nested HagletValue.Bool subclass;
        # older builds may retain the generic HagletValue<bool> directly.
        if not wrapper or runtime.class_name(wrapper) not in ('HagletValue`1','Bool'):return None
        offset=runtime.fields(wrapper).get('_value')
        if offset is None:return None
        return bool(game.read_byte(wrapper+offset))
    for key in ('pickedUp','<pickedUp>k__BackingField'):
        if key in shape:return bool(game.read_byte(item+shape[key]))
    return None


def shop_stock(game,runtime,obj,objects,scene=None,identity=None):
    fields=runtime.fields(obj)
    if '_items' not in fields:return None
    items=shop_items(game,runtime,game.read_ptr(obj+fields['_items']),objects)
    if items is None:return None
    count=0
    for item in dict.fromkeys(items):
        if not item or not game.read_ptr(item+0x10):continue
        if identity is not None:
            site=identity(item)
            if not site or (scene is not None and site[1]!=scene):continue
        picked=item_picked_up(game,runtime,item)
        if picked is None:return None
        if not picked:count+=1
    return count
