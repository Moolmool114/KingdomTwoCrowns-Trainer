"""Keep an already owned purse expanded across travel until it fits normally.

No bank, grants, balance edits, extra timer or saved raw pointers. The current
capacity gate captures replacement player wallets on Unity's thread.
"""
import time
import ctypes as C
from capacity_restore import wallet_totals
from workshop_runtime import WorkshopUnavailable


def retain_for_travel(game, sailing):
    core=getattr(game,'core',None)
    if not sailing or not getattr(game,'h_process',None) or core is None or not core.Core_GetCheat(26):return False
    game._wallet_travel_identity=(getattr(game,'pid',None),getattr(game,'_process_generation',0))
    game._wallet_travel_guard=True
    game._wallet_travel_due=0.
    game._wallet_travel_resume=False
    diary=getattr(game,'_runtime_diagnostics',None)
    if diary:diary.event('wallet_capacity_retained',reason='scene_transition',treasury_required=False)
    return True


def poll_travel_guard(game,now=None):
    if not getattr(game,'_wallet_travel_guard',False):return None
    if getattr(game,'_wallet_travel_identity',None)!=(getattr(game,'pid',None),getattr(game,'_process_generation',0)):
        game._wallet_travel_guard=False
        return None
    now=time.monotonic() if now is None else now
    if now<getattr(game,'_wallet_travel_due',0.):return None
    game._wallet_travel_due=now+1.
    if not game.core.Core_GetCheat(26):
        game._wallet_travel_guard=False
        return False
    if not game.is_gameplay_ready():return None
    scope=game.scene_identity()
    managers=game.get_managers_inst();kingdom=game.read_ptr(managers+0x58)
    original=game.core.Core_GetWalletCapacityOriginal
    if hasattr(original,'argtypes'):
        original.argtypes=[C.c_uint64];original.restype=C.c_int
    runtime=game._get_workshop_runtime()
    coop_offset=runtime.fields(managers).get('COOP_ENABLED')
    statics=game.read_ptr(game.read_ptr(managers)+0xB8)
    coop=game.read_mem(statics+coop_offset,1) if statics and isinstance(coop_offset,int) else None
    if coop not in (b'\0',b'\1'):return None
    first=game.read_ptr(kingdom+0x80)
    solo_first=coop==b'\0' and first and game.read_byte(first+0x220)
    found=False
    for offset in (0x80,0x88):
        player=game.read_ptr(kingdom+offset)
        if not player or not game.read_byte(player+0x220):continue
        wallet=game.read_ptr(player+0xF0)
        # Preserve all resources; never use a failed read as an empty wallet.
        total,coins,gems=wallet_totals(game,wallet)
        limit=game.core.Core_GetWalletCapacityOriginal(wallet)
        if not 0<limit<=1000000 or total>limit:return True
        if not (offset==0x88 and solo_first) and coins+gems>35:return True
        found=True
    if not found or game.scene_identity()!=scope:return None
    if getattr(game,'_wallet_travel_resume',False):
        game._wallet_travel_guard=False
        return None
    if not game.set_cheat(26,False):return True
    game._wallet_travel_guard=False
    return False
