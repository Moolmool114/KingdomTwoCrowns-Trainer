"""Offline profile, contract, and layout verification for Steam 2.5.1 (Build 27203942)."""
import ctypes as C
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

import pefile
import pytest

import advisor_reader as advisor
import building_demolition as bdemo
import building_downgrade as bdown
import diagnostic_incidents as incidents
import game_compatibility as compat
from game_native_contracts import GAME251_WORLD_AUTH_PREFIX, WORLD_AUTH_RVA, world_authority_matches
import quick_pay as qpay
from rule_contracts import CONTRACTS_251, contracts_for
from rule_gates_generated import CAMP_GATE, DAMAGE_GATE, DAMAGE_GATE_251, SPECIALIST_GATE
import worker_courage as worker

ROOT = Path(__file__).resolve().parents[1]
GAME251_SHA256 = '28a8d2da3f37fdab6a31947b3afd9f6a29ef9f004579b2b4a890d0fb020be971'


@pytest.fixture(scope='module')
def game251_pe(installed_game_image):
    if sha256(installed_game_image.read_bytes()).hexdigest() != GAME251_SHA256:
        pytest.skip('Requires Steam 2.5.1 (Build 27203942) GameAssembly.dll')
    pe = pefile.PE(str(installed_game_image), fast_load=True)
    try:
        yield pe
    finally:
        pe.close()


def test_game251_profile_selects_layout_3_and_preserves_hud_slots():
    bindings = compat.bindings_for('ktc-game251')
    assert bindings.native_layout == 3
    assert bindings.classic_writes
    assert not bindings.hud_only
    assert bindings.hud.id == 'ktc-game251-hud'
    assert bindings.hud.attach_layout == 2
    assert bindings.write.id == 'ktc-game251-write'
    assert bindings.rva(0x65F860) == 0x1C8AA70
    assert bindings.rva(WORLD_AUTH_RVA) == 0x1D0E9C0
    assert bindings.original_rva(0x1D0E9C0) == WORLD_AUTH_RVA
    game = SimpleNamespace(game_bindings=bindings, module_base=0x180000000)
    assert compat.hud_slot(game, 0x3FF6940) == 0x180000000 + 0xCAEB708
    assert compat.write_slot(game, 0x3FAB6F0) == 0x180000000 + 0xCAA0D58
    assert compat.write_slot(game, 0x3FB9C78) == 0x180000000 + 0xCA9E3A8
    assert compat.write_slot(game, 0x3FE1440) == 0x180000000 + 0xCAD5AE8
    assert compat.write_slot(game, 0x400E928) == 0x180000000 + 0xCB03CB8
    assert compat.write_slot(game, 0x3FB35B8) == 0x180000000 + 0xCAA8CE0
    assert compat.write_slot(game, 0x3FCFD60) == 0x180000000 + 0xCAB5498
    assert contracts_for(game) is CONTRACTS_251


def test_game251_runtime_entries_and_wallet_sites(game251_pe):
    # MainCamera.LateUpdate 19-byte entry signature
    expected_entry = bytes.fromhex('488954241048894c240856574881ec48090000')
    assert game251_pe.get_data(0x1C8AA70, len(expected_entry)) == expected_entry

    # NetworkBigBoss.get_HasWorldAuth prefix
    assert game251_pe.get_data(0x1D0E9C0, len(GAME251_WORLD_AUTH_PREFIX)) == GAME251_WORLD_AUTH_PREFIX

    # Wallet.DropCurrency (+0xB8) call to Wallet.CanDropCurrency (0x2114830)
    assert game251_pe.get_data(0x2114E08, 5) == bytes.fromhex('e823faffff')
    # Wallet.DropCurrency (+0x8C2) call to Wallet.RemoveCurrency (0x21183C0)
    assert game251_pe.get_data(0x2115612, 5) == bytes.fromhex('e8a92d0000')

    # CurrencyBag.CurrencyFell (+0x278) lead + CALL to Player.CoinFellFromBag (0x1DCA7E0)
    lead = bytes.fromhex('4533c08b9424b8000000488b8c24a8000000e8')
    raw = game251_pe.get_data(0x24BAF10 + 0x278, len(lead) + 4)
    assert raw[:len(lead)] == lead
    delta = struct.unpack_from('<i', raw, len(lead))[0]
    assert (0x24BAF10 + 0x28A) + 5 + delta == 0x1DCA7E0
    assert game251_pe.get_data(0x1DCA7E0, 14) == bytes.fromhex('4c894424188954241048894c2408')


def test_game251_capacity_entries_and_bound_match_live_image(game251_pe):
    bound_rva, bound_hex = incidents.CAPACITY_BOUND_251
    assert game251_pe.get_data(bound_rva, len(bytes.fromhex(bound_hex))).hex() == bound_hex
    assert len(incidents.CAPACITY_ENTRIES_251) == 13
    for rva, expected_hex in incidents.CAPACITY_ENTRIES_251:
        raw = game251_pe.get_data(rva, len(bytes.fromhex(expected_hex)))
        assert raw.hex() == expected_hex, f'Capacity entry mismatch at {hex(rva)}'


def test_game251_all_32_active_aob_signatures_match_uniquely(game251_pe):
    items = json.loads((ROOT / 'game251_signatures.json').read_text(encoding='utf-8'))
    assert len(items) == 36
    exec_secs = [(s.VirtualAddress, s.get_data()) for s in game251_pe.sections if s.Characteristics & 0x20000000]
    active = 0
    for item in items:
        if not item['pattern']:
            continue
        active += 1
        pat = bytes.fromhex(item['pattern'])
        orig = bytes.fromhex(item['orig'])
        hits = []
        for va, data in exec_secs:
            pos = 0
            while True:
                idx = data.find(pat, pos)
                if idx == -1:
                    break
                hits.append(va + idx)
                pos = idx + 1
        assert len(hits) == 1, f"Entry {item['id']} ({item['name']}) matched {len(hits)} times"
        target = hits[0] + item['match_offset']
        assert game251_pe.get_data(target, len(orig)) == orig
    assert active == 32


def test_game251_rule_contracts_and_worker_courage_match_live_image(game251_pe):
    bindings = compat.bindings_for('ktc-game251')
    game = SimpleNamespace(game_bindings=bindings, module_base=0x180000000)

    # Verify building_demolition, building_downgrade, quick_pay digests
    for rows in bdemo.CONTRACTS.values():
        for rva, size, digest in rows:
            assert compat.matches_contract(game, game251_pe.get_data(bindings.rva(rva), size), digest)
    for rva, size, digest in bdown.CONTRACTS:
        assert compat.matches_contract(game, game251_pe.get_data(bindings.rva(rva), size), digest)
    qrva, qsize, qdigest = qpay.PAYMENT
    assert compat.matches_contract(game, game251_pe.get_data(bindings.rva(qrva), qsize), qdigest)

    # Verify all 35 advisor IsLocked contracts
    assert len(advisor.LOCK_CONTRACTS_251) == 35
    for rva, (size, digest) in advisor.LOCK_CONTRACTS_251.items():
        assert sha256(game251_pe.get_data(rva, size)).hexdigest() == digest

    # Verify all 7 rule_contracts entries (including exact CALL targets)
    rule_rvas = {
        'pike': (0x1DC2530, None),
        'camp': (0x1AC0C20, 0x1AD1E90),
        'stone': (0x228D9C0, 0x19D5730),
        'fire': (0x19DA200, 0x19D5730),
        'pool_query': (0x1E5AAB0, None),
        'specialist_hp': (0x19D6030, 0x19D9370),
        'banker_capacity': (0x1E4B960, 0x1DE1A00),
    }
    for key, (rva, callee_rva) in rule_rvas.items():
        c = CONTRACTS_251[key]
        body = game251_pe.get_data(rva, c['size'])
        assert sha256(body).hexdigest() == c['sha256'], key
        if callee_rva is not None:
            site = c['site']
            call = body[site:site + 5]
            assert call[0] == 0xE8
            assert rva + site + 5 + struct.unpack_from('<i', call, 1)[0] == callee_rva, key
    bc = CONTRACTS_251['banker_capacity']
    assert sha256(game251_pe.get_data(0x1E27880, bc['entry_size'])).hexdigest() == bc['entry_sha256']
    assert sha256(game251_pe.get_data(0x1DE1A00, bc['callee_size'])).hexdigest() == bc['callee_sha256']

    # Verify DAMAGE_GATE_251 markers
    assert DAMAGE_GATE_251.count(struct.pack('<Q', 0x9999AAAABBBBCCCD)) == 1
    assert DAMAGE_GATE_251.count(struct.pack('<Q', 0xDDDDEEEEFFFF1112)) == 1
    assert len(CAMP_GATE) == 260 and len(DAMAGE_GATE) == 489 and len(SPECIALIST_GATE) == 288

    # Verify worker_courage 2.5.1 contracts and branch patch
    for contract in (worker.DECISION_251, worker.FEAR_251, worker.FACTORY_251, worker.ROUTINE_251):
        rva, size, digest = contract
        assert sha256(game251_pe.get_data(bindings.rva(rva), size)).hexdigest() == digest
    dec_rva = bindings.rva(worker.DECISION_251[0])
    fear_rva = bindings.rva(worker.FEAR_251[0])
    body = game251_pe.get_data(dec_rva, worker.DECISION_251[1])
    assert worker.verified_branch(body, dec_rva, fear_rva, is_251=True) == worker.PATCH_OFFSET_251


@pytest.mark.skipif(sys.platform != 'win32', reason='isolated x64 Windows branch execution')
def test_game251_worker_courage_isolated_x64_branch_execution(game251_pe):
    bindings = compat.bindings_for('ktc-game251')
    body = game251_pe.get_data(bindings.rva(worker.DECISION_251[0]), worker.DECISION_251[1])
    # Extract exact 2.5.1 instructions: test eax,eax (85 C0); jne +4 (75 04); jmp +0C (EB 0C); jmp +0A (EB 0A); mov eax,8 (B8 08 00 00 00)
    # Build tiny isolated function: mov eax, ecx; <test/jne/jmp>; ret (after mov eax,8 -> ret; normal target -> mov eax, edx; ret)
    snippet = bytearray()
    snippet += b'\x89\xC8'                                                    # mov eax, ecx (ShouldFlee result)
    patch_pos = len(snippet)
    snippet += body[worker.PATCH_OFFSET_251:worker.FLEE_OFFSET_251 + 5]       # 85 C0 75 04 EB 0C EB 0A B8 08 00 00 00
    snippet += b'\xC3'                                                        # ret (flee -> 8)
    # Pad so EB 0C (from patch_pos + 6 -> lands at patch_pos + 6 + 0x0C = patch_pos + 18) lands on mov eax, edx; ret
    target_off = patch_pos + 6 + 0x0C
    assert len(snippet) <= target_off
    snippet += b'\x90' * (target_off - len(snippet))
    snippet += b'\x89\xD0\xC3'                                                # mov eax, edx; ret (normal state)

    kernel = C.windll.kernel32
    kernel.VirtualAlloc.argtypes = [C.c_void_p, C.c_size_t, C.c_ulong, C.c_ulong]
    kernel.VirtualAlloc.restype = C.c_void_p
    kernel.VirtualFree.argtypes = [C.c_void_p, C.c_size_t, C.c_ulong]
    kernel.FlushInstructionCache.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
    kernel.GetCurrentProcess.restype = C.c_void_p
    addr = kernel.VirtualAlloc(None, 4096, 0x3000, 0x40)
    assert addr
    try:
        C.memmove(addr, bytes(snippet), len(snippet))
        kernel.FlushInstructionCache(kernel.GetCurrentProcess(), addr, len(snippet))
        fn = C.CFUNCTYPE(C.c_uint32, C.c_uint32, C.c_uint32)(addr)
        for normal in (1, 2, 4, 0x80, 0x100, 0x200):
            assert fn(0, normal) == normal
            assert fn(1, normal) == 8
        C.c_ubyte.from_address(addr + patch_pos).value = worker.PATCH_251[0]
        kernel.FlushInstructionCache(kernel.GetCurrentProcess(), addr, len(snippet))
        for normal in (1, 2, 4, 0x80, 0x100, 0x200):
            assert fn(0, normal) == normal
            assert fn(1, normal) == normal
        C.c_ubyte.from_address(addr + patch_pos).value = worker.ORIGINAL_251[0]
        kernel.FlushInstructionCache(kernel.GetCurrentProcess(), addr, len(snippet))
        assert fn(1, 2) == 8
    finally:
        kernel.VirtualFree(addr, 0, 0x8000)
