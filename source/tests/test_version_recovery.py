"""Recovery tests use fake game directories and a temporary mode profile only."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('version_recovery', ROOT / 'tools/restore_archived_version.py')
recovery = importlib.util.module_from_spec(spec); spec.loader.exec_module(recovery)
ARCHIVE = ROOT / 'version_archives/2026-10-13_v3.0.0_R29_双架构前独立版'


def fixture(tmp_path, other=False):
    game = tmp_path / 'game'; game.mkdir()
    data = {'KingdomTwoCrowns.exe': b'original-game', 'GameAssembly.dll': b'original-assembly',
            'KingdomTrainer.exe': b'current-trainer', 'trainer_core.dll': b'current-core',
            'doorstop_config.ini': b'[General]\nenabled = true\n',
            'BepInEx/config/KingdomTrainer.engine.json': b'{"schema":1,"mode":"plugin"}',
            'BepInEx/plugins/KingdomTrainer/KingdomBridge.dll': b'our-bridge'}
    if other: data['BepInEx/plugins/Other/Other.dll'] = b'foreign-plugin'
    for name, value in data.items():
        path = game / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(value)
    record = {'schema': 1, 'root': str(game.resolve()), 'owned_loader': True,
              'backup': '.kingdom-trainer/backups/initial',
              'files': [{'path': n, 'installed': hashlib.sha256(data[n]).hexdigest(), 'previous': None}
                        for n in ('doorstop_config.ini', 'BepInEx/config/KingdomTrainer.engine.json')]}
    record_path = game / '.kingdom-trainer/bridge-install.json'; record_path.parent.mkdir(parents=True)
    record_path.write_text(json.dumps(record), encoding='utf-8')
    profile = tmp_path / 'profile/engine_mode.json'; profile.parent.mkdir()
    profile.write_bytes(b'{"schema":1,"mode":"plugin","pending":null}')
    return game, data, profile


def test_r29_restore_disables_bridge_and_preserves_before_files(tmp_path):
    game, before, profile = fixture(tmp_path)
    saved = recovery.restore(ARCHIVE, game, game_running=lambda: False, profile=profile)
    assert (game / 'KingdomTrainer.exe').read_bytes() == (ARCHIVE / 'release/KingdomTrainer.exe').read_bytes()
    assert (game / 'trainer_core.dll').read_bytes() == (ARCHIVE / 'release/trainer_core.dll').read_bytes()
    assert json.loads((game / 'BepInEx/config/KingdomTrainer.engine.json').read_text())['mode'] == 'external'
    assert b'enabled = false' in (game / 'doorstop_config.ini').read_bytes()
    assert json.loads(profile.read_text())['mode'] == 'external'
    assert (saved / 'KingdomTrainer.exe.before').read_bytes() == before['KingdomTrainer.exe']
    for name in ('GameAssembly.dll', 'KingdomTwoCrowns.exe'):
        assert (game / name).read_bytes() == before[name]


def test_shared_loader_and_other_plugins_are_preserved(tmp_path):
    game, before, profile = fixture(tmp_path, other=True)
    recovery.restore(ARCHIVE, game, game_running=lambda: False, profile=profile)
    assert (game / 'doorstop_config.ini').read_bytes() == before['doorstop_config.ini']
    assert (game / 'BepInEx/plugins/Other/Other.dll').read_bytes() == b'foreign-plugin'
    assert json.loads((game / 'BepInEx/config/KingdomTrainer.engine.json').read_text())['mode'] == 'external'


def test_r31_restore_keeps_matching_offline_component_package(tmp_path):
    game, before, profile = fixture(tmp_path)
    archive = ROOT / 'version_archives/2026-10-13_v3.0.0_R31_双架构版'
    recovery.restore(archive, game, game_running=lambda: False, profile=profile)
    for name in ('KingdomTrainer.exe', 'trainer_core.dll', 'KingdomBridge_Components.zip'):
        assert recovery.digest(game / name) == recovery.digest(archive / 'release' / name)
    assert json.loads(profile.read_text())['mode'] == 'external'
    assert (game / 'GameAssembly.dll').read_bytes() == before['GameAssembly.dll']


@pytest.mark.parametrize('checkpoint',('2026-10-14_v3.0.0_R32_修理前完整回档','2026-10-13_v3.0.0_R33_补全回档','2026-10-13_v3.0.0_R34_核查修复','2026-10-14_v3.0.0_R35_地图全面核查修复'))
def test_completed_checkpoint_restores_only_trainer_files(tmp_path,checkpoint):
    game,before,profile=fixture(tmp_path)
    archive=ROOT/'version_archives'/checkpoint
    recovery.restore(archive,game,game_running=lambda:False,profile=profile)
    for name in ('KingdomTrainer.exe','trainer_core.dll','KingdomBridge_Components.zip'):
        assert recovery.digest(game/name)==recovery.digest(archive/'release'/name)
    assert (game/'GameAssembly.dll').read_bytes()==before['GameAssembly.dll']
    assert json.loads(profile.read_text())['mode']=='external'


def test_running_game_blocks_changes(tmp_path):
    game, before, profile = fixture(tmp_path)
    with pytest.raises(RuntimeError): recovery.restore(ARCHIVE, game, game_running=lambda: True, profile=profile)
    assert not (game / 'version_archives').exists()
    for name, data in before.items(): assert (game / name).read_bytes() == data


def test_locked_exe_rolls_back_core_and_mode_configuration(tmp_path, monkeypatch):
    game, before, profile = fixture(tmp_path)
    record_path = game / '.kingdom-trainer/bridge-install.json'; record = record_path.read_bytes()
    old_profile = profile.read_bytes(); replace = os.replace
    def fail(source, target):
        if Path(target) == game / 'KingdomTrainer.exe': raise PermissionError('simulated EXE lock')
        return replace(source, target)
    monkeypatch.setattr(recovery.os, 'replace', fail)
    with pytest.raises(PermissionError): recovery.restore(ARCHIVE, game, game_running=lambda: False, profile=profile)
    for name, data in before.items(): assert (game / name).read_bytes() == data
    assert record_path.read_bytes() == record and profile.read_bytes() == old_profile


def test_later_foreign_change_is_preserved_on_failed_restore(tmp_path, monkeypatch):
    game, before, profile = fixture(tmp_path)
    replace = os.replace
    def fail(source, target):
        if Path(target) == game / 'KingdomTrainer.exe':
            (game / 'doorstop_config.ini').write_bytes(b'foreign-change-during-restore')
            raise PermissionError('simulated EXE lock')
        return replace(source, target)
    monkeypatch.setattr(recovery.os, 'replace', fail)
    with pytest.raises(RuntimeError, match='其他程序更改'):
        recovery.restore(ARCHIVE, game, game_running=lambda: False, profile=profile)
    assert (game / 'doorstop_config.ini').read_bytes() == b'foreign-change-during-restore'
    assert list((game / 'version_archives').glob('recovery_before_*'))
