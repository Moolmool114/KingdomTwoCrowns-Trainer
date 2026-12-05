"""Run the generated production transaction in local artificial objects only."""
import ctypes as C
from pathlib import Path
import subprocess
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from conftest import compiler_setup
import resource_grants
from workshop_runtime import WorkshopUnavailable

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def native(tmp_path_factory):
    folder = tmp_path_factory.mktemp('native_grant_r83')
    dll = folder / 'grant.dll'
    bat = compiler_setup()
    command = (f'call "{bat}" >nul && cl.exe /nologo /LD /EHsc /O2 '
               f'/Fo"{folder / "grant.obj"}" /Fe"{dll}" "{ROOT / "tests/native_wallet_grant_r83.cpp"}" '
               f'/link /IMPLIB:"{folder / "grant.lib"}"')
    result = subprocess.run(command, shell=True, cwd=folder, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0, result.stdout.decode(errors='replace') + result.stderr.decode(errors='replace')
    module = C.CDLL(str(dll))
    module.ProbeGrant.argtypes = [C.c_int] * 7 + [C.POINTER(C.c_int64), C.POINTER(C.c_int)]
    module.ProbeGrant.restype = C.c_int

    def run(mode=0, currency=0, amount=5, capacity=100, before=10, other_currency=7, other_amount=0,
            *, evidence=False):
        receipt = (C.c_int64 * 8)()
        stats = (C.c_int * 4)()
        assert module.ProbeGrant(mode, currency, amount, capacity, before, other_currency, other_amount, receipt, stats) == 1
        assert stats[2] == 0, 'typed arguments, owner, and cleared exception slots must match'
        assert receipt[0] == stats[3]
        return tuple(receipt if evidence else receipt[:4]), tuple(stats[:2])
    return run


@pytest.mark.parametrize('currency,amount', [(0, 5), (1, 1)])
@pytest.mark.parametrize('mode', [0, 18])
def test_exact_grant_once_and_sync_for_either_local_player(native, currency, amount, mode):
    assert native(mode, currency, amount) == ((1, 10, 10 + amount, 1), (1, 1))


@pytest.mark.parametrize('other', range(1, 8))
def test_all_other_currencies_consume_shared_capacity_without_add(native, other):
    assert native(capacity=20, before=10, other_currency=other, other_amount=6) == ((-4, 10, 10, 0), (0, 0))


def test_exact_capacity_is_allowed_and_64_bit_total_cannot_wrap(native):
    assert native(capacity=20, before=10, other_amount=5) == ((1, 10, 15, 1), (1, 1))
    assert native(capacity=1000000, before=2147483645, other_amount=2147483647) == ((-4, 2147483645, 2147483645, 0), (0, 0))


def test_grant_budget_rejects_coin34_gem1_even_when_logical_capacity_is_1000(native):
    assert native(currency=1, amount=1, capacity=1000, before=1,
                  other_currency=0, other_amount=34) == ((-4, 1, 1, 0), (0, 0))


def test_grant_budget_accepts_coin20_gem10_plus_one_gem(native):
    assert native(currency=1, amount=1, capacity=1000, before=10,
                  other_currency=0, other_amount=20) == ((1, 10, 11, 1), (1, 1))


@pytest.mark.parametrize('special', range(2, 8))
def test_special_currencies_use_logical_capacity_but_not_conservative_grant_budget(native, special):
    assert native(capacity=1000, before=30, other_currency=special,
                  other_amount=965) == ((1, 30, 35, 1), (1, 1))
    assert native(capacity=1000, before=30, other_currency=special,
                  other_amount=966) == ((-4, 30, 30, 0), (0, 0))


def test_only_active_entries_consume_the_conservative_grant_budget(native):
    assert native(26, currency=1, amount=1, capacity=1000, before=10,
                  other_currency=0, other_amount=100) == ((1, 10, 11, 1), (1, 1))


@pytest.mark.parametrize('mode', [2, 3, 11, 12, 13, 14, 15, 16, 17, 21, 22, 23, 24, 25])
def test_stale_identity_or_invalid_layout_never_calls_add(native, mode):
    assert native(mode) == ((-3, -1, -1, 0), (0, 0))


@pytest.mark.parametrize('currency,amount', [(0, 0), (0, 257), (1, 5), (2, 1), (-1, 5)])
def test_unsupported_payload_never_calls_add(native, currency, amount):
    assert native(currency=currency, amount=amount) == ((-3, -1, -1, 0), (0, 0))


def test_shared_wallet_template_can_refund_one_coin_but_regular_claim_cannot(native):
    assert native(currency=0,amount=1)==((1,10,11,1),(1,1))
    grant=Mock()
    game,runtime=fake_game(grant)
    with pytest.raises(WorkshopUnavailable,match='资源数量不受支持'):
        resource_grants.grant_resource(game,runtime,0,1)
    grant.assert_not_called()


@pytest.mark.parametrize('mode,after', [(4, 10), (5, 15), (6, 14)])
def test_add_exception_or_wrong_balance_preserves_receipt_without_retry(native, mode, after):
    assert native(mode) == ((-5, 10, after, 0), (1, 0))


@pytest.mark.parametrize('mode', [8, 9, 10, 19, 20])
def test_object_or_map_change_inside_add_does_not_send_old_owner(native, mode):
    assert native(mode) == ((-5, 10, -1, 0), (1, 0))


def test_sync_failure_does_not_repeat_successful_add(native):
    assert native(7) == ((1, 10, 15, 0), (1, 1))


@pytest.mark.parametrize('mode,before,capacity,phase,calls', [
    (0,10,14,4,(0,0)), (0,32,100,5,(0,0)), (4,10,100,8,(1,0)),
    (6,10,100,9,(1,0)), (7,10,100,10,(1,1)), (8,10,100,6,(1,0)), (0,10,100,12,(1,1)),
])
def test_receipt_identifies_the_phase_and_original_capacity(native,mode,before,capacity,phase,calls):
    receipt,operations=native(mode,before=before,capacity=capacity,evidence=True)
    assert receipt[4:]==(phase,before,capacity,before)
    assert operations==calls


def test_python_submits_one_typed_payload_and_records_receipt(monkeypatch):
    calls = []
    def grant(payload, receipt):
        calls.append(tuple(payload))
        receipt[:] = (1, 10, 15, 0)
        return 1
    game, runtime = fake_game(grant)
    record = Mock()
    monkeypatch.setattr(resource_grants, 'record_resource_result', record)
    result = resource_grants.grant_resource(game, runtime, 0, 5)
    assert calls == [(100, 101, 200, 201, 500, 600, 0, 5, 0x10003000, 400)]
    assert result == dict(currency=0, amount=5, before=10, after=15, player=1, sync='deferred')
    assert grant.argtypes == [C.POINTER(C.c_uint64), C.POINTER(C.c_int64)]
    record.assert_called_once_with(game, result)
    runtime.managed_info.assert_not_called()


def fake_game(grant):
    pointers = {358: 400, 528: 100, 536: 0, 116: 101, 100+0xF0: 200, 216: 201}
    game = NS(core=NS(Core_GetCheat=lambda key: False, Core_GrantResource=grant),
        is_gameplay_ready=lambda: True, scene_identity=lambda: (1, 2, 3),
        get_managers_inst=lambda: 270, read_ptr=lambda address: pointers.get(address, 0),
        read_byte=lambda address: 1, wallet_currency=lambda wallet, currency: 10,
        read_int=lambda address: 0, audit_wallet=Mock())
    runtime = NS(refresh_scene=Mock(), check_scene=Mock(), base=0x10000000,
        method_info=lambda obj, name, count: 500 if obj == 200 else 600,
        exports=lambda: {'il2cpp_runtime_invoke': 0x3000}, record_failure=Mock(), managed_info=Mock())
    return game, runtime


def test_zero_delta_capture_keeps_failure_reason_and_never_retries():
    from runtime_diagnostics import RuntimeDiagnostics
    calls=[]
    def grant(payload,receipt):
        calls.append(1)
        receipt[:]=(-5,10,10,0,8,10,35,10)
        return 1
    game,runtime=fake_game(grant)
    game.core.Core_GrantResourceWithEvidence=grant
    game._runtime_diagnostics=RuntimeDiagnostics()
    with pytest.raises(WorkshopUnavailable,match='领取后余额待确认'):
        resource_grants.grant_resource(game,runtime,0,5,prepare=True)
    assert calls==[1]
    detail=game._runtime_diagnostics.export(details=True)['resource_attempts'][-1]['report']
    assert detail['native_phase']=='add_currency_exception' and detail['balance_delta']==0
    assert detail['wallet_before']==dict(total_items=10,game_capacity=35,coins_and_gems=10,crownwatch_budget=35)
    assert detail['remote_acknowledged'] is None and detail['sync_call']=='not_reached'
    summary=game._runtime_diagnostics.export()
    assert summary['last_resource_attempt']['native_phase']=='add_currency_exception'
    assert 'resource_attempts' not in summary and 'wallet_before' not in summary['last_resource_attempt']


def test_crownwatch_purse_budget_distinguishes_its_limit_from_game_capacity():
    def grant(payload,receipt):
        receipt[:]=(-4,32,32,0,5,32,100,32)
        return 1
    game,runtime=fake_game(grant)
    game.core.Core_GrantResourceWithEvidence=grant
    with pytest.raises(WorkshopUnavailable,match='金币和宝石合计将超过 35 个'):
        resource_grants.grant_resource(game,runtime,0,5)


@pytest.mark.parametrize('status,effect', [(-2, 0), (0, 0), (1, -3), (1, -4), (1, -5)])
def test_python_unknown_or_negative_receipt_never_retries(monkeypatch, status, effect):
    calls = []
    def grant(payload, receipt):
        calls.append(1)
        receipt[:] = (effect, 10, 12, 0)
        return status
    game, runtime = fake_game(grant)
    record = Mock()
    monkeypatch.setattr(resource_grants, 'record_resource_result', record)
    with pytest.raises(WorkshopUnavailable):
        resource_grants.grant_resource(game, runtime, 0, 5)
    assert calls == [1]
    runtime.managed_info.assert_not_called()
    assert record.call_count == (1 if status == 1 else 0)
