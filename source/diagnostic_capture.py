"""Explicit, bounded, read-only issue capture. Never attaches or invokes game code."""
from datetime import datetime,timezone
import math,time

def _utc():return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def _wallet_summary(value):
    return {key:value.get(key) for key in ('player','capacity','physical_display','auto_drop','currency')}

def _payment_context(game, runtime, kingdom):
    """Manual capture only: the selected offer, not a nearby building guess."""
    from wallet_audit import CURRENCIES
    rows=[]
    try:
        for index in (0,1):
            player=game.read_ptr(kingdom+0x80+index*8)
            if not player or runtime.class_name(player)!='Player':continue
            native=game.read_ptr(player+0x10)
            if not native:continue
            fields=runtime.fields(player);local=fields.get('hasLocalAuthority')
            if local is None or not game.read_byte(player+local):continue
            targets=[]
            for field,role in (('<selectedPayable>k__BackingField','selected'),('_completingPayable','completing')):
                offset=fields.get(field)
                target=game.read_ptr(player+offset) if offset is not None else 0
                if not target or not game.read_ptr(target+0x10):continue
                identity=game.read_ptr(target+0x10)
                kind=runtime.class_name(target);shape=runtime.fields(target)
                if 'price' not in shape or '_currency' not in shape:continue
                price=game.read_int(target+shape['price']);currency=game.read_int(target+shape['_currency'])
                if not isinstance(price,int) or not 0<=price<=10000:continue
                if not isinstance(currency,int) or not 0<=currency<len(CURRENCIES):continue
                if game.read_ptr(target+0x10)!=identity:continue
                targets.append(dict(role=role,kind=kind,price=price,currency=CURRENCIES[currency]))
            if game.read_ptr(player+0x10)!=native:continue
            if targets:rows.append(dict(player=index+1,targets=targets))
        return dict(status='captured',source='currently_selected_offer',players=rows)
    except Exception:
        return dict(status='unavailable',reason='payment_context_not_ready')


def collect_game_evidence(game):
    """Manual worker only. Dynamic field names, scene validation and no game calls."""
    started=time.perf_counter()
    result={'source':'manual_read_only_capture','captured_at':_utc(),'status':'unavailable'}
    if not getattr(game,'h_process',None):return dict(result,reason='game_not_connected')
    report=getattr(game,'fingerprint_report',None) or getattr(getattr(game,'fingerprint_collector',None),'last_report',None) or {}
    if not report.get('compatibility',{}).get('verified'):
        return dict(result,reason='build_not_verified_for_detailed_reads')
    lock=getattr(game,'_workshop_lock',None)
    if lock is None or not lock.acquire(blocking=False):return dict(result,reason='game_operation_busy')
    try:
        from wallet_audit import read_snapshot,wallet_values
        runtime=getattr(game,'_workshop_runtime',None)
        if runtime is None:
            from workshop_runtime import WorkshopRuntime
            runtime=WorkshopRuntime(game)  # Local reader only; not installed as a gameplay service.
        identity=(getattr(game,'pid',None),getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
        scope=game.scene_identity()
        if not scope:return dict(result,reason='scene_not_ready')
        snapshot=read_snapshot(game,ready=True)
        if snapshot.get('state')!='ready':return dict(result,reason=snapshot.get('reason',snapshot.get('state')))
        result['wallets']=[_wallet_summary(row) for row in snapshot.get('wallets',())[:2]]
        result['wallet_controls']={'native_infinite_money':snapshot.get('native_infinite_money'),
            'evidence':snapshot.get('wallet_evidence'),'entry_rvas':snapshot.get('entry_rvas')}
        result['scene_generation']=identity[2];result['process_generation']=identity[1]
        kingdom=scope[1]
        if runtime.class_name(kingdom)!='Kingdom':return dict(source=result['source'],captured_at=result['captured_at'],status='unavailable',reason='kingdom_type_unverified')
        shape=runtime.fields(kingdom);offset=shape.get('banker')
        result['payment_context']=_payment_context(game,runtime,kingdom)
        if offset is None:
            result['banker']={'status':'unavailable','reason':'banker_field_unavailable'}
        else:
            banker=game.read_ptr(kingdom+offset)
            if not banker:result['banker']={'status':'not_present'}
            elif runtime.class_name(banker)!='Banker':result['banker']={'status':'unavailable','reason':'banker_type_unverified'}
            else:
                native=game.read_ptr(banker+0x10);fields=runtime.fields(banker)
                bank={'status':'ready','payout_limit':None,'stored_coins':None,'held_coins':None,'can_payout':None,'payout_trigger':None}
                for name,key in (('playerMaxCoins','payout_limit'),('_stashedCoins','stored_coins')):
                    if name in fields:
                        value=game.read_int(banker+fields[name])
                        if isinstance(value,int) and 0<=value<=99999999:bank[key]=value
                for name,key in (('_canPayout','can_payout'),('_triggerPayout','payout_trigger')):
                    if name in fields:
                        value=game.read_byte(banker+fields[name])
                        if value in (0,1):bank[key]=bool(value)
                if '_lastPayout' in fields:
                    value=game.read_float(banker+fields['_lastPayout'])
                    bank['last_payout_game_time']=value if isinstance(value,(int,float)) and math.isfinite(value) else None
                if '_wallet' in fields:
                    wallet=game.read_ptr(banker+fields['_wallet'])
                    if wallet and runtime.class_name(wallet)=='Wallet':bank['held_coins']=wallet_values(game,wallet).get('Coins')
                if game.read_ptr(banker+0x10)!=native or not native:return dict(source=result['source'],captured_at=result['captured_at'],status='unavailable',reason='banker_changed_during_capture')
                result['banker']=bank
                for row in result['wallets']:
                    coins=(row.get('currency') or {}).get('Coins');limit=bank['payout_limit']
                    row['at_or_above_banker_payout_limit']=coins>=limit if isinstance(coins,int) and isinstance(limit,int) else None
        if identity!=(getattr(game,'pid',None),getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0)) or game.scene_identity()!=scope:
            return dict(source=result['source'],captured_at=result['captured_at'],status='unavailable',reason='scene_changed_during_capture')
        result.update(status='captured',elapsed_ms=round((time.perf_counter()-started)*1000,3))
        return result
    except Exception as error:
        return dict(source=result['source'],captured_at=result['captured_at'],status='unavailable',reason='read_failed',error_type=type(error).__name__)
    finally:lock.release()
