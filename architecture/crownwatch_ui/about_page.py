"""Tabbed settings and support workspace, connected to existing application actions."""
import logging
import webbrowser
import cwmodel as tk
from cwmodel import messagebox
from ui_language import tr
from .layout import BG, INSET, INK, MUTED, GOLD, BLUE, TEAL, VIOLET, GREEN, RED, face, text, bind_wrap
from .detail_widgets import Flow
from .modal_shell import Shell, Panel, Tabs, ScrollArea, action, setting
from .window_registry import hide_on_close, new_page, schedule_child


def open_manual(parent):
    from .compatibility_guide import open_manual_reader
    return open_manual_reader(parent)


CONTRIBUTOR_PROJECT = "https://github.com/ofeng486/KingdomTwoCrowns-Trainer/tree/adapt/new-game-version"


def open_about(owner):
    display = getattr(owner.root, '_web_display', None)
    top = new_page(owner.root)
    top.title('Crownwatch · 关于与更新')
    top.geometry(f'{min(1040,top.winfo_screenwidth()-60)}x{min(820,top.winfo_screenheight()-70)}')
    top.minsize(min(760,top.winfo_screenwidth()-60), min(540,top.winfo_screenheight()-70))
    top.attributes('-alpha', owner.window_opacity.get()/100)
    shell = Shell(top, '关于与更新', GOLD, 'info')
    version = owner._desktop_version
    shell.badge(version)
    action(shell.actions, '关闭', hide_on_close(top), accent=GOLD).pack(side='right')
    text(shell.footer_notice, '© 2024–2026 如言陌雨 · Crownwatch', fg=MUTED, size=12).pack(anchor='w')
    frames = {}
    selected = [None]
    def show(key):
        if selected[0] is not None:
            frames[selected[0]].host.pack_forget()
        tabs.select(key)
        if key not in frames:
            frames[key] = area = ScrollArea(shell.body, accent=GOLD)
            builders[key](area.body)
        else:
            frames[key].host.pack(fill='both', expand=True)
        selected[0] = key
    tabs = Tabs(shell.navigation, (
        ('version', '版本与更新', 'cycle'), ('interface', '界面设置', 'controls'),
        ('support', '诊断与反馈', 'radar'), ('author', '作者与许可', 'crown')), show, GOLD)
    tabs.pack(fill='x')

    def copyline(parent, caption, value, color=INK):
        line = tk.Frame(parent, bg=parent.cget('bg'))
        line.pack(fill='x', pady=5)
        text(line, caption, fg=MUTED, size=13, width=16, anchor='w').pack(side='left', anchor='n')
        label = text(line, value, fg=color, size=14, bold=True, anchor='w', justify='left')
        label.pack(side='left', fill='x', expand=True)
        bind_wrap(label, line, 180)

    def buttons(parent, values, tone=GOLD):
        row = Flow(parent, gap=7)
        row.pack(fill='x', pady=(10, 3))
        for title, callback, symbol in values:
            row.add(action(row, title, callback, accent=tone, symbol=symbol))
        return row

    def version_page(parent):
        panel = Panel(parent, '当前版本', GOLD, 'castle')
        panel.pack(fill='x', pady=(0, 12))
        text(panel.content, 'Crownwatch', fg=GOLD, size=28, bold=True).pack(anchor='w')
        text(panel.content, version, fg=INK, size=23, bold=True).pack(anchor='w', pady=(2, 12))
        from game_fingerprint import STEAM_25_BATTLE_NOTE, SUPPORTED_GAME_LABEL, open_steam_rollback
        copyline(panel.content, '适配游戏', f'{SUPPORTED_GAME_LABEL} · 64 位 Unity IL2CPP', BLUE)
        text(panel.content, tr(STEAM_25_BATTLE_NOTE), fg=MUTED, wraplength=560, justify='left').pack(anchor='w', pady=(0, 8))
        detected = owner.detect_game_version()
        copyline(panel.content, '当前游戏', str(detected) if detected else '游戏版本未采集', GREEN if detected else MUTED)
        buttons(panel.content, (('Steam 退版本图解', lambda: open_steam_rollback(owner.root), 'cycle'),), BLUE)
        egg = getattr(getattr(owner, '_crownwatch_ui', None), 'easter_egg', None)
        if egg is not None:
            egg.bind_version(panel)
        from .developer_debug_dialog import add_panel
        add_panel(parent,owner)
        updates = Panel(parent, '软件更新', BLUE, 'cycle')
        updates.pack(fill='x', pady=(0, 12))
        status = text(updates.content, f'当前版本 {version} · 尚未检查更新', fg=MUTED, size=14)
        status.pack(fill='x')
        check = action(updates.content, '检查更新', lambda: owner.check_for_updates_ui(status, check),
                       accent=BLUE, symbol='cycle', primary=True)
        check.pack(anchor='e', pady=(12, 0))

    def interface_page(parent):
        ui = owner._crownwatch_ui
        from .appearance import DARK, LIGHT
        if display is not None:
            surface = Panel(parent, '外观与显示', BLUE, 'sun')
            surface._web_display = display
            surface.pack(fill='x', pady=(0, 12))
        else:
            appearance = Panel(parent, '普通界面', BLUE, 'sun')
            appearance.pack(fill='x', pady=(0, 12))
            choices=Flow(appearance.content,gap=7)
            choices.pack(fill='x')
            for caption,value in (('深色',DARK),('浅色',LIGHT)):
                choices.add(ui.radio(choices,caption,ui.appearance.ordinary,value,
                                     ui.appearance.set_ordinary,BLUE))
        panel = Panel(parent, '界面与动效', BLUE, 'controls')
        panel.pack(fill='x', pady=(0, 12))
        setting(panel.content, '界面动效', ui.motion_enabled, ui.save_motion, BLUE, 'spark',
                '控制图标、开关、滚动和折叠的动效。')
        setting(panel.content, '区块波纹', ui.wave_enabled, ui.save_wave, BLUE, 'radar',
                '功能确认后，波纹从点击位置扫过当前区块。')
        setting(panel.content, '失焦时停止动效', ui.background_motion_quiet, ui.save_background_motion, BLUE, 'moon')
        custom = Panel(parent, '自定义布局', BLUE, 'panels')
        custom.pack(fill='x', pady=(0, 12))
        buttons(custom.content, (('编辑布局', ui.edit_workspace, 'panels'),), BLUE)
        if display is None:
            opacity = Panel(parent, '软件透明度', BLUE, 'drop')
            opacity.pack(fill='x', pady=(0, 12))
            scale = tk.Scale(opacity.content, from_=35, to=100, orient='horizontal', variable=owner.window_opacity,
                resolution=1, showvalue=True, bg=opacity.content.cget('bg'), fg=BLUE, troughcolor=INSET,
                highlightthickness=0, sliderlength=24, activebackground=BLUE, font=face(14), takefocus=True)
            scale.pack(fill='x')
            scale.bind('<MouseWheel>', lambda event: 'break')
        preferences = Panel(parent, '本机设置', VIOLET, 'controls')
        preferences.pack(fill='x', pady=(0, 12))
        def reset():
            if not messagebox.askyesno('重置首次打开状态','下次启动将使用空白配置，原资料会保留。所有共用本数据目录的版本都会切换，游戏存档不受影响。继续吗？',parent=top):return
            from installation_profile import reset_for_next_launch
            try:
                reset_for_next_launch()
            except (OSError, ValueError, RuntimeError):
                import logging
                logging.getLogger('KingdomTrainer').exception('[PROFILE_RESET_FAILED]')
                messagebox.showerror('重置失败', '设置未能保存，请重试。', parent=top)
                return
            messagebox.showinfo('重置成功', '下次启动将使用全新设置。', parent=top)
        buttons(preferences.content, (('重置首次打开状态', reset, 'cycle'),), VIOLET)
        game = Panel(parent, '游戏文件', VIOLET, 'forge')
        game.pack(fill='x')
        buttons(game.content, (('游戏文件补丁…', owner.open_patch_manager, 'forge'),), VIOLET)

    def support_page(parent):
        from game_fingerprint import add_fingerprint_card
        from feedback import add_feedback_card
        add_fingerprint_card(parent, owner)
        import sys
        app = sys.modules[owner.__class__.__module__]
        from automatic_diagnostics import KEY,REPORTING_PAUSED,configured_endpoint,consent_value,opted_in,sync_owner
        endpoint=configured_endpoint()
        diagnostics=Panel(parent,'用户体验改善计划',BLUE,'radar')
        diagnostics.pack(fill='x',pady=(0,12))
        preference=tk.BooleanVar(top,value=opted_in(owner._load_user_preferences(),endpoint))
        stage_text='帮助定位闪退与兼容性问题。开启后会在后台发送简明诊断。'
        if REPORTING_PAUSED:
            stage_text='自动诊断已暂停。'
        elif endpoint:
            from urllib.parse import urlsplit
            text(diagnostics.content,tr('诊断接收方')+' · '+urlsplit(endpoint).hostname,fg=MUTED,size=12).pack(fill='x',pady=(0,7))
        else:
            stage_text='自动诊断接收服务尚未配置。'
        def set_reporting():
            prefs=owner._load_user_preferences()
            if not endpoint or prefs.get('agreement_accepted') is not True:
                preference.set(False)
                return
            prefs[KEY]=consent_value(endpoint,preference.get(),prefs.get(KEY))
            if owner._save_user_preferences(prefs) is False:
                preference.set(opted_in(owner._load_user_preferences(),endpoint))
                return
            sync_owner(owner,app.APP_DISPLAY_VERSION,app.BUILD_ID,logging.getLogger('KingdomTrainer'))
        _,control=setting(diagnostics.content,'自动发送简明诊断',preference,set_reporting,BLUE,'shield',stage_text)
        if not endpoint:control.configure(state='disabled')
        export_row = tk.Frame(diagnostics.content, bg=diagnostics.content.cget('bg'))
        export_row.pack(fill='x', pady=(0, 4))
        export_result = text(export_row, '', fg=MUTED, size=12)

        def export_pending():
            from automatic_diagnostics import pending_snapshot
            from cwmodel import filedialog
            from pathlib import Path
            import json
            reporter = getattr(owner.root, '_automatic_diagnostics', None)
            pending = pending_snapshot(reporter.directory) if reporter is not None and preference.get() else []
            if not pending:
                export_result.configure(text='目前没有待发送的诊断摘要。')
                return
            target = filedialog.asksaveasfilename(parent=top, title=tr('导出待发送摘要'),
                initialfile='Crownwatch-Diagnostics.json', defaultextension='.json',
                filetypes=(('JSON','*.json'),))
            if not target or getattr(owner.root, '_automatic_diagnostics', None) is not reporter:
                return
            try:
                Path(target).write_text(json.dumps({'schema':1,'reports':pending},ensure_ascii=True,indent=2),
                                        encoding='utf-8')
            except OSError:
                export_result.configure(text='暂时无法保存诊断摘要。')
            else:
                export_result.configure(text='已保存待发送摘要。')

        export = action(export_row,'导出待发送摘要',export_pending,accent=BLUE,symbol='book')
        export.pack(side='left')
        export_result.pack(side='left', padx=9)
        def refresh_export(*_):
            export.configure(state='normal' if preference.get() else 'disabled')
            if not preference.get():
                export_result.configure(text='')
        from .detail_widgets import watch
        watch(preference, export, refresh_export)
        refresh_export()
        def refresh_permission():
            prefs=owner._load_user_preferences()
            preference.set(opted_in(prefs,endpoint))
            if endpoint:control.configure(state='normal' if prefs.get('agreement_accepted') is True else 'disabled')
        top.bind('<Map>',lambda event:refresh_permission() if event.widget is top else None,add='+')
        add_feedback_card(parent, owner, app.APP_DISPLAY_VERSION, app.SESSION_ID, app.SESSION_LOG_FILE, app._LOG_FILE, app.BUILD_ID)
        panel = Panel(parent, '运行诊断与故障排查日志', VIOLET, 'radar')
        panel.pack(fill='x', pady=(0, 12))
        buttons(panel.content, (
            ('故障排查', owner.open_diagnostics_window, 'radar'),
            ('查看完整诊断日志', owner.show_debug_log_window, 'book'),
            ('打开日志目录', owner.open_log_directory, 'book'),
            ('一键复制排查报告', owner.copy_diagnostic_report_to_clipboard, 'shield')), VIOLET)

    def author_page(parent):
        author = Panel(parent, '软件作者', GOLD, 'crown')
        author.pack(fill='x', pady=(0, 12))
        text(author.content, '如言陌雨', fg=INK, size=25, bold=True).pack(anchor='w')
        text(author.content, 'B站 UID：310615592', fg=MUTED, size=13).pack(anchor='w', pady=(4, 12))
        text(author.content, '免费发布 · 源码公开', fg=GOLD, size=15, bold=True).pack(anchor='w')
        buttons(author.content, (('B站视频 / 教程', owner.open_bilibili_space, 'book'),
                                ('GitHub 页面', owner.open_github_repo, 'link')))
        community = Panel(parent, '社区适配贡献', GOLD, 'crown')
        community.pack(fill='x', pady=(0, 12))
        text(community.content, 'Jackof86（GitHub @ofeng486）', fg=INK, size=16, bold=True).pack(anchor='w')
        thanks = text(community.content, '感谢你在项目暂停更新期间，为玩家维护 Steam 2.5.3、2.5.4 和 2.5.5 社区适配版。', fg=MUTED, size=13, justify='left')
        thanks.pack(anchor='w', fill='x', pady=(4, 0))
        bind_wrap(thanks, community.content, 180)
        if display is not None:
            merged = text(community.content,
                '新版吸收了社区分支的地图自动取景、切换倍率后重新跟随君主、跟随系统外观、自动界面缩放、待适配提示和悬停说明避让，并按现有界面重新实现。',
                fg=INK, size=13, justify='left')
            merged.pack(anchor='w', fill='x', pady=(6,0))
            bind_wrap(merged, community.content, 180)
        buttons(community.content, (('贡献者的 GitHub 项目', lambda: webbrowser.open(CONTRIBUTOR_PROJECT), 'link'),), BLUE)
        rights = Panel(parent, '许可与维权', GOLD, 'shield')
        rights.pack(fill='x')
        buttons(rights.content, (('用户协议与免责声明', owner.show_anti_scalper_notice, 'book'),
                                ('维权退款帮助与申诉模板', owner.open_rights_protection_toolbox, 'shield')))

    builders = dict(version=version_page, interface=interface_page, support=support_page, author=author_page)
    for key, builder in builders.items():
        frames[key] = area = ScrollArea(shell.body, accent=GOLD)
        builder(area.body)
        area.host.pack_forget()
    show('version')
    for key,callback in (('patch',owner.open_patch_manager),('agreement',owner.show_anti_scalper_notice),
                         ('rights',owner.open_rights_protection_toolbox),('feedback',getattr(owner,'open_feedback',None)),
                         ('feedback_history',getattr(owner,'open_feedback_history',None)),
                         ('logs',owner.show_debug_log_window)):
        if callable(callback):schedule_child(top,key,callback)
    top._about_select = show
    return top
