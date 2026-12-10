"""Route a wheel only to the scroll surface under the pointer in its own window."""
import tkinter as tk

NATIVE_SCROLL={'Text','Listbox','Treeview','TCombobox','Combobox','Spinbox','TSpinbox','Scale','TScale'}

def scroll_at_pointer(canvas,event):
    try:
        if not canvas.winfo_exists() or not canvas.winfo_ismapped():return
        widget=canvas.winfo_containing(event.x_root,event.y_root)
        if widget is None or widget.winfo_toplevel() is not canvas.winfo_toplevel():return
        if widget.winfo_class() in NATIVE_SCROLL:return
        while widget is not None and widget is not canvas:widget=getattr(widget,'master',None)
        if widget is None:return
        steps=int(-event.delta/120)
        if steps:
            canvas.yview_scroll(steps,'units')
            return 'break'
    except (tk.TclError,AttributeError):return
