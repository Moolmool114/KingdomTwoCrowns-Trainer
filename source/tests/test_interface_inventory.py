from types import SimpleNamespace

from game_entry_evidence import ENTRY_LABELS, ENTRY_VALIDATORS
from game_fingerprint import CORE_ENTRY_SLOTS, CORE_FILES, RESERVED_CORE_ENTRIES, check_features
from game_interface_status import HUD, hud_states, interface_rows, same_inspection
from game_update_check import RUNTIME_EXPORTS
from hud_viewports import read_views
from workshop_commands import COMMAND_METHODS


def by_key(record=None, **options):
    return {entry.key: (state, action) for entry, state, action in interface_rows(record, **options)}


def test_inventory_covers_registered_entries_and_shows_only_supported_ai_actions():
    rows = by_key()
    assert {f'core:{slot}' for slot in range(CORE_ENTRY_SLOTS)} <= rows.keys()
    assert sum(state == 'reserved' for state, _ in rows.values()) == len(RESERVED_CORE_ENTRIES)
    assert set(RUNTIME_EXPORTS) <= rows.keys()
    assert {f'DebugTools.{method}/{arity}' for method, arity in COMMAND_METHODS.values()} <= rows.keys()
    assert {key for key, (_, action) in rows.items() if action == 'repair'} == ENTRY_VALIDATORS.keys()
    assert {key for key, (_, action) in rows.items() if action == 'research'} == ENTRY_LABELS.keys() - ENTRY_VALIDATORS.keys()
    for key in ('hud:scene', 'hud:camera', 'hud:construction', 'hud:map', 'hud:garrison', 'hud:waves'):
        assert rows[key] == ('unchecked', '')


def test_inventory_separates_blocked_hud_and_candidate_from_current_verified_rules():
    record = {'inspection': {'status': 'unverified'},
              'observations': {'Forest.UpdateRegion': 'body_changed_or_missing', 'Banker.Payout': 'ambiguous'}}
    rows = by_key(record)
    assert rows['hud:scene'] == ('blocked', 'rules')
    assert rows['Forest.UpdateRegion'] == ('missing', 'research')
    assert rows['Banker.Payout'] == ('conflict', 'research')
    assert by_key(record, part='previous')['hud:scene'] == ('unchecked', '')
    record['inspection']['status'] = 'verified'
    record['inspection']['exports'] = {'il2cpp_init': True, 'il2cpp_string_new': False}
    record['inspection']['expected_relocations'] = ['Banker.Payout']
    rows = by_key(record, selected_rule={'entry_rule': {'entry': 'Forest.UpdateRegion'}})
    assert rows['Forest.UpdateRegion'] == ('scheduled', '')
    assert rows['Banker.Payout'] == ('observed', '')
    assert rows['il2cpp_init'] == ('observed', '')
    assert rows['il2cpp_string_new'] == ('missing', 'rules')
    assert by_key(record, selected_rule={'entry_rule': {'entry': 'Forest.UpdateRegion'}}, selection_loaded=True)[
        'Forest.UpdateRegion'] == ('selected', '')


def test_missing_core_slots_and_signature_conflicts_are_visible_individually():
    calls = []

    def validation(slot):
        calls.append(slot)
        return {14: 0, 11: 3, 26: 2, 20: 0}.get(slot, 1)

    core = SimpleNamespace(Core_GetHookValidation=validation, Core_GetHookMatchCount=lambda slot: {14: 2, 20: 1}.get(slot, 0))
    checks = check_features(core)
    assert sorted(calls) == sorted(set(range(CORE_ENTRY_SLOTS)) - RESERVED_CORE_ENTRIES)
    report = {'feature_checks': checks}
    assert by_key(fingerprint=report)['core:14'] == ('unchecked', '')
    rows = by_key(fingerprint=report, connected=True)
    assert rows['core:14'] == ('conflict', 'rules')
    assert rows['core:11'] == ('conflict', 'rules')
    assert rows['core:26'] == ('active', '')
    assert rows['core:20'] == ('invalid', 'rules')

def test_partial_write_rules_keep_unported_entries_pending():
    report = {'compatibility': {'verified': True, 'partial_write': True,
                                'write_controls': ['monarch_speed', 'BUILD_ALL_AUTO', 'infinite_stamina',
                                                   'DIR_DAY_NIGHT_TOGGLE', 'RULE_AUTO_DROP_COINS', 'workshop_clock_rate',
                                                   'mount_skill_no_cd', 'archers_no_queue', 'fast_beggars']}}
    approved_in_old_build = {'entry_rule': {'entry': 'Forest.UpdateRegion'}}
    rows = by_key(fingerprint=report, selected_rule=approved_in_old_build, connected=True,
                  hud={'hud:camera': 'sampled'})
    assert rows['runtime:monarch_speed'] == rows['runtime:stamina'] == ('matched', '')
    assert rows['runtime:clock_rate'] == ('matched', '')
    assert rows['runtime:calendar'] == ('build_pending', '')
    assert rows['runtime:mount_cooldown'] == ('matched', '')
    assert rows['runtime:archer_spacing'] == ('matched', '')
    assert rows['runtime:camp_rate'] == ('matched', '')
    assert rows['runtime:skills'] == ('build_pending', '')
    assert rows['core:2'] == rows['core:3'] == ('alternative', '')
    assert rows['DebugTools.OnButtonDayNightPause/0'] == rows['DebugTools.OnButtonSetAutoDrop/0'] == ('alternative', '')
    assert rows['core:7'] == rows['core:8'] == rows['core:17'] == rows['core:18'] == ('retired', '')
    assert rows['ConstructionBuildingComponent.<AllAutoBuild>k__BackingField'] == ('matched', '')
    assert rows['hud:camera'] == ('sampled', '')
    assert rows['Forest.UpdateRegion'] == rows['runtime:capacity'] == ('build_pending', '')
    assert rows['runtime:grant'] == ('build_pending', '')
    assert rows['core:10'] == rows['core:11'] == rows['DebugTools.OnButtonSkipDay/1'] == ('build_pending', '')


def test_hud_states_report_scope_checked_evidence_and_no_scene_separately():
    hooker = SimpleNamespace(h_process=1, pid=1, module_base=2, _scene_generation=3)
    owner = SimpleNamespace(hooker=hooker, _hud_options={'hud': False})
    assert hud_states(owner) == {'default': 'disabled'}
    owner._hud_options['hud'] = True
    assert hud_states(owner) == {'default': 'scene'}
    owner._protected_scene_was_ready = True
    hooker._hud_view_failure = ((1, 2, 0), 3, 'layout')
    broken = hud_states(owner)
    assert broken['hud:camera'] == 'invalid' and broken['default'] == 'dependency'
    owner._latest_hud_status = {'_projection_process': (1, 2, 0), '_projection_scene': 3, 'views': ({},),
                                'on_screen_greeds': [], 'navigation': {'bounds': (0, 1)},
                                'advisor': {'construction_list': ({},)}}
    owner._advisor_facts = {'scope': (1, 0, 2), 'wall_card_garrisons': {1: {}}}
    values = hud_states(owner)
    assert values['hud:scene'] == values['hud:construction'] == values['hud:map'] == 'sampled'
    assert 'hud:enemies' not in values and 'hud:garrison' not in values
    rows = by_key(hud=values)
    assert rows['hud:enemies'] == ('no_sample', '')
    hooker._scene_generation += 1
    assert hud_states(owner) == {'default': 'no_sample'}
    assert sum(entry.group == HUD for entry, _, _ in interface_rows()) == 17


def test_saved_detection_must_match_all_files_and_the_selected_folder():
    files = {name: name for name in CORE_FILES}
    record = {'inspection': {'installation': 'a', 'files': files}}
    report = {'installation': 'a', 'files': {name: {'sha256': name} for name in CORE_FILES}}
    assert same_inspection(record, report)
    assert not same_inspection(record, {**report, 'installation': 'b'})
    assert not same_inspection(record, {**report, 'files': {**report['files'], CORE_FILES[0]: {'sha256': 'changed'}}})


def test_hud_layout_failure_does_not_confuse_missing_objects_with_incompatible_types():
    names = {1: 'Managers', 2: 'Kingdom', 3: ''}
    runtime = SimpleNamespace(class_name=lambda obj: names[obj], fields=lambda _: {})
    reader = SimpleNamespace(pid=1, module_base=1, read_ptr=lambda obj: obj, _get_workshop_runtime=lambda: runtime)
    assert read_views(reader, 1, 2, 3) == () and reader._hud_view_issue == 'camera'
    names[3] = 'UnexpectedClass'
    assert read_views(reader, 1, 2, 3) == () and reader._hud_view_issue == 'layout'
    names[3] = 'Game'
    assert read_views(reader, 1, 2, 3) == () and reader._hud_view_issue == 'layout'
