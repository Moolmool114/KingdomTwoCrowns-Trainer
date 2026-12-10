"""Native, event-driven navigation for the existing HUD controls."""
import re
import tkinter as tk

from ui_language import tr


BG = '#1A1C29'
GOLD = '#E8C986'
PANEL = '#222432'
MUTED = '#9FA9BD'
FACE = 'Microsoft YaHei UI'
GROUPS = (
    ('combat', '战斗', '角色与战斗'),
    ('building', '建筑', '建筑与交互'),
    ('map', '地图', '岛屿地图'),
    ('kingdom', '经营', '经营与战报'),
    ('display', '显示', '显示与刷新'),
)
ALIASES = {
    'combat': '血条 耐力 敌人 首领 预警 hp stamina boss warning',
    'building': '耐久 城墙 升级 投币 田埂 透明度 hermit upgrade opacity',
    'map': '小地图 防剧透 时钟 地点 minimap time zoom',
    'kingdom': '人口 国库 祝福 战报 treasury report',
    'display': '刷新率 赫兹 预览 快捷键 布局 fps refresh layout',
}
OPTION_ALIASES = {
    '卡片底色': '透明度 背景 opacity',
    '防御工事': '城墙 耐久 walls durability',
    'HUD 刷新率': '帧率 refresh fps hz',
    '小地图样式': '画风 样式 map style',
    '投币不足提示': '缺钱 缺币 payment shortage',
}


class HudSettings:
    def __init__(self,parent,canvas):
        self.canvas=canvas
        self.shell=tk.Frame(parent,bg=BG)
        self.shell.pack(fill='x',padx=12,pady=(6,9))
        toolbar=tk.Frame(self.shell,bg=BG)
        toolbar.pack(fill='x')
        search=tk.Frame(toolbar,bg=BG)
        search.pack(side='right',padx=(10,0),pady=(2,3))
        tk.Label(search,text='查找设置',fg=MUTED,bg=BG,font=(FACE,9)).pack(side='left',padx=(0,8))
        self.query=tk.StringVar(master=search)
        self.entry=tk.Entry(search,textvariable=self.query,bg='#12141D',fg='#F0E3CB',
            insertbackground=GOLD,selectbackground='#5C4B35',selectforeground='#FFF5DC',
            relief='flat',highlightbackground='#3A3D51',highlightcolor='#8E7245',
            highlightthickness=1,font=(FACE,10),width=23)
        self.entry.pack(side='left',ipady=3)
        self.results=tk.Listbox(self.shell,bg='#202332',fg='#F0E3CB',font=(FACE,9),
            selectbackground='#54432E',selectforeground='#FFF0C9',relief='flat',bd=0,
            highlightthickness=1,highlightbackground='#3D3940',exportselection=False,height=1)
        self.routes=tk.Frame(toolbar,bg='#151722')
        self.routes.pack(side='left',fill='x',expand=True)
        self.body=tk.Frame(self.shell,bg=BG,highlightbackground='#353344',highlightthickness=1)
        self.body.pack(fill='x')
        self.panels={}
        self.controls={}
        self.buttons={}
        self.active=None
        self.matches=()
        self.index=()
        self.focused=None
        self.pending=None
        for col,(key,label,title) in enumerate(GROUPS):
            button=tk.Button(self.routes,text=label,command=lambda k=key:self.select(k),
                bg='#191B27',fg='#BDCADB',activebackground='#3E352D',activeforeground='#FFF0CC',
                relief='flat',bd=0,font=(FACE,9,'bold'),padx=8,pady=6,cursor='hand2')
            button.grid(row=0,column=col,sticky='ew',padx=(0,1))
            self.routes.columnconfigure(col,weight=1,uniform='hud-routes')
            self.buttons[key]=button
            panel=tk.Frame(self.body,bg=BG)
            self.panels[key]=panel
            self.controls[key]=panel
            tk.Label(panel,text=title,fg=GOLD,bg=BG,font=(FACE,11,'bold'),
                     anchor='w').pack(fill='x',padx=12,pady=(8,3))
        self.query.trace_add('write',self._queue_find)
        self.entry.bind('<Return>',self.open_result)
        self.entry.bind('<Escape>',lambda _:self.query.set(''))
        self.entry.bind('<Down>',self._select_first)
        self.results.bind('<ButtonRelease-1>',self.open_result)
        self.results.bind('<Return>',self.open_result)
        self.shell.bind('<Destroy>',self._close,add='+')
        self.select('combat')

    def select(self,key):
        if key==self.active:
            return
        if self.active is not None:
            self.panels[self.active].pack_forget()
            self.buttons[self.active].configure(bg='#191B27',fg='#BDCADB')
        self.active=key
        self.panels[key].pack(fill='x',pady=(0,6))
        self.buttons[key].configure(bg='#493B2D',fg='#FFE3A4')

    def checks(self,key,title,rows):
        group=tk.Frame(self.controls[key],bg=BG)
        group.pack(anchor='w',padx=12,pady=(3,5))
        if title:
            tk.Label(group,text=title,fg=MUTED,bg=BG,font=(FACE,9,'bold'),
                     anchor='nw',justify='left',wraplength=152,width=17
                     ).grid(row=0,column=0,rowspan=max(1,(len(rows)+1)//2),sticky='nw',padx=(0,12),pady=3)
        for index,(label,color,var,command) in enumerate(rows):
            tk.Checkbutton(group,text=label,variable=var,command=command,
                fg=color,bg=BG,selectcolor='#0F172A',activebackground=BG,
                activeforeground='#FFF1D5',font=(FACE,9),anchor='w',
                highlightcolor=GOLD).grid(row=index//2,column=1+index%2,sticky='w',pady=2)
        for column in (1,2):
            group.columnconfigure(column,minsize=188,uniform='hud-checks')
        return group

    def side_panel(self,key):
        columns=tk.Frame(self.panels[key],bg=BG)
        columns.pack(fill='x',padx=4)
        primary=tk.Frame(columns,bg=BG)
        details=tk.Frame(columns,bg=BG)
        primary.grid(row=0,column=0,sticky='nw')
        details.grid(row=0,column=1,sticky='new')
        columns.columnconfigure(1,weight=1)
        self.controls[key]=primary
        stacked=False

        def fit(_event):
            nonlocal stacked
            if columns.winfo_width()<=1:
                return
            narrow=columns.winfo_width()<primary.winfo_reqwidth()+details.winfo_reqwidth()+8
            if narrow!=stacked:
                stacked=narrow
                primary.grid_configure(columnspan=2 if narrow else 1)
                details.grid_configure(row=1 if narrow else 0,column=0 if narrow else 1,
                                       columnspan=2 if narrow else 1)

        for widget in (columns,primary,details):
            widget.bind('<Configure>',fit,add='+')
        return details

    def finish(self,header=None):
        def options(parent):
            for child in parent.winfo_children():
                if isinstance(child,(tk.Checkbutton,tk.Button,tk.Radiobutton,tk.Menubutton)):
                    caption=getattr(child,'_hud_search_name',str(child.cget('text')).strip())
                    if len(caption)>1:
                        yield caption,child
                yield from options(child)

        self.index=tuple((key,caption,widget) for key,_,_ in GROUPS
                         for caption,widget in options(self.panels[key]))
        if header:
            self.index+=tuple(('display',caption,widget) for caption,widget in options(header))

    def _queue_find(self,*_):
        if self.pending is None:
            self.pending=self.shell.after_idle(self._find)

    def _find(self):
        self.pending=None
        terms=re.findall(r'\w+',self.query.get().casefold())
        self.matches=()
        self.results.delete(0,'end')
        if not terms:
            self.results.pack_forget()
            return
        groups={key:title for key,_,title in GROUPS}
        direct=[];related=[]
        for key,caption,widget in self.index:
            aliases=next((alias for prefix,alias in OPTION_ALIASES.items() if caption.startswith(prefix)),'')
            name=f'{caption} {tr(caption)} {aliases}'.casefold()
            row=(key,caption,widget)
            if all(t in name for t in terms):
                direct.append(row)
            elif all(t in f'{name} {groups[key]} {tr(groups[key])} {ALIASES[key]}'.casefold() for t in terms):
                related.append(row)
        self.matches=tuple((direct or related)[:6])
        self.results.configure(height=max(1,len(self.matches)))
        for key,caption,_ in self.matches:
            self.results.insert('end',f'{tr(groups[key])}  ·  {tr(caption)}')
        if not self.matches:
            self.results.insert('end',tr('没有匹配的 HUD 设置'))
        self.results.pack(fill='x',pady=(4,4),before=self.body)

    def _select_first(self,_event):
        if self.matches:
            self.results.selection_set(0)
            self.results.focus_set()
        return 'break'

    def open_result(self,_event=None):
        if not self.matches:
            return 'break'
        selection=self.results.curselection()
        key,_,widget=self.matches[selection[0] if selection else 0]
        self.select(key)
        self.query.set('')
        self.results.pack_forget()
        self.shell.update_idletasks()
        self._show_target(widget)
        return 'break'

    def _show_target(self,widget):
        if self.focused and self.focused[0].winfo_exists():
            previous,style=self.focused
            previous.configure(**style)
        style={key:widget.cget(key) for key in ('highlightbackground','highlightcolor','highlightthickness')}
        widget.configure(highlightbackground=GOLD,highlightcolor=GOLD,highlightthickness=1)
        self.focused=widget,style
        widget.focus_set()
        # Use the real scroll-content coordinates. Never trigger the control.
        region=self.canvas.bbox('all')
        if region:
            top=self.canvas.canvasy(0)
            y=widget.winfo_rooty()-self.canvas.winfo_rooty()+top
            if y<top or y+widget.winfo_height()>top+self.canvas.winfo_height():
                self.canvas.configure(scrollregion=region)
                self.canvas.yview_moveto(max(0,y-45)/max(1,region[3]-region[1]))

    def _close(self,event):
        if event.widget is self.shell and self.pending is not None:
            self.shell.after_cancel(self.pending)
            self.pending=None
