"""Preferences and directional auditions for the in-use sound system."""
from tkinter import filedialog, ttk
import tkinter as tk

from software_sound import CUES, TONE_LABELS, sound_profile
from ui_language import tr
from .dialogs import checkbutton
from .layout import BLUE, BUTTON, GOLD, INK, INSET, LINE, MUTED, RED, bind_wrap, face, text
from .modal_shell import Panel, Shell, action, choice
from .window_registry import hide_on_close, new_page, show_page, when_opened

VOLUMES = tuple(f'{value}%' for value in range(0,101,10))
DIRECTION_LABELS = {'center':'居中','left':'左侧','right':'右侧'}


def open_settings(ui):
    top = getattr(ui,'audio_settings',None)
    if top is not None and top.winfo_exists():
        return show_page(top)
    owner = ui.owner
    player = owner._sounds
    draft = sound_profile(player.profile)
    top = ui.audio_settings = new_page(ui.window)
    top.title(tr('音效设置'))
    top.transient(ui.window)
    top.geometry('824x674')
    top.minsize(748,620)
    shell = Shell(top,'音效设置',BLUE,'signal')
    master = tk.StringVar(top,value=f'{draft["volume"]}%')
    text(shell.navigation,'总音量',fg=BLUE,bold=True).pack(side='left',padx=(2,9))
    choice(shell.navigation,master,VOLUMES,width=5,accent=BLUE).pack(side='left')
    master_switch = owner.sound_enabled
    alert_switch = owner.boss_sound_enabled
    ui.chip(shell.navigation,'软件音效',master_switch,owner.toggle_master_sound,BLUE).pack(side='right')
    ui.chip(shell.navigation,'突袭警报音效',alert_switch,owner.toggle_boss_sound,GOLD).pack(side='right',padx=6)

    catalog = Panel(shell.body,'事件',BLUE,'controls')
    catalog.pack(side='left',fill='both',padx=(0,9))
    choices = tk.Listbox(catalog.content,height=1,width=22,exportselection=False,activestyle='none',
                         bg=INSET,fg=INK,selectbackground=BUTTON,selectforeground=INK,
                         font=face(14),relief='flat',bd=0,highlightthickness=1,highlightbackground=LINE)
    scrollbar = ttk.Scrollbar(catalog.content,orient='vertical',command=choices.yview,
                              style='Review.Vertical.TScrollbar')
    scrollbar.pack(side='right',fill='y',padx=(4,0))
    choices.configure(yscrollcommand=scrollbar.set)
    choices.pack(side='left',fill='both',expand=True)
    keys = tuple(CUES)
    for key in keys:
        choices.insert('end',tr(CUES[key].label))
        if CUES[key].priority:
            choices.itemconfigure('end',fg=RED if key=='breach' else GOLD)
    detail = Panel(shell.body,'当前音效',BLUE,'signal')
    detail.pack(side='left',fill='both',expand=True)
    detail.title = tk.StringVar(top)
    detail.description = tk.StringVar(top)
    text(detail.content,textvariable=detail.title,fg=INK,size=18,bold=True).pack(fill='x')
    description = text(detail.content,textvariable=detail.description,fg=MUTED,size=13,justify='left',wraplength=295)
    description.pack(fill='x',pady=(3,9))
    bind_wrap(description,detail.content,6)
    volume, tone, direction = tk.StringVar(top),tk.StringVar(top),tk.StringVar(top,value=tr('居中'))
    muted = tk.BooleanVar(top)
    is_custom = False
    selected = keys[0]
    feedback = tk.StringVar(top)

    def labeled(caption, variable, values, parent=None):
        parent = detail.content if parent is None else parent
        row = tk.Frame(parent,bg=parent.cget('bg'))
        row.pack(fill='x',pady=(0,6))
        text(row,caption,fg=INK,size=13).pack(side='left')
        choice(row,variable,values,width=8,accent=BLUE).pack(side='right')
        return row

    labeled('事件音量',volume,VOLUMES)
    labeled('音色',tone,[tr(value) for value in TONE_LABELS.values()])
    direction_mount = tk.Frame(detail.content,bg=detail.content.cget('bg'))
    direction_mount.pack(fill='x')
    directions = labeled('试听方向',direction,[tr(value) for value in DIRECTION_LABELS.values()],direction_mount)
    checkbutton(detail.content,text='静音此事件',variable=muted,fg=INK,bg=detail.content.cget('bg'),
                font=face(),padx=7,pady=4).pack(anchor='w')

    controls = tk.Frame(detail.content,bg=detail.content.cget('bg'))
    controls.pack(fill='x',pady=(10,2))
    origin = tk.StringVar(top)
    detail.caption.configure(textvariable=origin)

    def select(_=None):
        nonlocal selected,is_custom
        indices = choices.curselection()
        if not indices:
            return
        selected = keys[indices[0]]
        choices.see(indices[0])
        cue = CUES[selected]
        row = draft['events'].get(selected,{})
        detail.title.set(tr(cue.label))
        detail.description.set(tr(cue.description))
        volume.set(f'{row.get("volume",100)}%')
        tone.set(tr(TONE_LABELS[row.get('tone','standard')]))
        muted.set(row.get('mute',False))
        is_custom = row.get('custom',False)
        origin.set(tr('自定义 WAV' if is_custom else '内置音效'))
        if cue.priority:
            directions.pack(fill='x',pady=(0,6))
        else:
            directions.pack_forget()

    def record():
        draft['volume'] = int(master.get().rstrip('%'))
        value = next((key for key,label in TONE_LABELS.items() if tr(label)==tone.get()),'standard')
        draft['events'][selected] = dict(volume=int(volume.get().rstrip('%')),tone=value,
                                         mute=muted.get(),custom=is_custom)

    def save():
        prefs = owner._load_user_preferences()
        prefs['sound_profile'] = sound_profile(draft)
        if owner._save_user_preferences(prefs) is False:
            feedback.set(tr('设置未保存，请重试'))
            return
        player.configure(prefs['sound_profile'])
        feedback.set(tr('已应用'))

    def apply():
        record()
        save()

    def preview():
        record()
        side = next((key for key,label in DIRECTION_LABELS.items() if tr(label)==direction.get()),'center')
        if player.play(selected,side,preview=True,profile=draft):
            feedback.set(tr('正在试听'))
        else:
            feedback.set(tr('当前音量为零或警报正在播放'))

    def import_wav():
        nonlocal is_custom
        path = filedialog.askopenfilename(parent=top,title=tr('选择 WAV 音效'),filetypes=(('PCM WAV','*.wav'),))
        if not path:
            return
        try:
            player.set_custom(selected,path)
        except (OSError,ValueError):
            feedback.set(tr('请选择 1.5 秒以内的 16 位 PCM WAV'))
            return
        is_custom = True
        origin.set(tr('自定义 WAV'))
        record()
        save()

    def reset_event():
        draft['events'].pop(selected,None)
        draft['volume'] = int(master.get().rstrip('%'))
        select()
        save()

    def reset_all():
        draft.clear()
        draft.update(sound_profile())
        master.set('100%')
        select()
        save()

    action(controls,'试听',preview,accent=BLUE,symbol='signal',primary=True).pack(side='left')
    action(controls,'导入 WAV',import_wav,accent=BLUE).pack(side='left',padx=6)
    action(controls,'恢复此项',reset_event,accent=BLUE).pack(side='right')
    tk.Label(shell.footer_notice,textvariable=feedback,fg=MUTED,bg=shell.footer.cget('bg'),
             font=face(12),anchor='w').pack(side='left')
    action(shell.actions,'恢复全部音效',reset_all,accent=GOLD).pack(side='left')
    action(shell.actions,'应用',apply,accent=BLUE,primary=True).pack(side='right')
    action(shell.actions,'关闭',hide_on_close(top)).pack(side='right',padx=6)

    def change_selection(event):
        # Capture the outgoing selection so edits can be auditioned or applied later.
        record()
        select(event)

    choices.bind('<<ListboxSelect>>',change_selection)
    choices.selection_set(0)
    select()
    def refill():
        draft.clear()
        draft.update(sound_profile(player.profile))
        master.set(f'{draft["volume"]}%')
        select()
    when_opened(top,refill,repeat=True)
    return top
