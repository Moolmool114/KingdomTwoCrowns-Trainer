"""Read-only wall history. Native destruction is authoritative, not a missing object."""
import math
import struct
import time


WALL_FIELDS = (('bonusHitPointsMultiplier', '<f'), ('level', '<i'),
               ('_damageable', '<Q'), ('destructionHandled', '<B'))


def read_wall_fields(reader, obj, klass):
    layouts = reader._wall_hud_layouts
    if klass not in layouts:
        try:
            fields = reader._get_workshop_runtime().fields(obj)
            offsets = tuple(fields[name] for name, _ in WALL_FIELDS)
        except (KeyError, AttributeError, RuntimeError, ValueError, OSError, struct.error):
            return None
        if not all(0x20 <= offset < 0x400 for offset in offsets):
            return None
        start = min(offsets)
        length = max(offset+struct.calcsize(fmt) for offset, (_, fmt) in zip(offsets, WALL_FIELDS))-start
        layouts[klass] = start, length, tuple(offset-start for offset in offsets)
    start, length, offsets = layouts[klass]
    data = reader.read_mem(obj+start, length)
    if not data or len(data) != length:
        return None
    multiplier,level,damage,destroyed = (struct.unpack_from(fmt,data,offset)[0]
                                       for offset, (_,fmt) in zip(offsets,WALL_FIELDS))
    if not 0 <= level <= 16 or destroyed not in (0,1) or not (math.isfinite(multiplier) and multiplier >= 0):
        return None
    return multiplier, level, damage, bool(destroyed)


def read_wall_hp(reader, damage):
    config = reader.read_mem(damage+0x58,8) if damage else None
    value = reader.read_mem(damage+0x104,4) if damage else None
    if not config or len(config)!=8 or config[0]!=1 or not value or len(value)!=4:
        return None
    initial = struct.unpack_from('<i',config,4)[0]
    hp = struct.unpack('<i',value)[0]
    return (max(0,hp),initial) if 0 < initial <= 1_000_000 and -1_000_000 <= hp <= 1_000_000 else None


def wall_maximum(hp, initial, multiplier, blessing, previous_peak):
    if blessing is True and 1 <= multiplier < 10:
        return max(hp,round(initial*multiplier))
    if blessing is False:
        return max(hp,initial)
    return max(hp,initial,previous_peak)


def worker_blessing_active(reader, process, scene, game, now):
    identity = getattr(reader, '_save_identity_reader', None)
    campaign = getattr(identity, 'campaign', 0)
    if not campaign or not identity.latest or identity.process != process:
        return None
    scope = process,scene,campaign
    cached = getattr(reader, '_wall_worker_blessing', None)
    if cached and cached[0] == scope and now-cached[1] < .5:
        return cached[2]
    from advisor_reader import number
    from campaign_reader import read_deity_status
    try:
        runtime = reader._get_workshop_runtime()
        island = number(reader,runtime,campaign,'currentLand')
        state = read_deity_status(reader,runtime,campaign,1) if island==reader.read_int(game+0x78) else None
    except (KeyError, AttributeError, RuntimeError, TypeError, ValueError, OSError, struct.error):
        state = None
    active = state==2 if state is not None else None
    reader._wall_worker_blessing = scope,now,active
    return active


def breach_transition(previous, current, now=None):
    """DestroyWall can unregister before marking destruction and need not reach zero HP."""
    if (not previous or not previous.get('_breach_armed', previous.get('intact'))
            or previous.get('_breach_consumed') or not current.get('destroyed')):
        return None
    if current.get('lvl', previous['lvl']) > previous['lvl']:
        return None
    for key in ('damageable','class'):
        if key in current and key in previous and current[key] != previous[key]:
            return None
    if ('native' in current and 'native' in previous and current['native'] not in (0,previous['native'])):
        return None
    result = {k: previous.get(k) for k in ('side', 'name', 'x', 'lvl')}
    result['time'] = time.time() if now is None else now
    return result


def track_wall(previous, current, monotonic=None, now=None):
    """Preserve the last live identity briefly across zero-HP/unregister races."""
    stamp=time.monotonic() if monotonic is None else monotonic
    record=dict(current)
    same=(bool(previous) and previous.get('lvl')==record.get('lvl')
          and all(record.get(k)==previous.get(k) for k in ('damageable','class'))
          and record.get('native') in (0,previous.get('native')))
    armed=same and previous.get('_breach_armed',previous.get('intact',False))
    last_live=previous.get('_last_intact',stamp) if same else stamp
    eligible=dict(previous,_breach_armed=armed and stamp-last_live<=2.0)
    alert=breach_transition(eligible,record,now)
    if record.get('intact') and not record.get('destroyed'):
        record.update(_breach_armed=True,_last_intact=stamp,_breach_consumed=False)
    else:
        record.update(_breach_armed=bool(armed and stamp-last_live<=2.0 and not alert),
            _last_intact=last_live,_breach_consumed=bool(alert or (same and previous.get('_breach_consumed'))))
    return record,alert


def frontline_walls(records, *, identities=None):
    """Select surviving defenses by world position, independent of collection order."""
    result = {}
    for side, choose in (('左侧', min), ('右侧', max)):
        candidates = [r for r in records if r.get('side') == side and r.get('intact')
                      and r.get('lvl', 0) > 0 and r.get('x') is not None]
        if candidates:
            wall = choose(candidates, key=lambda r: r['x'])
            result[side] = {k: wall.get(k) for k in ('x', 'hp', 'peak_max_hp', 'lvl')}
            if identities is not None:
                identities[side] = wall['native'], wall['class']
    return result
