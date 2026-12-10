"""On-demand diagnostics using the application's existing worker queue."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
import tkinter as tk
from crownwatch_ui.window_registry import new_page, show_page
from tkinter import ttk
import weakref
from pathlib import Path
import sys
import tkinter.font as tkfont
from datetime import datetime
from troubleshooting import capture_context, cached_scope, build_report, report_text
from ui_language import tr

BG = '#12131A'
SURFACE = '#1A1C29'
FIELD = '#25293B'
INK = '#E8E5DA'
MUTED = '#91A1B2'
GOLD = '#F5C86A'
COLORS = {'pass': '#77C99A', 'on': '#77C99A', 'fail': '#EE8583',
          'pending': GOLD, 'unknown': MUTED, 'off': MUTED, 'info': MUTED}
STATUS = {'pass': '通过', 'on': '开启', 'fail': '失败', 'pending': '待确认',
          'unknown': '未采集', 'off': '已关闭', 'info': '信息'}
SOURCES = {'run_diagnostics':'本次检测', 'core_status':'本次核心检测',
    'cached_integrity_ok':'启动检查', 'cached_signature':'启动检查', 'cached_fingerprint':'最近游戏指纹',
    'cached_runtime.feature_history':'最近功能观测', 'cached_workshop_states':'最近工坊观测',
    'cached_workshop_controls':'最近工坊观测', 'cached_campaign_options':'当前档案设置',
    'cached_restore_request':'当前恢复请求', 'cached_runtime.events':'最近运行记录',
    'cached_hud_options':'当前显示设置', 'cached_advisor_options':'当前情报设置',
    'ui_configuration':'当前界面设置', 'cached_runtime.measured_scans':'最近扫描统计',
    'cached_runtime.diagnostic_health':'最近采集记录', 'cached_runtime.currency_evidence':'最近资源回执',
    'cached_runtime.native_failures':'最近执行记录',
    'windows_current_version':'Windows 系统版本登记', 'windows_version_fallback':'Windows 系统版本接口',
    'current_process_token':'当前进程权限', 'defender_get_mp_computer_status':'Microsoft Defender 状态接口',
    'game_installation':'本机游戏安装目录', 'running_game_files':'正在运行的游戏文件',
    'game_files_next_to_software':'软件目录旁的游戏文件', 'steam_installation_files':'Steam 安装目录',
    'current_game_connection':'当前游戏连接状态', 'crownwatch_core_manifest':'核心组件文件校验',
    'temporary_write_test':'本机目录写入测试'}


def open_troubleshooting(owner, reason=None):
    existing = getattr(owner, '_troubleshooting_window', None)
    if existing and not existing.closed and existing.top.winfo_exists():
        show_page(existing.top)
        existing.set_reason(reason)
        return existing
    window = TroubleshootingWindow(owner, reason)
    owner._troubleshooting_window = window
    return window


class TroubleshootingWindow:
    def __init__(self, owner, reason=None):
        self.owner = owner
        self.report = None
        self.guide_target = None
        self.pending = False
        self.closed = False
        self.job = None
        self.filter = '需处理'
        self.row_widgets = []
        self.top = new_page(owner.root)
        self.top._initial_text_fit_done = True
        self.top.title('Crownwatch · 故障排查')
        self.top.configure(bg=BG)
        try:self.top.iconbitmap(str(Path(getattr(sys,'_MEIPASS',Path(__file__).parent))/'assets/crownwatch.ico'))
        except tk.TclError:pass
        width = min(820, self.top.winfo_screenwidth() - 40)
        height = min(780, self.top.winfo_screenheight() - 70)
        self.top.geometry(f'{width}x{height}')
        self.top.minsize(min(560, width), min(520, height))
        self.top.protocol('WM_DELETE_WINDOW', self.close)
        self.top.bind('<Destroy>', self._destroyed, add='+')
        self.top.bind('<MouseWheel>', self._wheel)
        self.top.bind('<Button-4>', self._wheel)
        self.top.bind('<Button-5>', self._wheel)
        from crownwatch_ui.report_pages import diagnostic
        diagnostic(self, reason)
        self.guide.configure(command=self.open_illustrated_guide)

    def set_reason(self, reason):
        self.reason.configure(text=str(reason or ''))
        if reason:self.reason.pack(fill='x',pady=(0,8),before=self.tabs) if hasattr(self,'tabs') else self.reason.pack(fill='x',pady=(0,8))
        else:self.reason.pack_forget()

    def label(self, parent, text, color=INK, size=9, bold=False):
        return tk.Label(parent, text=text, fg=color, bg=parent.cget('bg'), anchor='w', justify='left',
                        font=('Microsoft YaHei UI', size, 'bold' if bold else 'normal'))

    def button(self, parent, text, command):
        button = desktop_button(parent, text=text, command=command, bg=FIELD, fg=INK, activebackground=SURFACE,
                         activeforeground=GOLD, relief='flat', borderwidth=0, highlightthickness=0,
                         font=('Microsoft YaHei UI', 9), padx=8, pady=7, cursor='hand2')
        button.bind('<Configure>', lambda event:button.configure(wraplength=max(70,event.width-20)))
        return button

    def _fit(self, event):
        return None

    def _resize(self, event):
        self.canvas.itemconfigure(self.rows_id, width=event.width)
        for widget in self.row_widgets: widget.configure(wraplength=max(160, event.width - 32))

    def _wheel(self, event):
        # This toplevel binding must stop the main window's bind_all wheel handler.
        if str(event.widget).startswith(str(self.detail)):
            target = self.detail
        else:
            target = self.canvas
        delta = -1 if getattr(event, 'num', None) == 4 else 1 if getattr(event, 'num', None) == 5 else -int(event.delta / 120) or (-1 if event.delta > 0 else 1)
        target.yview_scroll(delta, 'units')
        return 'break'

    def refresh(self):
        if self.closed or self.pending: return
        try:
            context = capture_context(self.owner)
            prepare = getattr(self.owner, 'prepare_compatibility_probe', None)
            probe = prepare() if prepare else None
        except Exception as error:
            self.toast.configure(text=tr('检测失败：') + type(error).__name__, fg=COLORS['fail'])
            return
        self.pending = True
        self.buttons['重新检测'].configure(state='disabled')
        self.toast.configure(text='正在检测…', fg=GOLD)
        owner = self.owner
        reference = weakref.ref(self)

        def work():
            current = dict(context)
            if probe:
                current['compatibility'], fingerprint = probe()
                current['game_version'] = fingerprint.get('game_version') if fingerprint else None
            return build_report(owner.run_diagnostics(), current)

        def finish(result):
            window = reference()
            if window is None or window.closed: return
            window.pending = False
            window.job = None
            window.buttons['重新检测'].configure(state='normal')
            if cached_scope(owner) != context.get('scope'):
                window.report = None
                window.render()
                window.set_detail(tr('连接或地图已变化，请重新检测'))
                window.toast.configure(text='连接或地图已变化，请重新检测', fg=GOLD)
                return
            if isinstance(result, Exception):
                window.toast.configure(text=tr('检测失败：') + type(result).__name__, fg=COLORS['fail'])
                return
            window.report = result
            connection_title = next(row['title'] for row in result['items'] if row['id'] == 'connection')
            window.summary.configure(text=f"Crownwatch {result.get('version') or '—'}\n" +
                                     tr(connection_title) +
                                     ' · ' + (str(result.get('game_version')) if result.get('game_version') else tr('游戏版本未采集')))
            window.toast.configure(text=tr('检测完成') + ' · ' + tr(str(result['attention_count']) + ' 项需处理'),
                                   fg=GOLD if result['attention_count'] else COLORS['pass'])
            window.render()
        try:
            if probe:
                from compatibility_checks import submit_report
                task = submit_report(work)
            else:
                task = owner._workshop_executor.submit(work)
            self.job = (task, finish)
            owner._workshop_jobs.append(self.job)
        except Exception as error:
            finish(error)

    def select_filter(self, name):
        from crownwatch_ui.report_pages import diagnostic_filter
        return diagnostic_filter(self, name)

    def render(self):
        from crownwatch_ui.report_pages import diagnostic_rows
        return diagnostic_rows(self)

    def set_detail(self, text):
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        self.detail.insert('1.0', text)
        self.detail.configure(state='disabled')

    def show_detail(self, row):
        for button in self.row_widgets:
            button.configure(bg=FIELD if button._diagnostic_row_id == row['id'] else SURFACE)
        def translated_line(line):
            for prefix in ('最近失败：', '最近执行：', '最近失败时间：', '最近请求：'):
                if line.startswith(prefix): return tr(prefix) + tr(line[len(prefix):])
            if '；是否拦截待确认' in line:
                return line.replace('；是否拦截待确认', tr('；是否拦截待确认'))
            return tr(line)
        details = '\n'.join(translated_line(line) for line in str(row['detail']).splitlines())
        next_step = {'connection':'请启动游戏并进入地图', 'core':'在关于页查看游戏指纹与兼容性',
                     'build':'在关于页重新采集游戏指纹'}.get(row['id']) if row['status'] in ('pending','fail') and not row.get('advice') else None
        stamp=row.get('captured_at')
        if stamp:
            try:stamp=datetime.fromisoformat(stamp.replace('Z','+00:00')).astimezone().strftime('%m-%d %H:%M:%S')
            except (ValueError,TypeError,AttributeError):pass
        self.set_detail(f"{tr(row['title'])}\n{details}" + ('\n' + tr(next_step) if next_step else '') +
                        f"\n{tr('来源：')}{tr(SOURCES.get(row['source'],'最近运行记录'))}\n{tr('时间：')}{stamp or tr('未采集')}" +
                        ('\n\n' + tr('处理方法') + '\n' + '\n'.join(map(tr, row['advice'].splitlines())) if row.get('advice') else ''))
        self.repair.pack_forget()
        self.guide.pack_forget()
        key = row['id']
        topic = row.get('guide') or {'connection': 'compat-access', 'core': 'compat-game',
                                     'build': 'compat-game', 'security': 'compat-defender'}.get(key)
        if key.startswith('performance:') or key in ('hud:rate', 'hud:refresh_auto'):
            topic = 'usage-performance'
        elif row['category'] == 'HUD 与地图':
            topic = 'usage-map' if key.startswith(('hud:map_', 'hud:minimap')) else 'usage-hud'
        elif key.startswith('restore'):
            topic = 'usage-memory'
        elif key.startswith(('feature:wallet', 'feature:treasury', 'receipt:')):
            topic = 'usage-wallet'
        elif key.startswith(('feature:', 'setting:')):
            topic = 'usage-shortcuts'
        self.guide_target = None
        if topic:
            result = tr(row['title']) + ' · ' + tr(STATUS[row['status']])
            if details:
                result += '\n' + '\n'.join(details.splitlines()[:3])[:280]
            self.guide_target = (topic, result)
            self.guide.pack(side='right', padx=(8, 0))
        evidence = row.get('evidence') or {}
        can_restart = (key, row['status']) == ('privilege', 'info') or (
            key in ('connection', 'game_access') and evidence.get('access_denied') and evidence.get('trainer_elevated') is not True
        )
        if can_restart and hasattr(self.owner, 'restart_as_admin'):
            self.repair.pack(side='right')

    def open_illustrated_guide(self):
        if self.guide_target:
            from crownwatch_ui.compatibility_guide import open_guide
            return open_guide(self.top, *self.guide_target)

    def copy(self):
        if not self.report: return
        import os
        from feedback import redact
        store=getattr(self.owner,'feedback_store',None)
        private_paths=(getattr(self.owner,'game_folder',None),os.environ.get('USERPROFILE'),getattr(store,'directory',None))
        self.top.clipboard_clear()
        self.top.clipboard_append(redact(report_text(self.report),private_paths))
        self.toast.configure(text='报告已复制', fg=COLORS['pass'])

    def mark(self):
        diary = getattr(self.owner.hooker, '_runtime_diagnostics', None)
        if diary:
            try:
                result = diary.mark()
                self.toast.configure(text='现场已记录' if result.get('available') else '已记录 · 暂无有效游戏数据', fg=COLORS['pass'])
            except Exception:
                self.toast.configure(text='现场记录暂不可用', fg=GOLD)
        else: self.toast.configure(text='运行证据未采集', fg=MUTED)

    def feedback(self):
        launch = getattr(self.owner, 'open_feedback', None)
        if launch: launch()
        else: self.toast.configure(text='问题反馈入口尚未就绪', fg=GOLD)

    def _destroyed(self, event):
        if event.widget is self.top: self.close(destroy=False)

    def close(self, destroy=True):
        if self.closed: return
        self.closed = True
        if self.job:
            self.job[0].cancel()
            jobs = self.owner._workshop_jobs
            if self.job in jobs: jobs.remove(self.job)
            self.job = None
        if getattr(self.owner, '_troubleshooting_window', None) is self:
            self.owner._troubleshooting_window = None
        if destroy and self.top.winfo_exists(): self.top.destroy()
