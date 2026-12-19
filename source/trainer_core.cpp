// -*- coding: utf-8 -*-
/*
 * Kingdom Two Crowns - Multi-Function Super Trainer Native Core Engine
 * Architecture: x86_64 Native PE DLL
 * 
 * 4-Layer Industrial-Grade Defense Integration:
 * 1. AOB Signature Pattern Scanning (0 hardcoded RVAs in entire binary)
 * 2. Dynamic Environmental Keying (Seed extracted at runtime from GameAssembly.dll code)
 * 3. Mixed Boolean Arithmetic (MBA) Non-Linear Affine Decryption Engine
 * 4. Control Flow Flattening (CFF) State-Machine Dispatcher
 */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <tlhelp32.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <math.h>
#include "pattern_scan.h"
#include <float.h>
#include <algorithm>
#include "native_state.h"
#include <vector>
#include "game_binding_contracts.h"
#include "game252_native_contracts.h"
#include "game253_native_contracts.h"
#include "game254_native_contracts.h"
#include "game255_native_contracts.h"

#include "encrypted_signatures.h"
#include "debug_menu_localization_terms.h"

#define EXPORT_API extern "C" __declspec(dllexport)
static bool CoreBattleObserverPrepareAttach(DWORD pid);

// --- Opaque Predicates & MBA Engine ---
static inline uint32_t mba_xor(uint32_t a, uint32_t b) {
    // Identity: a ^ b = (a | b) - (a & b)
    uint32_t term1 = (a | b);
    uint32_t term2 = (a & b);
    return term1 - term2;
}

static inline uint32_t mba_decrypt_word(uint32_t c, uint32_t k) {
    const uint32_t B2 = 0x369DEA0Fu;
    const uint32_t A2_inv = 0x56ED309Bu;
    const uint32_t B1 = 0x7F4A7C15u;
    const uint32_t A1_inv = 0x144CBC89u;

    uint32_t x2 = (c - B2) * A2_inv;
    uint32_t x1 = mba_xor(x2, k);
    uint32_t p = (x1 - B1) * A1_inv;
    return p;
}

static void mba_decrypt_buffer(const uint32_t* enc_words, int word_count, uint32_t seed_k, uint8_t* out_bytes, int raw_len) {
    for (int i = 0; i < word_count; i++) {
        uint32_t k_i = seed_k + (uint32_t)i * 0x61C88647u;
        uint32_t dec_word = mba_decrypt_word(enc_words[i], k_i);
        int rem = raw_len - i * 4;
        if (rem >= 4) {
            *(uint32_t*)(out_bytes + i * 4) = dec_word;
        } else if (rem > 0) {
            memcpy(out_bytes + i * 4, &dec_word, rem);
        }
    }
}

// --- Pure C Native SHA-256 Implementation (Zero Dependencies) ---
typedef struct {
    uint8_t data[64];
    uint32_t datalen;
    uint64_t bitlen;
    uint32_t state[8];
} SHA256_CTX;

#define ROTRIGHT(a,b) (((a) >> (b)) | ((a) << (32-(b))))
#define CH(x,y,z) (((x) & (y)) ^ (~(x) & (z)))
#define MAJ(x,y,z) (((x) & (y)) ^ ((x) & (z)) ^ ((y) & (z)))
#define EP0(x) (ROTRIGHT(x,2) ^ ROTRIGHT(x,13) ^ ROTRIGHT(x,22))
#define EP1(x) (ROTRIGHT(x,6) ^ ROTRIGHT(x,11) ^ ROTRIGHT(x,25))
#define SIG0(x) (ROTRIGHT(x,7) ^ ROTRIGHT(x,18) ^ ((x) >> 3))
#define SIG1(x) (ROTRIGHT(x,17) ^ ROTRIGHT(x,19) ^ ((x) >> 10))

static const uint32_t k_sha256[64] = {
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
};

static void sha256_transform(SHA256_CTX *ctx, const uint8_t data[]) {
    uint32_t a, b, c, d, e, f, g, h, i, j, t1, t2, m[64];
    for (i = 0, j = 0; i < 16; ++i, j += 4)
        m[i] = ((uint32_t)data[j] << 24) | ((uint32_t)data[j + 1] << 16) | ((uint32_t)data[j + 2] << 8) | ((uint32_t)data[j + 3]);
    for ( ; i < 64; ++i)
        m[i] = SIG1(m[i - 2]) + m[i - 7] + SIG0(m[i - 15]) + m[i - 16];
    a = ctx->state[0]; b = ctx->state[1]; c = ctx->state[2]; d = ctx->state[3];
    e = ctx->state[4]; f = ctx->state[5]; g = ctx->state[6]; h = ctx->state[7];
    for (i = 0; i < 64; ++i) {
        t1 = h + EP1(e) + CH(e,f,g) + k_sha256[i] + m[i];
        t2 = EP0(a) + MAJ(a,b,c);
        h = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    ctx->state[0] += a; ctx->state[1] += b; ctx->state[2] += c; ctx->state[3] += d;
    ctx->state[4] += e; ctx->state[5] += f; ctx->state[6] += g; ctx->state[7] += h;
}

static void sha256_init(SHA256_CTX *ctx) {
    ctx->datalen = 0;
    ctx->bitlen = 0;
    ctx->state[0] = 0x6a09e667; ctx->state[1] = 0xbb67ae85;
    ctx->state[2] = 0x3c6ef372; ctx->state[3] = 0xa54ff53a;
    ctx->state[4] = 0x510e527f; ctx->state[5] = 0x9b05688c;
    ctx->state[6] = 0x1f83d9ab; ctx->state[7] = 0x5be0cd19;
}

static void sha256_update(SHA256_CTX *ctx, const uint8_t data[], size_t len) {
    for (size_t i = 0; i < len; ++i) {
        ctx->data[ctx->datalen] = data[i];
        ctx->datalen++;
        if (ctx->datalen == 64) {
            sha256_transform(ctx, ctx->data);
            ctx->bitlen += 512;
            ctx->datalen = 0;
        }
    }
}

static void sha256_final(SHA256_CTX *ctx, uint8_t hash[]) {
    uint32_t i = ctx->datalen;
    if (ctx->datalen < 56) {
        ctx->data[i++] = 0x80;
        while (i < 56) ctx->data[i++] = 0x00;
    } else {
        ctx->data[i++] = 0x80;
        while (i < 64) ctx->data[i++] = 0x00;
        sha256_transform(ctx, ctx->data);
        memset(ctx->data, 0, 56);
    }
    ctx->bitlen += ctx->datalen * 8;
    ctx->data[63] = (uint8_t)(ctx->bitlen);
    ctx->data[62] = (uint8_t)(ctx->bitlen >> 8);
    ctx->data[61] = (uint8_t)(ctx->bitlen >> 16);
    ctx->data[60] = (uint8_t)(ctx->bitlen >> 24);
    ctx->data[59] = (uint8_t)(ctx->bitlen >> 32);
    ctx->data[58] = (uint8_t)(ctx->bitlen >> 40);
    ctx->data[57] = (uint8_t)(ctx->bitlen >> 48);
    ctx->data[56] = (uint8_t)(ctx->bitlen >> 56);
    sha256_transform(ctx, ctx->data);
    for (i = 0; i < 4; ++i) {
        hash[i]      = (uint8_t)((ctx->state[0] >> (24 - i * 8)) & 0x000000ff);
        hash[i + 4]  = (uint8_t)((ctx->state[1] >> (24 - i * 8)) & 0x000000ff);
        hash[i + 8]  = (uint8_t)((ctx->state[2] >> (24 - i * 8)) & 0x000000ff);
        hash[i + 12] = (uint8_t)((ctx->state[3] >> (24 - i * 8)) & 0x000000ff);
        hash[i + 16] = (uint8_t)((ctx->state[4] >> (24 - i * 8)) & 0x000000ff);
        hash[i + 20] = (uint8_t)((ctx->state[5] >> (24 - i * 8)) & 0x000000ff);
        hash[i + 24] = (uint8_t)((ctx->state[6] >> (24 - i * 8)) & 0x000000ff);
        hash[i + 28] = (uint8_t)((ctx->state[7] >> (24 - i * 8)) & 0x000000ff);
    }
}

// --- Internal Hook State Table ---
struct HookResolved {
    int id;
    uintptr_t target_address; // In-memory absolute address in target process
    int orig_len;
    uint8_t orig_bytes[64];
    int patch_len;
    uint8_t patch_bytes[64];
    int is_patched;
    int owned_len;
    uint8_t owned_bytes[64];
};

static HANDLE g_hProcess = NULL;
static DWORD g_TargetPid = 0;
static uintptr_t g_GameAssemblyBase = 0;
static uintptr_t g_WalletGate = 0;
static uintptr_t g_OverflowCallSite = 0;
static uint8_t g_OverflowOriginalCall[5] = {};
static uintptr_t g_DogGate = 0;
static uintptr_t g_PickupGate = 0;
static size_t g_GameAssemblySize = 0;
static int g_GameBindingLayout = 0;
static int g_GameAttachLayout = 0;

static bool IsGame252() { return g_GameAttachLayout == kGame252AttachLayout; }
static bool IsGame253Exact() { return g_GameAttachLayout == kGame253AttachLayout; }
static bool IsGame254() { return g_GameAttachLayout == kGame254AttachLayout; }
static bool IsGame255() { return g_GameAttachLayout == kGame255AttachLayout; }
// The 2.5.1-style object layout is shared by 2.5.3, 2.5.4 and 2.5.5. Keep the
// historical helper name for shared branches; build-specific evidence must
// branch on IsGame255()/IsGame254()/IsGame253Exact() when choosing a table.
static bool IsGame253() { return IsGame253Exact() || IsGame254() || IsGame255(); }

static uintptr_t GameAddress(uintptr_t original) {
    if (g_GameBindingLayout == 1 && original >= 0x65AD30 && original < 0x32A5E81)
        original += 0x10;
    else if (g_GameBindingLayout == kGame251FullLayout) {
        switch (original) {
            case 0x0045C270u: original = 0x01744330u; break; // il2cpp_init
            case 0x0051FA40u: original = 0x019F9200u; break; // DebugTools.SetState
            case 0x00546630u: original = 0x01A460A0u; break; // Droppable.Drop(2)
            case 0x0065F860u: original = 0x01C8AA70u; break; // MainCamera.LateUpdate
            case 0x00660F80u: original = 0x01C8DBB0u; break; // MainCamera.SetTarget(4)
            case 0x006A0100u: original = 0x01D0E9C0u; break; // NetworkBigBoss.get_HasWorldAuth
            case 0x006A4360u: original = 0x01D162A0u; break; // NetworkPostbox.RegisterObject(2)
            case 0x006F2C60u: original = 0x01DA76B0u; break; // PayableUpgrade.SetNextPrefab
            case 0x006F3300u: original = 0x01DA80E0u; break; // PayableUpgrade.UpgradeNow
            case 0x007045D0u: original = 0x01DCA7E0u; break; // Player.CoinFellFromBag
            case 0x00874130u: original = 0x020A5110u; break; // DebugTeleportButton.TryGetTeleportLocationPosition
            case 0x008A793Bu: original = 0x02114E08u; break; // Wallet.DropCurrency CanDropCurrency call site
            case 0x008A9C60u: original = 0x021189B0u; break; // Wallet.SetCurrency
            case 0x008A9D18u: original = 0x02118AC9u; break; // Wallet.SetCurrency TotalCapacity bound
            case 0x00A5DA40u: original = 0x02496C50u; break; // ConstructionBuildingComponent.ForceComplete
            case 0x02E23850u: original = 0x089933D0u; break; // Component.get_gameObject
            case 0x02E239D0u: original = 0x089935D0u; break; // Component.get_transform
            case 0x02E28FE0u: original = 0x0899F820u; break; // GameObject.SetActive
            case 0x02E3C790u: original = 0x089C3160u; break; // Transform.get_position
            case 0x02E3D2F0u: original = 0x089C4480u; break; // Transform.set_position
            case 0x03FAB6F0u: original = 0x0CAA0D58u; break; // DebugTools Awake method slot
            case 0x03FB35B8u: original = 0x0CAA8CE0u; break; // BiomeData.GetAssetSwap slot
            case 0x03FB9C78u: original = 0x0CA9E3A8u; break; // CameraMarshaller.get_Inst slot
            case 0x03FCFD60u: original = 0x0CAB5498u; break; // Object.Instantiate<GameObject>(3) slot
            case 0x03FE1440u: original = 0x0CAD5AE8u; break; // IslandSaveData_TypeInfo slot
            case 0x0400E928u: original = 0x0CB03CB8u; break; // NetworkPostbox_TypeInfo slot
            default: break;
        }
        if (IsGame252()) original = Game252Rva(original);
        else if (IsGame255()) original = Game255Rva(original);
        else if (IsGame254()) original = Game254Rva(original);
        else if (IsGame253Exact()) original = Game253Rva(original);
    }
    return g_GameAssemblyBase + original;
}
static HookResolved g_Hooks[NUM_SIGNATURE_ITEMS];
static int g_Attached = 0;
// A credit is only created by a confirmed deposit made when leaving capacity
// mode. The coins themselves remain in the game's actual treasury.
struct CapacityReturnCredit {
    uintptr_t bank=0, bankNative=0, player=0, playerNative=0, wallet=0, walletNative=0, kingdom=0;
    uint64_t remaining=0;
};
static CapacityReturnCredit g_CapacityReturns[2] = {};
static float g_MonarchSpeedMultiplier = 1.0f;
static float g_NpcSpeedMultiplier = 1.0f;
static uintptr_t g_NpcSpeedRemote = 0;
static float g_SpeedMultiplier = 1.0f;
#include "native_diagnostics.h"

// Pointers dynamically resolved via LEA
static uintptr_t g_ManagersInstancePtr = 0;
static uintptr_t g_WallClassPtr = 0;

// Unity Main Thread Bridge for DebugTools and teleport (MainCamera.LateUpdate)
static uintptr_t g_pBridge = 0;
static uint8_t g_OrigMainCameraBytes[24] = {0};
static int g_BridgeHooked = 0;
static bool g_BridgeInitialized=false;
static bool g_BridgeEverPublished=false;
static uint8_t g_BridgeEntryBytes[24]={};
static size_t g_BridgeEntryLen = 16;
static uintptr_t g_DebugToolsStaticFields = 0;
static uintptr_t g_DebugToolsInst = 0;
static __declspec(thread) uint64_t g_RequestedScene[7] = {};
EXPORT_API void __cdecl Core_SetBridgeContext(const uint64_t* context, int count) {
    if (context && count == 7) memcpy(g_RequestedScene, context, sizeof(g_RequestedScene));
    else memset(g_RequestedScene, 0, sizeof(g_RequestedScene));
}
static BOOL ApplyHook(int hookId, int enable);
static int EnsureMainThreadBridge();
static bool BridgeIsIdle();
static void ResetProcessCaches();
static SRWLOCK g_BridgeLock = SRWLOCK_INIT;
struct BridgeGuard {
    BridgeGuard() { AcquireSRWLockExclusive(&g_BridgeLock); }
    ~BridgeGuard() { ReleaseSRWLockExclusive(&g_BridgeLock); }
};
static SRWLOCK g_MoneyModeLock=SRWLOCK_INIT;
static uintptr_t g_WalletGrantRemote=0;
struct MoneyGuard {
    bool held;
    MoneyGuard(bool needed):held(needed) {if(held)AcquireSRWLockExclusive(&g_MoneyModeLock);}
    ~MoneyGuard(){if(held)ReleaseSRWLockExclusive(&g_MoneyModeLock);}
};
struct MoneyReadGuard {
    MoneyReadGuard(){AcquireSRWLockShared(&g_MoneyModeLock);}
    ~MoneyReadGuard(){ReleaseSRWLockShared(&g_MoneyModeLock);}
};

// Cheat state toggles (0 to 31)
static int g_CheatEnabled[32] = {0};
static bool RestoreCitizenProtection();
static void RestoreWallProtection();
static void MaintainCitizenProtection(uintptr_t kingdom);
static void RestoreNpcSpeed();
static void MaintainNpcSpeed(uintptr_t kingdom);

static struct {
    uintptr_t mount, native, managers, coop;
    float original[2], applied[2];
} g_PluginMount = {};
static bool RestorePluginMount();
static uintptr_t CapacityCoopFlag(uintptr_t managers);

// Helper to validate user-mode 64-bit pointers (avoid null-page guard and kernel space)
static inline BOOL IsValidUserPtr(uintptr_t addr) {
    return (addr >= 0x10000ULL && addr <= 0x7FFFFFFEFFFFULL);
}

EXPORT_API int __cdecl Core_IsValidPtr(uintptr_t addr) {
    return IsValidUserPtr(addr) ? 1 : 0;
}

// Safe Remote Memory Read/Write
struct HUDReadBlock { uintptr_t address; unsigned generation; uint8_t data[128]; };
static __declspec(thread) HUDReadBlock g_HUDReadBlocks[1024];
static __declspec(thread) unsigned g_HUDReadGeneration = 0;
static __declspec(thread) int g_HUDReadActive = 0;
static __declspec(thread) int g_HUDSystemReads = 0;
EXPORT_API void __cdecl Core_BeginHUDScan() {
    if (++g_HUDReadGeneration == 0) {
        memset(g_HUDReadBlocks, 0, sizeof(g_HUDReadBlocks));
        ++g_HUDReadGeneration;
    }
    g_HUDReadActive = 1;
    g_HUDSystemReads = 0;
}
EXPORT_API void __cdecl Core_EndHUDScan() { g_HUDReadActive = 0; }
EXPORT_API int __cdecl Core_GetHUDReadCount() { return g_HUDSystemReads; }
EXPORT_API int __cdecl Core_ReadProcessMem(uintptr_t addr, void* buf, size_t size) {
    if (!g_hProcess || !buf || !IsValidUserPtr(addr)) return 0;
    if (g_HUDReadActive && size <= 128) {
        uintptr_t start = addr & ~(uintptr_t)127;
        if (addr + size <= start + 128) {
            HUDReadBlock& block = g_HUDReadBlocks[(start >> 7) % 1024];
            if (block.generation != g_HUDReadGeneration || block.address != start) {
                SIZE_T count = 0;
                ++g_HUDSystemReads;
                if (!ReadProcessMemory(g_hProcess, (LPCVOID)start, block.data, 128, &count) || count != 128)
                    return 0;
                block.address = start;
                block.generation = g_HUDReadGeneration;
            }
            memcpy(buf, block.data + addr - start, size);
            return 1;
        }
    }
    if (g_HUDReadActive) ++g_HUDSystemReads;
    SIZE_T read = 0;
    return (ReadProcessMemory(g_hProcess, (LPCVOID)addr, buf, size, &read) && (read == size)) ? 1 : 0;
}

#ifdef CROWNWATCH_NATIVE_TESTS
static bool (*g_TestRejectWrite)(uintptr_t,const void*,size_t)=nullptr;
#endif
EXPORT_API int __cdecl Core_WriteProcessMem(uintptr_t addr, const void* buf, size_t size) {
    if (g_GameBindingLayout == kGame251HudLayout) return 0;
    NativeStateGuard nativeStateGuard;
#ifdef CROWNWATCH_NATIVE_TESTS
    if(g_TestRejectWrite && g_TestRejectWrite(addr,buf,size))return 0;
#endif
    if (!g_hProcess || !buf || !size || !IsValidUserPtr(addr) || size>0x7FFFFFFEFFFFULL-addr) {
        SetNativeWin32Error("WriteProcessMemory arguments",g_hProcess?ERROR_INVALID_ADDRESS:ERROR_INVALID_HANDLE);return 0;
    }
    DWORD oldProtect = 0;
    if (!VirtualProtectEx(g_hProcess, (LPVOID)addr, size, PAGE_EXECUTE_READWRITE, &oldProtect)) {
        SetNativeWin32Error("VirtualProtectEx",GetLastError());return 0;
    }
    SIZE_T written = 0;
    BOOL ok = WriteProcessMemory(g_hProcess, (LPVOID)addr, buf, size, &written);
    DWORD error=ok?ERROR_PARTIAL_COPY:GetLastError();
    DWORD ignored=0;BOOL restored=VirtualProtectEx(g_hProcess,(LPVOID)addr,size,oldProtect,&ignored);
    if(!ok || written!=size){SetNativeWin32Error("WriteProcessMemory",error);return 0;}
    if(!restored){SetNativeWin32Error("VirtualProtectEx restore",GetLastError());return 0;}
    return 1;
}

#include "native_hook_ownership.h"

EXPORT_API uintptr_t __cdecl Core_ReadPtr(uintptr_t addr) {
    uintptr_t p = 0;
    return Core_ReadProcessMem(addr, &p, sizeof(p)) ? p : 0;
}

EXPORT_API float __cdecl Core_ReadFloat(uintptr_t addr) {
    float f = 0.0f;
    return Core_ReadProcessMem(addr, &f, sizeof(f)) ? f : 0.0f;
}

EXPORT_API int __cdecl Core_ReadInt(uintptr_t addr) {
    int v = 0;
    return Core_ReadProcessMem(addr, &v, sizeof(v)) ? v : 0;
}

EXPORT_API uint8_t __cdecl Core_ReadByte(uintptr_t addr) {
    uint8_t b = 0;
    return Core_ReadProcessMem(addr, &b, sizeof(b)) ? b : 0;
}

EXPORT_API int __cdecl Core_WriteFloat(uintptr_t addr, float f) {
    return Core_WriteProcessMem(addr, &f, sizeof(f));
}

#include "monarch_speed_native.h"

EXPORT_API int __cdecl Core_WriteInt(uintptr_t addr, int val) {
    return Core_WriteProcessMem(addr, &val, sizeof(val));
}

EXPORT_API int __cdecl Core_WriteByte(uintptr_t addr, uint8_t val) {
    return Core_WriteProcessMem(addr, &val, sizeof(val));
}

EXPORT_API uintptr_t __cdecl Core_GetManagersPtr() {
    return g_ManagersInstancePtr;
}

static uintptr_t GetManagersInst() {
    if (!g_Attached || !IsValidUserPtr(g_ManagersInstancePtr)) return 0;
    uintptr_t methodInfo = Core_ReadPtr(g_ManagersInstancePtr);
    if (!IsValidUserPtr(methodInfo)) return 0;
    uintptr_t declaringClass = Core_ReadPtr(methodInfo + 0x20);
    if (!IsValidUserPtr(declaringClass)) return 0;
    uintptr_t genericRgctx = Core_ReadPtr(declaringClass + 0xC0);
    if (!IsValidUserPtr(genericRgctx)) return 0;
    uintptr_t classInstance = Core_ReadPtr(genericRgctx + 0x10);
    if (!IsValidUserPtr(classInstance)) return 0;
    uintptr_t staticFields = Core_ReadPtr(classInstance + 0xB8);
    if (!IsValidUserPtr(staticFields)) return 0;
    return Core_ReadPtr(staticFields);
}

EXPORT_API int __cdecl Core_IsGameInPlay() {
    uintptr_t managersInst = GetManagersInst();
    if (!IsValidUserPtr(managersInst)) return 0;
    uintptr_t kingdom = Core_ReadPtr(managersInst + 0x58);
    if (!IsValidUserPtr(kingdom)) return 0;
    uintptr_t p1 = Core_ReadPtr(kingdom + 0x80);
    return IsValidUserPtr(p1) ? 1 : 0;
}

EXPORT_API uintptr_t __cdecl Core_GetWallClassPtr() {
    return g_WallClassPtr;
}

EXPORT_API uintptr_t __cdecl Core_GetModuleBase() {
    return g_GameAssemblyBase;
}

EXPORT_API HANDLE __cdecl Core_GetProcessHandle() {
    return g_hProcess;
}

// Module Finding
static uintptr_t FindRemoteModule(DWORD pid, const wchar_t* modName, size_t* outSize) {
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid);
    if (snap == INVALID_HANDLE_VALUE || snap == 0) return 0;
    MODULEENTRY32W me;
    me.dwSize = sizeof(me);
    uintptr_t base = 0;
    if (Module32FirstW(snap, &me)) {
        do {
            if (_wcsicmp(me.szModule, modName) == 0) {
                base = (uintptr_t)me.modBaseAddr;
                if (outSize) *outSize = (size_t)me.modBaseSize;
                break;
            }
        } while (Module32NextW(snap, &me));
    }
    CloseHandle(snap);
    return base;
}

// Remote Export Lookup
static bool FitsImage(uint64_t offset,uint64_t count,uint64_t length) {
    return offset<=length && count<=length-offset;
}
static uintptr_t FindRemoteExport(uintptr_t modBase,const char* funcName) {
    if(!IsValidUserPtr(modBase) || !funcName || !funcName[0])return 0;
    IMAGE_DOS_HEADER dos={};IMAGE_NT_HEADERS64 nt={};
    if(!Core_ReadProcessMem(modBase,&dos,sizeof(dos)) || dos.e_magic!=IMAGE_DOS_SIGNATURE ||
       dos.e_lfanew<(LONG)sizeof(dos) || dos.e_lfanew>1024*1024 ||
       !Core_ReadProcessMem(modBase+dos.e_lfanew,&nt,sizeof(nt)) || nt.Signature!=IMAGE_NT_SIGNATURE ||
       nt.OptionalHeader.Magic!=IMAGE_NT_OPTIONAL_HDR64_MAGIC || !nt.OptionalHeader.NumberOfRvaAndSizes)return 0;
    uint64_t size=nt.OptionalHeader.SizeOfImage;
    if(size<4096 || size>0x80000000ULL || !FitsImage(dos.e_lfanew,sizeof(nt),size) ||
       modBase>0x7FFFFFFEFFFFULL-size)return 0;
    const auto exportData=nt.OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT];
    if(!exportData.VirtualAddress || !FitsImage(exportData.VirtualAddress,exportData.Size,size) ||
       exportData.Size<sizeof(IMAGE_EXPORT_DIRECTORY))return 0;
    IMAGE_EXPORT_DIRECTORY dir={};
    if(!Core_ReadProcessMem(modBase+exportData.VirtualAddress,&dir,sizeof(dir)))return 0;
    uint64_t count=dir.NumberOfNames,functions=dir.NumberOfFunctions;
    if(!count || !functions || count>65536 || functions>65536 ||
       !FitsImage(dir.AddressOfNames,count*sizeof(DWORD),size) ||
       !FitsImage(dir.AddressOfNameOrdinals,count*sizeof(WORD),size) ||
       !FitsImage(dir.AddressOfFunctions,functions*sizeof(DWORD),size))return 0;
    std::vector<DWORD> names((size_t)count),rvas((size_t)functions);
    std::vector<WORD> ordinals((size_t)count);
    if(!Core_ReadProcessMem(modBase+dir.AddressOfNames,names.data(),names.size()*sizeof(DWORD)) ||
       !Core_ReadProcessMem(modBase+dir.AddressOfNameOrdinals,ordinals.data(),ordinals.size()*sizeof(WORD)) ||
       !Core_ReadProcessMem(modBase+dir.AddressOfFunctions,rvas.data(),rvas.size()*sizeof(DWORD)))return 0;
    for(size_t i=0;i<names.size();++i) {
        if(!FitsImage(names[i],1,size) || ordinals[i]>=rvas.size())continue;
        char name[128]={};size_t length=(size_t)min((uint64_t)sizeof(name),size-names[i]);
        if(!Core_ReadProcessMem(modBase+names[i],name,length) || !memchr(name,0,length) || strcmp(name,funcName))continue;
        DWORD rva=rvas[ordinals[i]];
        // A forwarder is an export-directory string, not an executable address.
        if(!rva || !FitsImage(rva,1,size) || (rva>=exportData.VirtualAddress &&
           rva-exportData.VirtualAddress<exportData.Size))return 0;
        return modBase+rva;
    }
    return 0;
}

// Memory Pattern Scanning in Target Process
struct ScanSnapshot {
    struct Region { uintptr_t address; size_t size; uint8_t* bytes; } regions[96] = {};
    int count = 0, reads = 0;
    unsigned frequency[256] = {};
    ~ScanSnapshot() { for (int i=0; i<count; ++i) free(regions[i].bytes); }
    bool load(uintptr_t base, size_t moduleSize) {
        IMAGE_DOS_HEADER dos = {}; IMAGE_NT_HEADERS64 nt = {};
        reads = 3; // DOS, NT and section table, plus each executable section.
        if (!Core_ReadProcessMem(base, &dos, sizeof(dos)) || dos.e_magic != IMAGE_DOS_SIGNATURE ||
            dos.e_lfanew < 0 || (size_t)dos.e_lfanew + sizeof(nt) > moduleSize ||
            !Core_ReadProcessMem(base + dos.e_lfanew, &nt, sizeof(nt)) ||
            nt.Signature != IMAGE_NT_SIGNATURE || nt.FileHeader.NumberOfSections > 96 ||
            nt.OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC) return false;
        uintptr_t table = base + dos.e_lfanew + 4 + sizeof(IMAGE_FILE_HEADER) + nt.FileHeader.SizeOfOptionalHeader;
        IMAGE_SECTION_HEADER sections[96] = {};
        size_t tableSize = nt.FileHeader.NumberOfSections * sizeof(IMAGE_SECTION_HEADER);
        if (table < base || table-base+tableSize > moduleSize || !Core_ReadProcessMem(table, sections, tableSize)) return false;
        for (int i=0; i<nt.FileHeader.NumberOfSections; ++i) {
            const IMAGE_SECTION_HEADER& section = sections[i];
            size_t size = section.Misc.VirtualSize;
            if (!(section.Characteristics & IMAGE_SCN_MEM_EXECUTE) || !size) continue;
            if (section.VirtualAddress > moduleSize || size > moduleSize-section.VirtualAddress || size > 256*1024*1024) return false;
            uint8_t* bytes = (uint8_t*)malloc(size);
            if (!bytes) return false;
            ++reads;
            if (!Core_ReadProcessMem(base+section.VirtualAddress, bytes, size)) { free(bytes); return false; }
            regions[count++] = {base+section.VirtualAddress, size, bytes};
            for (size_t offset=0; offset<size; offset+=1024) ++frequency[bytes[offset]];
        }
        return count > 0;
    }
};
static int g_HookMatchCounts[NUM_SIGNATURE_ITEMS] = {};
static double g_AttachScanMs = 0;
static int g_AttachScanReads = 0;
static uintptr_t ScanRemotePattern(const ScanSnapshot& image, const uint8_t* pattern, size_t length, int* matches) {
    uintptr_t found = 0; *matches = 0;
    if (!length) return 0;
    size_t anchor = 0;
    for (size_t i=1; i<length; ++i) if (image.frequency[pattern[i]] < image.frequency[pattern[anchor]]) anchor = i;
    for (int i=0; i<image.count; ++i) {
        size_t first = 0;
        int count = FindPatternMatches(image.regions[i].bytes, image.regions[i].size, pattern, length, &first, anchor);
        if (count && !*matches) found = image.regions[i].address+first;
        *matches += count;
        if (*matches >= 2) { *matches = 2; return 0; }
    }
    return *matches == 1 ? found : 0;
}
EXPORT_API int __cdecl Core_GetHookMatchCount(int hook) {
    return hook >= 0 && hook < NUM_SIGNATURE_ITEMS ? g_HookMatchCounts[hook] : 0;
}
EXPORT_API double __cdecl Core_GetAttachScanMs() { return g_AttachScanMs; }
EXPORT_API int __cdecl Core_GetAttachScanReadCount() { return g_AttachScanReads; }

// ==============================================================================
// Control Flow Flattening (CFF) Dispatcher for Core Attachment & Decryption
// ==============================================================================
#define CFF_STATE_INIT       0x18F4A2C1u
#define CFF_STATE_OPEN_PROC  0x4B29E30Du
#define CFF_STATE_ENV_KEY    0x8E12F5A3u
#define CFF_STATE_DECRYPT    0x3C9A1D84u
#define CFF_STATE_SCAN_ALL   0x720B4E91u
#define CFF_STATE_FINALIZE   0x9F338A2Cu
#define CFF_STATE_FAIL       0xDEADBEEFu

static bool VerifyGameBindingLayout(int layout) {
    IMAGE_DOS_HEADER dos = {};
    IMAGE_NT_HEADERS64 nt = {};
    if (!Core_ReadProcessMem(g_GameAssemblyBase, &dos, sizeof(dos)) ||
        dos.e_magic != IMAGE_DOS_SIGNATURE || dos.e_lfanew < sizeof(dos) || dos.e_lfanew > 4096 ||
        !Core_ReadProcessMem(g_GameAssemblyBase + dos.e_lfanew, &nt, sizeof(nt)) ||
        nt.Signature != IMAGE_NT_SIGNATURE || nt.FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64 ||
        nt.OptionalHeader.NumberOfRvaAndSizes <= IMAGE_DIRECTORY_ENTRY_EXCEPTION) return false;
    const auto& table = nt.OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXCEPTION];
    const bool is252 = layout == kGame252AttachLayout;
    const bool is253 = layout == kGame253AttachLayout;
    const bool is254 = layout == kGame254AttachLayout;
    const bool is255 = layout == kGame255AttachLayout;
    const bool is251 = layout == kGame251HudLayout || layout == kGame251FullLayout;
    const DWORD imageSize = is255 ? kGame255ImageSize : is254 ? kGame254ImageSize : is253 ? kGame253ImageSize : is252 ? kGame252ImageSize : is251 ? kGame251ImageSize : 0;
    if (imageSize && (nt.OptionalHeader.SizeOfImage != imageSize || g_GameAssemblySize != imageSize)) return false;
    const DWORD expectedSize = is255 ? kGame255FunctionTableSize : is254 ? kGame254FunctionTableSize : is253 ? kGame253FunctionTableSize : is252 ? kGame252FunctionTableSize :
        is251 ? kGame251FunctionTableSize : kCurrentFunctionTableSize;
    if (!table.VirtualAddress || table.Size != expectedSize ||
        table.VirtualAddress > g_GameAssemblySize || table.Size > g_GameAssemblySize - table.VirtualAddress) return false;
    std::vector<uint8_t> bytes(table.Size);
    if (!Core_ReadProcessMem(g_GameAssemblyBase + table.VirtualAddress, bytes.data(), bytes.size())) return false;
    SHA256_CTX ctx;
    uint8_t digest[32];
    sha256_init(&ctx);
    sha256_update(&ctx, bytes.data(), bytes.size());
    sha256_final(&ctx, digest);
    const auto& expected = is255 ? kGame255FunctionTableDigest : is254 ? kGame254FunctionTableDigest : is253 ? kGame253FunctionTableDigest : is252 ? kGame252FunctionTableDigest :
        is251 ? kGame251FunctionTableDigest : (layout == 1 ? kCurrentFunctionTableDigest : kOriginalFunctionTableDigest);
    return memcmp(digest, expected, sizeof(digest)) == 0;
}

EXPORT_API int __cdecl Core_AttachWithLayout(DWORD pid, int layout) {
    NativeStateGuard nativeStateGuard;
    if (layout < 0 || layout > kGame255AttachLayout) return 0;
    const bool hudOnly = layout == kGame251HudLayout;
    if (g_Attached && g_hProcess) {
        DWORD exitCode = 0;
        if(!GetExitCodeProcess(g_hProcess,&exitCode))return 0;
        if(exitCode==STILL_ACTIVE) {
            if(g_TargetPid==pid && g_GameAttachLayout==layout)return 1;
            SetNativeMessage("Detach the current live process before attaching another");return 0;
        }
    }

    if (!CoreBattleObserverPrepareAttach(pid)) return 0;
    BridgeGuard attachGuard;
    // Reset state
    if (g_hProcess) {
        CloseHandle(g_hProcess);
        g_hProcess = NULL;
    }
    g_Attached = 0;
    ResetProcessCaches();
    g_TargetPid = pid;
    g_DogGate = 0;
    g_PickupGate = 0;
    g_NpcSpeedRemote = 0;
    for(auto& entry:g_SteedCache)entry={};
    g_pBridge = 0;
    g_BridgeHooked = 0;g_BridgeInitialized=false;g_BridgeEverPublished=false;
    memset(g_BridgeEntryBytes,0,sizeof(g_BridgeEntryBytes));
    g_DebugToolsStaticFields = 0;
    g_DebugToolsInst = 0;
    memset(g_OrigMainCameraBytes, 0, sizeof(g_OrigMainCameraBytes));
    memset(g_Hooks, 0, sizeof(g_Hooks));
    memset(g_HookMatchCounts, 0, sizeof(g_HookMatchCounts));
    g_AttachScanMs = 0; g_AttachScanReads = 0;

    ScanSnapshot scanImage;
    LARGE_INTEGER scanStart = {}, scanEnd = {}, scanFrequency = {};
    uint32_t state = CFF_STATE_INIT;
    uint8_t envSeed[32];
    uint8_t envKeyHash[32];
    uint32_t kWords[8];

    while (state != 0xFFFFFFFFu) {
        switch (state) {
            case CFF_STATE_INIT: {
                // Step 1: Open Target Process
                const DWORD access = hudOnly ? PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION : PROCESS_ALL_ACCESS;
                g_hProcess = OpenProcess(access, FALSE, pid);
                if (!g_hProcess) {
                    SetNativeMessage("OpenProcess failed, error=%lu", GetLastError());
                    state = CFF_STATE_FAIL;
                    break;
                }
                // Step 2: Locate GameAssembly.dll
                g_GameAssemblyBase = FindRemoteModule(pid, L"GameAssembly.dll", &g_GameAssemblySize);
                if (!g_GameAssemblyBase || g_GameAssemblySize == 0) {
                    SetNativeMessage("GameAssembly.dll not found in process %lu", pid);
                    state = CFF_STATE_FAIL;
                    break;
                }
                if (!VerifyGameBindingLayout(layout)) {
                    SetNativeMessage("Loaded game assembly does not match the checked binding layout; restart the game after updating");
                    state = CFF_STATE_FAIL;
                    break;
                }
                g_GameAttachLayout = layout;
                g_GameBindingLayout = (IsGame252() || IsGame253()) ? kGame251FullLayout : layout;
                if (hudOnly) {
                    g_ManagersInstancePtr = g_GameAssemblyBase + kGame251ManagersMethodSlot;
                    g_WallClassPtr = g_GameAssemblyBase + kGame251WallClassSlot;
                    g_Attached = 1;
                    SetNativeMessage("Attached for HUD reads");
                    return 1;
                }
                state = CFF_STATE_ENV_KEY;
                break;
            }

            case CFF_STATE_ENV_KEY: {
                // Layer 2: Dynamic Environmental Keying
                // Locate il2cpp_init export in remote memory
                uintptr_t il2cppInitAddr = FindRemoteExport(g_GameAssemblyBase, "il2cpp_init");
                if (!il2cppInitAddr) {
                    il2cppInitAddr = GameAddress(0x45C270u);
                }

                // Read 32 bytes prologue directly from remote memory
                if (!Core_ReadProcessMem(il2cppInitAddr, envSeed, 32)) {
                    SetNativeMessage("Failed to read environmental key bytes from target");
                    state = CFF_STATE_FAIL;
                    break;
                }

                // Hash remote environmental bytes with pure SHA-256
                SHA256_CTX ctx;
                sha256_init(&ctx);
                sha256_update(&ctx, envSeed, 32);
                sha256_final(&ctx, envKeyHash);
                const uint8_t* expectedInit = IsGame255() ? kGame255InitDigest : IsGame254() ? kGame254InitDigest : IsGame253Exact() ? kGame253InitDigest : IsGame252() ? kGame252InitDigest : g_GameBindingLayout == kGame251FullLayout
                    ? kGame251InitDigest : kGameInitDigest;
                if (memcmp(envKeyHash, expectedInit, sizeof(envKeyHash)) != 0) {
                    SetNativeMessage("GameAssembly runtime does not match the supported binding family");
                    state = CFF_STATE_FAIL;
                    break;
                }

                for (int i = 0; i < 8; i++) {
                    kWords[i] = *(uint32_t*)(envKeyHash + i * 4);
                }

                state = CFF_STATE_DECRYPT;
                break;
            }

            case CFF_STATE_DECRYPT: {
                QueryPerformanceFrequency(&scanFrequency); QueryPerformanceCounter(&scanStart);
                if (!scanImage.load(g_GameAssemblyBase, g_GameAssemblySize)) {
                    SetNativeMessage("Executable section snapshot unavailable");
                    state = CFF_STATE_FAIL; break;
                }
                // Layer 3: MBA Mixed Boolean Arithmetic Decryption
                // Layer 1: AOB Pattern Scanning Database Setup
                for (int i = 0; i < NUM_SIGNATURE_ITEMS; i++) {
                    const EncryptedSignatureItem* enc = IsGame255() ? &g_Game255Signatures[i] : IsGame254() ? &g_Game254Signatures[i] : IsGame253Exact() ? &g_Game253Signatures[i] : IsGame252() ? &g_Game252Signatures[i] : g_GameBindingLayout == kGame251FullLayout
                        ? &g_Game251Signatures[i]
                        : (g_GameBindingLayout == 1 ? &g_RelocatedSignatures[i] : &g_EncryptedSignatures[i]);
                    if (!enc->pat_len) continue;
                    g_Hooks[i].id = enc->id;
                    g_Hooks[i].orig_len = enc->orig_len;
                    g_Hooks[i].patch_len = enc->patch_len;
                    g_Hooks[i].is_patched = 0;

                    uint32_t k_item = kWords[i % 8];

                    uint8_t decPattern[64];
                    mba_decrypt_buffer(enc->enc_pat, enc->pat_word_count, k_item, decPattern, enc->pat_len);
                    mba_decrypt_buffer(enc->enc_orig, enc->orig_word_count, k_item ^ 0x3C6EF372u, g_Hooks[i].orig_bytes, enc->orig_len);
                    mba_decrypt_buffer(enc->enc_patch, enc->patch_word_count, k_item ^ 0xA5B3C1D0u, g_Hooks[i].patch_bytes, enc->patch_len);

                    // Scan in remote memory
                    uintptr_t found = ScanRemotePattern(scanImage, decPattern, enc->pat_len, &g_HookMatchCounts[i]);
                    if (found) {
                        g_Hooks[i].target_address = found + enc->match_offset;
                    } else {
                        g_Hooks[i].target_address = 0;
                    }
                }

                QueryPerformanceCounter(&scanEnd);
                g_AttachScanMs = scanFrequency.QuadPart ? 1000.0*(scanEnd.QuadPart-scanStart.QuadPart)/scanFrequency.QuadPart : 0;
                g_AttachScanReads = scanImage.reads;
                state = CFF_STATE_FINALIZE;
                break;
            }

            case CFF_STATE_FINALIZE: {
                // Resolve RIP-relative pointers for Managers and Wall
                // Item 15: ManagersInstance LEA
                if (g_Hooks[15].target_address) {
                    int32_t disp = 0;
                    if (Core_ReadProcessMem(g_Hooks[15].target_address + 3, &disp, 4)) {
                        uintptr_t rip = g_Hooks[15].target_address + 7;
                        g_ManagersInstancePtr = rip + disp;
                    }
                }
                // Item 16: WallClass LEA
                if (g_Hooks[16].target_address) {
                    int32_t disp = 0;
                    if (Core_ReadProcessMem(g_Hooks[16].target_address + 3, &disp, 4)) {
                        uintptr_t rip = g_Hooks[16].target_address + 7;
                        g_WallClassPtr = rip + disp;
                    }
                }

                if (!g_ManagersInstancePtr ||
                    (g_GameBindingLayout == kGame251FullLayout &&
                     (g_ManagersInstancePtr != g_GameAssemblyBase + (IsGame255() ? kGame255ManagersMethodSlot : IsGame254() ? kGame254ManagersMethodSlot : IsGame253Exact() ? kGame253ManagersMethodSlot : IsGame252() ? kGame252ManagersMethodSlot : kGame251ManagersMethodSlot) ||
                      g_WallClassPtr != g_GameAssemblyBase + (IsGame255() ? kGame255WallClassSlot : IsGame254() ? kGame254WallClassSlot : IsGame253Exact() ? kGame253WallClassSlot : IsGame252() ? kGame252WallClassSlot : kGame251WallClassSlot)))) {
                    SetNativeMessage("Expected Managers singleton entry is unavailable");
                    state = CFF_STATE_FAIL;
                    break;
                }

                g_Attached = 1;
                SetNativeMessage("Attached and scanned successfully");
                state = 0xFFFFFFFFu; // Exit state
                return 1;
            }

            case CFF_STATE_FAIL:
            default: {
                if (g_hProcess) {
                    CloseHandle(g_hProcess);
                    g_hProcess = NULL;
                }
                g_Attached = 0;
                g_GameBindingLayout = 0;
                g_GameAttachLayout = 0;
                state = 0xFFFFFFFFu;
                return 0;
            }
        }
    }
    return 0;
}

EXPORT_API int __cdecl Core_Attach(DWORD pid) {
    return Core_AttachWithLayout(pid, 0);
}

EXPORT_API void __cdecl Core_MaintainHooks();
#include <initializer_list>
#include "localization_journal.h"
#include "wallet_capacity_restore_generated.h"
#include "wallet_capacity.h"
EXPORT_API int __cdecl Core_SetCheat(int cheatId, int enable);
#include "wallet_gems.h"
#include "battle_observer_native.h"
#include "game251_native_switches.h"
static bool RestoreBridgeEntry();
EXPORT_API void __cdecl Core_Detach() {
    NativeStateGuard nativeStateGuard;
    if(!g_hProcess || !g_Attached)return;
    DWORD exitCode=0;
    if(!GetExitCodeProcess(g_hProcess,&exitCode)) {
        SetNativeWin32Error("Detach process status",GetLastError());return;
    }
    const bool native253 = IsGame253() && g_GameBindingLayout==kGame251FullLayout;
    if(exitCode==STILL_ACTIVE && (g_GameBindingLayout==kGame251HudLayout || native253)) {
        const bool switchesRestored = RestoreGame251Switches();
        const bool speedsRestored = RestoreAllMonarchSpeeds();
        if(!switchesRestored || !speedsRestored) {
            SetNativeMessage("Detach restore incomplete; connection retained for retry");return;
        }
    }
    // Steam 2.5.3 shares the 2.5.1 object layout, so any classic hooks or
    // field flags enabled on its full layout must be restored here too.
    if(exitCode==STILL_ACTIVE && g_GameBindingLayout!=kGame251HudLayout) {
        bool restored=RestorePluginMount();
        {LocalizationGuard lock;RestoreOwnedLocalization();}
        if(!Core_BattleObserverStop())restored=false;
        if(g_GemDropSite && !ApplyGemDropGate(false))restored=false;
        if(g_CapacityInstalled && !SetCapacityMode(false,true))restored=false;
        if(g_CheatEnabled[25] && !Core_SetCheat(25,0))restored=false;
        if(g_WalletGate && !Core_WriteInt(g_WalletGate+0x20,0))restored=false;
        if(g_CheatEnabled[6] && !Core_SetCheat(6,0))restored=false;
        if(g_CheatEnabled[7] && !Core_SetCheat(7,0))restored=false;
        if(!RestoreCitizenProtection())restored=false;
        RestoreWallProtection();RestoreNpcSpeed();
        if(!RestoreAllMonarchSpeeds())restored=false;
        for(int i=0;i<NUM_SIGNATURE_ITEMS;++i) {
            if(i==32)continue; // Overflow routing has a second, independently owned entry.
            if(!RestoreOwnedHook(&g_Hooks[i]))restored=false;
        }
        // Do not remove the bridge while a failed capacity/feature restore may
        // need it for a retry. In-flight executable pages are never freed.
        if(restored && !RestoreBridgeEntry())restored=false;
        if(!restored) {SetNativeMessage("Detach restore incomplete; connection retained for retry");return;}
    }
    // An exited OS process no longer has live patches to restore. Unknown
    // process status above does not enter this reset path.
    for(auto& entry:g_SteedCache)entry={};
    ResetGame251Switches();
    g_PluginMount={};
    for(auto& credit:g_CapacityReturns)credit={};
    g_GemDropSite=0;g_CapacityRemote=0;g_WalletGrantRemote=0;
    g_DogGate=0;g_PickupGate=0;g_WalletGate=0;g_OverflowCallSite=0;
    g_pBridge=0;g_BridgeHooked=0;g_BridgeInitialized=false;g_BridgeEverPublished=false;
    g_DebugToolsStaticFields=0;g_DebugToolsInst=0;
    memset(g_OrigMainCameraBytes,0,sizeof(g_OrigMainCameraBytes));
    memset(g_BridgeEntryBytes,0,sizeof(g_BridgeEntryBytes));
    g_BridgeEntryLen=16;
    memset(g_CheatEnabled,0,sizeof(g_CheatEnabled));
    for(auto& hook:g_Hooks){hook.is_patched=0;hook.owned_len=0;}
    g_MonarchSpeedMultiplier=g_NpcSpeedMultiplier=g_SpeedMultiplier=1.f;
    CloseHandle(g_hProcess);g_hProcess=NULL;g_Attached=0;g_TargetPid=0;
    g_GameBindingLayout = 0;
    g_GameAttachLayout = 0;
}

EXPORT_API int __cdecl Core_IsAttached() {
    return g_Attached;
}

// Wallet patches are restricted to rulers. NPC deposits and physical purse
// overflow must retain the game's normal accounting.
static void RefreshWalletGate() {
    if (!g_WalletGate) return;
    uintptr_t managers = GetManagersInst();
    uintptr_t kingdom = managers ? Core_ReadPtr(managers + 0x58) : 0;
    for (int i = 0; i < 2; ++i) {
        uintptr_t player = kingdom ? Core_ReadPtr(kingdom + 0x80 + i*8) : 0;
        if (player && !Core_ReadPtr(player+0x10)) player = 0;
        uintptr_t wallet = player ? Core_ReadPtr(player + 0xF0) : 0;
        Core_WriteProcessMem(g_WalletGate + i*8, &wallet, 8);
    }
}
static BOOL ApplyWalletGate(int id, int enable) {
    HookResolved* h = &g_Hooks[id];
    if (!h->target_address) return FALSE;
    if (!enable) {
        if (!h->is_patched) return TRUE;
        if (!WriteOwnedHook(h, h->orig_bytes, h->orig_len)) return FALSE;
        FlushInstructionCache(g_hProcess, (LPCVOID)h->target_address, h->orig_len);
        h->is_patched = 0;
        return TRUE;
    }
    if (h->is_patched) return TRUE;
    if (!g_WalletGate) {
        uintptr_t aligned = h->target_address & ~uintptr_t(0xFFFF);
        for (int i = 1; i <= 24 && !g_WalletGate; ++i) {
            g_WalletGate = (uintptr_t)VirtualAllocEx(g_hProcess, (void*)(aligned + i*0x4000000ULL),
                4096, MEM_RESERVE | MEM_COMMIT, PAGE_EXECUTE_READWRITE);
        }
        if (!g_WalletGate) return FALSE;
    }
    RefreshWalletGate();
    int slot = id == 25 ? 3 : id-4;
    uintptr_t start = g_WalletGate + 0x40 + slot*0x100;
    uint8_t code[128] = {}; int n = 0;
    auto byte = [&](uint8_t v) { code[n++] = v; };
    auto relative = [&](uint8_t op, uintptr_t target) {
        byte(op); int32_t d = (int32_t)(target - (start+n+4)); memcpy(code+n, &d, 4); n += 4;
    };
    byte(0x49); byte(0xBB); memcpy(code+n, &g_WalletGate, 8); n+=8;
    byte(0x49); byte(0x3B); byte(0x0B); byte(0x74); int first = n++; // cmp rcx,[r11]
    byte(0x49); byte(0x3B); byte(0x4B); byte(8); byte(0x74); int second = n++;
    if (id == 25 && g_GameBindingLayout == kGame251FullLayout) {
        // 2.5.1 Wallet.DropCurrency (+0x8C2) calls Wallet.RemoveCurrency(this, currency, 1, 0)
        // with PickUpPolicy at [rsp+0x4E8]. Skip the call only for local player non-overflow drops.
        HookResolved* hRemove = &g_Hooks[5];
        if (!hRemove->target_address || hRemove->orig_len != 5) return FALSE;
        int original = n;
        byte(0xE8); int bypassCallPos = n; n += 4;
        relative(0xE9, h->target_address + h->orig_len);
        int player = n;
        code[first] = (uint8_t)(player - first - 1);
        code[second] = (uint8_t)(player - second - 1);
        byte(0x83); byte(0xFA); byte(0); byte(0x74); int coins = n++;
        byte(0x83); byte(0xFA); byte(1); byte(0x75); int unknown = n++;
        byte(0x41); byte(0x83); byte(0x7B); byte(0x20); byte(1); byte(0x75); int gems = n++;
        code[unknown] = (uint8_t)(int8_t)(original - unknown - 1);
        code[gems] = (uint8_t)(int8_t)(original - gems - 1);
        code[coins] = (uint8_t)(n - coins - 1);
        // cmp dword ptr [rsp+0x4E8], 4; jae original (overflow spill preserves accounting)
        byte(0x83); byte(0xBC); byte(0x24); byte(0xE8); byte(0x04); byte(0x00); byte(0x00); byte(0x04);
        byte(0x73); int spill = n++;
        code[spill] = (uint8_t)(int8_t)(original - spill - 1);
        relative(0xE9, h->target_address + h->orig_len); // skip RemoveCurrency
        int bypassStart = n;
        int32_t bypassDelta = bypassStart - (bypassCallPos + 4);
        memcpy(code + bypassCallPos, &bypassDelta, 4);
        memcpy(code + n, hRemove->orig_bytes, 5); n += 5;
        relative(0xE9, hRemove->target_address + 5);
    } else {
        int original = n;
        if (id == 25) {
            memcpy(code+n, h->orig_bytes, 4); n+=4;
            relative(0xE8, GameAddress(0x8A9C60));
        } else { memcpy(code+n, h->orig_bytes, 5); n+=5; }
        relative(0xE9, h->target_address+h->orig_len);
        int player = n;
        code[first] = (uint8_t)(player-first-1); code[second] = (uint8_t)(player-second-1);
        if (id == 25) {
            byte(0x83);byte(0xFF);byte(0);byte(0x74);int coins=n++;
            byte(0x83);byte(0xFF);byte(1);byte(0x75);int unknown=n++;
            byte(0x41);byte(0x83);byte(0x7B);byte(0x20);byte(1);byte(0x75);int gems=n++;
            code[unknown]=(uint8_t)(original-unknown-1);
            code[gems]=(uint8_t)(original-gems-1);
            code[coins]=(uint8_t)(n-coins-1);
            // PickUpPolicy 4/5 is a physical overflow spill, not the user's coin drop.
            byte(0x83); byte(0xFD); byte(4); byte(0x73); int spill=n++;
            code[spill] = (uint8_t)(original-spill-1);
            byte(0x41); byte(0x89); byte(0xC0); // mov r8d,eax: preserve real balance
            relative(0xE8, GameAddress(0x8A9C60));
            relative(0xE9, h->target_address+h->orig_len);
        } else {
            byte(0x83);byte(0xFA);byte(0);byte(0x74);int coins=n++;
            byte(0x83);byte(0xFA);byte(1);byte(0x75);int unknown=n++;
            byte(0x41);byte(0x83);byte(0x7B);byte(0x20);byte(1);byte(0x75);int gems=n++;
            code[unknown]=(uint8_t)(original-unknown-1);
            code[gems]=(uint8_t)(original-gems-1);
            code[coins]=(uint8_t)(n-coins-1);
            if (id == 6) { byte(0xB0); byte(1); }
            byte(0xC3);
        }
    }
    if (!Core_WriteProcessMem(start, code, n)) return FALSE;
    FlushInstructionCache(g_hProcess, (LPCVOID)start, n);
    uint8_t jump[16]; memset(jump, 0x90, sizeof(jump)); jump[0] = 0xE9;
    int32_t delta = (int32_t)(start-(h->target_address+5)); memcpy(jump+1, &delta, 4);
    if (!WriteOwnedHook(h, jump, h->orig_len)) return FALSE;
    FlushInstructionCache(g_hProcess, (LPCVOID)h->target_address, h->orig_len);
    h->is_patched = 1;
    return TRUE;
}

#include "treasury_overflow_generated.h"
static void OverflowCounterCode(uint8_t* code,uintptr_t start,uintptr_t counter,uintptr_t back,const uint8_t* orig5=nullptr) {
    const uint8_t bytes[]={0x9C,0xF0,0xFF,0x05,0,0,0,0,0x9D,
        0x48,0x89,0x74,0x24,0x20,0xFF,0x25,0,0,0,0,0,0,0,0,0,0,0,0};
    memcpy(code,bytes,sizeof(bytes));
    if(orig5)memcpy(code+9,orig5,5);
    int32_t delta=(int32_t)(counter-start-8);
    memcpy(code+4,&delta,4);memcpy(code+20,&back,8);
}
static std::vector<uint8_t> OverflowRoutingCode(uintptr_t context,uintptr_t originalTarget) {
    std::vector<uint8_t> routing(s_TreasuryOverflowTemplate,s_TreasuryOverflowTemplate+sizeof(s_TreasuryOverflowTemplate));
    for(size_t i=0;i+8<=routing.size();++i) {
        uint64_t word=0;memcpy(&word,&routing[i],8);
        if(word==0x1111222233334444ULL)memcpy(&routing[i],&context,8);
        else if(word==0x5555666677778888ULL)memcpy(&routing[i],&originalTarget,8);
    }
    return routing;
}
static BOOL ApplyOverflowObserver(int enable) {
    HookResolved* h=&g_Hooks[32];
    if (!h->target_address) return FALSE;
    if (!enable) {
        uint8_t entry[5]={},jump[5]={0xE9},counter[28]={},expected[28]={};
        if (!Core_ReadProcessMem(h->target_address,entry,5)) return FALSE;
        bool owned=false;
        if (memcmp(entry,h->orig_bytes,5)) {
            int32_t delta=(int32_t)((g_WalletGate+0x440)-(h->target_address+5));memcpy(jump+1,&delta,4);
            OverflowCounterCode(expected,g_WalletGate+0x440,g_WalletGate+0x4C0,h->target_address+5,h->orig_bytes);
            if (!g_WalletGate || memcmp(entry,jump,5) ||
                !Core_ReadProcessMem(g_WalletGate+0x440,counter,sizeof(counter)) ||
                memcmp(counter,expected,sizeof(counter))) return FALSE;
            owned=true;
        }
        if (g_OverflowCallSite) {
            uint8_t actual[5]={};
            if (!Core_ReadProcessMem(g_OverflowCallSite,actual,5)) return FALSE;
            int32_t disp=(int32_t)((g_WalletGate+0x500)-(g_OverflowCallSite+5));
            bool routed=actual[0]==0xE8 && !memcmp(actual+1,&disp,4);
            if (!routed && memcmp(actual,g_OverflowOriginalCall,5)) return FALSE;
            if(routed) {
                int32_t originalDelta=0;memcpy(&originalDelta,g_OverflowOriginalCall+1,4);
                auto expectedRoute=OverflowRoutingCode(g_WalletGate+0xC00,g_OverflowCallSite+5+originalDelta);
                std::vector<uint8_t> route(expectedRoute.size());
                if(g_OverflowOriginalCall[0]!=0xE8 || !Core_ReadProcessMem(g_WalletGate+0x500,route.data(),route.size()) ||
                   route!=expectedRoute)return FALSE;
            }
            if (g_WalletGate && !Core_WriteInt(g_WalletGate+0xC00,0)) return FALSE;
            if (routed) {
                if (!Core_WriteProcessMem(g_OverflowCallSite,g_OverflowOriginalCall,5)) return FALSE;
                FlushInstructionCache(g_hProcess,(LPCVOID)g_OverflowCallSite,5);
            }
            g_OverflowCallSite=0;
        } else if (g_WalletGate && !Core_WriteInt(g_WalletGate+0xC00,0)) {
            return FALSE;
        }
        if (owned) {
            if (!WriteOwnedHook(h, h->orig_bytes,5)) return FALSE;
            FlushInstructionCache(g_hProcess,(LPCVOID)h->target_address,5);
        }
        h->is_patched=0; return TRUE;
    }
    if (h->is_patched) return TRUE;
    // Verify the exact in-callback call site before changing its destination.
    // This leaves CurrencyFell's icon removal, bag counts and sound untouched.
    uintptr_t callSite = 0;
    uint8_t originalCall5[5] = {};
    uintptr_t originalTarget = 0;
    if (g_GameBindingLayout == kGame251FullLayout) {
        const uint8_t lead251[]={
            0x45,0x33,0xC0,
            0x8B,0x94,0x24,0xB8,0x00,0x00,0x00,
            0x48,0x8B,0x8C,0x24,0xA8,0x00,0x00,0x00,
            0xE8
        };
        uint8_t callBytes[sizeof(lead251)+4]={};
        if (!Core_ReadProcessMem(h->target_address+0x278,callBytes,sizeof(callBytes)) ||
            memcmp(callBytes,lead251,sizeof(lead251))) return FALSE;
        callSite = h->target_address + 0x28A;
        memcpy(originalCall5, callBytes + sizeof(lead251) - 1, 5);
        int32_t originalDelta=0; memcpy(&originalDelta, originalCall5 + 1, 4);
        originalTarget = callSite + 5 + originalDelta;
        const uint8_t playerPrefix251[]={
            0x4C,0x89,0x44,0x24,0x18,0x89,0x54,0x24,0x10,0x48,0x89,0x4C,0x24,0x08
        };
        uint8_t targetBytes[sizeof(playerPrefix251)]={};
        if (originalTarget!=GameAddress(0x7045D0u) ||
            !Core_ReadProcessMem(originalTarget,targetBytes,sizeof(targetBytes)) ||
            memcmp(targetBytes,playerPrefix251,sizeof(playerPrefix251))) return FALSE;
    } else {
        const uint8_t lead[]={0x8B,0x57,0x30,0x45,0x33,0xC0,0x48,0x8B,0xC8,0xE8};
        uint8_t callBytes[14]={};
        if (!Core_ReadProcessMem(h->target_address+0xD7,callBytes,sizeof(callBytes)) ||
            memcmp(callBytes,lead,sizeof(lead))) return FALSE;
        callSite=h->target_address+0xE0;
        memcpy(originalCall5, callBytes+9, 5);
        int32_t originalDelta=0;memcpy(&originalDelta,callBytes+10,4);
        originalTarget=callSite+5+originalDelta;
        const uint8_t playerPrefix[]={0x48,0x89,0x5C,0x24,0x10,0x56,0x48,0x83,0xEC,0x30,0x8B,0xF2};
        uint8_t targetBytes[sizeof(playerPrefix)]={};
        if (originalTarget!=GameAddress(0x7045D0u) ||
            !Core_ReadProcessMem(originalTarget,targetBytes,sizeof(targetBytes)) ||
            memcmp(targetBytes,playerPrefix,sizeof(playerPrefix))) return FALSE;
    }
    if (!g_WalletGate) {
        uintptr_t aligned=h->target_address & ~uintptr_t(0xFFFF);
        for (int i=1;i<=24 && !g_WalletGate;++i)
            g_WalletGate=(uintptr_t)VirtualAllocEx(g_hProcess,(void*)(aligned+i*0x4000000ULL),4096,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
        if (!g_WalletGate) return FALSE;
    }
    uintptr_t start=g_WalletGate+0x440, counter=g_WalletGate+0x4C0;
    uintptr_t context=g_WalletGate+0xC00;
    auto routing=OverflowRoutingCode(context,originalTarget);
    if (!Core_WriteInt(context,0) || !Core_WriteProcessMem(g_WalletGate+0x500,routing.data(),routing.size())) return FALSE;
    FlushInstructionCache(g_hProcess,(LPCVOID)(g_WalletGate+0x500),routing.size());
    // Save flags, count the event, restore flags, execute the displaced
    // instruction, and continue the untouched original game callback.
    uint8_t code[28]={};OverflowCounterCode(code,start,counter,h->target_address+5,h->orig_bytes);
    if (!Core_WriteProcessMem(start,code,sizeof(code))) return FALSE;
    FlushInstructionCache(g_hProcess,(LPCVOID)start,sizeof(code));
    uint8_t jump[5]={0xE9};int32_t delta=(int32_t)(start-h->target_address-5);memcpy(jump+1,&delta,4);
    if (!WriteOwnedHook(h, jump,5)) return FALSE;
    FlushInstructionCache(g_hProcess,(LPCVOID)h->target_address,5);
    int32_t routeDelta=(int32_t)((g_WalletGate+0x500)-(callSite+5));
    uint8_t route[5]={0xE8};memcpy(route+1,&routeDelta,4);
    memcpy(g_OverflowOriginalCall,originalCall5,5);g_OverflowCallSite=callSite;
    if (!Core_WriteProcessMem(callSite,route,5) || !NativeBytesEqual(callSite,route,5)) {
        // The route write can have happened even when the API reports failure.
        // Keep both locations owned until the ordinary disable path confirms.
        if(!ApplyOverflowObserver(0))h->is_patched=1;
        return FALSE;
    }
    FlushInstructionCache(g_hProcess,(LPCVOID)callSite,5);
    h->is_patched=1;return TRUE;
}
EXPORT_API int __cdecl Core_GetPurseOverflowCount() {
    return g_WalletGate ? Core_ReadInt(g_WalletGate+0x4C0) : 0;
}
EXPORT_API uint64_t __cdecl Core_GetTreasuryOverflowTotal() {
    return g_WalletGate ? Core_ReadPtr(g_WalletGate+0xC50) : 0;
}
EXPORT_API int __cdecl Core_SetTreasuryOverflowContext(const uint64_t* values) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!g_Attached || !g_WalletGate) return 0;
    uintptr_t at=g_WalletGate+0xC00;
    if (!values) return Core_WriteInt(at,0);
    if (!g_CheatEnabled[25] || !g_OverflowCallSite || g_CheatEnabled[2] ||
        g_CheatEnabled[3] || g_CheatEnabled[4] || g_CheatEnabled[11] || g_CheatEnabled[26]) {
        Core_WriteInt(at,0);return 0;
    }
    for (int i=0;i<9;++i) if (!IsValidUserPtr(values[i])) {Core_WriteInt(at,0);return 0;}
    uintptr_t managers=GetManagersInst();
    uintptr_t managerStatics=Core_ReadPtr(Core_ReadPtr(managers)+0xB8);
    if (!IsValidUserPtr(managerStatics) || values[8]<managerStatics || values[8]>=managerStatics+0x100 ||
        Core_ReadByte(values[8])) {Core_WriteInt(at,0);return 0;}
    if (managers!=values[6] || Core_ReadPtr(managers+0x58)!=values[7] ||
        Core_ReadPtr(values[7]+0x80)!=values[2] || Core_ReadPtr(values[2]+0x10)!=values[3] ||
        Core_ReadPtr(values[2]+0xF0)!=values[4] || Core_ReadPtr(values[4]+0x10)!=values[5] ||
        Core_ReadPtr(values[0]+0x10)!=values[1]) {Core_WriteInt(at,0);return 0;}
    uintptr_t method=Core_ReadPtr(g_ManagersInstancePtr);
    uintptr_t klass=Core_ReadPtr(method+0x20),rgctx=Core_ReadPtr(klass+0xC0);
    uintptr_t instance=Core_ReadPtr(rgctx+0x10),fields=Core_ReadPtr(instance+0xB8);
    if (!IsValidUserPtr(fields) || Core_ReadPtr(fields)!=managers) {Core_WriteInt(at,0);return 0;}
    uint64_t snapshot[9]={fields,values[0],values[1],values[2],values[3],values[4],values[5],values[6],values[7]};
    uint64_t previous[9]={};
    if (Core_ReadPtr(at+0x58)==values[8] && Core_ReadProcessMem(at+8,previous,sizeof(previous)) && !memcmp(previous,snapshot,sizeof(snapshot)))
        return Core_WriteInt(at,1);
    if (!Core_WriteInt(at,0) || !Core_WriteProcessMem(at+8,snapshot,sizeof(snapshot)) ||
        !Core_WriteProcessMem(at+0x58,values+8,8)) return 0;
    return Core_WriteInt(at,1);
}

static BOOL ApplyDogTakenGuard(int enable) {
    HookResolved* h = &g_Hooks[20];
    if (!h->target_address) return FALSE;
    if (!enable) {
        if (!h->is_patched) return TRUE;
        if (!WriteOwnedHook(h, h->orig_bytes,5)) return FALSE;
        FlushInstructionCache(g_hProcess,(LPCVOID)h->target_address,5);
        h->is_patched=0; return TRUE;
    }
    if (h->is_patched) return TRUE;
    if (!g_DogGate) {
        uintptr_t aligned=h->target_address & ~uintptr_t(0xFFFF);
        for (int i=1;i<=24 && !g_DogGate;++i)
            g_DogGate=(uintptr_t)VirtualAllocEx(g_hProcess,(void*)(aligned+i*0x4000000ULL),4096,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
        if (!g_DogGate) return FALSE;
    }
    // SetTaken(true) is blocked; SetTaken(false) must still release a dog.
    uint8_t code[]={0x84,0xD2,0x74,0x01,0xC3,0x48,0x89,0x5C,0x24,0x08,
        0xFF,0x25,0,0,0,0,0,0,0,0,0,0,0,0};
    memcpy(code+5,h->orig_bytes,5);
    uint64_t back=h->target_address+5;memcpy(code+16,&back,8);
    if (!Core_WriteProcessMem(g_DogGate,code,sizeof(code))) return FALSE;
    FlushInstructionCache(g_hProcess,(LPCVOID)g_DogGate,sizeof(code));
    uint8_t jump[5]={0xE9};int32_t delta=(int32_t)(g_DogGate-h->target_address-5);
    memcpy(jump+1,&delta,4);
    if (!WriteOwnedHook(h, jump,5)) return FALSE;
    FlushInstructionCache(g_hProcess,(LPCVOID)h->target_address,5);
    h->is_patched=1;return TRUE;
}

static BOOL ApplyProtectedPickupGuard(int enable) {
    HookResolved* h=&g_Hooks[33];
    if (!h->target_address) return FALSE;
    if (!enable) {
        if (!h->is_patched) return TRUE;
        if (!WriteOwnedHook(h, h->orig_bytes,5)) return FALSE;
        FlushInstructionCache(g_hProcess,(LPCVOID)h->target_address,5);
        h->is_patched=0; return TRUE;
    }
    if (h->is_patched) return TRUE;
    if (!g_PickupGate) {
        uintptr_t aligned=h->target_address & ~uintptr_t(0xFFFF);
        for (int i=1;i<=24 && !g_PickupGate;++i)
            g_PickupGate=(uintptr_t)VirtualAllocEx(g_hProcess,(void*)(aligned+i*0x4000000ULL),4096,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
        if (!g_PickupGate) return FALSE;
    }
    uintptr_t start=g_PickupGate+0x500;
    uint8_t code[]={0x49,0xBB,0,0,0,0,0,0,0,0,0x41,0xBA,0x40,0,0,0,
        0x49,0x3B,0x0B,0x75,0x0A,0x48,0x8B,0x41,0x10,0x49,0x3B,0x43,0x08,
        0x74,0x1C,0x49,0x83,0xC3,0x10,0x41,0xFF,0xCA,0x75,0xE8,
        0x8B,0x41,0x4C,0x85,0xC0,0xFF,0x25,0,0,0,0,0,0,0,0,0,0,0,0,
        0x31,0xC0,0xC3};
    memcpy(code+2,&g_PickupGate,8);memcpy(code+40,h->orig_bytes,5);uint64_t back=h->target_address+5;memcpy(code+51,&back,8);
    if (!Core_WriteProcessMem(start,code,sizeof(code))) return FALSE;
    FlushInstructionCache(g_hProcess,(LPCVOID)start,sizeof(code));
    uint8_t jump[5]={0xE9};int32_t delta=(int32_t)(start-h->target_address-5);memcpy(jump+1,&delta,4);
    if (!WriteOwnedHook(h, jump,5)) return FALSE;
    FlushInstructionCache(g_hProcess,(LPCVOID)h->target_address,5);
    h->is_patched=1;return TRUE;
}

EXPORT_API int __cdecl Core_SetProtectedPickups(const uint64_t* pairs,int count) {
    NativeStateGuard nativeStateGuard;
    if (!g_Attached || !g_PickupGate || count<0 || count>64 || (count && !pairs)) return 0;
    uint64_t items[128]={};if (count) memcpy(items,pairs,count*16);
    return Core_WriteProcessMem(g_PickupGate,items,sizeof(items));
}

// Read-only entry probe; do not disclose encrypted signatures to diagnostics.
EXPORT_API int __cdecl Core_GetHookValidation(int hookId) {
    if (!g_Attached || hookId < 0 || hookId >= NUM_SIGNATURE_ITEMS) return 0;
    HookResolved* h = &g_Hooks[hookId];
    if (!h->target_address || h->orig_len <= 0 || h->orig_len > 64) return 0;
    if (h->is_patched) return 2; // Includes our generated wallet/companion trampolines.
    uint8_t actual[64] = {};
    if (!Core_ReadProcessMem(h->target_address, actual, h->orig_len)) return 0;
    return memcmp(actual, h->orig_bytes, h->orig_len) == 0 ? 1 : 3;
}

// Author self-check only. Read a fixed set of entry points and report what is
// actually present in the game. Ownership flags alone are not evidence.
EXPORT_API int __cdecl Core_InspectWorkshopHook(int id, uint64_t* address, uint64_t* receipt) {
    NativeStateGuard guard;
    if (!address || !receipt) return 0;
    *address = 0;
    *receipt = 0;
    if (!g_Attached) return 0;
    const uint8_t *original = nullptr, *owned = nullptr;
    size_t length = 0;
    uint8_t capacityJump[16] = {};
    if (id == 100) {
        *address = GameAddress(kGemDropRva);
        original = g_GameBindingLayout == kGame251FullLayout ? s_GemDropOriginal251 : s_GemDropOriginal;
        owned = g_GemDropSite == *address ? g_GemDropPatch : nullptr;
        length = g_GameBindingLayout == kGame251FullLayout ? sizeof(s_GemDropOriginal251) : sizeof(s_GemDropOriginal);
    } else if (id >= 110 && size_t(id - 110) < sizeof(kCapacityTargets) / sizeof(kCapacityTargets[0])) {
        const auto& target = CapacityTargetTable()[id - 110];
        *address = CapacityTargetAddress(target);
        original = target.original;
        length = target.length;
        if (g_CapacityRemote) {
            CapacityJump(target, g_CapacityRemote + 0x100 + (id - 110) * 0x200, capacityJump);
            owned = capacityJump;
        }
    } else if (id >= 0 && id < NUM_SIGNATURE_ITEMS) {
        const auto& hook = g_Hooks[id];
        *address = hook.target_address;
        original = hook.orig_bytes;
        length = hook.orig_len;
        owned = hook.owned_len == hook.orig_len ? hook.owned_bytes : nullptr;
    }
    uint8_t actual[64] = {};
    if (!*address || !length || length > sizeof(actual) || !Core_ReadProcessMem(*address, actual, length)) return 0;
    uint64_t hash = 14695981039346656037ull;
    for (size_t i = 0; i < length; ++i) hash = (hash ^ actual[i]) * 1099511628211ull;
    *receipt = hash;
    if (!memcmp(actual, original, length)) return 1;
    return owned && !memcmp(actual, owned, length) ? 2 : 3;
}

static BOOL ApplyHook(int hookId, int enable) {
    if (!g_Attached || hookId < 0 || hookId >= NUM_SIGNATURE_ITEMS) return FALSE;
    if (hookId == 32) return ApplyOverflowObserver(enable);
    if (hookId == 20) return ApplyDogTakenGuard(enable);
    if (hookId == 33) return ApplyProtectedPickupGuard(enable);
    if (hookId == 4 || hookId == 5 || hookId == 6 || hookId == 25) return ApplyWalletGate(hookId, enable);
    HookResolved* h = &g_Hooks[hookId];
    if (!h->target_address) return FALSE;

    if (enable) {
        if (!h->is_patched) {
            if (WriteOwnedHook(h, h->patch_bytes, h->patch_len)) {
                FlushInstructionCache(g_hProcess,(LPCVOID)h->target_address,h->patch_len);
                h->is_patched = 1;
                return TRUE;
            }
        } else {
            return h->owned_len>0 && NativeBytesEqual(h->target_address,h->owned_bytes,h->owned_len);
        }
    } else {
        if (h->is_patched) {
            if (WriteOwnedHook(h, h->orig_bytes, h->orig_len)) {
                FlushInstructionCache(g_hProcess,(LPCVOID)h->target_address,h->orig_len);
                h->is_patched = 0;
                return TRUE;
            }
        } else {
            return TRUE;
        }
    }
    return FALSE;
}

// Steam 2.5.3 only exposes classic features whose entry signatures, byte
// patches and restoration paths have been checked against this build. The
// remaining ids keep their historical rejection until individually verified.
static bool Game253ClassicCheatAllowed(int cheatId) {
    switch (cheatId) {
        case 0:  // god_mode: LoseCrown + OnReceiveDamage
        case 2:  // free_spend: local-wallet remove/affordability gates
        case 3:  // infinite_money: Wallet.HasCurrency + drop decrement
        case 6:  // invulnerable_walls
        case 7:  // super_build + one-hit trees
        case 8:  // never_night
        case 10: // citizens and deployed units protection
        case 12: // campaign dog protection
        case 13: // hermit protection
        case 18: // companion anti-steal
        case 20: // mount ability cooldown
        case 21: // hourglass daily charge
        case 25: // treasury overflow observer
        case 26: // wallet capacity expansion (13 checked entry gates)
            return true;
        default:
            return false;
    }
}

EXPORT_API int __cdecl Core_SetCheat(int cheatId, int enable) {
    NativeStateGuard nativeStateGuard;
    NativeOperation diagnostic(cheatId,enable);
    MoneyGuard money(cheatId==2 || cheatId==3 || cheatId==4 || cheatId==5 || cheatId==11 || cheatId==25 || cheatId==26);
    if (!g_Attached || g_GameBindingLayout == kGame251HudLayout) return 0;
    if (IsGame253() && !Game253ClassicCheatAllowed(cheatId)) return 0;
    if (cheatId < 0 || cheatId >= 32) return 0;
    if (enable && g_CheatEnabled[26] && (cheatId==2 || cheatId==3 || cheatId==4 ||
        cheatId==5 || cheatId==11 || cheatId==25)) return 0;
    if (enable && g_WalletGate && (cheatId==2 || cheatId==3 || cheatId==4 || cheatId==11 || cheatId==26))
        Core_WriteInt(g_WalletGate+0xC00,0);

    HookResolved priorHooks[NUM_SIGNATURE_ITEMS];memcpy(priorHooks,g_Hooks,sizeof(priorHooks));
    int priorCheats[32];memcpy(priorCheats,g_CheatEnabled,sizeof(priorCheats));
    int ok = 1;
    switch (cheatId) {
        case 26:
            ok = SetCapacityMode(enable != 0);
            break;
        case 0: // god_mode (LoseCrown + OnReceiveDamage)
            ok &= ApplyHook(0, enable);
            ok &= ApplyHook(1, enable);
            break;
        case 1: // infinite_stamina (Steed_IsTired + Steed_BecomeTired)
            {
                int h2 = ApplyHook(2, enable);
                int h3 = g_Hooks[3].target_address ? ApplyHook(3, enable) : 0;
                // Either entry can support the legacy ON path. OFF must restore
                // every installed entry; a partial restore is never "off".
                ok &= enable ? (h2 || h3) : ((!g_Hooks[2].target_address || h2) && (!g_Hooks[3].target_address || h3));
            }
            break;
        case 2: // free_spend (Wallet_RemoveCurrencyAfterMoving + Wallet_RemoveCurrency)
            ok &= ApplyHook(4, enable);
            ok &= ApplyHook(5, enable);
            ok &= ApplyHook(6, enable || g_CheatEnabled[3]); // Shared F3 / legacy F4 affordability.
            // Link to hook 25 (Wallet.DropCurrency does not decrease coin count)
            if (enable || g_CheatEnabled[3] || g_CheatEnabled[4] || g_CheatEnabled[11]) {
                ok &= ApplyHook(25, 1);
            } else {
                ok &= ApplyHook(25, 0);
            }
            if (g_WalletGate) {
                ok &= ApplyGemDropGate(enable!=0);
                if (ok) ok &= Core_WriteInt(g_WalletGate+0x20,enable?1:0);
            } else if (enable) ok=0;
            if (!ok && enable) {
                if (g_WalletGate) Core_WriteInt(g_WalletGate+0x20,0);
                ApplyGemDropGate(false);ApplyHook(4,0);ApplyHook(5,0);
                ApplyHook(6,g_CheatEnabled[3]);
                ApplyHook(25,g_CheatEnabled[3]||g_CheatEnabled[4]||g_CheatEnabled[11]);
            }
            break;
        case 3: // infinite_money (Wallet_HasCurrency)
            ok &= ApplyHook(6, enable || g_CheatEnabled[2]);
            // Link to hook 25 (Wallet.DropCurrency does not decrease coin count)
            if (enable || g_CheatEnabled[2] || g_CheatEnabled[4] || g_CheatEnabled[11]) {
                ok &= ApplyHook(25, 1);
            } else {
                ok &= ApplyHook(25, 0);
            }
            break;
        case 4: // Legacy refill toggles retired. Resource buttons use native AddCurrency once.
        case 5:
            if (enable) return 0;
            ok &= ApplyHook(cheatId == 4 ? 7 : 8, 0);
            break;
        case 6: { // invulnerable_walls (Wall_get_InvunerableWalls)
            int wasPatched=g_Hooks[9].is_patched;
            ok=ApplyHook(9, enable);
            if(!ok)break;
            if (g_WallClassPtr) {
                uintptr_t wallClass = Core_ReadPtr(g_WallClassPtr);
                uintptr_t wallStatic = wallClass ? Core_ReadPtr(wallClass + 0xB8) : 0;
                if (wallStatic) {
                    if(!Core_WriteByte(wallStatic, enable ? 1 : 0)) {
                        ApplyHook(9,wasPatched);
                        ok=0;
                    }
                }
            }
            if (ok && !enable) RestoreWallProtection();
            break;
        }
        case 7: // super_build (Construction_IncrementBuild + WorkableTree_OnJobFinish)
            ok &= ApplyHook(10, enable);
            ok &= ApplyHook(11, enable);
            break;
        case 8: // never_night (Director_get_IsNight)
            if (g_pBridge) {
                ok &= Core_WriteInt(g_pBridge + 0x10, enable ? 1 : 0);
            }
            ok &= ApplyHook(12, enable);
            break;
        case 9: // Unlock the game menu through the existing main-thread bridge.
            if (g_Hooks[27].target_address) {
                ok &= ApplyHook(27, enable);
            }
            if (g_Hooks[28].target_address) {
                ok &= ApplyHook(28, enable);
            }
            if (g_Hooks[29].target_address) {
                ok &= ApplyHook(29, enable);
            }
            if (g_Hooks[31].target_address) {
                ok &= ApplyHook(31, enable);
            }
            if (enable) {
                EnsureMainThreadBridge();
                if (g_pBridge) {
                    Core_WriteInt(g_pBridge + 0x04, 2); // ensure GameObject is activated in collapsed state 1
                }
            }
            break;
        case 10: // citizens_invulnerable (Character_Demote, Knight_HandleOnReceiveDamage, Archer_DelayDemote, Troll_ApplyCollisionDamage, Character_HandleOnReceiveDamage)
            // Damage protection belongs to individual permanent citizens. Global
            // callback returns also swallow summoned units' native expiration.
            ok &= ApplyHook(21, 0);
            ok &= ApplyHook(22, 0);
            ok &= ApplyHook(23, 0);
            ok &= ApplyHook(26, 0);
            // Blocking character callbacks alone does not prevent Damageable HP
            // loss, ninja damage or captures. Protect each friendly component.
            if (!enable) ok &= RestoreCitizenProtection();
            break;
        case 11: // anti_steal_coins (Droppable_CanBePickedUpByEnemy, Troll_DroppableSearchCondition - safe no-ops)
            if (enable) return 0; // Retired wallet lock; keep only its safe disable path.
            ok &= ApplyHook(17, enable);
            ok &= ApplyHook(18, enable);
            ok &= ApplyHook(25, enable || g_CheatEnabled[2] || g_CheatEnabled[3] || g_CheatEnabled[4]);
            break;
        case 12: // Dogs also enter Troll.PickupLoot via their Droppable component.
        case 18: // companion_anti_steal (Troll_PickupDog, Dog_SetTaken)
            {
                ok &= ApplyHook(19, enable);
                ok &= ApplyHook(20, enable);
                ok &= ApplyHook(33, enable || g_CheatEnabled[13]);
                if (ok) {
                    g_CheatEnabled[12] = enable;
                    g_CheatEnabled[18] = enable;
                } else if (enable) {
                    ApplyHook(19,0); ApplyHook(20,0);
                    ApplyHook(33,g_CheatEnabled[13]);
                }
            }
            break;
        case 25: { // Serialize hook changes with every in-flight treasury command.
            BridgeGuard guard;
            ok &= ApplyHook(32, enable);
            if(ok && enable)for(auto& credit:g_CapacityReturns)credit={};
            break;
        }
        case 13: // Hermit abduction protection, scoped to actual Hermit droppables.
            ok &= ApplyHook(33,enable || g_CheatEnabled[12] || g_CheatEnabled[18]);
            break;
        case 20: // Skip only the cooldown deadline, retaining stamina/active checks.
            ok &= ApplyHook(35,enable);
            break;
        case 21: // Freeze only the hourglass's daily charge decrement.
            ok &= ApplyHook(34,enable);
            break;
        default:
            ok = 0; // Never report success for an unimplemented feature.
            break;
    }

    if (!ok && enable) {
        bool clean=true;
        for(int i=NUM_SIGNATURE_ITEMS-1;i>=0;--i) {
            if(g_Hooks[i].is_patched!=priorHooks[i].is_patched) {
                if(!ApplyHook(i,priorHooks[i].is_patched))clean=false;
            }
        }
        memcpy(g_CheatEnabled,priorCheats,sizeof(priorCheats));
        if(!clean) {
            g_CheatEnabled[cheatId]=1;
            SetNativeMessage("Feature %d rollback incomplete; retry disable",cheatId);
        }
    }
    if (ok) {
        g_CheatEnabled[cheatId] = enable;
    }
    diagnostic.finish(ok!=0);
    return ok;
}

EXPORT_API int __cdecl Core_GetCheat(int cheatId) {
    if(cheatId==26 && g_CapacityRemote) {
        uint8_t active=0;
        if(Core_ReadProcessMem(g_CapacityRemote+48,&active,1) && active<=1)return active;
    }
    if (cheatId == 1) return g_Hooks[2].is_patched || g_Hooks[3].is_patched;
    if (cheatId >= 0 && cheatId < 32) {
        return g_CheatEnabled[cheatId];
    }
    return 0;
}

// Wall protection uses Wall's native repair coroutine. Damageable invulnerability
// bypasses delayed attack setup/completion and can strand attacking enemies.
static void RestoreWallProtection() {}
static void MaintainWallProtection(uintptr_t kingdom) {}

struct CitizenProtection {
    uintptr_t character, native, damageable, damageNative;
    uint8_t invulnerable, skipDemote, grabbable;
};
static CitizenProtection g_CitizenProtection[1024];
static int g_CitizenProtectionCount = 0;
static SRWLOCK g_CitizenLock = SRWLOCK_INIT;

// True includes unreadable component lists: do not write protection into an
// object until its permanent-citizen identity can be established. No game calls.
static bool TemporaryCitizen(uintptr_t native) {
    uintptr_t go=Core_ReadPtr(native+0x20),array=Core_ReadPtr(go+0x20);
    int count=Core_ReadInt(go+0x30);
    if(!go || !array || count<=0 || count>96)return true;
    struct ComponentEntry {uintptr_t unused,component;} entries[96];
    if(!Core_ReadProcessMem(array,entries,count*sizeof(ComponentEntry)))return true;
    for(int i=0;i<count;++i) {
        uintptr_t handle=Core_ReadPtr(entries[i].component+0x18),object=Core_ReadPtr(handle);
        if(!object)continue;
        uintptr_t klass=Core_ReadPtr(object);
        for(int depth=0;klass && depth<12;++depth,klass=Core_ReadPtr(klass+0x58)) {
            uintptr_t name=Core_ReadPtr(klass+0x10);
            if(CapacityNameEquals(name,"HelsGhost") || CapacityNameEquals(name,"WarriorGhost"))return true;
        }
    }
    return false;
}

static bool RestoreCitizenProtection() {
    AcquireSRWLockExclusive(&g_CitizenLock);int retained=0;
    for(int i=0;i<g_CitizenProtectionCount;++i) {
        CitizenProtection record=g_CitizenProtection[i];
        uintptr_t native=0;
        if(!Core_ReadProcessMem(record.character+0x10,&native,sizeof(native))) {
            g_CitizenProtection[retained++]=record;continue;
        }
        if(native!=record.native)continue;
        bool ok=true;
        auto restore=[&](uintptr_t at,uint8_t original,uint8_t ours) {
            uint8_t actual=255;
            if(!Core_ReadProcessMem(at,&actual,1))return false;
            if(actual==original || actual!=ours)return true;
            return Core_WriteByte(at,original) && Core_ReadProcessMem(at,&actual,1) && actual==original;
        };
        if(!restore(record.character+0x45,record.skipDemote,1))ok=false;
        if(!restore(record.character+0x6C,record.grabbable,0))ok=false;
        uintptr_t damageNative=0;
        if(!Core_ReadProcessMem(record.damageable+0x10,&damageNative,sizeof(damageNative)))ok=false;
        else if(damageNative==record.damageNative && !restore(record.damageable+0x100,record.invulnerable,1))ok=false;
        if(!ok)g_CitizenProtection[retained++]=record;
    }
    g_CitizenProtectionCount=retained;ReleaseSRWLockExclusive(&g_CitizenLock);
    return retained==0;
}

static void MaintainCitizenProtection(uintptr_t kingdom) {
    AcquireSRWLockExclusive(&g_CitizenLock);
    if (!g_CheatEnabled[10]) { ReleaseSRWLockExclusive(&g_CitizenLock); return; }
    // Compact stale scene objects before protecting newly recruited characters.
    for (int i = 0; i < g_CitizenProtectionCount;) {
        if (Core_ReadPtr(g_CitizenProtection[i].character + 0x10) != g_CitizenProtection[i].native)
            g_CitizenProtection[i] = g_CitizenProtection[--g_CitizenProtectionCount];
        else ++i;
    }
    uintptr_t characters = Core_ReadPtr(kingdom + 0x1F8);
    uintptr_t slots = Core_ReadPtr(characters + 0x18);
    int last = Core_ReadInt(characters + 0x24);
    if (slots && last > 0 && last <= 4096) {
        struct Slot { int hash, next; uintptr_t value; } entries[4096];
        if (Core_ReadProcessMem(slots + 0x20, entries, last * sizeof(Slot))) {
            for (int i = 0; i < last; ++i) {
                uintptr_t character = entries[i].value;
                if (entries[i].hash < 0 || !IsValidUserPtr(character)) continue;
                uintptr_t native = Core_ReadPtr(character + 0x10);
                uintptr_t damageable = Core_ReadPtr(character + 0xC8);
                if (!IsValidUserPtr(native) || !IsValidUserPtr(damageable)) continue;
                // Character components belonging to enemy units are not protected.
                uintptr_t enemySet = Core_ReadPtr(kingdom + 0x238);
                uintptr_t enemySlots = Core_ReadPtr(enemySet + 0x18);
                int enemyLast = Core_ReadInt(enemySet + 0x24);
                bool enemy = false;
                for (int e = 0; enemySlots && e < enemyLast && e < 1024; ++e) {
                    uintptr_t unit = Core_ReadPtr(enemySlots + 0x28 + e * 16);
                    uintptr_t unitNative = Core_ReadPtr(unit + 0x10);
                    if (unitNative && Core_ReadPtr(unitNative + 0x20) == Core_ReadPtr(native + 0x20)) { enemy = true; break; }
                }
                if (enemy) continue;
                int index = 0;
                while (index < g_CitizenProtectionCount && g_CitizenProtection[index].character != character) ++index;
                if (index == g_CitizenProtectionCount) {
                    if (index >= 1024) continue;
                    if (TemporaryCitizen(native)) continue;
                    CitizenProtection& record = g_CitizenProtection[g_CitizenProtectionCount++];
                    record = {character, native, damageable, Core_ReadPtr(damageable + 0x10),
                        Core_ReadByte(damageable + 0x100), Core_ReadByte(character + 0x45), Core_ReadByte(character + 0x6C)};
                }
                if (!Core_ReadByte(damageable + 0x100)) Core_WriteByte(damageable + 0x100, 1);
                if (!Core_ReadByte(character + 0x45)) Core_WriteByte(character + 0x45, 1);
                if (Core_ReadByte(character + 0x6C)) Core_WriteByte(character + 0x6C, 0);
            }
        }
    }
    ReleaseSRWLockExclusive(&g_CitizenLock);
}

EXPORT_API void __cdecl Core_MaintainHooks();

#include "npc_speed.h"

EXPORT_API int __cdecl Core_GetNpcSpeedCount() {
    AcquireSRWLockShared(&g_NpcSpeedLock);
    int count=g_Attached ? (int)g_NpcPublished.count : 0;
    ReleaseSRWLockShared(&g_NpcSpeedLock);
    return count;
}

static bool OwnsPluginMount(uintptr_t kingdom, uintptr_t player, uintptr_t mount, uintptr_t native, uintptr_t coop) {
    if(!IsValidUserPtr(kingdom) || !IsValidUserPtr(mount) || !IsValidUserPtr(native) || !coop)return false;
    const uintptr_t first=Core_ReadPtr(kingdom+0x80);
    uint8_t cooperative=1,local=0;
    return Core_ReadProcessMem(coop,&cooperative,1) && cooperative==0 && IsValidUserPtr(first) &&
        (!player || first==player) && IsValidUserPtr(Core_ReadPtr(first+0x10)) &&
        Core_ReadProcessMem(first+0x220,&local,1) && local==1 && Core_ReadPtr(first+0x1B8)==mount &&
        Core_ReadPtr(mount+0x10)==native;
}

static bool RestorePluginMount() {
    if(!g_PluginMount.mount)return true;
    const uintptr_t mount=g_PluginMount.mount;
    uintptr_t native=0;
    if(!Core_ReadProcessMem(mount+0x10,&native,sizeof(native))) {
        MEMORY_BASIC_INFORMATION page={};
        if(!VirtualQueryEx(g_hProcess,reinterpret_cast<LPCVOID>(mount),&page,sizeof(page)) ||
           page.State==MEM_COMMIT)return false;
    }
    if(native==g_PluginMount.native) {
        float values[2]={};
        if(!Core_ReadProcessMem(mount+0x170,values,sizeof(values)))return false;
        for(size_t i=0;i<2;++i) {
            if(values[i]==g_PluginMount.original[i] || values[i]!=g_PluginMount.applied[i])continue;
            if(Core_ReadPtr(mount+0x10)!=native)return false;
            const uintptr_t field=mount+0x170+i*sizeof(float);
            const float original=g_PluginMount.original[i];
            float checked=0.f;
            if(!Core_WriteFloat(field,original) || !Core_ReadProcessMem(field,&checked,sizeof(checked)) || checked!=original)
                return false;
        }
    }
    g_PluginMount={};
    return true;
}

EXPORT_API int __cdecl Core_ClearPluginMountSpeed() {
    NativeStateGuard nativeStateGuard;
    return RestorePluginMount();
}

EXPORT_API int __cdecl Core_SetPluginMountSpeed(uintptr_t kingdom, uintptr_t player,
                                               uintptr_t mount, uintptr_t native, float factor) {
    NativeStateGuard nativeStateGuard;
    if(!g_Attached || !isfinite(factor) || factor<.5f || factor>3.f || g_MonarchSpeedMultiplier!=1.f)
        return 0;
    const uintptr_t managers=GetManagersInst();
    const uintptr_t coop=CapacityCoopFlag(managers);
    if(!managers || Core_ReadPtr(managers+0x58)!=kingdom || !OwnsPluginMount(kingdom,player,mount,native,coop))
        return 0;
    if(g_PluginMount.mount && (g_PluginMount.mount!=mount || g_PluginMount.native!=native) && !RestorePluginMount())
        return 0;

    float before[2]={};
    if(!Core_ReadProcessMem(mount+0x170,before,sizeof(before)))return 0;
    if(g_PluginMount.mount && memcmp(before,g_PluginMount.applied,sizeof(before))!=0) {
        RestorePluginMount();
        return 0;
    }
    if(!g_PluginMount.mount) {
        if(!(before[0]>=.5f && before[0]<=12.f && before[1]>=1.f && before[1]<=20.f))return 0;
        g_PluginMount.mount=mount;
        g_PluginMount.native=native;
        g_PluginMount.managers=managers;
        g_PluginMount.coop=coop;
        memcpy(g_PluginMount.original,before,sizeof(before));
    }
    const float target[]={g_PluginMount.original[0]*factor,g_PluginMount.original[1]*factor};
    if(!OwnsPluginMount(kingdom,player,mount,native,coop)) {
        RestorePluginMount();
        return 0;
    }
    memcpy(g_PluginMount.applied,target,sizeof(target));
    float checked[2]={};
    if((memcmp(before,target,sizeof(target))!=0 && !Core_WriteProcessMem(mount+0x170,target,sizeof(target))) ||
       !Core_ReadProcessMem(mount+0x170,checked,sizeof(checked)) || memcmp(checked,target,sizeof(target))!=0 ||
       !OwnsPluginMount(kingdom,player,mount,native,coop)) {
        // A partial write can leave either the previous value or the target behind.
        if(Core_ReadProcessMem(mount+0x170,checked,sizeof(checked)))
            for(size_t i=0;i<2;++i)
                if(checked[i]==before[i])g_PluginMount.applied[i]=before[i];
        RestorePluginMount();
        return 0;
    }
    return 1;
}

static void ReadMonarchCoop(uintptr_t managers,MonarchSpeedReport& result) {
    if(!IsValidUserPtr(managers))return;
    uintptr_t flag=CapacityCoopFlag(managers);
    uint8_t value=255;
    if(flag && Core_ReadProcessMem(flag,&value,1) && value<=1)result.coop=value;
}

EXPORT_API int __cdecl Core_SetMonarchSpeedWithEvidence(float multiplier,MonarchSpeedReport* receipt) {
    NativeStateGuard nativeStateGuard;
    if(!receipt)return 0;
    *receipt={};
    receipt->active_multiplier=g_MonarchSpeedMultiplier;
    if(!g_Attached || !isfinite(multiplier) || multiplier<=0.f || multiplier>20.f || !RestorePluginMount())return 0;
    const uintptr_t managers=GetManagersInst();
    const uintptr_t kingdom=IsValidUserPtr(managers)?Core_ReadPtr(managers+0x58):0;
    ReadMonarchCoop(managers,*receipt);
    const bool singlePlayer = g_GameBindingLayout == kGame251HudLayout ||
        (IsGame253() && g_GameBindingLayout == kGame251FullLayout);
    if (singlePlayer && multiplier < .5f) return 0;
    if(multiplier==1.f) {
        const bool restored=RestoreAllMonarchSpeeds();
        if(restored)g_MonarchSpeedMultiplier=receipt->active_multiplier=1.f;
        receipt->rollback=restored;
        ObserveMonarchSpeeds(kingdom,*receipt,singlePlayer);
        if(restored)for(auto& row:receipt->players)if(row.status==SpeedObserved)row.status=SpeedConfirmed;
        return restored;
    }
    if(!IsValidUserPtr(kingdom))return 0;
    Game251ControlScene scene = {};
    if(singlePlayer && (!Game251MoveControlsReady(scene) || scene.kingdom != kingdom))return 0;
    if(UpdateMonarchSpeeds(kingdom,multiplier,*receipt,singlePlayer)) {
        g_MonarchSpeedMultiplier=receipt->active_multiplier=multiplier;
        return 1;
    }
    MonarchSpeedReport previous;
    bool restored=g_MonarchSpeedMultiplier==1.f ? RestoreAllMonarchSpeeds() :
        UpdateMonarchSpeeds(kingdom,g_MonarchSpeedMultiplier,previous,singlePlayer);
    receipt->rollback=restored;
    SetNativeMessage(restored?"Monarch speed not confirmed; prior settings restored":"Monarch speed restore incomplete");
    return 0;
}

EXPORT_API int __cdecl Core_SetMonarchSpeed(float multiplier) {
    MonarchSpeedReport receipt;
    return Core_SetMonarchSpeedWithEvidence(multiplier,&receipt);
}

EXPORT_API int __cdecl Core_ReadMonarchSpeedEvidence(MonarchSpeedReport* receipt) {
    NativeStateGuard nativeStateGuard;
    if(!g_Attached || !receipt)return 0;
    *receipt={};
    receipt->active_multiplier=g_MonarchSpeedMultiplier;
    uintptr_t managers=GetManagersInst();
    uintptr_t kingdom=IsValidUserPtr(managers)?Core_ReadPtr(managers+0x58):0;
    if(!IsValidUserPtr(kingdom))return 0;
    ReadMonarchCoop(managers,*receipt);
    ObserveMonarchSpeeds(kingdom,*receipt,g_GameBindingLayout==kGame251HudLayout ||
        (IsGame253() && g_GameBindingLayout==kGame251FullLayout));
    return 1;
}

EXPORT_API int __cdecl Core_SetNpcSpeed(float multiplier) {
    NativeStateGuard nativeStateGuard;
    if (!g_Attached || !isfinite(multiplier) || multiplier < .5f || multiplier > 20.f) return 0;
    if (multiplier == 1.f) { g_NpcSpeedMultiplier = 1.f; RestoreNpcSpeed(); return !g_Hooks[14].is_patched; }
    g_NpcSpeedMultiplier = multiplier;
    MaintainNpcSpeed(Core_ReadPtr(GetManagersInst() + 0x58));
    return g_Hooks[14].is_patched;
}

EXPORT_API int __cdecl Core_SetSpeed(float multiplier) {
    NativeStateGuard nativeStateGuard;
    g_SpeedMultiplier = multiplier;
    Core_SetMonarchSpeed(multiplier);
    return Core_SetNpcSpeed(multiplier);
}

EXPORT_API void __cdecl Core_MaintainHooks() {
    NativeStateGuard nativeStateGuard;
    if (!g_Attached) return;
    if (g_GameBindingLayout == kGame251HudLayout || (IsGame253() && g_GameBindingLayout == kGame251FullLayout)) {
        MaintainGame251Switches();
        MaintainGame251MountCooldown();
        MaintainGame251ArcherSpacing();
        MaintainGame251CampRate();
        if (g_MonarchSpeedMultiplier != 1.f) {
            Game251ControlScene scene = {};
            MonarchSpeedReport receipt;
            if (Game251MoveControlsReady(scene)) {
                UpdateMonarchSpeeds(scene.kingdom,g_MonarchSpeedMultiplier,receipt,true);
            } else if (!RestoreAllMonarchSpeeds()) {
                SetNativeMessage("Monarch speed restore incomplete");
            }
        }
        if (g_GameBindingLayout == kGame251HudLayout) return;
        // Steam 2.5.3 continues below for classic wallet/citizen state while
        // keeping the already-checked native switch and control maintenance.
    }
    if (g_CheatEnabled[26]) MaintainCapacity();

    // Follow IL2CPP type metadata to get Kingdom and Steeds
    uintptr_t managersInst = GetManagersInst();
    uintptr_t kingdom = IsValidUserPtr(managersInst) ? Core_ReadPtr(managersInst + 0x58) : 0;
    if (g_PluginMount.mount && (g_PluginMount.managers!=managersInst ||
        !OwnsPluginMount(kingdom,0,g_PluginMount.mount,g_PluginMount.native,g_PluginMount.coop)))
        RestorePluginMount();
    if (!IsValidUserPtr(kingdom)) return;
    MaintainNpcSpeed(kingdom);
    if(g_MonarchSpeedMultiplier!=1.f && !IsGame253()) {
        MonarchSpeedReport receipt;
        UpdateMonarchSpeeds(kingdom,g_MonarchSpeedMultiplier,receipt);
    }

    // Strict Gameplay Guard: Player 1 MUST exist and be a valid object
    // If game is in Main Menu, loading screen, or switching DLCs, p1 is null!
    uintptr_t p1 = Core_ReadPtr(kingdom + 0x80);
    if (!IsValidUserPtr(p1) || !Core_ReadPtr(p1+0x10)) return;

    RefreshWalletGate();
    if (g_CheatEnabled[10]) MaintainCitizenProtection(kingdom);

    MaintainWallProtection(kingdom);

    // Maintain actual amounts only, with finite physical purse capacity.
    if (g_CheatEnabled[2] || g_CheatEnabled[3]) {
        for (int playerIndex = 0; playerIndex < 2; ++playerIndex) {
            uintptr_t player = Core_ReadPtr(kingdom + 0x80 + playerIndex * 8);
            uintptr_t wallet = player ? Core_ReadPtr(player + 0xF0) : 0;
            if (!wallet || !Core_ReadPtr(wallet+0x10)) continue;
            uintptr_t amounts = Core_ReadPtr(wallet + 0x60);
            uintptr_t map = amounts ? Core_ReadPtr(amounts + 0x30) : 0;
            uintptr_t entries = map ? Core_ReadPtr(map + 0x18) : 0;
            int count = map ? Core_ReadInt(map + 0x20) : 0;
            if (!entries || count < 0 || count > 128) continue;
            for (int index = 0; index < count; ++index) {
                uintptr_t entry = entries + 0x20 + index * 16;
                if (Core_ReadInt(entry) < 0) continue;
                int currency = Core_ReadInt(entry+8), value = Core_ReadInt(entry+12);
                if (currency == 0 && value == 0) Core_WriteInt(entry+12, 5);
            }
        }
    }

}

#include "native_file_patch.h"
// One-Click Game File Modding using AOB pattern matching (0 hardcoded offsets)
EXPORT_API int __cdecl Core_PatchFile(const wchar_t* filePath, float speedMultiplier) {
    if(!filePath || !filePath[0]){SetNativeMessage("Patch file path is empty");return -1;}
    FILE* fp = _wfopen(filePath, L"rb");
    if (!fp){SetNativeMessage("Patch file could not be opened");return -1;}
    if(fseek(fp,0,SEEK_END)){fclose(fp);SetNativeMessage("Patch file seek failed");return -2;}
    long fsize = ftell(fp);
    if(fsize<64 || fsize>512L*1024*1024 || fseek(fp,0,SEEK_SET)) {
        fclose(fp);SetNativeMessage("Patch file size is invalid or exceeds budget");return -2;
    }

    uint8_t* fbuf = (uint8_t*)malloc(fsize);
    if (!fbuf) { fclose(fp); return -2; }
    if (fread(fbuf, 1, fsize, fp) != (size_t)fsize) {
        free(fbuf); fclose(fp); return -3;
    }
    fclose(fp);

    // Find environmental seed directly from file buffer
    const uint8_t seed_pattern[32] = {
        0x40, 0x53, 0x48, 0x83, 0xec, 0x20, 0x48, 0x8b, 0xd9, 0x48, 0x8d, 0x15, 0x4f, 0x82, 0xc8, 0x02,
        0x33, 0xc9, 0xe8, 0xb5, 0x37, 0x05, 0x00, 0x48, 0x8b, 0xcb, 0xe8, 0x01, 0xda, 0xfa, 0xff, 0x0f
    };

    uint8_t envSeed[32];
    int foundSeed = 0;
    for (long i = 0; i <= fsize - 32; i++) {
        if (memcmp(fbuf + i, seed_pattern, 32) == 0) {
            memcpy(envSeed, fbuf + i, 32);
            foundSeed = 1;
            break;
        }
    }

    if (!foundSeed) {
        free(fbuf);
        return -4;
    }

    // Derive environmental key
    uint8_t envKeyHash[32];
    SHA256_CTX ctx;
    sha256_init(&ctx);
    sha256_update(&ctx, envSeed, 32);
    sha256_final(&ctx, envKeyHash);

    uint32_t kWords[8];
    for (int i = 0; i < 8; i++) {
        kWords[i] = *(uint32_t*)(envKeyHash + i * 4);
    }

    // Recommended items for permanent modding:
    // 0: LoseCrown, 1: OnReceiveDamage
    // 2: Steed_IsTired, 3: Steed_BecomeTired
    // 4: Wallet_RemoveCurrencyAfterMoving, 5: Wallet_RemoveCurrency
    // 6: Wallet_HasCurrency, 8: Wallet_get_Gems
    // 9: Wall_get_InvunerableWalls
    // 10: Construction_IncrementBuild, 11: WorkableTree_OnJobFinish
    const int recommended_ids[] = { 0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11 };
    int num_rec = sizeof(recommended_ids) / sizeof(recommended_ids[0]);
    int applied_count = 0;

    for (int r = 0; r < num_rec; r++) {
        int idx = recommended_ids[r];
        const EncryptedSignatureItem* enc = &g_EncryptedSignatures[idx];
        uint32_t k_item = kWords[idx % 8];

        if(enc->pat_len<1 || enc->pat_len>64 || enc->patch_len<1 || enc->patch_len>64 ||
           enc->pat_word_count<1 || enc->pat_word_count>16 || enc->patch_word_count<1 || enc->patch_word_count>16 ||
           enc->pat_len>enc->pat_word_count*4 || enc->patch_len>enc->patch_word_count*4) {
            free(fbuf);SetNativeMessage("Patch signature lengths are invalid");return -6;
        }
        uint8_t decPattern[64];
        uint8_t decPatch[64];
        mba_decrypt_buffer(enc->enc_pat, enc->pat_word_count, k_item, decPattern, enc->pat_len);
        mba_decrypt_buffer(enc->enc_patch, enc->patch_word_count, k_item ^ 0xA5B3C1D0u, decPatch, enc->patch_len);

        long match=-1;
        for (long i=0;i<=fsize-enc->pat_len;++i) {
            if(memcmp(fbuf+i,decPattern,enc->pat_len))continue;
            if(match>=0){free(fbuf);SetNativeMessage("Disk patch signature is ambiguous, id=%d",idx);return -7;}
            match=i;
        }
        if(match>=0) {
            int64_t offset=(int64_t)match+enc->match_offset;
            if(offset<0 || !FitsImage((uint64_t)offset,enc->patch_len,(uint64_t)fsize)) {
                free(fbuf);SetNativeMessage("Disk patch offset is outside the file, id=%d",idx);return -6;
            }
            memcpy(fbuf+(size_t)offset,decPatch,enc->patch_len);++applied_count;
        }
    }

    // NPC speed is scene-filtered in memory; a global disk speed patch is retired.

    // A failed signature check or staged write leaves the selected input intact.
    if(!applied_count){free(fbuf);SetNativeMessage("No supported disk patch signatures matched");return 0;}
    bool saved=WritePatchedFileAtomically(filePath,fbuf,(size_t)fsize);
    free(fbuf);
    if(!saved){SetNativeWin32Error("Atomic disk patch commit",GetLastError());return -5;}
    SetNativeMessage("Disk patch committed; matched=%d",applied_count);

    return applied_count;
}

// ==============================================================================
// Unity Main Thread Bridge Implementation
// ==============================================================================
#include "native_bridge_generated.h"

static bool RestoreBridgeEntry() {
    BridgeGuard guard;
    if(g_BridgeEverPublished) {
        uintptr_t at=GameAddress(0x0065F860u);uint8_t actual[24]={};
        const size_t entryLen = g_BridgeEntryLen;
        if(!entryLen || entryLen>sizeof(actual) || !Core_ReadProcessMem(at,actual,entryLen))return false;
        if(memcmp(actual,g_OrigMainCameraBytes,entryLen)) {
            if(memcmp(actual,g_BridgeEntryBytes,entryLen))return false;
            if(!Core_WriteProcessMem(at,g_OrigMainCameraBytes,entryLen) ||
               !NativeBytesEqual(at,g_OrigMainCameraBytes,entryLen) ||
               !FlushInstructionCache(g_hProcess,(LPCVOID)at,entryLen))return false;
        }
        g_BridgeHooked=0;
        // A game thread can still be returning through the bridge after the
        // entry was restored. Retain this page until that OS process exits.
    } else if(g_pBridge && !VirtualFreeEx(g_hProcess,(LPVOID)g_pBridge,0,MEM_RELEASE))return false;
    return true;
}

static int EnsureMainThreadBridge() {
    if(!g_Attached || !g_hProcess || !g_GameAssemblyBase || g_GameBindingLayout==kGame251HudLayout)return 0;
    const bool is251 = g_GameBindingLayout == kGame251FullLayout;
    static const uint8_t kExpectedClassic[16]={0x40,0x55,0x53,0x57,0x48,0x8D,0x6C,0x24,0xB9,0x48,0x81,0xEC,0xF0,0,0,0};
    static const uint8_t kExpected251[19]={0x48,0x89,0x54,0x24,0x10,0x48,0x89,0x4C,0x24,0x08,0x56,0x57,0x48,0x81,0xEC,0x48,0x09,0x00,0x00};
    const uint8_t* expected = is251 ? kExpected251 : kExpectedClassic;
    const size_t entryLen = is251 ? sizeof(kExpected251) : sizeof(kExpectedClassic);
    if(!g_pBridge) {
        g_pBridge=(uintptr_t)VirtualAllocEx(g_hProcess,NULL,0x4000,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE);
        if(!g_pBridge){SetNativeWin32Error("VirtualAllocEx bridge",GetLastError());return 0;}
        g_BridgeInitialized=false;
    }
    if(!g_BridgeInitialized) {
        // An earlier attempt may have allocated but failed to initialize. It
        // must repeat the entire initialization before publishing an entry.
        uint8_t zero[128]={};
        uint32_t magic=0x4D544252u;
        uint64_t functions[3]={GameAddress(0x2E23850u),GameAddress(0x2E28FE0u),GameAddress(0x051FA40u)};
        std::vector<uint8_t> stub(s_MainThreadStubTemplate, s_MainThreadStubTemplate + sizeof(s_MainThreadStubTemplate));
        if (is251) {
            memset(stub.data() + kMainThreadBridgeReplayOffset, 0x90, kMainThreadBridgeReplaySize);
            memcpy(stub.data() + kMainThreadBridgeReplayOffset, kExpected251, sizeof(kExpected251));
        }
        if(!Core_WriteProcessMem(g_pBridge,zero,sizeof(zero)) ||
           !Core_WriteProcessMem(g_pBridge+0x80,stub.data(),stub.size()) ||
           !Core_WriteProcessMem(g_pBridge,&magic,4) ||
           !Core_WriteProcessMem(g_pBridge+0x20,functions,sizeof(functions)) ||
           !FlushInstructionCache(g_hProcess,(LPCVOID)(g_pBridge+0x80),stub.size()))return 0;
        std::vector<uint8_t> verified(stub.size());
        if(!Core_ReadProcessMem(g_pBridge+0x80,verified.data(),verified.size()) ||
           memcmp(verified.data(),stub.data(),verified.size()) ||
           !NativeBytesEqual(g_pBridge+0x20,functions,sizeof(functions)))return 0;
        g_BridgeInitialized=true;
    }
    if(!g_DebugToolsStaticFields) {
        uintptr_t method=Core_ReadPtr(GameAddress(0x03FAB6F0u));
        if(IsValidUserPtr(method)) {
            uintptr_t klass=Core_ReadPtr(method+0x20);
            uintptr_t rgctx=IsValidUserPtr(klass)?Core_ReadPtr(klass+0xC0):0;
            uintptr_t singleton=IsValidUserPtr(rgctx)?Core_ReadPtr(rgctx+0x10):0;
            uintptr_t fields=IsValidUserPtr(singleton)?Core_ReadPtr(singleton+0xB8):0;
            if(IsValidUserPtr(fields)) {
                if(!Core_WriteProcessMem(g_pBridge+0x40,&fields,sizeof(fields)))return 0;
                g_DebugToolsStaticFields=fields;
            }
        }
    }
    if(g_DebugToolsStaticFields) {
        g_DebugToolsInst=Core_ReadPtr(g_DebugToolsStaticFields);
        if(IsValidUserPtr(g_DebugToolsInst) && !Core_WriteProcessMem(g_pBridge+0x18,&g_DebugToolsInst,8))return 0;
    }
    if(!Core_WriteInt(g_pBridge+0x10,g_CheatEnabled[8]?1:0))return 0;
    uintptr_t at=GameAddress(0x0065F860u);
    if(g_BridgeHooked) {
        if(NativeBytesEqual(at,g_BridgeEntryBytes,g_BridgeEntryLen))return 1;
        SetNativeMessage("Main-thread bridge entry changed; command not submitted");return 0;
    }
    if(!NativeBytesEqual(at,expected,entryLen)) {SetNativeMessage("Main-thread bridge: unsupported or already hooked MainCamera prologue");return 0;}
    memset(g_OrigMainCameraBytes,0,sizeof(g_OrigMainCameraBytes));
    memcpy(g_OrigMainCameraBytes,expected,entryLen);
    g_BridgeEntryLen=entryLen;
    uint64_t ret=at+entryLen;
    if(!Core_WriteProcessMem(g_pBridge+0x38,&ret,sizeof(ret)))return 0;
    memset(g_BridgeEntryBytes,0x90,sizeof(g_BridgeEntryBytes));
    g_BridgeEntryBytes[0]=0xFF; g_BridgeEntryBytes[1]=0x25;
    memset(g_BridgeEntryBytes+2,0,4);
    uint64_t target=g_pBridge+0x80;memcpy(g_BridgeEntryBytes+6,&target,8);
    g_BridgeEverPublished=true; // Set BEFORE any attempt to publish executable bytes.
    BOOL written=Core_WriteProcessMem(at,g_BridgeEntryBytes,entryLen);
    bool confirmed=NativeBytesEqual(at,g_BridgeEntryBytes,entryLen);
    if(confirmed)g_BridgeHooked=1;
    if(!written || !confirmed || !FlushInstructionCache(g_hProcess,(LPCVOID)at,entryLen))return 0;
    return 1;
}

EXPORT_API int __cdecl Core_ToggleDebugMenu(int state) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!g_Attached || !g_GameAssemblyBase) return 0;

    // 1. Ensure Gatekeeper (Hook 29), Combo (Hook 27), BuildType (Hook 28), Universal Toggle (Hook 31) are active
    if (g_Hooks[27].target_address && !g_Hooks[27].is_patched) ApplyHook(27, 1);
    if (g_Hooks[28].target_address && !g_Hooks[28].is_patched) ApplyHook(28, 1);
    if (g_Hooks[29].target_address && !g_Hooks[29].is_patched) ApplyHook(29, 1);
    if (g_Hooks[31].target_address && !g_Hooks[31].is_patched) ApplyHook(31, 1);

    // 2. Ensure MainThreadBridge is active
    if (!EnsureMainThreadBridge() || !g_pBridge) return 0;

    // 3. Command: 1 = Force Open (State 3), 2 = Force Close (State 1), 3 = Toggle
    int cmd = 3;
    if (state == 1) cmd = 1;
    else if (state == 0) cmd = 2;

    if (Core_ReadInt(g_pBridge + 0x04) || Core_ReadInt(g_pBridge + 0x14)) return 0;
    return Core_WriteInt(g_pBridge + 0x04, cmd);
}

EXPORT_API int __cdecl Core_GetDebugMenuState() {
    if (!g_Attached || !g_GameAssemblyBase) return 0;
    if (g_pBridge) {
        int st = Core_ReadInt(g_pBridge + 0x0C);
        if (st == 1 || st == 3) return st;
    }
    if (g_DebugToolsInst && IsValidUserPtr(g_DebugToolsInst)) {
        return Core_ReadInt(g_DebugToolsInst + 0x52C);
    }
    return 0;
}

static bool BridgeIsIdle() {
    int pending=0,executing=0;
    if (!g_pBridge || !Core_ReadProcessMem(g_pBridge+0x04,&pending,4) ||
        !Core_ReadProcessMem(g_pBridge+0x14,&executing,4)) {
        SetNativeMessage("Main-thread command state is unavailable");
        return false;
    }
    if (pending || executing) {
        SetNativeMessage("A main-thread command is still pending; resume the game and retry");
        return false;
    }
    return true;
}

EXPORT_API int __cdecl Core_IsWorkshopCommandIdle() {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if(!g_Attached || (g_pBridge && !BridgeIsIdle()))return 0;
    if(g_CapacityInstalled)g_CheatEnabled[26]=Core_GetCheat(26);
    return 1;
}

// The host lock covers payload writes, publication, completion and result reads.
// A timed-out request retains its payload until the game executes it; never overwrite it.
static int SubmitBridgeCommand(int command) {
    uint64_t scene[7] = {};
    scene[0] = GetManagersInst();
    scene[1] = scene[0] ? Core_ReadPtr(scene[0]+0x58) : 0;
    scene[2] = scene[0] ? Core_ReadPtr(scene[0]+0x80) : 0;
    scene[3] = scene[1] ? Core_ReadPtr(scene[1]+0x80) : 0;
    scene[4] = scene[3] ? Core_ReadPtr(scene[3]+0x10) : 0;
    scene[5] = scene[2] ? Core_ReadPtr(scene[2]+0x98) : 0;
    scene[6] = scene[5] ? Core_ReadPtr(scene[5]+0x10) : 0;
    for (int n=0; n<7; ++n) if (!IsValidUserPtr(scene[n])) return -3;
    if (g_RequestedScene[0] && memcmp(scene, g_RequestedScene, sizeof(scene)) != 0) return -3;
    if (!Core_WriteProcessMem(g_pBridge+0x1800, scene, sizeof(scene))) return 0;
    uint64_t empty = 0;
    if (!Core_WriteInt(g_pBridge + 0x08, 0) ||
        !Core_WriteProcessMem(g_pBridge + 0x68, &empty, sizeof(empty)) ||
        !Core_WriteInt(g_pBridge + 0x04, command)) return 0;
    for (int i = 0; i < 100; ++i) {
        Sleep(10);
        if (Core_ReadInt(g_pBridge + 0x04) == 0 && Core_ReadInt(g_pBridge + 0x14) == 0) {
            int result = Core_ReadInt(g_pBridge + 0x08);
            if (result != 0) {
                SetNativeMessage(result == 1 ? "OK" : "Main-thread command failed (%d)", result);
                return result;
            }
        }
    }
    // Never run a timed-out payload on a later save's camera.
    if (Core_ReadInt(g_pBridge+0x14) == 0) Core_WriteInt(g_pBridge+0x04, 0);
    SetNativeMessage("Main-thread command timed out; execution not confirmed, do not automatically retry");
    return 0;
}

static uintptr_t CapacityCoopFlag(uintptr_t managers) {
    uintptr_t klass=Core_ReadPtr(managers),table=Core_ReadPtr(klass+0x80),statics=Core_ReadPtr(klass+0xB8);
    uint16_t count=0;
    if(!table || !statics || !CapacityNameEquals(Core_ReadPtr(klass+0x10),"Managers") ||
       !Core_ReadProcessMem(klass+0x124,&count,2) || !count || count>256)return 0;
    for(unsigned i=0;i<count;++i) {
        uintptr_t field=table+i*32;
        if(Core_ReadPtr(field+16)!=klass || !CapacityNameEquals(Core_ReadPtr(field),"COOP_ENABLED"))continue;
        uint32_t bits=0;int offset=Core_ReadInt(field+24);uint8_t value=255;
        if(offset<0 || offset>=256 || !Core_ReadProcessMem(Core_ReadPtr(field+8)+8,&bits,4) ||
           !(bits&0x10) || ((bits>>16)&255)!=2 || !Core_ReadProcessMem(statics+offset,&value,1) || value>1)return 0;
        return statics+offset;
    }
    return 0;
}
#include "wallet_capacity_handoff_generated.h"
static bool ApplyCapacityOnMainThread(bool enable,const uint64_t* handoff) {
    // SetCapacityMode owns both capacity and bridge locks for this transaction.
    if(!g_CapacityRemote || !g_Attached)return CapacityError("wallet_not_ready");
    if(!EnsureMainThreadBridge() || !BridgeIsIdle())return CapacityError("restore_execution_unconfirmed");
    const uintptr_t code=handoff ? g_pBridge+0x3000 : g_CapacityRemote+0x1B00;
    const auto* image=handoff ? s_CapacityHandoffTemplate : s_CapacityRestoreTemplate;
    const auto size=handoff ? sizeof(s_CapacityHandoffTemplate) : sizeof(s_CapacityRestoreTemplate);
    uint8_t observed[0x400]={};
    static_assert(sizeof(s_CapacityHandoffTemplate)<=sizeof(observed),"Handoff template too large");
    if(!Core_ReadProcessMem(code,observed,size))return CapacityError("state_write_failed");
    if(memcmp(observed,image,size)) {
        if(!std::all_of(observed,observed+size,[](uint8_t v){return v==0;}) ||
           !Core_WriteProcessMem(code,image,size))
            return CapacityError("restore_code_unverified");
        FlushInstructionCache(g_hProcess,(void*)code,size);
    }
    uintptr_t managers=GetManagersInst();uint64_t context[]={managers+0x58,Core_ReadPtr(managers+0x58)};
    uintptr_t coop=CapacityCoopFlag(managers);
    uint8_t mode=enable?1:0;
    if(!managers || !context[1] || !coop || !Core_WriteProcessMem(g_CapacityRemote+0x80,context,sizeof(context)) ||
       !Core_WriteProcessMem(g_CapacityRemote+0x98,&coop,8) ||
       !Core_WriteProcessMem(g_CapacityRemote+0x90,&mode,1))return CapacityError("wallet_not_ready");
    if(handoff) {
        uint32_t count=(handoff[0]!=0)+(handoff[3]!=0);
        if(!Core_WriteProcessMem(g_CapacityRemote+0xA0,handoff,48) ||
           !Core_WriteProcessMem(g_CapacityRemote+0xD0,&count,4))return CapacityError("state_write_failed");
    }
    uint64_t zero=0;
    if(!Core_WriteProcessMem(g_pBridge+0x48,&code,8) || !Core_WriteProcessMem(g_pBridge+0x50,&g_CapacityRemote,8) ||
       !Core_WriteProcessMem(g_pBridge+0x60,&zero,8) || !Core_WriteInt(g_pBridge+0x58,1))return CapacityError("state_write_failed");
    int status=SubmitBridgeCommand(4);uint64_t result=0;
    if(status!=1 || !Core_ReadProcessMem(g_pBridge+0x68,&result,8))return CapacityError("restore_execution_unconfirmed");
    if((int)result==1)return true;
    return CapacityError((int)result==-4 ? "restore_balance_exceeds_capacity" : "restore_wallet_identity_changed");
}

EXPORT_API int __cdecl Core_HandoffPhysicalPurse(int enable,const uint64_t* wallets) {
    NativeStateGuard nativeStateGuard;
    MoneyGuard money(true);
    if(!g_Attached || g_GameBindingLayout!=kGame251FullLayout || !wallets ||
       (enable!=0 && enable!=1) || Core_GetCheat(26)==enable || g_CheatEnabled[25] ||
       g_CheatEnabled[2] || g_CheatEnabled[3] || g_CheatEnabled[4] || g_CheatEnabled[5] || g_CheatEnabled[11])return 0;
    const uintptr_t coop=CapacityCoopFlag(GetManagersInst());
    if(!coop)return 0;
    uint64_t checked[6];
    memcpy(checked,wallets,sizeof(checked));
    bool found=false;
    for(int index=0;index<2;++index) {
        auto* row=checked+index*3;
        const auto wallet=CapacityWallet(index);
        const bool inactiveSecond=index==1 && !row[0] && wallet && Core_ReadByte(coop)==0;
        if(inactiveSecond) {
            if(!enable && !CapacityOwns(wallet))return 0;
            const int stock=enable ? Core_ReadInt(wallet+0x54) : Core_ReadInt(g_CapacityRemote+36);
            if(stock<=120 || stock>65535)return 0;
            row[0]=wallet;
            row[1]=Core_ReadPtr(wallet+0x10);
            row[2]=(uint64_t(uint32_t(stock))<<32)|uint32_t(stock);
        }
        if(wallet!=row[0])return 0;
        if(!wallet)continue;
        const uint32_t original=(uint32_t)row[2], finite=(uint32_t)(row[2]>>32);
        if(!original || original>1000000 || finite<=35 || (!inactiveSecond && finite>120) ||
           Core_ReadPtr(wallet+0x10)!=row[1] || !CapacityValidateWallet(wallet) ||
           Core_ReadByte(Core_ReadPtr(wallet+0x78)+0x2A8))return 0;
        found|=!inactiveSecond;
    }
    if(!found)return 0;
    const bool done=SetCapacityMode(enable!=0,false,checked);
    return done ? 1 : Core_GetCheat(26)==enable ? 0 : -1;
}

// Payload addresses are validated by the host, then object identities and
// dictionary ownership are rechecked on the game's main thread before commit.
#include "remote_commerce.h"
static int TransferTreasury(const uint64_t* payload,uint64_t* moved,bool capacityExit,bool capacityReturn=false,
                            uint32_t physicalLimit=0) {
    MoneyReadGuard money;
    BridgeGuard guard;
    if (!g_Attached || !payload || !moved ||
        !(physicalLimit ? !g_CheatEnabled[25] : capacityReturn ? (!g_CheatEnabled[26] && !g_CheatEnabled[25]) :
          capacityExit ? g_CheatEnabled[26] : g_CheatEnabled[25])) return 0;
    *moved = 0;
    if (g_CheatEnabled[2] || g_CheatEnabled[3] || g_CheatEnabled[4] || g_CheatEnabled[11]) return -4;
    for (int i=0;i<9;++i) if (!IsValidUserPtr(payload[i])) return -3;
    uint32_t mode=(uint32_t)payload[9], target=(uint32_t)(payload[9]>>32);
    CapacityReturnCredit* credit=nullptr;
    uint32_t quota=0;
    if(capacityReturn) {
        if(mode!=3 || target>35)return -2;
        uintptr_t kingdom=Core_ReadPtr(GetManagersInst()+0x58);
        for(auto& row:g_CapacityReturns) {
            if(row.remaining && row.bank==payload[0] && row.bankNative==payload[1] &&
               row.player==payload[7] && row.playerNative==payload[8] &&
               row.wallet==payload[2] && row.walletNative==payload[3] && row.kingdom==kingdom) {credit=&row;break;}
        }
        if(!credit || Core_ReadPtr(payload[2]+0x78)!=payload[7] ||
           Core_ReadPtr(payload[7]+0xF0)!=payload[2] || !Core_ReadByte(payload[7]+0x220))return -2;
        quota=(uint32_t)std::min<uint64_t>(credit->remaining,4);
    }
    if (capacityExit) {
        if(mode!=2 || !CapacityOwns(payload[2]) || target>(unsigned)Core_ReadInt(g_CapacityRemote+32+Core_ReadInt(payload[7]+0x2A4)*4) ||
           !CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(payload[0])+0x10),"Banker") ||
           Core_ReadPtr(payload[2]+0x78)!=payload[7] || Core_ReadPtr(payload[7]+0xF0)!=payload[2] ||
           !Core_ReadByte(payload[7]+0x220))return -2;
    } else if(physicalLimit) {
        uintptr_t kingdom=Core_ReadPtr(GetManagersInst()+0x58);
        const bool unlimited=Core_GetCheat(26)!=0;
        const bool ownsCapacity=unlimited ? CapacityOwns(payload[2]) && Core_ReadInt(payload[2]+0x54)==0x7FFFFFFF :
                                         Core_ReadInt(payload[2]+0x54)==int(physicalLimit);
        uintptr_t coop=CapacityCoopFlag(GetManagersInst());
        if(g_GameBindingLayout!=kGame251FullLayout || mode!=2 || physicalLimit>120 ||
           target>=physicalLimit || !ownsCapacity || !coop || Core_ReadByte(coop) ||
           !CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(payload[0])+0x10),"Banker") ||
           !CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(payload[2])+0x10),"Wallet") ||
           Core_ReadPtr(payload[2]+0x78)!=payload[7] || Core_ReadPtr(payload[7]+0xF0)!=payload[2] ||
           Core_ReadPtr(payload[7]+0x10)!=payload[8] || Core_ReadPtr(payload[2]+0x10)!=payload[3] ||
           Core_ReadPtr(payload[0]+0x10)!=payload[1] || !Core_ReadByte(payload[7]+0x220) ||
           Core_ReadPtr(kingdom+0x80)!=payload[7])return -2;
    } else if(!capacityReturn && (mode>1 || target>35)) return -2;
    uintptr_t entries=payload[5], entry=payload[6];
    int count=Core_ReadInt(payload[4]+0x20);
    if (count<1 || count>128 || entry<entries+0x20 || entry>=entries+0x20+count*16 || (entry-entries-0x20)%16) return -3;
    if (!EnsureMainThreadBridge() || !BridgeIsIdle()) return 0;
    if (!Core_WriteProcessMem(g_pBridge+0x1000,payload,80)) return 0;
    if(capacityReturn && !Core_WriteProcessMem(g_pBridge+0x1050,&quota,4))return 0;
    int result=SubmitBridgeCommand(7);
    if (result==1) {
        *moved=Core_ReadPtr(g_pBridge+0x68);
        if(credit)credit->remaining-=std::min<uint64_t>(credit->remaining,*moved);
    } else if(credit)credit->remaining=0; // Don't replay an unconfirmed payment.
    return result;
}
EXPORT_API int __cdecl Core_TransferTreasury(const uint64_t* payload,uint64_t* moved) {
    NativeStateGuard nativeStateGuard;
    return TransferTreasury(payload,moved,false);
}
EXPORT_API int __cdecl Core_StorePhysicalPurseOverflow(const uint64_t* payload,uint32_t appliedLimit,uint64_t* moved) {
    NativeStateGuard nativeStateGuard;
    if(appliedLimit<=35)return -2;
    return TransferTreasury(payload,moved,false,false,appliedLimit);
}
EXPORT_API int __cdecl Core_StoreCapacityOverflow(const uint64_t* payload,uint64_t* moved) {
    NativeStateGuard nativeStateGuard;
    int result=TransferTreasury(payload,moved,true);
    if(result==1 && *moved) {
        int index=Core_ReadInt(payload[7]+0x2A4);
        if(index>=0 && index<2) {
            auto& row=g_CapacityReturns[index];
            uintptr_t kingdom=Core_ReadPtr(GetManagersInst()+0x58);
            uint64_t existing=(row.kingdom==kingdom && row.bank==payload[0] && row.bankNative==payload[1] && row.wallet==payload[2] && row.walletNative==payload[3])?row.remaining:0;
            row={payload[0],payload[1],payload[7],payload[8],payload[2],payload[3],kingdom,existing+*moved};
        }
    }
    return result;
}
EXPORT_API uint64_t __cdecl Core_GetCapacityReturnRemaining(int playerIndex) {
    NativeStateGuard nativeStateGuard;
    return g_Attached && playerIndex>=0 && playerIndex<2?g_CapacityReturns[playerIndex].remaining:0;
}
EXPORT_API void __cdecl Core_ClearCapacityReturns() {
    NativeStateGuard nativeStateGuard;
    for(auto& credit:g_CapacityReturns)credit={};
}
EXPORT_API int __cdecl Core_ReturnCapacityOverflow(const uint64_t* payload,uint64_t* moved) {
    NativeStateGuard nativeStateGuard;
    return TransferTreasury(payload,moved,false,true);
}
EXPORT_API int __cdecl Core_GetWalletCapacityOriginal(uint64_t wallet) {
    NativeStateGuard nativeStateGuard;
    if(!g_Attached || !g_CheatEnabled[26] || !CapacityOwns(wallet))return 0;
    return Core_ReadInt(g_CapacityRemote+32+Core_ReadInt(Core_ReadPtr(wallet+0x78)+0x2A4)*4);
}

static int InvokeMainThreadMethod(uint64_t funcRva, uint64_t arg1, uint64_t arg2, int callType, uint64_t arg3 = 0, uint64_t arg4 = 0) {
    if (!g_Attached || !g_GameAssemblyBase || !g_hProcess) return 0;
    if (funcRva >= g_GameAssemblySize || callType < 0 || callType > 6) return -2;
    if (!EnsureMainThreadBridge() || !BridgeIsIdle()) return 0;
    if ((callType == 0 || callType == 3) && !IsValidUserPtr(g_DebugToolsInst)) return -1;
    uint64_t targetFunc = g_GameAssemblyBase + funcRva;
    if (!Core_WriteProcessMem(g_pBridge + 0x48, &targetFunc, sizeof(targetFunc)) ||
        !Core_WriteProcessMem(g_pBridge + 0x50, &arg1, sizeof(arg1)) ||
        !Core_WriteProcessMem(g_pBridge + 0x60, &arg2, sizeof(arg2)) ||
        !Core_WriteProcessMem(g_pBridge + 0x70, &arg3, sizeof(arg3)) ||
        !Core_WriteProcessMem(g_pBridge + 0x78, &arg4, sizeof(arg4)) ||
        !Core_WriteInt(g_pBridge + 0x58, callType)) return 0;
    return SubmitBridgeCommand(4);
}

EXPORT_API int __cdecl Core_CallMainThreadMethod(uint64_t funcRva, uint64_t arg, int callType) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    return InvokeMainThreadMethod(funcRva, arg, 0, callType);
}

EXPORT_API int __cdecl Core_CallMainThreadMethod2(uint64_t funcRva, uint64_t arg1, uint64_t arg2, int callType) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    return InvokeMainThreadMethod(funcRva, arg1, arg2, callType);
}

EXPORT_API uint64_t __cdecl Core_CallMainThreadPtr(uint64_t funcRva, uint64_t arg, int callType) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (InvokeMainThreadMethod(funcRva, arg, 0, callType) != 1) return 0;
    uint64_t value = 0;
    return Core_ReadProcessMem(g_pBridge + 0x68, &value, sizeof(value)) ? value : 0;
}

static bool IsManagedObjectNamed(uintptr_t object, const char* expected) {
    if (!IsValidUserPtr(object)) return false;
    uintptr_t klass = Core_ReadPtr(object);
    if (!IsValidUserPtr(klass)) return false;
    uintptr_t name = Core_ReadPtr(klass + 0x10);
    char actual[64] = {0};
    if (!Core_ReadProcessMem(name, actual, sizeof(actual) - 1)) return false;
    return strcmp(actual, expected) == 0 && IsValidUserPtr(Core_ReadPtr(object + 0x10));
}

#include "wallet_grant_generated.h"
static bool WalletGrantMethod(uint64_t info,uint64_t klass,const char* name,unsigned count) {
    uint8_t parameters=255;uint64_t entry=Core_ReadPtr(info);
    return IsValidUserPtr(info) && Core_ReadPtr(info+0x20)==klass &&
        entry>=g_GameAssemblyBase && entry<g_GameAssemblyBase+g_GameAssemblySize &&
        CapacityNameEquals(Core_ReadPtr(info+0x18),name) &&
        Core_ReadProcessMem(info+0x52,&parameters,1) && parameters==count;
}
static bool WalletGrantModesReady(uintptr_t wallet, bool buildingRefund) {
    const bool treasury = g_CheatEnabled[25] != 0;
    const bool cachedCapacity = g_CheatEnabled[26] != 0;
    if (buildingRefund || g_GameBindingLayout != kGame251FullLayout)
        return !treasury && !cachedCapacity;

    uint8_t capacity = 0;
    if ((g_CapacityInstalled || cachedCapacity) &&
        (!g_CapacityRemote || !Core_ReadProcessMem(g_CapacityRemote + 48, &capacity, 1) ||
         capacity != static_cast<uint8_t>(cachedCapacity)))
        return false;
    if (treasury)
        return !capacity && g_Hooks[32].is_patched;
    return !capacity || (g_CapacityInstalled && CapacityOwns(wallet) && Core_ReadInt(wallet + 0x54) == 0x7fffffff);
}
static int GrantResourceChecked(const uint64_t* input,int64_t* receipt,bool buildingRefund,size_t receiptSize=32,bool custom=false) {
    NativeStateGuard nativeStateGuard;
    MoneyReadGuard money;BridgeGuard bridge;
    if(!input || !receipt || !g_Attached || !g_hProcess)return -2;
    uint64_t data[13]={};memcpy(data,input,(custom?11:10)*sizeof(uint64_t));
    for(int i=0;i<6;++i)if(!IsValidUserPtr(data[i]))return -2;
    if(custom) {
        if(buildingRefund || data[6]>1 || data[7]<1 || data[7]>256 || data[10]>1)return -2;
        data[11]=data[10];  // The preceding context field is reserved for the live Kingdom slot.
    } else if(buildingRefund ? !(data[6]==0 && data[7]>=1 && data[7]<=256) :
                               !((data[6]==0 && data[7]==5) || (data[6]==1 && data[7]==1)))return -2;
    uintptr_t managers=GetManagersInst(),kingdom=Core_ReadPtr(managers+0x58);
    if(!managers || data[9]!=kingdom || (Core_ReadPtr(kingdom+0x80)!=data[0] && Core_ReadPtr(kingdom+0x88)!=data[0]) ||
       !IsManagedObjectNamed(data[0],"Player") || !IsManagedObjectNamed(data[2],"Wallet") ||
       Core_ReadPtr(data[0]+16)!=data[1] || Core_ReadPtr(data[2]+16)!=data[3] ||
       Core_ReadPtr(data[0]+0xF0)!=data[2] || Core_ReadPtr(data[2]+0x78)!=data[0] || !Core_ReadByte(data[0]+0x220))return -3;
    if(!WalletGrantModesReady(data[2],buildingRefund))return buildingRefund ? -2 : -6;
    if(g_GameBindingLayout==kGame251FullLayout && g_CheatEnabled[26])data[12]=g_CapacityRemote;
    if(!WalletGrantMethod(data[4],Core_ReadPtr(data[2]),"AddCurrency",2) ||
       !WalletGrantMethod(data[5],Core_ReadPtr(data[0]),"SendWalletCurrencyCount",1) ||
       data[8]!=FindRemoteExport(g_GameAssemblyBase,"il2cpp_runtime_invoke"))return -2;
    uint64_t addTypes=Core_ReadPtr(data[4]+0x30),sendTypes=Core_ReadPtr(data[5]+0x30);
    uint64_t currency=Core_ReadPtr(addTypes),other=Core_ReadPtr(sendTypes),amount=Core_ReadPtr(addTypes+8);
    if(!currency || !other || !amount || Core_ReadByte(currency+0xA)!=Core_ReadByte(other+0xA) ||
       (Core_ReadByte(currency+0xA)!=0x11 && Core_ReadByte(currency+0xA)!=0x8) || Core_ReadByte(amount+0xA)!=0x8)return -2;
    if(!EnsureMainThreadBridge() || !BridgeIsIdle())return 0;
    if(!g_WalletGrantRemote) {
        g_WalletGrantRemote=(uintptr_t)VirtualAllocEx(g_hProcess,nullptr,4096,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
        if(!g_WalletGrantRemote || !Core_WriteProcessMem(g_WalletGrantRemote,s_WalletGrantTemplate,sizeof(s_WalletGrantTemplate)))return 0;
        FlushInstructionCache(g_hProcess,(void*)g_WalletGrantRemote,sizeof(s_WalletGrantTemplate));
    }
    uint8_t observed[sizeof(s_WalletGrantTemplate)]={};
    if(!Core_ReadProcessMem(g_WalletGrantRemote,observed,sizeof(observed)) || memcmp(observed,s_WalletGrantTemplate,sizeof(observed)))return -2;
    data[10]=managers+0x58;uintptr_t context=g_WalletGrantRemote+0x800;uint64_t zero=0;
    if(!Core_WriteProcessMem(context,data,sizeof(data)) || !Core_WriteProcessMem(g_pBridge+0x48,&g_WalletGrantRemote,8) ||
       !Core_WriteProcessMem(g_pBridge+0x50,&context,8) || !Core_WriteProcessMem(g_pBridge+0x60,&zero,8) ||
       !Core_WriteInt(g_pBridge+0x58,1))return 0;
    int status=SubmitBridgeCommand(4);
    if(status==1 && !Core_ReadProcessMem(context+0xA0,receipt,receiptSize))return 0;
    return status;
}

EXPORT_API int __cdecl Core_GrantResource(const uint64_t* input,int64_t* receipt) {
    return GrantResourceChecked(input,receipt,false);
}
EXPORT_API int __cdecl Core_GrantResourceWithEvidence(const uint64_t* input,int64_t* receipt) {
    return GrantResourceChecked(input,receipt,false,8*sizeof(int64_t));
}
EXPORT_API int __cdecl Core_GrantResourceCustom(const uint64_t* input,int64_t* receipt) {
    return GrantResourceChecked(input,receipt,false,8*sizeof(int64_t),true);
}
EXPORT_API int __cdecl Core_RefundBuildingCoins(const uint64_t* input,int64_t* receipt) {
    return GrantResourceChecked(input,receipt,true);
}

#include "building_swap_generated.h"
// One narrowly approved callback; generic main-thread RVA validation stays intact.
EXPORT_API int __cdecl Core_RunBuildingSwap(uint64_t code,uint64_t context,uint64_t* result) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!result || !g_Attached || !g_hProcess) return 0;
    uint8_t body[sizeof(s_BuildingSwapTemplate)]={};uint64_t data[16]={};
    if (!Core_ReadProcessMem(code,body,sizeof(body)) || memcmp(body,s_BuildingSwapTemplate,sizeof(body)) ||
        !Core_ReadProcessMem(context,data,sizeof(data))) return -2;
    uintptr_t obj=data[3],klass=Core_ReadPtr(obj);
    if (!IsManagedObjectNamed(obj,"PayableUpgrade") || klass!=data[4] || Core_ReadPtr(obj+16)!=data[5] ||
        data[0]!=FindRemoteExport(g_GameAssemblyBase,"il2cpp_runtime_invoke") ||
        Core_ReadPtr(data[1])!=GameAddress(0x6F2C60) || Core_ReadPtr(data[2])!=GameAddress(0x6F3300) ||
        Core_ReadPtr(data[1]+0x20)!=klass || Core_ReadPtr(data[2]+0x20)!=klass ||
        Core_ReadByte(data[1]+0x52)!=1 || Core_ReadByte(data[2]+0x52)!=0 ||
        data[8]!=context+0x48 || data[9]>8192 || data[10]!=0 || data[11]!=0 || data[12]>8192) return -2;
    // The rollback field belongs to this exact class and retains its original
    // managed reference, including null for a fully upgraded building.
    uintptr_t fields=Core_ReadPtr(klass+0x80),field=data[13];
    char fieldName[16]={};
    if (!fields || field<fields || (field-fields)%32 || (field-fields)/32>=256 ||
        Core_ReadPtr(field+0x10)!=klass || Core_ReadInt(field+0x18)!=0x150 ||
        !Core_ReadProcessMem(Core_ReadPtr(field),fieldName,sizeof(fieldName)-1) || strcmp(fieldName,"nextPrefab") ||
        data[14]!=FindRemoteExport(g_GameAssemblyBase,"il2cpp_field_set_value") ||
        Core_ReadPtr(obj+0x150)!=data[15] || (data[15] && !IsManagedObjectNamed(data[15],"GameObject"))) return -2;
    if (!EnsureMainThreadBridge() || !BridgeIsIdle()) return 0;
    uint64_t zero=0;
    if (!Core_WriteProcessMem(g_pBridge+0x48,&code,8) || !Core_WriteProcessMem(g_pBridge+0x50,&context,8) ||
        !Core_WriteProcessMem(g_pBridge+0x60,&zero,8) || !Core_WriteInt(g_pBridge+0x58,1)) return 0;
    int status=SubmitBridgeCommand(4);
    if (status==1 && !Core_ReadProcessMem(g_pBridge+0x68,result,8)) return 0;
    return status;
}


#include "converted_tower_layout.h"
#include "converted_tower_generated.h"
static bool ConvertedName(uint64_t address,const char* expected) {
    char value[96]={};
    return Core_ReadProcessMem(address,value,sizeof(value)-1) && strcmp(value,expected)==0;
}
static bool ConvertedClass(uint64_t klass,const char* expected) {
    return IsValidUserPtr(klass) && ConvertedName(Core_ReadPtr(klass+16),expected);
}
static bool ConvertedMethod(uint64_t info,const char* name,const char* owner,unsigned count) {
    uint64_t entry=Core_ReadPtr(info),klass=Core_ReadPtr(info+32);
    return IsValidUserPtr(info) && entry>=g_GameAssemblyBase && entry<g_GameAssemblyBase+g_GameAssemblySize &&
        ConvertedName(Core_ReadPtr(info+24),name) && ConvertedClass(klass,owner) && Core_ReadByte(info+0x52)==count;
}
static bool ConvertedComponent(uint64_t object,uint64_t klass,uint64_t native,uint64_t go) {
    return IsValidUserPtr(object) && Core_ReadPtr(object)==klass && Core_ReadPtr(object+16)==native &&
        IsValidUserPtr(native) && Core_ReadPtr(native+32)==go;
}
static bool ConvertedField(uint64_t klass,const char* name,uint64_t offset) {
    for(unsigned depth=0;klass && depth<12;++depth,klass=Core_ReadPtr(klass+0x58)) {
        uint64_t table=Core_ReadPtr(klass+0x80);
        // Field count is additionally bounded by each entry's owning class.
        for(unsigned i=0;table && i<256;++i) {
            uint64_t field=table+i*32;if(Core_ReadPtr(field+16)!=klass)break;
            if(ConvertedName(Core_ReadPtr(field),name))return Core_ReadInt(field+24)==offset;
        }
    }
    return false;
}
// Independent fixed callback. Ordinary PayableUpgrade replacement remains unchanged.
EXPORT_API int __cdecl Core_RunConvertedTowerSwap(uint64_t code,uint64_t context,uint64_t* result) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if(!result || !g_Attached || !g_hProcess)return 0;
    uint8_t body[sizeof(s_ConvertedTowerTemplate)]={};uint64_t d[CW_FIELD_COUNT]={};
    if(!Core_ReadProcessMem(code,body,sizeof(body)) || memcmp(body,s_ConvertedTowerTemplate,sizeof(body)) ||
       context!=code+0x1000 || !Core_ReadProcessMem(context,d,sizeof(d)) || d[CW_magic]!=CW_MAGIC ||
       d[CW_version]!=1 || d[CW_invoke]!=FindRemoteExport(g_GameAssemblyBase,"il2cpp_runtime_invoke"))return -20;
    if(!ConvertedClass(d[CW_old_class],"Persistent") ||
       !ConvertedComponent(d[CW_old],d[CW_old_class],d[CW_old_native],d[CW_old_go_native]) ||
       Core_ReadByte(d[CW_old_go_native]+0x47)!=1 ||
       !ConvertedClass(d[CW_stamp_class],"CRPCStamp") ||
       !ConvertedComponent(d[CW_stamp],d[CW_stamp_class],d[CW_stamp_native],d[CW_old_go_native]) ||
       d[CW_carrier]!=d[CW_stamp] || d[CW_carrier_class]!=d[CW_stamp_class] || d[CW_carrier_native]!=d[CW_stamp_native] ||
       Core_ReadPtr(d[CW_stamp]+32)!=d[CW_header] || !ConvertedClass(Core_ReadPtr(d[CW_header]),"CRPCHeader") ||
       Core_ReadInt(d[CW_header]+48)!=2 || d[CW_header_id]!=2 || d[CW_route]!=0xFFFF ||
       Core_ReadPtr(Core_ReadPtr(d[CW_header]+24)+16)!=d[CW_old_go_native])return -21;
    if(!ConvertedClass(d[CW_prefab_class],"PrefabID") ||
       !ConvertedComponent(d[CW_prefab],d[CW_prefab_class],d[CW_prefab_native],d[CW_prefab_go_native]) ||
       d[CW_prefab_id]>8192 || d[CW_level]<1 || d[CW_level]>9 ||
       !ConvertedField(d[CW_prefab_class],"prefabID",d[CW_prefab_id_offset]) ||
       Core_ReadInt(d[CW_prefab]+d[CW_prefab_id_offset])!=d[CW_prefab_id])return -22;
    uint64_t entries=Core_ReadPtr(d[CW_prefab_dictionary]+24),entry=d[CW_prefab_entry];
    int count=Core_ReadInt(d[CW_prefab_dictionary]+32);
    if(!entries || entries!=d[CW_prefab_entries] || count<1 || count>8192 || count!=d[CW_prefab_count] ||
       entry<entries+32 || entry>=entries+32+count*24 || (entry-entries-32)%24 ||
       Core_ReadInt(entry)<0 || Core_ReadInt(entry+8)!=d[CW_prefab_id] || Core_ReadPtr(entry+16)!=d[CW_prefab] ||
       !ConvertedField(Core_ReadPtr(d[CW_prefab_dictionary]),"_version",d[CW_prefab_version_offset]) ||
       Core_ReadInt(d[CW_prefab_dictionary]+d[CW_prefab_version_offset])!=d[CW_prefab_version])return -23;
    if(!ConvertedClass(d[CW_tower_class],"Tower") || !ConvertedClass(d[CW_persistent_class],"Persistent") ||
       !ConvertedClass(d[CW_construction_class],"ConstructionBuildingComponent") ||
       !ConvertedField(d[CW_tower_class],"level",d[CW_level_offset]) ||
       !ConvertedField(d[CW_construction_class],"_buildPoints",d[CW_build_total_offset]) ||
       !ConvertedField(d[CW_construction_class],"_currentBuildPoints",d[CW_build_done_offset]) ||
       !ConvertedField(d[CW_persistent_class],"_persistInstance",112) ||
       !ConvertedField(d[CW_persistent_class],"persistObject",32))return -24;
    uint64_t islandClass=Core_ReadPtr(GameAddress(0x3fe1440));
    uint64_t postClass=Core_ReadPtr(GameAddress(0x400e928));
    if(!ConvertedClass(islandClass,"IslandSaveData") ||
       Core_ReadPtr(Core_ReadPtr(islandClass+0xB8)+0x48)!=d[CW_persistents] ||
       !ConvertedClass(postClass,"NetworkPostbox") || postClass!=d[CW_postbox_class] ||
       Core_ReadPtr(Core_ReadPtr(postClass+0xB8))!=d[CW_postbox] ||
       Core_ReadPtr(d[CW_postbox])!=postClass ||
       !ConvertedClass(d[CW_kingdom_class],"Kingdom") || Core_ReadPtr(d[CW_kingdom])!=d[CW_kingdom_class] ||
       !ConvertedField(d[CW_kingdom_class],"_towers",d[CW_tower_registry_offset]) ||
       Core_ReadPtr(d[CW_kingdom]+d[CW_tower_registry_offset])!=d[CW_tower_registry] ||
       Core_ReadPtr(d[CW_persistents])!=d[CW_persistent_type_class])return -25;
    struct MethodCheck {unsigned field;const char* name;const char* owner;unsigned count;};
    static const MethodCheck methods[]={
        {CW_get_go,"get_gameObject","Component",0},{CW_get_transform,"get_transform","GameObject",0},
        {CW_get_parent,"get_parent","Transform",0},{CW_set_parent,"SetParent","Transform",2},
        {CW_get_position,"get_position","Transform",0},{CW_set_position,"set_position","Transform",1},
        {CW_get_rotation,"get_rotation","Transform",0},{CW_set_rotation,"set_rotation","Transform",1},
        {CW_get_scale,"get_localScale","Transform",0},{CW_set_scale,"set_localScale","Transform",1},
        {CW_asset_swap,"GetAssetSwap","BiomeData",1},{CW_instantiate,"Instantiate","Object",3},
        {CW_register_object,"RegisterObject","NetworkPostbox",2},{CW_get_component,"GetComponent","GameObject",1},
        {CW_force_complete,"ForceComplete","ConstructionBuildingComponent",0},{CW_destroy,"DestroyImmediate","Object",1},
        {CW_set_active,"SetActive","GameObject",1}};
    for(const auto& check:methods)if(!ConvertedMethod(d[check.field],check.name,check.owner,check.count))return -26;
    if(d[CW_asset_swap]!=Core_ReadPtr(GameAddress(0x3fb35b8)) ||
       d[CW_instantiate]!=Core_ReadPtr(GameAddress(0x3FCFD60)) ||
       Core_ReadPtr(d[CW_register_object])!=GameAddress(0x6A4360) ||
       Core_ReadPtr(d[CW_force_complete])!=GameAddress(0xA5DA40) ||
       !ConvertedMethod(d[CW_persistent_contains],"Contains","HashSet`1",1) ||
       Core_ReadPtr(d[CW_persistent_contains]+32)!=Core_ReadPtr(d[CW_persistents]) ||
       !ConvertedMethod(d[CW_tower_contains],"Contains","HashSet`1",1) ||
       Core_ReadPtr(d[CW_tower_contains]+32)!=Core_ReadPtr(d[CW_tower_registry]))return -27;
    if(d[CW_stage] || d[CW_exception] || d[CW_result] || d[CW_zero] || d[CW_one]!=1 ||
       d[CW_stock_count]>32 || d[CW_stock_data]!=context+0x800)return -28;
    if(d[CW_stock_count]) {
        if(!ConvertedMethod(d[CW_drop_stock],"Drop","Droppable",2) ||
           Core_ReadPtr(d[CW_drop_stock])!=GameAddress(0x546630) || d[CW_drop_force] || d[CW_drop_policy] ||
           d[CW_stock_drop_count] || d[CW_stock_drop_exception])return -29;
        if(!IsManagedObjectNamed(d[CW_stock_shop],"PayableShop") ||
           Core_ReadPtr(Core_ReadPtr(d[CW_stock_shop]+16)+32)!=d[CW_old_go_native] ||
           Core_ReadPtr(d[CW_stock_shop]+384)!=d[CW_stock_array])return -29;
        unsigned stockSize=Core_ReadInt(d[CW_stock_array]+24);
        if(stockSize>32 || stockSize<d[CW_stock_count])return -30;
        for(unsigned i=0;i<d[CW_stock_count];++i) {
            uint64_t item[6]={};
            if(!Core_ReadProcessMem(d[CW_stock_data]+i*48,item,sizeof(item)) || item[3]>=stockSize ||
               Core_ReadPtr(d[CW_stock_array]+32+item[3]*8)!=item[0] ||
               !ConvertedComponent(item[0],item[1],item[2],Core_ReadPtr(item[2]+32)) ||
               !ConvertedClass(item[1],"Droppable") || item[4] || item[5])return -31;
        }
    }
    if(!EnsureMainThreadBridge() || !BridgeIsIdle())return 0;
    uint64_t zero=0;
    if(!Core_WriteProcessMem(g_pBridge+0x48,&code,8) || !Core_WriteProcessMem(g_pBridge+0x50,&context,8) ||
       !Core_WriteProcessMem(g_pBridge+0x60,&zero,8) || !Core_WriteInt(g_pBridge+0x58,1))return 0;
    int status=SubmitBridgeCommand(4);
    if(status==1 && !Core_ReadProcessMem(g_pBridge+0x68,result,8))return 0;
    return status;
}

EXPORT_API int __cdecl Core_BindDebugTools(uint64_t object) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!IsManagedObjectNamed(object, "DebugTools")) return 0;
    uintptr_t klass = Core_ReadPtr(object);
    uintptr_t parent = Core_ReadPtr(klass + 0x58);
    uintptr_t fields = IsValidUserPtr(parent) ? Core_ReadPtr(parent + 0xB8) : 0;
    if (!IsValidUserPtr(fields) || Core_ReadPtr(fields) != object) return 0;
    g_DebugToolsStaticFields = fields;
    g_DebugToolsInst = object;
    if (!EnsureMainThreadBridge()) return 0;
    return Core_WriteProcessMem(g_pBridge + 0x40, &fields, sizeof(fields)) &&
           Core_WriteProcessMem(g_pBridge + 0x18, &object, sizeof(object));
}

EXPORT_API int __cdecl Core_CallMainThreadFloat(uint64_t rva, float value, int isStatic) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!_finite(value)) return -2;
    uint64_t bits = 0;
    memcpy(&bits, &value, sizeof(value));
    return InvokeMainThreadMethod(rva, bits, 0, isStatic ? 4 : 3);
}

EXPORT_API int __cdecl Core_CallMainThreadMethod3(uint64_t rva, uint64_t arg1, uint64_t arg2, uint64_t arg3) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    return InvokeMainThreadMethod(rva, arg1, arg2, 5, arg3);
}

// il2cpp_runtime_invoke catches managed exceptions before they cross our trampoline.
EXPORT_API int __cdecl Core_CallMainThreadMethod4(uint64_t rva, uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t* result) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!result) return 0;
    int status = InvokeMainThreadMethod(rva, a, b, 6, c, d);
    if (status == 1 && !Core_ReadProcessMem(g_pBridge + 0x68, result, sizeof(*result))) return 0;
    return status;
}

EXPORT_API int __cdecl Core_CallMainThreadResult(uint64_t rva, uint64_t arg1, uint64_t arg2, int kind, uint64_t* result) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!result) return 0;
    int status = InvokeMainThreadMethod(rva, arg1, arg2, kind);
    if (status == 1 && !Core_ReadProcessMem(g_pBridge + 0x68, result, sizeof(*result))) return 0;
    return status;
}

EXPORT_API int __cdecl Core_CallMainThreadGetFloat(uint64_t rva, uint64_t arg, float* result) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!result) return 0;
    int status = InvokeMainThreadMethod(rva, arg, 0, 1);
    if (status == 1 && !Core_ReadProcessMem(g_pBridge + 0x78, result, sizeof(*result))) return 0;
    return status;
}

static uintptr_t GetPrimaryCamera() {
    // The generic get_inst MethodInfo slot can remain an encoded metadata token
    // until that particular call site runs. Gameplay already owns the camera;
    // resolving it from Game does not depend on warming up the debug console.
    uintptr_t managers = GetManagersInst();
    uintptr_t game = IsManagedObjectNamed(managers, "Managers") ? Core_ReadPtr(managers + 0x80) : 0;
    uintptr_t primary = IsManagedObjectNamed(game, "Game") ? Core_ReadPtr(game + 0x98) : 0;
    if (IsManagedObjectNamed(primary, "MainCamera")) return primary;
    // This slot contains Singleton<CameraMarshaller>.get_inst's MethodInfo*, NOT TypeInfo.
    uintptr_t method = Core_ReadPtr(GameAddress(0x03FB9C78u));
    if (!IsValidUserPtr(method)) return 0;
    uintptr_t klass = Core_ReadPtr(method + 0x20);
    if (!IsValidUserPtr(klass)) return 0;
    uintptr_t rgctx = Core_ReadPtr(klass + 0xC0);
    if (!IsValidUserPtr(rgctx)) return 0;
    uintptr_t singletonClass = Core_ReadPtr(rgctx + 0x10);
    if (!IsValidUserPtr(singletonClass)) return 0;
    uintptr_t fields = Core_ReadPtr(singletonClass + 0xB8);
    if (!IsValidUserPtr(fields)) return 0;
    uintptr_t marshaller = Core_ReadPtr(fields);
    if (!IsManagedObjectNamed(marshaller, "CameraMarshaller")) return 0;
    uintptr_t cameras = Core_ReadPtr(marshaller + 0x28);
    if (!IsValidUserPtr(cameras) || Core_ReadInt(cameras + 0x18) < 1) return 0;
    uintptr_t camera = Core_ReadPtr(cameras + 0x20);
    return IsManagedObjectNamed(camera, "MainCamera") ? camera : 0;
}

struct TeleportBridgeRequest {
    uint64_t player;          // +00
    uint64_t steed;           // +08
    uint64_t camera;          // +10
    uint64_t getTransform;    // +18
    uint64_t getPosition;     // +20: Vector3 result, Transform*, MethodInfo*
    uint64_t setPosition;     // +28
    uint64_t getGameObject;   // +30
    uint64_t setTargetInfo;   // +38: validated MainCamera.SetTarget MethodInfo*
    uint64_t runtimeInvoke;   // +40: catches managed camera exceptions
    float targetX;            // +48
    float targetY;            // +4C: zero preserves player Y
    uint64_t kingdom;         // +50: recheck the player before executing
    uint64_t resolverContext; // +58: private resolver cursor, never passed to Unity object APIs
    uint64_t resolveLocation; // +60
    int location;             // +68: DebugTeleportLocation value
    int queryOnly;            // +6C
};
static_assert(sizeof(TeleportBridgeRequest) == 0x70, "Teleport payload must match native_bridge.asm");

EXPORT_API const char* __cdecl Core_GetLastError() {
    static __declspec(thread) char snapshot[256];NativeMessageSnapshot(snapshot,sizeof(snapshot));return snapshot;
}

static uintptr_t g_LandmarkKingdom = 0;
static uintptr_t g_LandmarkPlayer = 0;
static int g_LandmarkLand = -1;
static uintptr_t g_LandmarkBridge = 0;

// Resolve only on a teleport request; never add metadata reads to HUD or maintenance.
static uintptr_t SafeCameraSetTargetInfo(uintptr_t camera) {
    uintptr_t klass = Core_ReadPtr(camera);
    uintptr_t table = Core_ReadPtr(klass + 0x98);
    if (!IsValidUserPtr(klass) || !IsValidUserPtr(table)) return 0;
    uintptr_t found = 0;
    for (int i = 0; i < 1024; ++i) {
        uintptr_t info = Core_ReadPtr(table + i * 8);
        if (!IsValidUserPtr(info) || Core_ReadPtr(info + 0x20) != klass || Core_ReadByte(info + 0x52) != 4) continue;
        char name[32] = {0};
        if (!Core_ReadProcessMem(Core_ReadPtr(info + 0x18), name, sizeof(name)-1) || strcmp(name, "SetTarget")) continue;
        if (Core_ReadPtr(info) != GameAddress(0x00660F80u) || found) return 0;
        found = info;
    }
    return found;
}

static int TeleportMonarch(float targetX, float targetY, int location = 0, float* queryResult = NULL) {
    if (!g_Attached || !g_GameAssemblyBase || !g_hProcess) return 0;
    if (!_finite(targetX) || !_finite(targetY)) {
        SetNativeMessage("Teleport coordinates must be finite");
        return 0;
    }
    uintptr_t managers = GetManagersInst();
    uintptr_t kingdom = IsValidUserPtr(managers) ? Core_ReadPtr(managers + 0x58) : 0;
    uintptr_t player = IsValidUserPtr(kingdom) ? Core_ReadPtr(kingdom + 0x80) : 0;
    uintptr_t camera = GetPrimaryCamera();
    if (!IsManagedObjectNamed(player, "Player") || !camera) {
        SetNativeMessage("Teleport requires a loaded player and MainCamera");
        return 0;
    }
    uintptr_t steed = Core_ReadPtr(player + 0x1B8);
    if (steed && !IsManagedObjectNamed(steed, "Steed")) {
        SetNativeMessage("Teleport mount is not ready");
        return 0;
    }
    if (!IsManagedObjectNamed(camera, "MainCamera")) return 0;
    uintptr_t targetInfo = SafeCameraSetTargetInfo(camera);
    uintptr_t runtimeInvoke = FindRemoteExport(g_GameAssemblyBase, "il2cpp_runtime_invoke");
    if (!targetInfo || !runtimeInvoke) {
        SetNativeMessage("Teleport camera method could not be verified");
        return 0;
    }
    if (!EnsureMainThreadBridge() || !BridgeIsIdle()) return 0;
    if (location) {
        if (location < 1 || location > 33 || location == 16) return -2;
        uintptr_t game = Core_ReadPtr(managers + 0x80);
        int land = IsValidUserPtr(game) ? Core_ReadInt(game + 0x78) : -1;
        if (g_LandmarkBridge != g_pBridge || g_LandmarkKingdom != kingdom ||
            g_LandmarkPlayer != player || g_LandmarkLand != land) {
            // Audited resolver only reads/writes this._lastObjectIndex (+30h); it does
            // not use MonoBehaviour identity or native Component methods on this.
            // Keep an independent, non-GC cursor block for each location category.
            uint8_t cursors[34 * 0x40] = {0};
            if (!Core_WriteProcessMem(g_pBridge + 0x2000, cursors, sizeof(cursors))) return 0;
            g_LandmarkBridge = g_pBridge;
            g_LandmarkKingdom = kingdom;
            g_LandmarkPlayer = player;
            g_LandmarkLand = land;
        }
    }
    TeleportBridgeRequest request = {
        player, steed, camera,
        GameAddress(0x2E239D0u),
        GameAddress(0x2E3C790u),
        GameAddress(0x2E3D2F0u),
        GameAddress(0x2E23850u),
        targetInfo, runtimeInvoke,
        targetX, targetY, kingdom,
        location ? g_pBridge + 0x2000 + location * 0x40 : 0,
        GameAddress(0x00874130u), location, queryResult ? 1 : 0
    };
    if (!Core_WriteProcessMem(g_pBridge + 0x800, &request, sizeof(request))) return 0;
    int status = SubmitBridgeCommand(location ? 6 : 5);
    if (status == -6) SetNativeMessage("Teleport moved player; camera method raised an exception");
    if (status == 1 && queryResult) {
        return Core_ReadProcessMem(g_pBridge + 0x848, queryResult, sizeof(*queryResult)) ? 1 : 0;
    }
    return location ? status : (status == 1 ? 1 : 0);
}

EXPORT_API int __cdecl Core_TeleportMonarch(float targetX, float targetY) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    return TeleportMonarch(targetX, targetY);
}

EXPORT_API int __cdecl Core_ResetMonarchToCampfire() {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    uintptr_t managers = GetManagersInst();
    uintptr_t kingdom = IsValidUserPtr(managers) ? Core_ReadPtr(managers + 0x58) : 0;
    if (!IsValidUserPtr(kingdom)) return 0;
    // Kingdom.get_CampfireWorldPosition returns this float; do not assume campfire X=0.
    float campfireX = 0.0f;
    if (!Core_ReadProcessMem(kingdom + 0x104, &campfireX, sizeof(campfireX)) ||
        !_finite(campfireX) || fabsf(campfireX) > 20000.0f) return 0;
    // Restore the normal monarch/mount standing height; never reuse a stranded Y.
    return TeleportMonarch(campfireX, 0.88f);
}

EXPORT_API int __cdecl Core_QueryLandmark(int location, float* targetX) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!targetX) return 0;
    *targetX = 0.0f;
    return TeleportMonarch(0.0f, 0.88f, location, targetX);
}

EXPORT_API int __cdecl Core_TeleportLandmark(int location) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    return TeleportMonarch(0.0f, 0.88f, location);
}

EXPORT_API int __cdecl Core_LocalizeDebugMenu(int enable) {
    NativeStateGuard nativeStateGuard;
    LocalizationGuard localizationGuard;
    if (!enable)return RestoreOwnedLocalization();
    if (!g_Attached || !g_hProcess) return 0;

    int patchedCount = 0;
    MEMORY_BASIC_INFORMATION mbi;

    uintptr_t scanStart = 0x10000ULL;
    uintptr_t scanEnd = 0x7FFFFFFF0000ULL;
    uintptr_t addr = scanStart;
    SIZE_T totalBytesScanned = 0;
    const SIZE_T MAX_SCAN_BYTES = 512 * 1024 * 1024; // 512MB safety cap

    const SIZE_T CHUNK_SIZE = 512 * 1024; // 512KB buffer
    uint8_t* buf = (uint8_t*)malloc(CHUNK_SIZE + 128);
    if (!buf) return 0;

    // Fast first-byte lookup tables to filter out 99.9% of memory instantly
    uint8_t fastU8[256] = {0};
    uint8_t fastU16[256] = {0};
    for (int t = 0; t < NUM_LOC_ITEMS; t++) {
        const LocItem* item = &g_LocItems[t];
        if (enable) {
            fastU8[item->en_u8[0]] = 1;
            fastU16[(uint8_t)item->en_u16[0]] = 1;
        } else {
            fastU8[item->zh_u8[0]] = 1;
            fastU16[(uint8_t)item->zh_u16[0]] = 1;
        }
    }

    while (addr < scanEnd && totalBytesScanned < MAX_SCAN_BYTES && VirtualQueryEx(g_hProcess, (LPCVOID)addr, &mbi, sizeof(mbi))) {
        if (mbi.State == MEM_COMMIT &&
            (mbi.Protect & (PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READWRITE)) &&
            !(mbi.Protect & PAGE_GUARD)) {

            SIZE_T regionSize = mbi.RegionSize;
            uintptr_t base = (uintptr_t)mbi.BaseAddress;

            for (SIZE_T offset = 0; offset < regionSize && totalBytesScanned < MAX_SCAN_BYTES; offset += CHUNK_SIZE) {
                SIZE_T toRead = min(CHUNK_SIZE + 64, regionSize - offset);
                SIZE_T bytesRead = 0;
                totalBytesScanned += toRead;

                if (ReadProcessMemory(g_hProcess, (LPCVOID)(base + offset), buf, toRead, &bytesRead) && bytesRead >= 16) {
                    for (SIZE_T p = 0; p + 8 <= bytesRead; p++) {
                        // 1. Check for serialized UTF-8: [len (uint32_t)][string]
                        uint32_t len = *(uint32_t*)(buf + p);
                        if (len >= 4 && len <= 36 && p + 4 + len <= bytesRead) {
                            uint8_t firstB = buf[p + 4];
                            if (fastU8[firstB]) {
                                for (int t = 0; t < NUM_LOC_ITEMS; t++) {
                                    const LocItem* item = &g_LocItems[t];
                                    if (enable) {
                                        if (item->en_u8_len == len && memcmp(buf + p + 4, item->en_u8, len) == 0) {
                                            uint8_t repBuf[48];
                                            // Keep the next serialized field at exactly the
                                            // same aligned address, without truncating UTF-8.
                                            uint32_t newLen=max(item->zh_u8_len,item->u8_total_len-3);
                                            *(uint32_t*)repBuf = newLen;
                                            memset(repBuf+4,0,item->u8_total_len);
                                            memset(repBuf+4,' ',newLen);
                                            memcpy(repBuf+4,item->zh_u8,item->zh_u8_len);
                                            SIZE_T writeLen = 4 + item->u8_total_len;
                                            uintptr_t targetAddr = base + offset + p;
                                            if (p+writeLen<=bytesRead && WriteOwnedLocalization(targetAddr,buf+p,repBuf,writeLen)) {
                                                memcpy(buf + p, repBuf, writeLen);
                                                patchedCount++;
                                            }
                                            break;
                                        }
                                    }
                                }
                            }
                        }

                        // 2. Check for IL2CPP C# System.String UTF-16: [int32_t len][wchar_t string]
                        int32_t charLen = *(int32_t*)(buf + p);
                        if (charLen >= 4 && charLen <= 32 && p + 4 + charLen * sizeof(wchar_t) <= bytesRead) {
                            uint8_t firstW = buf[p + 4];
                            if (fastU16[firstW]) {
                                for (int t = 0; t < NUM_LOC_ITEMS; t++) {
                                    const LocItem* item = &g_LocItems[t];
                                    if (enable) {
                                        if (item->en_u16_chars == charLen && memcmp(buf + p + 4, item->en_u16, charLen * sizeof(wchar_t)) == 0) {
                                            uint8_t repU16[72];
                                            SIZE_T patU16Len = 4 + item->en_u16_chars * sizeof(wchar_t);
                                            memset(repU16, 0, patU16Len);
                                            *(int32_t*)repU16 = item->zh_u16_chars;
                                            memcpy(repU16 + 4, item->zh_u16, item->zh_u16_chars * sizeof(wchar_t));
                                            uintptr_t targetAddr = base + offset + p;
                                            if (p+patU16Len<=bytesRead && item->zh_u16_chars<=item->en_u16_chars && WriteOwnedLocalization(targetAddr,buf+p,repU16,patU16Len)) {
                                                memcpy(buf + p, repU16, patU16Len);
                                                patchedCount++;
                                            }
                                            break;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        addr = (uintptr_t)mbi.BaseAddress + mbi.RegionSize;
    }

    free(buf);
    return patchedCount;
}

EXPORT_API void __cdecl Core_GetStatus(char* outBuf, int maxLen) {
    if (!outBuf || maxLen <= 0) return;
    char lastMessage[256];NativeMessageSnapshot(lastMessage,sizeof(lastMessage));
    int patchedCount = 0;
    int resolvedCount = 0;
    char unres[64] = "";
    int ulen = 0;
    for (int i = 0; i < NUM_SIGNATURE_ITEMS; i++) {
        if (g_Hooks[i].target_address) {
            resolvedCount++;
        } else if (ulen < 50) {
            ulen += snprintf(unres + ulen, sizeof(unres) - ulen, "%d ", i);
        }
        if (g_Hooks[i].is_patched) patchedCount++;
    }
    snprintf(outBuf, maxLen, "Attached=%d, Resolved=%d/%d, Patched=%d, Unresolved=[%s], LastMsg=%s",
             g_Attached, resolvedCount, NUM_SIGNATURE_ITEMS, patchedCount, unres, lastMessage);
}

// Process-only reset: no old addresses are read or written in the new process.
static void ResetProcessCaches() {
    ResetGame251Switches();
    g_WalletGrantRemote=0;
    g_GemDropSite=0;
    g_ManagersInstancePtr = g_WallClassPtr = g_WalletGate = 0;
    g_OverflowCallSite=0;memset(g_OverflowOriginalCall,0,sizeof(g_OverflowOriginalCall));
    g_CapacityRemote = 0; g_CapacityInstalled = false;
    for(auto& credit:g_CapacityReturns)credit={};
    AcquireSRWLockExclusive(&g_CitizenLock);
    g_CitizenProtectionCount = 0;
    ReleaseSRWLockExclusive(&g_CitizenLock);
    AcquireSRWLockExclusive(&g_NpcSpeedLock);
    g_NpcPublished = {}; g_NpcPublishedRemote = 0;
    ReleaseSRWLockExclusive(&g_NpcSpeedLock);
    memset(g_CheatEnabled, 0, sizeof(g_CheatEnabled));
    memset(g_RequestedScene, 0, sizeof(g_RequestedScene));
    g_MonarchSpeedMultiplier = g_NpcSpeedMultiplier = g_SpeedMultiplier = 1.0f;
}
EXPORT_API int __cdecl Core_IsProcessAlive() {
    DWORD exitCode = 0;
    return g_hProcess && GetExitCodeProcess(g_hProcess, &exitCode) && exitCode == STILL_ACTIVE;
}
