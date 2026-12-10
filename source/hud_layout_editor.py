"""Local layout preview, owned by the application, never by its HUD window."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
from copy import deepcopy
import tkinter as tk
from tkinter import messagebox
from hud_layout import CARDS, Layout, clean_profile
from ui_language import tr
from crownwatch_ui.window_registry import new_page, show_page

BG='#151A1B';SURFACE='#20292A';INK='#E4E6DF';MUTED='#A2B0AA';GOLD='#D6B879'


class LayoutEditor:
    def __init__(self,root,profile,commit,window_state=None,base_boxes=None,display_dpi=None):
        self.commit=commit;self.original=clean_profile(profile);self.profile=deepcopy(self.original)
        self.selected='stats';self.drag=None;self.undo=[];self.boxes={};self.closed=False
        self.base_boxes=dict(base_boxes or {})
        self.display_dpi=display_dpi if isinstance(display_dpi,(int,float)) and 72<=display_dpi<=768 else 144
        self.ui_scale=max(1.,min(float(root.tk.call('tk','scaling'))*.75,
            root.winfo_screenwidth()/800,root.winfo_screenheight()/640))
        self.width,self.height=1920,1080
        if window_state and len(window_state)>=5 and window_state[3]>0 and window_state[4]>0:
            self.width,self.height=int(window_state[3]),int(window_state[4])
        self.top=new_page(root);self.top.title('Crownwatch · '+tr('信息卡布局'))
        self.top.configure(bg=BG);self.top.transient(root)
        w=min(self.px(1160),max(640,root.winfo_screenwidth()-self.px(60)));h=min(self.px(760),max(500,root.winfo_screenheight()-self.px(60)))
        self.top.geometry(f'{w}x{h}');self.top.minsize(min(self.px(640),w),min(self.px(500),h))
        self.top.protocol('WM_DELETE_WINDOW',self.close)
        self.top.bind('<Escape>',lambda e:self.close());self.top.bind('<Control-z>',lambda e:self.restore_step())
        from crownwatch_ui.settings_pages import layout
        layout(self)

    def label(self,parent,text,size=14,color=INK):
        return tk.Label(parent,text=tr(text),bg=BG,fg=color,font=self.face(size))

    def px(self,value):return round(value*self.ui_scale)
    def face(self,size):return ('Microsoft YaHei UI',-self.px(size))

    def button(self,parent,text,command,primary=False):
        return desktop_button(parent,text=tr(text),command=command,bg=GOLD if primary else SURFACE,
            fg=BG if primary else INK,activebackground='#E7CAA0' if primary else '#34403C',
            relief='flat',borderwidth=0,padx=self.px(14),pady=self.px(8),cursor='hand2',font=self.face(14))

    def checkpoint(self):
        if not self.undo or self.undo[-1]!=self.profile:self.undo.append(deepcopy(self.profile))
        self.undo=self.undo[-32:]

    def choose(self,event=None):
        index=self.list.curselection()
        if not index:return
        self.selected=tuple(CARDS)[index[0]]
        self.size.set(round(self.profile['cards'].get(self.selected,{}).get('size',1)*100));self.paint()

    def paint(self):
        if self.closed:return
        c=self.canvas;c.delete('all');cw=max(1,c.winfo_width());ch=max(1,c.winfo_height())
        self.ratio=min((cw-24)/self.width,(ch-32)/self.height)
        self.origin=((cw-self.width*self.ratio)/2,(ch-self.height*self.ratio)/2)
        ox,oy=self.origin;s=self.ratio;w,h=self.width*s,self.height*s
        c.create_rectangle(ox,oy,ox+w,oy+h,fill='#0C1426',outline='#2B4162')
        # The reserved map lane remains the same physical height in the game.
        mh=min(302,self.height*.38);my=oy+(self.height-mh)*s
        c.create_rectangle(ox,my,ox+w,oy+h,fill='#142638',outline='')
        c.create_line(ox,my,ox+w,my,fill='#4995FF')
        c.create_text(ox+self.px(12),oy+h-self.px(12),text=tr('岛屿小地图'),anchor='sw',font=self.face(12),fill=MUTED)
        model=Layout(self.profile);model.dpi=self.display_dpi;self.boxes={}
        ordered=[k for k in CARDS if k!=self.selected]+[self.selected]
        for key in ordered:
            name,box=CARDS[key]
            x,y,r,b=box
            # Screen positions follow their edge; card dimensions remain design pixels.
            if (x+r)/2>1280:x+=self.width-1920;r+=self.width-1920
            elif (x+r)/2>640:x+=(self.width-1920)/2;r+=(self.width-1920)/2
            if (y+b)/2>540:y+=self.height-1080;b+=self.height-1080
            if key=='shortcuts':y=self.height-mh-30;b=y+24
            x,y,r,b=self.base_boxes.get(key,(x,y,r,b))
            model.transform(key,(x,y,r,b),self.width,self.height,mh)
            box=model.bounds[key];self.boxes[key]=box
            coords=tuple((ox if i%2==0 else oy)+v*s for i,v in enumerate(box))
            chosen=key==self.selected;color='#F5B800' if chosen else '#43678B'
            c.create_rectangle(*coords,fill='#3C3420' if chosen else '#162437',outline=color,width=self.px(2 if chosen else 1),tags=key)
            # Full names, displayed at readable preview size rather than microtext.
            x1,y1,x2,y2=coords
            if y2-y1>=self.px(18) and x2-x1>=self.px(85):
                c.create_text((x1+x2)/2,(y1+y2)/2,text=tr(name),fill='#FFE2A1' if chosen else MUTED,
                    font=self.face(12),width=max(self.px(40),x2-x1-self.px(4)),tags=key)
            elif chosen:
                c.create_line(x1+10,y2,x1+10,y2+14,fill='#F5B800',tags=key)
                c.create_text(x1+10,y2+18,text=tr(name),anchor='nw',font=self.face(13),fill='#F5B800',tags=key)
        self.model=model
        self.selected_caption.configure(text=tr(CARDS[self.selected][0])+'  ·  '+str(round(self.profile['cards'].get(self.selected,{}).get('size',1.)*100))+'%')

    def press(self,event):
        self.canvas.focus_set();ox,oy=self.origin;s=self.ratio
        x=(event.x-ox)/s;y=(event.y-oy)/s
        for key,box in reversed(tuple(self.boxes.items())):
            if box[0]<=x<=box[2] and box[1]<=y<=box[3]:
                self.selected=key;self.list.selection_clear(0,'end');self.list.select_set(tuple(CARDS).index(key))
                self.size.set(round(self.profile['cards'].get(key,{}).get('size',1)*100))
                self.checkpoint();self.drag=(x-box[0],y-box[1]);self.paint();return

    def position(self,x,y):
        box=self.boxes[self.selected];w=box[2]-box[0];h=box[3]-box[1]
        bottom=max(40,self.height-min(302,self.height*.38))
        row=self.profile['cards'].setdefault(self.selected,{'size':1.})
        row['x']=min(1.,max(0.,(x-8)/max(1,self.width-16-w)))
        row['y']=min(1.,max(0.,(y-8)/max(1,bottom-16-h)))
        self.paint()

    def move(self,event):
        if self.drag:
            ox,oy=self.origin;s=self.ratio
            self.position(round(((event.x-ox)/s-self.drag[0])/8)*8,round(((event.y-oy)/s-self.drag[1])/8)*8)

    def release(self,event=None):self.drag=None

    def nudge(self,dx,dy):
        self.checkpoint();box=self.boxes[self.selected];self.position(box[0]+dx*8,box[1]+dy*8)

    def resize(self,value):
        size=int(float(value))/100
        if self.profile['cards'].get(self.selected,{}).get('size',1.)==size:return
        self.checkpoint();self.profile['cards'].setdefault(self.selected,{})['size']=size;self.paint()

    def automatic(self):self.checkpoint();self.profile['auto']=self.auto.get();self.paint()
    def resize_world(self,value):self.checkpoint();self.profile['world_size']=int(value.rstrip('%'))/100;self.paint()
    def reset_card(self):self.checkpoint();self.profile['cards'].pop(self.selected,None);self.size.set(100);self.paint()
    def reset_all(self):self.checkpoint();self.profile=clean_profile(None);self.auto.set(True);self.size.set(100);self.world_size.set('100%');self.paint()
    def restore_step(self):
        if self.undo:
            self.profile=self.undo.pop();self.auto.set(self.profile['auto']);self.size.set(round(self.profile['cards'].get(self.selected,{}).get('size',1.)*100));self.world_size.set(str(round(self.profile['world_size']*100))+'%');self.paint()

    def save(self):
        try:self.commit(deepcopy(self.profile))
        except OSError:
            messagebox.showerror('Crownwatch',tr('布局保存失败'),parent=self.top);return
        self.original=deepcopy(self.profile)
        self.message.configure(text=tr('布局已应用'))

    def close(self):
        self.closed=True;self.top.destroy()


def open_editor(root,profile,commit,window_state=None,base_boxes=None,display_dpi=None):
    old=getattr(root,'_crownwatch_layout_editor',None)
    if old and not old.closed:
        if getattr(old.top,'_cw_warmed',False):
            old.original=clean_profile(profile);old.profile=deepcopy(old.original)
            old.base_boxes=dict(base_boxes or {})
            if window_state and window_state[3]>0 and window_state[4]>0:
                old.width,old.height=window_state[3:5]
            if isinstance(display_dpi,(int,float)) and 72<=display_dpi<=768:old.display_dpi=display_dpi
            old.auto.set(old.profile['auto'])
            old.world_size.set(str(round(old.profile['world_size']*100))+'%')
            old.choose()
        show_page(old.top)
        return old
    editor=LayoutEditor(root,profile,commit,window_state,base_boxes,display_dpi);root._crownwatch_layout_editor=editor
    return editor
