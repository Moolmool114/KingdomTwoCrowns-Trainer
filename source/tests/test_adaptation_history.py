import io
import json

import pytest

import game_adaptation as adaptation
import game_update_check as update


def fingerprint(family):
    return {'compatibility': {'verified': True, 'rule_set': 'game247',
                              'binding_family': family}, 'game_version': '2.4.7'}


OLD = fingerprint('ktc-game247-original')
NEW = fingerprint('ktc-game247-relocated')


def test_local_match_saves_previous_and_rechecks_selection(tmp_path, monkeypatch):
    history = adaptation.AdaptationHistory(tmp_path)
    monkeypatch.setattr(adaptation, 'check_installation',
                        lambda *_: (NEW, {'status': 'compatible', 'steam_build': '27119675'}))
    monkeypatch.setattr(adaptation, 'review_entries', lambda *_args, **_kw: pytest.fail('used API for a local match'))
    previous = adaptation.verified_rule(OLD)
    result = adaptation.run_adaptation(history, tmp_path, None, active=previous, source_build='R153',
                                       provider='DeepSeek', api={'key': 'must-not-be-used'})
    assert result['status'] == 'matched'
    assert history.get(result['id'])['previous'] == previous
    assert history.selection_for(NEW)['part'] == 'result'
    assert history.selection_for(OLD) is None
    with pytest.raises(ValueError):
        history.choose(result['id'], 'previous', NEW)
    assert history.selection_for(NEW)['part'] == 'result'
    history.choose(result['id'], 'previous', OLD)
    assert history.selection_for(OLD)['part'] == 'previous'
    history.use_automatic()
    assert history.selection_for(OLD) is None
    assert len(history.page()[0]) == 1


def test_api_is_called_after_backup_and_can_only_create_review_record(tmp_path, monkeypatch):
    history = adaptation.AdaptationHistory(tmp_path)
    active = adaptation.verified_rule(OLD)
    report = {'status': 'unverified', 'exports': [{'symbol': update.EXPORTS[0], 'observed_rva': 100}]}
    monkeypatch.setattr(adaptation, 'check_installation', lambda *_, **kw: ({}, {
        **report, 'export_observations': {update.EXPORTS[0]: 100}} if kw.get('observations') else report))
    def review(value, **keys):
        stored, = history.page()[0]
        assert stored['previous'] == active and stored['status'] == 'running'
        assert stored['bundled_interfaces']
        assert value == report and keys['key'] == 'secret-fixture'
        return {update.EXPORTS[0]: 100}
    monkeypatch.setattr(adaptation, 'review_exports', review)
    result = adaptation.run_adaptation(history, tmp_path, None, active=active, source_build='R153',
                                       provider='自定义', api={'key': 'secret-fixture'})
    assert result['status'] == 'reviewed' and result['result'] is None
    assert history.selected() is None and 'secret-fixture' not in json.dumps(result)
    with pytest.raises(ValueError):
        history.choose(result['id'], 'result', OLD)


def test_failed_backup_stops_scan_and_api(tmp_path, monkeypatch):
    history = adaptation.AdaptationHistory(tmp_path)
    def fail(*_):
        raise OSError('fixture: disk full')
    monkeypatch.setattr(adaptation, '_write_json', fail)
    monkeypatch.setattr(adaptation, 'check_installation', lambda *_: pytest.fail('check started without backup'))
    with pytest.raises(OSError):
        adaptation.run_adaptation(history, tmp_path, None, active=None, source_build='R153',
                                  provider='DeepSeek', api={'key':'fixture'})


def test_failed_review_adds_its_own_record_and_keeps_the_previous_choice(tmp_path, monkeypatch):
    history = adaptation.AdaptationHistory(tmp_path)
    monkeypatch.setattr(adaptation, 'check_installation', lambda *_: (OLD, {'status': 'verified'}))
    matched = adaptation.run_adaptation(history, tmp_path, None, active=None, source_build='R153',
                                        provider='本地检查')
    previous = history.saved_rule()
    monkeypatch.setattr(adaptation, 'check_installation', lambda *_: ({}, {'status': 'unverified', 'entries': [
        {'symbol': 'Forest.UpdateRegion', 'observed_rva': None, 'state': 'ambiguous'}]}))

    def timeout(*_args, **_kwargs):
        raise TimeoutError

    monkeypatch.setattr(adaptation, 'review_entries', timeout)
    failed = adaptation.run_adaptation(history, tmp_path, None, active=previous, source_build='R153',
                                       provider='Kimi', api={'key': 'fixture'})
    rows, count = history.page()
    assert [row['id'] for row in rows] == [failed['id'], matched['id']] and count == 2
    assert failed['status'] == 'api_failed' and failed['previous'] == previous
    assert history.selection_for(OLD)['record_id'] == matched['id']


@pytest.mark.parametrize('provider', [name for name in update.API_PROVIDERS if name != '自定义'])
def test_presets_speak_common_chat_protocol(provider):
    base, _ = update.API_PROVIDERS[provider]
    symbol = update.EXPORTS[0]
    report = {'status': 'unverified', 'exports': [{'symbol': symbol, 'observed_rva': 44}]}
    class Model:
        def open(self, request, timeout):
            assert request.full_url == base + '/chat/completions'
            assert request.get_header('Authorization') == 'Bearer fixture'
            body = json.loads(request.data)
            assert body['model'] == 'existing-model'
            assert ('thinking' in body) is (provider == 'DeepSeek')
            answer = {'candidates': [{'symbol': symbol, 'rva': 44}]}
            response = {'choices': [{'message': {'content': '```json\n' + json.dumps(answer) + '\n```'}}]}
            return io.BytesIO(json.dumps(response).encode())
    assert update.review_exports(report, 'fixture', opener=Model(), endpoint=base,
                                 model='existing-model') == {symbol: 44}


def test_custom_host_never_uses_old_deepseek_key(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'private')
    report = {'status': 'unverified', 'exports': [{'symbol': update.EXPORTS[0], 'observed_rva': 44}]}
    class Model:
        def open(self, *_args, **_kw):
            pytest.fail('sent credentials to another host')
    with pytest.raises(ValueError, match='API Key'):
        update.review_exports(report, opener=Model(), endpoint='https://example.test/v1')
