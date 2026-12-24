"""One authoritative action queue and at most one detachable tool surface."""
from pathlib import Path
import sys,threading,time,os,ctypes
from ctypes import wintypes
import webview
import desktop_shell as shell

from view_delta import delta_view

def set_window_opacity(hwnd, amount, owned):
    """Apply whole-window alpha only to Crownwatch's own WebView host."""
    user=ctypes.WinDLL('user32',use_last_error=True)
    win=wintypes.HWND(hwnd)
    pid=wintypes.DWORD()
    if not hwnd or not user.GetWindowThreadProcessId(win,ctypes.byref(pid)) or pid.value!=os.getpid():
        return False
    style=user.GetWindowLongW(win,-20)
    layered=0x80000
    if amount==100 and not (style & layered):
        owned.discard(hwnd)
        return True
    if not style & layered:
        ctypes.set_last_error(0)
        if not user.SetWindowLongW(win,-20,style | layered) and ctypes.get_last_error():
            return False
        owned.add(hwnd)
    applied=user.SetLayeredWindowAttributes(win,0,round(amount*255/100),2)
    if hwnd in owned and (not applied or amount==100):
        current=user.GetWindowLongW(win,-20)
        if current & layered:
            user.SetWindowLongW(win,-20,current & ~layered)
            user.RedrawWindow(win,None,None,0x0485)
        owned.discard(hwnd)
    return bool(applied)


class ToolBridge:
    def __init__(self,host):
        self._host=host
    def native_call(self,method,data=None):
        return self._host._call(method,data or {},self)
    def return_tool(self):
        return self._host._recall(self)

class Desktop(shell.CrownwatchBridge):
    def __init__(self):
        super().__init__()
        self._lock=threading.RLock()
        self._child=self._owner=None
        self._dialog_id=None
        self._section=None
        self._workbenches={}
        self._cache=None
        self._read_lock=threading.Lock()
        self._writes=0
        self._last_main=None
        self._epoch=0
        self._ready=False
        self._title='Crownwatch'
        self._background=None
        self._alpha=100
        self._layered=set()
        self._opacity_lock=threading.Lock()
    def _controller(self,pair):
        if not self._owner:return super()._controller(pair)
        import ctypes,json
        child=self._child
        if child and getattr(self,'_tool_hwnd',None)==ctypes.windll.user32.GetForegroundWindow():
            try:child.run_js("window.dispatchEvent(new CustomEvent('crownwatch-pad',{detail:"+json.dumps(pair)+"}))")
            except Exception:pass
    def _mapped(self,owner,child):
        from webview.platforms import winforms
        form=winforms.BrowserView.instances.get(child.uid)
        if form is None:return
        hwnd=int(form.Handle.ToInt64())
        with self._lock:
            if owner is not self._owner or getattr(self,'_tool_hwnd',None)==hwnd:return
            self._tool_hwnd=hwnd
            with self._opacity_lock:
                set_window_opacity(hwnd,self._alpha,self._layered)
            self._engine.request('editor_window',{'hwnd':hwnd})
    def _notify(self):
        try:self._window.run_js("window.dispatchEvent(new Event('cw-window-state'))")
        except Exception:pass
    def _recall(self,owner,by_user=True):
        with self._lock:
            if not owner or owner is not self._owner:return {'accepted':False}
            child=self._child
            self._owner=self._child=None
            self._section=None
            self._epoch+=1
        if self._engine and not self._finished:self._engine.request('editor_window',{'hwnd':self._hwnd})
        with self._opacity_lock:
            self._layered.discard(getattr(self,'_tool_hwnd',None))
            self._tool_hwnd=None
        if child and by_user:child.destroy()
        self._notify()
        return {'accepted':True}
    def _detach(self,identifier):
        with self._lock:
            if not self._ready or not isinstance(identifier,str) or not identifier or self._owner:return {'accepted':False}
            if not self._dialog_id and identifier in self._workbenches:
                self._section=identifier
                self._title=self._workbenches[identifier]
            elif identifier!=self._dialog_id:return {'accepted':False}
            owner=self._owner=ToolBridge(self)
            self._epoch+=1
        try:
            from ctypes import windll,byref,wintypes
            r=wintypes.RECT()
            windll.user32.GetWindowRect(self._hwnd,byref(r))
            child=webview.create_window(self._title,url=str(shell.DIST_INDEX.with_name('tool.html')),
                    js_api=owner,width=min(920,max(680,r.right-r.left-70)),height=min(710,max(480,r.bottom-r.top-80)),
                    x=r.left+32,y=r.top+38,min_size=(520,400),background_color='#162033')
            if not child:raise RuntimeError()
            child.events.shown+=lambda:self._mapped(owner,child)
            child.events.closed+=lambda:bool(self._recall(owner,False))
            # WinForms can finish showing a secondary window before
            # create_window returns. Both paths converge in _mapped.
            if child.events.shown.is_set():self._mapped(owner,child)
            with self._lock:
                if self._owner is owner:self._child=child
                else:child.destroy()
            return {'accepted':True}
        except Exception:
            self._recall(owner)
            return {'accepted':False,'reason':'独立窗口未能打开，已保留内嵌编辑。'}
    def _call(self,method,data,owner):
        with self._lock:
            if owner is not self._owner and method not in ('state','scrollbars','window_opacity','system_appearance','layout','background'):
                return {'accepted':False,'reason':'工具已切换窗口，请在当前编辑窗口操作。'}
            if owner and owner is not self._owner:return {'ended':0}
            epoch=self._epoch
        if method=='background':
            if not self._ready or self._background is None:
                return dict(accepted=False,reason='请在进入主页后设置背景。')
            reply=self._background.call(data,can_write=owner is self._owner)
            if reply.get('changed'):
                other=self._window if owner else self._child
                if other:
                    try:other.run_js("window.dispatchEvent(new Event('cw-background'))")
                    except Exception:pass  # Detached tool already closed.
            return reply
        if method=='window_opacity':
            value=data.get('value')
            if type(value) is not int or not 35<=value<=100 or not self._hwnd:
                return {'accepted':False}
            with self._opacity_lock:
                if not set_window_opacity(self._hwnd,value,self._layered):
                    return {'accepted':False,'reason':'无法调整窗口透明度，请恢复到 100% 后重试。'}
                self._alpha=value
                child=getattr(self,'_tool_hwnd',None)
                if child and not set_window_opacity(child,value,self._layered):
                    return {'accepted':False,'reason':'独立窗口的透明度未能同步。'}
            return {'accepted':True}
        if method=='dialog_close' and owner and self._section and data.get('id')==self._section:
            return self._recall(owner)
        if method=='state':
            prior=str(data.get('revision',''))
            prefix=f'{epoch}/'
            revision=prior[len(prefix):] if prior.startswith(prefix) else ''
            with self._read_lock:
                generation=self._writes
                cache=self._cache
                if cache and cache[0]==epoch and time.monotonic()-cache[1]<.18:
                    result=dict(cache[2])
                    if revision==result.get('revision'):result['view']=None
                else:
                    result=super().native_call('state',{'revision':revision})
                    if generation!=self._writes:return {'pending':True}
                    if result and result.get('view'):
                        self._cache=epoch,time.monotonic(),dict(result)
                    elif cache and result and result.get('revision')==cache[2].get('revision'):
                        self._cache=epoch,time.monotonic(),cache[2]
            if not result:return {'pending':True}
            view=result.get('view')
            if epoch!=self._epoch:return {'pending':True}
            if view:
                result['view']=view=dict(view)
                self._workbenches={s['id']:s['title'] for s in view.get('sections',[]) if s['open'] and s['id'] in ('arena','buildings')}
                dialog=view.get('dialog')
                if self._section and not dialog:
                    match=next((s for s in view.get('sections',[]) if s['id']==self._section and s['open']),None)
                    if match:
                        dialog=dict(id=self._section,title=match['title'],children=match['children'],workbench=True)
                if dialog:view['dialog']=dialog=dict(dialog)
                from v5_profiles import desktop_profile, rehearsal
                if rehearsal():view['rehearsal']=True
                self._ready=view.get('ready',False)
                if self._ready and self._background is None:
                    from v5_background import Background
                    self._background=Background(desktop_profile())
                self._dialog_id=dialog and dialog['id']
                if dialog:
                    self._title=dialog.get('title') or 'Crownwatch'
                    dialog['detached']=bool(self._owner and not owner)
                elif self._owner:self._recall(self._owner)
            if result.get('revision'):result['revision']=prefix+result['revision']
            if not owner and view and result.get('revision') and data.get('incremental') is True:
                with self._lock:
                    if self._epoch!=epoch:return {'pending':True}
                    previous=self._last_main
                    self._last_main=(result['revision'],view)
                if previous and prior.startswith(prefix) and previous[0]==prior:
                    patch=delta_view(previous[1],view)
                    if patch is not None:
                        result['delta']=patch
                        result.pop('view')
            return result
        if method=='scrollbars':
            if not self._engine:return {'accepted':False}
            reply=self._engine.request(method,data)
            if 'value' in data and reply.get('accepted'):
                other=self._window if owner else self._child
                if other:
                    try:other.run_js("window.dispatchEvent(new Event('cw-scroll-settings'))")
                    except Exception:pass  # A detached tool can close during the write.
            return reply
        if method=='original':return {'accepted':False}
        if method=='welcome':
            if owner or not self._engine:return {'accepted':False}
            result=self._engine.request(method,data,wait=120. if data.get('action')=='export' else 5.)
        elif method in ('hud_policy','detail'):
            result=self._engine.request(method,data)
        else:result=super().native_call(method,data)
        if method not in ('catalogue','typing','viewport'):
            self._writes+=1
            self._cache=None
            if owner:self._notify()
        return result
    def native_call(self,method,data=None):
        if not isinstance(data,(dict,type(None))):return {'accepted':False}
        if method=='detach':return self._detach((data or {}).get('id'))
        if method=='recall':return self._recall(self._owner)
        if method=='close' and self._owner:return self._recall(self._owner)
        return self._call(method,data or {},None)
    def _exited(self,code):
        if self._owner:self._recall(self._owner)
        super()._exited(code)

def main():
    if getattr(sys,'frozen',False):
        sys.argv=[arg for arg in sys.argv if arg!='--sample']
    if '--engine' in sys.argv:
        if sys.stderr is None:sys.stderr=open(os.devnull,'w')
        if sys.stdin is None or sys.stdout is None:
            import msvcrt,ctypes
            handle=ctypes.windll.kernel32.GetStdHandle
            handle.restype=ctypes.c_void_p
            if sys.stdin is None:sys.stdin=open(msvcrt.open_osfhandle(handle(-10),os.O_RDONLY|os.O_BINARY),'r',encoding='utf8')
            if sys.stdout is None:sys.stdout=open(msvcrt.open_osfhandle(handle(-11),os.O_WRONLY|os.O_BINARY),'w',encoding='utf8')
        import native_session
        native_session.main('--sample' in sys.argv,int(sys.argv[sys.argv.index('--shell-window')+1]) if '--shell-window' in sys.argv else 0)
        return
    shell.CrownwatchBridge=Desktop
    if '--first-run' not in sys.argv:
        return shell.main()
    # A new, temporary profile for both the WebView and its engine, every launch.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='cw-first-', ignore_cleanup_errors=True) as folder:
        os.environ.update(LOCALAPPDATA=folder, APPDATA=folder, CROWNWATCH_REHEARSAL=folder,
                          KINGDOM_LOG_DIR=str(Path(folder)/'logs'),
                          WEBVIEW2_USER_DATA_FOLDER=str(Path(folder)/'webview'))
        shell.main()
if __name__=='__main__':main()
