"""Shared edit focus and clear affordances for Crownwatch's text fields."""
import ctypes as C
from ctypes import wintypes as W
import tkinter as tk

from .detail_widgets import watch


def editable(widget):
    return (widget is not None
            and widget.winfo_class() in ('Entry', 'TEntry', 'Text', 'Spinbox', 'TSpinbox', 'TCombobox')
            and str(widget.cget('state')) not in ('disabled', 'readonly'))


class EditFocus:
    def __init__(self, owner):
        self.owner, self.root = owner, owner.root
        self.imm = C.WinDLL('imm32')
        self.imm.ImmAssociateContext.argtypes = [W.HWND, W.HANDLE]
        self.imm.ImmAssociateContext.restype = W.HANDLE
        self.user = C.WinDLL('user32')
        self.user.GetFocus.restype = W.HWND
        self.user.GetAncestor.argtypes = [W.HWND, W.UINT]
        self.user.GetAncestor.restype = W.HWND
        self.user.IsWindow.argtypes = [W.HWND]
        self.detached = {}
        self.job = None
        self.root.bind_all('<Button-1>', self.clicked, add='+')
        self.root.bind_all('<FocusIn>', self.entered, add='+')
        self.root.bind_all('<FocusOut>', self.queue, add='+')
        self.root.bind('<Destroy>', self.destroyed, add='+')
        self.sync()

    def queue(self, _event=None):
        if self.job is None:
            self.job = self.root.after_idle(self.sync)

    def entered(self, _event):
        if self.job is not None:
            self.root.after_cancel(self.job)
        self.sync()

    def clicked(self, event):
        widget = event.widget
        if not isinstance(widget, tk.Misc) or not widget.winfo_exists():
            return
        focus = self.root.focus_get()
        if not editable(widget) and editable(focus):
            top = widget.winfo_toplevel()
            if focus.winfo_toplevel() is top:
                # Clicks on the magnifier and clear button belong to the entry.
                node = widget
                while node is not top and not getattr(node, '_entry_mount', False):
                    node = node.master
                if node is top:
                    if widget.winfo_class() == 'TCombobox' and str(widget.cget('state')) == 'readonly':
                        widget.focus_set()
                    else:
                        top.focus_set()
        self.queue()

    def sync(self):
        self.job = None
        hwnd = self.user.GetFocus()
        focused = self.root.focus_get() if hwnd else None
        typing = editable(focused)
        self.owner._basic_typing = typing
        desired = set()
        if hwnd and not typing:
            desired = {hwnd, self.user.GetAncestor(hwnd, 2)} - {0, None}
        for handle in self.detached.keys() - desired:
            old = self.detached.pop(handle)
            if old and self.user.IsWindow(handle):
                self.imm.ImmAssociateContext(handle, old)
        for handle in desired - self.detached.keys():
            self.detached[handle] = self.imm.ImmAssociateContext(handle, None)

    def destroyed(self, event):
        if event.widget is self.root and self.job is not None:
            self.root.after_cancel(self.job)
            self.job = None


def clear_affordance(parent, entry, value, *, background, foreground, font):
    parent._entry_mount = True
    slot = tk.Frame(parent, bg=background)
    slot.pack(side='right', fill='y', padx=(0, 2))

    def clear():
        entry.focus_set()
        value.set('')
        return 'break'

    button = tk.Button(slot, text='×', font=font, command=clear, cursor='hand2',
                       bg=background, fg=foreground, activebackground=background, activeforeground=foreground,
                       borderwidth=0, highlightthickness=0, padx=2, pady=0)
    slot.configure(width=button.winfo_reqwidth())
    slot.pack_propagate(False)

    def sync(*_):
        if value.get():
            button.place(relx=.5, rely=.5, anchor='center')
        else:
            if button.focus_get() is button:
                entry.focus_set()
            button.place_forget()

    watch(value, slot, sync)
    sync()
    return button
