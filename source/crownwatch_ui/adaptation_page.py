"""Check game compatibility and manage saved rules."""
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from urllib.parse import urlsplit

from game_adaptation import check_installation, run_adaptation, use_author_approval, verified_rule
from game_adaptation_catalog import FAMILIES, list_entries
from game_adaptation_chat import chat_key
from game_adaptation_discovery import discover_batch, discover_entry
from game_adaptation_exercises import CASES, run_exercise
from game_entry_evidence import CAMP_ENTRY, ENTRY_LABELS
from game_fingerprint import FingerprintCollector
from game_interface_status import BASE, HUD, ISSUES, STATUS, entry_dependencies, interface_rows, inventory_by_key
from game_update_check import API_PROVIDERS, api_endpoint, api_model
from installation_profile import data_directory
from ui_language import current_language, tr
from .adaptation_assistant import AdaptationAssistant
from .adaptation_interfaces import InterfaceList
from .adaptation_trial_page import LiveTrialPage
from .detail_widgets import Flow, watch
from .dialogs import checkbutton
from .layout import BLUE, GOLD, GREEN, INK, INSET, LINE, MUTED, RED, bind_wrap, face
from .modal_shell import Panel, ScrollArea, Shell, Tabs, action, choice, field, text
from .plugin_page import PluginPage
from .window_registry import child_page, hide_on_close


OUTCOMES = {
    'running': ('检查未完成', MUTED),
    'matched': ('找到适用规则', GREEN),
    'hud_only': ('HUD 可用 · 游戏修改待适配', GOLD),
    'partial_write': ('HUD 和部分单人功能可用', GOLD),
    'needs_review': ('暂无适用规则', GOLD),
    'reviewed': ('仍需完整规则', GOLD),
    'waiting_evidence': ('等待证据', GOLD),
    'api_failed': ('AI 查找失败', RED),
    'check_failed': ('检查失败', RED),
    'candidate_rejected': ('AI 结果未通过检查', GOLD),
    'cancelled': ('已取消', MUTED),
    'batch_checked': ('批量排查完成', GREEN),
}

DISCOVERY_PROGRESS = {'backup': '正在备份当前规则…', 'context': '正在读旧版资料…',
                      'exact': '正在比对完整代码…', 'relocations': '正在核对移动过的入口…',
                      'references': '正在找结构相近的线索…', 'model': '正在把检查结果交给 AI…',
                      'compare': '正在比对候选证据…', 'continue': '软件正在接着比对剩下的候选…',
                      'dependencies': '正在核对名称和公开接口…',
                      'check_build': '正在对照游戏文件和本机规则…',
                      'check_coverage': '正在逐类核对旧版入口…',
                      'batch_sources': '正在核对各项接口的依赖…',
                      'official': '正在检查官方规则…',
                      'validate': '正在核对找到的入口…', 'retry': '正在让 AI 重试上一步…'}
SEARCH_ROUTES = {'exact': '完整代码', 'relocations': '位置变化', 'references': '引用结构'}
SEARCH_SUMMARY = {
    'model_proposal': 'AI 提交了候选', 'local_proposal': '软件继续比对并提交了候选',
    'no_evidence': '现有对照中没有候选', 'ambiguous': '多处匹配，仍需人工核对',
    'review_only': '仅找到结构线索', 'limit': '达到本机查找范围',
    'cancelled': '用户停止了查找', 'service_error': 'AI 服务结束了查询',
    'waiting_evidence': '可用的检查已完成，仍在等待证据',
    'base_verified': '游戏文件通过了本机规则校验',
}
MODEL_SUMMARY = {'request_limit': '达到 AI 请求上限后由本机完成余下检查',
                 'time_limit': '达到 AI 等待时间后由本机完成余下检查',
                 'service_error': 'AI 服务中断后由本机完成余下检查',
                 'batch_service_error': 'API 未能继续，本项改由本机检查',
                 'no_candidates': '本机没有找到候选，这次未请求 AI'}

RESULT_NOTES = {
    'hud_only': '进入岛屿后可使用已适配的 HUD。游戏修改需要这版游戏的原生规则。',
    'partial_write': '进入单人地图后可使用已适配的功能。其余功能的状态可在接口总览查看。',
    'running': '可以重新检查游戏。',
    'needs_review': '可以用 AI 再查一次，也可以导入作者提供的规则文件。',
    'reviewed': 'AI 找到了一些线索。这个版本还需要一套完整规则才能使用。',
    'candidate_rejected': 'AI 给出的部分位置和游戏对不上。之前的规则已保留。',
    'api_failed': '检查 API 设置或网络后重试。',
    'check_failed': '确认游戏安装完整，并等 Steam 更新完成后再试。',
    'waiting_evidence': '这项还需要新的验证资料。',
}

# Use consistent wording for both existing and new history.
PLAIN_ERRORS = {
    '读取游戏安装文件失败': '无法读取游戏文件。请确认游戏安装完整。',
    '请选择含 KingdomTwoCrowns.exe 的游戏目录': '没找到游戏。请选择 KingdomTwoCrowns.exe 所在的文件夹。',
    '找不到需要检查的游戏文件。': '游戏文件不完整。可以在 Steam 中验证游戏文件。',
    '未能连接模型服务': '连不上 AI 服务。请检查网络后重试。',
    '连不上 AI 服务，请检查网络后再试。': '连不上 AI 服务。请检查网络后重试。',
    '密钥未通过认证': 'API 密钥无效，请核对后重试。',
    '当前密钥无权调用此模型': '这个 API 密钥没开通该模型。',
    '请求受限，请检查服务额度': '请求受限，请检查 API 账户的额度。',
    '请输入有效的 HTTPS 接口地址': '请填写服务商提供的接口地址，以 https:// 开头。',
    '接口必须使用 HTTPS，地址中请勿填写密钥或参数': '接口地址应以 https:// 开头。密钥请填在「API 密钥」里。',
    '请输入在服务商控制台开通的模型名称': '请填写你在 AI 服务平台开通的模型名称。',
    '规则文件格式无效': '打不开这份规则文件。请选作者提供的 JSON 文件。',
    '规则签名未通过验证': '无法确认文件来自作者。请重新下载规则文件。',
    '模型返回的结果没有通过本地校验': '软件无法使用这次 AI 返回的内容。',
    'AI 的回答无法使用。原来的规则还在。': '软件无法使用这次 AI 返回的内容。之前的规则已保留。',
    '这份规则和你装的游戏版本对不上。原来的规则还在。': '规则文件与安装的游戏版本不符。之前的规则已保留。',
    '这套规则和你装的游戏版本对不上': '这套规则不适用于当前安装的游戏版本。',
}


def result_title(record):
    return OUTCOMES.get(record.get('status'), ('结果未知', MUTED))


def result_note(record):
    status = record.get('status')
    if status in ('reviewed', 'candidate_rejected') and not record.get('investigation'):
        return RESULT_NOTES[status]
    reason = record.get('error', '')
    return PLAIN_ERRORS.get(reason, reason) or RESULT_NOTES.get(status, '')


def search_counts(record):
    log = record.get('investigation') or {}
    if batch := log.get('batch'):
        if 'items' in batch:
            return tr('本次排查 {} 项 · 已校验 {} 项 · 请求 AI {} 次').format(
                len(batch['items']), sum(result['status'] == 'matched' for result in batch['searches'].values()),
                log.get('requests', 0))
        return tr('逐项查找 {} 项 · 核对依赖 {} 项 · 请求 AI {} 次').format(
            len(batch['searches']), len(batch['sources']), log.get('requests', 0))
    summary = log.get('search') or {}
    if type(summary.get('checked_steps')) is int:
        return tr('已核对 {} 步 · 请求 AI {} 次').format(summary['checked_steps'], log.get('requests', 0))
    return ''


def search_receipt(record):
    log = record.get('investigation') or {}
    summary = log.get('search') or {}
    lines = []
    for family, comparison in log.get('base_comparison', {}).items():
        states = {'same': '相同', 'equivalent': '校验相符', 'changed': '已改变', 'unreadable': '未能读取'}
        parts = (('game_code', '游戏代码'), ('engine', '引擎'), ('metadata', '游戏数据表'))
        labels = [tr(label) + ' ' + tr(states[row]) for key, label in parts
                  if (row := comparison['components'].get(key)) in states]
        from game_compatibility import binding_profile
        version = (binding_profile(family) or {}).get('version') or family
        lines.append(f"{version} · " + ' / '.join(labels))
        if changed := comparison.get('changed_tables'):
            names = {'literals': '文字索引', 'literal_data': '文字内容', 'parameter_defaults': '参数默认值索引',
                     'field_defaults': '字段默认值索引', 'default_data': '默认值内容', 'types': '类型声明',
                     'fields': '字段声明', 'methods': '方法声明', 'parameters': '参数声明'}
            lines.append(tr('有变化的数据表') + ' · ' + ', '.join(tr(names.get(key, key)) for key in changed))
    if decision := log.get('base_decision'):
        lines.append(tr({'local': '已在本机核对旧规则。', 'api_failed': 'AI 未返回有效结果，已保留原规则。',
                         'declined': 'AI 未选出适用的旧规则。', 'invalid': 'AI 推荐的规则不在已验证名单内。',
                         'rejected': '本机校验未通过，已拒绝 AI 推荐的规则。',
                         'hud_research': 'AI 已继续查找新版的 HUD 数据声明。',
                         'nominated': 'AI 已推荐一套规则，是否启用以本机校验为准。'}.get(decision, decision)))
    if hud := log.get('hud_investigation'):
        sources = hud.get('sources', ())
        lines.append(tr('核对 HUD 类型和成员 {} 次，确认 {} 条声明。').format(hud['checked'], len(sources)))
        roles = {'scene': '地图与场景', 'camera': '相机与分屏', 'player': '君主', 'map': '岛屿导航'}
        for row in sources:
            lines.append(f"{tr(roles.get(row['role'], row['role']))} · {row['type']}.{row['member']}")
        if reason := {
            'lookup_failed': '本次未能完成 HUD 声明查询。',
            'unavailable': '游戏文件的 HUD 声明暂不可读。',
            'unreadable_reply': 'AI 的回复格式无法读取，已保留查到的内容。',
            'service_error': 'AI 服务中断，已保留查到的内容。',
            'request_limit': '已达到本次 AI 请求上限，已保留查到的内容。',
            'time_limit': '已达到本次查找时限，已保留查到的内容。',
        }.get(hud['state']):
            lines.append(tr(reason))
        if sources:
            lines.append(tr('以上是游戏文件中核实的声明，仍需验证实机读数。'))
    if batch := log.get('batch'):
        lines.append(search_counts(record))
        if 'items' in batch:
            lines.append(tr('查找入口 {} 项，核对工坊方法 {} 项，仅查依赖 {} 项，等待实机 {} 项').format(
                len(batch['searches']), len(batch.get('declarations', {})),
                sum(v == 'dependencies' for v in batch['items'].values()),
                sum(v == 'runtime_check' for v in batch['items'].values())))
        if batch.get('metadata_status') == 'unavailable':
            lines.append(tr('未读到游戏名称表，相关项目仍待确认。'))
        if batch.get('official_rule'):
            lines.append(tr(batch['official_rule']))
        if 'unconfirmed' in batch:
            lines.append(tr('还有 {} 项需要规则、验证资料或实机读数').format(batch['unconfirmed']))
        if batch.get('no_offline_check'):
            lines.append(tr('其中 {} 项暂无离线核对方法').format(len(batch['no_offline_check'])))
        entries = inventory_by_key()
        for key, result in batch['searches'].items():
            if key in entries:
                title, _ = result_title(result)
                outcome = '候选位置已找到' if result['position_found'] and result['status'] != 'matched' else title
                lines.append(f'{tr(entries[key].title)} · {tr(outcome)}')
    routes = []
    for row in summary.get('routes', ()):
        name = SEARCH_ROUTES.get(row.get('mode'))
        if not name:
            continue
        hits = row.get('hits')
        result = tr('{} 个候选').format(hits) if row.get('available') and type(hits) is int else tr('现有资料不足')
        if row.get('limited'):
            result += ' · ' + tr('达到范围上限')
        routes.append(f'{tr(name)} {result}')
    if routes:
        lines.append('  |  '.join(routes))
    if summary:
        requests = log.get('requests', 0)
        checked = summary.get('checked_candidates')
        count = tr('本次向 AI 请求 {} 次').format(requests)
        if not log.get('batch'):
            lines.append(f"{tr('比对了 {} 个候选').format(checked)}  ·  {count}" if type(checked) is int else count)
        protocol = {'responses': '工具会话', 'chat_fallback': '兼容会话', 'chat': '兼容会话',
                    'local': '本地检查'}.get(summary.get('protocol'))
        if protocol:
            mode = '深度查找' if summary.get('deep') else '快速查找'
            lines.append(f"{tr(mode)}  ·  {tr(protocol)}")
        dependencies = summary.get('dependencies') or {}
        metadata = dependencies.get('metadata') or {}
        if metadata.get('status') == 'checked':
            lines.append(tr('名称已找到 {} 项，未找到 {} 项').format(len(metadata['present']), len(metadata['missing'])))
            if metadata['missing']:
                lines.append(tr('未找到的名称 {}').format('、'.join(metadata['missing'])))
        elif metadata.get('status') == 'unavailable':
            lines.append(tr('名称表暂时无法读取'))
        export_states = tuple((dependencies.get('exports') or {}).values())
        if export_states:
            lines.append(tr('公开接口找到 {} 项，未找到 {} 项，未确认 {} 项').format(
                export_states.count(True), export_states.count(False), export_states.count(None)))
        rule_checks = summary.get('rule_checks') or {}
        if build := rule_checks.get('build'):
            comparisons = build['reference_matches']
            lines.append(tr('游戏文件对照 · {} 项一致，{} 项不同，{} 项未确认').format(
                comparisons.count(True), comparisons.count(False), comparisons.count(None)))
        if coverage := rule_checks.get('coverage'):
            lines.append(tr('旧版入口核对 {} 项 · 原位置 {} · 位置变动 {} · 待核对 {}').format(
                coverage['checked'], coverage['same'], coverage['moved'], coverage['ambiguous'] + coverage['unconfirmed']))
        for states, key in ((MODEL_SUMMARY, 'model_end'), (SEARCH_SUMMARY, 'end')):
            if summary.get(key) in states:
                lines.append(tr(states[summary[key]]))
        if model_error := summary.get('model_error'):
            lines.append(tr(PLAIN_ERRORS.get(model_error, model_error)))
    return lines


def rule_name(rule):
    if not isinstance(rule, dict):
        return ''
    family = (rule.get('interfaces') or {}).get('family', '')
    entry = (rule.get('entry_rule') or {}).get('entry')
    if entry in ENTRY_LABELS:
        return tr(ENTRY_LABELS[entry]) + ' · ' + tr('已校验的规则')
    return FAMILIES.get(family, family)


def display_time(record):
    try:
        return datetime.fromisoformat(record['started_at']).astimezone().strftime('%m-%d %H:%M:%S')
    except (KeyError, ValueError, TypeError):
        return '—'


def copy_label(parent, value='', *, variable=None, size=13, fg=MUTED, bold=False):
    options = {} if variable is None else {'textvariable': variable}
    label = text(parent, value, fg=fg, size=size, bold=bold, justify='left', **options)
    bind_wrap(label, parent, 5)
    return label


def button_row(parent):
    row = Flow(parent, gap=6, refresh_on_text_change=True)
    row._software_text_scale_limit = 1.5
    return row


def selection_list(parent, height):
    table = tk.Frame(parent, bg=INSET)
    table.pack(fill='x')
    listing = tk.Listbox(table, height=height, width=1, font=face(13), bg=INSET, fg=INK,
                         selectbackground='#344463', selectforeground=INK, borderwidth=0,
                         highlightthickness=1, highlightbackground=LINE, highlightcolor=BLUE,
                         exportselection=False)
    scrollbar = ttk.Scrollbar(table, orient='vertical', command=listing.yview, style='Crownwatch.Vertical.TScrollbar')
    scrollbar.pack(side='right', fill='y')
    listing.pack(side='left', fill='both', expand=True)
    listing.configure(yscrollcommand=scrollbar.set)
    return listing


def open_adaptation(owner, game_directory=None):
    existing = child_page(owner.root, 'game_adaptation')
    if existing is not None:
        return existing
    top = child_page(owner.root, 'game_adaptation', create=True)
    top._adaptation_page = AdaptationPage(top, owner, game_directory)
    return top


class AdaptationPage:
    def __init__(self, top, owner, game_directory):
        self.top, self.owner = top, owner
        self.history = owner.hooker.adaptation_history
        self.data = data_directory()
        self.cache = self.data / 'game-adaptation' / 'checks'
        self.pending = Queue()
        self.discovery_updates = Queue()
        self.job = None
        self.finished = None
        self.repair_cancel = None
        self.repair_after_settings = None
        self.repair_permission = None
        self.view = None
        self.exercise_return = 'check'
        self.settings_return = 'assistant'
        self.history_page = 0
        self.records = []
        self.latest = None
        self.inventory_record = None
        self.inventory_by_folder = {}
        self.checked_here = False
        self.checked_with_ai = False
        self.example = None
        self.directory = tk.StringVar(top, value=str(game_directory or ''))
        if not game_directory and (Path(owner.game_folder) / 'KingdomTwoCrowns.exe').is_file():
            self.directory.set(str(owner.game_folder))
        self.messages = {name: tk.StringVar(top)
                         for name in ('check', 'history', 'assistant', 'settings', 'interfaces', 'exercise', 'plugins', 'trial')}
        self.job_buttons = []
        self.language = current_language()

        top.title('Crownwatch · 游戏适配')
        top.geometry(f'{min(810, top.winfo_screenwidth()-50)}x{min(720, top.winfo_screenheight()-70)}')
        top.minsize(min(540, top.winfo_screenwidth()-40), min(410, top.winfo_screenheight()-60))
        shell = Shell(top, '游戏适配', BLUE, 'controls', compact=True)
        shell.mast._software_text_scale_limit = 1.5
        tabs = (('interfaces', '接口总览', 'bars'), ('check', '检查游戏', 'search'),
                ('history', '历史记录', 'cycle'), ('assistant', 'AI 助手', 'book'))
        self.tabs = Tabs(shell.body, tabs, self.select_tab, BLUE, refresh_on_text_change=True)
        self.tabs._software_text_scale_limit = 1.35
        self.tabs.pack(fill='x', pady=(0, 9))
        self.pages = {name: ScrollArea(shell.body, accent=BLUE) for name in self.messages if name != 'assistant'}
        self.views = {name: page.host for name, page in self.pages.items()}
        for host in self.views.values():
            host.pack_forget()
        self.views['assistant'] = tk.Frame(shell.body, bg=shell.body.cget('bg'))

        self.build_check(self.pages['check'].body)
        self.build_history(self.pages['history'].body)
        self.build_settings(self.pages['settings'].body)
        self.interfaces = InterfaceList(self, self.pages['interfaces'].body)
        self.build_exercise(self.pages['exercise'].body)
        self.live_trial = LiveTrialPage(self, self.pages['trial'].body)
        self.plugins = PluginPage(self, self.pages['plugins'].body)
        self.assistant = AdaptationAssistant(self, self.views['assistant'])

        shell.footer._software_text_scale_limit = 1.35
        hide = hide_on_close(top)

        def close():
            self.key.set('')
            self.repair_permission = None
            self.repair_after_settings = None
            return hide()

        self.close = close

        action(shell.actions, '关闭', close).pack(side='right', padx=(8, 0))
        footer_links = button_row(shell.actions)
        footer_links.pack(side='left', fill='x', expand=True)
        self.help_button = action(footer_links, '使用说明', self.open_help, accent=GOLD, symbol='book')
        self.practice_button = action(footer_links, '试一试', self.open_exercise, accent=BLUE, symbol='spark')
        footer_links.add(self.help_button)
        footer_links.add(self.practice_button)
        top.protocol('WM_DELETE_WINDOW', close)
        top.bind('<Escape>', lambda _: self.escape())
        top.bind('<Map>', self.inventory_visible, add='+')
        top.bind('<Unmap>', self.inventory_hidden, add='+')
        top.bind('<Destroy>', self.cleanup, add='+')

        self.refresh_history()
        self.latest = self.records[0] if self.records else None
        for record in reversed(self.records):
            self.remember_inspection(record)
        self.refresh_result()
        self.directory.trace_add('write', self.directory_changed)
        self.show('interfaces')
        # Called by the existing language adapter after updating child labels.
        shell.body.request_text_layout = self.refresh_language

    def add_job_button(self, parent, label, command, **options):
        button = action(parent, label, command, **options)
        self.job_buttons.append(button)
        return button

    def message(self, parent, view, *, before=None):
        value = self.messages[view]
        label = copy_label(parent, variable=value, fg=INK)

        def update(*_):
            if value.get():
                if not label.winfo_manager():
                    label.pack(fill='x', pady=(6, 0), before=before)
            else:
                label.pack_forget()

        watch(value, label, update)
        return label

    def build_check(self, parent):
        install = Panel(parent, '王国：两位君主', BLUE, 'castle')
        install.pack(fill='x')
        copy_label(install.content, '游戏更新后，先检查 Crownwatch 能不能用。', fg=INK).pack(fill='x', pady=(0, 6))
        self.folder_summary = copy_label(install.content, size=12)
        self.folder_summary.pack(fill='x')
        self.folder_settings = tk.Frame(install.content, bg=install.content.cget('bg'))
        self.folder_entry = field(self.folder_settings, '游戏安装目录', self.directory, accent=BLUE)
        folders = button_row(self.folder_settings)
        folders.pack(fill='x', pady=(6, 0))
        folders.add(self.add_job_button(folders, '浏览…', self.choose_folder, accent=BLUE))
        folders.add(self.add_job_button(folders, '在 Steam 中查找', lambda: self.directory.set(''), accent=BLUE))

        actions = self.check_actions = button_row(install.content)
        actions.pack(fill='x', pady=(10, 0))
        self.run_button = self.add_job_button(actions, '开始检查', self.start_local,
                                              accent=GOLD, symbol='search', primary=True)
        actions.add(self.run_button)
        actions.add(action(actions, '更改目录', self.toggle_folder, accent=BLUE))
        self.more_button = action(actions, '更多选项', self.toggle_options, accent=BLUE)
        actions.add(self.more_button)
        self.more = button_row(install.content)
        self.more.add(action(self.more, 'API 设置', self.open_settings, accent=BLUE))
        self.more.add(action(self.more, '官方规则…', self.open_official_rules, accent=BLUE))
        self.more.add(self.add_job_button(self.more, '导入规则文件…', self.import_approval, accent=BLUE))
        self.more.add(action(self.more, '接口列表', lambda: self.open_interfaces(None, 'interfaces'), accent=BLUE))
        self.more.add(action(self.more, '用 AI 查找接口…', self.ask_about_latest, accent=BLUE, symbol='search'))
        self.message(install.content, 'check')
        self.refresh_folder()

        self.result_panel = Panel(parent, '检查结果', BLUE, 'bars')
        result = self.result_panel.content
        self.result_heading = copy_label(result, size=19, fg=INK, bold=True)
        self.result_heading.pack(fill='x')
        self.result_note = copy_label(result, size=14, fg=INK)
        self.result_note.pack(fill='x', pady=(5, 0))
        self.result_context = copy_label(result, size=12)
        self.result_context.pack(fill='x', pady=(6, 0))
        row = tk.Frame(result, bg=result.cget('bg'))
        row._software_text_scale_limit = 1.5
        row.pack(fill='x', pady=(9, 0))
        next_slot = tk.Frame(row, bg=row.cget('bg'))
        next_slot.pack(side='left')
        self.next_action = action(next_slot, '用 AI 查找', self.ask_about_latest, accent=GOLD, primary=True)
        self.result_details = action(row, '查看记录', self.open_latest_record, accent=BLUE)
        self.result_details.pack(side='left')

    def build_history(self, parent):
        box = Panel(parent, '规则使用方式', BLUE, 'controls')
        box.pack(fill='x')
        self.selection_text = copy_label(box.content, fg=INK, bold=True)
        self.selection_text.pack(fill='x')
        self.automatic = action(box.content, '恢复自动选择', self.use_automatic, accent=BLUE)
        self.selection_notice = copy_label(box.content, fg=INK)

        listing = Panel(parent, '检查记录', BLUE, 'cycle')
        listing.pack(fill='x', pady=(9, 0))
        self.records_list = selection_list(listing.content, height=4)
        self.records_list.bind('<<ListboxSelect>>', self.show_record)
        self.history_empty = copy_label(listing.content, '还没有检查记录。先检查一次游戏。')
        self.history_empty.pack(fill='x')
        self.pager = button_row(listing.content)
        self.previous_page = action(self.pager, '上一页', lambda: self.turn_page(-1), accent=BLUE)
        self.next_page = action(self.pager, '下一页', lambda: self.turn_page(1), accent=BLUE)
        self.pager.add(self.previous_page)
        self.pager.add(self.next_page)

        self.record_panel = Panel(parent, '记录详情', BLUE, 'book')
        detail = self.record_panel.content
        self.record_heading = copy_label(detail, size=17, bold=True)
        self.record_heading.pack(fill='x')
        self.record_context = copy_label(detail, size=12)
        self.record_context.pack(fill='x', pady=(3, 0))
        self.record_note = copy_label(detail, fg=INK)
        self.record_note.pack(fill='x', pady=(4, 5))
        self.record_steps = copy_label(detail, size=12)
        self.result_rule, self.use_result = self.rule_line(detail, '本次规则', '使用', 'result')
        self.previous_rule, self.use_previous = self.rule_line(detail, '检查前的规则', '恢复', 'previous')
        details = button_row(detail)
        details.pack(fill='x', pady=(7, 0))
        self.show_interfaces = action(details, '查看接口详情', self.open_record_interfaces, accent=BLUE, symbol='search')
        self.ask_record = action(details, '问 AI', lambda: self.open_assistant(self.selected_record()), accent=BLUE)
        details.add(self.show_interfaces)
        details.add(self.ask_record)
        self.message(detail, 'history')

    def rule_line(self, parent, caption, button_text, part):
        row = tk.Frame(parent, bg=parent.cget('bg'))
        row.pack(fill='x', pady=(6, 0))
        slot = tk.Frame(row, bg=row.cget('bg'))
        slot.pack(side='right')
        button = action(slot, button_text, lambda: self.select_rule(self.selected_record(), part, 'history'), accent=BLUE)
        button._software_text_scale_limit = 1.5
        label_area = tk.Frame(row, bg=row.cget('bg'))
        label_area.pack(side='left', fill='x', expand=True)
        copy_label(label_area, caption, size=12).pack(fill='x')
        label = copy_label(label_area, fg=INK)
        label.pack(fill='x', pady=(2, 0))
        return label, button

    def build_settings(self, parent):
        self.back_button(parent, '返回')
        form = Panel(parent, 'API 设置', BLUE, 'controls')
        form.pack(fill='x')
        copy_label(form.content, 'AI 服务', size=12).pack(fill='x', pady=(0, 4))
        self.provider = tk.StringVar(self.top, value='DeepSeek')
        self.endpoint = tk.StringVar(self.top, value=API_PROVIDERS['DeepSeek'][0])
        self.model = tk.StringVar(self.top, value=API_PROVIDERS['DeepSeek'][1])
        self.key = tk.StringVar(self.top)
        self.use_tools = tk.BooleanVar(self.top, True)
        self.providers = choice(form.content, self.provider, tuple(API_PROVIDERS), self.provider_changed,
                                width=23, accent=BLUE)
        self.providers.pack(anchor='w', pady=(0, 9))

        access = tk.Frame(form.content, bg=form.content.cget('bg'))
        access.pack(fill='x', pady=(0, 8))
        self.api_key_entry = field(access, 'API 密钥', self.key, accent=BLUE)
        self.api_key_entry.configure(show='•')
        copy_label(access, '从 AI 服务平台复制 API 密钥。关闭窗口时会清除。', size=12).pack(fill='x', pady=(4, 0))

        self.connection_settings = tk.Frame(form.content, bg=form.content.cget('bg'))
        self.endpoint_entry = field(self.connection_settings, '接口地址', self.endpoint, accent=BLUE)
        model_area = tk.Frame(self.connection_settings, bg=form.content.cget('bg'))
        model_area.pack(fill='x', pady=(8, 0))
        self.model_entry = field(model_area, '模型名称', self.model, accent=BLUE)
        self.tools_button = checkbutton(self.connection_settings, text='允许工具查询', variable=self.use_tools)
        self.tools_button.pack(anchor='w', pady=(8, 0))
        copy_label(self.connection_settings, '各项工具可以在「插件 → 工具权限」单独开关。', size=12).pack(fill='x', pady=(4, 0))

        row = button_row(form.content)
        row.pack(fill='x', pady=(5, 0))
        self.settings_done = self.add_job_button(row, '完成', self.finish_settings, accent=GOLD, primary=True)
        row.add(self.settings_done)
        row.add(action(row, '接口和模型', self.toggle_connection_settings, accent=BLUE))
        self.message(form.content, 'settings')

    def build_exercise(self, parent):
        self.back_button(parent, '返回')
        panel = Panel(parent, '试一试', GOLD, 'spark')
        panel.pack(fill='x')
        copy_label(panel.content, '示例在本机运行，使用单独的练习数据。').pack(fill='x', pady=(0, 9))
        self.exercise_case = tk.StringVar(self.top, value=CASES['missing'])
        cases = choice(panel.content, self.exercise_case, tuple(CASES.values()), width=30, accent=BLUE)
        cases._software_text_scale_limit = 1.5
        cases.pack(anchor='w')
        self.run_example = self.add_job_button(panel.content, '运行示例', self.exercise, accent=GOLD, primary=True)
        self.run_example.pack(anchor='w', pady=(7, 0))
        action(panel.content, '用 AI 实测', lambda: self.show('trial'), accent=BLUE, symbol='search').pack(anchor='w', pady=(7, 0))
        self.message(panel.content, 'exercise')

        self.example_result = Panel(parent, '示例结果', BLUE, 'info')
        self.example_title = copy_label(self.example_result.content, size=17, bold=True)
        self.example_title.pack(fill='x')
        self.example_copy = copy_label(self.example_result.content, fg=INK)
        self.example_copy.pack(fill='x', pady=(5, 0))

    def back_button(self, parent, caption):
        action(parent, caption, self.back, accent=BLUE).pack(anchor='w', pady=(0, 8))

    def select_tab(self, view):
        if self.view == 'settings':
            self.repair_after_settings = None
        if view == 'interfaces' and self.interfaces.origin == 'history':
            self.interfaces.open(None, 'interfaces')
        self.show(view)

    def show(self, view):
        if view == self.view:
            return
        if self.view is not None:
            self.views[self.view].pack_forget()
        if self.view == 'interfaces':
            self.interfaces.pause_updates()
        self.view = view
        tab = {'interfaces': self.interfaces.origin, 'settings': self.settings_return, 'plugins': 'assistant'}.get(view, view)
        if tab in self.tabs.buttons and tab != self.tabs.selected:
            self.tabs.select(tab)
        self.views[view].pack(fill='both', expand=True)
        if view in ('settings', 'interfaces', 'exercise', 'plugins', 'trial'):
            self.pages[view].canvas.yview_moveto(0)
        if view == 'settings':
            self.api_key_entry.focus_set()
        elif view == 'interfaces':
            self.interfaces.search_field.focus_set()
            self.interfaces.begin_updates()
        elif view == 'assistant':
            self.assistant.open()
        elif view == 'trial':
            self.live_trial.refresh()

    def back(self):
        if self.view == 'plugins':
            return self.plugins.back()
        if self.view == 'settings':
            self.repair_after_settings = None
        target = {'settings': self.settings_return, 'interfaces': self.interfaces.origin,
                  'exercise': self.exercise_return, 'trial': 'exercise'}.get(self.view, 'check')
        self.show(target)
        if target == 'history':
            self.records_list.focus_set()
        return 'break'

    def escape(self):
        if self.view == 'interfaces' and self.interfaces.origin == 'interfaces':
            return self.close()
        if self.view in ('settings', 'interfaces', 'exercise', 'plugins', 'trial'):
            return self.back()
        return self.close()

    def inventory_visible(self, event):
        if event.widget is self.top and self.view == 'interfaces':
            self.interfaces.begin_updates()

    def inventory_hidden(self, event):
        if event.widget is self.top:
            self.interfaces.pause_updates()

    def open_help(self):
        from .compatibility_guide import open_manual_reader
        return open_manual_reader(self.top, 'how-game-adaptation', window_key='game_adaptation_help')

    def open_exercise(self):
        if self.view != 'exercise':
            self.exercise_return = self.view
            self.show('exercise')

    def open_settings(self, note=''):
        if self.view != 'settings':
            self.settings_return = self.view
        self.messages['settings'].set(note)
        self.show('settings')

    def api_access(self):
        key = chat_key(self.key.get())
        try:
            endpoint = api_endpoint(self.endpoint.get())
            model = api_model(self.model.get())
        except ValueError as error:
            raise ValueError(PLAIN_ERRORS.get(str(error), '请核对接口地址和模型名称。')) from None
        return {'endpoint': endpoint, 'model': model, 'key': key}

    def finish_settings(self):
        try:
            self.api_access()
        except ValueError as error:
            self.messages['settings'].set(str(error))
            if self.key.get().strip() and not self.connection_settings.winfo_manager():
                self.toggle_connection_settings()
        else:
            self.messages['assistant'].set('')
            self.assistant.permission = None
            repair = self.repair_after_settings
            self.back()
            if repair == 'batch':
                self.start_batch_ai()
            elif repair:
                self.start_ai_for(repair)

    def ask_about_latest(self):
        self.open_interfaces(None, 'interfaces')
        self.interfaces.filter_value.set('建议用 AI' if self.interfaces.ai_recommended else '可用 AI')
        self.interfaces.filter()

    def open_assistant(self, record):
        self.assistant.attach(record)
        self.show('assistant')

    def open_plugins(self, draft=None):
        self.plugins.show('list')
        if draft is not None:
            self.plugins.review(draft)
        self.show('plugins')
        self.pages['plugins'].canvas.yview_moveto(0)

    def toggle_folder(self):
        if self.folder_settings.winfo_manager():
            self.folder_settings.pack_forget()
        else:
            self.folder_settings.pack(fill='x', pady=(8, 0), after=self.folder_summary)
            self.folder_entry.focus_set()

    def choose_folder(self):
        chosen = filedialog.askdirectory(parent=self.top, initialdir=self.directory.get() or str(Path.home()),
                                        title=tr('选择游戏安装目录'))
        if chosen:
            self.directory.set(chosen)

    def refresh_folder(self):
        self.folder_summary.configure(text=self.directory.get().strip() or '游戏位置由 Steam 自动查找。')

    def directory_changed(self, *_):
        self.refresh_folder()
        self.repair_after_settings = None
        self.latest = None
        self.checked_here = False
        self.checked_with_ai = False
        self.messages['check'].set('')
        self.messages['interfaces'].set('')
        self.refresh_result()
        if self.view == 'interfaces':
            self.interfaces.refresh(force=True)

    def toggle_options(self):
        if self.more.winfo_manager():
            self.more.pack_forget()
        else:
            self.more.pack(fill='x', pady=(6, 0), after=self.check_actions)

    def toggle_connection_settings(self):
        if self.connection_settings.winfo_manager():
            self.connection_settings.pack_forget()
        else:
            self.connection_settings.pack(fill='x', pady=(0, 8), after=self.api_key_entry.master)

    def provider_changed(self):
        endpoint, model = API_PROVIDERS[self.provider.get()]
        self.key.set('')
        self.endpoint.set(endpoint)
        self.model.set(model)
        self.messages['settings'].set('')
        self.assistant.permission = None
        if not model and not self.connection_settings.winfo_manager():
            self.toggle_connection_settings()

    def refresh_result(self):
        record = self.latest
        if not record:
            self.result_panel.pack_forget()
            return
        title, tone = result_title(record)
        self.result_heading.configure(text=title, fg=tone)
        details = [display_time(record)]
        if record.get('steam_build'):
            details.append(f"Steam {record['steam_build']}")
        self.result_context.configure(text='  ·  '.join(details))
        chosen = self.history.selected() or {}
        status = record.get('status')
        note = result_note(record)
        if status == 'matched':
            if not self.checked_here:
                note = '这是上次检查的结果。游戏更新后可以再检查一次。'
            elif chosen.get('id') == record['id'] and chosen.get('part') == 'result':
                note = '下次连接游戏时会使用这套规则。'
            elif not chosen:
                note = '下次连接游戏时会自动选用合适的规则。'
            else:
                note = '这套规则可以用。你之前选的规则还在。'
            if record.get('investigation') and chosen.get('id') == record['id'] and chosen.get('part') == 'result':
                note = '新入口已通过校验，软件已选用这次的规则。游戏里仍按你的功能开关设置生效。'
        if status == 'needs_review' and self.checked_here and not self.can_try_ai(record):
            note = '这次没有找到可交给 AI 检查的内容。可以导入作者提供的规则文件。'
        self.result_note.configure(text=note)
        self.next_action.pack_forget()
        suggestion = None
        if status == 'needs_review' and self.can_try_ai(record):
            suggestion = '用 AI 查找', self.ask_about_latest
        elif status == 'api_failed':
            suggestion = '检查 API 设置', self.open_settings
        elif status in ('needs_review', 'reviewed', 'candidate_rejected'):
            suggestion = '导入规则文件…', self.import_approval
        elif status == 'check_failed' and record.get('error', '').startswith('请选择含'):
            suggestion = '选择游戏目录…', self.choose_folder
        if suggestion and self.checked_here:
            caption, command = suggestion
            self.next_action.configure(text=caption, command=command)
            self.next_action.pack(side='left', padx=(0, 6))
        self.result_panel.caption.configure(text='本次' if self.checked_here else '上次')
        if not self.result_panel.winfo_manager():
            self.result_panel.pack(fill='x', pady=(9, 0))

    def can_try_ai(self, record):
        status = record.get('status')
        if status == 'api_failed':
            return True
        already_tried = self.checked_with_ai and self.latest and record['id'] == self.latest['id']
        return status == 'needs_review' and not (record.get('ai_called') is False
                                                 and (record.get('observations') == {} or already_tried))

    def record_caption(self, record):
        title, _ = result_title(record)
        return f"{display_time(record)}  ·  {tr(title)}"

    def chat_context(self, record, use_tools):
        if not record:
            return '', ()
        summary = [self.record_caption(record)]
        if record.get('steam_build'):
            summary.append(f"Steam {record['steam_build']}")
        status = record.get('status')
        if status in RESULT_NOTES:
            summary.append(tr(RESULT_NOTES[status]))
        summary.extend(search_receipt(record))
        for part, label in (('result', '本次规则'), ('previous', '检查前的规则')):
            name = rule_name(record.get(part))
            if name:
                summary.append(f'{tr(label)} · {tr(name)}')
        rows = []
        entries = list_entries(record)
        for row in entries:
            title, state, candidate = (tr(row[key]) for key in ('title', 'status', 'candidate'))
            if row['candidate'] or (row['status'] != '这次没有单独查' and row['group'] != '核心入口'):
                summary.append(f'{title} · {candidate or state}')
            if use_tools:
                aliases = f"{row['title']} {title} {row['key']}".casefold()
                rows.append((aliases, {'feature': title, 'interface': row['key'], 'status': candidate or state,
                                       'source': tr(row['source'])}))
        for entry, state, _ in interface_rows(record):
            if entry.group != HUD:
                continue
            title = tr(entry.title)
            if entry.key == 'hud:scene' and state in ISSUES:
                summary.insert(1, f'{title} · {tr(STATUS[state])}')
            if use_tools:
                aliases = f'{entry.title} {title} {entry.key} {entry.terms}'.casefold()
                rows.append((aliases, {'feature': title, 'interface': entry.key, 'status': tr(STATUS[state]),
                                       'source': tr('保存的检查记录')}))
        return '\n'.join(summary)[:2200], tuple(rows)

    def selected_record(self):
        indexes = self.records_list.curselection()
        return self.records[indexes[0]] if indexes and indexes[0] < len(self.records) else None

    def refresh_history(self, prefer=None, *, keep_selection=True):
        selected = self.selected_record() if keep_selection else None
        preferred = prefer or (selected['id'] if selected else None)
        self.records, total = self.history.page(self.history_page)
        self.refresh_selection()
        choice = self.history.selected() or {}
        self.records_list.delete(0, tk.END)
        self.records_list.configure(height=max(2, min(4, len(self.records))))
        selected_index = 0
        for index, record in enumerate(self.records):
            title, _ = result_title(record)
            mark = f"  ·  {tr('已选')}" if choice.get('id') == record['id'] else ''
            self.records_list.insert(tk.END, f"  {display_time(record)}     {tr(title)}{mark}")
            if record['id'] == preferred:
                selected_index = index

        if self.records:
            self.history_empty.pack_forget()
            self.records_list.selection_set(selected_index)
            self.records_list.see(selected_index)
            if not self.record_panel.winfo_manager():
                self.record_panel.pack(fill='x', pady=(9, 0))
        else:
            if not self.history_empty.winfo_manager():
                self.history_empty.pack(fill='x', pady=(6, 0))
            self.record_panel.pack_forget()

        more = (self.history_page + 1) * 12 < total
        self.previous_page.configure(state='normal' if self.history_page else 'disabled')
        self.next_page.configure(state='normal' if more else 'disabled')
        if self.history_page or more:
            if not self.pager.winfo_manager():
                self.pager.pack(fill='x', pady=(6, 0))
        else:
            self.pager.pack_forget()
        self.show_record()

    def refresh_selection(self):
        name = rule_name(self.history.saved_rule())
        label = tr('下次连接时优先使用 {}').format(tr(name)) if name else '连接时自动选择适用规则'
        self.selection_text.configure(text=label)
        if name:
            if not self.automatic.winfo_manager():
                self.automatic.pack(anchor='w', pady=(6, 0), after=self.selection_text)
        else:
            self.automatic.pack_forget()

    def turn_page(self, direction):
        self.history_page += direction
        self.refresh_history(keep_selection=False)

    def show_record(self, event=None):
        if event is not None:
            self.messages['history'].set('')
        record = self.selected_record()
        if record:
            title, tone = result_title(record)
            self.record_heading.configure(text=title, fg=tone)
            source = ('作者提供' if record.get('provider') == '作者签发' else
                      record.get('provider') if record.get('ai_called', bool(record.get('suggestions'))) else '本机检查')
            context = [display_time(record), tr(source or '本机检查')]
            if record.get('steam_build'):
                context.append(f"Steam {record['steam_build']}")
            if record.get('model') and source == record.get('provider'):
                context.append(record['model'])
            self.record_context.configure(text='  ·  '.join(context))
            note = result_note(record)
            self.record_note.configure(text=note)
            if note and not self.record_note.winfo_manager():
                self.record_note.pack(fill='x', pady=(4, 5), after=self.record_context)
            elif not note:
                self.record_note.pack_forget()
            receipt = search_receipt(record)
            if not receipt:
                log = record.get('investigation') or {}
                labels = {'context': '读取旧版资料', 'search': '查找候选', 'compare': '比对证据',
                          'submit': '提交软件校验', 'stop': '结束查找', 'retry': '重试上一步'}
                trace = ' → '.join(tr(labels[row['action']]) for row in log.get('steps', ()) if row.get('action') in labels)
                if log.get('requests'):
                    receipt.append(tr('本次向 AI 请求 {} 次').format(log['requests']))
                if trace:
                    receipt.append(trace)
            steps = '\n'.join(receipt)
            self.record_steps.configure(text=steps)
            if steps and not self.record_steps.winfo_manager():
                anchor = self.record_note if note else self.record_context
                self.record_steps.pack(fill='x', pady=(4, 5), after=anchor)
            elif not steps:
                self.record_steps.pack_forget()
            choice = self.history.selected() or {}
            lines = (('result', self.result_rule, self.use_result, '没有可用规则'),
                     ('previous', self.previous_rule, self.use_previous, '没有之前的规则'))
            for part, label, button, empty in lines:
                name = rule_name(record.get(part))
                if name and choice.get('id') == record['id'] and choice.get('part') == part:
                    name = f"{tr(name)}  ·  {tr('已选')}"
                label.configure(text=name or empty)
                if record.get(part):
                    if not button.winfo_manager():
                        button.pack(padx=(10, 0))
                else:
                    button.pack_forget()
        self.paint_busy()

    def open_latest_record(self):
        if self.latest:
            self.open_history_record(self.latest)

    def open_history_record(self, record):
        if not any(row['id'] == record['id'] for row in self.records):
            self.history_page = self.history.page_containing(record['id'])
        self.refresh_history(record['id'])
        self.show('history')
        self.pages['history'].canvas.yview_moveto(0)

    def open_record_interfaces(self):
        self.open_interfaces(self.selected_record(), 'history')

    def open_interfaces(self, record, origin):
        self.interfaces.open(record, origin)
        if self.view == 'interfaces':
            self.tabs.select('history' if origin == 'history' else 'interfaces')
            self.interfaces.begin_updates()
        self.show('interfaces')

    def refresh_language(self):
        language = current_language()
        if language != self.language:
            self.language = language
            self.refresh_history()
            if self.example:
                self.paint_example()
            self.assistant.refresh_context()
            self.assistant.render_thread()
            if self.plugins.view == 'list':
                self.plugins.refresh()
            if self.view == 'trial':
                self.live_trial.refresh()
            self.interfaces.translate_headings()
            self.interfaces.style()
            latest = self.latest or {}
            if self.view == 'interfaces' and self.checked_here and self.job is None and latest.get('investigation'):
                self.show_search_status(latest)
            self.interfaces.refresh(force=True)

    def exercise(self):
        case = next(key for key, name in CASES.items() if name == self.exercise_case.get())

        def work():
            self.history.directory.mkdir(exist_ok=True, parents=True)
            with TemporaryDirectory(prefix='crownwatch-exercise-', dir=self.history.directory) as directory:
                return run_exercise(directory, case)

        def show_result(value):
            self.example = value
            self.paint_example()
            self.example_result.pack(fill='x', pady=(9, 0))

        self.example_result.pack_forget()
        self.submit('exercise', work, '正在运行示例…', show_result)

    def paint_example(self):
        record, switched = self.example
        title, tone = result_title(record)
        self.example_title.configure(text=title, fg=tone)
        summary = '示例已切换规则。' if switched else '示例保留了之前的规则。'
        details = [tr(summary)]
        details.extend(f"{tr(row['title'])} · {tr(row['candidate'])}"
                       for row in list_entries(record) if row['candidate'])
        self.example_copy.configure(text='\n'.join(details))

    def active_rule(self):
        hooker = self.owner.hooker
        fingerprint = hooker.fingerprint_report or hooker.fingerprint_collector.last_report
        if self.history.selection_for(fingerprint):
            return self.history.saved_rule()
        return verified_rule(fingerprint) or self.history.saved_rule()

    def start_local(self):
        self.run_check('check')

    def start_ai(self):
        self.ask_about_latest()

    def search_access(self, target, deep):
        try:
            api = self.api_access()
        except ValueError as error:
            self.repair_after_settings = target
            self.open_settings(str(error))
            return None
        host = urlsplit(api['endpoint']).netloc
        batch = target == 'batch'
        permission = host, deep, batch
        if self.repair_permission != permission:
            note = ('软件会核对各项接口的依赖，再逐项查找。接口名称和检查摘要会发给 {}，可能产生 API 费用。达到上限后，本机仍会继续。'
                    if batch else '软件会把所选接口的名称和检查摘要发给 {}，并按 AI 的回复继续查询。每轮查找可能产生 API 费用。')
            note = tr(note).format(host)
            if deep:
                note += '\n\n' + tr('深度查找最多向 AI 请求 24 次，给模型和工具查询最多 8 分钟。你可以随时停止。')
            elif batch:
                note += '\n\n' + tr('快速查找最多向 AI 请求 16 次，最长 2 分钟。你可以随时停止。')
            if not messagebox.askyesno(tr('用 AI 查找'), note, parent=self.top):
                return None
            self.repair_permission = permission
        return api

    def clear_repair(self):
        self.repair_cancel = None

    def show_search_status(self, record):
        investigation = record.get('investigation') or {}
        entry = inventory_by_key().get(investigation.get('entry'))
        selected = self.history.selected() or {}
        if record['status'] == 'matched':
            note = ('已校验并选用新规则。下次连接时生效。' if selected.get('id') == record['id']
                    else '已校验，尚未切换。可以在历史记录中选用这套规则。')
        else:
            note = result_note(record)
        batch = investigation.get('batch') or {}
        if batch and 'items' not in batch:
            verified = sum(item['status'] == 'matched' for item in batch['searches'].values())
            note = tr('本次通过校验 {} 项').format(verified) + '  ·  ' + tr(note)
        if batch and batch.get('official_rule'):
            note = tr(note) + '\n' + tr(batch['official_rule'])
        comparisons = investigation.get('base_comparison') or {}
        if comparisons and all(row['components'].get('game_code') == 'changed' for row in comparisons.values()):
            note = tr('游戏代码与已验证的版本不同，基础连接仍未恢复。点「最近一次记录」查看差异。') + '\n' + tr(note)
        if sources := (investigation.get('hud_investigation') or {}).get('sources'):
            note += '\n' + tr('从游戏文件确认 {} 条 HUD 声明，实机连接待验证。').format(len(sources))
        title, _ = result_title(record)
        heading = '  ·  '.join(part for part in (tr(entry.title) if entry else '', tr(title), search_counts(record)) if part)
        self.messages['interfaces'].set(f'{heading}\n{tr(note)}' if note else heading)

    def start_ai_for(self, entry):
        if entry == BASE:
            return self.start_batch_ai()
        deep = self.interfaces.deep
        if self.job is not None or (entry not in ENTRY_LABELS and not (deep and any(entry_dependencies(entry)))):
            return
        api = self.search_access(entry, deep)
        if api is None:
            return
        directory, active, version = self.preflight_inputs()
        provider = self.provider.get()
        cancelled = self.repair_cancel = threading.Event()
        target = tr(inventory_by_key()[entry].title)

        def finished(record):
            self.clear_repair()
            selected = self.history.selected() or {}
            used = record.get('status') == 'matched' and selected.get('id') == record['id']
            if used and entry == CAMP_ENTRY:
                self.owner._camp_restore_due = 0.
            row = self.interfaces.selected() if self.view == 'interfaces' and self.interfaces.origin == 'interfaces' else None
            self.show_check_result(record, 'interfaces')
            if row and row[0].key == entry:
                self.interfaces.reveal(entry)
            self.assistant.attach(record)
            self.show_search_status(record)

        self.submit('interfaces', lambda: discover_entry(self.history, directory, self.collector(),
                    entry=entry, active=active, source_build=version, provider=provider, api=api,
                    progress=lambda stage, step: self.discovery_updates.put((stage, step, target, 0, 0)),
                    cancelled=cancelled.is_set, deep=deep),
                    tr('正在查找「{}」…').format(target), finished, failed=self.clear_repair)

    def start_batch_ai(self):
        if self.job is not None:
            return
        deep = self.interfaces.deep
        rows = self.interfaces.rows or ()
        if rows and rows[0][0].key == BASE and rows[0][1] == 'blocked' and not self.key.get().strip():
            api = None
        else:
            api = self.search_access('batch', deep)
            if api is None:
                return
        directory, active, version = self.preflight_inputs()
        provider = self.provider.get() if api else '本地检查'
        cancelled = self.repair_cancel = threading.Event()
        offers = []

        def official_check(folder, collector):
            result = self.owner.hooker.official_rules.check(folder, collector)
            if result.offer:
                offers.append((folder, result.offer))
            return result.message

        def finished(record):
            self.clear_repair()
            self.show_check_result(record, 'interfaces')
            self.assistant.attach(record)
            saved = (self.history.saved_rule() or {}).get('entry_rule') or {}
            if saved.get('entry') == CAMP_ENTRY:
                self.owner._camp_restore_due = 0.
            self.show_search_status(record)
            if offers and record['status'] == 'waiting_evidence' and not cancelled.is_set():
                from .official_rule_updates import updates_for
                updates_for(self.owner).show_offer(*offers[0])

        def progress(stage, step, total, target, number):
            self.discovery_updates.put((stage, step, target or '排查缺项', number, total))

        self.submit('interfaces', lambda: discover_batch(self.history, directory, self.collector(), active=active,
                    source_build=version, provider=provider, api=api, progress=progress,
                    cancelled=cancelled.is_set, deep=deep, official_check=official_check),
                    '正在排查缺失的接口…', finished, failed=self.clear_repair)

    def stop_repair(self):
        if self.repair_cancel is not None:
            self.repair_cancel.set()
            self.messages['interfaces'].set('正在停止查找…')
            self.paint_busy()

    def run_check(self, origin, api=None):
        directory, active, version = self.preflight_inputs()
        provider = self.provider.get() if api else '本地检查'

        def finished(record):
            self.show_check_result(record, origin)
            if origin == 'interfaces' and record['status'] == 'check_failed':
                self.messages[origin].set(result_note(record))

        self.submit(origin, lambda: run_adaptation(self.history, directory, self.collector(), active=active,
                                                   source_build=version, provider=provider, api=api, inventory=True),
                    '正在检查游戏…', finished)

    def open_official_rules(self):
        from .official_rule_updates import updates_for
        updates_for(self.owner).show_history(self.directory.get())

    def import_approval(self):
        if self.job is not None:
            return
        path = filedialog.askopenfilename(parent=self.top, title=tr('导入规则文件…'),
                                          filetypes=(('Crownwatch JSON', '*.json'),))
        if not path:
            return
        directory, active, version = self.preflight_inputs()
        self.submit('check', lambda: use_author_approval(self.history, directory, path, self.data,
                                                         active=active, source_build=version),
                    '正在检查规则文件…', lambda record: self.show_check_result(record, 'check'))

    def collector(self):
        return FingerprintCollector(self.cache, approval_directory=self.data,
                                    inspection_rules=getattr(self.owner.hooker, 'official_rules', None),
                                    recovery_history=self.history)

    def preflight_inputs(self):
        version = getattr(getattr(self.owner, '_crownwatch_ui', None), 'version', 'Crownwatch')
        return self.directory.get().strip(), self.active_rule(), version

    def remember_inspection(self, record):
        inspection = record.get('inspection') or {}
        if inspection.get('installation'):
            self.inventory_record = record
            self.inventory_by_folder[inspection['installation']] = record

    def show_check_result(self, record, origin):
        self.latest, self.checked_here = record, True
        self.remember_inspection(record)
        self.checked_with_ai = origin == 'assistant'
        self.refresh_result()
        if self.view == 'history' or (self.view == 'interfaces' and self.interfaces.origin == 'history'):
            self.refresh_history()
        else:
            self.history_page = 0
            self.refresh_history(record['id'])
        if origin == 'assistant':
            self.assistant.attach(record)
            self.messages['assistant'].set('查找结束。可以点「查看记录」，也可以接着问。')
        else:
            self.assistant.refresh_context()
        if self.view == 'check':
            self.top.after_idle(self.reveal_result)
        elif self.view == 'interfaces':
            self.interfaces.refresh_rule()

    def reveal_result(self):
        if not self.top.winfo_viewable() or self.view != 'check' or not self.result_panel.winfo_manager():
            return
        page = self.pages['check']
        bounds = page.canvas.bbox(page.item)
        if bounds and self.result_panel.winfo_y() + self.result_panel.winfo_height() > page.canvas.winfo_height():
            page.canvas.yview_moveto(self.result_panel.winfo_y() / max(1, bounds[3] - bounds[1]))

    def select_rule(self, record, part, origin):
        if not record or not record.get(part):
            return
        directory = self.directory.get().strip()

        def verify():
            fingerprint, _ = check_installation(directory, self.collector())
            saved = record[part]
            if saved.get('base_recovery') and not verified_rule(fingerprint):
                from game_base_recovery import confirm_base
                from compatibility_checks import resolve_game_installation
                folder = directory or resolve_game_installation(None, None)[0]
                if folder:
                    fingerprint = confirm_base(folder, fingerprint, saved['interfaces']['family']) or fingerprint
            self.history.choose(record['id'], part, fingerprint)

        def saved(_):
            self.selection_notice.pack_forget()
            self.messages[origin].set('已保存。下次连接游戏时会再次核对版本。')
            self.refresh_history()
            self.refresh_result()
            self.interfaces.refresh_rule()

        self.submit(origin, verify, '正在核对游戏版本…', saved)

    def use_automatic(self):
        if self.job is not None:
            return
        try:
            self.history.use_automatic()
        except OSError:
            self.selection_notice.configure(text='保存失败，规则选择没有更改。')
        else:
            self.refresh_history()
            self.refresh_result()
            self.interfaces.refresh_rule()
            self.selection_notice.configure(text='已恢复自动选择。')
        self.selection_notice.pack(fill='x', pady=(4, 0))

    def paint_busy(self):
        ready = self.job is None
        for button in self.job_buttons:
            button.configure(state='normal' if ready else 'disabled')
        for widget in (self.folder_entry, self.providers, self.endpoint_entry, self.model_entry, self.api_key_entry):
            widget.configure(state='normal' if ready else 'disabled')
        row = self.selected_record()
        self.use_result.configure(state='normal' if ready and row and row.get('result') else 'disabled')
        self.use_previous.configure(state='normal' if ready and row and row.get('previous') else 'disabled')
        self.automatic.configure(state='normal' if ready else 'disabled')
        self.next_action.configure(state='normal' if ready else 'disabled')
        self.interfaces.paint_buttons(ready)
        self.assistant.paint_buttons(ready)

    def submit(self, origin, operation, progress, finished, *, failed=None):
        if self.job is not None:
            return
        self.messages[origin].set(progress)
        self.finished = origin, finished, failed

        # Only the result queue crosses threads. Widgets stay on the UI thread.
        def worker():
            try:
                self.pending.put((operation(), None))
            except ValueError as error:
                self.pending.put((None, PLAIN_ERRORS.get(str(error), str(error))))
            except OSError:
                self.pending.put((None, '无法读取游戏文件或保存结果。'))
            except Exception:
                message = ('刚才没能发出消息。请重试。' if origin == 'assistant'
                           else '检查没能完成。请稍后重试。')
                self.pending.put((None, message))

        self.job = self.top.after(100, self.poll)
        self.paint_busy()
        threading.Thread(target=worker, name='CrownwatchAdaptation', daemon=True).start()

    def poll(self):
        update = None
        while not self.discovery_updates.empty():
            update = self.discovery_updates.get_nowait()
        if update and self.repair_cancel and not self.repair_cancel.is_set():
            stage, step, target, number, total = update
            status = (tr('正在发送第 {} 次模型请求…').format(step) if stage == 'model'
                      else tr(DISCOVERY_PROGRESS.get(stage, '正在查找…')))
            target = f'{number}/{total}  ·  {tr(target)}' if number else tr(target)
            self.messages['interfaces'].set(f'{target}  ·  {status}')
        try:
            result, error = self.pending.get_nowait()
        except Empty:
            self.job = self.top.after(100, self.poll)
            return
        self.job = None
        origin, finished, failed = self.finished
        self.finished = None
        self.messages[origin].set(error or '')
        if error is None:
            finished(result)
        elif failed is not None:
            failed()
        self.paint_busy()

    def cleanup(self, event):
        if event.widget is self.top:
            self.interfaces.pause_updates()
            if self.repair_cancel is not None:
                self.repair_cancel.set()
            if self.job is not None:
                self.top.after_cancel(self.job)
                self.job = None
