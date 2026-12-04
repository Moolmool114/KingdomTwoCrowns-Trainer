"""Standalone worker lifetime and exclusive ownership of one running game.

The mutex name is retained to avoid sharing a game with an older trainer.
No persisted engine selector, component installer, IPC client or extra worker.
"""
import tkinter as tk
from queue import SimpleQueue, Empty
import logging
import threading
import math
from time import perf_counter


def init_ui_dispatch(owner):
    owner._ui_callbacks=SimpleQueue()
    owner._ui_input=SimpleQueue()
    owner._ui_latest={}
    owner._ui_latest_lock=threading.Lock()


def post_ui(owner,callback,delay=0,*,priority=False,latest=None):
    """Workers never enter Tcl, including while holding native/connection locks."""
    queue=getattr(owner,'_ui_input' if priority else '_ui_callbacks',getattr(owner,'_ui_callbacks',None))
    if queue is None:
        # A background thread must never enter Tcl, even in a partial startup.
        # The main-thread fallback supports lightweight standalone UI fixtures.
        if threading.current_thread() is threading.main_thread():
            return owner.root.after(delay,callback)
        logging.getLogger('KingdomTrainer').warning('[UI_DISPATCH_UNAVAILABLE] callback dropped')
        return False
    if latest is not None and hasattr(owner,'_ui_latest'):
        with owner._ui_latest_lock:
            already=latest in owner._ui_latest
            owner._ui_latest[latest]=(callback,delay)
        if not already:
            def consume():
                with owner._ui_latest_lock:
                    newest,wait=owner._ui_latest.pop(latest)
                if wait:owner.root.after(wait,newest)
                else:newest()
            queue.put((consume,0))
    else:
        queue.put((callback,delay))
    return True


def post_game_ui(owner,callback):
    """Discard a queued game action if its original process or scene changed."""
    if not getattr(owner,'running',True) or getattr(owner,'_native_closing',False):return False
    game=owner.hooker
    def scope():
        return (getattr(game,'pid',None),getattr(game,'_process_generation',0),
                getattr(game,'_scene_generation',0),getattr(game,'_feature_epoch',0))
    captured=scope()
    def dispatch():
        if getattr(owner,'running',True) and not getattr(owner,'_native_closing',False) and scope()==captured:
            callback()
    return post_ui(owner,dispatch,priority=True)


def drain_ui(owner):
    queue=getattr(owner,'_ui_callbacks',None)
    if queue is None:return
    from crownwatch_ui.idle_work import input_waiting
    urgent=getattr(owner,'_ui_input',queue)
    deadline=perf_counter()+.003
    for _ in range(12):
        if not getattr(owner,'running',True) or getattr(owner,'_native_closing',False):return
        if input_waiting() or perf_counter()>=deadline:break
        try:
            callback,delay=urgent.get_nowait()
        except Empty:
            ui=getattr(owner,'_crownwatch_ui',None)
            idle=getattr(ui,'idle_work',None)
            if idle is not None and idle.busy():
                break
            try:callback,delay=queue.get_nowait()
            except Empty:break
        try:
            if delay:owner.root.after(delay,callback)
            else:callback()
        except Exception:
            logging.getLogger('KingdomTrainer').exception('[UI_CALLBACK_FAILED]')
    return not (urgent.empty() and queue.empty())


def memory_allowed(owner):
    return getattr(owner, '_memory_workers_active', True)


def process_identity(pid):
    """Capture an OS process identity once when an attachment succeeds."""
    try:
        import psutil
    except ImportError:
        return None
    try:
        if not pid:
            return None
        created=float(psutil.Process(pid).create_time())
        return (int(pid),created) if math.isfinite(created) and created>0 else None
    except (psutil.Error, OSError, ValueError, TypeError):
        return None


class NativeLease:
    """Windows automatically abandons this mutex if its owning thread/process exits."""
    def __init__(self):
        self.handle = None
        self.pid = None

    def acquire(self, pid):
        if self.handle is not None and self.pid == pid:
            return True
        self.release()
        import win32event
        handle = win32event.CreateMutex(None, False, rf'Local\KingdomTrainer.Engine.{int(pid)}')
        result = win32event.WaitForSingleObject(handle, 0)
        if result not in (0, 128):
            handle.Close()
            return False
        self.handle, self.pid = handle, pid
        return True

    def release(self):
        if self.handle is not None:
            import win32event
            try:
                win32event.ReleaseMutex(self.handle)
            finally:
                self.handle.Close()
                self.handle = self.pid = None


class StandaloneRuntime:
    def init_standalone_runtime(self):
        import threading
        self._native_detached=threading.Event()
        self._native_closing=False
        self._native_lease = NativeLease()
        self._memory_workers_active = True
        self.hooker.engine_claim = self._claim_native
        # Stopping UI/scan workers must not block native cleanup in detach().
        # New attachments still go through _claim_native and its worker guard.
        self.hooker.engine_allowed = lambda: True

    def _claim_native(self, pid):
        if not memory_allowed(self) or getattr(self,'_native_closing',False):
            return False
        ok = self._native_lease.acquire(pid)
        if not ok and getattr(self, '_native_owner_warning_pid', None) != pid:
            self._native_owner_warning_pid = pid
            try:
                post_ui(self,lambda: self.log('当前游戏正由另一个修改器控制，请先关闭它并重启游戏'))
            except tk.TclError:
                pass
        return ok

    def _memory_connection_worker(self):
        try:
            self.process_monitor_loop()
        finally:
            # Release on the thread that acquired the mutex.
            if getattr(self,'_native_closing',False):
                self._native_detached.wait()
            self._native_lease.release()

    def shutdown_standalone_runtime(self):
        self._memory_workers_active = False
