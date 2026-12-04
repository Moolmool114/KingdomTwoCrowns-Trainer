"""Event-opened HUD widgets and the tiny map control; no engine dependency."""
import tkinter as tk
from tkinter import font as tkfont

BG='#171D23';PANEL='#222A32';TEXT='#E6E8E8';GOLD='#DCC28A';MUTED='#98A6AF'
RULE='#35434A';CYAN='#A7D3DD';GOOD='#A5D8B0';WARN='#E6BD77'
FACE='Microsoft YaHei UI'


def wrapped_lines(value,font,width):
    """Pixel-measured Unicode wrapping; never removes characters or adds dots."""
    width=max(30,int(width));result=[]
    for paragraph in str(value).split('\n'):
        line=''
        for character in paragraph:
            if line and font.measure(line+character)>width:result.append(line);line=''
            line+=character
        result.append(line)
    return tuple(result)


def panel_button(parent,text,command,*,primary=False):
    return tk.Button(parent,text=text,command=command,bg='#2B383D' if primary else BG,
        fg=TEXT,activebackground='#38474D',activeforeground=TEXT,relief='flat',bd=0,
        highlightthickness=0,font=(FACE,-14),padx=12,pady=6,cursor='hand2',takefocus=True)


class QuietScrollbar(tk.Canvas):
    """An eight-pixel thumb; avoids the white Windows scrollbar in dark HUDs."""
    def __init__(self,parent,command):
        super().__init__(parent,bg=BG,width=8,height=1,highlightthickness=0,bd=0)
        self.command=command;self.first=0.;self.last=1.;self._drag=None
        self.thumb=self.create_rectangle(2,0,6,0,fill=RULE,outline='')
        self.bind('<Configure>',lambda e:self.set(self.first,self.last))
        self.bind('<Button-1>',self._press);self.bind('<B1-Motion>',self._move)
        self.bind('<ButtonRelease-1>',lambda e:setattr(self,'_drag',None))

    def set(self,first,last):
        self.first=float(first);self.last=float(last);height=max(1,self.winfo_height())
        if self.last-self.first>=.999:self.itemconfigure(self.thumb,state='hidden');return
        self.itemconfigure(self.thumb,state='normal')
        self.coords(self.thumb,2,self.first*height,6,max(self.first*height+18,self.last*height))

    def _press(self,event):
        height=max(1,self.winfo_height());self._drag=event.y-self.first*height
        if not self.first*height<=event.y<=self.last*height:
            self._drag=0.;self.command('moveto',max(0,min(1,event.y/height)))

    def _move(self,event):
        if self._drag is not None:self.command('moveto',max(0,min(1,(event.y-self._drag)/max(1,self.winfo_height()))))


class SearchResults(tk.Canvas):
    """One retained canvas, bounded to 128 result rows; Listbox-compatible API.

    Names keep their own wrapping lane. Direction and distance always share the
    right edge, so moving eyes down the list answers which location is nearest.
    There are no child widgets per row and no timers or game queries.
    """
    def __init__(self,parent,**kwargs):
        super().__init__(parent,bg=BG,highlightthickness=0,bd=0,height=1,width=1,takefocus=True,**kwargs)
        self.name_font=tkfont.Font(self,family=FACE,size=-15)
        self.meta_font=tkfont.Font(self,family=FACE,size=-13)
        self.number_font=tkfont.Font(self,family='Consolas',size=-14)
        self._rows=();self._selection=None;self._layout_width=0;self._bounds=[]
        self._render_count=0;self._selection_items=();self._items=[];self._distances=[];self._wrap_cache={}
        self._painted_selection=None;self._distance_values=[]
        self.bind('<Configure>',self._resize)
        self.bind('<Button-1>',self._click)
        self.bind('<Up>',lambda e:self._step(-1))
        self.bind('<Down>',lambda e:self._step(1))
        self.bind('<Home>',lambda e:self.selection_set(0))
        self.bind('<End>',lambda e:self.selection_set(len(self._rows)-1))
        self.bind('<MouseWheel>',lambda e:self.yview_scroll(-int(e.delta/120),'units'))

    def set_rows(self,rows,selected=None):
        rows=tuple(rows[:128]);same=bool(self._bounds and tuple(row['name'] for row in rows)==tuple(row['name'] for row in self._rows))
        self._rows=rows;self._selection=selected if selected is not None and 0<=selected<len(self._rows) else (0 if self._rows else None)
        if same:
            self._refresh_visible_distances()
            self._paint_selection();return
        self._draw(max(220,self.winfo_width()))

    def _resize(self,event):
        if event.width!=self._layout_width:self._draw(event.width)

    def _draw(self,width):
        self._layout_width=width;self._render_count+=1;self.delete('all');self._bounds=[];self._items=[];self._distances=[]
        self._painted_selection=None;self._distance_values=[]
        self._selection_items=(self.create_rectangle(0,0,0,0,fill='#27363D',outline=''),
                               self.create_line(12,0,12,0,fill=GOLD,width=1))
        y=0;distance_width=90;name_width=max(80,width-distance_width-44)
        line_height=self.name_font.metrics('linespace')
        for index,row in enumerate(self._rows):
            name=str(row['name']);key=(name,name_width)
            if len(self._wrap_cache)>256:self._wrap_cache.clear()
            lines=self._wrap_cache.get(key)
            if lines is None:lines=self._wrap_cache.setdefault(key,wrapped_lines(name,self.name_font,name_width))
            height=max(46,len(lines)*line_height+20)
            self._bounds.append((y,y+height))
            name_item=self.create_text(24,y+10,text='\n'.join(lines),anchor='nw',font=self.name_font,fill=TEXT)
            self._distances.append(self.create_text(width-16,y+12,text=row['direction'],anchor='ne',font=self.number_font,fill=MUTED))
            self._distance_values.append(row['direction'])
            self.create_line(24,y+height-1,width-16,y+height-1,fill=RULE)
            self._items.append(name_item);y+=height
        if not self._rows:
            from ui_language import tr
            self.create_text(24,24,text=tr('未找到地点'),anchor='nw',font=self.name_font,fill=MUTED)
        self.configure(scrollregion=(0,0,width,max(y,1)),yscrollincrement=23)
        self._paint_selection()

    def _paint_selection(self):
        if not self._selection_items:return
        if self._selection is None:
            for item in self._selection_items:self.itemconfigure(item,state='hidden')
            return
        if self._selection==self._painted_selection:return
        start,end=self._bounds[self._selection]
        self.coords(self._selection_items[0],12,start,self._layout_width-8,end-1)
        self.coords(self._selection_items[1],12,start+10,12,end-10)
        for item in self._selection_items:self.itemconfigure(item,state='normal')
        self.tag_lower(self._selection_items[0]);self.tag_raise(self._selection_items[1])
        if self._painted_selection is not None and self._painted_selection<len(self._items):self.itemconfigure(self._items[self._painted_selection],fill=TEXT)
        self.itemconfigure(self._items[self._selection],fill=GOLD);self._painted_selection=self._selection

    def _refresh_visible_distances(self):
        if not self._bounds:return
        top=self.canvasy(0);bottom=top+self.winfo_height()
        for index,(start,end) in enumerate(self._bounds):
            if start<bottom and end>top:
                value=self._rows[index]['direction']
                if value!=self._distance_values[index]:
                    self.itemconfigure(self._distances[index],text=value);self._distance_values[index]=value

    def yview(self,*args):
        result=super().yview(*args)
        if args:self._refresh_visible_distances()
        return result

    def yview_moveto(self,fraction):
        super().yview_moveto(fraction);self._refresh_visible_distances()

    def yview_scroll(self,number,what):
        super().yview_scroll(number,what);self._refresh_visible_distances()

    def _click(self,event):
        if not getattr(self.winfo_toplevel(),'_advisor_passive',False):
            self.focus_set()
        y=self.canvasy(event.y)
        found=next((i for i,(start,end) in enumerate(self._bounds) if start<=y<end),None)
        if found is not None:self.selection_set(found)

    def _step(self,delta):
        if self._rows:self.selection_set(max(0,min(len(self._rows)-1,(self._selection or 0)+delta)))
        return 'break'

    def selection_set(self,index,*_):
        if not self._rows:return
        index=int(index)
        if not 0<=index<len(self._rows):return
        self._selection=index;self._paint_selection()
        start,end=self._bounds[index];view=self.canvasy(0);height=self.winfo_height()
        total=float(self.cget('scrollregion').split()[-1])
        if start<view:self.yview_moveto(start/max(1,total))
        elif end>view+height:self.yview_moveto(max(0,end-height)/max(1,total))
        self.event_generate('<<ListboxSelect>>')

    def curselection(self):return (self._selection,) if self._selection is not None else ()
    def size(self):return len(self._rows)
    def get(self,index,*_):
        row=self._rows[int(index)];return row['name']+'    '+row['direction']


def detail_layout(row,status,paused=False):
    """Pure visual DTO; all expensive information is supplied by the open query."""
    from advisor_model import CURRENCIES,LOCKS,direction_text
    from map_site_catalog import HERMIT
    if not row:return dict(name='附近暂无可查看的设施',direction='',metrics=(),relations=(),state=None,progress=None)
    origin=row.get('player_x')
    if not isinstance(origin,(int,float)):origin=(status.get('navigation') or {}).get('player_x',row['x'])
    metrics=[];relations=[]
    if row.get('price') is not None:metrics.append(('标价',str(row['price']),CURRENCIES.get(row.get('currency'),'币种未识别')))
    farm=row.get('farm')
    if farm:
        value=lambda n:str(n) if n is not None else '—'
        metrics.append(('马厩坐骑' if farm.get('stable') else '农田地块',value(farm.get('count'))+' / '+value(farm.get('capacity')),
            '基础容量' if not farm.get('stable') and farm.get('capacity_kind','base')=='base' else ''))
    if row.get('next'):relations.append(('下一阶段',str(row['next'])))
    if row.get('next_purpose'):relations.append(('',str(row['next_purpose'])))
    for hermit,name in row.get('upgrades',()):relations.append((HERMIT.get(hermit,'隐士'),str(name)))
    if row.get('garrison') is not None or row.get('blessing'):
        from campaign_reader import detail_relations
        relations.extend(detail_relations(row))
    state=None
    if 'lock_reason' in row:
        reason=row['lock_reason'];state=('交互',('未锁定' if not row.get('locked') else LOCKS[reason] if 0<=reason<len(LOCKS) else '条件未识别'),bool(row.get('locked')))
    elif row.get('lock_error'):state=('交互',str(row['lock_error']),True)
    progress=None;build=row.get('construction')
    if build and build.get('percent',100)<100:
        progress=dict(percent=build['percent'],state='已暂停' if paused else build['state'],assigned=build.get('assigned'))
    return dict(name=str(row['name']),direction=direction_text(row['x']-origin),metrics=tuple(metrics),relations=tuple(relations),state=state,progress=progress)


class DetailPanel(tk.Canvas):
    """Compact visual hierarchy with semantic-text compatibility for reports."""
    def __init__(self,parent,icon_pack='style_1',**kwargs):
        super().__init__(parent,bg=BG,highlightthickness=0,bd=0,height=1,width=1,**kwargs)
        self.title_font=tkfont.Font(self,family=FACE,size=-21,weight='bold')
        self.body_font=tkfont.Font(self,family=FACE,size=-14)
        self.meta_font=tkfont.Font(self,family=FACE,size=-13)
        self.value_font=tkfont.Font(self,family='Consolas',size=-25)
        self._data=None;self._semantic='';self._layout_width=0;self.content_height=140;self._render_count=0
        self._icon_pack=icon_pack if icon_pack!='builtin' else 'style_1';self._icon_key=None;self._icon=None
        self.bind('<Configure>',self._resize)
        self.bind('<MouseWheel>',lambda e:self.yview_scroll(-int(e.delta/120),'units'))

    def get(self,*_):return self._semantic

    def render(self,data,sections):
        if (data,sections)==self._data:return False
        self._data=(data,sections);self._semantic='\n'.join(value for _,value in sections)+'\n'
        self._draw(max(240,self.winfo_width()));return True

    def _resize(self,event):
        if self._data and event.width!=self._layout_width:self._draw(event.width)

    def _draw(self,width):
        from ui_language import tr
        self.delete('all');self._render_count+=1;self._layout_width=width;data=self._data[0]
        x=20;right=width-20;y=14
        def text(value,*,font=None,fill=TEXT,indent=0):
            nonlocal y
            font=font or self.body_font;lines=wrapped_lines(tr(value),font,right-x-indent)
            self.create_text(x+indent,y,text='\n'.join(lines),anchor='nw',font=font,fill=fill)
            y+=len(lines)*font.metrics('linespace');return y
        if data['name']!=self._icon_key:
            self._icon_key=data['name'];self._icon=None
            try:
                from map_icon_assets import REGISTRY
                from PIL import Image,ImageTk
                artwork=REGISTRY.image(self._icon_pack,data['name'])
                if artwork is not None:self._icon=ImageTk.PhotoImage(artwork.resize((36,36),Image.Resampling.NEAREST),master=self)
            except (OSError,ValueError,tk.TclError):pass
        hero_top=y
        if self._icon is not None:
            self.create_image(x,hero_top+3,image=self._icon,anchor='nw');x+=50
        text(data['name'],font=self.title_font);y+=5
        if data['direction']:text(data['direction'],font=self.meta_font,fill=CYAN)
        x=20;y=max(y,hero_top+40)+15
        metrics=data['metrics']
        if metrics:
            self.create_line(x,y,right,y,fill=RULE);y+=14;start=y
            cell_width=(right-x)//len(metrics)
            for i,(label,value,unit) in enumerate(metrics):
                left=x+i*cell_width
                self.create_text(left,start,text=tr(label),anchor='nw',font=self.meta_font,fill=MUTED)
                self.create_text(left,start+21,text=value,anchor='nw',font=self.value_font,fill=TEXT)
                if unit:self.create_text(left,start+54,text=tr(unit),anchor='nw',font=self.meta_font,fill=MUTED)
            y=start+80
        progress=data['progress']
        if progress:
            label=tr('施工')+'  '+str(progress['percent'])+'%'
            self.create_text(x,y,text=label,anchor='nw',font=self.body_font,fill=WARN)
            self.create_text(right,y,text=tr(progress['state']),anchor='ne',font=self.meta_font,fill=WARN);y+=26
            self.create_rectangle(x,y,right,y+7,fill=RULE,outline='')
            self.create_rectangle(x,y,x+(right-x)*max(0,min(100,progress['percent']))/100,y+7,fill=GOLD,outline='');y+=20
            if progress['assigned'] is not None:text(tr('工匠')+'  '+str(progress['assigned']),font=self.meta_font,fill=MUTED);y+=8
        if data['relations']:
            self.create_line(x,y,right,y,fill=RULE);y+=14
            for label,value in data['relations']:
                if label:
                    text(label,font=self.meta_font,fill=MUTED);y+=3
                    text(value,indent=12);y+=11
                else:text(value,font=self.meta_font,fill=MUTED,indent=12);y+=11
        state=data['state']
        if state:
            self.create_line(x,y,right,y,fill=RULE);y+=12
            text(state[0],font=self.meta_font,fill=MUTED);y+=4
            text(state[1],fill=WARN if state[2] else GOOD);y+=8
        self.content_height=max(110,y+10);self.configure(scrollregion=(0,0,width,self.content_height),yscrollincrement=24)


def draw_search_button(canvas,width,height,map_height,font,scope,collapsed=False):
    """Inside the original caption band, preserving map height and terrain."""
    boxes=tuple(b for b in getattr(canvas,'_map_hitboxes',())
                if not (len(b[4])>4 and b[4][4]=='search'))
    if not map_height:
        canvas._map_hitboxes=boxes
        return
    x=width-31;y=height-map_height+(12 if collapsed else 15)
    canvas.create_rectangle(x-13,y-12,x+13,y+12,fill='#25343C',outline='#706D58',width=1,tags='map_search_control')
    # RetainedHUDCanvas retains lines/rectangles/polygons, not Canvas ovals.
    # A closed smooth path therefore reuses one item instead of leaking an oval.
    canvas.create_line(x-7,y-2,x-5.5,y-5.5,x-2,y-7,x+1.5,y-5.5,x+3,y-2,
        x+1.5,y+1.5,x-2,y+3,x-5.5,y+1.5,x-7,y-2,
        fill=GOLD,width=2,smooth=True,tags='map_search_control')
    canvas.create_line(x+2,y+2,x+8,y+8,fill=GOLD,width=2,tags='map_search_control')
    canvas._map_hitboxes=list(boxes)+[(x-15,y-14,x+15,y+14,('map-search','搜索地点',0,0,'search'),scope)]


class SearchHotspot:
    """Handle the displayed map's mouse input without activating a window."""
    def __init__(self,user):
        self.user=user
        self.hwnd=self.shown=None
        self.anchor=None

    def window_for(self, game):
        shown=self.shown
        return self.hwnd if shown and shown[0]==game else None

    def _ensure_window(self):
        import win32con as w
        import win32gui as gui
        # Keep Win32 handling this surface entirely in its standard window
        # procedure. The existing game input listener opens the search panel.
        self.hwnd=gui.CreateWindowEx(w.WS_EX_LAYERED|w.WS_EX_TOOLWINDOW|0x08000000,
            'STATIC', '', w.WS_POPUP|w.SS_NOTIFY|w.SS_BLACKRECT,
            0, 0, 1, 1, 0, 0, gui.GetModuleHandle(None), None)
        gui.SetLayeredWindowAttributes(self.hwnd, 0, 1, w.LWA_ALPHA)

    def sync(self,rect,foreground,frame,scope,*,above=None,panel=None):
        if not rect or not rect[0] or scope is None or not foreground or foreground not in (rect[0],panel):
            self.hide()
            return
        area=getattr(frame,'_map_gesture_area',None)
        hit=next((box for box in reversed(getattr(frame,'_map_hitboxes',()))
                  if len(box[4])>4 and box[4][4]=='search' and box[5]==scope),None)
        if area and area[-1]==scope:
            bounds=area[:4]
        elif hit:
            bounds=hit[:4]
        else:
            self.hide()
            return
        left,top,right,bottom=map(round,bounds)
        key=(rect[0],rect[1]+left,rect[2]+top,right-left+1,bottom-top+1,scope)
        anchor=above if above and self.user.IsWindowVisible(above) else rect[0]
        if key==self.shown and self.anchor==anchor:return
        import pywintypes
        import win32gui
        try:
            if self.hwnd is None:self._ensure_window()
        except pywintypes.error:
            self.close()
            return  # The existing game-window mouse route still opens search.
        game,x,y,w,h,_=key
        self.user.SetWindowPos(self.hwnd,None,x,y,w,h,0x0014)
        from win32_bindings import stack_hud_over_game
        stack_hud_over_game(self.user,self.hwnd,anchor)
        win32gui.ShowWindow(self.hwnd,4)  # SW_SHOWNOACTIVATE
        self.shown=key
        self.anchor=anchor

    def hide(self):
        if self.shown is not None:
            import win32gui
            self.shown=None
            win32gui.ShowWindow(self.hwnd,0)

    def close(self):
        import win32gui
        self.hide()
        if self.hwnd is not None:
            win32gui.DestroyWindow(self.hwnd)
            self.hwnd=None


def panel_geometry(rect,width=470,height=400,map_height=302,kind='search'):
    if rect and len(rect)>=5:
        _,gx,gy,gw,gh=rect[:5]
    else:gx,gy,gw,gh=20,20,1000,760
    width=min(width,max(200,gw-32))
    available=gh-map_height-34 if kind=='search' else gh-40
    height=min(height,max(120,available))
    x=gx+(gw-width)//2 if kind=='search' else gx+max(16,gw-width-28)
    y=gy+max(20,gh-map_height-height-12) if kind=='search' else gy+max(20,min((gh-height)//2,gh-map_height-height-12))
    return int(width),int(height),int(x),int(y)


def make_window(owner,title,close,kind='search',width=470,height=400):
    top=tk.Toplevel(owner.root);top.withdraw()
    # Interactive windows must not be owned by the transparent, NOACTIVATE HUD.
    # With that owner Windows can hide/re-stack both windows as focus changes.
    # Keep this marker available before the first <Map> event so generic dialog
    # fitting/opacity handlers do not resize or fade these game-local panels.
    top._advisor_interactive=True
    top.title(title);top.overrideredirect(True)
    top.configure(bg=BG);top.attributes('-topmost',True)
    rect=getattr(owner,'_hud_window_state',None)
    map_height=getattr(owner,'_advisor_map_height',302)
    w,h,x,y=panel_geometry(rect,width,height,map_height,kind)
    top.geometry(f'{w}x{h}+{x}+{y}')
    top._advisor_geometry=(w,h,x,y)
    top._advisor_size=(w,h);top._advisor_requested_size=(width,height);top._advisor_kind=kind
    top.protocol('WM_DELETE_WINDOW',close);top.bind('<Escape>',lambda _:close())
    header=tk.Frame(top,bg=BG);header.pack(fill='x',padx=20,pady=(10,4))
    tk.Label(header,text=title,fg=GOLD,bg=BG,font=(FACE,-14,'bold')).pack(side='left')
    tk.Label(header,text='Crownwatch',fg=MUTED,bg=BG,font=('Segoe UI',-12)).pack(side='left',padx=(12,0))
    tk.Button(header,text='×',command=close,bg=BG,fg=MUTED,activebackground=PANEL,
        activeforeground=TEXT,bd=0,font=('Segoe UI',-21),cursor='hand2',pady=0).pack(side='right')
    return top


def panel_hwnd(top,user):
    if top is None:
        return None
    handle=top.winfo_id()
    return user.GetAncestor(handle,2) or handle


def show_passive(top,user):
    from win32_bindings import show_without_activation
    top._advisor_passive=True
    native=panel_hwnd(top,user)
    user.SetWindowLongW(native,-20,user.GetWindowLongW(native,-20)|0x08000000)
    if top.state()=='withdrawn':
        top.deiconify()
    show_without_activation(user,native,raise_window=False)
    return native


def show_window(top,focus=None):
    """One explicit user action may activate a panel; polling never takes focus."""
    import sys
    active = None
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes
        api=ctypes.windll.user32
        api.GetForegroundWindow.restype=wintypes.HWND
        # An explicit game click may transfer focus. A deferred callback
        # must not reclaim it if another window took over in the meantime.
        active=api.GetForegroundWindow()
        if getattr(top,'_advisor_passive',False):
            native=panel_hwnd(top,api)
            api.SetWindowLongW(native,-20,api.GetWindowLongW(native,-20)&~0x08000000)
            api.SetWindowPos(native,None,0,0,0,0,0x0037)
            top._advisor_passive=False
    top.deiconify();top.lift()
    target=focus or top
    def activate():
        if not top.winfo_exists() or top.state()=='withdrawn' or getattr(top,'_advisor_user_focus',False):
            return
        if sys.platform == 'win32':
            api.GetAncestor.argtypes=(wintypes.HWND,wintypes.UINT)
            api.GetAncestor.restype=wintypes.HWND
            api.SetForegroundWindow.argtypes=(wintypes.HWND,)
            native=api.GetAncestor(top.winfo_id(),2) or top.winfo_id()
            current=api.GetForegroundWindow()
            if current not in (active,native):
                return
            if current!=native:api.SetForegroundWindow(native)
        target.focus_force()
    # Wait for Windows to map and activate the borderless window before
    # assigning focus to the Entry. A later click inside the panel wins.
    target.focus_set()
    top._advisor_user_focus=False
    if not getattr(top,'_advisor_focus_bound',False):
        top._advisor_focus_bound=True
        top.bind('<Button-1>',lambda _:setattr(top,'_advisor_user_focus',True),add='+')
    previous=getattr(top,'_advisor_focus_job',None)
    if previous:top.after_cancel(previous)
    def finish():
        top._advisor_focus_job=None
        activate()
    top._advisor_focus_job=top.after_idle(finish)
    if not getattr(top,'_advisor_focus_cleanup',False):
        top._advisor_focus_cleanup=True
        def cancel(event):
            if event.widget is top and top._advisor_focus_job:
                top.after_cancel(top._advisor_focus_job)
                top._advisor_focus_job=None
        top.bind('<Destroy>',cancel,add='+')


def return_to_game(owner,top):
    """Return an explicitly dismissed foreground panel to its game only.

    Never activate the game after a scene cancellation or while the user works
    in another application. No timer, game memory access or input is involved.
    """
    import sys
    if sys.platform!='win32':return
    rect=getattr(owner,'_hud_window_state',None)
    if not rect or not rect[0]:return
    try:
        import ctypes as c
        from ctypes import wintypes as w
        api=c.WinDLL('user32',use_last_error=True)
        api.GetAncestor.argtypes=(w.HWND,w.UINT);api.GetAncestor.restype=w.HWND
        api.GetForegroundWindow.restype=w.HWND
        api.IsWindow.argtypes=(w.HWND,);api.IsWindow.restype=w.BOOL
        api.GetWindowThreadProcessId.argtypes=(w.HWND,c.POINTER(w.DWORD))
        api.SetForegroundWindow.argtypes=(w.HWND,);api.SetForegroundWindow.restype=w.BOOL
        native=api.GetAncestor(top.winfo_id(),2) or top.winfo_id()
        if api.GetForegroundWindow()==native and api.IsWindow(rect[0]):
            pid=w.DWORD();api.GetWindowThreadProcessId(rect[0],c.byref(pid))
            if pid.value==getattr(getattr(owner,'hooker',None),'pid',0):api.SetForegroundWindow(rect[0])
    except (tk.TclError,OSError,AttributeError):pass


def move_window(top,rect,map_height=302):
    if not rect:return
    size=getattr(top,'_advisor_requested_size',getattr(top,'_advisor_size',(470,400)))
    geometry=panel_geometry(rect,*size,map_height,getattr(top,'_advisor_kind','search'))
    if geometry!=getattr(top,'_advisor_geometry',None):
        w,h,x,y=geometry;top.geometry(f'{w}x{h}+{x}+{y}');top._advisor_geometry=geometry


def detail_sections(row,status,paused=False):
    """Semantic groups become text tags. Values remain explicit when unknown."""
    from advisor_model import CURRENCIES,LOCKS,direction_text
    from map_site_catalog import HERMIT
    if not row:return (('body','附近暂无可查看的设施'),)
    origin=row.get('player_x')
    if not isinstance(origin,(int,float)):origin=(status.get('navigation') or {}).get('player_x',row['x'])
    result=[('title',row['name']),('muted',direction_text(row['x']-origin))]
    price=row.get('price')
    if price is not None:result.append(('metric',f"标价  {price} {CURRENCIES.get(row.get('currency'),'币种未识别')}"))
    farm=row.get('farm')
    if farm:
        caption='马厩坐骑' if farm.get('stable') else '农田地块'
        count=farm.get('count');capacity=farm.get('capacity')
        result.append(('metric',caption+'  '+str(count if count is not None else '?')+' / '+str(capacity if capacity is not None else '?')))
        if not farm.get('stable') and farm.get('capacity_kind','base')=='base':result.append(('muted','基础容量'))
    build=row.get('construction')
    if build and build.get('percent',100)<100:result.append(('metric','施工  '+str(build['percent'])+'% · '+('已暂停' if paused else build['state'])))
    if row.get('next'):result.append(('body','下一阶段  '+str(row['next'])))
    if row.get('next_purpose'):result.append(('muted',row['next_purpose']))
    for hermit,name in row.get('upgrades',()):result.append(('body',HERMIT.get(hermit,'隐士')+' → '+str(name)))
    if 'lock_reason' in row:
        reason=row['lock_reason'];text='未锁定' if not row.get('locked') else LOCKS[reason] if 0<=reason<len(LOCKS) else '条件未识别'
        result.append(('body','交互  '+text))
    elif row.get('lock_error'):result.append(('muted',row['lock_error']))
    if row.get('garrison') is not None or row.get('blessing'):
        from campaign_reader import detail_relations
        result.extend(('body',label+'  '+value) for label,value in detail_relations(row))
    return tuple(result)
