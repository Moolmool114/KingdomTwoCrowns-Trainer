# -*- coding: utf-8 -*-
"""
Generates encrypted_signatures.h for trainer_core.cpp
Stores the 2.4.7 rev25901 Windows x64 signatures and restoration bytes.
An empty pattern reserves the original ID for an inactive legacy site.
"""

import struct
import hashlib
import json
from pathlib import Path

# Known prologue of GameAssembly.dll!il2cpp_init
seed_bytes = bytes.fromhex("40534883ec20488bd9488d15ef6de50233c9e8ad2c0500488bcbe8919dfaff0f")
env_key = hashlib.sha256(seed_bytes).digest()
k_words = [struct.unpack('<I', env_key[i:i+4])[0] for i in range(0, 32, 4)]

# Known prologue of Steam 2.5.1 (Build 27203942) GameAssembly.dll!il2cpp_init
seed_bytes_251 = bytes.fromhex("48894c2408574883ec20488d151b14940a33c9e868f91900488b4c2430e88e89")
env_key_251 = hashlib.sha256(seed_bytes_251).digest()
k_words_251 = [struct.unpack('<I', env_key_251[i:i+4])[0] for i in range(0, 32, 4)]

# Steam 2.5.2 (Build 27257709) GameAssembly.dll!il2cpp_init
seed_bytes_252 = bytes.fromhex("48894c2408574883ec20488d15eb5a940a33c9e868f91900488b4c2430e88e89")
env_key_252 = hashlib.sha256(seed_bytes_252).digest()
k_words_252 = [struct.unpack('<I', env_key_252[i:i+4])[0] for i in range(0, 32, 4)]

# Steam 2.5.3 (Build 27314101) GameAssembly.dll!il2cpp_init
seed_bytes_253 = bytes.fromhex("48894c2408574883ec20488d150b6e940a33c9e868f91900488b4c2430e88e89")
env_key_253 = hashlib.sha256(seed_bytes_253).digest()
k_words_253 = [struct.unpack('<I', env_key_253[i:i+4])[0] for i in range(0, 32, 4)]

# Steam 2.5.4 (Build 27444405) GameAssembly.dll!il2cpp_init
seed_bytes_254 = bytes.fromhex("48894c2408574883ec20488d155ba6940a33c9e868f91900488b4c2430e88e89")
env_key_254 = hashlib.sha256(seed_bytes_254).digest()
k_words_254 = [struct.unpack('<I', env_key_254[i:i+4])[0] for i in range(0, 32, 4)]

# Steam 2.5.5 (Build 27502081) GameAssembly.dll!il2cpp_init
seed_bytes_255 = bytes.fromhex("48894c2408574883ec20488d154ba6940a33c9e868f91900488b4c2430e88e89")
env_key_255 = hashlib.sha256(seed_bytes_255).digest()
k_words_255 = [struct.unpack('<I', env_key_255[i:i+4])[0] for i in range(0, 32, 4)]

# MBA constants
A1 = 0x9E3779B9
B1 = 0x7F4A7C15
A2 = 0x1B873593
B2 = 0x369DEA0F

def mba_xor(a, b):
    return (a | b) - (a & b)

def encrypt_word(p, k):
    x1 = (p * A1 + B1) & 0xFFFFFFFF
    x2 = mba_xor(x1, k)
    c = (x2 * A2 + B2) & 0xFFFFFFFF
    return c

def encrypt_buffer(raw_bytes, seed_k):
    pad_len = (4 - (len(raw_bytes) % 4)) % 4
    padded = raw_bytes + b'\x00' * pad_len
    words = [struct.unpack('<I', padded[i:i+4])[0] for i in range(0, len(padded), 4)]
    enc = [encrypt_word(w, (seed_k + i * 0x61C88647) & 0xFFFFFFFF) for i, w in enumerate(words)]
    return enc, len(raw_bytes)

# Define all 17 items:
# ID, Name, Pattern, OrigBytes, PatchBytes, MatchOffset
ITEMS = [
    {
        "id": 0,
        "name": "LoseCrown",
        "pattern": bytes.fromhex("4055565741554156488d6c24d14881ec"),
        "orig": bytes.fromhex("40555657"),
        "patch": bytes.fromhex("c3909090"),
        "match_offset": 0
    },
    {
        "id": 1,
        "name": "OnReceiveDamage",
        "pattern": bytes.fromhex("44894c2420535657415541564881ec10"),
        "orig": bytes.fromhex("44894c2420"),
        "patch": bytes.fromhex("c390909090"),
        "match_offset": 0
    },
    {
        "id": 2,
        "name": "Steed_IsTired",
        "pattern": bytes.fromhex("4883ec380f29742420f30f10b1f80300"),
        "orig": bytes.fromhex("4883ec38"),
        "patch": bytes.fromhex("31c0c390"),
        "match_offset": 0
    },
    {
        "id": 3,
        "name": "Steed_BecomeTired",
        "pattern": bytes.fromhex("40534883ec20488bd933c9e810596002"),
        "orig": bytes.fromhex("40534883ec20"),
        "patch": bytes.fromhex("c39090909090"),
        "match_offset": 0
    },
    {
        "id": 4,
        "name": "Wallet_RemoveCurrencyAfterMoving",
        "pattern": bytes.fromhex("48895c2410564883ec20803dec829c03"),
        "orig": bytes.fromhex("48895c2410"),
        "patch": bytes.fromhex("c390909090"),
        "match_offset": 0
    },
    {
        "id": 5,
        "name": "Wallet_RemoveCurrency",
        "pattern": bytes.fromhex("48895c24084889742410574883ec20418bd88bf2488bf933c04585c00f4ed83805cf819c03751348"),
        "orig": bytes.fromhex("48895c2408"),
        "patch": bytes.fromhex("c390909090"),
        "match_offset": 0
    },
    {
        "id": 6,
        "name": "Wallet_HasCurrency",
        "pattern": bytes.fromhex("48895c2408574883ec20803dc3a49c03"),
        "orig": bytes.fromhex("48895c2408"),
        "patch": bytes.fromhex("b001c39090"),
        "match_offset": 0
    },
    {
        "id": 7,
        "name": "Wallet_get_Coins",
        "pattern": bytes.fromhex("40534883ec20803d37649c0300488bd9"),
        "orig": bytes.fromhex("40534883ec20"),
        "patch": bytes.fromhex("40534883ec20"),
        "match_offset": 0
    },
    {
        "id": 8,
        "name": "Wallet_get_Gems",
        "pattern": bytes.fromhex("40534883ec20803da7639c0300488bd9"),
        "orig": bytes.fromhex("40534883ec20"),
        "patch": bytes.fromhex("b832000000c3"),
        "match_offset": 0
    },
    {
        "id": 9,
        "name": "Wall_get_InvunerableWalls",
        "pattern": bytes.fromhex("4883ec28803d1aac9c03007513488d0d"),
        "orig": bytes.fromhex("4883ec28"),
        "patch": bytes.fromhex("b001c390"),
        "match_offset": 0
    },
    {
        "id": 10,
        "name": "Construction_IncrementBuild",
        "pattern": bytes.fromhex("660f6eca4533c00f5bc9f30f584964e9"),
        "orig": bytes.fromhex("660f6eca4533c00f5bc9f30f584964e94c0e0000"),
        "patch": bytes.fromhex("8b5130660f6eca4533c00f5bc99090e94c0e0000"),
        "match_offset": 0
    },
    {
        "id": 11,
        "name": "WorkableTree_OnJobFinish",
        "pattern": bytes.fromhex("ffc84889b424400100004889bc241801"),
        "orig": bytes.fromhex("ffc8"),
        "patch": bytes.fromhex("31c0"),
        "match_offset": 0
    },
    {
        "id": 12,
        "name": "Director_get_IsNight",
        "pattern": bytes.fromhex("4883ec38488b81980000004885c07437"),
        "orig": bytes.fromhex("4883ec38"),
        "patch": bytes.fromhex("31c0c390"),
        "match_offset": 0
    },
    {
        "id": 13,
        "name": "DebugTools_Awake",
        "pattern": bytes.fromhex(""),
        "orig": bytes.fromhex(""),
        "patch": bytes.fromhex(""),
        "match_offset": 0
    },
    {
        "id": 14,
        "name": "SpeedMultiplier",
        "pattern": bytes.fromhex("f30f107b34f30f597b30"),
        "orig": bytes.fromhex("f30f107b34"),
        "patch": bytes.fromhex("f30f107b34"),
        "match_offset": 0
    },
    {
        "id": 15,
        "name": "ManagersInstance_LEA",
        "pattern": bytes.fromhex("488d0d442ba903e837d2eeffc6056485d5030148"),
        "orig": bytes.fromhex("488d0d"),
        "patch": bytes.fromhex("488d0d"),
        "match_offset": 0
    },
    {
        "id": 16,
        "name": "WallClass_LEA",
        "pattern": bytes.fromhex("488d0d80247503e89301b6ffc60536b59c030148"),
        "orig": bytes.fromhex("488d0d"),
        "patch": bytes.fromhex("488d0d"),
        "match_offset": 0
    },
    {
        "id": 17,
        "name": "Droppable_CanBePickedUpByEnemy",
        "pattern": bytes.fromhex("0fb68114010000c3cccccccccccccccc"),
        "orig": bytes.fromhex("0fb68114010000c3"),
        "patch": bytes.fromhex("0fb68114010000c3"),
        "match_offset": 0
    },
    {
        "id": 18,
        "name": "Troll_DroppableSearchCondition",
        "pattern": bytes.fromhex("40534883ec20803d9e6ea00300488bd9"),
        "orig": bytes.fromhex("40534883ec20"),
        "patch": bytes.fromhex("40534883ec20"),
        "match_offset": 0
    },
    {
        "id": 19,
        "name": "Troll_PickupDog_MoveNext",
        "pattern": bytes.fromhex("48895c2410574883ec50803daf0d9f0300488bf9754f488d0d"),
        "orig": bytes.fromhex("48895c2410"),
        "patch": bytes.fromhex("31c0c39090"),
        "match_offset": 0
    },
    {
        "id": 20,
        "name": "Dog_SetTaken",
        "pattern": bytes.fromhex("48895c24084889742410574883ec20803d7d40d303000fb6f2"),
        "orig": bytes.fromhex("48895c2408"),
        "patch": bytes.fromhex("c390909090"),
        "match_offset": 0
    },
    {
        "id": 21,
        "name": "Character_Demote",
        "pattern": bytes.fromhex("48897c241055488bec4883ec60803d91"),
        "orig": bytes.fromhex("48897c241055"),
        "patch": bytes.fromhex("c39090909090"),
        "match_offset": 0
    },
    {
        "id": 22,
        "name": "Knight_HandleOnReceiveDamage",
        "pattern": bytes.fromhex("48895c2418574883ec50803da8e4c303"),
        "orig": bytes.fromhex("48895c2418"),
        "patch": bytes.fromhex("c390909090"),
        "match_offset": 0
    },
    {
        "id": 23,
        "name": "Archer_DelayDemote",
        "pattern": bytes.fromhex("48895c2408574883ec20803d166ad703"),
        "orig": bytes.fromhex("48895c2408"),
        "patch": bytes.fromhex("c390909090"),
        "match_offset": 0
    },
    {
        "id": 24,
        "name": "Troll_ApplyCollisionDamage",
        "pattern": bytes.fromhex("405553574157488d6c24c14881ec88000000803d567ca003"),
        "orig": bytes.fromhex("40555357"),
        "patch": bytes.fromhex("c3909090"),
        "match_offset": 0
    },
    {
        "id": 25,
        "name": "Wallet_DropCurrency_Dec",
        "pattern": bytes.fromhex("448d40ffe885200000f30f100dd9ef9f"),
        "orig": bytes.fromhex("448d40ffe885200000"),
        "patch": bytes.fromhex("4189c0909090909090"),
        "match_offset": 0
    },
    {
        "id": 26,
        "name": "Character_HandleOnReceiveDamage",
        "pattern": bytes.fromhex("48895c24205557415441564157488d6c"),
        "orig": bytes.fromhex("48895c2420"),
        "patch": bytes.fromhex("c390909090"),
        "match_offset": 0
    },
    {
        "id": 27,
        "name": "DebugTools_Update_Combo",
        "pattern": bytes.fromhex(""),
        "orig": bytes.fromhex(""),
        "patch": bytes.fromhex(""),
        "match_offset": 0
    },
    {
        "id": 28,
        "name": "SettingsManager_get_BuildType",
        "pattern": bytes.fromhex(""),
        "orig": bytes.fromhex(""),
        "patch": bytes.fromhex(""),
        "match_offset": 0
    },
    {
        "id": 29,
        "name": "DebugTools_Gatekeeper",
        "pattern": bytes.fromhex("7420488b0db803af0383"),
        "orig": bytes.fromhex("7420"),
        "patch": bytes.fromhex("eb20"),
        "match_offset": 0
    },
    {
        "id": 30,
        "name": "DebugTools_PulseTrigger",
        "pattern": bytes.fromhex(""),
        "orig": bytes.fromhex(""),
        "patch": bytes.fromhex(""),
        "match_offset": 0
    },
    {
        "id": 31,
        "name": "DebugTools_UniversalToggle",
        "pattern": bytes.fromhex("83bb2c050000017429"),
        "orig": bytes.fromhex("83bb2c050000017429"),
        "patch": bytes.fromhex("eb3090909090909090"),
        "match_offset": 0
    },
    {
        "id": 32,
        "name": "CurrencyBag_OverflowObserver",
        "pattern": bytes.fromhex("4889742420574883ec20803de1ee7f0300488bfa488bf1"),
        "orig": bytes.fromhex("4889742420"),
        "patch": bytes.fromhex("4889742420"),
        "match_offset": 0
    },
    {
        "id": 33,
        "name": "Droppable_CompanionPickupGuard",
        "pattern": bytes.fromhex("8b414c85c07503b001c383f8060f94c0c3"),
        "orig": bytes.fromhex("8b414c85c0"),
        "patch": bytes.fromhex("8b414c85c0"),
        "match_offset": 0
    },
    {
        "id": 34,
        "name": "TimeStatue_DayChargeDecrement",
        "pattern": bytes.fromhex("ff8b6801000083bb68010000007437488b0daff17403e862"),
        "orig": bytes.fromhex("ff8b68010000"),
        "patch": bytes.fromhex("909090909090"),
        "match_offset": 0
    },
    {
        "id": 35,
        "name": "SteedAbility_CooldownCheck",
        "pattern": bytes.fromhex("760d807b50000f94c04883c4205bc332c04883c4"),
        "orig": bytes.fromhex("760d"),
        "patch": bytes.fromhex("9090"),
        "match_offset": 0
    },
]

out = []
out.append("// Auto-generated by generate_crypto_header.py")
out.append("// Mixed Boolean Arithmetic (MBA) Encrypted Signature Table")
out.append("#pragma once")
out.append("#include <stdint.h>")
out.append("")
out.append(f"#define NUM_SIGNATURE_ITEMS {len(ITEMS)}")
out.append("")
out.append("struct EncryptedSignatureItem {")
out.append("    int id;")
out.append("    int match_offset;")
out.append("    int pat_len;")
out.append("    int pat_word_count;")
out.append("    uint32_t enc_pat[16];")
out.append("    int orig_len;")
out.append("    int orig_word_count;")
out.append("    uint32_t enc_orig[16];")
out.append("    int patch_len;")
out.append("    int patch_word_count;")
out.append("    uint32_t enc_patch[16];")
out.append("};")
out.append("")
out.append("static constexpr uint8_t kGameInitDigest[32] = {")
out.append("    " + ", ".join(f"0x{value:02X}" for value in env_key))
out.append("};")
out.append("")
out.append("static constexpr uint8_t kGame251InitDigest[32] = {")
out.append("    " + ", ".join(f"0x{value:02X}" for value in env_key_251))
out.append("};")
out.append("")
out.append("static constexpr uint8_t kGame252InitDigest[32] = {")
out.append("    " + ", ".join(f"0x{value:02X}" for value in env_key_252))
out.append("};")
out.append("")
out.append("static constexpr uint8_t kGame253InitDigest[32] = {")
out.append("    " + ", ".join(f"0x{value:02X}" for value in env_key_253))
out.append("};")
out.append("")
out.append("static constexpr uint8_t kGame254InitDigest[32] = {")
out.append("    " + ", ".join(f"0x{value:02X}" for value in env_key_254))
out.append("};")
out.append("")
out.append("static constexpr uint8_t kGame255InitDigest[32] = {")
out.append("    " + ", ".join(f"0x{value:02X}" for value in env_key_255))
out.append("};")
out.append("")
def add_table(name, overrides):
    out.append(f"static const EncryptedSignatureItem {name}[NUM_SIGNATURE_ITEMS] = {{")
    for idx, item in enumerate(ITEMS):
        k_item = k_words[idx % len(k_words)]
        pattern = bytes.fromhex(overrides[str(idx)]) if str(idx) in overrides else item['pattern']
        if len(pattern) != len(item['pattern']):
            raise ValueError(f'Invalid alternate signature length for entry {idx}')
        enc_pat, pat_len = encrypt_buffer(pattern, k_item)
        enc_orig, orig_len = encrypt_buffer(item["orig"], k_item ^ 0x3C6EF372)
        enc_patch, patch_len = encrypt_buffer(item["patch"], k_item ^ 0xA5B3C1D0)
        pat_str = ", ".join(f"0x{w:08X}u" for w in enc_pat)
        orig_str = ", ".join(f"0x{w:08X}u" for w in enc_orig)
        patch_str = ", ".join(f"0x{w:08X}u" for w in enc_patch)
        out.extend((
            "    {",
            f"        {item['id']}, // ID",
            f"        {item['match_offset']}, // match_offset",
            f"        {pat_len}, {len(enc_pat)}, {{ {pat_str} }},",
            f"        {orig_len}, {len(enc_orig)}, {{ {orig_str} }},",
            f"        {patch_len}, {len(enc_patch)}, {{ {patch_str} }}",
            "    },",
        ))
    out.append("};")
    out.append("")


def add_custom_table(name, items, words):
    if len(items) != len(ITEMS):
        raise ValueError(f'Expected {len(ITEMS)} signature items for {name}')
    out.append(f"static const EncryptedSignatureItem {name}[NUM_SIGNATURE_ITEMS] = {{")
    for idx, item in enumerate(items):
        if item['id'] != idx:
            raise ValueError(f'Out-of-order id {item["id"]} at index {idx} in {name}')
        k_item = words[idx % len(words)]
        pattern = bytes.fromhex(item['pattern'])
        orig = bytes.fromhex(item['orig'])
        patch = bytes.fromhex(item['patch'])
        if len(pattern) > 64 or len(orig) > 64 or len(patch) > 64:
            raise ValueError(f'Signature buffer exceeds 64 bytes for {name}[{idx}]')
        enc_pat, pat_len = encrypt_buffer(pattern, k_item)
        enc_orig, orig_len = encrypt_buffer(orig, k_item ^ 0x3C6EF372)
        enc_patch, patch_len = encrypt_buffer(patch, k_item ^ 0xA5B3C1D0)
        pat_str = ", ".join(f"0x{w:08X}u" for w in enc_pat)
        orig_str = ", ".join(f"0x{w:08X}u" for w in enc_orig)
        patch_str = ", ".join(f"0x{w:08X}u" for w in enc_patch)
        out.extend((
            "    {",
            f"        {item['id']}, // ID",
            f"        {item['match_offset']}, // match_offset",
            f"        {pat_len}, {len(enc_pat)}, {{ {pat_str} }},",
            f"        {orig_len}, {len(enc_orig)}, {{ {orig_str} }},",
            f"        {patch_len}, {len(enc_patch)}, {{ {patch_str} }}",
            "    },",
        ))
    out.append("};")
    out.append("")


alternate = json.loads(Path(__file__).with_name('game_binding_signatures.json').read_bytes())
if not set(alternate) <= {str(item['id']) for item in ITEMS if item['pattern']}:
    raise ValueError('Unknown alternate signature entry')
items_251 = json.loads(Path(__file__).with_name('game251_signatures.json').read_bytes())
items_252 = json.loads(Path(__file__).with_name('game252_signatures.json').read_bytes())
items_253 = json.loads(Path(__file__).with_name('game253_signatures.json').read_bytes())
items_254 = json.loads(Path(__file__).with_name('game254_signatures.json').read_bytes())
items_255 = json.loads(Path(__file__).with_name('game255_signatures.json').read_bytes())
add_table('g_EncryptedSignatures', {})
add_table('g_RelocatedSignatures', alternate)
add_custom_table('g_Game251Signatures', items_251, k_words_251)
add_custom_table('g_Game252Signatures', items_252, k_words_252)
add_custom_table('g_Game253Signatures', items_253, k_words_253)
add_custom_table('g_Game254Signatures', items_254, k_words_254)
add_custom_table('g_Game255Signatures', items_255, k_words_255)

header_content = "\n".join(out)
with open("encrypted_signatures.h", "w", encoding="utf-8") as f:
    f.write(header_content)

print(f"Generated encrypted_signatures.h with {len(ITEMS)} items successfully.")
