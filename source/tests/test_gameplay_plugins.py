from copy import deepcopy
import json
from pathlib import Path
import subprocess

import pytest
from conftest import compiler_setup

import gameplay_plugins as rules
from crownwatch_plugins import PluginError, PluginHost, normalize
from game_adaptation_chat import tool_result


@pytest.fixture
def document():
    return {'schema': 1, 'id': 'daytime-riding', 'name': '白天骑乘', 'description': '白天跑快一点。',
            'adapter': rules.ADAPTER, 'config': deepcopy(rules.CONTRACT['config_example'])}


def test_monarch_speed_receipt_does_not_count_a_peer_as_applied():
    import ctypes as C
    from types import SimpleNamespace
    import monarch_speed as speed

    def apply(multiplier,output):
        receipt=C.cast(output,C.POINTER(speed._Receipt)).contents
        receipt.active_multiplier=multiplier.value;receipt.coop=1;receipt.rollback=-1
        receipt.players[0].status=2
        receipt.players[1].status=7;receipt.players[1].walk=3;receipt.players[1].run=6
        return 1

    result=speed.apply_speed(SimpleNamespace(Core_IsAttached=lambda:True,Core_SetMonarchSpeedWithEvidence=apply),1.5)
    assert C.sizeof(speed._Receipt)==36 and result['accepted']
    assert speed.confirmed_players(result)=='P2' and 'P1' in speed.coop_feedback(result)
    assert result['players'][0]['control']=='other_end' and result['remote_acknowledged'] is None


def test_draft_and_install_require_the_players_enable_action(tmp_path, document):
    host = PluginHost(tmp_path)
    contract = tool_result('read_plugin_api', {}, None, [])['adapters'][rules.ADAPTER]
    assert contract['effects']['mount.speed']['factor'] == [.5, 3.]
    args = {key: document[key] for key in ('id', 'name', 'description', 'adapter')}
    args['config_json'] = json.dumps(document['config'])
    draft = tool_result('draft_plugin', args, None, [])['draft']
    assert draft == document and not host.path.exists()
    key = host.install(draft)['id']
    assert host.gameplay is None and not host.installed[key]['enabled']
    host.enable(key, True)
    assert PluginHost(tmp_path).gameplay == (key, document['config'])
    with pytest.raises(PluginError):
        host.invoke(key, {}, {})
    other = host.install({**draft, 'id': 'other-riding'})['id']
    with pytest.raises(PluginError):
        host.enable(other, True)
    host.uninstall(key)
    host.enable(other, True)
    assert PluginHost(tmp_path).gameplay[0] == other


@pytest.mark.parametrize('invalid', [float('nan'), float('inf'), True, -1, 3.01, '1.25'])
def test_reject_bad_factors(document, invalid):
    document['config']['rules'][0]['effect']['factor'] = invalid
    with pytest.raises(PluginError):
        normalize(document)


def test_recipe_preserves_rule_order_and_handles_midnight(document):
    config = document['config']
    config['rules'].insert(0, {'when': [{'fact': 'game.hour', 'op': 'interval', 'value': [20, 5]}],
                               'effect': {'target': 'mount.speed', 'factor': .75}})
    assert rules.choose_factor(config, {'game.day': 4, 'game.hour': 7}) == 1.25
    assert rules.choose_factor(config, {'game.day': 3, 'game.hour': 7}) == 1
    assert rules.choose_factor(config, {'game.day': 3, 'game.hour': 0}) == .75
    assert rules.choose_factor(config, {'game.day': 4, 'game.hour': 5}) == 1
    assert rules.choose_factor(config, {'game.day': 4, 'game.hour': 19}) == 1
    config['rules'][0]['when'][0]['fact'] = 'save.address'
    with pytest.raises(PluginError):
        normalize(document)


class Game:
    pid = 10
    _process_generation = 2
    monarch_speed_multiplier = 1.
    scene = ('managers', 'kingdom', 'game', 'player')
    mount = (32, 64)
    original = (2., 4.)
    hour = 7
    day = 4
    solo = True
    may_restore = True

    def __init__(self):
        self.speed = self.original
        self.calls = []

    def scene_identity(self):
        return self.scene

    def sample(self, ready):
        if ready and self.solo:
            return ((self.pid, self._process_generation, self.scene, self.mount),
                    {'game.hour': self.hour, 'game.day': self.day}, self.speed)

    def _apply_plugin_mount_factor(self, scene, mount, factor):
        assert scene == self.scene and mount == self.mount
        self.calls.append(factor)
        self.speed = tuple(v * factor for v in self.original)
        return True

    def _clear_plugin_mount_factor(self):
        self.calls.append('clear')
        if self.may_restore:
            self.speed = self.original
        return self.may_restore


@pytest.fixture
def runtime(tmp_path, document, monkeypatch):
    host = PluginHost(tmp_path)
    host.install(document)
    monkeypatch.setattr(rules, 'sample_context', lambda game, ready: game.sample(ready))
    monkeypatch.setattr(rules, 'sample_mount', lambda game, scene: (*game.mount, game.speed))
    return host, rules.GameplayPlugins(host), Game()


def test_solo_lifecycle_and_restore_retry(runtime):
    host, worker, game = runtime
    key = next(iter(host.installed))
    assert not worker.wanted(0)
    host.enable(key, True)
    worker.step(game, False, 0)
    assert not game.calls and not worker.wanted(.1)
    worker.step(game, True, .25)
    assert game.speed == (2.5, 5.) and game.calls == [1.25]
    worker.step(game, True, .50)
    assert game.calls == [1.25]
    game.solo = False
    worker.step(game, True, .75)
    assert game.speed == (2., 4.) and not worker.lease
    game.solo = True
    game.hour = 20
    worker.step(game, True, 1.)
    assert game.speed == (2., 4.)
    game.hour = 7
    worker.step(game, True, 1.25)
    host.enable(key, False)
    game.may_restore = False
    worker.step(game, True, 1.5)
    assert game.speed == (2.5, 5.) and worker.lease and worker.wanted(1.75)
    game.may_restore = True
    worker.step(game, False, 1.75)
    assert game.speed == (2., 4.) and not worker.lease and not worker.wanted(2.)


def test_manual_speed_wins_and_new_process_drops_its_old_lease(runtime):
    host, worker, game = runtime
    key = next(iter(host.installed))
    host.enable(key, True)
    worker.step(game, True, 0)
    worker.manual_speed_changed(game.scene_identity())
    game.speed = (2., 4.)  # Native manual setter has taken ownership.
    worker.step(game, True, .25)
    assert game.calls == [1.25]
    host.enable(key, False)
    host.enable(key, True)
    worker.step(game, True, .5)
    assert game.calls == [1.25, 1.25]
    game._process_generation += 1
    game.speed = (2., 4.)
    host.uninstall(key)
    worker.step(game, False, .75)
    assert not worker.lease and 'clear' not in game.calls


def test_rollback_guide_has_verified_manifest_backup_and_real_figures():
    from crownwatch_ui.help_content import guide_content

    guide = guide_content()
    walk = next(row for row in guide['walkthroughs'] if row['id'] == 'how-steam-rollback')
    assert '损坏' in walk['warning'][0] and 'corrupted' in walk['warning'][1]
    assert 'global-v35' in walk['steps'][0][1][0]
    assert 'download_depot 701160 701161 8605794640540971840' in walk['steps'][4][1][0]
    gallery = Path(__file__).resolve().parents[1] / 'docs/compatibility'
    assert all((gallery / f'{name}.png').is_file() for _, name in walk['pictures'])


def test_native_mount_ownership_failure_and_restore(tmp_path):
    setup = compiler_setup()
    if not setup.is_file():
        pytest.skip('Native checks require the Windows MSVC toolchain.')
    test = Path(__file__).with_name('native_gameplay_plugins.cpp')
    output = tmp_path / 'plugin-core-test.exe'
    command = f'call "{setup}" >nul && cl.exe /nologo /EHsc /O2 "{test}" /Fe"{output}"'
    build = subprocess.run(command, shell=True, cwd=tmp_path, capture_output=True, timeout=120)
    assert build.returncode == 0, build.stdout + build.stderr
    result = subprocess.run([str(output)], capture_output=True, timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
