"""Keep complete block titles readable when a block occupies one lane."""
import tkinter as tk
from tkinter import font as tkfont
from .layout import MUTED, text


def adaptive_titles(head, title, subtitle, accent):
    copy = tk.Frame(head, bg=head.cget('bg'))
    copy.pack(side='left', fill='x', expand=True)
    label = text(copy, title, fg=accent, size=16, bold=True)
    sub = text(copy, subtitle, fg=MUTED, size=12)
    label.pack(side='left', padx=(0,12), pady=6)
    sub.pack(side='left', pady=6)
    first = tkfont.Font(label,label.cget('font'))
    second = tkfont.Font(sub,sub.cget('font'))
    state = [None]
    measured = [None,0]
    def arrange(_=None):
        if not head.winfo_exists() or not copy.winfo_exists() or not label.winfo_exists() or not sub.winfo_exists():
            return
        width = max(80, copy.winfo_width())
        captions = label.cget('text'),sub.cget('text'),label.cget('font'),sub.cget('font')
        if captions != measured[0]:
            measured[:] = captions,int(label.tk.call('font','measure',captions[2],captions[0]))+int(sub.tk.call('font','measure',captions[3],captions[1]))+14
        stacked = measured[1] > width
        signature = stacked,width if stacked else 0
        if signature == state[0]:
            return
        previous = state[0]
        state[0] = signature
        if previous is not None and previous[0] == stacked:
            if stacked:
                label.configure(wraplength=width-6)
                sub.configure(wraplength=width-6)
            return
        label.pack_forget();sub.pack_forget()
        label.configure(wraplength=width-6 if stacked else 0, justify='left')
        sub.configure(wraplength=width-6 if stacked else 0, justify='left')
        if stacked:
            label.pack(fill='x',anchor='w',pady=(5,1))
            sub.pack(fill='x',anchor='w',pady=(0,5))
        else:
            label.pack(side='left',padx=(0,12),pady=6)
            sub.pack(side='left',pady=6)
    copy.bind('<Configure>',arrange)
    label.bind('<Configure>',arrange)
    return copy,label,sub
