"""The private author mode uses a local four-digit unlock dialog."""
import tkinter as tk
from tkinter import messagebox

from developer_debug import disable, enable
from ui_language import tr
from .layout import BLUE, GOLD, INK, INSET, LINE, MUTED, RED, face, text
from .modal_shell import Panel, Shell, action
from .window_registry import child_page


def unlock(parent,owner,on_enabled):
    top=child_page(parent,'author_debug_unlock')
    if top is not None:
        return top
    previous=parent.grab_current()
    top=child_page(parent,'author_debug_unlock',create=True)
    top.transient(parent)
    top.resizable(False,False)
    top.title('Crownwatch · '+tr('开发者调试模式'))
    shell=Shell(top,'开发者调试模式',GOLD,'forge')
    label=text(shell.body,'输入四位调试密码',fg=MUTED,size=13)
    label.pack(fill='x',padx=6,pady=(4,6))
    allowed=top.register(lambda s: not s or (len(s)<=4 and s.isascii() and s.isdecimal()))
    entry=tk.Entry(shell.body,show='•',bg=INSET,fg=INK,insertbackground=GOLD,
                   highlightbackground=LINE,highlightcolor=GOLD,highlightthickness=1,
                   font=face(20,True),relief='flat',bd=0,
                   validate='key',validatecommand=(allowed,'%P'))
    entry.pack(fill='x',padx=6,ipady=6)
    status=text(shell.body,'',fg=RED,size=12)
    status.pack(fill='x',padx=6,pady=(6,0))

    def finish():
        top.destroy()
        if previous and previous.winfo_exists():
            previous.grab_set()
    def submit(_=None):
        pin=entry.get()
        entry.delete(0,'end')
        try:
            valid=enable(owner,pin)
        except OSError as error:
            status.configure(text=tr(str(error)))
            return
        if not valid:
            status.configure(text=tr('四位密码不正确'))
            entry.focus_set()
            return
        finish()
        on_enabled()
    top._author_debug_submit=submit
    action(shell.actions,'取消',finish).pack(side='right')
    action(shell.actions,'开启调试',submit,accent=GOLD,symbol='forge',primary=True).pack(side='right',padx=(0,8))
    top.protocol('WM_DELETE_WINDOW',finish)
    top.bind('<Return>',submit)
    top.bind('<Escape>',lambda _:finish())
    top.update_idletasks()
    w,h=max(460,top.winfo_reqwidth()),top.winfo_reqheight()+10
    x=max(0,parent.winfo_rootx()+(parent.winfo_width()-w)//2)
    y=max(0,parent.winfo_rooty()+(parent.winfo_height()-h)//2)
    top.geometry(f'{w}x{h}+{x}+{y}')
    top.grab_set()
    entry.focus_set()
    return top


def add_panel(parent,owner):
    if not getattr(owner.root,'_crownwatch_can_debug',False):
        return
    panel=Panel(parent,'开发者调试模式',BLUE,'forge')
    panel.pack(fill='x',pady=(0,12))
    state=text(panel.content,'',fg=MUTED,size=13)
    state.pack(side='left',anchor='w',padx=(0,12))

    def refresh():
        active=getattr(owner.root,'_crownwatch_author_debug',False)
        state.configure(text=tr('调试模式已开启' if active else '调试模式未开启'))
        button.configure(text=tr('关闭调试' if active else '开启调试'))
        show_selfcheck = getattr(owner, 'sync_author_selfcheck', None)
        if show_selfcheck is not None:
            show_selfcheck()
    def toggle():
        if not getattr(owner.root,'_crownwatch_author_debug',False):
            unlock(panel.winfo_toplevel(),owner,refresh)
            return
        try:
            disable(owner)
        except OSError as error:
            messagebox.showerror(tr('开发者调试模式'),tr(str(error)),parent=panel)
            return
        refresh()
    button=action(panel.content,'开启调试',toggle,accent=BLUE,symbol='forge')
    button.pack(side='right')
    refresh()
