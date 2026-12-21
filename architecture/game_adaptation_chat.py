"""Bounded, read-only chat about a selected game compatibility check."""
import json
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from crownwatch_plugins import ADAPTERS, PluginError, normalize
from game_update_check import _NoRedirect, api_endpoint, api_model


TURN_LIMIT = 8
HISTORY_LIMIT = 12000
RESPONSE_LIMIT = 65536
TOOL_ROUNDS = 2
TOOL_CALL_LIMIT = 4
API_TIMEOUT = 35

INSTRUCTIONS = (
    'You help players use and extend Crownwatch for Kingdom Two Crowns. '
    'Explain check results in short, everyday language. Lead with the next useful action. '
    'If the user changes language, reply in their language. Use exact button labels for instructions. '
    'Main flow: 游戏适配 (Game Compatibility) → 接口总览 (Interface Overview) → 检查接口 (Check Interfaces). '
    'That check runs locally. Select an interface to start AI 修复 (Repair with AI) or AI 查找 (Find with AI). '
    'The AI 助手 (AI Assistant) can explain a selected result. In 历史记录 (History), 使用 (Use) chooses '
    'a result, 恢复 (Restore) chooses the previous rules, and 恢复自动选择 (Choose Automatically) '
    'lets Crownwatch choose on connection. Crownwatch verifies rules against the installed game. '
    'An AI suggestion alone does not activate a rule. Only claim facts about the installed game '
    'supported by the attached summary. If missing, ask the user to run the check or attach a result. '
    'Game Compatibility → More Options → Official Rules checks for author-signed rules and can switch back. '
    'When a tool is available, use it to look up the requested feature or exact app instructions. '
    'When asked to add a new Crownwatch feature, read the supported plugin adapters first. '
    'Draft a plugin only when its behavior fits an available adapter. '
    'A gameplay_rules.v1 draft can change mounted movement in a verified solo map based on game day and hour. '
    'Use its tool-provided schema. Describe the effect, its conditions, and when it returns to normal. '
    'The player can preview, install, and enable a plugin. Drafting never installs a plugin. '
    'Never ask the player to edit game files or run commands. Use the app tools for their stated purposes. '
    'Do not request API keys, full logs, local paths or files. Never present guesses as verified findings.'
)

SERVICE_ERRORS = {
    400: '这家 AI 服务不接受当前设置。请核对模型，或在 API 设置里关闭工具查询。',
    401: 'API 密钥无效，请核对后重试。',
    403: '这个 API 密钥没开通该模型。',
    404: '找不到这个接口或模型。请核对 API 设置。',
    413: '输入超过这家 AI 服务接受的大小。请缩短内容或换一个模型。',
    429: '请求受限，请检查 API 账户的额度。',
}

HELP_STEPS = {
    'check': (
        '接口总览 → 检查接口。游戏位置不对时，到检查游戏页点更改目录。'
        '如果有适用规则，结果就显示在本页。每次检查前会保存当前规则。'
    ),
    'rules': (
        '历史记录 → 选中一条。要用本次结果，点使用。要恢复那次检查前的规则，点恢复。'
        '要让软件在连接时自己选，点恢复自动选择。作者发来规则文件时，去检查游戏 → 更多选项 → 导入规则文件。'
        '联网获取的规则在「更多选项 → 官方规则」查看。切换后下次连接游戏生效。'
    ),
    'ai': (
        'AI 助手 → API 设置 → 选服务商，填 API 密钥，点完成。'
        '接口和模型可以改服务地址、模型名称或工具查询。回到 AI 助手输入问题后点发送。'
        '接口不匹配时，可在接口总览筛选「建议用 AI」，点要处理的接口开始查找。'
    ),
    'practice': (
        '点窗口左下角的试一试，选一种情况，再点运行示例。'
        '示例用的是单独的练习数据。'
    ),
    'plugins': (
        '在 AI 助手里描述你要的新功能。出现插件草稿后点查看插件，核对清楚再安装。'
        '选「开启插件」后，玩法规则在符合条件的单人地图里自动生效。'
        '可以随时关闭或卸载，软件会恢复原来的坐骑速度。工具权限在插件页。'
    ),
}


def tool_spec(name, description, properties):
    return {'type': 'function', 'function': {'name': name, 'description': description, 'parameters': {
        'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False,
    }}}


CHAT_TOOLS = [
    tool_spec('read_check', 'Read the attached Crownwatch compatibility result.', {}),
    tool_spec('find_feature', 'Find check results for a named feature or game interface in the attached record.',
              {'query': {'type': 'string', 'description': 'Short feature or interface name, such as 快速建造 or Forest.'}}),
    tool_spec('read_help', 'Read the exact Crownwatch menu steps for a compatibility task.',
              {'topic': {'type': 'string', 'enum': list(HELP_STEPS)}}),
    tool_spec('read_plugin_api', 'Read Crownwatch plugin adapters and their data contracts.', {}),
    tool_spec('draft_plugin', 'Validate a Crownwatch plugin draft. Read the adapter contract before calling. '
              'Config is the JSON object described by the adapter.',
              {'id': {'type': 'string'}, 'name': {'type': 'string'}, 'description': {'type': 'string'},
               'adapter': {'type': 'string'}, 'config_json': {'type': 'string'}}),
]
TOOL_NAMES = tuple(spec['function']['name'] for spec in CHAT_TOOLS)


def tool_result(name, args, summary, rows):
    if name == 'read_check' and not args:
        return {'result': summary or 'No check record attached.'}
    if name == 'read_help' and set(args) == {'topic'}:
        topic = args['topic']
        if isinstance(topic, str) and topic in HELP_STEPS:
            return {'steps': HELP_STEPS[topic]}
    if name == 'find_feature' and set(args) == {'query'}:
        query = args['query']
        if isinstance(query, str) and 0 < len(query.strip()) <= 60:
            words = query.casefold().split()
            matches = [row for words_to_match, row in rows if all(word in words_to_match for word in words)]
            return {'matches': matches[:6], 'total': len(matches), 'record_attached': bool(summary)}
    if name == 'read_plugin_api' and not args:
        return {'schema': 1, 'adapters': {key: adapter.contract for key, adapter in ADAPTERS.items()}}
    if name == 'draft_plugin' and set(args) == {'id', 'name', 'description', 'adapter', 'config_json'}:
        try:
            config = json.loads(args['config_json'])
        except (TypeError, ValueError, RecursionError):
            return {'error': 'config_json must contain a JSON object.'}
        try:
            draft = normalize({'schema': 1, 'config': config,
                               **{key: args[key] for key in ('id', 'name', 'description', 'adapter')}})
        except PluginError as error:
            return {'error': str(error)}
        return {'draft': draft, 'state': 'Plugin draft is ready for the player to preview. It is not installed.'}
    return {'error': 'Unknown tool or invalid arguments.'}


def decode_calls(calls, used_ids):
    items = []
    for item in calls:
        identity = item['id']
        function = item['function']
        name, arguments = function['name'], function['arguments']
        if (item['type'] != 'function' or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', identity)
                or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', name) or identity in used_ids
                or not isinstance(arguments, str) or len(arguments) > 3500):
            raise ValueError
        used_ids.add(identity)
        try:
            args = json.loads(arguments)
        except (ValueError, RecursionError):
            args = None
        call = {'id': identity, 'type': 'function', 'function': {'name': name, 'arguments': arguments}}
        items.append((call, args if isinstance(args, dict) else None))
    return items


def chat_key(value):
    key = value.strip()
    if not key:
        raise ValueError('先到 API 设置填入密钥。')
    if len(key) > 4096 or any(ord(char) < 33 or ord(char) > 126 for char in key):
        raise ValueError('API 密钥格式不对。请从服务商页面重新复制。')
    return key


def ask_about_adaptation(question, turns, summary, *, key, endpoint, model, language,
                         tools=(), rows=(), opener=None):
    endpoint = api_endpoint(endpoint)
    key = chat_key(key)
    if not isinstance(question, str) or not question.strip():
        raise ValueError('请先输入要发送的内容。')

    instruction = INSTRUCTIONS + (' Default to English.' if language == 'en' else ' Default to Simplified Chinese.')
    if summary:
        instruction += '\n\nSummary from Crownwatch:\n' + summary[:2200]

    history = []
    remaining = HISTORY_LIMIT
    for earlier, reply in reversed(turns[-TURN_LIMIT:]):
        remaining -= len(earlier) + len(reply)
        if remaining < 0:
            break
        history[:0] = ({'role': 'user', 'content': earlier}, {'role': 'assistant', 'content': reply})
    payload = {'model': api_model(model), 'max_tokens': 1100,
               'messages': [{'role': 'system', 'content': instruction}, *history,
                            {'role': 'user', 'content': question}]}
    if urlsplit(endpoint).netloc.lower() == 'api.deepseek.com':
        payload['thinking'] = {'type': 'disabled'}
    available = [spec for spec in CHAT_TOOLS if spec['function']['name'] in tools]
    if available:
        payload.update(tools=available, tool_choice='auto')

    transport = opener or build_opener(_NoRedirect())
    deadline = monotonic() + API_TIMEOUT
    looked_up, used_ids, proposal = [], set(), None
    for round_number in range(TOOL_ROUNDS + 1):
        try:
            message = request_message(transport, deadline, endpoint, key, payload)
        except ValueError:
            if proposal is not None:
                break
            raise
        calls = message.get('tool_calls')
        if not calls:
            reply = message.get('content')
            if isinstance(reply, str) and reply.strip():
                reply = reply.strip()
                return reply, tuple(dict.fromkeys(looked_up)), proposal
            break
        if (not available or round_number == TOOL_ROUNDS or not isinstance(calls, list)
                or len(calls) + len(used_ids) > TOOL_CALL_LIMIT):
            break
        try:
            calls = decode_calls(calls, used_ids)
        except (KeyError, TypeError, ValueError, IndexError):
            break
        payload['messages'].append({'role': 'assistant', 'content': None,
                                    'tool_calls': [call for call, _ in calls]})
        for call, args in calls:
            name = call['function']['name']
            if name not in tools:
                result = {'error': 'The player has not enabled this tool.'}
            elif args is None:
                result = {'error': 'Invalid arguments.'}
            else:
                result = tool_result(name, args, summary, rows)
            if 'draft' in result:
                proposal = result['draft']
            payload['messages'].append({'role': 'tool', 'tool_call_id': call['id'],
                                        'content': json.dumps(result, ensure_ascii=False)})
            if 'error' not in result:
                looked_up.append(name)
        if round_number + 1 == TOOL_ROUNDS or len(used_ids) == TOOL_CALL_LIMIT:
            payload['tool_choice'] = 'none'
    if proposal is not None:
        receipt = ('Plugin draft saved for preview.' if language == 'en'
                   else '插件草稿已准备好。点「查看插件」核对内容。')
        return receipt, tuple(dict.fromkeys(looked_up)), proposal
    raise ValueError('AI 没有返回可读的回答。可以重试或换一个模型。')


class ModelReplyError(ValueError):
    """The provider replied but did not return a readable chat message."""


class ModelServiceError(ValueError):
    def __init__(self, message, *, retryable=False, status=None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


def request_json(transport, deadline, endpoint, key, payload, *, limit=RESPONSE_LIMIT):
    timeout = deadline - monotonic()
    if timeout <= 0:
        raise ModelServiceError('等了太久，AI 没有回复。请稍后重试。', retryable=True)
    request = Request(endpoint, json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                      headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    try:
        with transport.open(request, timeout=timeout) as response:
            raw = response.read(limit + 1)
    except HTTPError as error:
        if error.code == 400:
            raw_reason = error.read(4096) if error.fp is not None else b''
            reason = raw_reason.decode('utf-8', errors='replace').casefold()
            if any(mark in reason for mark in ('context_length_exceeded', 'context length', 'context window',
                                               'too many tokens', 'input is too long')):
                raise ModelServiceError(SERVICE_ERRORS[413], status=413) from None
        raise ModelServiceError(SERVICE_ERRORS.get(error.code, 'AI 服务暂时没响应。请稍后重试。'),
                                retryable=error.code == 408 or 500 <= error.code <= 599, status=error.code) from None
    except (OSError, URLError):
        raise ModelServiceError('连不上 AI 服务。请检查网络后重试。', retryable=True) from None

    try:
        if len(raw) > limit:
            raise ValueError
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError
    except (KeyError, IndexError, TypeError, ValueError, RecursionError):
        raise ModelReplyError('AI 没有返回可读的回答。可以重试或换一个模型。') from None
    return result


def request_message(transport, deadline, endpoint, key, payload):
    result = request_json(transport, deadline, endpoint, key, payload)
    try:
        message = result['choices'][0]['message']
        if isinstance(message, dict):
            return message
    except (KeyError, IndexError, TypeError):
        pass
    raise ModelReplyError('AI 没有返回可读的回答。可以重试或换一个模型。')
