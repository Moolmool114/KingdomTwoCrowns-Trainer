"""Inline wheel editor with draft slots and explicit apply."""
from crownwatch_ui.dialogs import menubutton as desktop_menubutton
import tkinter as tk

from radial_model import DEFAULT_SLOTS,assign_slot,normalize_config
from radial_view import SURFACE,RAISED,TEXT,MUTED,GOLD,FACE
from ui_language import tr

class FeatureList(tk.Canvas):
    """Wrapped feature names with a local selection; no clipped Listbox text."""
    def __init__(self,parent,*,height,**kwargs):
        super().__init__(parent,bg=SURFACE,highlightthickness=0,borderwidth=0,width=1,height=height,takefocus=True,**kwargs)
        import tkinter.font as tkfont
        self.font=tkfont.Font(self,family=FACE,size=-14);self.names=();self.bounds=[];self.selected=None;self.width=0
        self.bind('<Configure>',lambda e:self.draw(e.width) if e.width!=self.width else None)
        self.bind('<Button-1>',self.click)
        self.bind('<Up>',lambda e:self.step(-1));self.bind('<Down>',lambda e:self.step(1))
    def set_names(self,names):
        self.names=tuple(names);self.selected=0 if self.names else None
        if self.width:
            self.yview_moveto(0)
            self.draw(self.width)
    def draw(self,width):
        from radial_view import wrapped
        self.width=width;self.delete('all');self.bounds=[];self.labels=[];self.painted=None
        self.highlight=self.create_rectangle(0,0,0,0,fill=RAISED,outline='')
        y=0
        for name in self.names:
            label=wrapped(name,self.font,max(90,width-24));height=max(35,(label.count('\n')+1)*self.font.metrics('linespace')+14)
            self.labels.append(self.create_text(12,y+7,text=label,font=self.font,fill=TEXT,anchor='nw'))
            self.bounds.append((y,y+height));y+=height
        if not self.names:self.create_text(12,12,text=tr('无匹配功能'),font=self.font,fill=MUTED,anchor='nw')
        self.configure(scrollregion=(0,0,width,max(1,y)),yscrollincrement=25);self.paint()
    def paint(self):
        if not self.width:return
        if self.painted is not None:
            self.itemconfigure(self.labels[self.painted],fill=TEXT)
        self.painted=self.selected
        if self.selected is None:self.itemconfigure(self.highlight,state='hidden');return
        y1,y2=self.bounds[self.selected]
        self.coords(self.highlight,4,y1,self.width-4,y2)
        self.itemconfigure(self.highlight,state='normal');self.tag_lower(self.highlight)
        self.itemconfigure(self.labels[self.selected],fill=GOLD)
    def selection_set(self,index):
        if 0<=index<len(self.names):self.selected=index;self.paint()
    def curselection(self):return (self.selected,) if self.selected is not None else ()
    def size(self):return len(self.names)
    def click(self,event):
        self.focus_set();y=self.canvasy(event.y)
        index=next((i for i,(a,b) in enumerate(self.bounds) if a<=y<b),None)
        if index is not None:self.selection_set(index)
    def step(self,delta):
        if self.names:
            self.selection_set(max(0,min(len(self.names)-1,(self.selected or 0)+delta)))
            a,b=self.bounds[self.selected];height=self.winfo_height();total=max(1,float(self.cget('scrollregion').split()[-1]))
            if a<self.canvasy(0):self.yview_moveto(a/total)
            elif b>self.canvasy(0)+height:self.yview_moveto(max(0,b-height)/total)
        return 'break'

class WheelEditor:
    def __init__(self,owner,parent):
        self.owner=owner;self.parent=parent;self.selected=0;self.result_keys=[]
        self.draft=normalize_config(owner._radial_config,owner._radial_catalog)
        self.enabled=tk.BooleanVar(parent,value=self.draft['enabled'])
        self.hotkey=tk.StringVar(parent,value=self.draft['hotkey'])
        self.search=tk.StringVar(parent);self.group=tk.StringVar(parent,value='全部功能')
        self.font=(FACE,-14)
        from crownwatch_ui.settings_pages import wheel
        wheel(self)
        parent.bind('<Destroy>',self.destroyed,add='+')

    def choice(self,parent,variable,values,width=18):
        button=desktop_menubutton(parent,textvariable=variable,bg=RAISED,fg=TEXT,
            activebackground='#414245',activeforeground=TEXT,relief='flat',borderwidth=0,
            indicatoron=True,anchor='w',font=self.font,padx=10,pady=7,width=width)
        menu=tk.Menu(button,tearoff=False,bg=SURFACE,fg=TEXT,activebackground=RAISED,
            activeforeground=GOLD,font=self.font,relief='flat',borderwidth=0)
        for value in values:menu.add_radiobutton(label=tr(value),variable=variable,value=value)
        button.configure(menu=menu)
        return button

    def filter(self):
        search=self.search.get().casefold().replace(' ','');group=self.group.get()
        matches=[entry for entry in self.owner._radial_catalog.values() if (group=='全部功能' or entry.group==group)
            and (not search or search in (entry.label+tr(entry.label)+entry.key).casefold().replace(' ',''))]
        self.result_keys=[entry.key for entry in matches];self.list.set_names(tr(entry.label) for entry in matches)
        self.apply_button.configure(state='normal' if matches else 'disabled')
        self.group_caption.set(tr(group))

    def translate(self):
        menu=self.group_input.nametowidget(self.group_input.cget('menu'))
        for index, group in enumerate(self.groups):
            menu.entryconfigure(index,label=tr(group))
        self.filter()
        self.redraw()

    def redraw(self):
        self.wheel.set_rows(self.owner.radial_rows(self.draft),self.hotkey.get());self.wheel.select(self.selected)
        self.position.configure(text=tr('位置')+' '+str(self.selected+1))
        key=self.draft['slots'][self.selected]
        self.assigned.configure(text=tr(self.owner._radial_catalog[key].label) if key else tr('空位'))

    def slot_clicked(self,event):
        index=self.wheel.hit(event.x,event.y)
        if index is not None:self.selected=index;self.redraw()

    def assign(self):
        selection=self.list.curselection()
        if not selection or selection[0]>=len(self.result_keys):return
        self.draft=assign_slot(self.draft,self.selected,self.result_keys[selection[0]])
        self.receipt.configure(text='');self.redraw()

    def remove(self):
        self.draft=assign_slot(self.draft,self.selected,'');self.receipt.configure(text='');self.redraw()

    def defaults(self):
        self.restore(dict(slots=DEFAULT_SLOTS))

    def revert(self):
        self.restore(self.owner._radial_config)

    def restore(self,config):
        self.draft=normalize_config(config,self.owner._radial_catalog)
        self.enabled.set(self.draft['enabled'])
        self.hotkey.set(self.draft['hotkey'])
        self.receipt.configure(text='')
        self.redraw()

    def key_changed(self,*_):
        self.receipt.configure(text='')
        self.redraw()

    def save(self):
        config=dict(self.draft,enabled=self.enabled.get(),hotkey=self.hotkey.get())
        if self.owner.save_radial_config(config):
            self.restore(self.owner._radial_config)
            self.receipt.configure(text=tr('轮盘设置已应用'))
        else:self.receipt.configure(text=tr('保存失败'))

    def destroyed(self,event):
        if event.widget is self.parent:
            for var,token in self.traces:var.trace_remove('write',token)
