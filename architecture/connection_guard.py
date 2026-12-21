"""Serialize attach/detach only; this lock is never taken by HUD drawing."""
from functools import wraps
import threading
_creation=threading.Lock()

def connection_locked(function):
    @wraps(function)
    def call(owner,*args,**kwargs):
        lock=getattr(owner,'_connection_lock',None)
        if lock is None:
            with _creation:
                lock=getattr(owner,'_connection_lock',None)
                if lock is None:lock=owner._connection_lock=threading.RLock()
        with lock:return function(owner,*args,**kwargs)
    return call
