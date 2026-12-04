"""Review and operate installed Crownwatch plugins."""
import json
import tkinter as tk
from tkinter import filedialog, messagebox

from crownwatch_plugins import ADAPTERS, PluginError, PluginHost, normalize, read_json
from game_adaptation_chat import TOOL_NAMES
from gameplay_plugins import ADAPTER as GAMEPLAY_ADAPTER, CONTRACT as GAMEPLAY_CONTRACT
from ui_language import tr
from user_preferences import save_preferences
from .detail_widgets import Flow
from .dialogs import checkbutton
from .layout import BLUE, GOLD, INK, INSET, LINE, MUTED, bind_wrap, face
from .modal_shell import Panel, action, field, text


TOOLS = {
    'read_check': '读取当前检查结果', 'find_feature': '查功能和接口', 'read_help': '查使用说明',
    'read_plugin_api': '查看插件接口', 'draft_plugin': '起草插件',
}


def row(parent, entries):
    controls = Flow(parent, gap=6, refresh_on_text_change=True)
    controls._software_text_scale_limit = 1.5
    controls.pack(fill='x', pady=(7, 0))
    for caption, command in entries:
        controls.add(action(controls, caption, command, accent=BLUE))
    return controls


class PluginPage:
    def __init__(self, tool, parent):
        self.tool = tool
        hooker = getattr(getattr(tool, 'owner', None), 'hooker', None)
        self.host = getattr(hooker, 'plugin_host', None) or PluginHost(tool.data)
        self.gameplay = getattr(hooker, 'gameplay_plugins', None)
        if self.gameplay is not None:
            tool.owner._paint_gameplay_plugins = self.paint_gameplay
            def unregister(event):
                if event.widget is parent and getattr(tool.owner, '_paint_gameplay_plugins', None) == self.paint_gameplay:
                    tool.owner._paint_gameplay_plugins = None
            parent.bind('<Destroy>', unregister, add='+')
        self.status = tool.messages['plugins']
        self.pages = {key: tk.Frame(parent, bg=parent.cget('bg')) for key in
                      ('list', 'preview', 'editor', 'run', 'permissions')}
        self.view = None
        self.draft = None
        self.keys = []
        self.parameters = {}
        self.build_list(self.pages['list'])
        self.build_preview(self.pages['preview'])
        self.build_editor(self.pages['editor'])
        self.build_permissions(self.pages['permissions'])
        self.runtime_box = Panel(self.pages['run'], '运行插件', BLUE, 'panels')
        self.runtime_box.pack(fill='x')
        status = text(parent, fg=INK, size=13, textvariable=self.status, justify='left')
        bind_wrap(status, parent, 4)
        self.status_label = status
        self.show('list')

    def show(self, view):
        self.status.set('')
        if self.view:
            self.pages[self.view].pack_forget()
        self.view = view
        self.pages[view].pack(fill='x')
        self.status_label.pack(fill='x', pady=(7, 0))
        if view == 'list':
            self.refresh()
        if view == 'permissions':
            permitted = self.host.tools(TOOL_NAMES)
            for name, variable in self.tool_flags.items():
                variable.set(name in permitted)

    def back(self):
        if self.view == 'list':
            self.tool.show('assistant')
        else:
            self.show('list')
        return 'break'

    def build_list(self, parent):
        action(parent, '返回助手', self.back, accent=BLUE).pack(anchor='w', pady=(0, 7))
        panel = Panel(parent, '插件', BLUE, 'panels')
        panel.pack(fill='x')
        row(panel.content, (('导入插件…', self.import_file), ('查看玩法示例', self.gameplay_example),
                            ('工具权限', lambda: self.show('permissions'))))
        self.items = tk.Listbox(panel.content, bg=INSET, fg=INK, font=face(13), borderwidth=0, height=6, width=1,
                                highlightthickness=1, highlightbackground=LINE, highlightcolor=BLUE,
                                exportselection=False)
        self.items.pack(fill='x', pady=(8, 0))
        self.items.bind('<<ListboxSelect>>', lambda _: self.paint_selection())
        self.items.bind('<Double-Button-1>', lambda _: self.open_feature())
        self.items.bind('<Return>', lambda _: self.open_feature())
        self.caption = text(panel.content, '', fg=MUTED, size=13, justify='left')
        bind_wrap(self.caption, panel.content, 4)
        self.caption.pack(fill='x', pady=(5, 0))
        self.actions = row(panel.content, (('开启', self.toggle), ('打开功能', self.open_feature),
                                            ('编辑定义', self.edit_selected), ('导出…', self.export_file),
                                            ('卸载', self.uninstall)))

    def build_preview(self, parent):
        panel = Panel(parent, '查看插件', BLUE, 'panels')
        panel.pack(fill='x')
        self.title = text(panel.content, '', fg=INK, size=18, bold=True, justify='left')
        bind_wrap(self.title, panel.content, 4)
        self.title.pack(fill='x')
        self.details = text(panel.content, '', fg=INK, size=13, justify='left')
        bind_wrap(self.details, panel.content, 4)
        self.details.pack(fill='x', pady=(5, 0))
        controls = row(panel.content, ())
        self.install_button = action(controls, '安装', self.install, accent=GOLD, primary=True)
        controls.add(self.install_button)
        controls.add(action(controls, '编辑定义', self.open_editor, accent=BLUE))
        controls.add(action(controls, '返回', lambda: self.show('list'), accent=BLUE))

    def build_editor(self, parent):
        panel = Panel(parent, '插件定义', BLUE, 'controls')
        panel.pack(fill='x')
        label = text(panel.content, '可以直接编辑 JSON。先预览，确认后再安装。', fg=MUTED, size=13, justify='left')
        bind_wrap(label, panel.content, 4)
        label.pack(fill='x', pady=(0, 6))
        self.editor = tk.Text(panel.content, height=13, width=1, wrap='word', bg=INSET, fg=INK,
                              font=face(13), padx=9, pady=7, relief='flat', undo=True)
        self.editor.pack(fill='x')
        row(panel.content, (('预览', self.parse_editor), ('返回', lambda: self.show('list'))))

    def build_permissions(self, parent):
        panel = Panel(parent, '工具权限', BLUE, 'controls')
        panel.pack(fill='x')
        label = text(panel.content, '选中 AI 可以用的工具。保存后，从下一条消息开始生效。', fg=MUTED, size=13)
        bind_wrap(label, panel.content, 4)
        label.pack(fill='x')
        self.tool_flags = {key: tk.BooleanVar(self.tool.top) for key in TOOL_NAMES}
        for key, variable in self.tool_flags.items():
            checkbutton(panel.content, text=TOOLS[key], variable=variable).pack(anchor='w', pady=(5, 0))
        row(panel.content, (('保存权限', self.save_permissions), ('返回', lambda: self.show('list'))))

    def selected(self):
        indexes = self.items.curselection()
        return self.keys[indexes[0]] if indexes and indexes[0] < len(self.keys) else None

    def refresh(self, selected=None):
        chosen = selected or self.selected()
        self.keys = sorted(self.host.installed)
        self.items.delete(0, tk.END)
        for key in self.keys:
            row_data = self.host.installed[key]
            state = tr('已开启' if row_data['enabled'] else '已关闭')
            self.items.insert(tk.END, f"  {row_data['manifest'].get('name', key)}  ·  {state}")
        if self.keys:
            index = self.keys.index(chosen) if chosen in self.keys else 0
            self.items.selection_set(index)
            self.items.activate(index)
        else:
            self.items.insert(tk.END, '  ' + tr('还没有插件'))
        self.paint_selection()
        if self.host.problem:
            self.status.set(self.host.problem)

    def paint_selection(self):
        entry = self.host.installed.get(self.selected())
        enabled = bool(entry and entry['enabled'])
        self.caption.configure(text=self.plugin_caption(entry))
        toggle, use, *rest = self.actions.controls
        toggle.configure(text='关闭插件' if enabled else '开启插件', state='normal' if entry else 'disabled')
        gameplay = entry and entry['manifest'].get('adapter') == GAMEPLAY_ADAPTER
        use.configure(text='查看状态' if gameplay else '打开功能', state='normal' if enabled else 'disabled')
        for button in rest:
            button.configure(state='normal' if entry else 'disabled')
        self.actions.request_text_layout()

    def plugin_caption(self, entry):
        if entry is None:
            return ''
        caption = entry['manifest'].get('description', '')
        if entry['manifest'].get('adapter') == GAMEPLAY_ADAPTER:
            runtime = self.gameplay
            if runtime is not None and runtime.lease and runtime.lease.owner == entry['manifest']['id'] and not entry['enabled']:
                status = '正在恢复原来的坐骑速度。'
            else:
                status = (runtime.state if runtime is not None else None) if entry['enabled'] else None
            if status:
                caption += '\n' + tr(status)
        return caption

    def paint_gameplay(self):
        if self.tool.view != 'plugins':
            return
        if self.view == 'list':
            self.caption.configure(text=self.plugin_caption(self.host.installed.get(self.selected())))
            if self.gameplay.state == '已恢复原来的坐骑速度。' and self.status.get() == '正在恢复原来的坐骑速度。':
                self.status.set(self.gameplay.state)
        elif self.view == 'run' and getattr(self, 'running_gameplay', None):
            self.running_gameplay.configure(text=tr(self.gameplay.state or '等待已验证的单人地图。'))

    def gameplay_example(self):
        self.review({'schema': 1, 'id': 'daytime-riding', 'name': tr('白天骑乘'),
                     'description': tr('从第 4 天起，早上 7 点到晚上 7 点提升坐骑速度。'),
                     'adapter': GAMEPLAY_ADAPTER, 'config': GAMEPLAY_CONTRACT['config_example']})

    def review(self, document):
        try:
            self.draft = normalize(document)
        except PluginError as error:
            self.status.set(str(error))
            return False
        plugin = self.draft
        adapter = ADAPTERS[plugin['adapter']]
        self.title.configure(text=plugin['name'])
        config = plugin['config']
        info = [plugin['description'], tr(adapter.label)]
        if plugin['adapter'] == GAMEPLAY_ADAPTER:
            for index, rule in enumerate(config['rules'], 1):
                detail = ' · '.join(self.describe_condition(item) for item in rule['when']) or tr('在有效地图中始终生效')
                info.append(tr('{}、{} → 坐骑移动速度 {}×').format(index, detail, rule['effect']['factor']))
            info.append(tr('第一条满足条件的规则生效。关闭、卸载或离开地图时恢复原倍速。'))
        if config.get('fields'):
            info.append(tr('输入项 · {}').format(' / '.join(item['label'] for item in config['fields'])))
        if config.get('outputs'):
            info.append(tr('结果 · {}').format(' / '.join(item['label'] for item in config['outputs'])))
        self.details.configure(text='\n\n'.join(info))
        self.install_button.configure(text='更新插件' if plugin['id'] in self.host.installed else '安装')
        self.show('preview')
        return True

    @staticmethod
    def describe_condition(condition):
        value = condition['value']
        operator = condition['op']
        if condition['fact'] == 'game.day':
            return tr('第 {} 天起' if operator == 'at_least' else '第 {} 天之前').format(value)

        def clock(hour):
            hours, minutes = divmod(round(hour * 60), 60)
            return f'{hours:02d}:{minutes:02d}'

        if operator == 'interval':
            return tr('游戏时间 {} 至 {}').format(*(clock(hour) for hour in value))
        return tr('游戏时间 {} 起' if operator == 'at_least' else '游戏时间 {} 之前').format(clock(value))

    def open_editor(self):
        self.show('editor')
        self.editor.delete('1.0', tk.END)
        self.editor.insert('1.0', json.dumps(self.draft, ensure_ascii=False, indent=2))
        self.editor.edit_reset()
        self.editor.focus_set()

    def edit_selected(self):
        key = self.selected()
        if key:
            self.draft = self.host.installed[key]['manifest']
            self.open_editor()

    def parse_editor(self):
        raw = self.editor.get('1.0', 'end-1c')
        try:
            if len(raw) > 18000:
                raise ValueError
            document = json.loads(raw)
        except (ValueError, RecursionError):
            self.status.set('请检查插件定义里的引号、逗号和括号。')
        else:
            self.review(document)

    def import_file(self):
        path = filedialog.askopenfilename(parent=self.tool.top, title=tr('导入插件…'), filetypes=(('JSON', '*.json'),))
        if path:
            self.perform(lambda: self.review(read_json(path)))

    def install(self):
        key = self.draft['id']
        updating = key in self.host.installed
        if updating and not messagebox.askyesno(tr('更新插件'), tr('保存新版插件？保存后需要重新开启。'),
                                                parent=self.tool.top):
            return
        if self.perform(lambda: self.host.install(self.draft, replace_existing=updating)):
            proposal = self.tool.assistant.proposal
            if proposal and proposal['id'] == key:
                self.tool.assistant.clear_proposal()
            self.show('list')
            self.refresh(key)
            self.status.set('插件已安装。选中它，再点「开启插件」。')

    def toggle(self):
        key = self.selected()
        if key is not None:
            active = not self.host.installed[key]['enabled']
            if self.perform(lambda: self.host.enable(key, active)):
                self.refresh(key)
                entry = self.host.installed[key]
                if entry['manifest']['adapter'] == GAMEPLAY_ADAPTER:
                    restoring = self.gameplay and self.gameplay.lease and self.gameplay.lease.owner == key
                    message = ('条件满足时，玩法插件会自动生效。' if active else
                               '正在恢复原来的坐骑速度。' if restoring else '插件已关闭。')
                else:
                    message = '插件已开启，可以打开功能。' if active else '插件已关闭。'
                self.status.set(message)

    def open_feature(self):
        key = self.selected()
        if not key or not self.host.installed[key]['enabled']:
            return
        plugin = self.perform(lambda: normalize(self.host.installed[key]['manifest']))
        if not plugin:
            return
        panel = self.runtime_box.content
        for child in panel.winfo_children():
            child.destroy()
        self.running_gameplay = None
        text(panel, plugin['name'], fg=INK, size=17, bold=True).pack(fill='x')
        caption = text(panel, plugin['description'], fg=MUTED, size=13, justify='left')
        bind_wrap(caption, panel, 4)
        caption.pack(fill='x', pady=(3, 6))
        if plugin['adapter'] == GAMEPLAY_ADAPTER:
            self.running_gameplay = text(panel, '', fg=INK, size=14, justify='left')
            self.running_gameplay.pack(fill='x', pady=(4, 6))
            bind_wrap(self.running_gameplay, panel, 4)
            row(panel, (('返回', lambda: self.show('list')),))
            self.show('run')
            if self.gameplay:
                self.paint_gameplay()
            return
        self.parameters = {}
        for item in plugin['config'].get('fields', ()):
            group = tk.Frame(panel, bg=panel.cget('bg'))
            group.pack(fill='x', pady=(0, 6))
            variable = tk.StringVar(group, value=str(item['default']))
            field(group, item['label'], variable, accent=BLUE)
            self.parameters[item['id']] = variable
        self.output = text(panel, '', fg=INK, size=14, justify='left')
        bind_wrap(self.output, panel, 4)
        self.output.pack(fill='x', pady=(3, 0))
        row(panel, (('运行', lambda: self.run(key)), ('返回', lambda: self.show('list'))))
        self.show('run')

    def run(self, key):
        record = self.tool.latest or {}
        facts = {'checks': self.tool.history.page()[1], 'compatible': int(record['status'] == 'matched') if record else None,
                 'ai_reviewed': int(bool(record.get('ai_called'))) if record else None}
        parameters = {key: variable.get() for key, variable in self.parameters.items()}
        self.status.set('')
        result = self.perform(lambda: self.host.invoke(key, parameters, facts))
        self.output.configure(text='\n'.join(f'{name}    {value:g}' for name, value in result) if result else '')

    def export_file(self):
        key = self.selected()
        if key is None:
            return
        path = filedialog.asksaveasfilename(parent=self.tool.top, title=tr('导出插件'), initialfile=key + '.json',
                                             defaultextension='.json', filetypes=(('JSON', '*.json'),))
        if path and self.perform(lambda: save_preferences(path, self.host.installed[key]['manifest'])):
            self.status.set('插件已导出。')

    def uninstall(self):
        key = self.selected()
        if key and messagebox.askyesno(tr('卸载插件'), tr('卸载选中的插件？'), parent=self.tool.top):
            def remove():
                self.host.uninstall(key)
                return True
            if self.perform(remove):
                self.refresh()
                self.status.set('插件已卸载。')

    def save_permissions(self):
        try:
            self.host.set_tools(key for key, value in self.tool_flags.items() if value.get())
        except (PluginError, OSError) as error:
            self.show_error(error)
        else:
            self.show('list')
            self.status.set('工具权限已保存。')

    def perform(self, operation):
        try:
            return operation()
        except (OSError, PluginError) as error:
            self.show_error(error)
            return None

    def show_error(self, error):
        if isinstance(error, PluginError) and error.args:
            message, *details = error.args
            self.status.set(tr(message).format(*details) if details else message)
        else:
            self.status.set('没能保存，请检查磁盘后重试。')
