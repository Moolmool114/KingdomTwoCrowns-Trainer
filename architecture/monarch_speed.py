"""Per-player speed results and read-only feedback snapshots."""
import ctypes as C
import math

from ui_language import tr


PLAYER_STATES={1:'not_present',2:'other_controller',3:'authority_unknown',4:'mount_not_ready',
               5:'speed_unreadable',6:'cache_full',7:'confirmed',8:'write_unconfirmed',9:'observed'}
LOCAL_STATES=frozenset(('mount_not_ready','speed_unreadable','cache_full','confirmed','write_unconfirmed','observed'))


class _Player(C.Structure):
    _fields_=[('status',C.c_int),('walk',C.c_float),('run',C.c_float)]


class _Receipt(C.Structure):
    _fields_=[('active_multiplier',C.c_float),('coop',C.c_int),('rollback',C.c_int),('players',_Player*2)]


def _value(number):
    return round(number,5) if math.isfinite(number) and number>0 else None


def _decode(receipt):
    players=[]
    for index,row in enumerate(receipt.players,1):
        state=PLAYER_STATES.get(row.status,'unknown')
        if index==2 and receipt.coop==0 and state=='other_controller':state='inactive_slot'
        control='local' if state in LOCAL_STATES else 'other_end' if state=='other_controller' else None
        players.append(dict(player=index,state=state,control=control,walk=_value(row.walk),run=_value(row.run)))
    return dict(source='local_native_speed_readback',active_multiplier=_value(receipt.active_multiplier),
                coop_enabled=bool(receipt.coop) if receipt.coop in (0,1) else None,
                restored=bool(receipt.rollback) if receipt.rollback in (0,1) else None,
                players=players,remote_acknowledged=None)


def apply_speed(core,multiplier):
    requested=_value(float(multiplier))
    if not core.Core_IsAttached():
        return dict(source='no_active_connection',requested=requested,accepted=False,players=[])
    command=getattr(core,'Core_SetMonarchSpeedWithEvidence',None)
    if not command:
        legacy=getattr(core,'Core_SetMonarchSpeed',None)
        return dict(source='legacy_core_no_player_evidence',requested=requested,
                    accepted=bool(legacy and legacy(C.c_float(multiplier))),players=[])
    command.argtypes=[C.c_float,C.POINTER(_Receipt)]
    command.restype=C.c_int
    receipt=_Receipt()
    applied=bool(command(C.c_float(multiplier),C.byref(receipt)))
    return dict(_decode(receipt),requested=requested,accepted=applied)


def collect_speed_evidence(game):
    if not getattr(game,'h_process',None):return dict(status='unavailable',reason='game_not_connected')
    report=getattr(game,'fingerprint_report',None) or {}
    if not (report.get('compatibility') or {}).get('verified'):
        return dict(status='unavailable',reason='build_not_verified')
    def scope():return getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0),game.h_process
    before=scope()
    read=getattr(game.core,'Core_ReadMonarchSpeedEvidence',None)
    if not read:return dict(status='unavailable',reason='core_has_no_speed_evidence')
    read.argtypes=[C.POINTER(_Receipt)]
    read.restype=C.c_int
    receipt=_Receipt()
    if not read(C.byref(receipt)):return dict(status='unavailable',reason='scene_not_ready')
    if scope()!=before:return dict(status='unavailable',reason='scene_changed_during_capture')
    return dict(_decode(receipt),status='captured',process_generation=before[0],scene_generation=before[1])


def confirmed_players(result):
    return '/'.join(f'P{row["player"]}' for row in result.get('players',()) if row['state']=='confirmed')


def coop_feedback(result):
    players=result.get('players',()) if result else ()
    if not result or not (result.get('coop_enabled') or any(row['player']==2 and row.get('control')=='local' for row in players)):
        return ''
    parts=[]
    for row in players:
        key={'confirmed':'已读回','other_controller':'请在另一端设置',
             'not_present':'尚未加入','mount_not_ready':'坐骑待就绪'}.get(row['state'],'待确认')
        if row['state']=='confirmed' and result.get('accepted') is False:
            key='已恢复原设置' if result.get('restored') is True else '待确认'
        parts.append(f'P{row["player"]} {tr(key)}')
    return ' · '.join(parts)
