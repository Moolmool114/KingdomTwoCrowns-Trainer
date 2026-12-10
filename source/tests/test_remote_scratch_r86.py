"""Offline bridge lifetime regression; never opens or writes a game process."""
import ctypes as C
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
import remote_scratch as scratch
from remote_scratch import RemoteScratch, tracked_call
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable
from rule_runtime import RuleBindings


@pytest.fixture
def env(monkeypatch):
    address = iter(range(0x123456780000, 0x123456990000, 0x10000))
    kernel = NS(VirtualAllocEx=Mock(side_effect=lambda *args: next(address)),
                VirtualFreeEx=Mock(return_value=1))
    monkeypatch.setattr(C.windll, 'kernel32', kernel)
    core = NS(Core_GetProcessHandle=lambda: 0x123456781234)
    game = NS(pid=77, _process_generation=2, core=core)
    return game, kernel


def page(game, kernel):
    return RemoteScratch(game, 128, 'allocation failed', kernel=kernel)


def test_signatures_preserve_high_handles_and_addresses(env):
    game, kernel = env
    with page(game, kernel) as address:
        assert address > 0xffffffff
    assert kernel.VirtualAllocEx.restype is C.c_void_p
    assert kernel.VirtualAllocEx.argtypes[0] is C.c_void_p
    assert kernel.VirtualFreeEx.argtypes[1] is C.c_void_p
    assert kernel.VirtualFreeEx.call_args.args == (game.core.Core_GetProcessHandle(), address, 0, 0x8000)


@pytest.mark.parametrize('submitted', [False, True])
def test_validation_or_completed_business_error_releases(env, submitted):
    game, kernel = env
    with pytest.raises(ValueError), page(game, kernel):
        if submitted:
            assert tracked_call(lambda: 1) == 1
        raise ValueError('validation failed')
    assert kernel.VirtualFreeEx.call_count == 1
    assert not game._remote_scratch['pages']


@pytest.mark.parametrize('status', [-1, -2, -3, -4, 1])
def test_confirmed_status_releases_even_when_business_raises(env, status):
    game, kernel = env
    with pytest.raises(ValueError), page(game, kernel):
        assert tracked_call(lambda: status) == status
        raise ValueError('business failure')
    assert kernel.VirtualFreeEx.call_count == 1


@pytest.mark.parametrize('exception', [False, True])
def test_zero_and_ctypes_exception_are_latched_across_later_success(env, exception):
    game, kernel = env
    with page(game, kernel):
        if exception:
            with pytest.raises(C.ArgumentError):
                tracked_call(Mock(side_effect=C.ArgumentError('unknown')))
        else:
            assert tracked_call(lambda: 0) == 0
        assert tracked_call(lambda: 1) == 1
    assert not kernel.VirtualFreeEx.called
    assert all(row['retained'] for row in game._remote_scratch['pages'].values())


def test_nested_uncertain_call_keeps_both_pages(env):
    game, kernel = env
    with page(game, kernel), page(game, kernel):
        tracked_call(lambda: 0)
    assert not kernel.VirtualFreeEx.called
    assert len(game._remote_scratch['pages']) == 2


def test_context_isolated_between_threads(env):
    game, kernel = env
    with page(game, kernel):
        with ThreadPoolExecutor(max_workers=1) as executor:
            assert executor.submit(tracked_call, lambda: 0).result() == 0
    assert kernel.VirtualFreeEx.call_count == 1


def test_retention_limit_bounds_allocations_and_metadata(env, monkeypatch):
    game, kernel = env
    monkeypatch.setattr(scratch, 'MAX_PAGES', 3)
    for _ in range(3):
        with page(game, kernel):
            tracked_call(lambda: 0)
    for _ in range(20):
        with pytest.raises(RuntimeError, match='上限'), page(game, kernel):
            pass
    assert kernel.VirtualAllocEx.call_count == 3
    assert len(game._remote_scratch['pages']) == 3


def test_process_replacement_never_frees_old_address(env):
    game, kernel = env
    with page(game, kernel):
        game.pid += 1
        game._process_generation += 1
    assert not kernel.VirtualFreeEx.called
    with page(game, kernel):
        pass
    assert kernel.VirtualFreeEx.call_count == 1
    assert not game._remote_scratch['pages']


def managed_runtime(game, status=1):
    core = game.core
    core.Core_WriteProcessMem = Mock(return_value=1)
    core.Core_ReadByte = Mock(return_value=4)
    core.Core_ReadInt = Mock(return_value=0)
    core.Core_CallMainThreadMethod4 = Mock(return_value=status)
    return NS(game=game, core=core, ptr=lambda at: 0x1000,
              check_scene=Mock(), exports=lambda: {'il2cpp_runtime_invoke': 20},
              record_failure=Mock())


@pytest.mark.parametrize('status,free', [(0,False), (-2,True), (1,True)])
def test_managed_info_fake_runtime_keeps_contract(env, status, free):
    game, kernel = env
    runtime = managed_runtime(game, status)
    # status=1 sees a nonzero exception slot: confirmed business failure.
    with pytest.raises(WorkshopUnavailable):
        WorkshopRuntime.managed_info(runtime, 0x2000, 0x3000, 7)
    assert kernel.VirtualFreeEx.called == free


def test_managed_exports_failure_occurs_before_submission_and_frees(env):
    game, kernel = env
    runtime = managed_runtime(game)
    runtime.exports = Mock(side_effect=ValueError('missing export'))
    with pytest.raises(ValueError):
        WorkshopRuntime.managed_info(runtime, 0x2000, 0x3000, 7)
    assert kernel.VirtualFreeEx.called
    assert not game.core.Core_CallMainThreadMethod4.called


@pytest.mark.parametrize('status,free', [(0,False), (-3,True), (1,True)])
def test_rule_class_lookup_fake_binding_releases_validation_failure(env, status, free):
    game, kernel = env
    game.core.Core_CallMainThreadMethod4 = Mock(return_value=status)
    runtime = NS(check_scene=Mock(), exports=lambda: {'il2cpp_class_from_name': 123})
    binding = NS(game=game, kernel=kernel, handle=game.core.Core_GetProcessHandle(),
                 image=0x5000, runtime=runtime, classes={}, write=Mock())
    with pytest.raises(WorkshopUnavailable):
        RuleBindings.klass(binding, 'Unknown')
    assert kernel.VirtualFreeEx.called == free


def test_fps_hidden_path_still_returns_value():
    runtime = NS(fps=lambda: 60, ptr=lambda _: 0, debug=100)
    assert WorkshopRuntime.update_fps_text(runtime) == 60


@pytest.mark.parametrize('entry', ['ensure_debug', 'camera_marshaller', 'update_fps_text', 'find_bank'])
@pytest.mark.parametrize('status,free', [(0, False), (-2, True), (1, True)])
def test_runtime_entrypoints_track_indirect_api_buffers(env, entry, status, free, monkeypatch):
    from types import MethodType
    from treasury_link import TreasuryLink
    game, kernel = env
    game.get_managers_inst = lambda: 0
    game.scene_identity = lambda: (1, 2, 3, 4, 5, 6, 7)
    game.core.Core_CallMainThreadResult = Mock(return_value=status)
    game.core.Core_CallMainThreadMethod3 = Mock(return_value=status)
    game.core.Core_CallMainThreadMethod4 = Mock(return_value=status)
    game.core.Core_WriteProcessMem = Mock(return_value=1)
    game.core.Core_SetTreasuryOverflowContext = Mock()
    game.core.Core_GetTreasuryOverflowTotal = lambda: 0
    game.core.Core_GetPurseOverflowCount = lambda: 0
    runtime = NS(game=game, core=game.core, debug=0, refresh_scene=Mock(),
                 check_scene=Mock(), ptr=lambda at: 0, record_failure=Mock(),
                 exports=lambda: {'il2cpp_domain_get': 1, 'il2cpp_domain_get_assemblies': 2,
                                  'il2cpp_class_from_name': 3, 'il2cpp_string_new': 4})
    runtime.invoke = MethodType(WorkshopRuntime.invoke, runtime)
    runtime.api = MethodType(WorkshopRuntime.api, runtime)
    if entry == 'camera_marshaller':
        runtime.ensure_debug = Mock()
    elif entry == 'update_fps_text':
        runtime.fps = lambda: 60
        runtime.ptr = lambda at: 100
        runtime.switch_state = lambda code: True
        runtime.managed = Mock(side_effect=WorkshopUnavailable('business failure'))
    elif entry == 'find_bank':
        bank = NS(game=game, scene=None, bank=0)
        game.read_ptr = lambda at: 0
        runtime.invoke = lambda *args: 0
        runtime.fields = lambda obj: {}
        old_binding = NS(game=game,kernel=kernel,handle=game.core.Core_GetProcessHandle(),
                         image=0x5000,runtime=runtime,classes={},write=Mock())
        old_binding.klass=MethodType(RuleBindings.klass,old_binding)
        monkeypatch.setattr('treasury_link.RuleBindings', lambda _: old_binding)
        monkeypatch.setattr('treasury_link.native_site', lambda *args, **options: (0x5000, -120))
    with pytest.raises(WorkshopUnavailable):
        if entry == 'find_bank':
            TreasuryLink.find_bank(bank, runtime)
        else:
            getattr(WorkshopRuntime, entry)(runtime)
    assert kernel.VirtualAllocEx.call_count == 1
    assert kernel.VirtualFreeEx.called == free


def test_free_failure_is_retained_and_counts_toward_limit(env):
    game, kernel = env
    kernel.VirtualFreeEx.return_value = 0
    with page(game, kernel):
        pass
    assert all(row['retained'] for row in game._remote_scratch['pages'].values())


def test_lost_handle_during_cleanup_retains_without_masking_error(env):
    game, kernel = env
    with pytest.raises(ValueError, match='business'), page(game, kernel):
        game.core.Core_GetProcessHandle = Mock(side_effect=OSError('detached'))
        raise ValueError('business')
    assert not kernel.VirtualFreeEx.called
    assert all(row['retained'] for row in game._remote_scratch['pages'].values())
