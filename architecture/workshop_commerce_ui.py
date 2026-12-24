"""On-demand shop and wallet workbench."""
import time
import cwmodel as tk
import workshop_undo

from crownwatch_ui.detail_widgets import Flow, watch
from crownwatch_ui.dialogs import assets
from crownwatch_ui.layout import AMBER, GOLD, GREEN, MUTED, bind_wrap, text
from crownwatch_ui.workshop_widgets import (Catalogue, Meter, Quantity, compact_action, editor_columns,
                                            generation, operation_busy, set_enabled, tabs)
from standalone_runtime import memory_allowed
from ui_language import tr
from workshop_commerce import WALLET_LABELS, apply_wallet, inspect_wallet, shop_step, wallet_target
from workshop_runtime import WorkshopUnavailable, bind_scene_task


class CommerceWorkbench:
    def build_commerce_workbench(self, parent):
        assets(parent)
        row = tk.Frame(parent, bg=parent.cget('bg'))
        row.pack(fill='x', padx=14, pady=(0, 6))
        panel = tk.Frame(parent, bg=parent.cget('bg'))
        self._trade_panel = panel
        self._supply_timer = None
        self._supply_last = {}
        def toggle():
            if panel.winfo_manager():
                panel.pack_forget()
            else:
                panel.pack(fill='x', padx=14, pady=(0, 8), after=row)
                self.request_supply_read(trade=True)
        compact_action(row, '交易与撤单', toggle,
                       accent=GOLD, glyph='treasury').pack(side='left')
        self._trade_mode = tk.StringVar(panel, 'shop')
        self._trade_player = tk.StringVar(panel, '1')
        self._trade_amount = tk.StringVar(panel, '1')
        self._trade_op = tk.StringVar(panel, 'set')
        self._trade_caption = tk.StringVar(panel)
        self._trade_message = tk.StringVar(panel, '进入岛屿后读取当前店铺或钱袋。')
        self._trade_snapshot = None
        self._trade_rows = {}
        self._trade_busy = False
        self._trade_batch = None
        selector = tk.Frame(panel, bg=panel.cget('bg'))
        selector.pack(fill='x')
        selector.columnconfigure(0, weight=3)
        selector.columnconfigure(1, weight=1)
        modes = tk.Frame(selector, bg=selector.cget('bg'))
        modes.grid(row=0, column=0, sticky='ew')
        players = tk.Frame(selector, bg=selector.cget('bg'))
        players.grid(row=0, column=1, sticky='ew')
        tabs(modes, self._trade_mode, (('shop', '批量采购'), ('wallet', '钱袋编辑'), ('undo', '撤单与召回')))
        self._trade_player_buttons = tabs(players, self._trade_player, (('1', 'P1 君主'), ('2', 'P2 君主')))
        library, details = editor_columns(panel)
        self._trade_list = Catalogue(library, self.select_commerce_row, rows=4, detail_width=92)
        self._trade_list.pack(fill='x', padx=6, pady=6)
        top = tk.Frame(details, bg=details.cget('bg'))
        top.pack(fill='x')
        text(top, '', size=17, bold=True, textvariable=self._trade_caption).pack(side='left', fill='x', expand=True)
        self._trade_refresh = compact_action(top, '读取当前状态', self.refresh_commerce, glyph='cycle')
        self._trade_refresh.pack(side='right')
        self._trade_meter = Meter(details)
        self._trade_meter.pack(fill='x', pady=(3, 4))
        self._trade_ops = tk.Frame(details, bg=details.cget('bg'))
        tabs(self._trade_ops, self._trade_op, (('set', '设为'), ('add', '增加'), ('remove', '扣除')))
        controls = Flow(details, gap=5, refresh_on_text_change=True)
        controls.pack(fill='x', pady=(4, 0))
        self._trade_quantity = Quantity(controls, self._trade_amount, 1024)
        self._trade_quantity.minimum = 0
        controls.add(self._trade_quantity)
        self._trade_apply = compact_action(controls, '应用', self.submit_commerce, accent=GOLD)
        controls.add(self._trade_apply)
        controls.add(compact_action(controls, '买满', self.fill_commerce))
        self._trade_fill = controls.controls[-1]
        self._trade_add = compact_action(controls, '加入清单', self.add_commerce)
        controls.add(self._trade_add)
        controls.add(compact_action(controls, '停止剩余采购', self.stop_commerce, glyph='pause'))
        self._trade_stop = controls.controls[-1]
        feedback = text(details, '', textvariable=self._trade_message, justify='left', fg=MUTED, size=13)
        feedback.pack(fill='x', pady=(6, 0))
        bind_wrap(feedback, details, 0)
        self._trade_feedback = feedback
        self._trade_controls = controls
        self._trade_control_options = tuple(controls.controls)
        self._trade_confirm = None
        panel.bind('<Unmap>', lambda event: self.select_commerce_row()
                   if event.widget == panel and self._trade_confirm is not None else None, add='+')
        self._trade_cart = {}
        self._trade_cart_area = tk.Frame(details, bg=details.cget('bg'))
        self._trade_cart_text = tk.StringVar(panel)
        summary = text(self._trade_cart_area, '', textvariable=self._trade_cart_text,
                       justify='left', fg=MUTED, size=13)
        summary.pack(fill='x')
        bind_wrap(summary, self._trade_cart_area, 0)
        cart_actions = Flow(self._trade_cart_area, gap=4)
        cart_actions.pack(fill='x')
        self._trade_buy_cart = compact_action(cart_actions, '购买清单', self.submit_commerce_cart, accent=GOLD)
        self._trade_clear_cart = compact_action(cart_actions, '清空清单', self.clear_commerce_cart)
        cart_actions.add(self._trade_buy_cart)
        cart_actions.add(self._trade_clear_cart)
        selection = self._trade_mode.get(), self._trade_player.get()
        def change_trade(*_):
            nonlocal selection
            target = self._trade_mode.get(), self._trade_player.get()
            if target != selection:
                selection = target
                self.clear_commerce()
            self.request_supply_read(trade=True)
        for variable in (self._trade_mode, self._trade_player):
            watch(variable, panel, change_trade)
        for variable in (self._trade_amount, self._trade_op):
            watch(variable, panel, self.paint_commerce)
        self.paint_commerce()

    def request_supply_read(self, *, trade=False):
        """One read on entry or selection. Never refresh a cart, quote or batch in use."""
        if not getattr(self.root, '_web_controller', False) or getattr(self, '_web_sample', False):
            return
        trade = trade or bool(self._trade_panel.winfo_manager())
        if self._supply_timer is not None:
            self.root.after_cancel(self._supply_timer)
        stamp = generation(self.hooker)
        def read(retry=True):
            self._supply_timer = None
            ui = self._crownwatch_ui
            if (ui.active != 'general' or not ui.page or not ui.page.sections.get('supply', {}).get('opened')
                    or not self._web_dashboard_visible()
                    or not self.hooker.h_process or not memory_allowed(self) or stamp != generation(self.hooker)
                    or trade and (not self._trade_panel.winfo_manager() or self._trade_cart or
                                  self._trade_confirm or self._trade_batch)):
                return
            if (not getattr(self,'_protected_scene_was_ready',False) or self._trade_busy
                    or getattr(self,'_basic_refreshing',False) or operation_busy(self)):
                if retry:
                    self._supply_timer = self.root.after(420, lambda: read(False))
                return
            key = (stamp, self._trade_mode.get(), self._trade_player.get()) if trade else (stamp,self.basic_player_number())
            previous, when = self._supply_last.get(trade, (None,0.))
            now = time.monotonic()
            if previous == key and now-when < 3 and (not trade or self._trade_snapshot is not None):
                return
            self._supply_last[trade] = key, now
            if trade:
                self.refresh_commerce()
            else:
                self.refresh_basic_status()
        self._supply_timer = self.root.after(165, read)

    def commerce_note(self, message, color=MUTED):
        self._trade_message.set(message)
        self._trade_feedback.configure(fg=color)

    def clear_commerce(self, *_):
        self.stop_commerce()
        self._trade_snapshot = None
        self._trade_cart.clear()
        self._trade_confirm = None
        self._trade_rows = {}
        self._trade_list.set_rows((), empty='请先读取当前状态', compact=True)
        self.paint_commerce()

    def select_commerce_row(self):
        self._trade_confirm = None
        self.paint_commerce()

    def paint_commerce(self, *_):
        mode = self._trade_mode.get()
        wallet = mode == 'wallet'
        key = self._trade_list.selected()
        selected = self._trade_rows.get(key)
        busy = self._trade_busy or self._trade_batch is not None
        for player_button in self._trade_player_buttons.values():
            set_enabled(player_button, not busy)
        if wallet and not self._trade_ops.winfo_manager():
            self._trade_ops.pack(fill='x', before=self._trade_controls)
        elif not wallet:
            self._trade_ops.pack_forget()
        self._trade_fill.configure(state='normal' if not busy and mode == 'shop' and selected
                                   and selected['maximum'] > selected['stock'] else 'disabled')
        set_enabled(self._trade_stop, self._trade_batch is not None and not self._trade_batch['stop'])
        set_enabled(self._trade_refresh, not busy)
        self._trade_quantity.minimum = 0 if wallet else 1
        self._trade_quantity.enable(not busy and selected is not None and mode != 'undo')
        self._trade_apply.configure(text='应用余额' if wallet else
                                    '确认操作' if mode == 'undo' and selected is not None and selected == self._trade_confirm
                                    else '查看撤回' if mode == 'undo' else '购买所选')
        valid = False
        amount = self._trade_quantity.number()
        progress = ()
        caption = '请选择钱袋货币' if wallet else '请选择撤回对象' if mode == 'undo' else '请选择店铺'
        if selected is not None and self._trade_snapshot is not None:
            if wallet:
                quote = self._trade_snapshot
                caption = f'{selected}  {quote.amounts[int(key)]} / {quote.capacity}'
                progress = ((sum(quote.amounts) / quote.capacity, GOLD),)
                try:
                    target = wallet_target(quote, int(key), self._trade_op.get(), amount)
                    caption += f'  →  {target}'
                    valid = True
                except WorkshopUnavailable:
                    pass
            elif mode == 'undo':
                if selected.kind == 'knight':
                    direction = tr('左侧防线' if selected.side < 0 else '右侧防线')
                    effect = f'{direction} · {len(selected.squad)} {tr("名随队弓手")}'
                elif selected.refund and selected.refund.amount:
                    effect = f'P{selected.refund.number} · {tr("退回")} {selected.refund.amount} {tr("金币")}'
                else:
                    effect = tr('仅撤单')
                caption = f'{tr(selected.action)} · {effect}'
                valid = True
            else:
                slots = selected['maximum'] - selected['stock']
                caption = f"{selected['name']} · {selected['stock']}/{selected['maximum']}"
                if selected['maximum'] > 0:
                    progress = ((selected['stock'] / selected['maximum'], GREEN),)
                if amount is not None:
                    cost = 0 if self._trade_snapshot['free'] else selected['price'] * amount
                    caption += f' · {cost} 金币'
                    valid = 1 <= amount <= slots
        self._trade_caption.set(caption)
        self._trade_meter.show(*progress)
        set_enabled(self._trade_apply, valid and not busy)
        set_enabled(self._trade_add, valid and not busy and mode == 'shop')
        controls = self._trade_controls
        if mode == 'undo':
            shown = [self._trade_apply]
        elif wallet:
            shown = [self._trade_quantity, self._trade_apply]
        else:
            shown = [widget for widget in self._trade_control_options
                     if widget != self._trade_stop or self._trade_batch]
        if controls.controls != shown:
            for widget in controls.controls:
                if widget not in shown:
                    widget.place_forget()
                    controls._placements.pop(widget, None)
            controls.controls = shown
            controls.last_layout = None
            controls.layout()
        if mode == 'shop' and self._trade_cart:
            cost = 0 if self._trade_snapshot['free'] else sum(row['price'] * qty for row,qty in self._trade_cart.values())
            self._trade_cart_text.set('，'.join(f"{row['name']} × {qty}" for row,qty in self._trade_cart.values())
                + f' · 预计 {cost} 金币')
            if not self._trade_cart_area.winfo_manager():
                self._trade_cart_area.pack(fill='x', pady=(4, 0), before=self._trade_feedback)
            set_enabled(self._trade_buy_cart, not busy)
            set_enabled(self._trade_clear_cart, not busy)
        else:
            self._trade_cart_area.pack_forget()

    def enqueue_commerce(self, operation, finish, *, scene=True):
        if self._trade_busy:
            return False
        self._trade_busy = True
        self.paint_commerce()

        def done(result):
            self._trade_busy = False
            finish(result)
            self.paint_commerce()

        try:
            job = self._workshop_executor.submit(bind_scene_task(self.hooker, operation) if scene else operation)
        except RuntimeError as error:
            self._trade_busy = False
            self.commerce_note(str(error), AMBER)
            self.paint_commerce()
            return False
        self._workshop_jobs.append((job, done))
        return True

    def refresh_commerce(self):
        if not memory_allowed(self) or not self.hooker.h_process or operation_busy(self):
            self.commerce_note('请进入可操控的岛屿，并等前一项操作结束。', AMBER)
            return
        mode, player = self._trade_mode.get(), self._trade_player.get()
        self.commerce_note('正在读取…', GOLD)
        service = self.basic_service()
        expected = generation(self.hooker)

        def read():
            if mode == 'wallet':
                return inspect_wallet(service, int(player))
            if mode == 'undo':
                return workshop_undo.snapshot(service)
            state = service.inspect(int(player))
            return {**state, 'generation': expected, 'free': bool(service.game.core.Core_GetCheat(2))}

        def finish(result):
            if (mode, player, expected) != (self._trade_mode.get(), self._trade_player.get(), generation(self.hooker)):
                return
            if isinstance(result, Exception):
                self.clear_commerce()
                self.commerce_note(str(result), AMBER)
                return
            self._trade_snapshot = result
            self._trade_cart.clear()
            if mode == 'wallet':
                self._trade_rows = {str(key):tr(WALLET_LABELS[key]) for key in result.currencies}
                rows = ((key, name, str(result.amounts[int(key)]), 'treasury', GOLD)
                        for key, name in self._trade_rows.items())
            elif mode == 'undo':
                self._trade_rows = {str(item.obj):item for item in result[1]}
                rows = ((key, item.label, f'{item.x:+.1f}',
                         {'tree':'tree','rack':'forge','knight':'guard'}[item.kind], GOLD)
                        for key,item in self._trade_rows.items())
            else:
                self._trade_rows = {str(shop['key']):shop for shop in result['shops'] if shop['currency'] == 0}
                rows = ((key, shop['name'], f"{shop['stock']}/{shop['maximum']} · {shop['x']:+.0f}",
                         'forge', GOLD) for key, shop in self._trade_rows.items())
            self._trade_list.set_rows(rows, self._trade_list.selected(),
                                      empty='本岛暂无可撤回对象' if mode == 'undo' else '本岛暂无可用店铺', compact=True)
            if mode == 'wallet' and result.pending:
                self.commerce_note('上一笔余额修改待确认，请保持游戏运行后刷新。', AMBER)
            else:
                self.commerce_note('已读取当前岛屿状态。', GREEN)

        self.enqueue_commerce(read, finish)

    def fill_commerce(self):
        shop = self._trade_rows.get(self._trade_list.selected())
        if self._trade_mode.get() == 'shop' and shop:
            self._trade_amount.set(str(shop['maximum'] - shop['stock']))

    def add_commerce(self):
        key = self._trade_list.selected()
        shop = self._trade_rows.get(key)
        amount = self._trade_quantity.number()
        if self._trade_mode.get() != 'shop' or not shop or amount is None or self._trade_batch or self._trade_busy:
            return
        previous = self._trade_cart.get(key, (shop, 0))[1]
        if not 1 <= previous+amount <= shop['maximum']-shop['stock']:
            self.commerce_note('数量大于该货架剩余空位。', AMBER)
            return
        self._trade_cart[key] = shop, previous+amount
        self.paint_commerce()

    def clear_commerce_cart(self):
        self._trade_cart.clear()
        self.paint_commerce()

    def submit_commerce_cart(self):
        if self._trade_cart:
            self.begin_commerce_purchase(tuple(self._trade_cart.values()))

    def submit_commerce(self):
        if (not memory_allowed(self) or operation_busy(self) or self._trade_busy or self._trade_batch):
            return
        key = self._trade_list.selected()
        selected = self._trade_rows.get(key)
        amount = self._trade_quantity.number()
        quote = self._trade_snapshot
        mode = self._trade_mode.get()
        if quote is None or selected is None or (mode != 'undo' and amount is None):
            return
        service = self.basic_service()
        number = int(self._trade_player.get())
        if mode == 'undo':
            if self._trade_confirm != selected:
                self._trade_confirm = selected
                self.commerce_note(f'对 X {selected.x:+.1f} 的{selected.label}执行「{selected.action}」？', AMBER)
                self.paint_commerce()
                return
            self._workshop_pending.add('ORDER_UNDO')
            def finish_undo(result):
                self._workshop_pending.discard('ORDER_UNDO')
                self.clear_commerce()
                self.commerce_note(str(result), AMBER if isinstance(result, Exception) else GREEN)
            if not self.enqueue_commerce(lambda: workshop_undo.apply(service, selected, quote[0]), finish_undo):
                self._workshop_pending.discard('ORDER_UNDO')
            return
        if mode == 'wallet':
            op = self._trade_op.get()
            self._workshop_pending.add('WALLET_EDIT')

            def finish(result):
                self._workshop_pending.discard('WALLET_EDIT')
                self.clear_commerce()
                if isinstance(result, Exception):
                    self.commerce_note(str(result), AMBER)
                else:
                    self.commerce_note(f'{selected}  {result[0]} → {result[1]}', GREEN)

            if not self.enqueue_commerce(lambda: apply_wallet(service, number, quote, int(key), op, amount), finish):
                self._workshop_pending.discard('WALLET_EDIT')
            return
        if not 1 <= amount <= selected['maximum'] - selected['stock']:
            return
        self.begin_commerce_purchase(((selected, amount),))

    def begin_commerce_purchase(self, orders):
        if (not memory_allowed(self) or self._trade_mode.get() != 'shop' or self._trade_snapshot is None
                or operation_busy(self) or self._trade_busy or self._trade_batch):
            return
        self._trade_batch = dict(orders=orders, index=0, current=0,
                                 number=int(self._trade_player.get()), quote=self._trade_snapshot,
                                 total=sum(qty for _, qty in orders), done=0, spent=0, stop=False,
                                 coins=self._trade_snapshot['coins'])
        self.set_commerce_busy(True)
        self.advance_commerce()

    def advance_commerce(self, *, pending=False):
        batch = self._trade_batch
        if batch is None:
            return
        current = generation(self.hooker)
        expected = batch['quote']['generation']
        if current[:2] != expected[:2] or (not pending and current != expected):
            self.end_commerce('岛屿或连接已变化，已停止剩余采购。', AMBER)
            return
        if current != expected:
            batch['stop'] = True
        service = self.basic_service()
        if pending:
            operation = service.resolve_pending
        else:
            if batch['stop'] or batch['done'] == batch['total']:
                self.end_commerce('已停止剩余采购。' if batch['stop'] else '已完成。')
                return
            shop, _ = batch['orders'][batch['index']]
            purchased = batch['current']
            expected_coins = batch['coins']
            operation = lambda: shop_step(service, batch['number'], batch['quote'], shop, purchased, expected_coins)
        self.commerce_note(f"正在采购 {batch['done']} / {batch['total']}…", GOLD)
        if not self.enqueue_commerce(operation, self.finish_commerce_step, scene=not pending):
            self.end_commerce('请求未提交。', AMBER)

    def finish_commerce_step(self, result):
        if self._trade_batch is None:
            return
        if isinstance(result, Exception):
            self.end_commerce(str(result), AMBER)
        elif result is None or not result['status']:
            if result is not None and not result['token']:
                self.end_commerce('游戏未接收本笔订单。', AMBER)
            else:
                self.root.after(250, lambda: self.advance_commerce(pending=True))
        else:
            batch = self._trade_batch
            shop, _ = batch['orders'][batch['index']]
            price = 0 if result['free'] else shop['price']
            if (result['status'] != 1 or min(result['before'], result['after']) < 0
                    or result['before'] - result['after'] != price):
                self.end_commerce('最后一笔金额未确认，未计入合计。请刷新库存与余额，勿重复购买。', AMBER)
                return
            batch['spent'] += price
            if result.get('rack_confirmed') is False:
                self.end_commerce('最后一笔已结算，未确认上架。请检查库存和领用情况，勿重复购买。', AMBER)
                return
            batch['done'] += 1
            batch['current'] += 1
            if batch['current'] == batch['orders'][batch['index']][1]:
                batch['index'] += 1
                batch['current'] = 0
            if result['before'] != batch['coins'] or bool(result['free']) != batch['quote']['free']:
                self.end_commerce('结算期间的余额或免费状态已变化，已停止剩余采购。', AMBER)
            else:
                batch['coins'] = result['after']
                self.root.after(35, self.advance_commerce)

    def stop_commerce(self):
        if self._trade_batch:
            self._trade_batch['stop'] = True
            self.paint_commerce()

    def end_commerce(self, message, color=GREEN):
        batch = self._trade_batch
        self._trade_batch = None
        self.set_commerce_busy(False)
        self.clear_commerce()
        self.commerce_note(f"已确认 {batch['done']} / {batch['total']} 件 · 扣款 {batch['spent']} 金币。{message}", color)
