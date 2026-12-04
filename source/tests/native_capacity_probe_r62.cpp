// Exercise the production guard against this test process's own memory only.
#include "../trainer_core.cpp"
EXPORT_API int __cdecl ProbeCapacityWallet(uintptr_t wallet) {
    g_hProcess=GetCurrentProcess();
    snprintf(g_LastErrorMsg,sizeof(g_LastErrorMsg),"OK");
    return CapacityValidateWallet(wallet) ? 1 : 0;
}

static void* probeModule=nullptr;
static void* probeRemote=nullptr;
EXPORT_API int __cdecl ProbeRetainedSetup(unsigned owned) {
    g_hProcess=GetCurrentProcess();
    probeModule=VirtualAlloc(nullptr,0xB00000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
    if(!probeModule)return 0;
    g_GameAssemblyBase=(uintptr_t)probeModule;
    uintptr_t aligned=(g_GameAssemblyBase+0x810000)&~uintptr_t(0xFFFF);
    for(int i=1;i<=24 && !probeRemote;++i)
        probeRemote=VirtualAlloc((void*)(aligned+i*0x4000000ULL),8192,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
    if(!probeRemote)return 0;
    g_CapacityRemote=(uintptr_t)probeRemote;
    memcpy((char*)probeRemote+64,kCapacityMarker,16);
    *((char*)probeRemote+48)=1;
    for(unsigned i=0;i<sizeof(kCapacityTargets)/sizeof(kCapacityTargets[0]);++i) {
        const auto& t=kCapacityTargets[i];auto at=(uint8_t*)(g_GameAssemblyBase+t.rva);
        memcpy(at,t.original,t.length);
        uint8_t code[400]={},jump[16]={};uintptr_t start=g_CapacityRemote+0x100+i*0x200;
        int size=CapacityCode(t,start,g_CapacityRemote,code);memcpy((void*)start,code,size);
        if(owned&(1u<<i)) {
            CapacityJump(t,start,jump);memcpy(at,jump,t.length);
        }
    }
    g_CapacityRemote=0;g_CapacityInstalled=false;
    return 1;
}
EXPORT_API void __cdecl ProbeRetainedCorrupt(int mode,int index) {
    if(mode==0)*((char*)probeModule+kCapacityTargets[index].rva)=char(0xCC);
    if(mode==1)*((char*)probeRemote+0x100+index*0x200)^=1;
    if(mode==2)*((char*)probeRemote+64)^=1;
}
EXPORT_API int __cdecl ProbeRetainedRecover() {
    RecoverCapacityRemote();return CapacityRecoverEntries()?1:0;
}
EXPORT_API int __cdecl ProbeRetainedOriginal() {
    for(const auto& t:kCapacityTargets)
        if(memcmp((char*)probeModule+t.rva,t.original,t.length))return 0;
    return 1;
}
EXPORT_API uint64_t __cdecl ProbeRetainedAddress(int index) {
    return index<0?(uintptr_t)probeRemote:g_GameAssemblyBase+kCapacityTargets[index].rva;
}
EXPORT_API void __cdecl ProbeRetainedCleanup() {
    if(probeRemote)VirtualFree(probeRemote,0,MEM_RELEASE);
    if(probeModule)VirtualFree(probeModule,0,MEM_RELEASE);
    probeRemote=probeModule=nullptr;g_GameAssemblyBase=g_CapacityRemote=0;g_CapacityInstalled=false;
}

EXPORT_API int __cdecl ProbeOverflowDisable(int bad,int alreadyOriginal,int64_t* result) {
    auto region=(uint8_t*)VirtualAlloc(nullptr,8192,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
    if(!region)return -99;
    g_hProcess=GetCurrentProcess();g_WalletGate=(uintptr_t)region+4096;
    auto& h=g_Hooks[32];memset(&h,0,sizeof(h));h.target_address=(uintptr_t)region+128;h.is_patched=1;h.orig_len=5;
    const uint8_t original[]={0x48,0x89,0x74,0x24,0x20};memcpy(h.orig_bytes,original,5);
    g_OverflowCallSite=h.target_address+0xD7;
    const uint8_t call[]={0xE8,0x10,0x20,0x30,0x40};memcpy(g_OverflowOriginalCall,call,5);
    uint8_t code[28]={};OverflowCounterCode(code,g_WalletGate+0x440,g_WalletGate+0x4C0,h.target_address+5);
    memcpy((void*)(g_WalletGate+0x440),code,sizeof(code));
    uint8_t jump[5]={0xE9},route[5]={0xE8};
    int32_t d=(int32_t)((g_WalletGate+0x440)-(h.target_address+5));memcpy(jump+1,&d,4);
    d=(int32_t)((g_WalletGate+0x500)-(g_OverflowCallSite+5));memcpy(route+1,&d,4);
    memcpy((void*)h.target_address,alreadyOriginal?original:jump,5);
    h.owned_len=5;memcpy(h.owned_bytes,alreadyOriginal?original:jump,5);
    memcpy((void*)g_OverflowCallSite,alreadyOriginal?call:route,5);
    int32_t originalDelta=0;memcpy(&originalDelta,call+1,4);
    auto routing=OverflowRoutingCode(g_WalletGate+0xC00,g_OverflowCallSite+5+originalDelta);
    memcpy((void*)(g_WalletGate+0x500),routing.data(),routing.size());
    *(int*)(g_WalletGate+0xC00)=1;
    if(bad==1)*(uint8_t*)h.target_address=0xCC;
    if(bad==2)*(uint8_t*)(g_WalletGate+0x440)^=1;
    if(bad==3)*(uint8_t*)g_OverflowCallSite=0xCC;
    if(bad==4)*(uint8_t*)(g_WalletGate+0x500)^=1;
    std::vector<uint8_t> before(region,region+8192);
    int ok=ApplyOverflowObserver(0);
    result[0]=!memcmp(region,before.data(),8192);
    result[1]=!memcmp((void*)h.target_address,original,5);
    result[2]=!memcmp((void*)(h.target_address+0xD7),call,5);
    result[3]=*(int*)(g_WalletGate+0xC00);
    result[4]=h.is_patched;
    VirtualFree(region,0,MEM_RELEASE);memset(&h,0,sizeof(h));g_WalletGate=g_OverflowCallSite=0;
    return ok;
}

EXPORT_API int __cdecl ProbeCapacityCommit(int mode,int coins,int gems,int special,int limit,int bad,int two,int64_t* result) {
    auto code=(uint8_t*)VirtualAlloc(nullptr,4096,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
    if(!code)return -99;memcpy(code,s_CapacityRestoreTemplate,sizeof(s_CapacityRestoreTemplate));
    alignas(8) uint8_t state[256]={},kingdom[0x200]={},p[2][0x300]={},w[2][0x100]={},a[2][0x40]={},map[2][0x40]={},entries[2][0x80]={};
    uint8_t coop=1;uint64_t live=(uintptr_t)kingdom;auto put=[](void* ptr,int at,uint64_t v){memcpy((char*)ptr+at,&v,8);};
    put(state,0x80,(uintptr_t)&live);put(state,0x88,live);state[0x90]=mode;state[48]=mode?0:1;
    put(state,0x98,(uintptr_t)&coop);
    for(int i=0;i<(two?2:1);++i) {
        put(kingdom,0x80+i*8,(uintptr_t)p[i]);put(p[i],16,100+i);p[i][0x1F8]=1;memcpy(p[i]+0x26C,&i,4);
        put(p[i],0xE8,(uintptr_t)w[i]);put(w[i],16,200+i);put(w[i],0x78,(uintptr_t)p[i]);put(w[i],0x60,(uintptr_t)a[i]);
        put(a[i],0x30,(uintptr_t)map[i]);put(map[i],0x18,(uintptr_t)entries[i]);int count=3;memcpy(map[i]+0x20,&count,4);
        int values[]={i?two:coins,gems,special};
        for(int k=0;k<3;++k){memcpy(entries[i]+0x28+k*16,&k,4);memcpy(entries[i]+0x2C+k*16,values+k,4);}
        int cap=mode?limit:0x7fffffff;memcpy(w[i]+0x54,&cap,4);w[i][0x51]=mode?1:0;
        if(!mode) {put(state,i*8,(uintptr_t)w[i]);put(state,16+i*8,200+i);memcpy(state+32+i*4,&limit,4);state[40+i]=1;}
    }
    if(bad==1)put(w[0],16,0);
    if(bad==2)put(w[0],0x78,(uintptr_t)kingdom);
    if(bad==3)live=(uintptr_t)state;
    if(bad==4)put(w[0],0x60,0);
    if(bad==5){int n=129;memcpy(map[0]+0x20,&n,4);}
    if(bad==6){int n=-1;memcpy(entries[0]+0x2C,&n,4);}
    if(bad==7)state[0x90]=3;
    if(bad==8)put(p[0],0xE8,(uintptr_t)w[1]);
    if(bad==9)put(state,0x98,0);
    if(bad==10)coop=2;
    if(bad==11)coop=0;
    FlushInstructionCache(GetCurrentProcess(),code,sizeof(s_CapacityRestoreTemplate));
    int status=((int(*)(void*))code)(state);int current=0,captured=0,second=0;
    memcpy(&current,w[0]+0x54,4);memcpy(&captured,state+32,4);memcpy(&second,w[1]+0x54,4);
    result[0]=current;result[1]=w[0][0x51];result[2]=state[48];result[3]=captured;result[4]=second;
    VirtualFree(code,0,MEM_RELEASE);return status;
}

EXPORT_API int __cdecl ProbeBridgeIdle(int condition) {
    auto region=(uint8_t*)VirtualAlloc(nullptr,4096,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
    if(!region)return -99;g_hProcess=GetCurrentProcess();g_pBridge=(uintptr_t)region;
    if(condition==1)*(int*)(region+4)=1;
    if(condition==2)*(int*)(region+0x14)=1;
    DWORD old=0;
    if(condition==3)VirtualProtect(region,4096,PAGE_NOACCESS,&old);
    if(condition==4)g_pBridge=0;
    int result=BridgeIsIdle();
    if(condition==3)VirtualProtect(region,4096,old,&old);
    VirtualFree(region,0,MEM_RELEASE);g_pBridge=0;return result;
}

EXPORT_API int __cdecl ProbeCapacityBusy(int mode,int state,int64_t* result) {
    auto region=(uint8_t*)VirtualAlloc(nullptr,8192,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
    if(!region)return -99;g_hProcess=GetCurrentProcess();g_CapacityRemote=(uintptr_t)region;
    g_pBridge=(uintptr_t)region+4096;*(int*)(region+4096+4)=4;
    region[48]=state;g_CapacityInstalled=true;g_CheatEnabled[26]=state;
    int ok=SetCapacityMode(mode!=0);
    result[0]=g_CapacityInstalled;result[1]=region[48];result[2]=*(int*)(region+4096+4);
    VirtualFree(region,0,MEM_RELEASE);g_CapacityRemote=g_pBridge=0;g_CapacityInstalled=false;g_CheatEnabled[26]=0;
    return ok;
}

EXPORT_API int __cdecl ProbeCapacityStateReadFailure(int64_t* result) {
    if(!ProbeRetainedSetup(0))return -99;
    g_CapacityRemote=(uintptr_t)probeRemote;g_CapacityInstalled=true;g_CheatEnabled[26]=1;
    DWORD old=0;VirtualProtect(probeRemote,4096,PAGE_NOACCESS,&old);
    int ok=SetCapacityMode(false);
    result[0]=g_CapacityInstalled;result[1]=Core_GetCheat(26);
    VirtualProtect(probeRemote,4096,old,&old);result[2]=*((uint8_t*)probeRemote+48);
    ProbeRetainedCleanup();g_CheatEnabled[26]=0;
    return ok;
}
