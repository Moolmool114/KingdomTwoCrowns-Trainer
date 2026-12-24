"""Native island controls reached from the existing Crownwatch sections."""
import cwmodel as tk
import time

from crownwatch_ui.detail_widgets import Flow, watch
from crownwatch_ui.dialogs import assets
from crownwatch_ui.layout import AMBER, BG, GOLD, INK, INSET, MUTED, PANEL, SKY, TEAL, bind_wrap, text
from crownwatch_ui.window_registry import new_page, show_page
from crownwatch_ui.workshop_widgets import (Catalogue, Meter, Quantity, compact_action, editor_columns, field,
                                            generation, set_caption, set_enabled, tabs)
from capacity_restore import wallet_scope
from island_management import IslandManagement
from management_build import SPEED_CHOICES
from physical_purse import PRESETS
from standalone_runtime import memory_allowed
from ui_language import tr
from wallet_modes import FEATURES, MODES, PURSE_NOT_READY
from workshop_commerce import WALLET_LABELS
from workshop_runtime import WorkshopUnavailable, bind_scene_task


TITLES = {'staff': ('营地管理与补员', 'camp', TEAL), 'wallet': ('钱袋模式', 'treasury', GOLD),
          'squads': ('骑士小队', 'guard', AMBER), 'build': ('造价与工匠', 'hammer', GOLD),
          'mount': ('饱食与技能', 'horse', TEAL)}
KNIGHT_STATES = ('待命', '前往城墙', '集合', '出征', '拾币', '装备护甲', '列阵', '登船', '前往机关', '驻守')
PANEL_HEIGHT = {'staff': 414, 'wallet': 445, 'squads': 385, 'build': 416, 'mount': 503}


def wrapped(parent, value, *, color=MUTED, size=13):
    label = text(parent, '', textvariable=value, fg=color, size=size, justify='left')
    label.pack(fill='x', pady=4)
    bind_wrap(label, parent, 10)
    return label


def control_line(parent, caption, variable=None):
    row = tk.Frame(parent, bg=parent.cget('bg'))
    row.pack(fill='x', pady=3)
    if caption or variable is not None:
        options = {} if variable is None else {'textvariable':variable}
        text(row, caption, fg=MUTED, size=13, **options).pack(side='left', padx=(0, 7))
    return row


class ManagementPanel:
    def __init__(self, owner, key, *, inline=None):
        self.owner, self.key, self.target_object = owner, key, None
        self.inline = inline is not None
        self.opened = False
        self.initial_read = None
        self.data = None
        self.quote = None
        self.rows = {}
        self.busy = False
        self.writing = False
        self.stale = False
        self.revision = 0
        self.followup = None
        self.last_confirmed = ''
        self.actions = []
        self.auto_refresh = None
        title, glyph, self.accent = TITLES[key]
        root = owner.root
        self.entry_focus = None
        scaler = getattr(getattr(owner, '_crownwatch_ui', None), 'scaler', None)
        if self.inline:
            win = tk.Frame(inline, bg=INSET)
        else:
            win = new_page(root)
            win.withdraw()
            win.configure(bg=BG)
            win.title(tr(title))
            left = root.winfo_rootx() + max(0, (root.winfo_width() - 865)//2)
            top = root.winfo_rooty() + 48
            height = PANEL_HEIGHT[key] + round(260 * max(0., (scaler.value/100 - 1) if scaler else 0.))
            win.geometry('865x%d%+d%+d' % (height, left, top))
            win.minsize(760, height)
            win.protocol('WM_DELETE_WINDOW', self.close)
            win.bind('<Escape>', lambda _: self.close())
        self.window = win
        ui = getattr(owner,'_crownwatch_ui',None)
        if not self.inline and ui is not None and hasattr(ui,'open_commands'):
            win.bind('<Control-k>',ui.open_commands,add='+')
        win._crownwatch_accent = self.accent
        win._crownwatch_workspace = True
        assets(win)
        surface = self.surface = tk.Frame(win, bg=PANEL)
        surface.pack(fill='both', expand=True, padx=1 if self.inline else 12, pady=1 if self.inline else 12)
        header = tk.Frame(surface, bg=PANEL)
        header.pack(fill='x', padx=12, pady=(10, 5))
        text(header, title, size=16 if self.inline else 20, bold=True, glyph=glyph, art_color=self.accent).pack(side='left')
        if self.inline:
            compact_action(header, '收起', self.close).pack(side='right', padx=(5, 0))
        self.refresh_button = compact_action(header, '读取当前状态', self.refresh, accent=self.accent, glyph='radar')
        self.refresh_button.pack(side='right')
        self.contents = tk.Frame(surface, bg=PANEL)
        self.contents.pack(fill='x', padx=12, pady=4)
        self.status = tk.StringVar(win)
        feedback = self.feedback = tk.Frame(surface, bg=INSET)
        feedback_label = self.feedback_label = text(feedback, '', textvariable=self.status, fg=self.accent,
            size=13, justify='left', padx=10, pady=7, bg=INSET)
        feedback_label.pack(fill='x')
        bind_wrap(feedback_label, feedback, 20)
        def show_feedback(*_):
            if self.status.get():
                feedback.pack(fill='x', padx=12, pady=(8, 12))
            else:
                feedback.pack_forget()
        watch(self.status,feedback,show_feedback)
        self.player = tk.StringVar(win, '1')
        self.detail = tk.StringVar(win)
        self.summary = tk.StringVar(win)
        getattr(self, 'make_' + key)()
        if key in ('staff', 'mount'):
            watch(self.player, win, lambda *_: self.change_context())
        if scaler:
            scaler.apply(win)
        self.paint()

    def reveal(self):
        showing = not self.opened or (not self.inline and self.window.state() != 'normal')
        if showing:
            self.entry_focus = self.owner.root.focus_get()
            self.opened = True
        if self.inline:
            self.owner.show_building_tuning()
            self.window.pack(fill='x')
            if showing:
                self.entry_focus = self.owner._building_tuning
                self.refresh_button.focus_set()
        else:
            show_page(self.window)
        return showing

    def refresh_after_open(self):
        if self.initial_read is None:
            def read():
                self.initial_read = None
                self.run_when_ready(self.refresh)
            self.initial_read = self.window.after_idle(read)

    def close(self):
        self.opened = False
        self.awaiting_scene = False
        if self.initial_read is not None:
            self.window.after_cancel(self.initial_read)
            self.initial_read = None
        if self.auto_refresh is not None:
            self.window.after_cancel(self.auto_refresh)
            self.auto_refresh = None
        active = self.window.focus_get()
        restore_focus = active is not None and (active is self.window or str(active).startswith(str(self.window)+'.'))
        if self.inline:
            self.window.pack_forget()
            self.owner.close_building_tuning()
        else:
            self.window.withdraw()
        self.followup = None
        self.change_context()
        if self.key == 'wallet':
            self.wallet_initialized = False
            self.purse_balance.set('')
            self.purse_meter.show()
        if restore_focus and self.entry_focus is not None and self.entry_focus.winfo_viewable():
            self.entry_focus.focus_set()

    def action(self, parent, caption, callback, *, primary=False):
        button = compact_action(parent, caption, callback, accent=self.accent if primary else None)
        self.actions.append(button)
        return button

    def change_context(self):
        self.revision += 1
        self.data = None
        self.quote = None
        self.stale = False
        self.last_receipt = ''
        self.summary.set('')
        self.detail.set('')
        if hasattr(self, 'list'):
            self.previous_selection = self.list.selected() or getattr(self,'previous_selection','')
            self.rows = {}
            self.list.set_rows((), empty='正在读取所选对象…')
            if self.key == 'staff':
                self.show_staff_controls(None)
            if self.key == 'squads':
                self.update_front_actions()
        if self.key == 'build':
            self.price_impact.set('')
        self.status.set('正在读取所选对象…' if self.opened else '')
        self.paint()
        if self.opened:
            self.run_when_ready(self.refresh)

    def run_when_ready(self, callback):
        if self.busy:
            self.followup = callback
        else:
            callback()

    def set_target(self, target):
        if self.key == 'build':
            changed = getattr(self.target_object,'identity',None) != getattr(target,'identity',None)
        else:
            changed = self.target_object != target
        self.target_object = target
        if changed and self.opened:
            self.change_context()

    def player_select(self):
        bar = tk.Frame(self.contents, bg=PANEL)
        bar.pack(fill='x', pady=(0, 6))
        self.player_tabs = tabs(bar, self.player, (('1', 'P1 君主'), ('2', 'P2 君主')))

    def catalogue(self):
        left, right = editor_columns(self.contents)
        self.list = Catalogue(left, self.selection, rows=6, detail_width=94)
        self.list.pack(fill='x', padx=5, pady=5)
        text(right, '', textvariable=self.summary, size=17, bold=True).pack(fill='x')
        wrapped(right, self.detail)
        return right

    def job(self, operation, done, *, write=False, snapshot=False):
        if self.busy:
            return False
        if write and (self.stale or (self.data is None and self.quote is None)):
            return False
        owner = self.owner
        revision = self.revision
        selection = self.list.selected() if write and hasattr(self, 'list') else None
        self.busy = True
        self.writing = write
        self.paint()
        self.feedback_label.configure(fg=MUTED)
        self.status.set('正在读取当前状态…' if not write else '已提交，等待游戏确认…')
        def receive(result):
            if not self.window.winfo_exists():
                return
            self.busy = self.writing = False
            if revision != self.revision:
                if write:
                    owner.log(str(result))
            elif selection is not None and selection != self.list.selected():
                owner.log(str(result))
                self.followup = self.refresh
            elif isinstance(result, Exception):
                self.failed(result, invalidate=write or snapshot)
            else:
                done(result)
            self.paint()
            followup, self.followup = self.followup, None
            if followup is not None:
                followup()
        if not owner.queue_management(operation, receive, writing=write, money=write and self.key=='wallet'):
            self.busy = self.writing = False
            self.failed('请进入可操控岛屿并结束当前操作。', invalidate=write or snapshot)
            self.paint()
            return False
        return True

    def failed(self, reason, *, invalidate):
        if invalidate:
            self.stale = True
            self.quote = None
        message = tr(str(reason))
        if invalidate and self.data is not None and self.last_confirmed:
            message += '\n' + tr('上次确认 %s · 重新读取后可操作。') % self.last_confirmed
        self.feedback_label.configure(fg=AMBER)
        self.status.set(message)

    def refresh(self):
        if not self.opened or not self.window.winfo_exists() or self.busy:
            return
        player = int(self.player.get())
        if self.key == 'staff':
            self.job(lambda manager: manager.staff.population(player), self.present, snapshot=True)
        elif self.key == 'wallet':
            self.job(lambda manager: manager.wallet.reconcile(), self.present, snapshot=True)
        elif self.key == 'squads':
            self.job(lambda manager: manager.staff.squads(), self.present, snapshot=True)
        elif self.key == 'build':
            target = self.target_object
            if target is None:
                self.status.set('请在建筑编辑选择一栋建筑。')
                return
            editor = self.owner.building_editor()
            same_type = self.same_type.get() == 'same'
            self.job(lambda manager: manager.build.quote(editor, target, same_type), self.present, snapshot=True)
        elif self.key == 'mount':
            self.job(lambda manager: manager.mount.inspect(player), self.present, snapshot=True)

    def present(self, data):
        self.data = data
        self.quote = None
        self.stale = False
        self.awaiting_scene = False
        self.last_confirmed = time.strftime('%H:%M:%S')
        self.feedback_label.configure(fg=self.accent)
        self.status.set(tr(data.get('message') or getattr(self,'last_receipt','')))
        getattr(self, 'present_' + self.key)(data)
        self.paint()

    def paint(self):
        set_enabled(self.refresh_button, not self.busy)
        set_caption(self.refresh_button, '重试读取' if self.stale else '读取当前状态')
        usable = not self.busy and not self.stale and self.data is not None
        for button in getattr(self,'player_tabs',{}).values():
            set_enabled(button, not self.writing)
        for button in self.actions:
            set_enabled(button, usable)
        if self.key == 'wallet':
            set_enabled(self.wallet_confirm, not self.busy and not self.stale and self.quote is not None)
            for button in self.wallet_modes.values():
                set_enabled(button, not self.writing)
            set_enabled(self.wallet_review, usable and self.wallet_target_available())
            choices = self.data['profiles'] if self.data and not self.stale else {}
            for key, button in self.wallet_presets.items():
                set_enabled(button, bool(choices.get(key) and all(choices[key])) and not self.writing
                            and self.wallet_mode.get()=='finite')
        elif self.key == 'staff' and self.data is not None:
            row = self.rows.get(self.list.selected())
            camp = bool(row and row['kind']=='BeggarCamp' and usable)
            home = bool(row and row['kind']=='CitizenHousePayable' and usable)
            self.camp_cap.enable(camp)
            for button in (self.cap_apply, self.cap_reset):
                set_enabled(button,camp)
            self.target.enable(home and not self.data.get('auto'))
            set_enabled(self.staff_start,home and not self.data.get('auto') and not self.data.get('owed'))
            set_enabled(self.staff_stop,usable and bool(self.data.get('auto')))
        elif self.key == 'squads' and self.data is not None:
            row = self.rows.get(self.list.selected())
            ready = bool(row and row['ready'] and usable)
            self.squad_quantity.enable(ready)
            set_enabled(self.squad_confirm,ready)
            for side, button in self.front_actions.items():
                set_enabled(button,ready and side != row['side'] and bool(self.data['fronts'][side]))
        elif self.key == 'build' and self.data is not None:
            set_enabled(self.build_price_button, bool(self.data['prices']) and usable)
            set_enabled(self.build_price_reset, bool(self.data['prices']) and usable)
            set_enabled(self.build_rate_button, bool(self.data['works']) and usable)
        elif self.key == 'mount' and self.data is not None:
            row = self.rows.get(self.list.selected())
            skill = row['ability'] if row else None
            set_enabled(self.feed_on, usable and self.data['can_feed'] and not self.data['active'])
            set_enabled(self.feed_off, usable and self.data['active'])
            for button in (self.skill_apply, self.skill_reset):
                set_enabled(button, usable and skill is not None)
            for entry, value in zip(self.skill_fields, (skill.cooldown,skill.duration) if skill else (None,None)):
                set_enabled(entry, usable and value is not None)

    def selection(self):
        if self.data:
            getattr(self, 'select_' + self.key)(self.rows.get(self.list.selected()))
            self.paint()

    def with_row(self):
        if self.stale or self.data is None:
            return None
        row = self.rows.get(self.list.selected())
        if row is None:
            self.status.set('请先选择列表中的对象。')
        return row

    def assign_rows(self, data, render, *, empty='当前岛屿没有可用对象。'):
        key = self.list.selected() or getattr(self,'previous_selection','')
        self.previous_selection = ''
        self.rows = {str(row['identity'][0]): row for row in data}
        self.list.set_rows(((key, *render(row)) for key, row in self.rows.items()), key, empty=empty)
        self.selection()

    def make_staff(self):
        self.player_select()
        right = self.catalogue()
        self.staff_actions = tk.Frame(right, bg=right.cget('bg'))
        self.staff_actions.pack(fill='x')
        self.camp_controls = tk.Frame(self.staff_actions, bg=right.cget('bg'))
        self.house_controls = tk.Frame(self.staff_actions, bg=right.cget('bg'))
        self.cap = tk.StringVar(right, '3')
        self.goal = tk.StringVar(right, '3')
        line = control_line(self.camp_controls, '营地容量')
        self.camp_cap = Quantity(line, self.cap, 10)
        self.camp_cap.pack(side='left')
        self.cap_apply = self.action(line, '应用容量', lambda: self.change_camp(False), primary=True)
        self.cap_reset = self.action(line, '恢复原版', lambda: self.change_camp(True))
        self.cap_apply.pack(side='left', padx=6)
        self.cap_reset.pack(side='left')
        line = control_line(self.house_controls, '空闲平民目标')
        self.target = Quantity(line, self.goal, 20)
        self.target.pack(side='left')
        self.staff_intent = tk.StringVar(right)
        wrapped(self.house_controls, self.staff_intent)
        buttons = control_line(self.house_controls, '')
        self.staff_start = self.action(buttons, '开启按目标补员', self.recruit, primary=True)
        self.staff_stop_slot = tk.Frame(self.staff_actions,bg=right.cget('bg'))
        self.staff_stop = self.action(self.staff_stop_slot, '暂停补员',
                                     lambda: self.job(lambda m: m.staff.stop(), self.receipt, write=True))
        self.staff_start.pack(side='left', padx=(0, 6))
        self.staff_stop.pack(side='left')
        watch(self.goal, right, lambda *_: self.show_staff_intent())

    def show_staff_controls(self, row):
        target = self.camp_controls if row and row['kind']=='BeggarCamp' else self.house_controls if row else None
        for section in (self.camp_controls,self.house_controls):
            if section is target and not section.winfo_manager():
                before = {'before':self.staff_stop_slot} if self.staff_stop_slot.winfo_manager() else {}
                section.pack(fill='x', **before)
            elif section is not target and section.winfo_manager():
                section.pack_forget()
        if self.data and self.data.get('auto'):
            self.staff_stop_slot.pack(anchor='w', pady=3)
        else:
            self.staff_stop_slot.pack_forget()

    def show_staff_intent(self):
        row = self.rows.get(self.list.selected())
        if row and row['kind']=='CitizenHousePayable' and self.data:
            goal = self.target.number()
            if goal is not None:
                self.staff_intent.set(tr('P%s 每次支付 %d 金币，补到 %d 名空闲平民。') %
                                      (self.player.get(),row['price'],goal))
                return
        self.staff_intent.set('')

    def present_staff(self, data):
        self.assign_rows(data['rows'], lambda r: ('%s · %.0f' % (tr(r['name']), r['x']),
                          '%d / %d' % (r['count'], r['maximum']), 'camp', TEAL))
        if data.get('auto') or data.get('owed'):
            self.schedule_followup(1800)

    def select_staff(self, row):
        data = self.data
        self.show_staff_controls(row)
        if row is None:
            self.summary.set(tr('选择一个营地或居民屋'))
            self.detail.set('')
            return
        self.summary.set(tr('%s · 现有 %d 名') % (tr(row['name']), row['count']))
        self.detail.set((tr('空闲平民 %d 名 · 正在入城 %d 名') % (data['idle'], data['owed'])) + '\n' +
                        (tr('每次招募 %d 枚 · 君主余额 %s') % (row['price'], value_text(data['coins']))))
        if row['kind'] == 'BeggarCamp':
            self.cap.set(str(row['maximum']))
        else:
            self.cap.set('')
        self.show_staff_intent()

    def change_camp(self, reset):
        row = self.with_row()
        if row is None or row['kind'] != 'BeggarCamp':
            self.status.set('请选择流民营来调整容量。')
            return
        limit, scope = self.camp_cap.number(), self.data['scope']
        if limit is None and not reset:
            self.status.set(tr('流民营容量请输入 1–10。'))
            return
        self.job(lambda m: m.staff.limit_camp(scope, row['identity'], 0 if reset else limit),
                 self.receipt, write=True)

    def recruit(self):
        row = self.with_row()
        if row is None or row['kind'] != 'CitizenHousePayable':
            self.status.set('请选择居民屋来补员。')
            return
        goal, scope, player = self.target.number(), self.data['scope'], int(self.player.get())
        self.job(lambda m: m.staff.start(scope, row['identity'], player, row['price'], goal),
                 self.receipt, write=True)

    def make_wallet(self):
        self.wallet_mode = tk.StringVar(self.window, 'normal')
        self.preset = tk.StringVar(self.window, PRESETS[0])
        self.wallet_initialized = False
        self.wallet_read_at = 0.
        self.setting_wallet_choice = False
        wrapped(self.contents, self.summary, color=INK, size=16)
        bar = tk.Frame(self.contents, bg=PANEL)
        bar.pack(fill='x', pady=5)
        self.wallet_modes = tabs(bar, self.wallet_mode, tuple(MODES.items()))
        line = control_line(self.contents, '实体档位')
        self.wallet_presets = tabs(line, self.preset, tuple((name, name) for name in PRESETS))
        for button in self.wallet_presets.values():
            set_enabled(button, False)
        self.purse_balance = tk.StringVar(self.window)
        ledger = tk.Frame(self.contents, bg=INSET)
        ledger.pack(fill='x', pady=(4, 3))
        text(ledger, '', textvariable=self.purse_balance, bg=INSET, fg=INK, size=13,
             glyph='coins', art_color=GOLD, justify='left', padx=10, pady=6).pack(fill='x')
        self.purse_meter = Meter(ledger, height=6)
        self.purse_meter.pack(fill='x', padx=10, pady=(0, 8))
        wrapped(self.contents, self.detail)
        watch(self.wallet_mode, self.window, lambda *_: self.clear_wallet_quote())
        watch(self.preset, self.window, lambda *_: self.clear_wallet_quote())
        line = control_line(self.contents, '')
        self.wallet_review = self.action(line, '查看切换影响', self.preview_wallet)
        self.wallet_review.pack(side='left')
        self.wallet_confirm = self.action(line, '确认切换', self.commit_wallet, primary=True)
        self.wallet_confirm._action_role = 'walletConfirm'
        self.wallet_confirm.pack(side='left', padx=6)
        self.paint()

    def clear_wallet_quote(self):
        if self.setting_wallet_choice:
            return
        self.revision += 1
        self.wallet_initialized = True
        self.quote = None
        self.followup = None  # also discard the older choice waiting on a busy reader
        self.status.set('')
        if self.data:
            self.wallet_summary(self.data['mode'])
            self.wallet_detail(self.data)
        set_caption(self.wallet_confirm, '确认切换')
        self.paint()
        # Preserve the last choice, never an earlier quote. A failed/missing
        # inspection must not leave every subsequent mode click inert.
        if self.opened:
            self.schedule_followup(135, self.read_wallet_choice)

    def read_wallet_choice(self, retry=True):
        if not self.opened or self.writing:
            return
        if self.owner.wallet_mode_pending():
            self.status.set('钱袋切换待确认，请先在钱袋模式中读取结果。')
            return
        if self.data and not self.stale and self.wallet_target_available():
            self.preview_wallet()  # preview reads live balances and validates the payer
        elif self.stale or not self.data or time.monotonic()-self.wallet_read_at >= .7:
            self.refresh()
        elif retry and self.data['mode'] != self.wallet_mode.get():
            # A purse can appear just after opening. Coalesce retries, never poll.
            self.schedule_followup(700, lambda: self.read_wallet_choice(False))

    def set_wallet_choice(self, mode, preset):
        self.setting_wallet_choice = True
        try:
            self.wallet_mode.set(mode)
            if preset:
                self.preset.set(preset)
        finally:
            self.setting_wallet_choice = False
        self.wallet_initialized = True

    def wallet_summary(self, mode):
        self.summary.set(tr('当前使用 %s') % tr(MODES[mode]))

    def present_wallet(self, data):
        self.wallet_read_at = time.monotonic()
        self.wallet_summary(data['mode'])
        if not self.wallet_initialized:
            self.set_wallet_choice(data['mode'], data.get('preset'))
        set_caption(self.wallet_confirm, '确认切换')
        self.wallet_detail(data)
        self.owner.paint_wallet_mode(data['mode'])
        if self.wallet_target_available():
            self.schedule_followup(1, self.preview_wallet)

    def wallet_detail(self, data):
        lines = [tr('P%d  %d 金币 · %d 宝石 · 容量 %s') % (row.number, *row.amounts[:2],
                  tr('无限') if data['mode']=='infinite' else str(row.capacity))
                 for row in data['players']]
        if data.get('bank') is not None:
            lines.append(tr('国库余额 %d 枚金币') % data['bank'])
        self.purse_balance.set('\n'.join(lines))
        player = data['players'][0]
        if data['mode']=='infinite':
            self.purse_meter.show()
        else:
            self.purse_meter.show((player.amounts[0]/player.capacity,GOLD),
                                  (player.amounts[1]/player.capacity,SKY))
        notes = []
        if self.wallet_mode.get() == 'finite':
            profiles = data['profiles'].get(self.preset.get(), ())
            missing = next((row for row in data['players'] if not row.bag), None)
            if missing:
                notes.append(tr(PURSE_NOT_READY) % missing.number)
            elif not profiles or not all(profiles):
                notes.append(tr('该档尚待混装实机验收。'))
            else:
                notes.append(tr('目标容量 %s') % ' / '.join(str(p.count) for p in profiles))
        self.detail.set('\n'.join(notes))

    def preview_wallet(self):
        if not self.window.winfo_exists() or self.busy or self.stale or not self.wallet_target_available():
            return
        mode = self.wallet_mode.get()
        preset = self.preset.get() if mode == 'finite' else None
        self.quote = None
        self.job(lambda manager: manager.wallet.preview(mode, preset), self.wallet_preview, snapshot=True)

    def wallet_target_available(self):
        if self.data is None:
            return False
        mode = self.wallet_mode.get()
        if mode == 'finite':
            preset = self.preset.get()
            profiles = self.data['profiles'].get(preset)
            return bool(profiles and all(profiles) and (mode != self.data['mode'] or preset != self.data.get('preset')))
        return mode != self.data['mode']

    def wallet_preview(self, quote):
        self.set_wallet_choice(quote.target, quote.preset)
        self.quote = quote
        self.wallet_detail(dict(players=quote.players,mode=quote.previous,profiles=(self.data or {}).get('profiles', {}),
                                bank=quote.bank[2] if quote.bank else (self.data or {}).get('bank')))
        self.summary.set('%s → %s' % (tr(MODES[quote.previous]), tr(MODES[quote.target])))
        if quote.deposits:
            lines = [tr('P%d 转存 %d 枚金币，钱袋留 %d 枚。') % row for row in quote.deposits]
            if quote.bank:
                lines.append(tr('确认后国库共 %d 枚金币。') % (quote.bank[2] + sum(row[1] for row in quote.deposits)))
            self.detail.set('\n'.join(lines))
            amount = sum(row[1] for row in quote.deposits)
            set_caption(self.wallet_confirm, tr('转存 %d 金币并切换') % amount)
        else:
            self.detail.set(tr('当前余额会保留。'))
            set_caption(self.wallet_confirm, tr('切换至%s') % tr(MODES[quote.target]))
        self.status.set(tr('等待确认。'))
        self.paint()

    def commit_wallet(self):
        quote = self.quote
        if quote:
            self.job(lambda manager: manager.wallet.apply(quote), self.finish_wallet, write=True)

    def finish_wallet(self, outcome):
        data, message = outcome
        self.set_wallet_choice(data['mode'],data.get('preset'))
        self.present(data)
        self.status.set(tr(message))

    def make_squads(self):
        right = self.catalogue()
        self.squad_destination = tk.StringVar(right)
        self.destination_line = wrapped(right, self.squad_destination, color=AMBER)
        self.count = tk.StringVar(right, '4')
        line = control_line(right, '随队弓手')
        self.squad_quantity = Quantity(line, self.count, 10)
        self.squad_quantity.minimum = 0
        self.squad_quantity.pack(side='left')
        self.squad_confirm = self.action(line, '确认编成', lambda: self.order_squad(None), primary=True)
        self.squad_confirm.pack(side='left', padx=7)
        line = control_line(right, '')
        self.front_slots = {side:tk.Frame(line,bg=line.cget('bg')) for side in (-1,1)}
        self.front_actions = {-1:self.action(self.front_slots[-1], '调往左侧前沿', lambda: self.order_squad(-1)),
                               1:self.action(self.front_slots[1], '调往右侧前沿', lambda: self.order_squad(1))}
        for button in self.front_actions.values():
            button.pack(fill='x')
        self.other_fronts = compact_action(right,'查看其他前沿',lambda:self.set_target(None))
        self.update_front_actions()

    def suggested_front(self):
        if not self.target_object or not self.data:
            return None
        scope, _name, wall = self.target_object
        if not wall or scope != self.data['scope']:
            return None
        return next((side for side, front in self.data['fronts'].items() if front and front[0][2] == wall),None)

    def update_front_actions(self):
        anchored = self.target_object is not None
        side = self.suggested_front()
        for direction, slot in self.front_slots.items():
            visible = not anchored or direction == side
            if visible and not slot.winfo_manager():
                slot.pack(side='left', padx=(0, 7))
            elif not visible:
                slot.pack_forget()
        if anchored:
            self.other_fronts.pack(anchor='w', pady=(2, 0))
            name = tr(self.target_object[1])
            if side is not None:
                target = tr('左前沿' if side==-1 else '右前沿')
                self.squad_destination.set(tr('目标 %s · %s') % (target,name))
            elif self.data is not None:
                self.squad_destination.set(tr('%s 已不在可调防前沿。') % name)
            else:
                self.squad_destination.set(tr('正在核对城墙 %s') % name)
        else:
            self.other_fronts.pack_forget()
            self.squad_destination.set('')

    def present_squads(self, data):
        self.assign_rows(data['rows'], lambda row: (tr('%s · 骑士小队') % side_name(row['side']),
                          '%.0f' % row['x'] if row['x'] is not None else '—', 'guard', AMBER))
        self.update_front_actions()
        if any(row['moving'] and not row['arrival'] and not row.get('front_changed') for row in data['rows']):
            self.schedule_followup(1500)

    def select_squads(self, row):
        if row is None:
            return
        state = row['state']
        caption = KNIGHT_STATES[state] if 0 <= state < len(KNIGHT_STATES) else '状态待核对'
        if row.get('front_changed'):
            caption = '目标前沿已变化'
        elif row['arrival']:
            caption = '已到位'
        elif row['moving']:
            caption = '已出发'
        members = row['squad']
        self.summary.set(tr('%s小队 · %s') % (side_name(row['side']),tr(caption)))
        counts = tr('随队弓手 %s 名 · 可调弓手 %d 名') % (value_text(None if members is None else len(members)),self.data['free'])
        fronts = tr('左前沿 %s · 右前沿 %s') % (front_name(self.data['fronts'][-1]),front_name(self.data['fronts'][1]))
        warning = tr('出征小队请先用「撤单与召回」。') if row['state']==3 else ''
        self.detail.set('\n'.join(line for line in (counts,fronts,warning) if line))
        if members is not None:
            self.count.set(str(len(members)))

    def order_squad(self, side):
        row = self.with_row()
        if row is None:
            return
        if side is not None and self.target_object is not None and side != self.suggested_front():
            return
        scope, count = self.data['scope'], self.squad_quantity.number()
        front = self.data['fronts'].get(side)
        self.job(lambda m: m.staff.squad_order(scope, row, count, side, front), self.receipt, write=True)

    def make_build(self):
        self.same_type = tk.StringVar(self.window, 'one')
        self.price = tk.StringVar(self.window, '1')
        self.rate = tk.StringVar(self.window, '1')
        self.speed = tk.StringVar(self.window, '1')
        if not self.inline:
            wrapped(self.contents, self.summary, color=INK, size=17)
        scope = tk.Frame(self.contents, bg=PANEL)
        scope.pack(fill='x', pady=3)
        tabs(scope, self.same_type, (('one', '仅此建筑'), ('same', '本岛同类')))
        watch(self.same_type, self.window, lambda *_: self.change_context())
        wrapped(self.contents, self.detail)
        line = control_line(self.contents, '建筑新造价')
        self.price_box = Quantity(line, self.price, 16)
        self.price_box.pack(side='left')
        self.build_price_button = self.action(line, '应用价格', lambda: self.edit_build('price'), primary=True)
        self.build_price_button.pack(side='left', padx=7)
        self.build_price_reset = self.action(line, '恢复原价', lambda: self.edit_build('original'))
        self.build_price_reset.pack(side='left')
        self.price_impact = tk.StringVar(self.window)
        self.price_impact_line = wrapped(self.contents,self.price_impact)
        self.price_impact_line.pack_forget()
        self.build_rate_rows = []
        watch(self.price,self.window,lambda *_:self.show_price_impact())
        for caption, label, key, variable in (('施工速度', '应用施工倍率', 'rate', self.rate),
                                               ('工匠跑速', '应用工匠跑速', 'speed', self.speed)):
            line = control_line(self.contents, caption)
            self.build_rate_rows.append(line)
            button = self.action(line, label, lambda operation=key: self.edit_build(operation))
            button.pack(side='right', padx=(4,0))
            choices = tk.Frame(line, bg=line.cget('bg'))
            choices.pack(side='left', fill='x', expand=True)
            tabs(choices, variable, tuple((f'{value:g}', f'{value:g}×') for value in SPEED_CHOICES))
            if key == 'rate':
                self.build_rate_button = button

    def present_build(self, data):
        settings = data['settings']
        price = settings['price']
        self.summary.set(data['name'])
        self.detail.set((tr('%s %d → %d  ·  可改价 %d 处') %
                        (tr(WALLET_LABELS.get(price.currency, '资源')), price.original, price.value,
                         len(data['prices'])) if price else tr('当前建筑没有可改价的订单。')) + '\n' +
                        tr('在建项目 %d 处 · 当前施工 %.2f× · 工匠跑速 %.2f×') %
                        (len(data['works']), settings['rate'], settings['speed']))
        if price:
            self.price.set(str(price.value))
        self.rate.set('%g' % settings['rate'])
        self.speed.set('%g' % settings['speed'])
        self.show_price_impact()

    def show_price_impact(self):
        price = self.data['settings']['price'] if self.data else None
        desired = self.price_box.number()
        if price is not None and desired is not None and desired != price.value:
            self.price_impact.set(tr('新造价 %d · 影响 %d 座建筑') % (desired,len(self.data['prices'])))
            if not self.price_impact_line.winfo_manager():
                self.price_impact_line.pack(fill='x',before=self.build_rate_rows[0])
        else:
            self.price_impact.set('')
            self.price_impact_line.pack_forget()

    def edit_build(self, kind):
        if not self.data:
            return
        quote, same_type, editor = self.data, self.same_type.get() == 'same', self.owner.building_editor()
        if kind == 'price' and self.price_box.number() is None:
            self.status.set('请输入 1–16 的建筑造价。')
            return
        price = self.price_box.number() if kind == 'price' else 0 if kind == 'original' else None
        rate = float(self.rate.get()) if kind == 'rate' else None
        speed = float(self.speed.get()) if kind == 'speed' else None
        self.job(lambda m: m.build.apply(editor, quote, same_type, price, rate, speed),
                 self.receipt, write=True)

    def make_mount(self):
        self.player_select()
        right = self.catalogue()
        bar = control_line(right, '')
        self.feed_on = self.action(bar, '开启保持饱食', lambda: self.food(True), primary=True)
        self.feed_off = self.action(bar, '恢复原版饱食', lambda: self.food(False))
        self.feed_on.pack(side='left', padx=(0, 5))
        self.feed_off.pack(side='left')
        self.cooldown, self.duration = tk.StringVar(right), tk.StringVar(right)
        self.skill_fields = []
        for caption, variable in (('新冷却（秒）', self.cooldown), ('新效果时长（秒）', self.duration)):
            line = control_line(right, caption)
            entry = field(line, variable, width=6)
            entry.pack(side='left')
            self.skill_fields.append(entry)
        bar = control_line(right, '')
        self.skill_apply = self.action(bar, '应用技能参数', self.apply_ability, primary=True)
        self.skill_reset = self.action(bar, '恢复技能原值', lambda: self.apply_ability(reset=True))
        self.skill_apply.pack(side='left', padx=(0, 5))
        self.skill_reset.pack(side='left')

    def present_mount(self, data):
        self.assign_rows((dict(identity=row.identity, ability=row) for row in data['abilities']),
                         lambda r: (tr(r['ability'].name), tr('坐骑' if r['ability'].group == 'mount' else '神器'),
                                    'horse', TEAL), empty='当前坐骑或神器没有可调的技能。')
        self.select_mount(self.rows.get(self.list.selected()))

    def select_mount(self, row):
        data = self.data
        value = tr('%.1f 秒') % data['remaining'] if data['remaining'] is not None else tr('待确认')
        self.summary.set(tr('保持饱食已开启 · ' if data['active'] else '饱食剩余 ') + value)
        food = tr('原版饱食时长 %s 秒。') % value_text(data['duration']) if data['can_feed'] else tr('当前坐骑没有可维持的饱食效果。')
        if row is None:
            self.detail.set(food)
            return
        skill = row['ability']
        remaining = None if skill.current_deadline is None else round(max(0., skill.current_deadline - data['now']), 1)
        lines = [food, tr(skill.name),
                 tr('冷却 %s → %s 秒 · 剩余 %s 秒') % tuple(map(value_text,(skill.original_cooldown,skill.cooldown,remaining))),
                 tr('效果时长 %s → %s 秒') % (value_text(skill.original_duration), value_text(skill.duration))]
        if data['timers'][skill.group]:
            lines.append(tr('免冷却优先生效。'))
        self.detail.set('\n'.join(lines))
        self.cooldown.set('')
        self.duration.set('')

    def food(self, enable):
        if self.data:
            player, quote = int(self.player.get()), self.data
            self.job(lambda m: m.mount.set_feeding(player, quote, enable), self.receipt, write=True)

    def apply_ability(self, *, reset=False):
        row = self.with_row()
        if not row:
            return
        cd = duration = None
        if not reset:
            try:
                cd, duration = (float(s) if s.strip() else None for s in (self.cooldown.get(), self.duration.get()))
            except ValueError:
                self.status.set('请输入秒数。')
                return
            if cd is None and duration is None:
                self.status.set('请填写新的冷却或效果时长。')
                return
        player, data = int(self.player.get()), self.data
        identity = row['ability'].identity
        self.job(lambda m: m.mount.set_ability(player, data, identity, cd, duration, reset=reset), self.receipt, write=True)

    def receipt(self, message):
        self.last_receipt = message
        self.stale = True
        self.status.set(tr(message))
        self.owner.log(message)
        self.schedule_followup(500)

    def schedule_followup(self, delay, callback=None):
        if self.auto_refresh is not None:
            self.window.after_cancel(self.auto_refresh)
        def follow():
            self.auto_refresh = None
            if self.opened and self.window.winfo_viewable() and self.window.winfo_toplevel().state() != 'iconic':
                self.run_when_ready(callback or self.refresh)
        self.auto_refresh = self.window.after(delay, follow)


def side_name(side):
    return tr('左侧' if side == -1 else '右侧')


def value_text(value):
    return '—' if value is None else ('%g' % value if isinstance(value, (float, int)) else str(value))


def front_name(target):
    return '未就绪' if target is None else '%.0f' % target[1]


class IslandManagementUI:
    def wallet_mode_pending(self):
        manager = getattr(self.hooker, '_island_management', None)
        return bool(manager and manager.wallet.pending)

    def management(self):
        game = self.hooker
        service = getattr(game, '_island_management', None)
        if service is None:
            service = game._island_management = IslandManagement(game, self.basic_service())
        return service

    def prepare_management_panel(self, key):
        windows = getattr(self, '_island_panels', None)
        if windows is None:
            windows = self._island_panels = {}
        old = windows.get(key)
        if old and old.window.winfo_exists():
            return old
        inline = getattr(self,'_building_tuning_host',None) if key=='build' else None
        panel = ManagementPanel(self, key, inline=inline)
        windows[key] = panel
        panel.scene_generation = generation(self.hooker) if hasattr(self,'hooker') else None
        return panel

    def prepare_management_views(self):
        for key in TITLES:
            self.prepare_management_panel(key)

    def open_management(self, key, target=None, wallet_quote=None):
        panel = self.prepare_management_panel(key)
        panel.set_target(target)
        showing = panel.reveal()
        if wallet_quote is not None and not panel.writing:
            panel.revision += 1
            panel.followup = None
            panel.stale = False
            panel.wallet_preview(wallet_quote)
        elif showing or panel.stale and not panel.busy:
            panel.refresh_after_open()
        return panel

    def invalidate_management_views(self):
        windows = getattr(self,'_island_panels',{})
        if not windows:
            return
        stamp = generation(self.hooker)
        for panel in windows.values():
            if not panel.window.winfo_exists():
                continue
            if panel.scene_generation == stamp:
                if (panel.opened and getattr(panel, 'awaiting_scene', False)
                        and getattr(self, '_protected_scene_was_ready', False)
                        and not panel.busy and not self.wallet_mode_pending()):
                    panel.awaiting_scene = False
                    panel.schedule_followup(240)
                continue
            panel.scene_generation = stamp
            panel.revision += 1
            panel.followup = None
            if panel.opened:
                panel.awaiting_scene = True
                panel.data = None
                panel.failed('岛屿或游戏连接已变化，请重新读取。',invalidate=True)
                panel.paint()

    def queue_management(self, operation, callback, *, writing=False, money=False):
        if (not memory_allowed(self) or not self.hooker.h_process or
                writing and (self.author_write_busy() or getattr(self, '_memory_sampling_paused', False)
                             and not getattr(self, '_applying_feature_memory', False))):
            return False
        if money and (getattr(self, '_remote_pending', False) or getattr(self, '_resource_pending', None) or
                      getattr(self, '_trade_batch', None) or getattr(self, '_trade_busy', False) or
                      getattr(self, '_capacity_preparing', False) or getattr(self, '_treasury_preparing', False)):
            return False
        manager = self.management()
        selected_scope = wallet_scope(self.hooker)
        def run():
            with self.hooker._workshop_lock:
                if manager.wallet.pending and writing:
                    raise WorkshopUnavailable('钱袋切换待确认，请先读取实际状态。')
                before = wallet_scope(self.hooker)
                try:
                    return operation(manager)
                finally:
                    if writing and manager.active() and manager.scope is None:
                        manager.scope = before
        def finish(result):
            same_scope = selected_scope == wallet_scope(self.hooker)
            if money:
                self._capacity_preparing = False
                if same_scope and not manager.wallet.pending:
                    try:
                        self.paint_wallet_mode(manager.wallet.observed())
                    except WorkshopUnavailable:
                        pass
            callback(result if same_scope else WorkshopUnavailable('岛屿或游戏连接已变化，请重新读取。'))
        if money:
            self._capacity_preparing = True
        self._workshop_jobs.append((self._workshop_executor.submit(bind_scene_task(self.hooker, run)), finish))
        return True

    def paint_wallet_mode(self, mode):
        for feature, key in FEATURES.items():
            self.cheat_states[feature] = mode == key
            self.update_cheat_ui(feature)

    def request_wallet_mode(self, feature, *, audible=True, shortcut=False):
        mode = FEATURES[feature]
        prompt = getattr(self, '_wallet_prompt', None)
        if prompt:
            if shortcut:
                return False
            prompt.close()
        auto = shortcut and getattr(self, 'wallet_auto_transfer', False)
        def approve(quote):
            # Queue a new scene-guarded task. Wallet.apply rechecks all amounts.
            if not self.queue_management(lambda manager: manager.wallet.apply(quote), finish, writing=True, money=True):
                finish(WorkshopUnavailable('钱袋正忙，本次未转存，请稍后重试。'))
        def choose(manager):
            target = 'normal' if manager.wallet.observed() == mode else mode
            quote = manager.wallet.preview(target)
            if quote.deposits:
                if not auto:
                    return quote
                from v5_wallet_prompt import current
                if not current(self, quote) or not self.wallet_auto_transfer:
                    raise WorkshopUnavailable('游戏窗口或设置已变化，本次未转存。')
            return manager.wallet.apply(quote)
        def finish(outcome):
            from software_sound import play_ui
            if isinstance(outcome, Exception):
                self.log(str(outcome))
                self.overlay.notify_workshop(str(outcome), False)
                if audible:play_ui(self,'error')
            elif isinstance(outcome, tuple):
                data, message = outcome
                self.paint_wallet_mode(data['mode'])
                self.log(message)
                self.overlay.notify_workshop(message, True)
                if audible:play_ui(self,'disable' if data['mode']=='normal' else 'enable')
            elif shortcut:
                from v5_wallet_prompt import WalletPrompt
                WalletPrompt(self, outcome, lambda: approve(outcome)).show()
            else:
                self.open_management('wallet', wallet_quote=outcome)
        return self.queue_management(choose, finish, writing=True, money=True)

    def tick_management(self):
        manager = getattr(self.hooker, '_island_management', None)
        now = time.monotonic()
        if (manager is None or not manager.active() or manager.future is not None
                or now < manager.due or getattr(self, '_capacity_preparing', False)
                or getattr(self, '_memory_sampling_paused', False)):
            return
        manager.due = now + manager.cadence()
        def run():
            with self.hooker._workshop_lock:
                manager.step()
        def finish(outcome):
            manager.future = None
            if isinstance(outcome, Exception) and str(outcome) != getattr(manager, 'last_error', ''):
                manager.last_error = str(outcome)
                self.log(str(outcome))
        manager.future = self._workshop_executor.submit(run)
        self._workshop_jobs.append((manager.future, finish))
