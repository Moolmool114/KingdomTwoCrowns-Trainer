"""Let the window border track immediately and commit one client layout."""
import time
import tkinter as tk

from .resize_native import pointer_down, resize_redraw

DURATION_MS = 140


def smoother(value):
    value=max(0.,min(1.,value))
    return value*value*value*(value*(value*6-15)+10)


def transition(source,target,fraction):
    q=smoother(fraction)
    size=tuple(round(a+(b-a)*q) for a,b in zip(source,target))
    opacity=round(255*(1-smoother((fraction-.58)/.42)))
    return size,opacity


class ClientResize:
    def __init__(self,ui):
        self.ui,self.window,self.surface=ui,ui.window,ui.surface
        self.closed=self.applying=False
        self.job=None
        self.redraw_suspended=False
        self.redraw_job=None
        self.size=self.pending=(self.window.winfo_width(),self.window.winfo_height())
        self.pointer_down=pointer_down
        self.tag='CrownwatchResize'+str(id(self))
        self.bindings=[]
        self.metrics=dict(commits=0,size_events=0,frames=0,peak_buffer_bytes=0,last_error='')
        self._fixed(self.size)
        self.window.bindtags((self.tag,)+self.window.bindtags())
        try:
            for event,callback in (('<Configure>',self.configured),('<Unmap>',self.hidden),
                                    ('<Map>',self.mapped),('<Deactivate>',self.deactivated)):
                self.bindings.append((event,self.window.bind_class(self.tag,event,callback)))
        except Exception:
            self.close();raise

    @property
    def waiting(self):
        return self.pending!=self.size or self.applying

    def _fixed(self,size):
        self.surface.place(x=0,y=0,width=size[0],height=size[1],relwidth=0,relheight=0)

    def configured(self,event):
        if self.closed or event.widget is not self.window:return
        size=event.width,event.height
        if min(size)<=1 or size==self.pending:return
        self.pending=size
        self.metrics['size_events']+=1
        waves=getattr(self.ui,'waves',None)
        if waves is not None:waves.cancel()
        work=getattr(self.ui,'idle_work',None)
        if work is not None:work.bump()
        self.stop_picture()
        if not self.redraw_suspended and self.pointer_down() and self.surface.winfo_viewable():
            self.redraw_suspended=resize_redraw(self.surface,False)
        self.request(28)

    def request(self,delay=0):
        if self.job is not None:self.window.after_cancel(self.job)
        self.job=self.window.after(delay,self.commit)

    def prime(self):
        """The invisible initial window has no preceding frame to settle from."""
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job=None
        target=self.window.winfo_width(),self.window.winfo_height()
        if min(target)>1:
            self.size=self.pending=target
            self._fixed(target)

    def commit(self):
        self.job=None
        if self.closed:return
        if self.pointer_down():
            self.request(35);return
        target=self.window.winfo_width(),self.window.winfo_height()
        self.pending=target
        if target==self.size or min(target)<=1:
            self.resume_redraw()
            return
        self.stop_picture()
        owner = self.ui.owner
        self.applying=True
        try:
            self.ui.cancel_thumb_drag()
            self.size=target
            self._fixed(target)
            self.metrics['commits']+=1
        finally:
            self.applying=False
        self.ui.queue_view()
        self.ui.queue_previews()
        if self.redraw_suspended:
            # Let Tk apply the newest child geometry before making it visible.
            self.redraw_job=self.window.after_idle(self.resume_redraw)
        owner._resize_busy_until=time.monotonic()+.12

    def resume_redraw(self):
        if self.redraw_job is not None:
            self.window.after_cancel(self.redraw_job)
            self.redraw_job=None
        if self.redraw_suspended:
            self.redraw_suspended=False
            resize_redraw(self.surface,True)

    def stop_picture(self):
        self.ui.motion.cancel(('window-resize',self))
        if getattr(self,'settle_offset',0):
            self.settle_offset=0
            self.surface.place_configure(y=0)

    def hidden(self,event):
        if event.widget is not self.window:return
        if self.job is not None:self.window.after_cancel(self.job);self.job=None
        self.stop_picture()
        self.resume_redraw()

    def mapped(self,event):
        if event.widget is self.window and self.pending!=self.size:self.request()

    def deactivated(self,event):
        if event.widget is self.window:
            self.stop_picture()
            self.resume_redraw()

    def flush(self):
        if self.job is not None:self.window.after_cancel(self.job);self.job=None
        self.commit()

    def close(self):
        if self.closed:return
        self.closed=True
        if self.job is not None:self.window.after_cancel(self.job);self.job=None
        self.stop_picture()
        self.resume_redraw()
        for event,token in self.bindings:
            self.window.unbind_class(self.tag,event)
            if token:
                try:self.window.deletecommand(token)
                except tk.TclError:pass
        self.bindings.clear()
        self.window.bindtags(tuple(tag for tag in self.window.bindtags() if tag!=self.tag))
