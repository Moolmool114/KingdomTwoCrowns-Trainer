"""Native block-and-button editor. Draft gestures never execute game features."""
from copy import deepcopy
import math
import tkinter as tk
from tkinter import ttk
from tkinter import font as tkfont

from ui_language import tr
from .dialogs import radiobutton, menubutton
from .detail_widgets import Flow, corners
from .layout import BG, PANEL, INSET, INK, MUTED, GOLD, BLUE, LINE, TAB_LABELS, SECTIONS, face, text, rgb_mix
from .modal_shell import Shell, Panel, Tabs, action
from .workspace_model import History, move_block, move_item, plan, WIDE
from .window_registry import new_page, when_opened


class Editor:
    def __init__(self, workspace):
        self.workspace, self.ui = workspace, workspace.ui
        self.history = History(workspace.profile)
        self.original = deepcopy(workspace.profile)
        self.page = self.ui.active or 'general'
        self.selected = self.history.value['pages'][self.page]['blocks'][0]['id']
        self.group = self.item = None
        self.closed = False
        self.job = None
        self.scroll_job = None
        self.scroll_drag = None
        self.drag = self.item_drag = None
        self.bounds, self.item_bounds = {}, {}
        self.specs = {page: {row[0]: row for row in rows} for page, rows in SECTIONS.items()}
        self.photos = []
        self.top = top = new_page(self.ui.window)
        top.title('Crownwatch · 编辑布局')
        top.geometry(f'{min(1280,top.winfo_screenwidth()-60)}x{min(880,top.winfo_screenheight()-80)}')
        top.minsize(min(1000,top.winfo_screenwidth()-60), min(680,top.winfo_screenheight()-80))
        shell = self.shell = Shell(top, '编辑布局', BLUE, 'panels')
        self.dirty = shell.badge('当前布局')
        self.tabs = Tabs(shell.navigation, tuple((key,label,dict(general='controls',overlays='bars',campaign='castle',challenge='swords',devtools='forge')[key])
            for key,label in TAB_LABELS.items()), self.select_page, BLUE)
        self.tabs.pack(fill='x')
        tools = tk.Frame(shell.body, bg=BG)
        tools.pack(fill='x', pady=(0, 10))
        text(tools, '页面排布', fg=MUTED, size=13).pack(side='left', padx=(0, 10))
        self.columns = tk.IntVar(master=top)
        for caption,value in (('单列',1),('双列',2)):
            radiobutton(tools, text=caption, variable=self.columns, value=value, command=self.change_columns,
                        fg=BLUE,bg=INSET,font=face(13,True),padx=12,pady=6).pack(side='left',padx=(0,6))
        action(tools,'上移',lambda:self.step_block(-1),accent=BLUE,symbol='back').pack(side='left',padx=(7,0))
        action(tools,'下移',lambda:self.step_block(1),accent=BLUE,symbol='down').pack(side='left',padx=(6,0))
        self.undo_button = action(tools,'撤销',self.undo,accent=BLUE,symbol='back')
        self.undo_button.pack(side='right',padx=(7,0))
        self.redo_button = action(tools,'重做',self.redo,accent=BLUE,symbol='forward')
        self.redo_button.pack(side='right')
        sizing = tk.Frame(shell.body, bg=BG)
        sizing.pack(fill='x', pady=(0,10))
        text(sizing, '软件界面缩放', fg=BLUE, size=13, bold=True).pack(side='left', padx=(0,10))
        from .ui_scale import VALUES, AUTO_LABEL
        from .modal_shell import choice
        self.ui_scale = tk.StringVar(master=top, value=AUTO_LABEL if self.ui.scaler.auto else str(self.ui.scaler.value)+'%')
        choice(sizing, self.ui_scale, (AUTO_LABEL,)+tuple(str(value)+'%' for value in VALUES),
               lambda:self.ui.scaler.set(self.ui_scale.get()), accent=BLUE).pack(side='left')
        action(sizing, '100%', lambda:(self.ui_scale.set('100%'),self.ui.scaler.set(100)),accent=BLUE,symbol='controls').pack(side='left',padx=7)
        body = tk.Frame(shell.body,bg=BG)
        body.pack(fill='both',expand=True)
        body.columnconfigure(0,weight=1,minsize=440)
        body.columnconfigure(1,weight=0,minsize=350)
        body.rowconfigure(0,weight=1)
        board_panel = Panel(body,'区块排布',BLUE,'panels')
        board_panel.grid(row=0,column=0,sticky='nsew',padx=(0,12))
        self.board_status=board_panel.caption
        self.board = tk.Canvas(board_panel.content,bg=INSET,bd=0,highlightthickness=0,width=1,height=1,takefocus=True)
        bar = ttk.Scrollbar(board_panel.content,command=self.board.yview,style='Crownwatch.Vertical.TScrollbar')
        bar.pack(side='right',fill='y')
        self.board.configure(yscrollcommand=bar.set,yscrollincrement=18)
        self.board.pack(side='left',fill='both',expand=True)
        self.board.bind('<Configure>',self.queue_draw)
        self.board.bind('<ButtonPress-1>',self.press)
        self.board.bind('<B1-Motion>',self.move)
        self.board.bind('<ButtonRelease-1>',self.release)
        self.board.bind('<MouseWheel>',lambda event:(self.board.yview_scroll(-int(event.delta/120),'units'),'break')[-1])
        self.board.bind('<Up>',lambda event:self.step_block(-1))
        self.board.bind('<Down>',lambda event:self.step_block(1))
        inspector = tk.Frame(body,bg=BG)
        inspector.grid(row=0,column=1,sticky='nsew')
        geometry = Panel(inspector,'选中区块',BLUE,'controls')
        geometry.pack(fill='x',pady=(0,12))
        self.selection = text(geometry.content,'',fg=INK,size=17,bold=True,wraplength=310,justify='left')
        self.selection.pack(fill='x',pady=(0,8))
        row = Flow(geometry.content,gap=6)
        row.pack(fill='x')
        self.span = tk.IntVar(master=top)
        self.lane = tk.IntVar(master=top)
        self.position = tk.IntVar(master=top)
        for caption,value in (('左栏',0),('右栏',1),('通栏',2)):
            row.add(radiobutton(row,text=caption,variable=self.position,value=value,command=self.change_position,
                    fg=BLUE,bg=INSET,font=face(13),padx=8,pady=5))
        self.width_status=geometry.caption
        sorting = Panel(inspector,'按钮与功能栏',BLUE,'controls')
        sorting.pack(fill='both',expand=True)
        self.group_caption=tk.StringVar(master=top)
        self.group_menu=menubutton(sorting.content,textvariable=self.group_caption,bg=INSET,fg=INK,
            font=face(13),anchor='w',padx=10,pady=7,indicatoron=True,width=1)
        self.group_menu.pack(fill='x',pady=(0,9))
        movebar=Flow(sorting.content,gap=6)
        movebar.pack(side='bottom',fill='x',pady=(9,0))
        self.item_up=action(movebar,'前移',lambda:self.step_item(-1),accent=BLUE,symbol='back')
        self.item_down=action(movebar,'后移',lambda:self.step_item(1),accent=BLUE,symbol='forward')
        movebar.add(self.item_up);movebar.add(self.item_down)
        area=tk.Frame(sorting.content,bg=INSET)
        area.pack(fill='both',expand=True)
        self.items=tk.Canvas(area,bg=INSET,bd=0,highlightthickness=0,width=1,height=1,takefocus=True)
        bar=ttk.Scrollbar(area,command=self.items.yview,style='Crownwatch.Vertical.TScrollbar')
        bar.pack(side='right',fill='y')
        self.items.configure(yscrollcommand=bar.set,yscrollincrement=18)
        self.items.pack(side='left',fill='both',expand=True)
        self.items.bind('<Configure>',lambda event:self.draw_items())
        self.items.bind('<ButtonPress-1>',self.press_item)
        self.items.bind('<B1-Motion>',self.move_item)
        self.items.bind('<ButtonRelease-1>',self.release_item)
        self.items.bind('<MouseWheel>',lambda event:(self.items.yview_scroll(-int(event.delta/120),'units'),'break')[-1])
        self.items.bind('<Up>',lambda event:self.step_item(-1))
        self.items.bind('<Down>',lambda event:self.step_item(1))
        self.notice=text(shell.footer_notice,'',fg=MUTED,size=12,wraplength=1100,justify='left')
        self.notice.pack(fill='x')
        reset=Flow(shell.actions,gap=7)
        reset.pack(side='left',fill='x',expand=True,padx=(0,10))
        reset.add(action(reset,'重置本页',self.reset_page,accent=BLUE,symbol='cycle'))
        reset.add(action(reset,'恢复全部默认',self.reset_all,accent=BLUE,symbol='controls'))
        action(shell.actions,'应用布局',self.save,accent=BLUE,symbol='shield',primary=True).pack(side='right')
        action(shell.actions,'关闭',self.close,accent=BLUE).pack(side='right',padx=(0,8))
        self.title_font=tkfont.Font(self.board,font=face(15,True))
        self.body_font=tkfont.Font(self.board,font=face(13))
        self.meta_font=tkfont.Font(self.board,font=face(12))
        top._software_refresh_typography = self.scale_canvas_text
        top.protocol('WM_DELETE_WINDOW',self.close)
        top.bind('<Escape>',lambda event:self.close())
        top.bind('<Control-z>',lambda event:self.undo())
        top.bind('<Control-y>',lambda event:self.redo())
        top.bind('<Control-s>',lambda event:self.save())
        top.bind('<MouseWheel>',lambda event:'break')
        top.bind('<Destroy>',self.destroyed,add='+')
        top._workspace_editor=self
        self.select_page(self.page)
        when_opened(top,lambda:self.select_page(self.ui.active or 'general'))

    @property
    def draft(self):
        return self.history.value

    def scale_canvas_text(self, factor):
        for font, size in ((self.title_font, 15), (self.body_font, 13), (self.meta_font, 12)):
            font.configure(size=-round(size * factor))
        self.queue_draw()
        self.draw_items()

    def block(self, value=None):
        return next(row for row in (value or self.draft)['pages'][self.page]['blocks'] if row['id']==self.selected)

    def queue_draw(self,event=None):
        if not self.closed and self.job is None:
            self.job=self.top.after_idle(self.draw)

    def select_page(self,key):
        self.page=key
        self.selected=self.draft['pages'][key]['blocks'][0]['id']
        self.group=self.item=None
        self.tabs.select(key)
        self.board.yview_moveto(0)
        self.refresh_inspector()
        self.queue_draw()

    def change(self,value):
        if self.history.push(value):
            self.notice.configure(text='')
            self.refresh_inspector()
            self.queue_draw()

    def change_columns(self):
        value=deepcopy(self.draft)
        config=value['pages'][self.page]
        columns=self.columns.get()
        if columns==2 and config['blocks']==self.workspace.defaults['pages'][self.page]['blocks']:
            lane=0
            for row in config['blocks']:
                if row['span']==1:
                    row['lane']=lane%2;lane+=1
        config['columns']=columns
        self.change(value)

    def change_geometry(self):
        value=deepcopy(self.draft)
        self.block(value).update(lane=self.lane.get(),span=self.span.get())
        self.change(value)

    def change_position(self):
        position=self.position.get()
        self.span.set(2 if position==2 else 1)
        if position<2:self.lane.set(position)
        self.change_geometry()

    def refresh_inspector(self):
        config=self.draft['pages'][self.page]
        self.columns.set(config['columns'])
        row=self.block()
        self.span.set(row['span']);self.lane.set(row['lane'])
        self.position.set(2 if row['span']==2 else row['lane'])
        self.selection.configure(text=tr(self.specs[self.page][self.selected][2]),fg=self.specs[self.page][self.selected][4])
        changed=self.draft!=self.original
        self.dirty.configure(text='未保存' if changed else '当前布局')
        self.undo_button.configure(state='normal' if self.history.undo else 'disabled')
        self.redo_button.configure(state='normal' if self.history.redo else 'disabled')
        groups=[group for group in self.workspace.groups.values() if group.page==self.page and group.block==self.selected]
        if self.group not in {group.key for group in groups}:
            self.group=groups[0].key if groups else None
            self.item=None
        previous=getattr(self,'menu',None)
        if previous is not None:previous.destroy()
        self.menu=tk.Menu(self.group_menu,tearoff=False,bg=INSET,fg=INK,activeforeground=BLUE,font=face(13))
        titles={}
        for group in groups:
            caption=tr(group.title)
            titles[caption]=titles.get(caption,0)+1
            if titles[caption]>1:caption+=' '+str(titles[caption])
            self.menu.add_command(label=caption,command=lambda key=group.key:self.select_group(key))
        self.group_menu.configure(menu=self.menu,state='normal' if groups else 'disabled')
        self.group_caption.set(tr(self.workspace.groups[self.group].title) if self.group else tr('无可排序按钮'))
        self.draw_items()

    def select_group(self,key):
        self.group,self.item=key,None
        self.group_caption.set(tr(self.workspace.groups[key].title))
        self.items.yview_moveto(0)
        self.draw_items()

    def measure(self,canvas,value,font,width):
        item=canvas.create_text(0,0,text=value,width=max(30,width),font=font,anchor='nw')
        bounds=canvas.bbox(item)
        canvas.delete(item)
        return max(font.metrics('linespace'),bounds[3]-bounds[1] if bounds else 0)

    def draw(self):
        self.job=None
        if self.closed:return
        c=self.board
        c.delete('all');self.photos.clear();self.bounds.clear()
        width=max(240,c.winfo_width()-28)
        actual=max(1,self.ui.viewport.winfo_width())
        scale=width/actual
        config=self.draft['pages'][self.page]
        minimums={key:950 if key in WIDE else 420 for key in self.specs[self.page]}
        horizontal,_,columns=plan(config['blocks'],actual,config['columns'],{row['id']:1 for row in config['blocks']},minimums=minimums)
        heights={}
        samples={}
        for row in config['blocks']:
            key=row['id'];tilewidth=horizontal[key][2]*scale
            groups=[group for group in self.workspace.groups.values() if group.page==self.page and group.block==key]
            sample=[]
            for group in groups:
                for item in self.draft['groups'][group.key]:
                    sample.append(tr(group.captions[item]))
                    if len(sample)==2:break
                if len(sample)==2:break
            samples[key]=(sample,sum(len(group.items) for group in groups))
            title=tr(self.specs[self.page][key][2])
            heights[key]=62+self.measure(c,title,self.title_font,tilewidth-67)
            heights[key]+=sum(self.measure(c,label,self.body_font,tilewidth-40)+8 for label in sample)
        # Logical block widths use the current application window; preview heights remain readable.
        rows,extent,_=plan(config['blocks'],actual,config['columns'],heights,minimums=minimums)
        for row in config['blocks']:
            key=row['id'];x,y,w,h=rows[key]
            x=14+x*scale;y=12+y;w*=scale
            self.bounds[key]=(x,y,x+w,y+h)
            color=self.specs[self.page][key][4]
            selected=key==self.selected
            c.create_polygon(corners(x,y,x+w,y+h,6),fill=rgb_mix(PANEL,color,.09 if selected else .035),
                outline=color if selected else rgb_mix(LINE,color,.34),width=2 if selected else 1,tags=('block',key))
            c.create_rectangle(x+1,y+7,x+4,y+h-7,fill=color,outline='',tags=('block',key))
            image=self.ui.art.icon(self.specs[self.page][key][5],21,color)
            self.photos.append(image)
            c.create_image(x+22,y+24,image=image,tags=('block',key))
            heading=c.create_text(x+42,y+13,text=tr(self.specs[self.page][key][2]),font=self.title_font,fill=color,
                anchor='nw',width=max(60,w-68),tags=('block',key))
            for dx in (0,4):
                for dy in (0,4,8):c.create_rectangle(x+w-18+dx,y+17+dy,x+w-17+dx,y+18+dy,fill=MUTED,outline='',tags=('block',key))
            baseline=c.bbox(heading)[3]+12
            sample,count=samples[key]
            for label in sample:
                item=c.create_text(x+16,baseline,text=label,font=self.body_font,fill=INK,anchor='nw',width=max(50,w-35),tags=('block',key))
                baseline=c.bbox(item)[3]+8
            c.create_text(x+w-14,y+h-13,text=tr('{0} 项可排序').format(count),font=self.meta_font,fill=MUTED,anchor='se',tags=('block',key))
        c.configure(scrollregion=(0,0,width+28,extent+24))
        c.configure(cursor='hand2')
        self.board_status.configure(text=tr('单列') if columns==1 else tr('双列'))
        selected=self.bounds[self.selected]
        self.width_status.configure(text=tr('通栏') if selected[2]-selected[0]>width*.75 else tr('半幅'))

    def hit(self,x,y):
        for key,(left,top,right,bottom) in reversed(tuple(self.bounds.items())):
            if left<=x<=right and top<=y<=bottom:return key
        return None

    def press(self,event):
        self.board.focus_set()
        x,y=event.x,self.board.canvasy(event.y)
        key=self.hit(x,y)
        if key is None:return
        self.selected=key
        self.refresh_inspector()
        self.drag=(key,x,y)
        self.queue_draw()

    def move(self,event):
        if not self.drag:return
        key,x,y=self.drag
        px,py=event.x,self.board.canvasy(event.y)
        if abs(px-x)+abs(py-y)<5:return
        a,b,r,d=self.bounds[key]
        points=corners(a+px-x,b+py-y,r+px-x,d+py-y,6)
        ghost=self.board.find_withtag('ghost')
        if ghost:self.board.coords(ghost[0],*points)
        else:self.board.create_polygon(points,fill='',outline=BLUE,width=2,tags='ghost')
        self.board.configure(cursor='fleur')
        self.edge_scroll(self.board,event)

    def release(self,event):
        if not self.drag:return
        self.stop_edge_scroll()
        key,x,y=self.drag;self.drag=None
        px,py=event.x,self.board.canvasy(event.y)
        self.board.delete('ghost');self.board.configure(cursor='hand2')
        if abs(px-x)+abs(py-y)<5:return
        target=self.hit(px,py)
        order=[row['id'] for row in self.draft['pages'][self.page]['blocks'] if row['id']!=key]
        if target==key:
            before=key
        elif target in order:
            bounds=self.bounds[target]
            at=order.index(target)+(py>(bounds[1]+bounds[3])/2)
            before=order[at] if at<len(order) else None
        elif py<=min(value[1] for value in self.bounds.values()):
            before=order[0] if order else None
        else:
            nearest=min(order,key=lambda name:0 if self.bounds[name][1]<=py<=self.bounds[name][3] else
                        min(abs(self.bounds[name][1]-py),abs(self.bounds[name][3]-py))) if order else None
            if nearest:
                at=order.index(nearest)+(py>self.bounds[nearest][1])
                before=order[at] if at<len(order) else None
            else:before=None
        lane=0 if px<self.board.winfo_width()/2 else 1
        value=deepcopy(self.draft)
        if before==key:
            self.block(value)['lane']=lane
        else:
            move_block(value,self.page,key,before,lane)
        self.change(value)

    def step_block(self,direction):
        order=[row['id'] for row in self.draft['pages'][self.page]['blocks']]
        index=order.index(self.selected);target=max(0,min(len(order)-1,index+direction))
        if index!=target:
            value=deepcopy(self.draft)
            rows=value['pages'][self.page]['blocks'];rows.insert(target,rows.pop(index));self.change(value)
        return 'break'

    def draw_items(self):
        if self.closed:return
        c=self.items;c.delete('all');self.item_bounds={}
        width=max(120,c.winfo_width())
        if not self.group:
            c.create_text(14,22,text=tr('无可排序按钮'),fill=MUTED,font=self.body_font,anchor='nw',width=width-28)
            self.item_up.configure(state='disabled');self.item_down.configure(state='disabled')
            return
        group=self.workspace.groups[self.group]
        order=self.draft['groups'][self.group]
        if self.item not in order:self.item=order[0] if order else None
        y=0
        for key in order:
            label=tr(group.captions[key])
            height=max(46,self.measure(c,label,self.body_font if hasattr(self,'body_font') else tkfont.Font(c,font=face(13)),width-43)+22)
            self.item_bounds[key]=(y,y+height)
            c.create_polygon(corners(1,y+2,width-4,y+height-2,4),fill=rgb_mix(PANEL,BLUE,.15) if key==self.item else PANEL,
                outline=BLUE if key==self.item else LINE,tags=key)
            for dx in (0,4):
                for dy in (0,4,8):c.create_rectangle(10+dx,y+16+dy,11+dx,y+17+dy,fill=MUTED,outline='')
            c.create_text(28,y+10,text=label,fill=INK,font=self.body_font,anchor='nw',width=width-43,tags=key)
            y+=height
        c.configure(scrollregion=(0,0,width,max(1,y)))
        index=order.index(self.item) if self.item else 0
        self.item_up.configure(state='normal' if index>0 else 'disabled')
        self.item_down.configure(state='normal' if index<len(order)-1 else 'disabled')

    def item_hit(self,y):
        return next((key for key,(start,end) in self.item_bounds.items() if start<=y<=end),None)

    def press_item(self,event):
        self.items.focus_set()
        key=self.item_hit(self.items.canvasy(event.y))
        if key:
            self.item=key;self.item_drag=(key,self.items.canvasy(event.y));self.draw_items()

    def move_item(self,event):
        if not self.item_drag:return
        y=self.items.canvasy(event.y)
        self.items.delete('insert')
        target=self.item_hit(y)
        if target:
            a,b=self.item_bounds[target]
            line=a if y<(a+b)/2 else b
            self.items.create_line(1,line,self.items.winfo_width()-4,line,fill=BLUE,width=2,tags='insert')
        self.edge_scroll(self.items,event)

    def release_item(self,event):
        if not self.item_drag:return
        self.stop_edge_scroll()
        key,origin=self.item_drag;self.item_drag=None
        self.items.delete('insert')
        y=self.items.canvasy(event.y)
        if abs(y-origin)<5:return
        target=self.item_hit(y)
        if target==key:return
        order=[item for item in self.draft['groups'][self.group] if item!=key]
        if target in order:
            a,b=self.item_bounds[target]
            index=order.index(target)+(y>(a+b)/2)
            before=order[index] if index<len(order) else None
        else:before=order[0] if y<0 else None
        value=deepcopy(self.draft);move_item(value,self.group,key,before);self.change(value)

    def step_item(self,direction):
        if not self.group or not self.item:return 'break'
        order=self.draft['groups'][self.group];index=order.index(self.item)
        target=max(0,min(len(order)-1,index+direction))
        if target!=index:
            value=deepcopy(self.draft);rows=value['groups'][self.group]
            rows.insert(target,rows.pop(index));self.change(value)
        return 'break'

    def undo(self):
        if self.history.back():self.refresh_inspector();self.queue_draw()
        return 'break'

    def redo(self):
        if self.history.forward():self.refresh_inspector();self.queue_draw()
        return 'break'

    def reset_page(self):
        value=deepcopy(self.draft)
        value['pages'][self.page]=deepcopy(self.workspace.defaults['pages'][self.page])
        for key,group in self.workspace.groups.items():
            if group.page==self.page:value['groups'][key]=list(group.items)
        self.change(value)

    def edge_scroll(self,canvas,event):
        direction=-1 if event.y<28 else 1 if event.y>canvas.winfo_height()-28 else 0
        if not direction or event.x<0 or event.x>canvas.winfo_width():
            self.stop_edge_scroll()
            return
        self.scroll_drag=(canvas,event.x,event.y,direction)
        if self.scroll_job is None:self.scroll_job=self.top.after(35,self.scroll_edge)

    def scroll_edge(self):
        self.scroll_job=None
        if self.closed or not self.scroll_drag:return
        from types import SimpleNamespace
        canvas,x,y,direction=self.scroll_drag
        canvas.yview_scroll(direction,'units')
        event=SimpleNamespace(x=x,y=y)
        if canvas is self.board and self.drag:self.move(event)
        elif canvas is self.items and self.item_drag:self.move_item(event)
        else:self.stop_edge_scroll()

    def stop_edge_scroll(self):
        if self.scroll_job is not None:self.top.after_cancel(self.scroll_job);self.scroll_job=None
        self.scroll_drag=None

    def reset_all(self):
        self.change(self.workspace.defaults)

    def save(self):
        try:self.workspace.save(self.draft)
        except (OSError,ValueError):
            self.notice.configure(text='布局未能保存，请重试',fg=GOLD)
            return 'break'
        self.notice.configure(text=tr('布局已应用'),fg=GOLD)
        return 'break'

    def close(self):
        if self.closed:return
        self.closed=True
        self.stop_edge_scroll()
        if self.job is not None:self.top.after_cancel(self.job);self.job=None
        self.history.undo.clear();self.history.redo.clear()
        if self.workspace.window is self:self.workspace.window=None
        if self.top.winfo_exists():self.top.destroy()

    def destroyed(self,event):
        if event.widget is self.top and not self.closed:self.close()
