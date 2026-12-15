"""Guides, file tools and the existing voluntary exit flow."""
import tkinter as tk
from tkinter import ttk
from .layout import BG, INSET, INK, MUTED, GOLD, BLUE, VIOLET, GREEN, RED, face, text, bind_wrap
from .detail_widgets import Flow, caption_parts
from .dialogs import button
from .modal_shell import Shell, Panel, ScrollArea, action
from .window_registry import new_page, when_opened


def guide(owner, title, entries, accent=GREEN):
    top = new_page(owner.root)
    top.title('Crownwatch · '+title)
    top.geometry(f'{min(860,top.winfo_screenwidth()-60)}x{min(780,top.winfo_screenheight()-70)}')
    top.minsize(min(640,top.winfo_screenwidth()-60), min(500,top.winfo_screenheight()-70))
    shell = Shell(top, title, accent, 'book')
    area = ScrollArea(shell.body, accent=accent)
    for heading, value, symbol in entries:
        heading = caption_parts(heading)[1]
        panel = Panel(area.body, heading, accent, symbol)
        panel.pack(fill='x', pady=(0, 12))
        copy = text(panel.content, value, fg=INK, size=14, anchor='w', justify='left')
        copy.pack(fill='x')
        bind_wrap(copy, panel.content, 4)
    action(shell.actions, '我知道了', top.destroy, accent=accent, primary=True, symbol='shield').pack(side='right')
    top.bind('<Escape>', lambda event: top.destroy())
    return top


def campaign_guide(owner, value):
    entries = []
    for part in value.split('\n\n'):
        title, _, body = part.partition('\n')
        entries.append((title, body, ('hound', 'hermit', 'coins', 'statue')[min(len(entries),3)]))
    return guide(owner, '战役模式指南', entries)


def challenge_guide(owner, rows):
    return guide(owner, '挑战岛辅助说明', tuple((title, body, symbol) for
        (title, _, _, body), symbol in zip(rows, ('wolf', 'clock', 'beast', 'boat', 'map'))), GOLD)


def patch_manager(owner):
    import os
    top = new_page(owner.root)
    top.transient(owner.root)
    top.title('Crownwatch · 游戏文件补丁')
    top.geometry(f'{min(820,top.winfo_screenwidth()-60)}x{min(680,top.winfo_screenheight()-70)}')
    top.minsize(min(640,top.winfo_screenwidth()-60), min(510,top.winfo_screenheight()-70))
    shell = Shell(top, '游戏文件补丁', VIOLET, 'forge')
    area = ScrollArea(shell.body, accent=VIOLET)
    state = Panel(area.body, '本地备份', VIOLET, 'shield')
    state.pack(fill='x', pady=(0, 12))
    has_backup = os.path.exists(owner.backup_path)
    badge=text(state.content, '本地备份已存在' if has_backup else '尚未创建本地备份',
         fg=GREEN if has_backup else GOLD, size=16, bold=True)
    badge.pack(anchor='w')
    config = Panel(area.body, '补丁设置', VIOLET, 'controls')
    config.pack(fill='x', pady=(0, 12))
    text(config.content, '永久内置移速倍率', fg=MUTED, size=13).pack(anchor='w', pady=(0, 7))
    speed = tk.DoubleVar(master=top, value=owner.applied_npc_speed)
    combo = ttk.Combobox(config.content, textvariable=speed, values=[1.,1.5,2.,2.5,3.],
                         width=10, state='readonly', font=face(14), style='Crownwatch.TCombobox')
    combo.pack(anchor='w')
    operations = Panel(area.body, '写入与恢复', VIOLET, 'forge')
    operations.pack(fill='x')
    action(operations.content, '常用推荐功能 + 选定移速', lambda: owner.apply_file_patches(top,speed.get()),
           accent=GREEN, symbol='forge', primary=True).pack(fill='x', pady=(0, 10))
    action(operations.content, '恢复本次文件补丁前的备份', lambda: owner.restore_original_file(top),
           accent=RED, symbol='clock').pack(fill='x')
    action(shell.actions, '关闭', top.destroy, accent=VIOLET).pack(side='right')
    def activate():
        available=os.path.exists(owner.backup_path)
        badge.configure(text='本地备份已存在' if available else '尚未创建本地备份',
                        fg=GREEN if available else GOLD)
        speed.set(owner.applied_npc_speed)
        top.grab_set()
    when_opened(top,activate)
    return top


def survey(owner):
    top = owner._exit_survey_window
    top.geometry('660x440')
    top.minsize(580, 400)
    owner._survey_shell = shell = Shell(top, '本次使用顺利吗？', GOLD, 'crown')
    owner._survey_body = shell.body
    panel = Panel(shell.body, '本次使用体验', GOLD, 'crown')
    panel.pack(fill='both', expand=True)
    text(panel.content, '本次使用顺利吗？', fg=INK, size=25, bold=True).pack(anchor='w', pady=(8, 20))
    choices = tk.Frame(panel.content, bg=panel.content.cget('bg'))
    choices.pack(fill='x', pady=10)
    action(choices, '顺利', owner.show_exit_rating, accent=GREEN, symbol='crown', primary=True).pack(side='left', fill='x', expand=True, padx=(0, 8))
    action(choices, '不顺利', owner.show_exit_problem, accent=RED, symbol='signal').pack(side='left', fill='x', expand=True, padx=(8, 0))
    top.grab_set()


def survey_clear(owner, title):
    for frame in (owner._survey_body, owner._survey_shell.actions, owner._survey_shell.footer_notice):
        for child in frame.winfo_children():
            child.destroy()
    owner._survey_shell.title.configure(text=title)
    owner._exit_survey_window.geometry('660x640')


def survey_rating(owner):
    owner._survey_clear('本次评分')
    owner._survey_rating = tk.IntVar(master=owner.root, value=0)
    owner._survey_error = tk.StringVar(master=owner.root, value='')
    shell = owner._survey_shell
    action(shell.actions, '跳过并退出', owner.finish_exit_survey, accent=GOLD).pack(side='left')
    action(shell.actions, '提交评价', owner.submit_exit_rating, accent=GREEN, primary=True, symbol='signal').pack(side='right')
    text(shell.footer_notice, '', textvariable=owner._survey_error, fg=RED, size=13, wraplength=560).pack(fill='x')
    panel = Panel(owner._survey_body, '选择星级', GOLD, 'crown')
    panel.pack(fill='x', pady=(0, 12))
    row = tk.Frame(panel.content, bg=panel.content.cget('bg'))
    row.pack(anchor='center', pady=7)
    owner._survey_stars = []
    for value in range(1, 6):
        star = button(row, text='☆', font=('Segoe UI Symbol', -34), fg=MUTED, bg=INSET,
                      command=lambda value=value: owner.set_exit_rating(value), padx=10, pady=8)
        star.pack(side='left', padx=4)
        owner._survey_stars.append(star)
    opinion = Panel(owner._survey_body, '意见（选填）', GOLD, 'book')
    opinion.pack(fill='both', expand=True)
    owner._survey_opinion = tk.Text(opinion.content, height=5, width=1, bg=INSET, fg=INK, insertbackground=GOLD,
                                    font=face(15), bd=0, highlightthickness=0, padx=10, pady=8, wrap='word')
    owner._survey_opinion.pack(fill='both', expand=True)


def survey_problem(owner):
    owner._survey_clear('是否去反馈？')
    owner._exit_survey_window.geometry('660x380')
    action(owner._survey_shell.actions, '否，直接退出', owner.finish_exit_survey, accent=GOLD).pack(side='left')
    action(owner._survey_shell.actions, '是，去反馈', owner.open_survey_feedback,
           accent=GREEN, primary=True, symbol='signal').pack(side='right')
    panel = Panel(owner._survey_body, '问题反馈', RED, 'signal')
    panel.pack(fill='both', expand=True)
    text(panel.content, '是否去反馈？', fg=INK, size=24, bold=True).pack(anchor='w', pady=12)


def rights(owner, status, templates, steps):
    top = new_page(owner.root)
    top.title('Crownwatch · 维权工具箱')
    top.geometry(f'{min(1020,top.winfo_screenwidth()-60)}x{min(820,top.winfo_screenheight()-70)}')
    top.minsize(min(740,top.winfo_screenwidth()-60), min(540,top.winfo_screenheight()-70))
    shell = Shell(top, '维权工具箱', GOLD, 'shield')
    area = ScrollArea(shell.body)
    status_color = GREEN if owner.integrity_ok is True else GOLD if owner.integrity_ok == 'local' else RED
    signature = Panel(area.body, '发行完整性', status_color, 'shield')
    signature.pack(fill='x', pady=(0, 12))
    copy = text(signature.content, status, fg=status_color, size=14, anchor='w', justify='left')
    copy.pack(fill='x')
    bind_wrap(copy, signature.content, 0)
    channels = Panel(area.body, '作者发布渠道', BLUE, 'link')
    channels.pack(fill='x', pady=(0, 12))
    row = Flow(channels.content, gap=8)
    row.pack(fill='x')
    row.add(action(row, 'B站视频发布页', owner.open_bilibili_space, accent=BLUE, symbol='book'))
    row.add(action(row, 'GitHub 项目仓库', owner.open_github_repo, accent=BLUE, symbol='link'))
    panel = Panel(area.body, '退款与举报模板', GOLD, 'book')
    panel.pack(fill='x', pady=(0, 12))
    toast = text(shell.footer_notice, '', fg=GREEN, size=12, anchor='w', justify='left', wraplength=900)
    toast.pack(fill='x')
    def copy_text(content, name):
        try:
            owner.root.clipboard_clear()
            owner.root.clipboard_append(content)
            owner.root.update()
            toast.configure(text=f'已复制【{name}】')
            top.after(3500, lambda: toast.configure(text='') if top.winfo_exists() else None)
        except Exception as error:
            toast.configure(text=f'复制失败: {error}', fg=RED)
    for title, value in templates:
        box = Panel(panel.content, title, GOLD, 'book')
        box.pack(fill='x', pady=(0, 10))
        copy = text(box.content, value, fg=INK, size=13, anchor='w', justify='left')
        copy.pack(fill='x')
        bind_wrap(copy, box.content, 4)
        action(box.content, '复制模板', lambda value=value,title=title: copy_text(value,title),
               accent=GOLD, symbol='book').pack(anchor='e', pady=(8, 0))
    panel = Panel(area.body, '举证与退款步骤', GOLD, 'flag')
    panel.pack(fill='x')
    copy = text(panel.content, steps, fg=INK, size=14, anchor='w', justify='left')
    copy.pack(fill='x')
    bind_wrap(copy, panel.content, 0)
    action(shell.actions, '关闭工具箱', top.destroy, accent=GOLD).pack(side='right')
    text(shell.actions, 'Alt + F10', fg=MUTED, size=13).pack(side='left')
    top.bind('<Escape>', lambda event: top.destroy())
    return top


def mismatch(owner, detected, value):
    top = tk.Toplevel(owner.root)
    top.title('Crownwatch · 游戏版本')
    top.geometry(f'{min(850,top.winfo_screenwidth()-60)}x{min(720,top.winfo_screenheight()-70)}')
    top.minsize(min(640,top.winfo_screenwidth()-60), min(510,top.winfo_screenheight()-70))
    shell = Shell(top, '游戏版本', GOLD, 'signal')
    area = ScrollArea(shell.body)
    versions = Panel(area.body, '版本信息', GOLD, 'info')
    versions.pack(fill='x', pady=(0, 12))
    text(versions.content, f'当前游戏：{detected}', fg=GOLD, size=18, bold=True).pack(anchor='w', pady=(0, 6))
    from game_fingerprint import SUPPORTED_GAME_LABEL
    text(versions.content, f'适配游戏 {SUPPORTED_GAME_LABEL}', fg=GREEN, size=16).pack(anchor='w')
    details = Panel(area.body, '兼容性', GOLD, 'shield')
    details.pack(fill='x')
    label = text(details.content, value, fg=INK, size=14, anchor='w', justify='left')
    label.pack(fill='x')
    bind_wrap(label, details.content, 0)
    action(shell.actions, '继续使用', top.destroy, accent=GOLD, primary=True).pack(side='right')
    return top


def update(owner, remote, changelog, download, copy_links, bilibili, github):
    import webbrowser
    from cloud_updates import safe_download_url
    from .reading_pages import document
    top = tk.Toplevel(owner.root)
    shell, log = document(top, '发现新版本', changelog, accent=BLUE, symbol='cycle', width=1040, height=780)
    shell.badge(remote)
    text(shell.navigation, owner._desktop_version+'  →  '+str(remote), fg=BLUE, size=19, bold=True).pack(anchor='w', pady=5)
    row = Flow(shell.actions, gap=7)
    row.pack(side='left', fill='x', expand=True)
    row.add(action(row, '前往下载新版', lambda: [webbrowser.open(download) if safe_download_url(download)
        else owner.log('更新下载地址无效'), top.destroy()], accent=BLUE, symbol='cycle', primary=True))
    row.add(action(row, 'B站发布页', lambda: [webbrowser.open(bilibili), top.destroy()], accent=BLUE, symbol='book'))
    row.add(action(row, 'Gitee 镜像站', lambda: [webbrowser.open('https://gitee.com/kingdom_two_crowns/trainer'), top.destroy()], accent=BLUE, symbol='link'))
    copied = action(row, '复制全部下载链接', copy_links, accent=BLUE, symbol='book')
    row.add(copied)
    menu = tk.Menu(log, tearoff=False, bg=INSET, fg=INK, activeforeground=BLUE)
    menu.add_command(label='复制所选内容', command=lambda: log.event_generate('<<Copy>>'))
    menu.add_separator()
    menu.add_command(label='复制全部下载链接', command=copy_links)
    log.bind('<Button-3>', lambda event: menu.tk_popup(event.x_root, event.y_root))
    return top, copied
