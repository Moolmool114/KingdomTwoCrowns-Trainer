// Only included after bridge helpers. Uses the existing serialized main-thread bridge.
#pragma once
#include "game_native_contracts_generated.h"
#include "remote_commerce_generated.h"
static uint64_t g_CommerceSequence=0;
static uint64_t g_CommerceToken=0;
static_assert(0x2900+0x140<=0x3000,"Commerce payload overlaps code");
static_assert(0x3000+sizeof(s_RemoteCommerceTemplate)<=0x4000,"Commerce code exceeds bridge");

// receipt: token, signed status, signed before, signed after, stage, free mode.
EXPORT_API int __cdecl Core_GetRemoteCommerceResult(uint64_t token,uint64_t* receipt) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!receipt || !g_Attached || !g_pBridge || token!=g_CommerceToken) return -3;
    uint8_t data[0x140]={};
    if (!Core_ReadProcessMem(g_pBridge+0x2900,data,sizeof(data))) return -3;
    int status=*(int*)(data+0xD4);
    if (!status && !Core_ReadInt(g_pBridge+0x04) && !Core_ReadInt(g_pBridge+0x14)) {
        int bridgeResult=Core_ReadInt(g_pBridge+0x08);
        status=bridgeResult<0 ? bridgeResult : -30; // queued timeout canceled, no new submission.
    }
    receipt[0]=token;receipt[1]=(uint64_t)(int64_t)status;
    receipt[2]=(uint64_t)(int64_t)*(int*)(data+0xC8);
    receipt[3]=(uint64_t)(int64_t)*(int*)(data+0xCC);
    receipt[4]=*(unsigned*)(data+0xD0);receipt[5]=*(unsigned*)(data+0xB0)&1;
    return status;
}

EXPORT_API int __cdecl Core_RemoteCommerce(const uint64_t* input,uint64_t* receipt) {
    NativeStateGuard nativeStateGuard;
    BridgeGuard guard;
    if (!input || !receipt || !g_Attached || !g_hProcess || !g_GameAssemblyBase) return -3;
    uint64_t data[40]={};memcpy(data,input,24*8);
    unsigned kind=(unsigned)data[21];
    if (kind<1 || kind>4 || data[20]<1 || data[20]>1024) return -2;
    for (int i=0;i<10;++i) if (!IsValidUserPtr(data[i])) return -3;
    for (int i : {11,13,17,18,19}) if (!IsValidUserPtr(data[i])) return -3;
    if (kind!=1) for (int i : {10,12,14,15}) if (!IsValidUserPtr(data[i])) return -3;
    if (Core_ReadPtr(data[0]+0x10)!=data[1] || Core_ReadPtr(data[0]+0xF0)!=data[2] ||
        Core_ReadPtr(data[2]+0x10)!=data[3] || Core_ReadPtr(data[4]+0x10)!=data[5]) return -3;
    if (!Core_ReadByte(data[0]+0x220)) return -3;
    if (data[6]<g_GameAssemblyBase || data[6]>=g_GameAssemblyBase+g_GameAssemblySize ||
        data[17]!=GameAddress(kWorldAuthRva)) return -2;
    const uint8_t* worldAuth = IsGame255() ? kGame255WorldAuthPrefix : IsGame254() ? kGame254WorldAuthPrefix : IsGame253Exact() ? kGame253WorldAuthPrefix : IsGame252() ? kGame252WorldAuthPrefix : g_GameBindingLayout == kGame251FullLayout ? kGame251WorldAuthPrefix
        : (g_GameBindingLayout == 1 ? kRelocatedWorldAuthPrefix : kWorldAuthPrefix);
    const size_t worldAuthLen = g_GameBindingLayout == kGame251FullLayout ? sizeof(kGame251WorldAuthPrefix)
        : sizeof(kWorldAuthPrefix);
    uint8_t actual[sizeof(kGame251WorldAuthPrefix)]={};
    if (!Core_ReadProcessMem(data[17],actual,worldAuthLen) || memcmp(actual,worldAuth,worldAuthLen)) return -2;
    if (data[18]!=data[0]+kPlayerPayStateOffset || data[19]!=data[0]+kCompletingPayableOffset) return -2;
    if (kind!=1 && (data[14]!=data[4]+0x20 || data[15]!=data[4]+0xA0)) return -2;
    data[22]=g_CheatEnabled[2] ? 1 : 0; // A request cannot invent free-money status.
    data[23]=0;
    if (!EnsureMainThreadBridge() || !BridgeIsIdle()) return 0;
    if (!Core_WriteProcessMem(g_pBridge+0x3000,s_RemoteCommerceTemplate,sizeof(s_RemoteCommerceTemplate)) ||
        !Core_WriteProcessMem(g_pBridge+0x2900,data,sizeof(data))) return 0;
    FlushInstructionCache(g_hProcess,(LPCVOID)(g_pBridge+0x3000),sizeof(s_RemoteCommerceTemplate));
    g_CommerceToken=++g_CommerceSequence;
    uint64_t code=g_pBridge+0x3000,payload=g_pBridge+0x2900,empty=0;
    if (!Core_WriteProcessMem(g_pBridge+0x48,&code,8) || !Core_WriteProcessMem(g_pBridge+0x50,&payload,8) ||
        !Core_WriteProcessMem(g_pBridge+0x60,&empty,8) || !Core_WriteInt(g_pBridge+0x58,1)) return 0;
    int submitted=SubmitBridgeCommand(4);
    // Inline receipt read; BridgeGuard is not recursive.
    uint8_t result[0x140]={};
    if (!Core_ReadProcessMem(g_pBridge+0x2900,result,sizeof(result))) return -3;
    int status=*(int*)(result+0xD4);
    if (!status && submitted<0) status=submitted;
    if (!status && !Core_ReadInt(g_pBridge+0x04) && !Core_ReadInt(g_pBridge+0x14)) status=-30;
    receipt[0]=g_CommerceToken;receipt[1]=(uint64_t)(int64_t)status;
    receipt[2]=(uint64_t)(int64_t)*(int*)(result+0xC8);receipt[3]=(uint64_t)(int64_t)*(int*)(result+0xCC);
    receipt[4]=*(unsigned*)(result+0xD0);receipt[5]=*(unsigned*)(result+0xB0)&1;
    return status;
}
