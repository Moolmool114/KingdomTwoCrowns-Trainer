"""Choose which information appears on the shortcut deck."""
import tkinter as tk
from .window_registry import hide_on_close, new_page, show_page, when_opened

from shortcut_deck import DEFAULT_FIELDS, HOTKEYS, SECTIONS, selected_fields
from ui_language import tr
from .detail_widgets import Flow
from .dialogs import checkbutton
from .layout import AMBER, INK, MUTED, PANEL, bind_wrap, face, text
from .modal_shell import Panel, ScrollArea, Shell, action


def open_settings(ui):
    previous = getattr(ui,'shortcut_settings',None)
    if previous is not None and previous.winfo_exists():
        return show_page(previous)
    top = ui.shortcut_settings = new_page(ui.window)
    top.title(tr('快捷看板内容'))
    top.transient(ui.window)
    top.geometry('824x610')
    top.minsize(650,535)
    shell = Shell(top,'快捷看板内容',AMBER,'bars','Ctrl+F11')
    owner = ui.owner
    selected = owner.overlay.shortcut_deck_fields
    variables = {}

    scroll = ScrollArea(shell.body,accent=AMBER)
    columns = []
    for column, weight in enumerate((3,2)):
        scroll.body.columnconfigure(column,weight=weight,uniform='shortcut')
        lane = tk.Frame(scroll.body,bg=scroll.body.cget('bg'))
        lane.grid(row=0,column=column,sticky='new',padx=(0,9) if not column else 0)
        columns.append(lane)
    for i,(title,fields) in enumerate(SECTIONS):
        panel = Panel(columns[1 if i==2 else 0],title,AMBER,('controls','bars','flag')[i])
        panel.pack(fill='x',pady=(0,7))
        if i==2:
            description = text(panel.content,'两侧可独立开启，敌情来自前沿预警。',fg=MUTED,size=12,justify='left')
            description.pack(fill='x',pady=(0,7))
            bind_wrap(description,panel.content,4)
        flow = Flow(panel.content,gap=4)
        flow.pack(fill='x')
        options = tuple((key,f'{cap}  {tr(label)}') for key,cap,label in HOTKEYS) if i == 0 else fields
        for key, label in options:
            value = variables[key] = tk.BooleanVar(top, value=key in selected)
            widget = checkbutton(flow,text=label,variable=value,fg=INK,bg=PANEL,
                                 font=face(13),padx=6,pady=3)
            flow.add(widget)

    feedback = tk.StringVar(top)
    tk.Label(shell.footer_notice,textvariable=feedback,fg=MUTED,bg=shell.footer.cget('bg'),
             font=face(12),anchor='w').pack(side='left')

    def save():
        keys = sorted(key for key,variable in variables.items() if variable.get())
        prefs = owner._load_user_preferences()
        prefs['shortcut_deck_fields'] = keys
        if owner._save_user_preferences(prefs) is False:
            feedback.set(tr('设置未保存，请重试'))
            return
        owner.overlay.shortcut_deck_fields = selected_fields(keys)
        owner._hud_last_signature = None
        owner._hud_content_due = 0.
        feedback.set(tr('已应用'))

    def reset():
        for key,value in variables.items():
            value.set(key in DEFAULT_FIELDS)
        save()

    action(shell.actions,'恢复默认',reset,accent=AMBER).pack(side='left')
    action(shell.actions,'应用',save,accent=AMBER,primary=True).pack(side='right')
    action(shell.actions,'关闭',hide_on_close(top)).pack(side='right',padx=6)
    def fill():
        for key,value in variables.items():value.set(key in owner.overlay.shortcut_deck_fields)
    when_opened(top,fill,repeat=True)
    return top
