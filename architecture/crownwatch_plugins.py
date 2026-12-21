"""Native plugin host. Installed manifests select a registered Crownwatch adapter."""
from dataclasses import dataclass
import json
from pathlib import Path
import re

from user_preferences import save_preferences
from gameplay_plugins import ADAPTER as GAMEPLAY_ADAPTER, CONTRACT as GAMEPLAY_CONTRACT, prepare as prepare_gameplay, preview_only


MAX_FILE = 256 * 1024
MAX_PLUGIN = 18 * 1024
MAX_PLUGINS = 24
IDENTIFIER = re.compile(r'[a-z][a-z0-9_-]{0,39}\Z')
FIELD_NAME = re.compile(r'[a-z][a-z0-9_]{0,19}\Z')


class PluginError(ValueError):
    pass


def identifier(value, pattern=IDENTIFIER):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise PluginError('插件标识只能用小写字母、数字和短横线。')
    return value


def small_text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise PluginError('请检查插件名称、标签和说明的长度。')
    return value.strip()


def number(value):
    if type(value) not in (int, float) or not -1e9 <= value <= 1e9:
        raise PluginError('插件里的数值超出范围。')
    return value


@dataclass(frozen=True)
class Adapter:
    label: str
    contract: dict
    prepare: object
    invoke: object


def register_adapter(name, adapter):
    """Application code registers extensions. Manifests contain data only."""
    if name in ADAPTERS:
        raise ValueError('A plugin adapter with this ID is already registered')
    ADAPTERS[name] = adapter


def normalize(document):
    if not isinstance(document, dict) or set(document) != {'schema', 'id', 'name', 'description', 'adapter', 'config'}:
        raise PluginError('插件格式有误。请使用 Crownwatch 插件文件。')
    if type(document['schema']) is not int or document['schema'] != 1:
        raise PluginError('这个插件需要另一版 Crownwatch。')
    adapter_key = document['adapter']
    if not isinstance(adapter_key, str) or adapter_key not in ADAPTERS:
        raise PluginError('当前版本未提供这个插件所需的接口。')
    try:
        config = ADAPTERS[adapter_key].prepare(document['config'])
    except ValueError as error:
        raise PluginError(str(error)) from error
    prepared = {'schema': 1, 'id': identifier(document['id']), 'name': small_text(document['name'], 38),
                'description': small_text(document['description'], 180), 'adapter': adapter_key,
                'config': config}
    if len(json.dumps(prepared, ensure_ascii=False).encode('utf-8')) > MAX_PLUGIN:
        raise PluginError('插件太大，请删减后重试。')
    return prepared


def read_json(path, limit=MAX_PLUGIN):
    try:
        with Path(path).open('rb') as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError
        return json.loads(raw.decode('utf-8-sig'))
    except (OSError, ValueError, RecursionError):
        raise PluginError('打不开这个插件文件。请选择有效的 JSON 文件。') from None


class PluginHost:
    def __init__(self, data):
        self.path = Path(data) / 'game-adaptation' / 'plugins.json'
        self.installed = {}
        self.tool_permissions = None
        self.problem = ''
        self.gameplay = None
        self.gameplay_revision = 0
        if not self.path.is_file():
            return
        try:
            content = read_json(self.path, MAX_FILE)
            if not isinstance(content, dict) or content.get('schema') != 1 or not isinstance(content.get('plugins'), dict):
                raise PluginError('插件库文件无法读取。')
            if len(content['plugins']) > MAX_PLUGINS:
                raise PluginError('插件数量超出上限。')
            for key, row in content['plugins'].items():
                identifier(key)
                if not isinstance(row, dict) or not isinstance(row.get('manifest'), dict) or type(row.get('enabled')) is not bool:
                    raise PluginError('插件库文件无法读取。')
            permissions = content.get('tools')
            if permissions is not None and (not isinstance(permissions, list) or not all(isinstance(x, str) for x in permissions)):
                raise PluginError('插件库里的工具权限无法读取。')
            self.installed = content['plugins']
            self.tool_permissions = permissions
            self._publish_gameplay()
        except PluginError as error:
            self.problem = str(error)

    def write(self, plugins, tools):
        if self.problem:
            raise PluginError(self.problem)
        document = {'schema': 1, 'plugins': plugins, 'tools': tools}
        if len(json.dumps(document, ensure_ascii=False, indent=2).encode('utf-8')) > MAX_FILE:
            raise PluginError('插件库已满。可以先导出用不到的插件。')
        save_preferences(self.path, document)
        self.installed, self.tool_permissions = plugins, tools
        self._publish_gameplay()

    def _publish_gameplay(self):
        enabled = []
        for key, record in self.installed.items():
            if record['enabled'] and record['manifest'].get('adapter') == GAMEPLAY_ADAPTER:
                try:
                    plugin = normalize(record['manifest'])
                    if plugin['id'] == key:
                        enabled.append((key, plugin['config']))
                except PluginError:
                    continue
        current = enabled[0] if len(enabled) == 1 else None
        if current != self.gameplay:
            self.gameplay, self.gameplay_revision = current, self.gameplay_revision + 1

    def install(self, document, *, replace_existing=False):
        plugin = normalize(document)
        key = plugin['id']
        if key in self.installed and not replace_existing:
            raise PluginError('已安装同名标识的插件。请确认是否更新。')
        if key not in self.installed and len(self.installed) >= MAX_PLUGINS:
            raise PluginError('最多可以安装 24 个插件。')
        rows = dict(self.installed)
        rows[key] = {'manifest': plugin, 'enabled': False}
        self.write(rows, self.tool_permissions)
        return plugin

    def enable(self, key, enabled):
        row = self.installed[key]
        if enabled:
            plugin = normalize(row['manifest'])
            if plugin['id'] != key:
                raise PluginError('插件标识和安装记录不一致。请重新安装。')
            if plugin['adapter'] == GAMEPLAY_ADAPTER and any(
                    other != key and setting['enabled'] and setting['manifest'].get('adapter') == GAMEPLAY_ADAPTER
                    for other, setting in self.installed.items()):
                raise PluginError('请先关闭另一个玩法插件，坐骑速度只能由一个插件控制。')
        self.write({**self.installed, key: {**row, 'enabled': enabled}}, self.tool_permissions)
        return True

    def uninstall(self, key):
        self.write({name: row for name, row in self.installed.items() if name != key}, self.tool_permissions)

    def invoke(self, key, parameters, facts):
        row = self.installed.get(key)
        if not row or not row['enabled']:
            raise PluginError('请先打开这个插件。')
        plugin = normalize(row['manifest'])
        if plugin['id'] != key:
            raise PluginError('插件标识和安装记录不一致。请重新安装。')
        try:
            return ADAPTERS[plugin['adapter']].invoke(plugin['config'], parameters, facts)
        except ValueError as error:
            raise PluginError(str(error)) from error

    def tools(self, available):
        selected = available if self.tool_permissions is None else self.tool_permissions
        return tuple(name for name in available if name in selected)

    def set_tools(self, names):
        self.write(self.installed, list(names))


FACTS = {'checks': '本地保存的游戏检查次数', 'compatible': '最近一次检查找到适用规则（1 或 0）',
         'ai_reviewed': '最近一次检查调用过 AI（1 或 0）'}
OPERATORS = {'add': 2, 'subtract': 2, 'multiply': 2, 'divide': 2, 'min': 2, 'max': 2,
             'greater': 2, 'equal': 2, 'if': 3, 'round': 1}
ADAPTERS = {}


def normalize_formula(raw, fields, facts, depth=0):
    if depth > 6:
        raise PluginError('计算式嵌套太多，请简化后重试。')
    if type(raw) in (float, int):
        return number(raw)
    if not isinstance(raw, dict):
        raise PluginError('插件的计算式有误。')
    if set(raw) == {'input'} and isinstance(raw['input'], str) and raw['input'] in fields:
        return {'input': raw['input']}
    if set(raw) == {'fact'} and isinstance(raw['fact'], str) and raw['fact'] in facts:
        return {'fact': raw['fact']}
    if set(raw) != {'op', 'args'} or not isinstance(raw.get('op'), str) or raw['op'] not in OPERATORS:
        raise PluginError('插件使用了未知的计算方式。')
    args = raw['args']
    if not isinstance(args, list) or len(args) != OPERATORS[raw['op']]:
        raise PluginError('计算式的参数数量不对。')
    return {'op': raw['op'], 'args': [normalize_formula(arg, fields, facts, depth + 1) for arg in args]}


def prepare_panel(config):
    if not isinstance(config, dict) or set(config) != {'fields', 'facts', 'outputs'}:
        raise PluginError('插件面板需要填写输入项、数据来源和显示结果。')
    fields, facts, outputs = config['fields'], config['facts'], config['outputs']
    if not isinstance(fields, list) or len(fields) > 6 or not isinstance(outputs, list) or not 1 <= len(outputs) <= 5:
        raise PluginError('面板最多有 6 项输入和 5 项结果。')
    if not isinstance(facts, list) or not all(isinstance(key, str) and key in FACTS for key in facts):
        raise PluginError('面板使用了当前版本不支持的数据。')
    normalized, used = [], set()
    for row in fields:
        if not isinstance(row, dict) or set(row) != {'id', 'label', 'min', 'max', 'default'}:
            raise PluginError('有一项输入没填全。')
        key = identifier(row['id'], FIELD_NAME)
        low, high, default = (number(row[name]) for name in ('min', 'max', 'default'))
        if key in used or not low <= default <= high:
            raise PluginError('输入项重复，或默认值超出了可用范围。')
        used.add(key)
        normalized.append({'id': key, 'label': small_text(row['label'], 32), 'min': low, 'max': high, 'default': default})
    lines = []
    for row in outputs:
        if not isinstance(row, dict) or set(row) != {'label', 'expression'}:
            raise PluginError('有一项结果没填全。')
        lines.append({'label': small_text(row['label'], 44),
                      'expression': normalize_formula(row['expression'], used, facts)})
    return {'fields': normalized, 'facts': list(dict.fromkeys(facts)), 'outputs': lines}


def calculate(expression, inputs, facts):
    if type(expression) in (int, float):
        return expression
    if 'input' in expression:
        return inputs[expression['input']]
    if 'fact' in expression:
        value = facts.get(expression['fact'])
        if value is None:
            raise PluginError('软件还没有这项数据。可以先完成一次游戏检查。')
        return number(value)
    operation, args = expression['op'], expression['args']
    if operation == 'if':
        branch = 1 if calculate(args[0], inputs, facts) else 2
        return calculate(args[branch], inputs, facts)
    a = calculate(args[0], inputs, facts)
    if operation == 'round':
        return round(a)
    b = calculate(args[1], inputs, facts)
    if operation == 'divide' and not b:
        raise PluginError('除数不能是 0。')
    operations = {'add': lambda: a + b, 'subtract': lambda: a - b, 'multiply': lambda: a * b,
                  'divide': lambda: a / b, 'min': lambda: min(a, b), 'max': lambda: max(a, b),
                  'greater': lambda: int(a > b), 'equal': lambda: int(a == b)}
    return number(operations[operation]())


def run_panel(config, parameters, facts):
    inputs = {}
    for row in config['fields']:
        key = row['id']
        try:
            value = number(float(parameters.get(key, row['default'])))
        except (ValueError, TypeError, OverflowError):
            raise PluginError('{} 需要填一个有效的数字。', row['label']) from None
        if not row['min'] <= value <= row['max']:
            raise PluginError('{} 的范围是 {} 到 {}。', row['label'], f"{row['min']:g}", f"{row['max']:g}")
        inputs[key] = value
    return [(row['label'], calculate(row['expression'], inputs, facts)) for row in config['outputs']]


PANEL_CONTRACT = {
    'purpose': 'Add a native Crownwatch utility panel with its own inputs and calculated outputs.',
    'fields': [{'id': 'quantity', 'label': 'label shown to player', 'min': 0, 'max': 1000, 'default': 10}],
    'facts': FACTS,
    'outputs': [{'label': 'result label', 'expression': {'op': 'multiply', 'args': [{'input': 'quantity'}, 2]}}],
    'expressions': {'operators': OPERATORS, 'constant': 42, 'field': {'input': 'quantity'}, 'fact': {'fact': 'checks'}},
    'limits': 'Up to 6 numeric fields and 5 outputs. Declare only the facts used.',
}
register_adapter('native_panel.v1', Adapter('原生功能面板', PANEL_CONTRACT, prepare_panel, run_panel))
register_adapter(GAMEPLAY_ADAPTER, Adapter('游戏玩法规则', GAMEPLAY_CONTRACT, prepare_gameplay, preview_only))
