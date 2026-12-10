"""Exercise the assistant's local tool boundary and installable plugin host."""
from io import BytesIO
import json
from urllib.error import HTTPError

import pytest

from crownwatch_plugins import ADAPTERS, Adapter, PluginError, PluginHost, normalize, register_adapter
from game_adaptation_chat import ask_about_adaptation


DOCUMENT = {'schema': 1, 'id': 'budget-test', 'name': '预算测试', 'description': '计算剩余金额。',
            'adapter': 'native_panel.v1', 'config': {
                'fields': [{'id': 'coins', 'label': '金币', 'min': 0, 'max': 500, 'default': 7}],
                'facts': [], 'outputs': [{'label': '余额', 'expression': {
                    'op': 'max', 'args': [0, {'op': 'subtract', 'args': [{'input': 'coins'}, 3]}]}}]}}


def test_plugin_install_enable_run_disable_and_reopen(tmp_path):
    host = PluginHost(tmp_path)
    manifest = host.install(DOCUMENT)
    key = manifest['id']
    with pytest.raises(PluginError):
        host.invoke(key, {}, {})
    host.enable(key, True)
    assert PluginHost(tmp_path).invoke(key, {'coins': '6'}, {}) == [('余额', 3)]
    with pytest.raises(PluginError):
        host.invoke(key, {'coins': 'NaN'}, {})
    with pytest.raises(PluginError):
        host.invoke(key, {'coins': '999'}, {})
    host.enable(key, False)
    with pytest.raises(PluginError):
        host.invoke(key, {}, {})
    host.uninstall(key)
    assert not PluginHost(tmp_path).installed


@pytest.mark.parametrize('altered', [
    {'adapter': 'shell'}, {'source': 'a.py'}, {'config': {'fields': [], 'facts': ['private_log'], 'outputs': []}},
    {'config': {'fields': [], 'facts': [], 'outputs': [{'label': 'x', 'expression': {'op': 'exec', 'args': []}}]}},
])
def test_unregistered_capabilities_are_rejected(altered):
    with pytest.raises(PluginError):
        normalize({**DOCUMENT, **altered})


def test_registered_adapter_does_not_need_changes_to_the_host(tmp_path, monkeypatch):
    import crownwatch_plugins as plugins

    monkeypatch.setattr(plugins, 'ADAPTERS', dict(ADAPTERS))
    called = []

    def run(config, parameters, facts):
        called.append(config)
        return [('验算', config['integer'] + facts['checks'])]

    register_adapter('fixture.add.v1', Adapter('验算', {'integer': 2}, lambda config: dict(config), run))
    manifest = {**DOCUMENT, 'adapter': 'fixture.add.v1', 'config': {'integer': 2}}
    host = PluginHost(tmp_path)
    host.install(manifest)
    assert not called
    host.enable(manifest['id'], True)
    assert host.invoke(manifest['id'], {}, {'checks': 4}) == [('验算', 6)]
    assert called == [{'integer': 2}]


class FakeEndpoint:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def open(self, request, timeout):
        assert timeout > 0
        body = json.loads(request.data)
        self.requests.append(body)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return BytesIO(json.dumps({'choices': [{'message': response}]}).encode())


def call(name, arguments, identity):
    return {'id': identity, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(arguments)}}


def ask(endpoint, tools, turns=()):
    return ask_about_adaptation('请看看游戏适配。', turns, '本地检查：未通过', key='fixture-token',
                                endpoint='https://api.deepseek.com', model='deepseek-flash',
                                language='zh', tools=tools, opener=endpoint)


def test_tools_and_plugin_draft_are_bounded_and_do_not_install(tmp_path):
    args = {key: DOCUMENT[key] for key in ('id', 'name', 'description', 'adapter')}
    args['config_json'] = json.dumps(DOCUMENT['config'])
    server = FakeEndpoint([
        {'tool_calls': [call('read_plugin_api', {}, 'first'), call('exec', {}, 'wrong')]},
        {'tool_calls': [call('draft_plugin', args, 'draft')]},
        {'content': '插件草稿已经可以预览。'},
    ])
    text, used, draft = ask(server, ('read_plugin_api', 'draft_plugin'), [('刚才的问题', '刚才的回答')])
    assert text and used == ('read_plugin_api', 'draft_plugin') and draft == DOCUMENT
    assert 'fixture-token' not in json.dumps(server.requests)
    assert server.requests[0]['messages'][1]['content'] == '刚才的问题'
    assert 'not enabled' in server.requests[1]['messages'][-1]['content']
    assert server.requests[-1]['tool_choice'] == 'none'
    assert not PluginHost(tmp_path).installed


def test_chat_only_and_service_error_take_single_request():
    plain = FakeEndpoint([{'content': '请先点开始检查。'}])
    reply, used, draft = ask(plain, ())
    assert reply and not used and draft is None and 'tools' not in plain.requests[0]
    failure = FakeEndpoint([HTTPError('https://api.deepseek.com', 429, '', {}, None)])
    with pytest.raises(ValueError, match='额度'):
        ask(failure, ('read_check',))
    assert len(failure.requests) == 1


def test_long_message_keeps_original_text_and_markdown():
    from crownwatch_ui.chat_transcript import markdown_runs

    question = '\n    ' + ('请检查这段输出。\n' * 2800) + '最后一行。\n'
    answer = '## 检查结果\n**完成**\n\n| 项目 | 状态 |\n| -- | -- |\n| 连接 | 就绪 |\n\n'
    answer += '```text\n<script>read-only</script>\n```'
    api = FakeEndpoint([{'content': answer}])
    returned, _, _ = ask_about_adaptation(question, (), '', key='fixture-token',
                                           endpoint='https://api.deepseek.com', model='deepseek-flash',
                                           language='zh', opener=api)
    assert api.requests[0]['messages'][-1]['content'] == question
    assert returned == answer
    runs = tuple(markdown_runs(returned))
    assert ('检查结果', ('heading',)) in runs
    assert ('完成', ('bold',)) in runs and ('\t│  ', ('table', 'separator')) in runs
    assert ('<script>read-only</script>\n', ('codeblock',)) in runs
