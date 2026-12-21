"""Return only confirmed capacity-exit deposits from the real game treasury."""
import ctypes as C
import logging
import time

from capacity_restore import wallet_totals
from workshop_runtime import WorkshopUnavailable

LOG=logging.getLogger('KingdomTrainer')


class CapacityReturns:
    def __init__(self,game):
        self.game=game;self.rows={};self.due=0.;self.error=None
        self.scope=(game.pid,getattr(game,'_process_generation',0),game.scene_identity())
        remaining=game.core.Core_GetCapacityReturnRemaining
        remaining.argtypes=[C.c_int];remaining.restype=C.c_uint64
        transfer=game.core.Core_ReturnCapacityOverflow
        transfer.argtypes=[C.POINTER(C.c_uint64),C.POINTER(C.c_uint64)];transfer.restype=C.c_int

    def remember(self,link,player,wallet):
        game=self.game;index=game.read_int(player+0x2A4)
        if index not in (0,1):return
        scope=(game.pid,getattr(game,'_process_generation',0),game.scene_identity())
        if scope!=self.scope:self.rows.clear();self.scope=scope
        self.rows[index]=dict(link=link,player=player,wallet=wallet,
            player_native=game.read_ptr(player+0x10),wallet_native=game.read_ptr(wallet+0x10))
        self.due=0.

    def tick(self,states,now=None):
        if not self.rows:return
        game=self.game;now=time.monotonic() if now is None else now
        if now<self.due:return
        self.due=now+.75
        current=(game.pid,getattr(game,'_process_generation',0),game.scene_identity())
        if current!=self.scope:self.discard();return
        if not game.is_gameplay_ready():return
        # An explicit treasury mode takes over bank use. No extra collector or
        # overflow hook is installed for these finite exit credits.
        if states.get('treasury_link'):
            self.discard();return
        if any(states.get(k) for k in ('wallet_capacity','free_spend','infinite_coins','coin_protect')) or game.core.Core_GetCheat(26):return
        runtime=game._get_workshop_runtime();runtime.refresh_scene()
        for index,row in tuple(self.rows.items()):
            left=game.core.Core_GetCapacityReturnRemaining(index)
            if not left:self.rows.pop(index,None);continue
            player,wallet,link=row['player'],row['wallet'],row['link']
            if (game.read_ptr(player+0x10)!=row['player_native'] or game.read_ptr(wallet+0x10)!=row['wallet_native']
                or game.read_ptr(player+0xF0)!=wallet or game.read_ptr(wallet+0x78)!=player
                or game.read_ptr(link.bank+0x10)!=link.bank_native):
                self.rows.pop(index,None);continue
            offset=runtime.fields(wallet).get('<InfiniteMoney>k__BackingField')
            static=game.read_ptr(game.read_ptr(wallet)+0xB8)
            if static and type(offset) is int and 0<=offset<256 and game.read_mem(static+offset,1)==b'\1':continue
            total,coins,gems=wallet_totals(game,wallet)
            limit=game.read_int(wallet+0x54)
            target=min(10,limit-(total-coins),35-(total-coins),coins+4,coins+left)
            if coins>=10 or target<=coins or not link.purse_settled(wallet,coins,gems):continue
            runtime.check_scene()
            moved=link.transfer(runtime,player,wallet,3,target)
            if moved:
                LOG.info('[CAPACITY_EXIT_RETURN] player=%s returned=%s remaining=%s',index+1,moved,game.core.Core_GetCapacityReturnRemaining(index))
                runtime.managed(wallet,'ShowCurrencyBag')
                return moved

    def discard(self):
        self.rows.clear()
        clear=getattr(self.game.core,'Core_ClearCapacityReturns',None)
        if clear is not None:
            clear.argtypes=[];clear.restype=None;clear()


def remember_capacity_return(game,link,player,wallet):
    if not hasattr(game.core,'Core_GetCapacityReturnRemaining'):return
    service=getattr(game,'_capacity_returns',None)
    if service is None:service=game._capacity_returns=CapacityReturns(game)
    service.remember(link,player,wallet)


def maintain_capacity_returns(game,states,now=None):
    service=getattr(game,'_capacity_returns',None)
    if service is None or not service.rows:return
    now=time.monotonic() if now is None else now
    if now<service.due:return
    try:
        with game._workshop_lock:return service.tick(states,now)
    except (WorkshopUnavailable,OSError,ValueError) as error:
        if service.error!=str(error):LOG.warning('[CAPACITY_EXIT_RETURN] %s',error);service.error=str(error)
