"""Event-driven folding of existing widgets; no feature state is changed."""
import tkinter as tk


class GeneralSections:
    def __init__(self, owner, outer, canvas, scrollbar):
        self.owner, self.canvas = owner, canvas
        self.groups, self.orders, self.hidden, self.buttons = {}, {}, set(), {}
        self.content=owner.scroll_frames.get('general') if hasattr(owner,'scroll_frames') else None
        self._tail=None;self._geometry_pending=None
        prefs = getattr(owner,'_load_user_preferences',lambda:{})()
        value = prefs.get('general_collapsed', ())
        self.saved = set(value) if isinstance(value, list) and all(isinstance(x,str) for x in value) else set()
        self.index = tk.Frame(outer, bg='#12131A')
        self.index.pack(side='top', fill='x', before=canvas, pady=(0,6))
        self.actions = tk.Frame(self.index,bg='#12131A'); self.actions.pack(fill='x',pady=(1,3))
        tk.Label(self.actions,text='页面索引',fg='#E6C989',bg='#12131A',
                 font=('Microsoft YaHei UI',9,'bold')).pack(side='left',padx=4)
        for label, folded in (('全部展开',False),('全部收起',True)):
            tk.Button(self.actions,text=label,command=lambda f=folded:self.all(f),
                fg='#94A3B8',bg='#12131A',activebackground='#25293B',activeforeground='#D6B879',
                relief='flat',bd=0,font=('Microsoft YaHei UI',9),cursor='hand2').pack(side='right')
        self.links = tk.Frame(self.index, bg='#12131A'); self.links.pack(fill='x')
        for row,title in enumerate(('面板','玩法')):
            tk.Label(self.links,text=title,bg='#12131A',fg='#A6AABC',font=('Microsoft YaHei UI',9)
                     ).grid(row=row,column=0,sticky='w',padx=(4,8))
        def scrolled(first,last):
            scrollbar.set(first,last)
            self.highlight()
        canvas.configure(yscrollcommand=scrolled)

    def add(self,key,label,header,members,host=None):
        members=tuple(members)
        parent=(members[0].master if members else header.master)
        self.orders.setdefault(parent,tuple(parent.pack_slaves()))
        self.groups[key]=dict(header=header,members=members,host=host or header,collapsed=False)
        # A label is already a section header; keep its typography and colour.
        if isinstance(header,tk.Label):
            header.configure(cursor='hand2')
            header.bind('<Button-1>',lambda e,k=key:self.toggle(k),add='+')
            self.buttons[key]=('label',header,header.cget('text'))
        else:
            children=header.pack_slaves()
            button=tk.Button(header,text='▾',command=lambda k=key:self.toggle(k),
                fg='#D6B879',bg=header.cget('bg'),activebackground=header.cget('bg'),
                activeforeground='#F5DCA7',font=('Segoe UI',10,'bold'),relief='flat',bd=0,
                padx=2,pady=0,cursor='hand2',takefocus=True)
            button.pack(side='left',before=children[0] if children else None)
            self.buttons[key]=('button',button,'')
        gameplay=key.startswith('cheats_')
        row=int(gameplay)
        col=sum(k.startswith('cheats_')==gameplay for k in self.groups)
        span=1 if gameplay else 2
        col=1+(col-1)*span
        link=tk.Button(self.links,text=label,command=lambda k=key:self.jump(k),
            fg='#E7C78C',bg='#302B2A',activebackground='#55432B',activeforeground='#FFE8B5',
            font=('Microsoft YaHei UI',9,'bold'),relief='flat',bd=0,padx=6,pady=4,cursor='hand2')
        link.grid(row=row,column=col,columnspan=span,sticky='ew',padx=2,pady=2)
        for column in range(col,col+span):
            self.links.columnconfigure(column,weight=1,uniform='general-index')
        self.groups[key]['link']=link

    def finish(self):
        for key in self.saved & self.groups.keys():self.set(key,True,save=False)
        if self.content is None:
            self.content=self.canvas.nametowidget(self.canvas.itemcget(self.canvas.find_all()[0],'window'))
        self._tail=tk.Frame(self.content,bg='#12131A',height=0)
        self._tail.pack(fill='x')
        self.canvas.bind('<Configure>',lambda e:self._queue_geometry(),add='+')
        self._queue_geometry()

    def _queue_geometry(self):
        if self._geometry_pending is None:
            self._geometry_pending=self.canvas.after_idle(self._geometry)

    def _geometry(self):
        self._geometry_pending=None
        if not self.canvas.winfo_exists():return
        if self._tail is not None:
            height=max(0,self.canvas.winfo_height()-55)
            if self._tail.winfo_reqheight()!=height:self._tail.configure(height=height)
        self.highlight()

    def _y(self,widget):
        """Content coordinates, independent of canvas scroll and nested frames."""
        content=self.content
        if content is None:
            content=self.canvas.nametowidget(self.canvas.itemcget(self.canvas.find_all()[0],'window'))
        y=0;obj=widget;depth=0
        while obj is not content:
            if obj is None:return None
            y+=obj.winfo_y();depth+=1;obj=getattr(obj,'master',None)
        return y,depth

    def persist(self):
        if not hasattr(self.owner,'_save_user_preferences'):return
        prefs=self.owner._load_user_preferences()
        prefs['general_collapsed']=sorted((self.saved-self.groups.keys())|
                                          {k for k,g in self.groups.items() if g['collapsed']})
        self.owner._save_user_preferences(prefs)

    def allowed(self,widget):
        return widget not in self.hidden and not any(g['collapsed'] and widget in g['members'] for g in self.groups.values())

    def restore(self,widget):
        if not self.allowed(widget):return
        order=self.orders[widget.master];idx=order.index(widget)
        following=next((w for w in order[idx+1:] if w.winfo_manager()=='pack'),None)
        if following is None and self._tail is not None and self._tail.master is widget.master:following=self._tail
        options=dict(self.pack_options[widget])
        if following is not None:options['before']=following
        widget.pack(**options)

    @property
    def pack_options(self):
        if not hasattr(self,'_packs'):self._packs={}
        return self._packs

    def set(self,key,folded,save=True):
        group=self.groups[key];group['collapsed']=bool(folded)
        for widget in group['members']:
            if widget.winfo_manager()=='pack':
                options=widget.pack_info();options.pop('in',None)
                self.pack_options.setdefault(widget,options)
            if folded:widget.pack_forget()
            elif widget in self.pack_options:self.restore(widget)
        kind,button,text=self.buttons[key]
        button.configure(text=('▸' if folded else '▾')+(' '+text.lstrip() if kind=='label' else ''))
        group['link'].configure(fg='#C8B897' if folded else '#E7C78C')
        self._queue_geometry()
        if save:self.persist()

    def visibility(self,widget,visible):
        """Map-specific rows keep their selection while their section is folded."""
        if widget.winfo_manager()=='pack':
            options=widget.pack_info();options.pop('in',None);self.pack_options.setdefault(widget,options)
        if visible:
            self.hidden.discard(widget)
            if widget in self.pack_options:self.restore(widget)
        else:self.hidden.add(widget);widget.pack_forget()

    def toggle(self,key):self.set(key,not self.groups[key]['collapsed'])

    def all(self,folded):
        for key in self.groups:self.set(key,folded,save=False)
        self.persist()

    def jump(self,key):
        target=self.groups[key]['host']
        for other,g in self.groups.items():
            obj=target
            while obj is not None:
                if obj in g['members'] and g['collapsed']:self.set(other,False,save=False)
                obj=getattr(obj,'master',None)
        self.set(key,False,save=False);self.persist()
        self.canvas.update_idletasks()
        self._geometry();self.canvas.update_idletasks()
        y=self._y(target)[0]
        # The original scrollregion update is delayed 33 ms; a folded page's
        # old short region would clamp this click's destination to the top.
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))
        region=self.canvas.bbox('all')
        self.canvas.yview_moveto(max(0,y-6)/max(1,region[3]-region[1]))
        self.highlight()

    def highlight(self):
        if not self.groups:return
        top=self.canvas.canvasy(0);current=None;positions=[]
        for key,g in self.groups.items():
            w=g['host'];pos=self._y(w)
            if pos and w.winfo_viewable():positions.append((*pos,key))
        for y,depth,key in sorted(positions):
            if y<=top+24:current=key
        if current is None and positions:current=min(positions)[2]
        for key,g in self.groups.items():
            color='#E3BE71' if key==current else '#302B2A'
            foreground='#191A21' if key==current else ('#C8B897' if g['collapsed'] else '#E7C78C')
            if g['link'].cget('bg')!=color or g['link'].cget('fg')!=foreground:g['link'].configure(bg=color,fg=foreground)


def fold_card(controller,key,label,card):
    if not isinstance(card,tk.Misc):return
    header,*body=card.pack_slaves()
    controller.add(key,label,header,body,card)
