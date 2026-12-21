"""Observable controls for the V5 protocol. No widget handles or OS event loop.
Each named control holds values, ordering, input bindings and optional geometry.
Only the WebView lays out and presents application controls.
"""
import os,math,threading,sys,time,re,heapq,itertools,weakref,traceback,base64,io
from functools import lru_cache
from types import SimpleNamespace as NS
from PIL import Image,ImageDraw,ImageFont,ImageColor
from collections import defaultdict

END='end'
LEFT='left'
class TclError(ValueError):pass
EventType=NS(ButtonPress='4',ButtonRelease='5',KeyPress='2',KeyRelease='3',FocusIn='9',FocusOut='10',Destroy='17',Enter='7',Leave='8',Motion='6',MouseWheel='38')
def _flatten(items):
    for x in items:
        if isinstance(x,(list,tuple)):yield from _flatten(x)
        elif x is not None:yield x
def _cnfmerge(args):
    out={}
    for a in args:
        if a:out.update(a)
    return out
default=None
serial=itertools.count(1)
def uid():return str(next(serial))
def nop(*a,**kw):pass
def zero(*a,**kw):return 0
def asnum(n):
    try:return int(float(n))
    except (ValueError,TypeError):return 0
def words(a):return tuple(a) if isinstance(a,(list,tuple)) else tuple(str(a).split()) if a else ()
class Variable:
    convert=str
    def __init__(self,master=None,value=None,name=None):
        self._name=name or 'v'+uid()
        self._callbacks={}
        self._busy=False
        self._current=self.convert(value) if value is not None else self.convert()
        self._hub=(master or default)._hub
        self._hub.vars[self._name]=self
    def __str__(self):return self._name
    def get(self):return self._current
    def set(self,v):
        self._current=self.convert(v)
        if self._busy:return
        self._busy=True
        try:
            for f in reversed(list(self._callbacks.values())):f(self._name,'','write')
        finally:self._busy=False
    def trace_add(self,mode,func):
        ident=uid();self._callbacks[ident]=func;return ident
    def trace_remove(self,mode,ident):self._callbacks.pop(ident,None)
    trace=trace_add
    trace_variable=trace_add
    trace_vdelete=trace_remove
    def trace_info(self):return [(('write',),k) for k in self._callbacks]
class BooleanVar(Variable):
    @staticmethod
    def convert(v=False):return v.lower() not in ('','false','off','0','no') if isinstance(v,str) else bool(v)
class DoubleVar(Variable):convert=float
class IntVar(Variable):convert=int
class StringVar(Variable):pass
from queue import SimpleQueue,Empty

class Hub:
    def __init__(self,root):
        self.root=root
        self.vars=weakref.WeakValueDictionary()
        self.nodes=weakref.WeakValueDictionary()
        self.photos=weakref.WeakValueDictionary()
        self.inputs=SimpleQueue()
        self.streak=0
        self.jobs={}
        self.order=[]
        self.binding=defaultdict(dict)
        self.funcs={}
        self.focus=self.grab=None
        self.stack=[]
        self.notify=threading.Event()
    def schedule(self,owner,ms,f,args):
        key=next(serial)
        self.jobs[key]=(owner,f,args)
        heapq.heappush(self.order,(time.monotonic()+max(0,ms)*.001,key))
        self.notify.set()
        return key
    def submit_input(self,callback):
        self.inputs.put(callback)
        self.notify.set()
    def tick(self,wait=True):
        if getattr(self,'pumping',False):return
        if getattr(self,'surfaces',0) or getattr(self.root,'_shell_pid',0):
            import win32gui
            win32gui.PumpWaitingMessages()
        self.notify.clear()
        # Scheduled work still gets a turn during sustained keyboard input.
        due=bool(self.order and self.order[0][0]<=time.monotonic())
        if self.streak<4 or not due:
            try:callback=self.inputs.get_nowait()
            except Empty:pass
            else:
                self.streak+=1
                try:callback()
                except Exception:self.root.report_callback_exception(*sys.exc_info())
                return
        self.streak=0
        while self.order:
            t,k=self.order[0]
            delay=t-time.monotonic()
            if delay>0:
                if wait:self.notify.wait(min(delay,.025))
                return
            heapq.heappop(self.order);entry=self.jobs.pop(k,None)
            if entry and entry[0]._alive:
                try:entry[1](*entry[2])
                except Exception:self.root.report_callback_exception(*sys.exc_info())
                return
        if wait:self.notify.wait(.01)
    def globalgetvar(self,n):
        try:return self.vars[str(n)].get()
        except KeyError:raise TclError(str(n))
    def globalsetvar(self,n,v):self.vars[str(n)].set(v)
    def splitlist(self,v):return words(v)
    getboolean=staticmethod(BooleanVar.convert)
    getint=staticmethod(int)
    getdouble=staticmethod(float)
    def call(self,*a):
        if not a:return ''
        if isinstance(a[0],tuple):a=a[0]
        cmd,*args=a
        if callable(cmd):return cmd(*args)
        if cmd in self.funcs:return self.funcs[cmd](*args)
        if cmd=='eval':return self.call(*args)
        if cmd=='tk':return 4/3 if args[0]=='scaling' else 'webview'
        if cmd=='wm':return '0x0'
        if cmd=='font':
            if args[0]=='families':return ('Microsoft YaHei UI','Segoe UI')
            f=Font(font=args[1])
            return ('-family',f.family,'-size',f.size,'-weight',f.weight)
        if cmd=='image':
            im=self.photos.get(str(args[1]))
            return 0 if not im else getattr(im,args[0])()
        if cmd in self.photos:return self.photos[cmd].png()
        if cmd=='trace':
            op,_,name,mode,cb=args
            var=self.vars.get(str(name))
            if var:
                if op=='add':var._callbacks[cb]=self.funcs.get(cb,cb)
                else:var._callbacks.pop(cb,None)
        if cmd=='info':return 'webview'
        if cmd in self.nodes:
            obj=self.nodes[cmd]
            return obj.operation(*args)
        if cmd in ('::cw_native_hud::conceal','::cw_native_hud::restore'):
            for row in args[1]:self.nodes[args[0]].itemconfigure(row[0],state='hidden' if cmd.endswith('conceal') else row[1])
            return ''
        if cmd.startswith('::') and len(args)==2 and str(args[0]) in self.nodes:
            obj=self.nodes[str(args[0])]
            for op in args[1]:obj.operation(*op)
        return ''
    def dooneevent(self,*a):self.tick(False);return 0

class Misc:
    def __init__(self,master=None,cnf=None,**opts):
        self.master=master if master is not None else (None if isinstance(self,Tk) else default)
        self._hub=self.master._hub if self.master is not None else Hub(self)
        self.tk=self._hub
        self._w=((str(self.master).rstrip('.')+'.'+uid()) if self.master is not None else '.')
        self._name=self._w.rsplit('.',1)[-1]
        self._hub.nodes[self._w]=self
        self.children={}
        if self.master is not None:self.master.children[self._name]=self
        self._alive=True
        self._ev=defaultdict(dict)
        self._attrs={}
        self._manager=''
        self._layout={}
        self._seq=0
        self._properties=dict(cnf or {},**opts)
        self._protocol={}
        self._state='normal'
        self._tags=(self._w,type(self).__name__,'all')
        self._title=''
        self._shown=False
        self._geo=[900,680,0,0]
        self._over=False
        self._cmdkeys=set()
    def __str__(self):return self._w
    def _root(self):return self._hub.root
    def nametowidget(self,key):return self.tk.nodes[str(key)]
    _nametowidget=nametowidget
    def register(self,f,*a,**kw):
        name='cb'+uid();self.tk.funcs[name]=f;self._cmdkeys.add(name);return name
    _register=register
    def deletecommand(self,n):self.tk.funcs.pop(n,None);self._cmdkeys.discard(n)
    def getvar(self,n):return self.tk.globalgetvar(n)
    def setvar(self,n,v):return self.tk.globalsetvar(n,v)
    globalgetvar=getvar
    globalsetvar=setvar
    getboolean=staticmethod(BooleanVar.convert)
    getint=staticmethod(int)
    getdouble=staticmethod(float)
    def after(self,ms,func=None,*args):
        if func:return self.tk.schedule(self,ms,func,args)
    def after_idle(self,func,*args):return self.after(0,func,*args)
    def after_cancel(self,k):self.tk.jobs.pop(k,None)
    def mainloop(self):
        while self._alive:
            self.tk.tick()
    def wait_window(self,win=None):
        while self._alive and (win or self)._alive:self.tk.tick()
    def wait_variable(self,var):
        done=[]
        k=var.trace_add('write',lambda *a:done.append(1))
        try:
            while not done and self._alive:self.tk.tick()
        finally:var.trace_remove('write',k)
    def wait_visibility(self,*a):pass
    def update(self):self.tk.tick(False)
    def update_idletasks(self):
        if getattr(self,'_surface',None):self._surface.draw()
    def report_callback_exception(self,*args):traceback.print_exception(*args)
    def _options(self,cnf,kw=None):
        return tuple(v for k,val in _cnfmerge((cnf,kw)).items() for v in ('-'+k,val))
    def cget(self,key):
        key=key.lstrip('-')
        if key=='from':return self._properties.get('from_',self._properties.get('from',0))
        if key=='scrollregion' and isinstance(self._properties.get(key),(tuple,list)):
            return ' '.join(map(str,self._properties[key]))
        if key in self._properties:return self._properties[key]
        if key in ('bg','background'):return self._properties.get('bg',self._properties.get('background','#171b27'))
        if key in ('fg','foreground'):return self._properties.get('fg',self._properties.get('foreground','#ededed'))
        if key in ('width','height','borderwidth','padx','pady','highlightthickness','bd','wraplength','value','length'):return 0
        return dict(state='normal',font=('Microsoft YaHei UI',10),anchor='center',orient='horizontal',resolution=1,maximum=100,onvalue=1,offvalue=0,values=(),show=('tree','headings') if isinstance(self,Treeview) else '',columns=(),to=100).get(key,'')
    __getitem__=cget
    def __setitem__(self,key,v):self.configure(**{key:v})
    def keys(self):return set(self._properties)|set('bg fg text image width height font state background foreground'.split())
    def configure(self,cnf=None,**kw):
        if isinstance(cnf,str):return (cnf,'','','',self.cget(cnf))
        if not cnf and not kw:return {k:(k,'','','',self.cget(k)) for k in self.keys()}
        self._properties.update(cnf or {},**kw)
    config=configure
    def _manage(self,m,cnf=None,**kw):
        if self._manager!=m:self._seq=next(serial)
        self._manager=m
        self._layout.update(cnf or {},**kw)
        for side,delta in [('before',-1),('after',1)]:
            ref=kw.get(side)
            if isinstance(ref,Misc):self._seq=ref._seq+.01*delta
    def pack(self,cnf=None,**kw):self._manage('pack',cnf,**kw)
    pack_configure=pack_config=pack
    def grid(self,cnf=None,**kw):self._manage('grid',cnf,**kw)
    grid_configure=grid_config=grid
    def place(self,cnf=None,**kw):self._manage('place',cnf,**kw)
    place_configure=place_config=place
    def forget(self,*a):self._manager=''
    pack_forget=grid_forget=place_forget=grid_remove=forget
    def pack_info(self):return dict({'side':'top','fill':'none','expand':False,'padx':0,'pady':0,'in':self.master},**self._layout)
    def grid_info(self):return dict({'row':0,'column':0,'columnspan':1,'rowspan':1},**self._layout)
    place_info=pack_info
    def _slaves(self,m):return sorted([c for c in self.children.values() if c._manager==m],key=lambda v:v._seq,reverse=m!='pack')
    def pack_slaves(self):return self._slaves('pack')
    def grid_slaves(self,**kw):return [v for v in self._slaves('grid') if all(v.grid_info().get(k)==q for k,q in kw.items())]
    def place_slaves(self):return self._slaves('place')
    def _gridconf(self,*a,**kw):return {'weight':0,'minsize':0,'pad':0}
    grid_columnconfigure=grid_rowconfigure=rowconfigure=columnconfigure=_gridconf
    pack_propagate=grid_propagate=lift=lower=tkraise=option_add=option_clear=quit=propagate=nop
    def winfo_exists(self):return self._alive
    def winfo_children(self):return list(self.children.values())
    def winfo_manager(self):return self._manager
    def winfo_toplevel(self):
        n=self
        while n.master is not None and not isinstance(n,Wm):n=n.master
        return n
    def winfo_class(self):return type(self).__name__
    def winfo_parent(self):return str(self.master) if self.master else ''
    def winfo_name(self):return self._name
    def winfo_id(self):return getattr(self,'_native_handle',0)
    def winfo_ismapped(self):return bool(self._alive and (self._shown if isinstance(self,Wm) else self._manager and self.winfo_toplevel()._shown))
    winfo_viewable=winfo_ismapped
    def winfo_reqwidth(self):
        w=asnum(self._properties.get('width',0))
        if isinstance(self,(Frame,Canvas,Wm)):return w or 180
        return w*9 if w else min(500,16+len(str(self._properties.get('text','')))*12)
    def winfo_reqheight(self):
        h=asnum(self._properties.get('height',0))
        if isinstance(self,(Frame,Canvas,Wm)):return h or 38
        return max(26,h*18)
    def winfo_width(self):
        if isinstance(self,Wm):return self._geo[0]
        return max(1,asnum(self._layout.get('width')) or (round(float(self._layout.get('relwidth',0) or 0)*self.master.winfo_width()) if self._layout.get('relwidth') else self.winfo_reqwidth()))
    def winfo_height(self):
        if isinstance(self,Wm):return self._geo[1]
        return max(1,asnum(self._layout.get('height')) or (round(float(self._layout.get('relheight',0) or 0)*self.master.winfo_height()) if self._layout.get('relheight') else self.winfo_reqheight()))
    def winfo_x(self):return self._geo[2] if isinstance(self,Wm) else asnum(self._layout.get('x'))
    def winfo_y(self):return self._geo[3] if isinstance(self,Wm) else asnum(self._layout.get('y'))
    def winfo_rootx(self):return self.winfo_x()+(self.master.winfo_rootx() if self.master and not isinstance(self,Wm) else 0)
    def winfo_rooty(self):return self.winfo_y()+(self.master.winfo_rooty() if self.master and not isinstance(self,Wm) else 0)
    def winfo_geometry(self):return f'{self.winfo_width()}x{self.winfo_height()}+{self.winfo_x()}+{self.winfo_y()}'
    def winfo_screenwidth(self):return self._root()._geo[0]
    def winfo_screenheight(self):return self._root()._geo[1]
    def winfo_rgb(self,c):return tuple(n*257 for n in ImageColor.getrgb(c))
    def winfo_fpixels(self,n):return float(str(n).rstrip('ip'))*(96 if str(n).endswith('i') else 4/3 if str(n).endswith('p') else 1)
    def winfo_pixels(self,n):return round(self.winfo_fpixels(n))
    def winfo_pointerxy(self):return (0,0)
    def winfo_containing(self,*a,**kw):return None
    winfo_pointerx=winfo_pointery=winfo_vrootx=winfo_vrooty=zero
    winfo_vrootwidth=winfo_screenwidth
    winfo_vrootheight=winfo_screenheight

    def _bind(self,key,seq,f,add):
        d=self.tk.binding[key] if key else self._ev
        if seq is None:return tuple(d)
        if f is None:return next(iter(d.get(seq,{})), '')
        if not add:d[seq]={}
        i=uid();d.setdefault(seq,{})[i]=f;return i
    def bind(self,sequence=None,func=None,add=None):return self._bind(None,sequence,func,add)
    def bind_all(self,sequence=None,func=None,add=None):return self._bind('all',sequence,func,add)
    def bind_class(self,key,sequence=None,func=None,add=None):return self._bind(key,sequence,func,add)
    def unbind(self,sequence,funcid=None):
        if funcid:self._ev.get(sequence,{}).pop(funcid,None)
        else:self._ev.pop(sequence,None)
    def unbind_all(self,seq):self.tk.binding['all'].pop(seq,None)
    def unbind_class(self,key,seq):self.tk.binding[key].pop(seq,None)
    def bindtags(self,tags=None):
        if tags is not None:self._tags=tags
        return self._tags
    def event_generate(self,seq,**kw):
        evt=NS(widget=self,x=0,y=0,x_root=0,y_root=0,width=self.winfo_width(),height=self.winfo_height(),state=0,time=0,num=1,delta=0,keysym=seq.strip('<>').split('-')[-1],char='',type=seq.strip('<>'))
        vars(evt).update(kw)
        for name in self._tags:
            reg=self._ev if name==self._w else self.tk.binding.get(name,{})
            for f in tuple(reg.get(seq,{}).values()):
                if callable(f) and f(evt)=='break':return
    def focus_set(self):
        if self.tk.focus is not self:
            prev=self.tk.focus;self.tk.focus=self
            if prev and prev._alive:prev.event_generate('<FocusOut>')
            self.event_generate('<FocusIn>')
    focus_force=focus=focus_set
    def focus_get(self):return self.tk.focus
    focus_displayof=focus_get
    def grab_set(self):self.tk.grab=self
    grab_set_global=grab_set
    def grab_current(self):return self.tk.grab
    def grab_release(self):
        if self.tk.grab is self:self.tk.grab=None
    def destroy(self):
        if not self._alive:return
        self._alive=False
        if getattr(self,'_surface',None):
            self._surface.close();self._surface=None;self.tk.surfaces-=1
        for c in list(self.children.values()):c.destroy()
        self.event_generate('<Destroy>')
        if self.master:self.master.children.pop(self._name,None)
        if self.tk.focus is self:self.tk.focus=None
        self.grab_release()
        self.tk.nodes.pop(self._w,None)
        for k in self._cmdkeys:self.tk.funcs.pop(k,None)
        self._ev.clear()
    def clipboard_clear(self):self.tk.clip=''
    def clipboard_append(self,s):
        import win32clipboard as cb
        self.tk.clip=getattr(self.tk,'clip','')+s
        cb.OpenClipboard()
        try:cb.EmptyClipboard();cb.SetClipboardText(self.tk.clip,cb.CF_UNICODETEXT)
        finally:cb.CloseClipboard()
    def clipboard_get(self):return getattr(self.tk,'clip','')
    def operation(self,op,*a):
        if op=='cget':return self.cget(a[0])
        if op=='configure':return self.configure(**dict(zip((str(x)[1:] for x in a[::2]),a[1::2])))
        return ''
    def state(self,spec=None):
        if spec:
            if 'disabled' in spec:self['state']='disabled'
            if '!disabled' in spec:self['state']='normal'
        return (self['state'],)
    def instate(self,spec):return all(x in self.state() for x in spec)
    def xview(self,*a):return (0.,1.)
    yview=xview
    xview_moveto=yview_moveto=xview_scroll=yview_scroll=see=bell=nop

BaseWidget=Widget=Misc
class Wm(Misc):
    def wm_title(self,s=None):
        if s is not None:self._title=s
        return self._title
    title=wm_title
    def geometry(self,s=None):
        if s:
            match=re.fullmatch(r'(?:(\d+)x(\d+))?(?:([+-]\d+)([+-]\d+))?',s.replace('+-','-'))
            if match:self._geo=[int(v) if v else old for v,old in zip(match.groups(),self._geo)]
        return self.winfo_geometry()
    wm_geometry=geometry
    def attributes(self,*a,**kw):
        if len(a)==1:return self._attrs.get(a[0],1. if a[0]=='-alpha' else False)
        self._attrs.update(zip(a[::2],a[1::2]));self._attrs.update(kw)
        if getattr(self,'_surface',None):
            self._surface.refresh()
            if self._shown:self._surface.draw()
    wm_attributes=attributes
    def protocol(self,k,f=None):
        if f:self._protocol[k]=f
        return self._protocol.get(k,'')
    wm_protocol=protocol
    def deiconify(self):
        if self._alive and not self._shown:
            self._shown=True;self._state='normal';self.event_generate('<Map>')
            if getattr(self,'_surface',None):self._surface.show()
    def withdraw(self):
        self._state='withdrawn'
        if getattr(self,'_surface',None):self._surface.hide()
        if self._shown:self._shown=False;self.event_generate('<Unmap>')
    def iconify(self):self.withdraw();self._state='iconic'
    def state(self,v=None):
        if v in ('normal','zoomed'):self.deiconify()
        if v:self._state=v
        return self._state
    wm_state=state
    def overrideredirect(self,v=None):
        if v is not None:self._over=v
        return self._over
    wm_overrideredirect=overrideredirect
    def minsize(self,*a):
        if a:self._min=a
        return getattr(self,'_min',(1,1))
    def maxsize(self,*a):return (8192,8192)
    transient=resizable=wm_transient=iconbitmap=iconphoto=wm_iconbitmap=wm_iconphoto=nop
class Tk(Wm):
    def __init__(self,*a,**kw):
        global default
        super().__init__(**kw);default=self
class Toplevel(Wm):
    def winfo_id(self):
        if getattr(self,'_display_layer',False) and self._alive and not getattr(self,'_surface',None):
            from v5_paint import Surface
            self._surface=Surface(self)
            self.tk.surfaces=getattr(self.tk,'surfaces',0)+1
            self._native_handle=self._surface.hwnd
        return super().winfo_id()
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        self._shown=True
        self.after_idle(lambda:self.event_generate('<Map>') if self._shown else None)
class Frame(Misc):pass
class LabelFrame(Frame):pass
class Label(Misc):pass
class Message(Label):pass
class Button(Misc):
    def invoke(self):
        if self.cget('state')!='disabled':
            f=self.cget('command')
            if f:return self.tk.call(f)
class Checkbutton(Misc):
    def invoke(self):
        if self['state']=='disabled':return
        v=self['variable']
        if v:self.setvar(v,self['offvalue'] if str(self.getvar(v))==str(self['onvalue']) or self.getvar(v)==self['onvalue'] else self['onvalue'])
        if self['command']:return self.tk.call(self['command'])
    def select(self):self.setvar(self['variable'],self['onvalue'])
    def deselect(self):self.setvar(self['variable'],self['offvalue'])
class Radiobutton(Misc):
    def invoke(self):
        if self['state']=='disabled':return
        if self['variable']:self.setvar(self['variable'],self['value'])
        if self['command']:return self.tk.call(self['command'])
class Menubutton(Misc):pass
class OptionMenu(Menubutton):
    def __init__(self,master,var,*options,command=None,**kw):
        super().__init__(master,textvariable=var,**kw)
        self['menu']=m=Menu(self)
        for v in options:m.add_command(label=v,command=lambda x=v:(var.set(x),command and command(x)))
class Menu(Misc):
    def __init__(self,*a,**kw):super().__init__(*a,**kw);self._entries=[]
    def add(self,itemType,cnf=None,**kw):self._entries.append(dict(cnf or {},_type=itemType,**kw))
    def add_command(self,**kw):self.add('command',kw)
    def add_checkbutton(self,**kw):self.add('checkbutton',kw)
    def add_radiobutton(self,**kw):self.add('radiobutton',kw)
    def add_cascade(self,**kw):self.add('cascade',kw)
    def add_separator(self):self.add('separator')
    def index(self,i):return (len(self._entries)-1 if self._entries else None) if i=='end' else int(i)
    def entrycget(self,i,k):return self._entries[self.index(i)].get(k,'')
    def entryconfigure(self,i,cnf=None,**kw):self._entries[self.index(i)].update(cnf or {},**kw)
    entryconfig=entryconfigure
    def type(self,i):return self.entrycget(i,'_type')
    def delete(self,i,j=None):del self._entries[int(i):None if j=='end' else int(j or i)+1]
    def invoke(self,i):
        item=self._entries[int(i)]
        if item.get('state')=='disabled':return
        v=item.get('variable')
        if v:self.setvar(v,item.get('value',not self.getvar(v)))
        if item.get('command'):return self.tk.call(item['command'])
    def tk_popup(self,*a):
        top=Toplevel(self);top.title('选项')
        for i,e in enumerate(self._entries):
            if 'label' in e:Button(top,text=e['label'],command=lambda idx=i:(top.destroy(),self.invoke(idx))).pack()
    post=tk_popup
class Entry(Misc):
    def get(self):return str(self.getvar(self['textvariable'])) if self['textvariable'] else getattr(self,'_entry','')
    def set(self,v):
        if self['textvariable']:self.setvar(self['textvariable'],v)
        else:self._entry=str(v)
    def delete(self,i,j=None):
        text=self.get();self.set(text[:asnum(i)]+('' if j=='end' else text[int(j) if j else asnum(i)+1:]))
    def insert(self,i,s):
        text=self.get();idx=len(text) if i=='end' else asnum(i);self.set(text[:idx]+str(s)+text[idx:])
    def index(self,i):return len(self.get()) if i in ('end','insert') else asnum(i)
    selection_range=select_range=selection_clear=icursor=nop
    selection_present=zero
class Spinbox(Entry):pass
class Combobox(Entry):
    def current(self,i=None):
        if i is not None:self.set(self['values'][i])
        return list(self['values']).index(self.get()) if self.get() in self['values'] else -1
class Scale(Misc):
    def get(self):return self.getvar(self['variable']) if self['variable'] else self['value']
    def set(self,v):
        if self['variable']:self.setvar(self['variable'],v)
        else:self['value']=v
        if self['command']:self.tk.call(self['command'],v)
class Progressbar(Misc):
    start=stop=nop
class Scrollbar(Misc):
    set=nop
class Listbox(Misc):
    def __init__(self,*a,**kw):super().__init__(*a,**kw);self._rows=[];self._selected=set()
    def size(self):return len(self._rows)
    def index(self,i):return len(self._rows) if i=='end' else asnum(i)
    def insert(self,i,*rows):
        n=self.index(i);self._rows[n:n]=rows
    def delete(self,i,j=None):
        del self._rows[self.index(i):self.index(i if j is None else j)+1];self._selected.clear()
    def get(self,i,j=None):return self._rows[self.index(i)] if j is None else self._rows[self.index(i):self.index(j)+1]
    def curselection(self):return sorted(self._selected)
    def selection_set(self,i,j=None):self._selected.update(range(self.index(i),min(self.index(i if j is None else j)+1,self.size())))
    def selection_clear(self,*a):self._selected.clear()
    select_set=selection_set
    select_clear=selection_clear
    activate=itemconfig=itemconfigure=nop
class Text(Misc):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self._spans=[];self._tklinks={};self._img={};self._marks={}
    def insert(self,i,s,tags=(),*args):
        self._spans.append(('text',str(s),words(tags)))
        for text,styles in zip(args[::2],args[1::2]):self._spans.append(('text',str(text),words(styles)))
    def delete(self,*a):self._spans.clear();self._img.clear()
    def get(self,*a):return ''.join(t for k,t,_ in self._spans if k=='text')
    def dump(self,*a,**kw):return [(k,t,f'{i+1}.0') for i,(k,t,tags) in enumerate(self._spans)]
    def winfo_width(self):return max(760,super().winfo_width())
    def tag_names(self,i=None):
        if str(i).startswith('@'):i=str(int(i.split(',')[1])//20)
        pos=asnum(i)-1
        return self._spans[pos][2] if 0<=pos<len(self._spans) else ()
    def mark_unset(self,*names):
        for name in names:self._marks.pop(name,None)
    def image_configure(self,name,**kw):self._img[name]=kw['image']
    def image_create(self,i,**kw):
        name=kw.get('name') or str(kw['image'])
        self._img[name]=kw['image']
        at=max(0,asnum(self._marks.get(i,self.index(i)))-1)
        self._spans.insert(at,('image',name,()))
        for key,old in self._marks.items():
            if asnum(old)>at+1:self._marks[key]=str(asnum(old)+1)+'.0'
        return name
    def image_cget(self,n,k):return self._img[n]
    def window_create(self,i,**kw):self._spans.append(('window',str(kw['window']),()))
    def tag_bind(self,k,seq,f,*a,**kw):self._tklinks[k,seq]=f
    def index(self,i):return f'{len(self._spans)+1}.0' if i in ('end','end-1c','insert') else i
    def mark_set(self,k,i):self._marks[k]=self.index(i)
    def tag_ranges(self,k):return tuple(q for i,(_,_,tags) in enumerate(self._spans,1) if k in tags for q in (f'{i}.0',f'{i}.1'))
    def bbox(self,index):return (0,asnum(index)*20,120,20)
    def event_generate(self,seq,**kw):
        if seq=='<Button-1>' and kw.get('y'):
            for tag in self.tag_names(str(kw['y']//20)):
                fn=self._tklinks.get((tag,seq))
                if fn:return fn(NS(widget=self,**kw))
        return super().event_generate(seq,**kw)
    tag_configure=tag_config=tag_remove=tag_add=tag_delete=mark_gravity=edit_modified=edit_reset=nop
class PanedWindow(Frame):
    def add(self,w,**kw):w.pack(**kw)
    def panes(self):return tuple(map(str,self.pack_slaves()))
    sashpos=zero
class Notebook(PanedWindow):
    def tabs(self):return self.panes()
    def select(self,i=None):
        if i is not None:self._tab=i;self.event_generate('<<NotebookTabChanged>>')
        return str(getattr(self,'_tab',next(iter(self.tabs()),'')))
    def tab(self,i,k=None,**kw):
        w=self.nametowidget(str(i));w._layout.update(kw)
        return w._layout.get(k,'') if k else w._layout
    def index(self,i):return self.tabs().index(str(i))
class Style:
    def __init__(self,*a,**kw):pass
    def theme_use(self,*a):return 'clam'
    def theme_names(self):return ('clam',)
    def lookup(self,*a,**kw):return ''
    configure=map=layout=nop

class Treeview(Misc):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        self._items={};self._branches=defaultdict(list);self._selection=();self._focus='';self._headers=defaultdict(dict);self._columns=defaultdict(dict)
    def column(self,k,option=None,**kw):
        c=self._columns[k];c.update(kw);return c.get(option,120) if option else c
    def heading(self,k,option=None,**kw):
        c=self._headers[k];c.update(kw);return c.get(option,'') if option else c
    def insert(self,parent,index,iid=None,**kw):
        k=str(iid) if iid is not None else uid()
        self._items[k]=dict(values=(),text='',image=(),open=False,tags=(),parent=parent)
        self.item(k,**kw);self.move(k,parent,index);return k
    def item(self,k,option=None,**kw):
        c=self._items[str(k)]
        if 'image' in kw:kw['image']=words(kw['image'])
        c.update(kw)
        return c.get(option,'') if option else c
    def set(self,k,col=None,value=None):
        row=dict(zip(self['columns'],self.item(k,'values')))
        if value is not None:
            row[col]=value;self.item(k,values=tuple(row.get(c,'') for c in self['columns']))
        return row.get(col,'') if col is not None else row
    def move(self,k,parent,index):
        self.detach(k);ls=self._branches[parent];ls.insert(len(ls) if index=='end' else int(index),k);self._items[k]['parent']=parent
    def detach(self,*keys):
        for k in keys:
            ls=self._branches[self.parent(k)]
            if k in ls:ls.remove(k)
    def delete(self,*keys):
        for k in _flatten(keys):
            if not self.exists(k):continue
            self.delete(*self.get_children(k));self.detach(k);self._items.pop(k);self._branches.pop(k,None)
            self._selection=tuple(x for x in self._selection if x!=k)
    def get_children(self,item=None):return tuple(self._branches[item or ''])
    def exists(self,k):return k in self._items
    def prev(self,k):
        i=self.index(k)
        return self.get_children(self.parent(k))[i-1] if i else ''
    def next(self,k):
        ls=self.get_children(self.parent(k));i=self.index(k)+1
        return ls[i] if i<len(ls) else ''
    def parent(self,k):return self._items[k]['parent']
    def index(self,k):return self._branches[self.parent(k)].index(k)
    def focus(self,k=None):
        if k is not None:self._focus=k
        return self._focus
    def selection(self):return self._selection
    def selection_set(self,*a):
        old=self._selection;self._selection=tuple(_flatten(a))
        if old!=self._selection:self.after_idle(self.event_generate,'<<TreeviewSelect>>')
    def selection_remove(self,*a):self.selection_set(*(i for i in self._selection if i not in a))
    def selection_add(self,*a):self.selection_set(*self._selection,*a)
    tag_configure=tag_bind=nop
ttk=NS(Widget=Misc,Button=Button,Checkbutton=Checkbutton,Combobox=Combobox,Entry=Entry,Frame=Frame,Label=Label,LabelFrame=LabelFrame,Menubutton=Menubutton,Notebook=Notebook,Panedwindow=PanedWindow,Progressbar=Progressbar,Radiobutton=Radiobutton,Scale=Scale,Scrollbar=Scrollbar,Spinbox=Spinbox,Style=Style,Treeview=Treeview)
@lru_cache(128)
def typeface(size,bold,family=''):
    pixels=max(1,min(size,300))
    if family=='Zpix':
        location=getattr(sys,'_MEIPASS',os.path.dirname(os.path.abspath(__file__)))
        try:return ImageFont.truetype(os.path.join(location,'assets','building_cards','fonts','fusion.ttf'),pixels)
        except OSError:pass
    return ImageFont.truetype('msyhbd.ttc' if bold else 'msyh.ttc',pixels)
@lru_cache(4096)
def measure(text,size,bold,family=''):return round(typeface(size,bold,family).getlength(text))
class Font:
    def __init__(self,root=None,font=None,**kw):
        spec=words(font) if not isinstance(font,Font) else (font.family,font.size,font.weight)
        self.family=kw.get('family',spec[0] if spec else 'Microsoft YaHei UI')
        self.size=asnum(kw.get('size',spec[1] if len(spec)>1 else 10)) or 10
        self.weight=kw.get('weight','bold' if 'bold' in spec else 'normal')
        self.px=abs(self.size) if self.size<0 else round(self.size*4/3)
    def measure(self,text,displayof=None):return measure(str(text),self.px,self.weight=='bold',self.family)
    def metrics(self,key=None,**kw):
        metrics=dict(linespace=self.px+4,ascent=self.px,descent=4,fixed=0)
        return metrics[key] if key else metrics
    def actual(self,k=None,**kw):return vars(self)[k] if k else vars(self)
    cget=actual
    def configure(self,**kw):self.__init__(font=self,**kw)
    config=configure
font=NS(Font=Font)
class PhotoImage:
    revision=0
    def __init__(self,image=None,master=None,**kw):
        self._id='im'+uid()
        if 'file' in kw:image=Image.open(kw['file'])
        if 'data' in kw:
            data=kw['data']
            if not isinstance(data,bytes) or not data.startswith((b'\x89PNG',b'GIF')):data=base64.b64decode(data)
            image=Image.open(io.BytesIO(data))
        self.im=image.convert('RGBA') if image is not None else Image.new('RGBA',(int(kw.get('width',1)),int(kw.get('height',1))))
        self._data=None
        self.tk=(master or default).tk;self.tk.photos[self._id]=self
    def __str__(self):return self._id
    def width(self):return self.im.width
    def height(self):return self.im.height
    def paste(self,image):
        self.im=image.convert('RGBA');self._data=None
        self.revision+=1
        self.tk.photo_version=getattr(self.tk,'photo_version',0)+1
    def copy(self):return PhotoImage(self.im)
    def subsample(self,x,y=None):return PhotoImage(self.im.resize((max(1,self.width()//x),max(1,self.height()//(y or x)))))
    def zoom(self,x,y=None):return PhotoImage(self.im.resize((self.width()*x,self.height()*(y or x)),0))
    def png(self):
        if self._data is None:
            buf=io.BytesIO();self.im.save(buf,'PNG');self._data=buf.getvalue()
        return self._data
    def put(self,color,to=None,**kw):
        self._data=None
        self.revision+=1
        self.tk.photo_version=getattr(self.tk,'photo_version',0)+1
        if str(color).startswith('#'):self.im.paste(color,to if to and len(to)==4 else (0,0,*self.im.size))
    def get(self,x,y):return self.im.getpixel((x,y))[:3]
    def transparency_get(self,x,y):return self.im.getpixel((x,y))[-1]==0
def getimage(p):return p.im.copy()
def anchor_box(x,y,w,h,a):
    l=x if 'w' in a else x-w if 'e' in a and a!='center' else x-w/2
    t=y if 'n' in a and a!='center' else y-h if 's' in a else y-h/2
    # Ties-to-even would move an odd-width label by two pixels, then zero.
    x0,y0=math.floor(l+.5),math.floor(t+.5)
    return x0,y0,x0+w,y0+h
def _item_defaults(kind):
    # RetainedHUDCanvas caches this set once per shape kind. Every item can
    # change groups even if the very first instance had no tags at all.
    return dict(tags=(),fill='black' if kind in ('line','text','polygon') else '',
                outline='black' if kind in ('rectangle','arc','oval') else '',
                width=0 if kind in ('window','text') else 1,font=('Microsoft YaHei UI',10),
                anchor='center',state='normal',text='',image='',justify='left',angle=0,
                dash=(),stipple='',offset='',activewidth=0,dashoffset=0)

class Canvas(Misc):
    _version=0
    _shift=(0,0)
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        self._scene={};self._offs=[0,0];self._ids=itertools.count(1);self._tag_events={}
    def _create(self,kind,args,kw):
        self._version+=1
        if args and isinstance(args[-1],dict):kw=dict(args[-1],**kw);args=args[:-1]
        c=list(_flatten(args));i=next(self._ids)
        self._scene[i]=[kind,c,dict(kw)]
        if kind=='window' and isinstance(kw.get('window'),Misc):kw['window']._manager='canvas'
        return i
    def find_all(self):return tuple(self._scene)
    def find_above(self,k):
        ids=Canvas.find_withtag(self,k)
        if not ids:return ()
        stack=tuple(self._scene)
        pos=stack.index(ids[-1])+1
        return stack[pos:pos+1]
    def find_withtag(self,k):
        if k=='all':return tuple(self._scene)
        if isinstance(k,int) or str(k).isdigit():return (int(k),) if int(k) in self._scene else ()
        return tuple(i for i in self._scene if k in Canvas.gettags(self,i))
    def gettags(self,k):return words(self._scene[k][2].get('tags',())) if k in self._scene else ()
    def addtag_withtag(self,tag,k):
        self._version+=1
        for i in Canvas.find_withtag(self,k):self._scene[i][2]['tags']=(*Canvas.gettags(self,i),tag)
    def dtag(self,k,t=None):
        self._version+=1
        for i in Canvas.find_withtag(self,k):self._scene[i][2]['tags']=tuple(x for x in Canvas.gettags(self,i) if x!=(t or k))
    def delete(self,*keys):
        self._version+=1
        for k in keys:
            for i in Canvas.find_withtag(self,k):self._scene.pop(i,None)
    def type(self,k):return self._scene[k][0] if k in self._scene else ''
    def coords(self,k,*args):
        ids=Canvas.find_withtag(self,k)
        if not ids:return []
        if args:
            self._version+=1
            self._scene[ids[0]][1]=list(_flatten(args))
        return list(self._scene[ids[0]][1])
    def itemcget(self,k,key):
        ids=Canvas.find_withtag(self,k)
        if not ids:return ''
        kind,c,p=self._scene[ids[0]]
        return p[key] if key in p else _item_defaults(kind).get(key,'')
    def itemconfigure(self,k,cnf=None,**kw):
        ids=Canvas.find_withtag(self,k)
        if not ids:return {}
        if isinstance(cnf,str):
            kind=self._scene[ids[0]][0]
            return (cnf,'','',_item_defaults(kind).get(cnf,''),self.itemcget(k,cnf))
        if not cnf and not kw:
            kind,_,p=self._scene[ids[0]]
            defaults=_item_defaults(kind)
            return {x:(x,'','',defaults.get(x,''),p.get(x,defaults.get(x,''))) for x in defaults.keys()|p.keys()}
        self._version+=1
        for i in ids:self._scene[i][2].update(cnf or {},**kw)
    itemconfig=itemconfigure
    def move(self,k,dx,dy):
        if k=='__hud_world' and int(dx)==dx and int(dy)==dy:
            self._shift=self._shift[0]+int(dx),self._shift[1]+int(dy)
            # Integer pans do not change membership. Any canvas mutation
            # that edits items, tags or stacking advances the scene version.
            if getattr(self,'_pan_version',None)!=self._version:
                self._pan_ids=Canvas.find_withtag(self,k)
                self._pan_version=self._version
            ids=self._pan_ids
        else:
            self._version+=1
            ids=Canvas.find_withtag(self,k)
        for i in ids:
            pts=self._scene[i][1]
            if len(pts)==4:
                pts[:]=float(pts[0])+dx,float(pts[1])+dy,float(pts[2])+dx,float(pts[3])+dy
            elif len(pts)==2:
                pts[:]=float(pts[0])+dx,float(pts[1])+dy
            else:
                self._scene[i][1]=[float(n)+(dy if j%2 else dx) for j,n in enumerate(pts)]
    def _box(self,i):
        kind,c,p=self._scene[i]
        if len(c)<2 or p.get('state')=='hidden':return None
        if len(c)>2:return (math.floor(min(c[::2])),math.floor(min(c[1::2])),math.ceil(max(c[::2]))+1,math.ceil(max(c[1::2]))+1)
        if kind=='text':
            f=Font(font=p.get('font'));ls=str(p.get('text','')).split('\n')
            w=max(map(f.measure,ls))+2;h=f.metrics('linespace')*len(ls)
        elif kind=='image':
            im=self.tk.photos.get(str(p.get('image')));w,h=im.im.size if im else (1,1)
        else:w,h=asnum(p.get('width')) or 120,asnum(p.get('height')) or 30
        return anchor_box(*c,w,h,p.get('anchor','center'))
    def bbox(self,*keys):
        boxes=[v for k in keys for i in Canvas.find_withtag(self,k) if (v:=self._box(i))]
        return (min(x[0] for x in boxes),min(x[1] for x in boxes),max(x[2] for x in boxes),max(x[3] for x in boxes)) if boxes else None
    def find_overlapping(self,x,y,r,b):
        return tuple(i for i in self._scene if (q:=self._box(i)) and q[0]<=r and q[2]>=x and q[1]<=b and q[3]>=y)
    def tag_bind(self,k,event,f,*a,**kw):self._tag_events[k,event]=f
    def _stack_items(self,k,ref,above):
        self._version+=1
        ids=Canvas.find_withtag(self,k)
        if not ids:return
        order=list(self._scene)
        anchors=Canvas.find_withtag(self,ref) if ref is not None else ()
        if set(anchors)&set(ids):return
        for i in ids:order.remove(i)
        pos=(order.index(anchors[-1])+1 if above else order.index(anchors[0])) if anchors else len(order) if above else 0
        order[pos:pos]=ids
        self._scene={i:self._scene[i] for i in order}
    def tag_raise(self,k,above=None):self._stack_items(k,above,True)
    def tag_lower(self,k,below=None):self._stack_items(k,below,False)
    lift=tkraise=tag_raise
    lower=tag_lower
    def canvasx(self,x,*a):return x+self._offs[0]
    def canvasy(self,y,*a):return y+self._offs[1]
    def _view(self,axis,*args):
        size=self.winfo_height() if axis else self.winfo_width()
        region=words(self['scrollregion'])
        lo=asnum(region[axis]) if len(region)==4 else 0
        extent=max(size,asnum(region[axis+2])-lo) if len(region)==4 else size
        if args:self._offs[axis]=lo+max(0,min(extent-size,round(float(args[-1])*extent)))
        start=(self._offs[axis]-lo)/extent;return start,min(1,start+size/extent)
    def yview(self,*a):return self._view(1,*a)
    def xview(self,*a):return self._view(0,*a)
    def xview_moveto(self,f):self.xview('moveto',f)
    def yview_moveto(self,f):
        self.yview('moveto',f)
        fn=self.cget('yscrollcommand')
        if fn:self.tk.call(fn,*self.yview())
    def operation(self,op,*a):
        if op=='itemconfigure':return Canvas.itemconfigure(self,a[0],**dict(zip((s[1:] for s in a[1::2]),a[2::2])))
        if op in ('coords','raise','lower','delete','move'):return getattr(Canvas,{'raise':'tag_raise'}.get(op,op))(self,*a)
        return super().operation(op,*a)
    def raster_key(self):
        return self._version, self._shift, getattr(self.tk, 'photo_version', 0)

    def planes(self):
        out=[]
        for i in self._scene:
            state=self.itemcget(i,'state')
            if state=='hidden':continue
            q=self._box(i);ts=Canvas.gettags(self,i)
            frag=1 if 'kingdom_information_fragment' in ts else 2 if 'enemy_composition_fragment' in ts else 0
            plane=next((t for t in ts if t.startswith(('__hud_actor_','__hud_ridge_'))),'world') if '__hud_world' in ts else 'map' if '__hud_map' in ts or frag else 'fixed'
            if q:out.append((i,state,plane,q,frag))
        # Reuse only the latest layout. Integer pans do not increment _version.
        self._raster_bounds = self.raster_key(), {row[0]:row[3] for row in out}
        return tuple(out)
for kind in ('rectangle','arc','line','polygon','text','window','image','oval','bitmap'):
    setattr(Canvas,'create_'+kind,lambda self,*a,_k=kind,**kw:self._create(_k,a,kw))

def _show(title=None,message=None,_icon=None,_type=None,**kw):
    parent=kw.get('parent') or default
    top=Toplevel(parent);top.title(title or 'Crownwatch')
    Label(top,text=message).pack()
    if kw.get('detail'):Label(top,text=kw['detail']).pack()
    result=['no']
    def close(v):result[0]=v;top.destroy()
    if _type in ('yesno','okcancel'):
        Button(top,text='取消',command=lambda:close('no')).pack()
    Button(top,text='确认',command=lambda:close('yes')).pack()
    parent.wait_window(top)
    return result[0]
def ask(*a,**kw):return messagebox._show(*a,_type='yesno',**kw)=='yes'
simpledialog=NS()
messagebox=NS(_show=_show,NO='no',QUESTION='question',WARNING='warning',askyesno=ask,askokcancel=ask,showerror=_show,showinfo=_show,showwarning=_show)
def filepicker(*,folder=False,save=False,multiple=False,**kw):
    import win32gui,win32con
    if folder:
        from win32com.shell import shell,shellcon
        p=shell.SHBrowseForFolder(0,None,kw.get('title',''),shellcon.BIF_RETURNONLYFSDIRS|shellcon.BIF_NEWDIALOGSTYLE)[0]
        return os.fsdecode(shell.SHGetPathFromIDList(p)) if p else ''
    flags=win32con.OFN_NOCHANGEDIR|win32con.OFN_EXPLORER|(win32con.OFN_OVERWRITEPROMPT if save else win32con.OFN_FILEMUSTEXIST)
    if multiple:flags|=win32con.OFN_ALLOWMULTISELECT
    try:
        pick=win32gui.GetSaveFileNameW if save else win32gui.GetOpenFileNameW
        value=pick(Title=kw.get('title',''),File=kw.get('initialfile',''),InitialDir=kw.get('initialdir',''),DefExt=kw.get('defaultextension','').lstrip('.'),Flags=flags)[0]
    except win32gui.error:return () if multiple else ''
    parts=value.rstrip('\0').split('\0')
    return tuple(os.path.join(parts[0],s) for s in parts[1:]) if len(parts)>1 else (value,) if multiple else value
filedialog=NS(askdirectory=lambda **kw:filepicker(folder=True,**kw),askopenfilename=filepicker,askopenfilenames=lambda **kw:filepicker(multiple=True,**kw),asksaveasfilename=lambda **kw:filepicker(save=True,**kw))
