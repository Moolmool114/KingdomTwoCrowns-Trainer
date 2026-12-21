// Included inside trainer_core.cpp after wallet_gems.h. All execution below is
// external-process control; the observer itself is self-contained remote ASM.
#pragma once
#include <limits.h>

struct BattleObserverMethod { uint32_t rva, length; uint8_t sha256[32]; };
struct BattleObserverDescriptor { uint16_t saved, member; };
struct BattleObserverTapSpec {
    uint32_t rva, length; uint8_t original[16]; uint32_t kind;
    BattleObserverDescriptor actor, other, source;
    int16_t amountRegister; uint32_t flags; int16_t currencyRegister;
    int16_t ripDisplacement, ripEnd; uint32_t ripTarget;
    int16_t callbackSaved;
};
#pragma pack(push,1)
struct BattleObserverConfig {
    uint64_t ring; uint32_t kind;
    BattleObserverDescriptor actor, other, source;
    uint16_t amountRegister, captureStackOffset; int32_t amount;
    uint32_t flags; int16_t currencyRegister, callbackSaved;
    uint8_t damageUsesStack, reserved[7];
    uint64_t captureReturn;
};
struct BattleObserverEvent {
    uint64_t sequence, epoch, causeHit, ticks;
    uint64_t actor, actorNative, actorClass, other, otherNative, otherClass, sourceNative;
    uint32_t kind; int32_t amount; uint32_t flags, thread;
    char actorName[48], otherName[48], sourceName[48]; float x,y;
};
struct BattleObserverHeader {
    uint32_t enabled, schema; uint64_t epoch, head, lost;
    uint32_t lock, active, capacity, eventSize;
};
#pragma pack(pop)
static_assert(sizeof(BattleObserverConfig)==56,"Observer config ABI");
static_assert(offsetof(BattleObserverConfig,callbackSaved)==38 &&
              offsetof(BattleObserverConfig,damageUsesStack)==40,"Observer stack config ABI");
static_assert(sizeof(BattleObserverEvent)==256,"Observer event ABI");
static_assert(sizeof(BattleObserverHeader)==48,"Observer header ABI");
#include "battle_observer_gate_generated.h"
#include "battle_observer_contracts_generated.h"
#include "battle_observer_game250_digests.h"
struct BattleObserverContract {
    const BattleObserverMethod* methods;
    size_t methodCount;
    const BattleObserverTapSpec* taps;
    size_t tapCount;
    uint32_t captureReturnRva;
    uint16_t captureStackOffset;
    bool damageUsesStack;
};
static BattleObserverContract BattleContract() {
    if(IsGame255()) {
        return {Game255BattleObserver::s_BattleObserverMethods, _countof(Game255BattleObserver::s_BattleObserverMethods),
                Game255BattleObserver::s_BattleObserverTapSpecs, _countof(Game255BattleObserver::s_BattleObserverTapSpecs),
                Game255BattleObserver::kBattleCaptureReturnRva, Game255BattleObserver::kBattleCaptureStackOffset,
                Game255BattleObserver::kBattleDamageUsesStack};
    }
    if(IsGame254()) {
        return {Game254BattleObserver::s_BattleObserverMethods, _countof(Game254BattleObserver::s_BattleObserverMethods),
                Game254BattleObserver::s_BattleObserverTapSpecs, _countof(Game254BattleObserver::s_BattleObserverTapSpecs),
                Game254BattleObserver::kBattleCaptureReturnRva, Game254BattleObserver::kBattleCaptureStackOffset,
                Game254BattleObserver::kBattleDamageUsesStack};
    }
    if(IsGame253()) {
        return {Game253BattleObserver::s_BattleObserverMethods, _countof(Game253BattleObserver::s_BattleObserverMethods),
                Game253BattleObserver::s_BattleObserverTapSpecs, _countof(Game253BattleObserver::s_BattleObserverTapSpecs),
                Game253BattleObserver::kBattleCaptureReturnRva, Game253BattleObserver::kBattleCaptureStackOffset,
                Game253BattleObserver::kBattleDamageUsesStack};
    }
    if(IsGame252()) {
        return {Game252BattleObserver::s_BattleObserverMethods, _countof(Game252BattleObserver::s_BattleObserverMethods),
                Game252BattleObserver::s_BattleObserverTapSpecs, _countof(Game252BattleObserver::s_BattleObserverTapSpecs),
                Game252BattleObserver::kBattleCaptureReturnRva, Game252BattleObserver::kBattleCaptureStackOffset,
                Game252BattleObserver::kBattleDamageUsesStack};
    }
    if(g_GameBindingLayout==1) {
        return {RelocatedBattleObserver::s_BattleObserverMethods, _countof(RelocatedBattleObserver::s_BattleObserverMethods),
                RelocatedBattleObserver::s_BattleObserverTapSpecs, _countof(RelocatedBattleObserver::s_BattleObserverTapSpecs),
                RelocatedBattleObserver::kBattleCaptureReturnRva, RelocatedBattleObserver::kBattleCaptureStackOffset,
                RelocatedBattleObserver::kBattleDamageUsesStack};
    }
    return {s_BattleObserverMethods, _countof(s_BattleObserverMethods), s_BattleObserverTapSpecs,
            _countof(s_BattleObserverTapSpecs), kBattleCaptureReturnRva, kBattleCaptureStackOffset, kBattleDamageUsesStack};
}

static const size_t kBattleObserverBlockSize=0xA0000;
static const uint32_t kBattleObserverCapacity=2048;
static const size_t kBattleObserverMaxTaps=16;
static_assert(_countof(s_BattleObserverTapSpecs)<=kBattleObserverMaxTaps &&
              _countof(RelocatedBattleObserver::s_BattleObserverTapSpecs)<=kBattleObserverMaxTaps &&
              _countof(Game255BattleObserver::s_BattleObserverTapSpecs)<=kBattleObserverMaxTaps &&
              _countof(Game254BattleObserver::s_BattleObserverTapSpecs)<=kBattleObserverMaxTaps &&
              _countof(Game253BattleObserver::s_BattleObserverTapSpecs)<=kBattleObserverMaxTaps &&
              _countof(Game252BattleObserver::s_BattleObserverTapSpecs)<=kBattleObserverMaxTaps,
              "Observer gate pages exceed code region");
struct BattleObserverTap { uintptr_t target; uint8_t jump[16]; bool installed; };
static BattleObserverTap g_BattleObserverTaps[kBattleObserverMaxTaps] = {};
static uintptr_t g_BattleObserverBlock=0;
static DWORD g_BattleObserverPid=0;
static uint64_t g_BattleObserverEpoch=0, g_BattleObserverCursor=0, g_BattleObserverOverruns=0;
static uint64_t g_BattleObserverProcessCreation=0;
static bool g_BattleObserverEnabled=false;
static int g_BattleObserverStatus=0;
static SRWLOCK g_BattleObserverLock=SRWLOCK_INIT;
struct BattleObserverGuard {
    BattleObserverGuard(){AcquireSRWLockExclusive(&g_BattleObserverLock);}
    ~BattleObserverGuard(){ReleaseSRWLockExclusive(&g_BattleObserverLock);}
};

// Do not reuse the HUD's per-scan read cache for live ring publication fields.
static bool BattleObserverRead(uintptr_t at,void* data,size_t size) {
    SIZE_T got=0;
    return g_hProcess && ReadProcessMemory(g_hProcess,(LPCVOID)at,data,size,&got) && got==size;
}
static bool BattleObserverWrite(uintptr_t at,const void* data,size_t size) {
    SIZE_T wrote=0;
    return g_hProcess && WriteProcessMemory(g_hProcess,(LPVOID)at,data,size,&wrote) && wrote==size;
}
static uintptr_t BattleObserverRing(){return g_BattleObserverBlock+0x10000;}
static void BattleObserverJump(uint8_t* data,size_t size,uintptr_t at,uintptr_t target) {
    memset(data,0x90,size);data[0]=0xE9;
    int32_t delta=(int32_t)(target-at-5);memcpy(data+1,&delta,4);
}
static bool BattleObserverProtectWrite(uintptr_t at,const void* data,size_t size) {
    DWORD previous=0,ignored=0;
    if(!VirtualProtectEx(g_hProcess,(LPVOID)at,size,PAGE_EXECUTE_READWRITE,&previous))return false;
    bool ok=BattleObserverWrite(at,data,size);
    VirtualProtectEx(g_hProcess,(LPVOID)at,size,previous,&ignored);
    FlushInstructionCache(g_hProcess,(LPCVOID)at,size);return ok;
}

// Pause only while applying/removing the complete instruction spans. The game
// never runs with a partially written branch. Thread contexts are not modified.
struct BattleObserverThreads {
    std::vector<HANDLE> handles; bool valid;
    BattleObserverThreads():valid(false) {
        HANDLE snapshot=CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD,0);
        if(snapshot==INVALID_HANDLE_VALUE)return;
        THREADENTRY32 entry={};entry.dwSize=sizeof(entry);bool ok=true;
        if(Thread32First(snapshot,&entry))do {
            if(entry.th32OwnerProcessID!=g_TargetPid)continue;
            HANDLE thread=OpenThread(THREAD_SUSPEND_RESUME|THREAD_GET_CONTEXT|THREAD_QUERY_INFORMATION,FALSE,entry.th32ThreadID);
            if(!thread){ok=false;break;}
            if(SuspendThread(thread)==(DWORD)-1){CloseHandle(thread);ok=false;break;}
            handles.push_back(thread);
        }while(Thread32Next(snapshot,&entry));
        CloseHandle(snapshot);valid=ok&&!handles.empty();
    }
    bool clearTapSpans(bool includeGates=false) {
        if(!valid)return false;
        const auto contract=BattleContract();
        for(size_t i=0;i<handles.size();++i){
            CONTEXT context={};context.ContextFlags=CONTEXT_CONTROL;
            if(!GetThreadContext(handles[i],&context))return false;
            if(includeGates && g_BattleObserverBlock && context.Rip>=g_BattleObserverBlock &&
                context.Rip<g_BattleObserverBlock+0x10000)return false;
            for(size_t j=0;j<contract.tapCount;++j){
                const auto& spec = contract.taps[j];
                uintptr_t at=g_GameAssemblyBase+spec.rva;
                if(context.Rip>at && context.Rip<at+spec.length)return false;
            }
        }return true;
    }
    ~BattleObserverThreads(){for(size_t i=0;i<handles.size();++i){ResumeThread(handles[i]);CloseHandle(handles[i]);}}
};

static bool BattleObserverOwnHookBytes(int id,uint8_t* expected,size_t length) {
    HookResolved& h=g_Hooks[id];
    if(h.orig_len<=0 || (size_t)h.orig_len!=length || length>64)return false;
    memcpy(expected,h.orig_bytes,length);
    if(!h.is_patched)return true;
    if(id==25 && g_WalletGate){BattleObserverJump(expected,length,h.target_address,g_WalletGate+0x340);return true;}
    if(id==33 && g_PickupGate){BattleObserverJump(expected,5,h.target_address,g_PickupGate+0x500);return true;}
    if(h.patch_len<=0 || h.patch_len>h.orig_len)return false;
    memcpy(expected,h.patch_bytes,h.patch_len);return true;
}
static bool BattleObserverVerifyMethods() {
    const auto contract = BattleContract();
    static_assert(_countof(kGame250BattleObserverDigests) == _countof(RelocatedBattleObserver::s_BattleObserverMethods),
                  "Observer digest table is incomplete");
    bool matchesReference = true;
    bool matchesGame250 = g_GameBindingLayout == 1;
    for (size_t mi = 0; mi < contract.methodCount; ++mi) {
        const BattleObserverMethod& method = contract.methods[mi];
        if(method.rva>g_GameAssemblySize || method.length>g_GameAssemblySize-method.rva)return false;
        uintptr_t start=g_GameAssemblyBase+method.rva;
        std::vector<uint8_t> bytes(method.length);
        if(!BattleObserverRead(start,bytes.data(),bytes.size()))return false;
        // Normalize only byte-exact patches currently owned by this core.
        for(int hi=0;hi<NUM_SIGNATURE_ITEMS;++hi){
            HookResolved& h=g_Hooks[hi];
            if(h.target_address<start || h.target_address>=start+method.length || h.orig_len<=0)continue;
            if(h.orig_len>64 || h.target_address+h.orig_len>start+method.length)return false;
            size_t offset=h.target_address-start;uint8_t expected[64]={};
            if(!BattleObserverOwnHookBytes(hi,expected,h.orig_len))return false;
            if(memcmp(bytes.data()+offset,expected,h.orig_len))return false;
            memcpy(bytes.data()+offset,h.orig_bytes,h.orig_len);
        }
        if(g_GemDropSite>=start && g_GemDropSite+8<=start+method.length){
            size_t offset=g_GemDropSite-start;
            if(memcmp(bytes.data()+offset,g_GemDropPatch,8))return false;
            memcpy(bytes.data()+offset,s_GemDropOriginal,8);
        }
        SHA256_CTX context;uint8_t digest[32];sha256_init(&context);
        sha256_update(&context,bytes.data(),bytes.size());sha256_final(&context,digest);
        matchesReference = matchesReference && memcmp(digest, method.sha256, sizeof(digest)) == 0;
        matchesGame250 = matchesGame250 && memcmp(digest, kGame250BattleObserverDigests[mi], sizeof(digest)) == 0;
        if (!matchesReference && !matchesGame250) return false;
    }return true;
}

static void BattleObserverForgetProcess() {
    // Called only on a process identity change or after the old process exited.
    // No old remote address is accessed, and no potentially executing page freed.
    g_BattleObserverBlock=0;g_BattleObserverPid=0;g_BattleObserverEpoch=0;
    g_BattleObserverProcessCreation=0;
    g_BattleObserverCursor=g_BattleObserverOverruns=0;g_BattleObserverEnabled=false;
    memset(g_BattleObserverTaps,0,sizeof(g_BattleObserverTaps));g_BattleObserverStatus=0;
}
static bool BattleObserverStopLocked() {
    g_BattleObserverEnabled=false;
    if(!g_BattleObserverBlock || g_BattleObserverPid!=g_TargetPid)return true;
    uint32_t disabled=0;bool ok=BattleObserverWrite(BattleObserverRing(),&disabled,4);
    const auto contract=BattleContract();
    {
        BattleObserverThreads threads;
        if(!threads.valid || !threads.clearTapSpans())return false;
        for(size_t i=0;i<contract.tapCount;++i){
            BattleObserverTap& tap=g_BattleObserverTaps[i];if(!tap.installed)continue;
            const BattleObserverTapSpec& spec=contract.taps[i];uint8_t observed[16]={};
            if(!BattleObserverRead(tap.target,observed,spec.length)){ok=false;continue;}
            if(!memcmp(observed,tap.jump,spec.length)){
                if(!BattleObserverProtectWrite(tap.target,spec.original,spec.length)){ok=false;continue;}
            }else if(memcmp(observed,spec.original,spec.length)){
                // A later mod owns the site. Never overwrite its bytes.
                ok=false;
            }
            tap.installed=false;
        }
    }
    // Existing calls retain their remote pages until process exit. Wait only to
    // permit a new scope to reuse the same block; Stop itself never frees pages.
    for(int retry=0;retry<30;++retry){
        uint32_t active=0;
        if(!BattleObserverRead(BattleObserverRing()+36,&active,4))return false;
        if(!active)return ok;
        Sleep(1);
    }return false;
}
static int CoreBattleObserverStop() {
    BattleObserverGuard guard;bool ok=BattleObserverStopLocked();
    g_BattleObserverEpoch=0;g_BattleObserverCursor=g_BattleObserverOverruns=0;
    g_BattleObserverStatus=ok?0:-5;return ok?1:0;
}
static uint64_t BattleObserverCreation(HANDLE process) {
    FILETIME creation={},exit={},kernel={},user={};
    if(!process || !GetProcessTimes(process,&creation,&exit,&kernel,&user))return 0;
    return ((uint64_t)creation.dwHighDateTime<<32)|creation.dwLowDateTime;
}
// Call before Core_Attach closes its previous process handle. Detach keeps the
// one block cached; reopening the same live process reuses it. PID reuse does not.
static bool CoreBattleObserverPrepareAttach(DWORD nextPid) {
    BattleObserverGuard guard;
    if(g_BattleObserverBlock && g_hProcess && g_BattleObserverPid==g_TargetPid){
        DWORD exit=0;
        if(GetExitCodeProcess(g_hProcess,&exit) && exit==STILL_ACTIVE && !BattleObserverStopLocked())return false;
    }
    HANDLE incoming=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,nextPid);
    uint64_t creation=BattleObserverCreation(incoming);if(incoming)CloseHandle(incoming);
    if(g_BattleObserverBlock && (g_BattleObserverPid!=nextPid || !creation || creation!=g_BattleObserverProcessCreation))
        BattleObserverForgetProcess();
    return true;
}

static bool BattleObserverAllocate() {
    if(g_BattleObserverBlock)return g_BattleObserverPid==g_TargetPid;
    uintptr_t aligned=g_GameAssemblyBase&~uintptr_t(0xFFFF);
    for(int i=1;i<120 && !g_BattleObserverBlock;++i){
        uintptr_t distance=(uintptr_t)i*0x1000000;
        for(int side=0;side<2 && !g_BattleObserverBlock;++side){
            if(side && aligned<=distance)continue;
            uintptr_t at=side?aligned-distance:aligned+distance;
            if(at<0x10000 || at+0x10000<at)continue;
            g_BattleObserverBlock=(uintptr_t)VirtualAllocEx(g_hProcess,(LPVOID)at,kBattleObserverBlockSize,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);
        }
    }
    if(!g_BattleObserverBlock)return false;
    g_BattleObserverPid=g_TargetPid;g_BattleObserverProcessCreation=BattleObserverCreation(g_hProcess);return true;
}
static bool BattleObserverBuildGates() {
    DWORD previous=0,ignored=0;
    if(!VirtualProtectEx(g_hProcess,(LPVOID)g_BattleObserverBlock,0x10000,PAGE_READWRITE,&previous))return false;
    bool ok=true;
    const auto contract=BattleContract();
    for(size_t i=0;i<contract.tapCount;++i){
        const BattleObserverTapSpec& spec=contract.taps[i];
        uintptr_t start=g_BattleObserverBlock+0x1000*i,configAt=start+0xD00,replayAt=start+0xF00;
        std::vector<uint8_t> code(s_BattleObserverTemplate,s_BattleObserverTemplate+sizeof(s_BattleObserverTemplate));
        const uint64_t configMarker=0x1111222233334444ULL,replayMarker=0x5555666677778888ULL;
        int replaced=0;
        for(size_t j=0;j+8<=code.size();++j){
            uint64_t value=0;memcpy(&value,code.data()+j,8);
            if(value==configMarker){memcpy(code.data()+j,&configAt,8);++replaced;}
            if(value==replayMarker){memcpy(code.data()+j,&replayAt,8);++replaced;}
        }
        if(replaced!=2){ok=false;break;}
        BattleObserverConfig config={};config.ring=BattleObserverRing();config.kind=spec.kind;
        config.actor=spec.actor;config.other=spec.other;config.source=spec.source;
        config.amountRegister=(uint16_t)spec.amountRegister;config.amount=1;
        config.flags=spec.flags;config.currencyRegister=spec.currencyRegister;
        config.captureStackOffset=contract.captureStackOffset;
        config.captureReturn=g_GameAssemblyBase+contract.captureReturnRva;
        config.callbackSaved=spec.callbackSaved;
        config.damageUsesStack=contract.damageUsesStack;
        uint8_t replay[32]={};memcpy(replay,spec.original,spec.length);
        if(spec.ripDisplacement>=0){
            int64_t delta=(int64_t)(g_GameAssemblyBase+spec.ripTarget)-(int64_t)(replayAt+spec.ripEnd);
            if(delta<INT_MIN || delta>INT_MAX){ok=false;break;}
            int32_t displacement=(int32_t)delta;memcpy(replay+spec.ripDisplacement,&displacement,4);
        }
        replay[spec.length]=0xFF;replay[spec.length+1]=0x25;
        uint64_t back=g_GameAssemblyBase+spec.rva+spec.length;memcpy(replay+spec.length+6,&back,8);
        if(!BattleObserverWrite(start,code.data(),code.size()) || !BattleObserverWrite(configAt,&config,sizeof(config)) ||
           !BattleObserverWrite(replayAt,replay,spec.length+14)){ok=false;break;}
        BattleObserverTap& tap=g_BattleObserverTaps[i];tap.target=g_GameAssemblyBase+spec.rva;
        BattleObserverJump(tap.jump,spec.length,tap.target,start);
    }
    if(!VirtualProtectEx(g_hProcess,(LPVOID)g_BattleObserverBlock,0x10000,PAGE_EXECUTE_READ,&ignored))ok=false;
    FlushInstructionCache(g_hProcess,(LPCVOID)g_BattleObserverBlock,0x10000);return ok;
}

EXPORT_API int __cdecl Core_BattleObserverConfigure(int enabled,uint64_t epoch) { NativeStateGuard nativeStateGuard;
    BattleObserverGuard guard;
    if(!enabled){bool ok=BattleObserverStopLocked();g_BattleObserverEpoch=0;g_BattleObserverStatus=ok?0:-5;return ok?1:0;}
    if(!epoch || !g_Attached || !g_hProcess || !g_TargetPid ||
       (!IsGame255() && !IsGame254() && !IsGame253() && !IsGame252() && (g_GameBindingLayout==kGame251HudLayout || g_GameBindingLayout==kGame251FullLayout))){
        g_BattleObserverStatus=-1;return 0;
    }
    if(g_BattleObserverEnabled && g_BattleObserverEpoch==epoch && g_BattleObserverPid==g_TargetPid)return 1;
    if(g_BattleObserverPid && g_BattleObserverPid!=g_TargetPid)BattleObserverForgetProcess();
    if(g_BattleObserverBlock && !BattleObserverStopLocked()){g_BattleObserverStatus=-5;return 0;}
    if(!BattleObserverVerifyMethods()){g_BattleObserverStatus=-2;return 0;}
    if(!BattleObserverAllocate()){g_BattleObserverStatus=-3;return 0;}
    BattleObserverHeader header={};header.schema=1;header.epoch=epoch;
    header.capacity=kBattleObserverCapacity;header.eventSize=sizeof(BattleObserverEvent);
    uint8_t tls[64*512]={};
    bool ok=true;
    const auto contract=BattleContract();
    {
        BattleObserverThreads threads;
        if(!threads.valid || !threads.clearTapSpans(true) || !BattleObserverVerifyMethods()){g_BattleObserverStatus=-4;return 0;}
        // No prior gate frame can resume while its instructions or epoch data
        // are rebuilt. Stop retains pages; this check governs their reuse.
        if(!BattleObserverBuildGates() || !BattleObserverWrite(BattleObserverRing(),&header,sizeof(header)) ||
           !BattleObserverWrite(BattleObserverRing()+0x86000,tls,sizeof(tls))){g_BattleObserverStatus=-3;return 0;}
        // Revalidate every displaced span after suspension, before the first write.
        for(size_t i=0;i<contract.tapCount;++i){
            uint8_t observed[16]={};const BattleObserverTapSpec& spec=contract.taps[i];
            if(!BattleObserverRead(g_BattleObserverTaps[i].target,observed,spec.length) || memcmp(observed,spec.original,spec.length)){ok=false;break;}
        }
        if(ok)for(size_t i=0;i<contract.tapCount;++i){
            BattleObserverTap& tap=g_BattleObserverTaps[i];const BattleObserverTapSpec& spec=contract.taps[i];
            if(!BattleObserverProtectWrite(tap.target,tap.jump,spec.length)){ok=false;break;}tap.installed=true;
        }
        if(!ok)for(size_t i=0;i<contract.tapCount;++i){
            BattleObserverTap& tap=g_BattleObserverTaps[i];if(!tap.installed)continue;
            const BattleObserverTapSpec& spec=contract.taps[i];
            uint8_t observed[16]={};
            if(BattleObserverRead(tap.target,observed,spec.length) && !memcmp(observed,tap.jump,spec.length) &&
               BattleObserverProtectWrite(tap.target,spec.original,spec.length))tap.installed=false;
        }
    }
    if(!ok){g_BattleObserverStatus=-4;return 0;}
    header.enabled=1;
    if(!BattleObserverWrite(BattleObserverRing(),&header.enabled,4)){BattleObserverStopLocked();g_BattleObserverStatus=-3;return 0;}
    g_BattleObserverEpoch=epoch;g_BattleObserverCursor=g_BattleObserverOverruns=0;
    g_BattleObserverEnabled=true;g_BattleObserverStatus=1;return 1;
}

EXPORT_API int __cdecl Core_BattleObserverStop(){ NativeStateGuard nativeStateGuard;return CoreBattleObserverStop();}
EXPORT_API int __cdecl Core_BattleObserverStatus(){return g_BattleObserverStatus;}
EXPORT_API int __cdecl Core_BattleObserverDrain(void* output,int capacity,uint64_t* info,int infoCount) { NativeStateGuard nativeStateGuard;
    BattleObserverGuard guard;
    if(!info || infoCount<8 || capacity<0 || capacity>512 || (capacity && !output))return -1;
    memset(info,0,8*sizeof(uint64_t));info[0]=1;info[1]=g_BattleObserverEpoch;
    if(!g_BattleObserverEnabled || !g_BattleObserverBlock)return 0;
    BattleObserverHeader header={};
    if(!BattleObserverRead(BattleObserverRing(),&header,sizeof(header)) || header.epoch!=g_BattleObserverEpoch || header.schema!=1)return -2;
    info[2]=header.head;info[7]=header.enabled;
    uint64_t first=header.head>=kBattleObserverCapacity?header.head-kBattleObserverCapacity+1:1;
    uint64_t next=g_BattleObserverCursor+1;
    if(next<first){g_BattleObserverOverruns+=first-next;next=first;}
    if(next>header.head || !capacity){info[3]=header.lost+g_BattleObserverOverruns;return 0;}
    uint64_t available=header.head-next+1;
    size_t size=(size_t)(available<(uint64_t)capacity?available:(uint64_t)capacity);
    // A separate publication table makes a bulk payload read verifiable even
    // when a producer wraps while ReadProcessMemory is copying the ring.
    BattleObserverEvent pending[512];uint64_t generations[512];
    size_t slot=(size_t)((next-1)&(kBattleObserverCapacity-1));
    size_t firstSize=size<kBattleObserverCapacity-slot?size:kBattleObserverCapacity-slot;
    uintptr_t eventStart=BattleObserverRing()+0x1000,guardStart=BattleObserverRing()+0x81000;
    if(!BattleObserverRead(eventStart+slot*sizeof(BattleObserverEvent),pending,firstSize*sizeof(BattleObserverEvent)) ||
       (size>firstSize && !BattleObserverRead(eventStart,pending+firstSize,(size-firstSize)*sizeof(BattleObserverEvent))) ||
       !BattleObserverRead(guardStart+slot*8,generations,firstSize*8) ||
       (size>firstSize && !BattleObserverRead(guardStart,generations+firstSize,(size-firstSize)*8)))return -2;
    BattleObserverHeader after={};
    if(!BattleObserverRead(BattleObserverRing(),&after,sizeof(after)) || after.epoch!=header.epoch)return -2;
    uint64_t validFirst=after.head>=kBattleObserverCapacity?after.head-kBattleObserverCapacity+1:1;
    BattleObserverEvent* events=(BattleObserverEvent*)output;int count=0;
    for(size_t i=0;i<size;++i,++next){
        const BattleObserverEvent& event=pending[i];g_BattleObserverCursor=next;
        if(next<validFirst || event.sequence!=next || generations[i]!=next || event.epoch!=g_BattleObserverEpoch){++g_BattleObserverOverruns;continue;}
        events[count++]=event;
    }
    info[2]=after.head;info[3]=after.lost+g_BattleObserverOverruns;info[4]=count?events[0].sequence:0;
    info[5]=count?events[count-1].sequence:0;info[6]=count;return count;
}
