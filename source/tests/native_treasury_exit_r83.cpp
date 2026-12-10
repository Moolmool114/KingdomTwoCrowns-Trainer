#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include "../native_bridge_generated.h"
#define API extern "C" __declspec(dllexport)
static void put(void* base,int at,uint64_t value) {memcpy((char*)base+at,&value,8);}
API int __cdecl ProbeTreasury(int mode,int coins,int gems,int bank,int target,int bad,int64_t* result) {
    auto code=(uint8_t*)VirtualAlloc(nullptr,0x4000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
    if(!code)return -99;
    memcpy(code+0x80,s_MainThreadStubTemplate,sizeof(s_MainThreadStubTemplate));
    alignas(8) uint8_t banker[0xC0]={},wallet[0x100]={},amounts[0x40]={},map[0x40]={},entries[0x80]={},owner[0x300]={},kingdom[0x200]={};
    put(banker,0x10,101);memcpy(banker+0xB0,&bank,4);
    put(wallet,0x10,201);put(wallet,0x60,(uintptr_t)amounts);put(wallet,0x78,(uintptr_t)owner);
    put(amounts,0x30,(uintptr_t)map);put(map,0x18,(uintptr_t)entries);put(owner,0x10,301);
    put(owner,0x98,(uintptr_t)wallet);put(owner,0xF0,(uintptr_t)wallet);
    memcpy(entries+0x2C,&coins,4);put(entries,0x38,1);memcpy(entries+0x3C,&gems,4);
    put(kingdom,0x1C0,(uintptr_t)banker);put(code,0x1808,(uintptr_t)kingdom);put(code,0x1818,(uintptr_t)owner);
    uint64_t payload[10]={(uintptr_t)banker,101,(uintptr_t)wallet,201,(uintptr_t)map,(uintptr_t)entries,(uintptr_t)entries+0x20,(uintptr_t)owner,301,(uint32_t)mode|((uint64_t)(uint32_t)target<<32)};
    if(bad==1)put(code,0x1818,(uintptr_t)wallet);
    if(bad==2)payload[1]=102;
    if(bad==3)put(owner,0xF0,(uintptr_t)banker);
    if(bad==4)entries[0x28]=1;
    memcpy(code+0x1000,payload,sizeof(payload));FlushInstructionCache(GetCurrentProcess(),code,0x1000);
    int status=((int(*)())(code+0x900))();int current=0,stored=0,leftGems=0;
    memcpy(&current,entries+0x2C,4);memcpy(&stored,banker+0xB0,4);memcpy(&leftGems,entries+0x3C,4);
    result[0]=current;result[1]=stored;result[2]=leftGems;result[3]=*(uint64_t*)(code+0x68);
    VirtualFree(code,0,MEM_RELEASE);return status;
}
