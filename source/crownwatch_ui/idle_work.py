"""Cooperative desktop work. Geometry and input stay with the Tk owner."""
from collections import OrderedDict
import ctypes
from ctypes import wintypes
import logging
import sys
import tkinter as tk
from time import monotonic

if sys.platform=='win32':
    _queue_status=ctypes.windll.user32.GetQueueStatus
    _queue_status.argtypes=[ctypes.c_uint]
    _queue_status.restype=ctypes.c_ulong
    class _GuiThread(ctypes.Structure):
        _fields_ = [('size',wintypes.DWORD),('flags',wintypes.DWORD),
            *((field,wintypes.HWND) for field in ('active','focus','capture','menu','move','caret')),
            ('caret_rect',wintypes.RECT)]
    _thread_info=ctypes.windll.user32.GetGUIThreadInfo
    _thread_info.argtypes=(wintypes.DWORD,ctypes.POINTER(_GuiThread))
    _thread_info.restype=wintypes.BOOL
else:
    _queue_status=None


def input_waiting():
    # Only examine pending user input. Updates and paint do not block warmup.
    return bool(_queue_status and (_queue_status(0x0407)>>16))


def paint_waiting():
    return bool(_queue_status and (_queue_status(0x0020)>>16))  # QS_PAINT


class IdleWork:
    def __init__(self,ui):
        self.ui,self.root=ui,ui.window
        self.jobs=OrderedDict()
        self.timer=None
        self.closed=False
        self.quiet_until=0.
        self.completed={}
        self.thread=ctypes.windll.kernel32.GetCurrentThreadId() if _queue_status else 0
        self.gui_state=_GuiThread(size=ctypes.sizeof(_GuiThread)) if self.thread else None
        for sequence in ('<ButtonPress>','<KeyPress>','<MouseWheel>'):
            self.root.bind_all(sequence,self.bump,add='+')

    def bump(self,event=None):
        if event is not None and isinstance(event.widget,tk.Misc) and getattr(event.widget.winfo_toplevel(),'_advisor_interactive',False):
            return
        now=monotonic()
        self.quiet_until=now+.14
        self.ui.owner._hud_ui_quiet_until=self.quiet_until
        if now<getattr(self.ui.owner,'_hud_passive_ui_until',0.):
            self.ui.owner._hud_passive_ui_until=now+.35

    def moving(self):
        return bool(self.gui_state is not None and
                    _thread_info(self.thread,ctypes.byref(self.gui_state)) and self.gui_state.flags&0x2)

    def busy(self):
        resize=getattr(self.ui,'resize_controller',None)
        page=self.ui.page
        motion=self.ui.motion.tracks
        layout=bool(self.ui.tab_cover is not None or self.ui.view_job is not None or
                    page is not None and page.stack_job is not None or 'scroll' in motion or
                    any(isinstance(key,tuple) and key[0]=='fold' for key in motion) or
                    getattr(getattr(self.ui,'scroll_motion',None),'busy',False))
        return bool(layout or monotonic()<max(self.quiet_until,getattr(self.ui.owner,'_hud_ui_quiet_until',0.))
                    or input_waiting() or
                    (resize and (resize.waiting or resize.pointer_down())) or self.ui.dragging_thumb or self.moving())

    def schedule(self,key,callback):
        if self.closed:return
        self.jobs[key]=callback
        self.arm()

    def arm(self,delay=42):
        if self.timer is None and self.jobs:
            self.timer=self.root.after(delay,self.step)

    def step(self):
        self.timer=None
        owner=self.ui.owner
        hud_in_game=(getattr(self.ui.owner,'_hud_foreground',None) and
                     not getattr(owner,'_hud_trainer_foreground',None) and
                     getattr(getattr(owner,'overlay',None),'hud_enabled',False) and
                     getattr(owner,'_hud_sampling_visible',False))
        if self.busy() or hud_in_game or self.root.state() in ('withdrawn','iconic'):
            self.arm(115)
            return
        if self.jobs:
            key,callback=self.jobs.popitem(last=False)
            started=monotonic()
            try:
                callback()
            except Exception:
                logging.getLogger('KingdomTrainer').exception('[UI_PREPARE_FAILED] %s',key)
            self.completed[key]=monotonic()-started
        self.arm()

    def close(self):
        self.closed=True
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer=None
        self.jobs.clear()
