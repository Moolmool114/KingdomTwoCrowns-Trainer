from types import SimpleNamespace

import pytest

from game_fingerprint import core_entry_counts
from troubleshooting import build_report
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable


def setup_runtime(auto=False, quick=False, fail_quick=False, fail_write=False):
    state = SimpleNamespace(auto=auto, quick=quick, writes=[], hook_requests=[])

    def write(_address, value):
        state.writes.append(value)
        if fail_write:
            return 0
        state.auto = bool(value)
        return 1

    def hook(code, value):
        state.hook_requests.append((code, value))
        if value and fail_quick:
            return 0
        state.quick = bool(value)
        return 1

    runtime = object.__new__(WorkshopRuntime)
    runtime.game = SimpleNamespace()
    runtime.core = SimpleNamespace(Core_SetCheat=hook, Core_GetCheat=lambda code: state.quick,
                                   Core_WriteByte=write)
    runtime.refresh_scene = runtime.check_scene = lambda: None
    runtime.static_switch_address = lambda code: 1
    runtime.read = lambda address, size: bytes([state.auto])
    return runtime, state


def test_f8_works_when_off_flag_would_reject_a_redundant_write():
    runtime, state = setup_runtime(fail_write=True)
    runtime.enable_quick_build()
    assert state.quick and state.hook_requests == [(7, 1)]
    assert not state.writes and not state.auto


@pytest.mark.parametrize('fail', (False, True))
def test_f8_conflict_transition_and_recovery(fail):
    runtime, state = setup_runtime(auto=True, fail_quick=fail)
    if fail:
        with pytest.raises(WorkshopUnavailable, match='启用失败'):
            runtime.enable_quick_build()
        assert state.auto and not state.quick and state.writes == [0, 1]
    else:
        runtime.enable_quick_build()
        assert not state.auto and state.quick and state.writes == [0]


def test_native_auto_enable_skips_unneeded_quick_build_cleanup():
    runtime, state = setup_runtime()
    assert runtime.set_switch('BUILD_ALL_AUTO', True)[0] is True
    assert state.auto and not state.quick
    assert not state.hook_requests


def test_failed_native_auto_change_restores_previous_f8_state():
    runtime, state = setup_runtime(quick=True, fail_write=True)
    with pytest.raises(WorkshopUnavailable, match='写入失败'):
        runtime.set_switch('BUILD_ALL_AUTO', True)
    assert state.quick and not state.auto
    assert state.hook_requests == [(7, 0), (7, 1)]


def test_unreadable_native_flag_blocks_changes_with_a_specific_error():
    runtime, state = setup_runtime()
    runtime.read = lambda *_: b''
    with pytest.raises(WorkshopUnavailable, match='确认原生自动建造状态'):
        runtime.enable_quick_build()
    assert not state.hook_requests and not state.writes


def test_diagnostics_exclude_confirmed_reserved_slots_and_show_failed_feature():
    core = 'Attached=1, Resolved=32/36, Patched=0, Unresolved=[13 27 28 30 ]'
    base = {'connected': True, 'core_status': core}
    context = {'features': [{'id': 'super_build', 'name': '快速建造 / 一击砍树', 'cheat_id': 7}],
               'feature_execution': {'7': {'requested': True, 'native_success': False,
                                           'failure_message': '砍树入口被其他修改占用'}}}
    rows = {row['id']: row for row in build_report(base, context)['items']}
    assert rows['core']['status'] == 'pass' and '32/32' in rows['core']['detail']
    assert '砍树入口被其他修改占用' in rows['feature:super_build']['detail']
    assert core_entry_counts('Resolved=31/36, Unresolved=[11 13 27 28 30 ]') == (31, 32, 4)
    assert core_entry_counts('Resolved=32/36, Unresolved=[10 11 13 27 ]') == (32, 36, 0)
