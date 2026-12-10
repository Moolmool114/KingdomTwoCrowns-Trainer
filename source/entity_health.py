"""Read Damageable health mode and death separately (verified game 2.4.3 layout).

Most citizens use damage events rather than numerical HP. Zero HP does not mean
dead for them. Two bounded read-only blocks replace isolated HP-only reads.
"""
import struct


def damage_health(reader,damage):
    unknown=dict(health_known=False,uses_hit_points=None,alive=None,hp=0,max_hp=0)
    if not damage:return unknown
    config=reader.read_mem(damage+0x58,8)
    state=reader.read_mem(damage+0x100,10)
    if not config or len(config)!=8 or not state or len(state)!=10:return unknown
    if config[0] not in (0,1) or state[9] not in (0,1):return unknown
    use_hp=bool(config[0]);dead=bool(state[9])
    unknown.update(uses_hit_points=use_hp,alive=not dead)
    hp=struct.unpack_from('<i',state,4)[0]
    maximum=struct.unpack_from('<i',config,4)[0]
    if maximum<0:return unknown
    return dict(health_known=not use_hp or max(maximum,hp)>0,uses_hit_points=use_hp,
                alive=not dead,hp=max(0,hp),max_hp=max(0,maximum,hp))


def health_mode(row):
    if row.get('metric')=='weapon_uses':return 'weapon_uses'
    if not row.get('health_known',True):return 'unknown'
    return 'hp' if row.get('uses_hit_points',True) else 'alive'


def bar_label(name, count, hp, maximum, coins=0, *, mode='hp', uses_known=True):
    tag = f'[{name} ×{count}]' if count > 1 else f'[{name}]'
    if mode == 'weapon_uses':
        value = f'余{hp}/{maximum}次' if uses_known else '余—次'
    elif mode == 'unknown':
        value = '—/—'
    elif mode == 'alive':
        value = f'{count}/{count}'
    else:
        value = f'{hp}/{maximum}'
    wallet = f' (持币:{coins})' if coins > 0 else ''
    return f'{tag} {value}{wallet}'


def cluster_health(cluster,items):
    cluster['tax_due']=any(item.get('tax_due',False) for item in items)
    count, name, coins = len(items), cluster['name'], cluster.get('coins',0)
    if items and all(item.get('metric')=='weapon_uses' for item in items):
        known=all(item.get('weapon_uses_known',False) for item in items)
        hp=sum(item['hp'] for item in items);maximum=sum(item['max_hp'] for item in items)
        label=bar_label(name,count,hp,maximum,coins,mode='weapon_uses',uses_known=known)
        cluster.update(label=label,hp=hp,max_hp=max(1,maximum),metric='weapon_uses')
        return cluster
    modes={health_mode(item) for item in items}
    if modes=={'hp'}:return cluster
    if 'unknown' in modes:
        label=bar_label(name,count,0,1,coins,mode='unknown')
        cluster.update(label=label,hp=0,max_hp=1,display_ratio=0.)
        return cluster
    # Keep the original HUD's one-unit-per-citizen presentation for NPCs that
    # do not use numerical HP. This is display normalization only; the real
    # damage/death flags above remain untouched and determine visibility.
    label=bar_label(name,count,count,count,coins,mode='alive')
    cluster.update(label=label,hp=count,max_hp=count)
    return cluster
