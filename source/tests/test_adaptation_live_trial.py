"""Live trial contracts with a controlled transport and fresh verification."""
from copy import deepcopy
from io import BytesIO
import json

import pytest

import game_adaptation_live_trial as trial
from game_adaptation_exercises import _sample
from game_adaptation import AdaptationHistory
from game_update_check import ENDPOINT


API = {'key': 'fixture-key', 'endpoint': ENDPOINT, 'model': 'deepseek-flash'}


class Endpoint:
    def __init__(self, *, wrong=False, omit=False):
        self.requests = []
        self.wrong = wrong
        self.omit = omit

    def open(self, request, timeout):
        body = json.loads(request.data)
        data = json.loads(body['messages'][1]['content'])
        self.requests.append(data)
        assert request.full_url == ENDPOINT and timeout > 0
        assert set(data) == {'catalog', 'targets'}
        assert all(set(row) == {'id', 'purpose'} for row in data['targets'])
        assert all(set(row) == {'id', 'public_export'} for row in data['catalog'])
        mapping = {row['public_export']: row['id'] for row in data['catalog']}
        choices = [{'target': name, 'candidate': mapping.get(symbol)}
                   for name, (symbol, _) in trial.TARGETS.items()]
        if self.wrong:
            choices[0]['candidate'] = choices[-1]['candidate']
        if self.omit:
            choices.pop()
        return BytesIO(json.dumps({'choices': [{'message': {'content':
                       json.dumps({'selections': choices})}}]}).encode())


def setup_game(monkeypatch, *, changes=False):
    game = _sample(True, 'a')
    exports = {name: 100 + index for index, name in enumerate((*trial.PURPOSES, *trial.DECOYS))}
    probes = []

    def probe(*_args, observations=False):
        assert observations
        probes.append(observations)
        current = _sample(True, 'b') if len(probes) == 2 and changes else game
        return deepcopy(current), {'status': 'compatible', 'steam_build': 'fixture',
                                   'export_observations': exports.copy()}

    monkeypatch.setattr(trial, 'check_installation', probe)
    return game, probes


def run(tmp_path, case, endpoint):
    return trial.run_live_trial(tmp_path, tmp_path, case, approval_directory=tmp_path, source_build='R155',
                                provider='fixture', api=API, opener=endpoint)


def test_real_trial_contract_keeps_regular_history_separate(tmp_path, monkeypatch):
    game, probes = setup_game(monkeypatch)
    endpoint = Endpoint()
    result, switched = run(tmp_path, 'complete', endpoint)
    assert switched and result['status'] == 'matched' and result['exercise_case'] == 'complete'
    assert set(result['candidate_status']) == set(trial.PURPOSES)
    assert set(result['candidate_status'].values()) == {'match'}
    assert trial.live_history(tmp_path).selection_for(game)['record_id'] == result['id']
    assert len(probes) == 2 and len(endpoint.requests) == 1

    previous = trial.live_history(tmp_path).selected()
    failed, switched = run(tmp_path, 'missing', endpoint)
    reopened = trial.live_history(tmp_path)
    assert not switched and failed['status'] == 'candidate_rejected' and failed['exercise_case'] == 'missing'
    assert list(failed['candidate_status'].values()).count('missing') == 2
    assert reopened.selected() == previous and reopened.get(failed['id']) == failed
    assert reopened.page()[1] == 3 and AdaptationHistory(tmp_path).page()[1] == 0


@pytest.mark.parametrize('endpoint, expected', [(Endpoint(wrong=True), 'rejected'), (Endpoint(omit=True), 'missing')])
def test_wrong_or_omitted_slot_does_not_activate_the_trial(tmp_path, monkeypatch, endpoint, expected):
    setup_game(monkeypatch)
    result, switched = run(tmp_path, 'complete', endpoint)
    assert not switched and result['status'] == 'candidate_rejected'
    assert expected in result['candidate_status'].values()
    assert trial.live_history(tmp_path).selected()['id'] != result['id']


def test_build_change_after_reply_prevents_activation(tmp_path, monkeypatch):
    setup_game(monkeypatch, changes=True)
    result, switched = run(tmp_path, 'complete', Endpoint())
    assert not switched and result['status'] == 'check_failed'
    assert result['exercise_case'] == 'complete'
    assert trial.live_history(tmp_path).selected()['id'] != result['id']
