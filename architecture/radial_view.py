"""Retained native wheel canvas. Built lazily; no game reads or idle timers."""
import ctypes as C
from ctypes import wintypes as W
import math
from pathlib import Path
import sys
import cwmodel as tk
from cwmodel import font as tkfont

from radial_model import SLOTS,ring_points,hit_slot
from ui_language import tr

BG='#131517';SURFACE='#1D2023';RAISED='#303134';GOLD='#F2C66D'
TEXT='#F1E9D8';MUTED='#A9ADB0';GREEN='#8BDBA0';AMBER='#F0C575';KEY='#010203'
STATUS={'on':('开',GREEN),'off':('关',MUTED),'pending':('切换中',AMBER),
        'unknown':('未确认',AMBER),'unavailable':('暂不可用',MUTED),'empty':('空位',MUTED)}
FACE='Microsoft YaHei UI'

def wrapped(text,font,width):
    """Full words where possible, full characters otherwise. Never ellipsize."""
    lines=[];line=''
    for token in __import__('re').findall(r'[A-Za-z0-9]+(?:[\-\u2019\']+[A-Za-z0-9]+)*|[^A-Za-z0-9]',text):
        if token=='\n':
            lines.append(line.rstrip());line='';continue
        if font.measure(line+token)<=width:line+=token;continue
        if line.strip():lines.append(line.rstrip());line=''
        for char in token.lstrip():
            if line and font.measure(line+char)>width:lines.append(line);line=''
            line+=char
    if line.strip():lines.append(line.rstrip())
    return '\n'.join(lines) or '—'

class WheelCanvas(tk.Canvas):
    def __init__(self,parent,size=560,preview=False):
        super().__init__(parent,width=size,height=size,bg=BG if preview else KEY,highlightthickness=0,borderwidth=0)
        self.size=size;self.preview=preview;self.selected=None;self.rows=();self.items=[]
        self._icons={};self._icon_images=[];self._cursor=None;self._last_center=None
        self._center_layouts={};self._title_size=None
        self._build(size)

    def _build(self,size):
        self.delete('all');self.items=[];self._last_center=None;self._icon_images=[]
        self.size=size;self.center=size/2;self.scale=size/560
        c=self.center;s=self.scale
        self.inner=114*s;self.outer=270*s
        self.name_font=tkfont.Font(self,family=FACE,size=-max(12,round(14*s)))
        self.meta_font=tkfont.Font(self,family=FACE,size=-max(12,round(12*s)))
        self.number_font=tkfont.Font(self,family='Consolas',size=-max(12,round(12*s)))
        self.title_font=tkfont.Font(self,family=FACE,size=-max(18,round(21*s)),weight='bold')
        self.create_oval(c-self.outer,c-self.outer,c+self.outer,c+self.outer,fill=BG,outline='')
        for i in range(SLOTS):
            shape=self.create_polygon(ring_points(i,self.inner,self.outer,c),fill=SURFACE,outline='')
            angle=i*math.pi/4;x=c+math.sin(angle)*198*s;y=c-math.cos(angle)*198*s
            accent=self.create_arc(c-self.outer+2,c-self.outer+2,c+self.outer-2,c+self.outer-2,
                start=67.8-i*45,extent=44.4,style='arc',width=max(2,round(3*s)),outline=GOLD,state='hidden')
            number=self.create_text(c+math.sin(angle)*123*s,c-math.cos(angle)*123*s,
                text=str(i+1),fill=MUTED,font=self.number_font)
            icon=self.create_image(x,y)
            name=self.create_text(x,y,text='',fill=TEXT,font=self.name_font,anchor='n',justify='center')
            status=self.create_text(x,y,text='',fill=MUTED,font=self.meta_font)
            self.items.append(dict(shape=shape,accent=accent,number=number,icon=icon,name=name,status=status,x=x,y=y))
        self.create_oval(c-self.inner+3,c-self.inner+3,c+self.inner-3,c+self.inner-3,fill=BG,outline='')
        crown=((-14,-6),(-8,-1),(0,-9),(8,-1),(14,-6),(11,6),(-11,6))
        self.create_polygon(*(v for x,y in crown for v in (c+x*s,c-92*s+y*s)),fill='',outline=GOLD,width=max(1,round(s)))
        self.create_line(c-10*s,c-83*s,c+10*s,c-83*s,fill=GOLD,width=max(1,round(s)))
        self.create_text(c,c-69*s,text='Crownwatch',fill=GOLD,font=self.meta_font)
        self.center_name=self.create_text(c,c-26*s,text=tr('快捷轮盘'),fill=TEXT,font=self.title_font,justify='center',anchor='n')
        self.center_status=self.create_text(c,c+31*s,text='',fill=MUTED,font=self.name_font)
        self.center_hint=self.create_text(c,c+65*s,text=tr('中央取消'),fill=MUTED,font=self.meta_font)
        self.cursor=self.create_oval(0,0,0,0,fill=GOLD,outline=BG,width=2,state='hidden')

    def icon(self,name):
        if name in self._icons:return self._icons[name]
        base=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'assets/map_icons/style_4'
        path=base/(name+'.png')
        if not path.is_file():path=base/'castle.png'
        source=tk.PhotoImage(data=path.read_bytes(),format='png',master=self)
        step=max(1,math.ceil(max(source.width(),source.height())/round(32*self.scale)))
        image=source.subsample(step,step)
        self._icons[name]=image
        return image

    def set_rows(self,rows,hotkey='Alt+Q',*,controller=False):
        rows=tuple(rows)
        if rows==self.rows and getattr(self,'hotkey',None)==hotkey and self.controller==controller:return
        self.rows=rows;self.hotkey=hotkey;self.controller=controller
        for i,row in enumerate(rows):
            item=self.items[i];s=self.scale
            label=wrapped(row['label'],self.name_font,142*s)
            lines=label.count('\n')+1
            height=34*s+lines*self.name_font.metrics('linespace')+(6 if self.preview else 22)*s
            image=self.icon(row.get('icon','castle')) if row.get('key') else ''
            self.itemconfigure(item['icon'],image=image)
            self.coords(item['icon'],item['x'],item['y']-height/2+15*s)
            self.itemconfigure(item['name'],text=label,fill=TEXT if row.get('key') else MUTED)
            self.coords(item['name'],item['x'],item['y']-height/2+36*s)
            state,color=STATUS[row['state']]
            self.itemconfigure(item['status'],text=tr(state),fill=color,state='hidden' if self.preview else 'normal')
            self.coords(item['status'],item['x'],item['y']+height/2-9*s)
        self._update_center(force=True)

    def select(self,index):
        if getattr(self.master,'_surface',None):self.after_idle(self.master.update_idletasks)
        if index==self.selected:return
        old=self.selected;self.selected=index
        for i in (old,index):
            if i is None:continue
            active=i==index
            self.itemconfigure(self.items[i]['shape'],fill=RAISED if active else SURFACE)
            self.itemconfigure(self.items[i]['accent'],state='normal' if active else 'hidden')
            self.itemconfigure(self.items[i]['number'],fill=GOLD if active else MUTED)
        self._update_center()

    def _update_center(self,force=False):
        row=self.rows[self.selected] if self.selected is not None and self.selected<len(self.rows) else None
        signature=(self.selected,row['label'] if row else None,row['state'] if row else None,self.hotkey if hasattr(self,'hotkey') else '')
        if not force and self._last_center==signature:return
        self._last_center=signature
        if self.preview:
            self.itemconfigure(self.center_name,text=tr('位置')+' '+str(self.selected+1) if self.selected is not None else tr('选择位置'))
            self.coords(self.center_name,self.center,self.center-8*self.scale)
            self.itemconfigure(self.center_status,state='hidden');self.itemconfigure(self.center_hint,state='hidden')
            return
        label=row['label'] if row and row.get('key') else tr('快捷轮盘')
        layout=self._center_layouts.get(label)
        if layout is None:
            font_size=max(18,round(21*self.scale));floor=max(14,round(14*self.scale))
            while True:
                if self._title_size!=font_size:
                    self.title_font.configure(size=-font_size);self._title_size=font_size
                title=wrapped(label,self.title_font,186*self.scale)
                height=(title.count('\n')+1)*self.title_font.metrics('linespace')
                if height<=62*self.scale or font_size<=floor:break
                font_size-=1
            self._center_layouts[label]=(font_size,title,height)
        else:
            font_size,title,height=layout
            if self._title_size!=font_size:
                self.title_font.configure(size=-font_size);self._title_size=font_size
        status_height=self.name_font.metrics('linespace');hint_height=self.meta_font.metrics('linespace')
        top=self.center+12*self.scale-(height+6+status_height+8+hint_height)/2
        self.itemconfigure(self.center_name,text=title)
        self.coords(self.center_name,self.center,top)
        status_y=top+height+6+status_height/2
        self.coords(self.center_status,self.center,status_y)
        self.coords(self.center_hint,self.center,status_y+status_height/2+8+hint_height/2)
        state=row['state'] if row else 'empty'
        status,color=STATUS[state]
        if getattr(self,'controller',False):
            action='RS 确认 · LS 返回' if row else '右摇杆选位置'
        else:
            action='松开开启' if state=='off' else '松开关闭' if state=='on' else status if row else '中央取消'
        self.itemconfigure(self.center_status,text=tr(status) if row else '',fill=color)
        self.itemconfigure(self.center_hint,text=tr('选择位置') if self.preview else tr(action))

    def pointer(self,x,y):
        radius=max(3,4*self.scale)
        self.coords(self.cursor,x-radius,y-radius,x+radius,y+radius)
        self.itemconfigure(self.cursor,state='normal')
        self.tag_raise(self.cursor)

    def hit(self,x,y):
        return hit_slot(x-self.center,y-self.center,self.inner-8*self.scale,self.outer+10*self.scale)

class WheelWindow:
    """Non-activating HWND. Captures its own clicks; never focuses the game away."""
    def __init__(self,root,size,clicked,cancel):
        self.root=root;self.top=tk.Toplevel(root,bg=KEY);self.top.withdraw();self.top._display_layer=True
        self.top.overrideredirect(True);self.top.attributes('-topmost',True)
        self.top.attributes('-transparentcolor',KEY)
        self.top.attributes('-alpha',0.0)
        self.top.minsize(size,size)
        self.top.maxsize(size,size)
        self.canvas=WheelCanvas(self.top,size)
        self.canvas.place(x=0,y=0,width=size,height=size)
        self.canvas.bind('<ButtonRelease-1>',lambda e:clicked())
        self.canvas.bind('<Button-3>',lambda e:cancel())
        self.top.update_idletasks()
        self.api=C.WinDLL('user32',use_last_error=True)
        self.api.GetAncestor.argtypes=[W.HWND,W.UINT];self.api.GetAncestor.restype=W.HWND
        self.api.GetWindowLongPtrW.argtypes=[W.HWND,C.c_int];self.api.GetWindowLongPtrW.restype=C.c_ssize_t
        self.api.SetWindowLongPtrW.argtypes=[W.HWND,C.c_int,C.c_ssize_t];self.api.SetWindowLongPtrW.restype=C.c_ssize_t
        self.api.SetWindowPos.argtypes=[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT]
        self.api.RedrawWindow.argtypes=[W.HWND,C.c_void_p,W.HANDLE,W.UINT]
        self.hwnd=self._nonactivating_window()
        self.visible=False;self.position=None

    def _nonactivating_window(self):
        hwnd=self.api.GetAncestor(self.top.winfo_id(),2)
        style=self.api.GetWindowLongPtrW(hwnd,-20)
        self.api.SetWindowLongPtrW(hwnd,-20,style|0x80000|0x80|0x8000000)
        return hwnd

    def show(self,x,y):
        size=self.canvas.size
        # Signed offsets are needed for a game on a monitor left of the primary.
        self.top.geometry(f'{size}x{size}{int(x):+d}{int(y):+d}')
        self.position=(int(x),int(y))
        if not self.visible:
            self.top.deiconify()
        self.top.update_idletasks()
        if not self.visible:
            self.hwnd=self._nonactivating_window()
        self.api.SetWindowPos(self.hwnd,W.HWND(-1),int(x),int(y),size,size,0x10)
        if not self.visible:
            # Complete this window's first paint with its colour key in place.
            self.api.RedrawWindow(self.hwnd,None,None,0x185)
            self.top.attributes('-alpha',1.0)
        self.visible=True

    def hide(self):
        if self.visible:
            self.top.withdraw()
            self.top.attributes('-alpha',0.0)
            self.visible=False

    def close(self):
        self.hide();self.top.destroy()
