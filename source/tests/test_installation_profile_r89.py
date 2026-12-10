"""Isolated synthetic profiles only; no application, GUI, or game is started."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

def test_frozen_executable_keeps_clean_profile_when_only_exe_is_copied(tmp_path,monkeypatch):
    import installation_profile as profile
    bundle=tmp_path/'bundle';bundle.mkdir()
    (bundle/profile.POLICY_FILE).write_text('{"schema":1,"mode":"installation"}',encoding='utf8')
    install=tmp_path/'only-executable';install.mkdir()
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    monkeypatch.setattr(profile.sys,'frozen',True,raising=False)
    monkeypatch.setattr(profile.sys,'_MEIPASS',str(bundle),raising=False)
    root=profile.installation_root(install)
    assert root is not None and root.parent==tmp_path/'local/Crownwatch/installations'
    assert (install/profile.IDENTITY_FILE).exists()

import installation_profile as profile


def release(directory):
    directory.mkdir(parents=True)
    (directory / profile.POLICY_FILE).write_text(
        json.dumps({'schema': 1, 'mode': 'installation'}), encoding='utf-8')
    return directory


def test_legacy_paths_remain_unchanged_without_policy(tmp_path, monkeypatch):
    app = tmp_path / 'old-release'
    app.mkdir()
    local = tmp_path / 'local'
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr(profile, '_application_directory', lambda: app)
    assert profile.installation_root() is None
    assert profile.preferences_path() == local / 'kingdom_trainer_user_preferences.json'
    assert profile.data_directory() == local / 'KingdomTrainer'
    assert not (app / profile.IDENTITY_FILE).exists()
    assert not local.exists()


def test_extractions_are_separate_and_existing_profile_survives_restart(tmp_path, monkeypatch):
    local = tmp_path / 'local'
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    first = release(tmp_path / 'first')
    second = release(tmp_path / 'second')
    root_a = profile.installation_root(first)
    root_b = profile.installation_root(second)
    assert root_a != root_b
    assert profile.installation_root(first) == root_a
    assert root_a.parent == local / 'Crownwatch' / 'installations'
    marker = json.loads((first / profile.IDENTITY_FILE).read_text(encoding='utf-8'))
    assert marker == {'schema': 1, 'installation_id': root_a.name}
    root_a.mkdir(parents=True)
    (root_a / 'test-setting.json').write_text('{"value": 17}', encoding='utf-8')

    # A separate interpreter sees the same ID and profile after a restart.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    result = subprocess.run([sys.executable, '-c',
        'import installation_profile as p,sys; print(p.installation_root(sys.argv[1]))', str(first)],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True, check=True)
    assert Path(result.stdout.strip()) == root_a
    assert json.loads((root_a / 'test-setting.json').read_text(encoding='utf-8'))['value'] == 17


def test_concurrent_first_access_creates_one_complete_identity(tmp_path, monkeypatch):
    app = release(tmp_path / 'app')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    with ThreadPoolExecutor(max_workers=16) as executor:
        paths = list(executor.map(lambda _: profile.installation_root(app), range(96)))
    assert len(set(paths)) == 1
    marker = json.loads((app / profile.IDENTITY_FILE).read_text(encoding='utf-8'))
    assert marker['installation_id'] == paths[0].name
    assert not list(app.glob('.crownwatch-installation-*.tmp'))


def test_concurrent_processes_agree_on_one_installation(tmp_path, monkeypatch):
    app = release(tmp_path / 'app')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    code = 'import installation_profile as p,sys; print(p.installation_root(sys.argv[1]))'
    children = [subprocess.Popen([sys.executable, '-c', code, str(app)],
        cwd=Path(__file__).resolve().parents[1], env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(8)]
    outputs = []
    for child in children:
        stdout, stderr = child.communicate(timeout=20)
        assert child.returncode == 0, stderr
        outputs.append(stdout.strip())
    assert len(set(outputs)) == 1
    assert Path(outputs[0]).name == json.loads((app / profile.IDENTITY_FILE).read_text(encoding='utf-8'))['installation_id']


def test_unwritable_installation_uses_stable_isolated_path(tmp_path, monkeypatch):
    app = release(tmp_path / 'app')
    local = tmp_path / 'local'
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    with patch.object(profile.tempfile, 'NamedTemporaryFile', side_effect=PermissionError('read-only')):
        fallback = profile.installation_root(app)
    assert fallback.parent == local / 'Crownwatch' / 'installations'
    assert fallback.name.startswith('path-')
    assert not (app / profile.IDENTITY_FILE).exists()
    (fallback / 'test-setting').write_text('retained', encoding='utf-8')
    # Even if permissions later improve, do not switch to a new random ID.
    assert profile.installation_root(app) == fallback
    assert (fallback / 'test-setting').read_text(encoding='utf-8') == 'retained'
    assert not (app / profile.IDENTITY_FILE).exists()
    assert Path(next_process_paths(app)['root']) == fallback
    assert not (app / profile.IDENTITY_FILE).exists()


@pytest.mark.parametrize('value', ['bad json', '{}', '{"schema":1,"mode":"legacy"}',
                                   '{"schema":true,"mode":"installation"}'])
def test_bad_policy_never_falls_back_to_shared_legacy(tmp_path, monkeypatch, value):
    app = tmp_path / 'app'
    app.mkdir()
    (app / profile.POLICY_FILE).write_text(value, encoding='utf-8')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    with pytest.raises(profile.ProfileError):
        profile.installation_root(app)
    assert not (tmp_path / 'local').exists()


def test_bad_identity_does_not_reuse_legacy_or_generate_new_id(tmp_path, monkeypatch):
    app = release(tmp_path / 'app')
    marker = app / profile.IDENTITY_FILE
    marker.write_text('{"schema":1,"installation_id":"../../other"}', encoding='utf-8')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    with pytest.raises(profile.ProfileError):
        profile.installation_root(app)
    assert marker.read_text(encoding='utf-8').endswith('"../../other"}')
    assert not (tmp_path / 'local' / 'KingdomTrainer').exists()
    assert not (tmp_path / 'local' / 'kingdom_trainer_user_preferences.json').exists()


def test_frozen_program_uses_executable_directory_not_unpack_directory(tmp_path, monkeypatch):
    app = release(tmp_path / 'app')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(app / 'KingdomTrainer.exe'))
    monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path / 'unpacked'), raising=False)
    assert profile._application_directory() == app
    assert profile.installation_root().parent == tmp_path / 'local' / 'Crownwatch' / 'installations'


def test_consent_receipt_in_legacy_location_does_not_suppress_new_guide(tmp_path, monkeypatch):
    from consent_records import ConsentStore, METHOD
    from dialog_layout import GUIDE_REVISION
    from startup_agreement import AGREEMENT_VERSION, agreement_document, notice_required, store_for

    local = tmp_path / 'local'
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    legacy = ConsentStore(local / 'Crownwatch' / 'agreements')
    document = agreement_document('zh')
    receipt = legacy.record(document, document['confirmation_phrase'], {'version': 'synthetic'}, {'end_reached': True})
    payload = receipt['payload']
    prefs = {'agreement_version': AGREEMENT_VERSION, 'agreement_accepted': True,
             'agreement_method': METHOD, 'agreement_receipt_id': payload['record_id'],
             'agreement_sha256': payload['agreement_sha256'], 'agreement_language': 'zh',
             'release_guide_revision': GUIDE_REVISION, 'no_remind': True}
    assert not notice_required(prefs, legacy)
    app = release(tmp_path / 'new-release')
    monkeypatch.setattr(profile, '_application_directory', lambda: app)
    class Owner:
        def _get_user_preferences_path(self):
            return profile.preferences_path()
    new_store = store_for(Owner())
    assert new_store.directory == profile.installation_root() / 'Crownwatch' / 'agreements'
    assert notice_required({}, new_store)
    assert notice_required(prefs, new_store)


def test_fresh_profile_does_not_read_synthetic_legacy_preferences_or_memory(tmp_path, monkeypatch):
    from camp_preference import CampPreference,persistent_preference_path
    from feature_memory import FeatureMemory, MEMORY_EXEMPT_CHEATS
    import feedback
    import ui_language

    local = tmp_path / 'local'
    legacy_data = local / 'KingdomTrainer'
    legacy_data.mkdir(parents=True)
    old_preferences = local / 'kingdom_trainer_user_preferences.json'
    old_preferences.write_text('{"ui_language":"en","window_opacity":35}', encoding='utf-8')
    old_memory = legacy_data / 'feature_memory.json'
    old_memory.write_text('{"schema":1,"enabled":true,"mode":"global","profiles":{},"global":{}}', encoding='utf-8')
    old_camp = legacy_data / 'camp_preference.json'
    old_camp.write_text('{"schema":1,"enabled":true}', encoding='utf-8')
    original = [p.read_bytes() for p in (old_preferences, old_memory, old_camp)]
    app = release(tmp_path / 'new-release')
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr(profile, '_application_directory', lambda: app)

    root = profile.installation_root()
    assert profile.preferences_path() == root / old_preferences.name
    assert feedback.data_directory() == root / 'KingdomTrainer'
    fresh_memory = FeatureMemory(feedback.data_directory() / 'feature_memory.json')
    fresh_camp = CampPreference(persistent_preference_path())
    assert fresh_memory.data == {'schema': 1, 'guard': True, 'enabled': False,
                                 'mode': 'save', 'profiles': {}, 'global': {}}
    assert fresh_camp.enabled and fresh_camp.known
    assert 'preserve_camps' in MEMORY_EXEMPT_CHEATS

    root.mkdir(parents=True)
    profile.preferences_path().write_text('{"ui_language":"zh"}', encoding='utf-8')
    monkeypatch.setattr(ui_language, '_locale', 'zh')
    assert ui_language.bootstrap(object(), args=[]) == 'zh'
    assert [p.read_bytes() for p in (old_preferences, old_memory, old_camp)] == original


def test_language_save_uses_installation_preferences(tmp_path, monkeypatch):
    import ui_language

    local = tmp_path / 'local'
    local.mkdir()
    old_preferences = local / 'kingdom_trainer_user_preferences.json'
    old_preferences.write_text('{"ui_language":"en","sentinel":1}', encoding='utf-8')
    original = old_preferences.read_bytes()
    app = release(tmp_path / 'new-release')
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr(profile, '_application_directory', lambda: app)
    monkeypatch.setattr(ui_language, '_locale', 'en')
    monkeypatch.setattr(ui_language, '_refresh', lambda *a, **k: None)
    monkeypatch.setattr(ui_language, '_unpatch', lambda: None)
    monkeypatch.setattr(ui_language, '_bindings', {})
    class Root:
        pass
    ui_language.set_language(Root(), 'zh', persist=True)
    assert json.loads(profile.preferences_path().read_text(encoding='utf-8')) == {'ui_language': 'zh'}
    assert old_preferences.read_bytes() == original


def next_process_paths(app):
    code = ('import json,sys; from pathlib import Path; import installation_profile as p; '
            'from feature_memory import FeatureMemory; from camp_preference import CampPreference,persistent_preference_path; '
            'from startup_agreement import notice_required; '
            'p._application_directory=lambda:Path(sys.argv[1]); '
            'm=FeatureMemory(p.data_directory()/"feature_memory.json"); '
            'c=CampPreference(persistent_preference_path()); '
            'print(json.dumps({"root":str(p.installation_root()),"prefs":str(p.preferences_path()),'
            '"data":str(p.data_directory()),"memory_enabled":m.data["enabled"],'
            '"memory_profiles":m.data["profiles"],"camp_enabled":c.enabled,"camp_known":c.known,'
            '"first_notice_required":notice_required({})}))')
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    result = subprocess.run([sys.executable, '-c', code, str(app)],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True,
        text=True, check=True, timeout=20)
    return json.loads(result.stdout)


def test_reset_rotates_only_next_process_and_keeps_old_files(tmp_path, monkeypatch):
    local = tmp_path / 'local'
    app = release(tmp_path / 'app')
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr(profile, '_application_directory', lambda: app)
    old = profile.installation_root()
    old_paths = {
        old / 'kingdom_trainer_user_preferences.json': '{"no_remind":true}',
        old / 'KingdomTrainer' / 'camp_preference.json': '{"schema":1,"enabled":true}',
        old / 'KingdomTrainer' / 'feature_memory.json': '{"schema":1,"enabled":true}',
        old / 'KingdomTrainer' / 'save_vault' / 'synthetic.save': 'synthetic old recovery point',
        old / 'Crownwatch' / 'agreements' / 'synthetic.json': '{"synthetic":"old receipt"}',
    }
    for path, content in old_paths.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    new = profile.reset_for_next_launch()
    assert new != old and new.is_dir() and list(new.iterdir()) == []
    assert profile.installation_root() == old
    assert profile.preferences_path() == old / 'kingdom_trainer_user_preferences.json'
    assert profile.data_directory() == old / 'KingdomTrainer'
    # A delayed write stays in the old profile after the reset request.
    old_paths[old / 'KingdomTrainer' / 'camp_preference.json'] = '{"schema":1,"enabled":false}'
    (old / 'KingdomTrainer' / 'camp_preference.json').write_text(
        old_paths[old / 'KingdomTrainer' / 'camp_preference.json'], encoding='utf-8')
    paths = next_process_paths(app)
    assert Path(paths['root']) == new
    assert Path(paths['prefs']) == new / 'kingdom_trainer_user_preferences.json'
    assert Path(paths['data']) == new / 'KingdomTrainer'
    assert not paths['memory_enabled'] and not paths['memory_profiles']
    assert not paths['camp_enabled'] and not paths['camp_known'] and paths['first_notice_required']
    assert list(new.iterdir()) == []
    assert all(path.read_text(encoding='utf-8') == content for path, content in old_paths.items())


def test_reset_enables_clean_profile_for_legacy_without_writing_policy(tmp_path, monkeypatch):
    local = tmp_path / 'local'
    app = tmp_path / 'old-release'
    app.mkdir()
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr(profile, '_application_directory', lambda: app)
    prefs = local / 'kingdom_trainer_user_preferences.json'
    prefs.parent.mkdir(parents=True)
    prefs.write_text('{"ui_language":"en","synthetic":true}', encoding='utf-8')
    old_memory = local / 'KingdomTrainer' / 'feature_memory.json'
    old_memory.parent.mkdir()
    old_memory.write_text('{"schema":1,"enabled":true}', encoding='utf-8')
    old_camp = local / 'KingdomTrainer' / 'camp_preference.json'
    old_camp.write_text('{"schema":1,"enabled":true}', encoding='utf-8')
    old_vault = local / 'KingdomTrainer' / 'save_vault' / 'synthetic.save'
    old_vault.parent.mkdir()
    old_vault.write_text('synthetic recovery point', encoding='utf-8')
    old_receipt = local / 'Crownwatch' / 'agreements' / 'synthetic.json'
    old_receipt.parent.mkdir(parents=True)
    old_receipt.write_text('synthetic agreement', encoding='utf-8')
    assert profile.installation_root() is None
    selected = profile.reset_for_next_launch()
    assert profile.installation_root() is None and profile.preferences_path() == prefs
    assert not (app / profile.POLICY_FILE).exists()
    assert not (app / profile.IDENTITY_FILE).exists()
    paths = next_process_paths(app)
    assert Path(paths['root']) == selected
    assert Path(paths['prefs']) == selected / prefs.name
    assert Path(paths['data']) == selected / 'KingdomTrainer'
    assert not paths['memory_enabled'] and not paths['memory_profiles']
    assert paths['camp_enabled'] and paths['camp_known'] and paths['first_notice_required']
    assert list(selected.iterdir()) == []
    assert prefs.read_text(encoding='utf-8') == '{"ui_language":"en","synthetic":true}'
    assert old_memory.read_text(encoding='utf-8') == '{"schema":1,"enabled":true}'
    assert old_camp.read_text(encoding='utf-8') == '{"schema":1,"enabled":true}'
    assert old_vault.read_text(encoding='utf-8') == 'synthetic recovery point'
    assert old_receipt.read_text(encoding='utf-8') == 'synthetic agreement'


def test_camp_whitelist_survives_new_install_and_reset_until_its_own_button(tmp_path,monkeypatch):
    from camp_preference import CampPreference,persistent_preference_path
    from advanced_rules_ui import AdvancedRulesUI
    local=tmp_path/'local';app=release(tmp_path/'app')
    monkeypatch.setenv('LOCALAPPDATA',str(local))
    monkeypatch.setattr(profile,'_application_directory',lambda:app)
    store=CampPreference(persistent_preference_path());store.set_enabled(True)
    owner=AdvancedRulesUI();owner.log=lambda *a:None;owner.init_camp_preference()
    assert owner._camp_preference.enabled
    old=profile.installation_root();new=profile.reset_for_next_launch()
    assert old!=new and next_process_paths(app)['camp_enabled']
    other=release(tmp_path/'other-app')
    assert next_process_paths(other)['camp_enabled']
    store.set_enabled(False)
    assert not next_process_paths(app)['camp_enabled'] and not next_process_paths(other)['camp_enabled']


def test_reset_write_failure_is_propagated_and_does_not_change_selection(tmp_path, monkeypatch):
    app = release(tmp_path / 'app')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    old = profile.installation_root(app)
    with patch.object(profile, '_write_route', side_effect=PermissionError('read-only')):
        with pytest.raises(PermissionError, match='read-only'):
            profile.reset_for_next_launch(app)
    assert profile.installation_root(app) == old
    assert Path(next_process_paths(app)['root']) == old


def test_failed_atomic_reset_preserves_previous_route(tmp_path, monkeypatch):
    app = release(tmp_path / 'app')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    old = profile.installation_root(app)
    selected = profile.reset_for_next_launch(app)
    with patch.object(profile.os, 'replace', side_effect=PermissionError('injected replace failure')):
        with pytest.raises(PermissionError, match='injected replace failure'):
            profile.reset_for_next_launch(app)
    assert profile.installation_root(app) == old
    assert Path(next_process_paths(app)['root']) == selected
    assert not list((tmp_path / 'local' / 'Crownwatch' / 'installations').glob('.crownwatch-route-*.tmp'))


def test_corrupt_route_never_silently_reuses_legacy(tmp_path, monkeypatch):
    app = tmp_path / 'old-release'
    app.mkdir()
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    _, installations, path_id, _ = profile._context(app)
    installations.mkdir(parents=True)
    (installations / (path_id + '.route.json')).write_text('{"schema":1}', encoding='utf-8')
    with pytest.raises(profile.ProfileError):
        profile.installation_root(app)


def test_reset_route_does_not_follow_new_extraction_at_same_path(tmp_path, monkeypatch):
    app = release(tmp_path / 'app')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    old = profile.installation_root(app)
    reset = profile.reset_for_next_launch(app)
    assert Path(next_process_paths(app)['root']) == reset
    # Synthetic marker removal models a fresh archive extraction, not an upgrade.
    (app / profile.IDENTITY_FILE).unlink()
    fresh = Path(next_process_paths(app)['root'])
    assert fresh != old and fresh != reset
    assert reset.is_dir()
