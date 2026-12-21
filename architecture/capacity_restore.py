"""User-requested capacity exit: conserve coins in this island's real treasury."""
import ctypes as C
from workshop_runtime import WorkshopUnavailable


def wallet_scope(game):
    try:scene=game.scene_identity()
    except (OSError,RuntimeError):scene=None
    return (game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0),
            getattr(game,'_feature_epoch',0),scene)


def wallet_totals(game,wallet):
    import struct
    def read(at,size):
        value=game.read_mem(at,size)
        if value is None or len(value)!=size:raise WorkshopUnavailable('钱袋余额尚未就绪')
        return value
    def ptr(at):return struct.unpack('<Q',read(at,8))[0]
    amounts=ptr(wallet+0x60);mapping=ptr(amounts+0x30) if amounts else 0
    if not mapping:raise WorkshopUnavailable('钱袋余额尚未就绪')
    header=read(mapping+0x18,12);entries,count=struct.unpack('<Qi',header)
    if not 0<=count<=128 or (count and not entries):raise WorkshopUnavailable('钱袋余额尚未就绪')
    rows=read(entries+0x20,count*16) if count else b'';total=coins=gems=0
    for i in range(count):
        hashed,_,kind,value=struct.unpack_from('<4i',rows,i*16)
        if hashed<0:continue
        if value<0:raise WorkshopUnavailable('钱袋余额尚未就绪')
        total+=value
        if kind==0:coins+=value
        elif kind==1:gems+=value
    return total,coins,gems


def close_capacity(game):
    """Caller serializes this with grants/treasury work using _workshop_lock."""
    if not game.core.Core_GetCheat(26):return {'stored':0}
    if not game.is_gameplay_ready():raise WorkshopUnavailable('请进入地图后关闭容量无限')
    runtime=game._get_workshop_runtime();runtime.refresh_scene()
    original=game.core.Core_GetWalletCapacityOriginal
    original.argtypes=[C.c_uint64];original.restype=C.c_int
    managers=game.get_managers_inst();kingdom=game.read_ptr(managers+0x58)
    coop_offset=runtime.fields(managers).get('COOP_ENABLED')
    statics=game.read_ptr(game.read_ptr(managers)+0xB8)
    coop=game.read_mem(statics+coop_offset,1) if statics and isinstance(coop_offset,int) else None
    if coop not in (b'\0',b'\1'):raise WorkshopUnavailable('玩家状态尚未就绪，容量仍开启')
    first=game.read_ptr(kingdom+0x80)
    solo_first=coop==b'\0' and first and game.read_byte(first+0x220)
    overflow=[];found=False
    for offset in (0x80,0x88):
        player=game.read_ptr(kingdom+offset)
        if not player or not game.read_ptr(player+0x10) or not game.read_byte(player+0x220):continue
        wallet=game.read_ptr(player+0xF0);limit=original(wallet);found=True
        if not 0<limit<=1000000:raise WorkshopUnavailable('钱袋原容量未就绪，容量仍开启')
        total,coins,gems=wallet_totals(game,wallet)
        if offset==0x88 and solo_first:
            if total>limit:raise WorkshopUnavailable('未加入的P2钱袋超过原容量，容量仍开启')
            continue
        if total<=limit and coins+gems<=35:continue
        other=total-coins
        if other>limit or gems>35:raise WorkshopUnavailable('宝石等资源超过普通容量，容量仍开启')
        overflow.append((player,wallet,min(10,limit-other,35-gems)))
    if not found:raise WorkshopUnavailable('钱袋尚未就绪，容量仍开启')
    stored=0
    if overflow:
        from treasury_link import TreasuryLink
        link=TreasuryLink(game);link.find_bank(runtime)
    for player,wallet,reserve in overflow:
        runtime.check_scene()
        game.audit_wallet('capacity_exit_deposit_before',force=True)
        moved=link.transfer(runtime,player,wallet,2,reserve)
        stored+=moved
        if moved:
            from capacity_returns import remember_capacity_return
            remember_capacity_return(game,link,player,wallet)
        game.audit_wallet('capacity_exit_deposit_after',force=True)
        if not moved:raise WorkshopUnavailable('国库余量不足，容量仍开启')
    if not game.set_cheat(26,False):
        raise WorkshopUnavailable('钱袋尚未恢复，容量仍开启')
    return {'stored':stored}
