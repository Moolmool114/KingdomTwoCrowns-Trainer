"""Reading and confirmation surfaces in the approved desktop visual language."""
import tkinter as tk
from .layout import BG, INK, MUTED, GOLD, BLUE, RED, LINE, face, text
from .modal_shell import Shell, Panel, ScrollArea, action


def scroll_dialog(dialog, owner, title, bg, *, compact=False):
    dialog.owner, dialog.bg, dialog.wraps, dialog.width = owner, BG, [], 0
    dialog.top = top = tk.Toplevel(owner)
    top.withdraw()
    top.title(title)
    top.transient(owner)
    top.resizable(True, True)
    dialog.shell = Shell(top, title, GOLD, 'shield' if '协议' in title else 'book', compact=compact)
    dialog.footer = dialog.shell.actions
    dialog.area = ScrollArea(dialog.shell.body)
    dialog.canvas, dialog.body, dialog.item, dialog.scroll = (
        dialog.area.canvas, dialog.area.body, dialog.area.item, dialog.area.bar)
    dialog._section_body = None
    dialog.canvas.bind('<Configure>', dialog._resize, add='+')
    top.bind('<MouseWheel>', dialog._wheel)
    top.bind('<Button-4>', lambda event: dialog._units(-3))
    top.bind('<Button-5>', lambda event: dialog._units(3))
    top._scroll_dialog = dialog


def section(dialog, title, color=GOLD, symbol='book'):
    panel = Panel(dialog.body, title, color, symbol)
    panel.pack(fill='x', pady=(0, 12))
    dialog._section_body = panel.content
    return panel


def paragraph(dialog, value, color=INK, size=10, bold=False, pady=(0, 10), bullet=False):
    parent = dialog._section_body or dialog.body
    padding = 26 if dialog._section_body else 0
    if bullet:
        row = tk.Frame(parent, bg=parent.cget('bg'))
        row.pack(fill='x', pady=pady)
        text(row, '•', fg=color, size=13, anchor='nw', width=2).pack(side='left', anchor='n')
        parent, pady, padding = row, 0, padding+26
    widget = text(parent, value, fg=color, size=max(13, round(size*1.33)), bold=bold,
                  justify='left', anchor='nw', wraplength=540)
    widget.pack(fill='x', expand=True, pady=pady)
    dialog.wraps.append((widget, padding))
    return widget


def document(top, title, value, *, accent=BLUE, symbol='book', width=960, height=710):
    """Read-only content with a stable action dock and native text selection."""
    from tkinter import ttk
    top.title('Crownwatch · '+title)
    top.geometry(f'{min(width, top.winfo_screenwidth()-48)}x{min(height, top.winfo_screenheight()-80)}')
    top.minsize(min(660, top.winfo_screenwidth()-48), min(430, top.winfo_screenheight()-80))
    shell = Shell(top, title, accent, symbol)
    panel = Panel(shell.body, '内容', accent, symbol)
    panel.pack(fill='both', expand=True)
    area = tk.Text(panel.content, width=1, height=1, bg=panel.content.cget('bg'), fg=INK,
                   insertbackground=accent, bd=0, highlightthickness=0,
                   font=face(14), wrap='word', padx=8, pady=4)
    bar = ttk.Scrollbar(panel.content, command=area.yview, style='Crownwatch.Vertical.TScrollbar')
    bar.pack(side='right', fill='y')
    area.configure(yscrollcommand=bar.set)
    area.pack(side='left', fill='both', expand=True)
    area.insert('1.0', value)
    area.configure(state='disabled')
    action(shell.actions, '关闭', top.destroy, accent=accent).pack(side='right')
    top.bind('<Escape>', lambda event: top.destroy())
    top.bind('<MouseWheel>', lambda event: 'break')
    return shell, area
