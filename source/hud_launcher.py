"""A small pixel-art tab on the game's HUD rail."""
import tkinter as tk

from ui_language import tr
from win32_bindings import fullscreen_client, show_without_activation, stack_hud_over_game

WIDTH, HEIGHT = 30, 23
STYLES = {
    'medieval': ('#261d17','#805b38','#ebc68a'),
    'shogun': ('#29201b','#9b5846','#edc396'),
    'dead_lands': ('#29222e','#7c607e','#e0c4d4'),
    'norse_lands': ('#18292b','#537f85','#bce1da'),
    'call_of_olympus': ('#252230','#827296','#ead2a6'),
    'pharaoh_lands': ('#302414','#a68145','#f3d7a3'),
}


def rail_position(width,height,map_height,deck=None):
    if width<360 or height-map_height<70:
        return None
    y=height-map_height-HEIGHT-4
    # Extend the shortcut deck's end cap when a right-hand gutter is free.
    if deck and 6<=deck[1]<=height-HEIGHT-4:
        if deck[2]+WIDTH+10<=width:
            return round(deck[2])+3,round(deck[1])
        if deck[0]>=WIDTH+10:
            return round(deck[0])-WIDTH-3,round(deck[1])
        if deck[1]<=y+HEIGHT and deck[3]>=y:
            y=round(deck[1])-HEIGHT-3
    return width-WIDTH-13,max(8,y)


class HudLauncher:
    def __init__(self, root, user, restored=None):
        self.root,self.user,self.restored=root,user,restored
        self.window=self.hwnd=None
        self.root_hwnd=self.shown=None
        self.enabled=True
        self.theme='medieval'

    def _paint(self,hover=False):
        surface,edge,gold=STYLES.get(self.theme,STYLES['medieval'])
        c=self.art
        c.configure(bg=edge)
        if hasattr(self,'plate'):
            c.itemconfigure(self.plate,fill='#302b29' if hover else surface,outline=edge)
            c.itemconfigure(self.mark,fill='#fff0c2' if hover else gold)
            c.itemconfigure(self.arrow,fill='#fff0c2' if hover else gold)
            return
        self.plate=c.create_polygon(1,4,4,1,25,1,28,4,28,18,25,21,4,21,1,18,
                                   fill=surface,outline=edge,width=1)
        self.mark=c.create_polygon(6,8,9,10,12,6,15,10,18,8,16,15,8,15,fill=gold)
        self.arrow=c.create_line(20,13,23,10,26,13,fill=gold,width=1)
        self.foot=c.create_line(8,17,16,17,fill=edge)

    def _window(self):
        if self.window is not None:
            return self.window
        top=self.window=tk.Toplevel(self.root)
        top.bind('<Destroy>',self._destroyed)
        top._advisor_interactive=True
        top.withdraw()
        top.overrideredirect(True)
        top.title(tr('唤醒 Crownwatch'))
        self.art=tk.Canvas(top,width=WIDTH,height=HEIGHT,bd=0,highlightthickness=0,
                           cursor='hand2',takefocus=False)
        self.art.pack(fill='both',expand=True)
        self.art.bind('<Enter>',lambda _:self._paint(True))
        self.art.bind('<Leave>',lambda _:self._paint())
        self.art.bind('<ButtonRelease-1>',lambda _:self.activate())
        top.bind('<Map>',self._mapped)
        self._paint()
        return top

    def _window_exists(self,top):
        try:
            return bool(top.winfo_exists())
        except tk.TclError:
            return False

    def _forget_window(self,top):
        if top is self.window:
            self.window=self.hwnd=None
            self.shown=None

    def _destroyed(self,event):
        top=self.window
        if top is not None and (event.widget is top or getattr(event.widget,'_w',None)==top._w):
            self._forget_window(top)

    def sync(self,rect,foreground,allowed,mount=None,theme='medieval'):
        if not (self.enabled and allowed and rect and rect[0] and foreground==rect[0]):
            self.hide()
            return
        game,x,y,w,h=rect
        location=mount or rail_position(w,h,0)
        if location is None:
            self.hide()
            return
        key=tuple(rect),location,theme
        if key==self.shown:return
        if not self.root_hwnd:
            iid=self.root.winfo_id()
            self.root_hwnd=self.user.GetAncestor(iid,2) or iid
        changed_theme=theme!=self.theme
        self.theme=theme
        top=self._window()
        if changed_theme:self._paint()
        newly_shown=self.shown is None
        self.shown=key
        if newly_shown:
            top.geometry(f'{WIDTH}x{HEIGHT}+{x+location[0]}+{y+location[1]}')
            top.deiconify()
        elif self.hwnd:self._position()

    def _mapped(self,event):
        if event.widget is not self.window or self.shown is None:return
        iid=self.window.winfo_id()
        self.hwnd=self.user.GetAncestor(iid,2) or iid
        style=self.user.GetWindowLongW(self.hwnd,-20)
        self.user.SetWindowLongW(self.hwnd,-20,style|0x08000000|0x80)
        self._position()

    def _position(self):
        (game,x,y,_,_),location,_=self.shown
        left,upper=x+location[0],y+location[1]
        self.user.SetWindowPos(self.hwnd,None,left,upper,WIDTH,HEIGHT,0x0014)
        stack_hud_over_game(self.user,self.hwnd,game)

    def activate(self):
        if self.shown is None:return False
        rect=self.shown[0]
        self.hide()
        if self.root_hwnd and fullscreen_client(self.user,rect):
            show_without_activation(self.user,self.root_hwnd)
        else:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            if self.root_hwnd:
                self.user.SetForegroundWindow(self.root_hwnd)
        if self.restored is not None:self.restored()
        return True

    def hide(self):
        top=self.window
        self.shown=None
        if top is None:return
        try:
            top.withdraw()
        except tk.TclError:
            if self._window_exists(top):raise
            self._forget_window(top)

    def close(self):
        self.hide()
        top=self.window
        if top is None:return
        try:
            top.destroy()
        except tk.TclError:
            if self._window_exists(top):raise
        finally:
            self._forget_window(top)
