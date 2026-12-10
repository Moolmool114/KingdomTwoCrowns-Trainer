"""Background rule checks and the player's confirmation and rollback screens."""

from queue import Empty, SimpleQueue
from threading import Thread
import tkinter as tk
from tkinter import ttk

from compatibility_checks import resolve_game_installation
from game_fingerprint import FingerprintCollector
from ui_language import tr
from .layout import BLUE, GOLD, INK, INSET, MUTED, bind_wrap, face
from .modal_shell import Panel, Shell, action, text
from .window_registry import child_page, hide_on_close


def updates_for(owner):
    if not hasattr(owner, '_official_rule_updates'):
        owner._official_rule_updates = OfficialRuleUpdates(owner)
    return owner._official_rule_updates


def start(owner):
    owner.root.after(1400, lambda: updates_for(owner).check())


class OfficialRuleUpdates:
    def __init__(self, owner):
        self.owner = owner
        self.root = owner.root
        self.store = owner.hooker.official_rules
        self.collector = FingerprintCollector(self.store.profile / 'official-rule-checks',
                                              approval_directory=self.store.profile,
                                              recovery_history=getattr(owner.hooker, 'adaptation_history', None))
        self.status = tk.StringVar(master=self.root)
        self.prompt_status = tk.StringVar(master=self.root)
        self.results = SimpleQueue()
        self.busy = False
        self.directory = None

    def _run(self, operation, done):
        if self.busy:
            return False
        self.busy = True

        def worker():
            try:
                self.results.put((operation(), None))
            except ValueError as error:
                self.results.put((None, str(error)))
            except OSError:
                self.results.put((None, '无法保存或读取官方规则。'))
            except Exception:
                self.results.put((None, '官方规则检查未完成。'))

        def finish():
            try:
                value, error = self.results.get_nowait()
            except Empty:
                self.root.after(110, finish)
                return
            self.busy = False
            done(value, error)

        Thread(target=worker, daemon=True, name='CrownwatchOfficialRules').start()
        self.root.after(110, finish)
        return True

    def check(self, entered=None):
        pid = getattr(self.owner.hooker, 'pid', None)

        def operation():
            directory, _, _ = resolve_game_installation(entered or None, pid)
            return directory, self.store.check(directory, self.collector)

        def done(result, error):
            if error:
                self.status.set(tr(error))
                self.refresh_history()
                return
            directory, check = result
            self.status.set(tr(check.message))
            self.refresh_history()
            if check.offer:
                self.show_offer(directory, check.offer)

        if self._run(operation, done):
            self.status.set(tr('正在检查官方规则…'))

    def show_offer(self, directory, offer):
        top = child_page(self.root, 'official_rule_offer', True)
        if not getattr(top, '_official_offer_ready', False):
            top._official_offer_ready = True
            top.title('有新的游戏适配规则')
            top.geometry('530x340')
            top.minsize(460, 310)
            top.transient(self.root)
            self.dismiss_offer = hide_on_close(top)
            shell = Shell(top, '有新的游戏适配规则', GOLD, 'panels', compact=True)
            panel = Panel(shell.body, '下一次连接', GOLD, 'link')
            panel.pack(fill='both', expand=True)
            self.offer_title = text(panel.content, '', size=17, bold=True, fg=INK, justify='left')
            self.offer_title.pack(fill='x', pady=(1, 6))
            bind_wrap(self.offer_title, panel.content, 6)
            self.offer_detail = text(panel.content, '', size=13, fg=MUTED, justify='left')
            self.offer_detail.pack(fill='x')
            bind_wrap(self.offer_detail, panel.content, 6)
            hint = text(panel.content, '游戏更新后，部分功能可能需要这份规则才能继续使用。', size=13,
                        fg=INK, justify='left')
            hint.pack(fill='x', pady=(10, 0))
            bind_wrap(hint, panel.content, 6)
            status = text(panel.content, '', size=12, fg=MUTED, textvariable=self.prompt_status, justify='left')
            status.pack(fill='x', pady=(6, 0))
            bind_wrap(status, panel.content, 6)
            self.accept_button = action(shell.actions, '使用新规则', self.accept, primary=True, accent=GOLD)
            self.accept_button.pack(side='right')
            action(shell.actions, '稍后', self.dismiss_offer, accent=BLUE).pack(side='right', padx=(0, 8))
        top._offer = directory, offer
        self.offer_title.configure(text=tr('规则 {} · Steam 构建 {}').format(offer.revision, offer.row['build']['steam_build']))
        how = '游戏连接和砍树保留营地' if 'camp' in offer.row else '让当前游戏沿用已有规则'
        self.offer_detail.configure(text=tr(how) + ' · ' + ' / '.join(offer.sources))
        self.prompt_status.set('')
        self.accept_button.configure(state='normal')

    def accept(self):
        top = self.root._software_child_pages['official_rule_offer']
        directory, offer = top._offer

        def done(_result, error):
            self.accept_button.configure(state='normal')
            if error:
                self.prompt_status.set(tr(error))
            else:
                self.status.set(tr('已保存，下次连接游戏时使用。'))
                self.dismiss_offer()
            self.refresh_history()

        if self._run(lambda: self.store.queue(offer, directory, self.collector), done):
            self.accept_button.configure(state='disabled')
            self.prompt_status.set(tr('正在核对本机游戏文件…'))

    def show_history(self, directory):
        self.directory = directory
        top = child_page(self.root, 'official_rule_history', True)
        if not getattr(top, '_official_history_ready', False):
            top._official_history_ready = True
            top.title('官方规则')
            top.geometry('620x520')
            top.minsize(485, 430)
            hide_on_close(top)
            shell = Shell(top, '官方规则', BLUE, 'panels', compact=True)
            panel = Panel(shell.body, '可切换的规则', BLUE, 'list')
            panel.pack(fill='both', expand=True)
            caption = text(panel.content, '每份规则只会在对应的游戏构建中使用。切换后，下次连接生效。',
                           size=13, fg=MUTED, justify='left')
            caption.pack(fill='x', pady=(0, 7))
            bind_wrap(caption, panel.content, 6)
            table = tk.Frame(panel.content, bg=panel.content.cget('bg'))
            table.pack(fill='both', expand=True)
            self.tree = ttk.Treeview(table, columns=('build', 'rule', 'state'), show='headings',
                                     height=6, selectmode='browse')
            for column, label, width in (('build', 'Steam 构建', 115), ('rule', '规则版本', 125), ('state', '状态', 125)):
                self.tree.heading(column, text=tr(label))
                self.tree.column(column, width=width, minwidth=82)
            scroll = ttk.Scrollbar(table, orient='vertical', command=self.tree.yview,
                                   style='Crownwatch.Vertical.TScrollbar')
            self.tree.configure(yscrollcommand=scroll.set)
            scroll.pack(side='right', fill='y')
            self.tree.pack(side='left', fill='both', expand=True)
            text(panel.content, '最近记录', size=13, fg=INK, bold=True).pack(anchor='w', pady=(8, 2))
            recent = tk.Frame(panel.content, bg=INSET)
            recent.pack(fill='x')
            self.activity = tk.Text(recent, height=3, width=1, wrap='word', font=face(12),
                                    bg=INSET, fg=MUTED, relief='flat', padx=7, pady=4, state='disabled')
            bar = ttk.Scrollbar(recent, orient='vertical', command=self.activity.yview,
                                style='Crownwatch.Vertical.TScrollbar')
            bar.pack(side='right', fill='y')
            self.activity.configure(yscrollcommand=bar.set)
            self.activity.pack(side='left', fill='x', expand=True)
            status = text(panel.content, '', size=12, fg=INK, textvariable=self.status, justify='left')
            status.pack(fill='x', pady=(4, 0))
            bind_wrap(status, panel.content, 6)
            self.switch_button = action(shell.actions, '切换到所选规则', self.switch, accent=GOLD)
            self.switch_button.pack(side='right')
            action(shell.actions, '检查官方规则', lambda: self.check(self.directory), accent=BLUE).pack(side='left')
            self.tree.bind('<<TreeviewSelect>>', lambda _: self.paint_selection())
            self.tree.bind('<Return>', lambda _: self.switch())
        self.refresh_history()

    def refresh_history(self):
        if not hasattr(self, 'tree'):
            return
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        builds, events = self.store.summary()
        for key, slot in reversed(builds):
            for revision in (*sorted(map(int, slot['versions']), reverse=True), 0):
                label = '原有规则' if revision == 0 else str(revision)
                state = ('下次连接生效' if slot.get('pending') == revision else
                         '当前使用' if slot['active'] == revision else '可切换')
                self.tree.insert('', 'end', iid=f'{key}/{revision}', values=(slot['build'], tr(label), tr(state)))
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected)
        self.activity.configure(state='normal')
        self.activity.delete('1.0', 'end')
        for event in events:
            revision = tr('规则 {}').format(event['revision']) if event['revision'] else tr('原有规则')
            self.activity.insert('end', f'{revision}  ·  {tr(event["detail"])}\n')
        if not events:
            self.activity.insert('end', tr('这里会保留每次使用、切换和失败的记录。'))
        self.activity.configure(state='disabled')
        self.paint_selection()

    def paint_selection(self):
        self.switch_button.configure(state='normal' if self.tree.selection() and not self.busy else 'disabled')

    def switch(self):
        selected = self.tree.selection()
        if not selected or self.busy:
            return
        key, revision = selected[0].split('/')

        def done(_result, error):
            self.status.set(tr(error or '下次连接游戏时切换规则。'))
            self.refresh_history()

        self._run(lambda: self.store.restore(key, int(revision)), done)
        self.paint_selection()
