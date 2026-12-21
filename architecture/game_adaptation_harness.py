"""DeepSeek Responses transport for the dedicated, read-only adaptation tools."""
import json
import re
from urllib.parse import urlsplit, urlunsplit

from game_adaptation_chat import ModelReplyError, request_json


OUTPUT_LIMIT = 4096
EXTENDED_OUTPUT_LIMIT = 8192
CONTEXT_BYTES = 128 * 1024
RESPONSE_BYTES = 128 * 1024
RESPONSE_MODELS = {'deepseek-flash', 'deepseek-v4-pro'}


def responses_url(endpoint, model):
    url = urlsplit(endpoint)
    if url.netloc != 'api.deepseek.com' or model not in RESPONSE_MODELS:
        return None
    if url.path not in ('/chat/completions', '/v1/chat/completions'):
        return None
    return urlunsplit((url.scheme, url.netloc, url.path.removesuffix('/chat/completions') + '/responses', '', ''))


def _tool(name, description, **properties):
    return {'type': 'function', 'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': properties, 'required': list(properties),
                           'additionalProperties': False}}


TOOLS = (
    _tool('read_reference', 'Read the packaged reference for this entry.'),
    _tool('search_entry', 'Read the outcome of a registered local search route.',
          mode={'type': 'string', 'enum': ['exact', 'relocations', 'references']}),
    _tool('check_dependencies', 'Check registered metadata names and public exports. Name presence does not prove binding.'),
    _tool('check_rule', 'Perform a listed check of trusted base rules or existing coverage. Use a part listed in the evidence.',
          part={'type': 'string', 'enum': ['build', 'coverage']}),
    _tool('compare_candidate', 'Check one candidate from an earlier tool result.', candidate={'type': 'string'}),
    _tool('submit_candidate', 'Ask independent verification to examine a compared candidate.', candidate={'type': 'string'}),
)
TOOL_ACTIONS = {'read_reference': 'context', 'search_entry': 'search', 'check_dependencies': 'dependencies',
                'check_rule': 'diagnostic', 'compare_candidate': 'compare', 'submit_candidate': 'submit'}
TOOL_NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,63}\Z')
CALL_ID = re.compile(r'[A-Za-z0-9_-]{1,160}\Z')
INSTRUCTIONS = (
    'Investigate this one registered Crownwatch interface. Use only the supplied read-only tools. '
    'Continue from the current evidence. Check every unfinished source, including dependencies, '
    'before asking to validate a unique candidate. If validation rejects it, try the remaining evidence. '
    'A name or structural clue does not establish an executable binding. '
    'The local program, never the model, decides when there is verified evidence or a concrete blocker.'
)


class OutputExhausted(ModelReplyError):
    pass


def _input_message(role, text):
    return {'type': 'message', 'role': role, 'content': text}


class ResponsesSession:
    def __init__(self, transport, endpoint, key, model):
        self.transport, self.endpoint, self.key, self.model = transport, endpoint, key, model
        self.items = []
        self.call_ids = set()
        self.output_tokens = OUTPUT_LIMIT
        self.compactions = 0
        self.calls = 0

    def turn(self, deadline, packet, note):
        if not self.items or len(json.dumps(self.items, ensure_ascii=False).encode('utf-8')) > CONTEXT_BYTES:
            if self.items:
                self.compactions += 1
            self.items = [_input_message('user', json.dumps(packet, ensure_ascii=False))]
            self.call_ids.clear()
        elif note:
            self.items.append(_input_message('user', note))
        payload = {'model': self.model, 'instructions': INSTRUCTIONS, 'input': self.items,
                   'tools': TOOLS, 'tool_choice': 'auto', 'parallel_tool_calls': False,
                   'reasoning': {'effort': 'high'}, 'max_output_tokens': self.output_tokens, 'store': False}
        self.calls += 1
        result = request_json(self.transport, deadline, self.endpoint, self.key, payload, limit=RESPONSE_BYTES)
        status = result.get('status')
        details = result.get('incomplete_details')
        if status == 'incomplete' and isinstance(details, dict) and details.get('reason') == 'max_output_tokens':
            raise OutputExhausted('AI 达到了本轮推理输出上限。')
        output = result.get('output')
        if status != 'completed' or not isinstance(output, list) or len(output) > 24:
            raise ModelReplyError('AI 没有返回完整的工具结果。')
        calls, accepted, ids = [], [], set()
        for item in output:
            if not isinstance(item, dict):
                raise ModelReplyError('AI 没有返回完整的工具结果。')
            kind = item.get('type')
            if kind == 'reasoning':
                content = item.get('content')
                if isinstance(content, list) and all(isinstance(part, dict) and part.get('type') == 'reasoning_text'
                                                    and isinstance(part.get('text'), str) for part in content):
                    accepted.append({'type': 'reasoning', 'content': content})
            elif kind == 'message' and item.get('role') == 'assistant':
                content = item.get('content')
                if isinstance(content, list):
                    parts = [{'type': 'output_text', 'text': part['text']} for part in content
                             if isinstance(part, dict) and part.get('type') == 'output_text' and isinstance(part.get('text'), str)]
                    if parts:
                        accepted.append(_input_message('assistant', parts))
            elif kind == 'function_call':
                call_id, name, args = item.get('call_id'), item.get('name'), item.get('arguments')
                if (not isinstance(call_id, str) or not CALL_ID.fullmatch(call_id) or call_id in ids or call_id in self.call_ids
                        or not isinstance(name, str) or not TOOL_NAME.fullmatch(name) or len(calls) >= 4
                        or not isinstance(args, (str, dict))):
                    raise ModelReplyError('AI 没有返回完整的工具结果。')
                ids.add(call_id)
                raw = args if isinstance(args, str) else json.dumps(args)
                if len(raw) > 512:
                    raise ModelReplyError('AI 没有返回完整的工具结果。')
                accepted.append({'type': 'function_call', 'call_id': call_id, 'name': name, 'arguments': raw})
                parsed = None
                if name in TOOL_ACTIONS:
                    try:
                        value = json.loads(raw)
                        if isinstance(value, dict) and 'action' not in value:
                            parsed = {'action': TOOL_ACTIONS[name], **value}
                    except (ValueError, RecursionError):
                        pass
                calls.append((call_id, parsed))
        self.items.extend(accepted)
        self.call_ids.update(ids)
        return calls

    def answer(self, call_id, result):
        self.items.append({'type': 'function_call_output', 'call_id': call_id, 'output': json.dumps(result, ensure_ascii=False)})
