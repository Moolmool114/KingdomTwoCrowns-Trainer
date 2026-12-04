// Fault injection only in this self-process harness, never in the shipped DLL.
#define CROWNWATCH_NATIVE_TESTS
#define main r86_native_baseline
#include "native_safety_r86.cpp"
#undef main
#include <atomic>
#include <chrono>
#include <future>

static uintptr_t rejectAt=0;static bool rejectRestore=false,publishThenFail=false;
static bool rejectWrite(uintptr_t at,const void* input,size_t length) {
    if(at!=rejectAt)return false;
    if(rejectRestore && ((const uint8_t*)input)[0]!=0x90)return false;
    if(publishThenFail){SIZE_T n=0;WriteProcessMemory(g_hProcess,(LPVOID)at,input,length,&n);assert(n==length);}
    return true;
}
static void setup() {
    assert(!g_Attached);HANDLE handle=NULL;
    assert(DuplicateHandle(GetCurrentProcess(),GetCurrentProcess(),GetCurrentProcess(),&handle,0,FALSE,DUPLICATE_SAME_ACCESS));
    g_hProcess=handle;g_TargetPid=GetCurrentProcessId();g_Attached=1;
    memset(g_Hooks,0,sizeof(g_Hooks));memset(g_CheatEnabled,0,sizeof(g_CheatEnabled));
    g_GameAssemblyBase=0;g_ManagersInstancePtr=g_WallClassPtr=0;
    g_CapacityInstalled=false;g_CapacityRemote=g_WalletGate=g_GemDropSite=0;
    g_BattleObserverBlock=0;g_BattleObserverEnabled=false;
    g_pBridge=0;g_BridgeHooked=0;g_BridgeInitialized=false;g_BridgeEverPublished=false;
    g_SteedCacheCount=0;g_CitizenProtectionCount=0;g_TestRejectWrite=nullptr;
    rejectAt=0;rejectRestore=publishThenFail=false;
}
static uint8_t* allocate(size_t size=4096) {
    auto p=(uint8_t*)VirtualAlloc(NULL,size,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);assert(p);memset(p,0x90,size);return p;
}
static void hook(int id,uint8_t* at) {
    auto& h=g_Hooks[id];h={};h.id=id;h.target_address=(uintptr_t)at;h.orig_len=16;h.patch_len=2;
    memcpy(h.orig_bytes,at,16);h.patch_bytes[0]=0xC3;h.patch_bytes[1]=0x90;
}
static void rollback_tests() {
    setup();auto p=allocate();hook(0,p);hook(1,p+64);
    rejectAt=(uintptr_t)(p+64);g_TestRejectWrite=rejectWrite;
    assert(!Core_SetCheat(0,1));assert(!Core_GetCheat(0));
    assert(p[0]==0x90 && !g_Hooks[0].is_patched && !g_Hooks[1].is_patched);
    g_TestRejectWrite=nullptr;assert(Core_SetCheat(0,1));assert(Core_GetCheat(0));
    rejectAt=(uintptr_t)p;rejectRestore=true;g_TestRejectWrite=rejectWrite;
    assert(!Core_SetCheat(0,0));assert(Core_GetCheat(0));assert(g_Hooks[0].is_patched);
    Core_Detach();assert(g_Attached && g_hProcess && p[0]==0xC3);
    g_TestRejectWrite=nullptr;Core_Detach();assert(!g_Attached && !g_hProcess && p[0]==0x90);
    VirtualFree(p,0,MEM_RELEASE);
}
static void partial_write_tests() {
    setup();auto p=allocate();hook(0,p);hook(1,p+64);
    rejectAt=(uintptr_t)p;publishThenFail=true;g_TestRejectWrite=rejectWrite;
    assert(!Core_SetCheat(0,1)); // Actual patch was published despite FALSE.
    // Rollback also reports FALSE, but the published original is observed and
    // ownership stays accurate; a later retry can close cleanly.
    assert(p[0]==0x90);g_TestRejectWrite=nullptr;Core_Detach();assert(!g_Attached);
    setup();hook(0,p);assert(ApplyHook(0,1));p[7]=0x41;
    Core_Detach();assert(g_Attached && p[7]==0x41 && p[0]==0xC3);
    p[7]=0x90;Core_Detach();assert(!g_Attached && p[0]==0x90);
    VirtualFree(p,0,MEM_RELEASE);
}
static void shared_wallet_off_test() {
    setup();auto p=allocate();
    for(int id:{4,5,6,25})hook(id,p+id*64);
    assert(WriteOwnedHook(&g_Hooks[25],g_Hooks[25].patch_bytes,2));g_CheatEnabled[2]=1;
    rejectAt=g_Hooks[25].target_address;rejectRestore=true;g_TestRejectWrite=rejectWrite;
    assert(!Core_SetCheat(2,0));assert(Core_GetCheat(2) && g_Hooks[25].is_patched);
    g_TestRejectWrite=nullptr;assert(Core_SetCheat(2,0));assert(!Core_GetCheat(2));
    Core_Detach();assert(!g_Attached);VirtualFree(p,0,MEM_RELEASE);
}
static void bridge_tests(bool failInitialization) {
    setup();size_t imageSize=0x04000000;
    auto image=(uint8_t*)VirtualAlloc(NULL,imageSize,MEM_RESERVE,PAGE_READWRITE);assert(image);
    auto camera=image+0x005EFBB0u;
    assert(VirtualAlloc(camera-((uintptr_t)camera%4096),4096,MEM_COMMIT,PAGE_READWRITE));
    const uint8_t expected[16]={0x48,0x8B,0xC4,0x48,0x89,0x58,0x18,0x48,0x89,0x70,0x20,0x55,0x48,0x8D,0x68,0xA1};
    memcpy(camera,expected,16);g_GameAssemblyBase=(uintptr_t)image;
    // Allocate once so the test can target either initialization or entry.
    g_pBridge=(uintptr_t)VirtualAlloc(NULL,0x4000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);assert(g_pBridge);
    rejectAt=failInitialization?g_pBridge+0x80:(uintptr_t)camera;
    publishThenFail=!failInitialization;g_TestRejectWrite=rejectWrite;
    assert(!EnsureMainThreadBridge());
    if(failInitialization)assert(!g_BridgeInitialized && !g_BridgeEverPublished && !g_BridgeHooked && !memcmp(camera,expected,16));
    else assert(g_BridgeInitialized && g_BridgeEverPublished && g_BridgeHooked);
    g_TestRejectWrite=nullptr;assert(EnsureMainThreadBridge());
    uintptr_t retained=g_pBridge;Core_Detach();assert(!g_Attached && !memcmp(camera,expected,16));
    MEMORY_BASIC_INFORMATION info={};assert(VirtualQuery((void*)retained,&info,sizeof(info)) && info.State==MEM_COMMIT);
    VirtualFree((void*)retained,0,MEM_RELEASE);VirtualFree(image,0,MEM_RELEASE);
}
static void lock_order_test() {
    setup();auto p=allocate();std::atomic<bool> entered(false);
    std::future<int> task;
    {NativeStateGuard guard;
        task=std::async(std::launch::async,[&](){entered=true;return Core_SetCheat(20,0);});
        while(!entered.load())std::this_thread::yield();
        assert(task.wait_for(std::chrono::milliseconds(20))==std::future_status::timeout);
        uint8_t byte=0;assert(Core_ReadProcessMem((uintptr_t)p,&byte,1) && byte==0x90);
        NativeStateGuard recursive; // Nested state exports do not deadlock.
    }
    assert(task.wait_for(std::chrono::seconds(2))==std::future_status::ready);task.get();
    Core_Detach();assert(!g_Attached);VirtualFree(p,0,MEM_RELEASE);
}
static void speed_and_attach_rejection_test() {
    setup();float before=g_MonarchSpeedMultiplier;
    assert(!Core_SetMonarchSpeed(3.f) && g_MonarchSpeedMultiplier==before);
    assert(!Core_SetMonarchSpeed(-1.f) && g_MonarchSpeedMultiplier==before);
    HANDLE old=g_hProcess;assert(!Core_Attach(g_TargetPid+1));
    assert(g_hProcess==old && g_Attached);Core_Detach();assert(!g_Attached);
}
static void unreadable_identity_is_not_an_object_destruction_test() {
    setup();auto p=allocate();uintptr_t character=(uintptr_t)p+0x100,damage=(uintptr_t)p+0x300;
    *(uintptr_t*)(character+0x10)=123;*(uintptr_t*)(damage+0x10)=456;
    *(uint8_t*)(character+0x41)=1;*(uint8_t*)(character+0x6C)=0;*(uint8_t*)(damage+0x100)=1;
    g_CitizenProtection[0]={character,123,damage,456,0,0,1};g_CitizenProtectionCount=1;
    DWORD old=0;assert(VirtualProtect(p,4096,PAGE_NOACCESS,&old));
    Core_Detach();assert(g_Attached && g_CitizenProtectionCount==1);
    assert(VirtualProtect(p,4096,old,&old));Core_Detach();assert(!g_Attached && !g_CitizenProtectionCount);
    assert(!*(uint8_t*)(character+0x41) && *(uint8_t*)(character+0x6C)==1 && !*(uint8_t*)(damage+0x100));
    VirtualFree(p,0,MEM_RELEASE);
}
int main() {
    assert(r86_native_baseline()==0);
    rollback_tests();partial_write_tests();shared_wallet_off_test();bridge_tests(true);bridge_tests(false);lock_order_test();speed_and_attach_rejection_test();unreadable_identity_is_not_an_object_destruction_test();
    puts("R88 native recovery: rollback, failed restore retry, foreign bytes, shared wallet, bridge init/publication, lock order passed (self-process only)");
}
