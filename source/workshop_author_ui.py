"""Crownwatch controls for native workshop actions and author diagnostics."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
import os
import tkinter as tk
from tkinter import messagebox, ttk

from crownwatch_ui.detail_widgets import Flow
from crownwatch_ui.dialogs import assets, theme
from crownwatch_ui.layout import (GOLD, INK, INSET, LINE, MUTED, RED, action, bind_wrap,
                                  face, rgb_mix, text)
from crownwatch_ui.modal_shell import Panel, Shell, action as dialog_action, choice
from crownwatch_ui.window_registry import hide_on_close
from standalone_runtime import memory_allowed, post_ui
from ui_language import tr
from workshop_play import ACTIONS, CHOICES, OPTIONS
from workshop_runtime import WorkshopUnavailable, bind_scene_task


CAPTIONS = {
    'timecam': ('书签与运镜标记', '书签和标记保留到这次离岛。镜头跟随同时只用一个目标。'),
    'visuals': ('游戏画面与双人', '调整人物显示、地图移动和旧坐骑保留。'),
    'arena': ('单个测试单位与接管', '接管后可以随时交回君主。'),
    'teleport': ('隐士小屋', '前往当前岛最近的隐士小屋。'),
    'unlocks': ('批量解锁与外观', '解锁保留已有进度。随机换装会一起重置外观和纹章。'),
    'director': ('昼夜速度、魔物门与投币', '昼夜速度独立于全局流速。开门与投币请先备份测试档。'),
    'olympus': ('启动神祇任务', '在对应神祇岛操作，已经开始的任务会保留当前进度。'),
}

# Keep parameters beside the commands they control and opposite actions together.
PLAY_ROWS = {
    'timecam': (
        ('bookmark', (('CAM_BOOKMARK_SAVE', 'book'), ('CAM_BOOKMARK_LOAD', 'waypoint'))),
        (None, (('CAM_PIN_SET', 'flag'), ('CAM_PIN_PAN', 'forward'), ('CAM_PIN_RELEASE', 'lock'),
                ('CAM_STOP', 'pause'))),
        (None, (('CAM_NO_LEAD', 'crown'), ('CAM_FOLLOW_SPAWN', 'radar'))),
    ),
    'visuals': (
        (None, (('RULER_HIDE', 'crown'), ('RULER_SHOW', 'crown'), ('MOVEMENT_STOP', 'pause'),
                ('MOVEMENT_RESUME', 'forward'))),
        (None, (('LOCAL_COOP_PROMPT', 'villagers'), ('STEED_KEEP', 'horse'), ('STEED_REPLACE', 'mount'))),
    ),
    'arena': (
        ('spawn_at', (('SPAWN_POSITION', 'waypoint'),)),
        ('unit', (('SPAWN_UNIT', 'villagers'), ('CONTROL_SPAWN', 'radar'), ('CONTROL_RULER', 'crown'))),
    ),
    'teleport': ((None, (('TELEPORT_HERMIT_CABIN', 'hermit'),)),),
    'unlocks': ((None, (('RULER_UNLOCK_GROUP', 'masks'), ('NORSE_UNLOCK_GROUP', 'hammer'),
                        ('RULER_RANDOMIZE_GROUP', 'shield'))),),
    'director': (
        ('clock', (('DIRECTOR_RATE', 'clock'), ('DIRECTOR_FASTER', 'forward'))),
        (None, (('PORTALS_OPEN', 'gate'), ('PAY_SELECTED', 'coins'))),
    ),
    'olympus': ((None, (('START_ATHENA', 'shield'), ('START_ARTEMIS', 'archer'),
                        ('START_HEPHAESTUS', 'forge'), ('START_HERMES', 'waypoint'))),),
}
PLAY_GLYPHS = dict(timecam='waypoint', visuals='panels', arena='villagers', teleport='hermit', unlocks='lock',
                   director='clock', olympus='altar')
PLAY_CHOICES = {'bookmark': ('书签槽', 4), 'clock': ('昼夜倍率', 4),
                'spawn_at': ('出现位置', 12), 'unit': ('测试单位', 9)}


class WorkshopAuthorUI:
    def build_native_play_section(self, section, parent, accent=GOLD):
        if section not in CAPTIONS:
            return
        if not hasattr(self, '_play_choices'):
            self._play_choices = {}
            self._play_pending = None
        title, help_text = CAPTIONS[section]
        group = tk.Frame(parent, bg=parent.cget('bg'))
        group._crownwatch_accent = accent
        group.pack(fill='x', padx=12, pady=(2, 10))
        tk.Frame(group, bg=rgb_mix(LINE, accent, .28), height=1).pack(fill='x', pady=(0, 2))
        assets(group)
        host = group
        if section == 'arena':
            host = tk.Frame(group, bg=group.cget('bg'))

            def toggle_legacy():
                opened = bool(host.winfo_manager())
                if opened:
                    host.pack_forget()
                else:
                    host.pack(fill='x', pady=(4, 0))
                toggle.configure(text='展开原版生成与接管' if opened else '收起原版生成与接管')

            toggle = action(group, '展开原版生成与接管', toggle_legacy, glyph='down', pad=7, height=3)
            toggle.pack(anchor='w', pady=(4, 0))
        else:
            text(group, title, fg=accent, size=13, bold=True, glyph=PLAY_GLYPHS[section]).pack(
                fill='x', pady=(5, 4))
        note = text(host, help_text, fg=MUTED, size=12, anchor='w', justify='left')
        note.pack(fill='x', pady=(0, 7))
        bind_wrap(note, host, 0)
        for option, controls in PLAY_ROWS[section]:
            row = Flow(host, refresh_on_text_change=True)
            row.pack(fill='x', pady=(0, 4))
            if option:
                row.add(self.build_play_choice(row, option, accent))
            for code, glyph in controls:
                row.add(action(row, ACTIONS[code].title, lambda key=code: self.native_play_action(key),
                               accent=accent, glyph=glyph))

    def build_play_choice(self, parent, key, accent):
        row = tk.Frame(parent, bg=parent.cget('bg'))
        label, width = PLAY_CHOICES[key]
        text(row, label, fg=MUTED, size=12).pack(side='left', padx=(0, 6))
        captions = tuple(caption for caption, _ in CHOICES[key])
        selected = tk.StringVar(self.root, captions[0])
        state = self._play_choices[key] = tk.IntVar(self.root, 0)
        control = choice(row, selected, captions, lambda: state.set(captions.index(selected.get())),
                         accent=accent, width=width)
        control.pack(side='left')
        return row

    def native_play_action(self, code):
        action = ACTIONS[code]
        if not self._workshop_ack.get('workshop_ack') or not memory_allowed(self):
            return False
        if action.risk and not self._workshop_ack.get('workshop_risk_ack'):
            if action.section not in ('unlocks', 'director', 'decay', 'arena'):
                self.switch_devtool_category('director')
            self.workshop_status_var.set('请先确认「昼夜与环境导演」里的战役与存档提醒，再执行操作。')
            return False
        if self.author_write_busy() or self._play_pending or self._workshop_pending or any(
                getattr(self, key, False) for key in ('_memory_busy', '_memory_sampling_paused', '_remote_pending',
                                                     '_resource_pending', '_capacity_preparing', '_treasury_preparing')):
            self.workshop_status_var.set('上一项操作仍在结算，请稍等。')
            return False
        choice = self._play_choices.get(OPTIONS.get(code))
        option = choice.get() if choice is not None else 0
        self._play_pending = code
        self._workshop_pending.add(code)
        self.workshop_status_var.set(f'{action.title} · 等待游戏确认…')
        self.workshop_status_label.configure(fg=GOLD)
        pid = self.hooker.pid

        def finish(result):
            self._play_pending = None
            if isinstance(result, WorkshopUnavailable):
                result = False, str(result)
            self.finish_workshop_action(pid, action.title, code, False, result)

        operation = bind_scene_task(self.hooker, lambda: self.hooker.execute_workshop_play(code, option))
        self._workshop_jobs.append((self._workshop_executor.submit(operation), finish))
        return True

    def build_author_selfcheck(self, parent, directory):
        self._selfcheck_host = parent
        self._selfcheck_directory = Path(directory)
        self.sync_author_selfcheck()

    def sync_author_selfcheck(self):
        parent = getattr(self, '_selfcheck_host', None)
        if parent is None:
            return
        launcher = getattr(self, '_selfcheck_launcher', None)
        if not self.author_mode():
            if launcher is not None:
                launcher.pack_forget()
            page = getattr(self, '_selfcheck_dialog', None)
            if page and page.top.winfo_exists():
                self.cancel_author_selfcheck()
                page.top.withdraw()
            return
        if launcher is None:
            launcher = self._selfcheck_launcher = dialog_action(
                parent, '开发者实机自检', self.open_author_selfcheck, symbol='radar')
        launcher.pack(anchor='e', pady=(3, 4))

    def author_mode(self):
        return bool(getattr(self.root, '_crownwatch_can_debug', False)
                    and getattr(self.root, '_crownwatch_author_debug', False))

    def author_write_busy(self):
        job = getattr(self, '_selfcheck_job', None)
        return bool(job and job[1] != 'observe' and not job[0].done())

    def open_author_selfcheck(self):
        if not self.author_mode():
            return
        existing = getattr(self, '_selfcheck_dialog', None)
        if existing and existing.top.winfo_exists():
            existing.top.deiconify()
            existing.top.lift()
            return
        top = tk.Toplevel(self.root)
        top.withdraw()
        top.title('开发者实机自检')
        top.transient(self.root)
        page = self._selfcheck_dialog = Shell(top, '开发者实机自检', symbol='radar', compact=True)
        setup = Panel(page.body, '在安全测试档运行', symbol='shield')
        setup.pack(fill='x', pady=(0, 8))
        note = text(setup.content,
                    '自动自检会先备份存档，再切换核心功能。请停在单人地图。'
                    '要记录读档、互动或换岛，请点「记录游戏过程」。',
                    fg=MUTED, size=13, anchor='w', justify='left', wraplength=560)
        note.pack(fill='x', pady=(0, 9))
        bind_wrap(note, setup.content, 0)
        commands = Flow(setup.content, refresh_on_text_change=True)
        commands.pack(fill='x')
        self._selfcheck_buttons = []
        for label, mode, symbol in (('测一轮', 'once', 'forward'), ('连续测三轮', 'stress', 'cycle'),
                                    ('记录游戏过程', 'observe', 'radar')):
            control = dialog_action(commands, label, lambda key=mode: self.run_author_selfcheck(key),
                                    symbol=symbol, primary=mode == 'once')
            control.configure(padx=9, pady=6)
            commands.add(control)
            self._selfcheck_buttons.append(control)
        report = Panel(page.body, '自检日志', symbol='book')
        report.pack(fill='both', expand=True)
        self._selfcheck_status = text(report.content, '等待开始。', fg=GOLD, size=13, bold=True,
                                      anchor='w', justify='left')
        self._selfcheck_status.pack(fill='x', pady=(0, 8))
        bind_wrap(self._selfcheck_status, report.content, 0)
        log = tk.Frame(report.content, bg=INSET, highlightthickness=1, highlightbackground=LINE)
        log.pack(fill='both', expand=True)
        self._selfcheck_report = tk.Text(log, width=1, height=1, bg=INSET, fg=INK, bd=0,
                                         highlightthickness=0, wrap='word', font=face(13),
                                         padx=8, pady=6, state='disabled')
        bar = ttk.Scrollbar(log, command=self._selfcheck_report.yview, style='Crownwatch.Vertical.TScrollbar')
        bar.pack(side='right', fill='y')
        theme(top, targets=(bar,))
        self._selfcheck_report.configure(yscrollcommand=bar.set)
        self._selfcheck_report.pack(side='left', fill='both', expand=True)
        dialog_action(page.actions, '日志文件夹', self.open_selfcheck_logs, symbol='book').pack(side='left')
        dialog_action(page.actions, '停止', self.cancel_author_selfcheck, accent=RED, symbol='pause').pack(side='right')
        width = min(680, top.winfo_screenwidth() - 40)
        height = min(500, top.winfo_screenheight() - 80)
        top.minsize(min(560, width), min(475, height))
        top.geometry(f'{width}x{height}')
        hide_on_close(top)
        top.deiconify()

    def open_selfcheck_logs(self):
        self._selfcheck_directory.mkdir(parents=True, exist_ok=True)
        os.startfile(self._selfcheck_directory)

    def cancel_author_selfcheck(self):
        job = getattr(self, '_selfcheck_job', None)
        if job:
            job[2].set()
            self._selfcheck_status.configure(text='正在停止，等当前开关还原完成。')

    def show_selfcheck_event(self, event):
        widget = getattr(self, '_selfcheck_report', None)
        if not widget or not widget.winfo_exists():
            return
        stage = event['event']
        if stage in ('before', 'enabled', 'restored', 'skipped', 'result'):
            word = {'before': '开始', 'enabled': '挂载', 'restored': '还原', 'skipped': '跳过', 'result': '结果'}[stage]
            outcomes = {'passed': '通过', 'failed': '失败', 'restore_failed': '还原未确认'}
            result = event.get('reason') or outcomes.get(event.get('result')) or ('已核实' if event.get('ok') else '待核对')
            if stage == 'before':
                result = '已取得基准状态'
            row = tr(f'第 {event["cycle"]} 轮 · {event["feature"]} · {word} · {result}')
            hooks = event.get('hooks')
            if hooks and stage in ('enabled', 'restored'):
                statuses = {'original': '原版', 'installed': '已挂载', 'foreign': '被占用', 'unreadable': '未读到'}
                row += '\n  ' + ' · '.join(f'{id_} {tr(statuses[item["state"]])}' for id_, item in hooks.items())
        elif stage == 'observation':
            row = tr(f'场景 {event["scene"]} · {"已载入" if event["ready"] else "等待载入"}')
        elif stage.endswith('error') or stage == 'aborted':
            row = tr(event.get('error', '执行中止'))
        else:
            return
        widget.configure(state='normal')
        widget.insert('end', row + '\n')
        widget.see('end')
        widget.configure(state='disabled')

    def run_author_selfcheck(self, mode):
        from developer_selfcheck import Session, backup_latest_save
        if not self.author_mode() or not self._workshop_ack.get('workshop_ack') or not memory_allowed(self):
            return False
        job = getattr(self, '_selfcheck_job', None)
        if job and not job[0].done():
            return False
        game = self.hooker
        if not game.is_attached():
            self._selfcheck_status.configure(text='请先让软件连接游戏。')
            return False
        backup = None
        if mode != 'observe':
            if self._workshop_pending or any(getattr(self, name, False) for name in (
                    '_memory_busy', '_memory_sampling_paused', '_memory_guard_pending', '_memory_restore_active',
                    '_memory_deferred_switches', '_remote_pending', '_resource_pending',
                    '_capacity_preparing', '_treasury_preparing', '_rule_job', '_basic_job')):
                self._selfcheck_status.configure(text='有其他操作正在执行，请稍等。')
                return False
            scoped = bind_scene_task(game, lambda: True)
            if not messagebox.askokcancel('确认安全测试档', '确认你正在可回档的测试存档中。'
                                          '自检将备份最近一次写盘的存档。', parent=self._selfcheck_dialog.top):
                return False
            vault, loading = self._load_campaign_store()
            if vault is None and loading is None:
                self._selfcheck_status.configure(text='回档箱正在工作，请稍等。')
                return False
            context = self._campaign_capture_context()
            def backup(runtime):
                scoped()
                return backup_latest_save(runtime, loading.result()[0] if loading else vault, context)
        cancel = Event()
        session = Session(game, self._selfcheck_directory,
                          lambda event: post_ui(self, lambda: self.show_selfcheck_event(event)), cancel)
        if mode == 'observe':
            executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='developer-observer')
        else:
            executor = self._workshop_executor
        future = executor.submit(lambda: session.execute(mode, authorized=True, backup=backup))
        self._selfcheck_job = future, mode, cancel
        for control in self._selfcheck_buttons:
            control.configure(state='disabled')
        self._selfcheck_status.configure(text='正在记录游戏过程，最多两分钟。' if mode == 'observe' else '正在准备回档点…')

        def finish(result):
            if mode == 'observe':
                executor.shutdown(wait=False)
            self._selfcheck_job = None
            for control in self._selfcheck_buttons:
                control.configure(state='normal')
            if isinstance(result, Exception):
                self._selfcheck_status.configure(text=f'自检中止 · {result}')
                return
            path, counts = result
            if 'observation_samples' in counts:
                summary = f'已记录 {counts["observation_samples"]} 次采样。'
            else:
                summary = (f'通过 {counts.get("passed", 0)} 项，跳过 {counts.get("skipped", 0)} 项，'
                           f'失败 {counts.get("failed", 0) + counts.get("restore_failed", 0)} 项。')
                if counts.get('restore_failed'):
                    summary += ' 有开关还原未确认，先检查日志和游戏状态。'
                elif counts.get('aborted') or counts.get('cancelled'):
                    summary += ' 自检未跑完。'
            self._selfcheck_status.configure(text=f'{summary}\n{path.name}')
        self._workshop_jobs.append((future, finish))
        return True
