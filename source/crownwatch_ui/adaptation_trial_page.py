"""Live rehearsal controls and separate history."""
from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.parse import urlsplit

from game_adaptation_live_trial import LIVE_CASES, PURPOSES, live_history, run_live_trial
from ui_language import tr
from .detail_widgets import Flow
from .layout import BLUE, GOLD, GREEN, INK, INSET, LINE, MUTED, bind_wrap, face
from .modal_shell import Panel, action, choice, text


OUTCOME_LABELS = {'matched': '校验通过', 'candidate_rejected': '校验未通过',
                  'api_failed': 'AI 请求失败', 'check_failed': '本机检查失败', 'reviewed': '等待完整规则',
                  'running': '上次实测未完成'}
ENTRY_LABELS = {'match': '本机确认', 'missing': '没有找到', 'rejected': '与本机结果不符'}


def line(parent, caption='', **options):
    label = text(parent, caption, justify='left', size=13, **options)
    bind_wrap(label, parent, 4)
    label.pack(fill='x', pady=(0, 5))
    return label


class LiveTrialPage:
    def __init__(self, tool, parent):
        self.tool = tool
        self.history = live_history(tool.data)
        self.rows = []

        action(parent, '返回示例', lambda: tool.show('exercise'), accent=BLUE).pack(anchor='w', pady=(0, 7))
        panel = Panel(parent, 'AI 联网实测', GOLD, 'search')
        panel.pack(fill='x')
        line(panel.content, '用已适配的游戏检查三个接口。实测规则和记录单独保存。', fg=MUTED)
        self.case = tk.StringVar(tool.top, LIVE_CASES['complete'])
        self.cases = choice(panel.content, self.case, tuple(LIVE_CASES.values()), width=26, accent=BLUE)
        self.cases._software_text_scale_limit = 1.5
        self.cases.pack(anchor='w')
        controls = Flow(panel.content, gap=6, refresh_on_text_change=True)
        controls._software_text_scale_limit = 1.5
        controls.pack(fill='x', pady=(7, 0))
        self.run_button = tool.add_job_button(controls, '开始实测', self.start, accent=GOLD, primary=True)
        controls.add(self.run_button)
        controls.add(action(controls, 'API 设置', tool.open_settings, accent=BLUE))
        tool.message(panel.content, 'trial')

        results = Panel(parent, '实测记录', BLUE, 'book')
        results.pack(fill='x', pady=(9, 0))
        listing = tk.Frame(results.content, bg=INSET)
        listing.pack(fill='x')
        self.records = tk.Listbox(listing, height=2, width=1, font=face(13), bg=INSET, fg=INK,
                                  exportselection=False, highlightbackground=LINE, highlightcolor=BLUE,
                                  highlightthickness=1, bd=0, selectbackground='#344463', selectforeground=INK)
        bar = ttk.Scrollbar(listing, orient='vertical', command=self.records.yview, style='Crownwatch.Vertical.TScrollbar')
        bar.pack(side='right', fill='y')
        self.records.pack(side='left', fill='both', expand=True)
        self.records.configure(yscrollcommand=bar.set)
        self.records.bind('<<ListboxSelect>>', lambda _: self.paint_record())
        self.check_status = line(results.content, fg=GREEN, bold=True)
        self.check_detail = line(results.content, fg=INK)

    def start(self):
        tool = self.tool
        if tool.job is not None:
            return
        try:
            api = tool.api_access()
        except ValueError as error:
            tool.open_settings(str(error))
            return
        host = urlsplit(api['endpoint']).netloc
        message = tr('将向 {} 发送实测用的公开接口名称和说明。服务商可能收取 API 费用。').format(host)
        if not messagebox.askyesno(tr('AI 联网实测'), message, parent=tool.top):
            return
        case = next(key for key, value in LIVE_CASES.items() if value == self.case.get())
        directory = tool.directory.get().strip()
        provider = tool.provider.get()
        version = getattr(getattr(tool.owner, '_crownwatch_ui', None), 'version', 'Crownwatch')
        self.cases.configure(state='disabled')

        def work():
            return run_live_trial(tool.data, directory, case, approval_directory=tool.data, source_build=version,
                                  provider=provider, api=api)

        def done(value):
            record, _ = value
            self.cases.configure(state='normal')
            self.refresh(record['id'])

        tool.submit('trial', work, '正在查询接口并核对结果…', done,
                    failed=lambda: self.cases.configure(state='normal'))

    def refresh(self, select=None):
        old = self.records.curselection()
        if select is None and old and old[0] < len(self.rows):
            select = self.rows[old[0]]['id']
        self.rows, _ = self.history.page(size=20)
        self.rows = [row for row in self.rows if row.get('exercise_case') in LIVE_CASES]
        active = self.history.selected() or {}
        self.records.delete(0, tk.END)
        self.records.configure(height=max(2, min(4, len(self.rows))))
        selected = 0
        for index, row in enumerate(self.rows):
            when = datetime.fromisoformat(row['started_at']).astimezone().strftime('%m-%d %H:%M:%S')
            case = tr(LIVE_CASES[row['exercise_case']])
            verdict = tr(OUTCOME_LABELS.get(row['status'], '实测已结束'))
            used = ' · ' + tr('当前实测规则') if active.get('id') == row['id'] else ''
            self.records.insert(tk.END, f'  {when}  {case}  ·  {verdict}{used}')
            if row['id'] == select:
                selected = index
        if self.rows:
            self.records.selection_set(selected)
            self.records.see(selected)
        else:
            self.records.insert(tk.END, '  ' + tr('还没有实测记录'))
        self.paint_record()

    def paint_record(self):
        selection = self.records.curselection()
        record = self.rows[selection[0]] if selection and selection[0] < len(self.rows) else None
        if record is None:
            self.check_status.configure(text='')
            self.check_detail.configure(text='')
            return
        states = record.get('candidate_status') or {}
        count = sum(states.get(key) == 'match' for key in PURPOSES)
        active = (self.history.selected() or {}).get('id') == record['id']
        outcome = record['status']
        if active:
            status = '已自动启用这次的实测规则'
        elif outcome == 'matched':
            status = '这次本机校验通过'
        else:
            status = '之前的实测规则已保留'
        self.check_status.configure(text=status, fg=GREEN if outcome == 'matched' else GOLD)
        rows = []
        if states:
            rows.append(tr('本机确认 {} / {} 项').format(count, len(PURPOSES)))
            rows.extend(f'{tr(purpose)} · {tr(ENTRY_LABELS[states[key]])}'
                        for key, purpose in PURPOSES.items() if states.get(key) in ENTRY_LABELS)
        elif record.get('error'):
            rows.append(tr(record['error']))
        self.check_detail.configure(text='\n'.join(rows))
