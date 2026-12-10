"""On-demand elevation handoff: wait for parent exit, or explicit cancellation."""
from functools import wraps
import os
import re
import uuid


class RestartGate:
    def __init__(self):
        import win32event
        self.name=rf'Local\Crownwatch.Restart.{os.getpid()}.{uuid.uuid4().hex}'
        self.handle=win32event.CreateEvent(None,True,False,self.name)

    def cancel(self):
        if self.handle is not None:
            import win32event
            try:win32event.SetEvent(self.handle)
            finally:self.handle.Close();self.handle=None


def cancel_restart(owner):
    gate=getattr(owner,'_restart_gate',None)
    if gate is not None:gate.cancel()
    owner._restart_gate=None;owner._restarting=False


def close_outcome(method):
    """Placed inside async guards, so waiting is distinct from a close refusal."""
    @wraps(method)
    def close(owner,*args,**kwargs):
        result=None
        try:
            result=method(owner,*args,**kwargs)
            return result
        finally:
            if (getattr(owner,'_restarting',False) and result is not True
                    and not getattr(owner,'_close_waiting',False)):
                cancel_restart(owner)
    return close


def wait_parent(pid,event_name):
    if type(pid) is not int or pid<=0 or pid==os.getpid():return False
    if not re.fullmatch(r'Local\\Crownwatch\.Restart\.'+str(pid)+r'\.[0-9a-f]{32}',event_name):return False
    import win32api,win32event,win32con,pywintypes
    parent=cancel=None
    try:
        try:parent=win32api.OpenProcess(win32con.SYNCHRONIZE,False,pid)
        except pywintypes.error as error:
            if error.winerror==87:return True  # Parent has already exited.
            return False
        try:cancel=win32event.OpenEvent(win32con.SYNCHRONIZE,False,event_name)
        except pywintypes.error:
            return win32event.WaitForSingleObject(parent,0)==win32event.WAIT_OBJECT_0
        result=win32event.WaitForMultipleObjects((cancel,parent),False,win32event.INFINITE)
        return result==win32event.WAIT_OBJECT_0+1
    finally:
        if cancel is not None:cancel.Close()
        if parent is not None:parent.Close()
