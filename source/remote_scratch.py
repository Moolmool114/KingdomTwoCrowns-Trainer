"""Scoped remote argument pages; unknown bridge completion must never be freed.

Only transient data belongs here, never executable gates. No polling or later
reclamation is attempted: retained pages belong to the process until its exit.
"""
from contextvars import ContextVar
from threading import RLock
from win32_bindings import configure_memory_api

_active = ContextVar('remote_scratch_active', default=())
_lock = RLock()
MAX_PAGES = 32
MAX_PAGE_BYTES = 65536


def _scope(game, handle):
    return (getattr(game, 'pid', None), getattr(game, '_process_generation', 0), handle)


def _process_key(game,scope):
    # A scene reconnect is not a new OS process. Resolve birth time only when
    # its handle/generation changes; failure retains the conservative PID budget.
    cached=getattr(game,'_remote_scratch_identity',None)
    if cached and cached[0]==scope:return cached[1]
    try:
        import psutil
        birth=psutil.Process(scope[0]).create_time()
    except Exception:birth=None
    key=(scope[0],birth)
    game._remote_scratch_identity=(scope,key)
    return key


def tracked_call(call, *args):
    """Arguments/exports must be prepared before entering this submission boundary.

    Current Core_CallMainThread* returns 0 for timeout/unconfirmed completion,
    including failed result readback. Negative statuses are pre-submit rejection
    or a completed bridge failure. Any Python/ctypes exception is conservative.
    """
    pages = _active.get()
    for page in pages:
        page.in_flight += 1
    try:
        status = call(*args)
    except BaseException:
        for page in pages:
            page.uncertain = True
        raise
    else:
        if status == 0:
            for page in pages:
                page.uncertain = True
        return status
    finally:
        for page in pages:
            page.in_flight -= 1


class RemoteScratch:
    def __init__(self, game, size, message, *, kernel=None, handle=None, error=RuntimeError):
        self.game = game
        self.kernel = configure_memory_api(kernel)
        self.handle = game.core.Core_GetProcessHandle() if handle is None else handle
        self.scope = _scope(game, self.handle)
        self.size, self.message, self.error = size, message, error
        self.address = 0
        self.in_flight = 0
        self.uncertain = False

    def __enter__(self):
        with _lock:
            identity=_process_key(self.game,self.scope)
            state = getattr(self.game, '_remote_scratch', None)
            if state is None or state['identity'] != identity:
                # Same PID with unreadable identity cannot prove a new process;
                # keep its previous quota instead of silently resetting it.
                same_pid=state is not None and state['identity'][0]==identity[0]
                uncertain_identity=same_pid and (None in (state['identity'][1],identity[1]))
                if uncertain_identity:
                    state['identity']=identity
                else:state = {'scope': self.scope, 'identity':identity,'pages': {}}
                self.game._remote_scratch = state
            if not 0 < self.size <= MAX_PAGE_BYTES or len(state['pages']) >= MAX_PAGES:
                raise self.error('原生指令完成状态尚未确认，临时空间已达上限，请重启游戏后再试')
            self.address = self.kernel.VirtualAllocEx(self.handle, None, self.size, 0x3000, 4)
            if not self.address:
                raise self.error(self.message)
            self.state = state
            state['pages'][self.address] = {'size': self.size, 'retained': False}
        self.token = _active.set(_active.get() + (self,))
        return self.address

    def __exit__(self, exc_type, exc, traceback):
        _active.reset(self.token)
        with _lock:
            record = self.state['pages'][self.address]
            try:
                current_scope = _scope(self.game, self.game.core.Core_GetProcessHandle())
            except Exception:
                current_scope = None
            if self.uncertain or self.in_flight or current_scope != self.scope:
                record['retained'] = True
                return False
            try:
                freed = self.kernel.VirtualFreeEx(self.handle, self.address, 0, 0x8000)
            except Exception:
                freed = False
            if freed:
                del self.state['pages'][self.address]
            else:
                record['retained'] = True
        return False
