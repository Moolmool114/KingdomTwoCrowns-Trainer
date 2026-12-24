"""One-time reading page between first consent and starting the application."""
import math
from pathlib import Path
import sys
import time
import cwmodel as tk
from cwmodel import ttk

from crownwatch_ui.appearance import Appearance, LIGHT, tint
from crownwatch_ui.dialogs import theme
from crownwatch_ui.layout import GOLD, INK, MUTED, RED, face, text
from crownwatch_ui.modal_shell import Shell, action
from ui_language import current_language


KEY = 'initial_play_advisory_4'
PENDING = 'pending'
READ = 'read'
SECONDS = 15

CHINESE = (
    ('greeting', '您好，玩家：'),
    ('body', '由于软件中的一个功能可能对应几百个游戏规则，一个功能既可能受到软件其他功能的影响，软件功能和游戏规则之间又会相互交叉影响，因此整体测试量呈指数级增长。'),
    ('body', '测试工作极其庞大复杂，作者只是个人开发者，目前软件的体量已初见规模，个人能力、精力有限，'),
    ('strong', '软件5.0.0版本上线初期可能会存在因测试遗漏、忽视而产生的bug；'),
    ('body', '而bug的恶性程度又无法预料，可能对您的存档造成一定影响，'),
    ('risk', '所以此处作者强烈建议您新开存档去使用心仪的功能，至少玩到换岛，在觉得不存在明显问题的情况下，再应用到老存档上。'),
    ('strong', '也因此，作者在这里呼吁大家积极上报使用过程中遇到的问题，'),
    ('body', '作者会尽快修复。感谢大家的支持(｡･ω･｡)つ🌷。'),
)
ENGLISH = (
    ('greeting', 'Hello, player,'),
    ('body', 'A single feature can interact with hundreds of game rules. Features can also affect each other, and each of those combinations can interact with the game in different ways. That makes the number of cases to test grow very quickly.'),
    ('body', 'This is a large and complex testing effort for one developer. Crownwatch has grown substantially, and my time and resources are limited. '),
    ('strong', 'Early releases of version 5.0.0 may still contain bugs that testing missed. '),
    ('body', 'Some of those bugs could affect your save.'),
    ('risk', 'I strongly recommend trying the features you want in a new save. Play at least until you sail to another island. If everything looks right, try them in an existing save.'),
    ('strong', 'Please report any problems you run into. '),
    ('body', 'I will work to fix them as soon as possible. Thank you for your support (｡･ω･｡)つ🌷.'),
)


def show(owner, load, save):
    root = owner.root
    english = current_language() == 'en'
    preferences = load()
    seconds = SECONDS if english else 26
    caption = 'Before you play' if english else '开始游玩前'
    ok_caption = 'Okay' if english else '好的'
    top = tk.Toplevel(root)
    top.withdraw()
    top.title('Crownwatch · ' + caption)
    shell = Shell(top, caption, GOLD, 'shield', compact=True)
    try:
        top.iconbitmap(str(Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets/crownwatch.ico'))
    except tk.TclError:
        pass

    surface = shell.body.cget('bg')
    reader = tk.Text(shell.body, height=1, width=1, bg=surface, fg=INK,
                     borderwidth=0, highlightthickness=0, wrap='char' if not english else 'word',
                     font=face(16), padx=15, pady=15, spacing2=5)
    bar = ttk.Scrollbar(shell.body, orient='vertical', command=reader.yview)
    bar.pack(side='right', fill='y')
    reader.configure(yscrollcommand=bar.set)
    reader.pack(side='left', fill='both', expand=True)
    palette = LIGHT if preferences.get('ui_sdr_theme') == LIGHT else 'dark'
    reader.tag_configure('greeting', foreground=tint(palette, GOLD, 'ink'), font=face(19, True))
    reader.tag_configure('strong', font=face(16, True))
    reader.tag_configure('risk', foreground=tint(palette, RED, 'ink'), font=face(16, True))
    for index, (role, words) in enumerate(ENGLISH if english else CHINESE):
        reader.insert('end', words, role)
        if index in (0, 1, 4, 5):
            reader.insert('end', '\n\n')
    reader.configure(state='disabled')

    message = tk.StringVar(top)
    text(shell.actions, '', textvariable=message, fg=MUTED, size=13, justify='left').pack(side='left')
    accepted = False
    deadline = None
    job = None

    def finish():
        nonlocal accepted
        if deadline is None or time.monotonic() < deadline:
            return
        try:
            prefs = load()
            prefs[KEY] = READ
            prefs.pop('v5_welcome_pending',None)
            save(prefs)
            if load().get(KEY) != READ:
                raise OSError('advisory_state_not_saved')
        except (OSError, ValueError, TypeError):
            message.set('Confirmation could not be saved. Try again.' if english else '确认未保存，请再试一次。')
            return
        accepted = True
        top.destroy()

    def count_label(seconds):
        return f'{ok_caption} ({seconds}s)' if english else f'{ok_caption}（{seconds} 秒）'

    button = action(shell.actions, count_label(seconds), finish, primary=True)
    button.configure(state='disabled', width=16)
    button.pack(side='right')

    def tick():
        nonlocal job
        job = None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            button.configure(text=ok_caption, state='normal')
            button.focus_set()
            return
        seconds = math.ceil(remaining)
        button.configure(text=count_label(seconds))
        job = top.after(max(20, math.ceil((remaining - seconds + 1) * 1000)), tick)

    def mapped(event):
        nonlocal deadline
        if event.widget is top and deadline is None:
            deadline = time.monotonic() + seconds
            tick()

    def cleanup(event):
        nonlocal job
        if event.widget is top and job is not None:
            top.after_cancel(job)
            job = None

    from v5_welcome import options
    top._welcome_seconds = seconds
    top._welcome_preferences = options(preferences)
    top._welcome_finish = finish
    top._welcome_error = message
    top.bind('<Map>', mapped, add='+')
    top.bind('<Destroy>', cleanup, add='+')
    top.protocol('WM_DELETE_WINDOW', top.destroy)
    sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
    width, height = min(725, sw - 40), min(520, sh - 80)
    top.minsize(min(510, width), min(345, height))
    top.geometry(f'{width}x{height}+{(sw-width)//2}+{max(8, (sh-height)//2-16)}')
    theme(top)
    if palette == LIGHT:
        appearance = Appearance(top, owner, preferences)
        appearance.apply_saved()
    top.deiconify()
    top.update_idletasks()
    top.grab_set()
    root.wait_window(top)
    return accepted
