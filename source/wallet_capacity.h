// Capacity-only mode: all Wallet accounting and affordability remains native.
// Remote state: wallets[2], native identities[2], original caps[2], show[2], enabled.
struct CapacityTarget { uintptr_t rva; int kind, length; uint8_t original[16]; };
#include "capacity_hook_targets.h"
#include "capacity_hook_targets_251.h"
static_assert(sizeof(kCapacityTargets251)==sizeof(kCapacityTargets),"2.5.1 capacity target count mismatch");
static const CapacityTarget* CapacityTargetTable() {
    return g_GameBindingLayout == kGame251FullLayout ? kCapacityTargets251 : kCapacityTargets;
}
static uintptr_t CapacityTargetAddress(const CapacityTarget& t) {
    return g_GameBindingLayout == kGame251FullLayout
        ? g_GameAssemblyBase + (IsGame255() ? Game255Rva(t.rva) : IsGame254() ? Game254Rva(t.rva) : IsGame253Exact() ? Game253Rva(t.rva) : IsGame252() ? Game252Rva(t.rva) : t.rva) : GameAddress(t.rva);
}
static uintptr_t CapacitySearchAnchor() {
    return (g_GameBindingLayout == kGame251FullLayout ? (g_GameAssemblyBase + 0x2110000u) : GameAddress(0x810000)) & ~uintptr_t(0xFFFF);
}
static_assert(0x100+(sizeof(kCapacityTargets)/sizeof(kCapacityTargets[0])-1)*0x200+400<=0x1B00,"Capacity gates overlap state commit code");
static_assert(0x1B00+sizeof(s_CapacityRestoreTemplate)<=8192,"Capacity commit exceeds allocation");
static uintptr_t g_CapacityRemote = 0;
static SRWLOCK g_CapacityLock = SRWLOCK_INIT;
static bool g_CapacityInstalled = false;
static const char kCapacityMarker[16]="K2C_CAPACITY_12";

static bool CapacityOwns(uintptr_t w) {
    if(!g_CapacityRemote)return false;
    uintptr_t p=Core_ReadPtr(w+0x78);int id=p?Core_ReadInt(p+0x2A4):-1;
    return id>=0 && id<2 && Core_ReadPtr(g_CapacityRemote+id*8)==w &&
        Core_ReadPtr(g_CapacityRemote+16+id*8)==Core_ReadPtr(w+0x10) &&
        Core_ReadInt(g_CapacityRemote+32+id*4)>0 && Core_ReadInt(g_CapacityRemote+32+id*4)<=1000000;
}
static void RecoverCapacityRemote() {
    if(g_CapacityRemote)return;
    uintptr_t aligned=CapacitySearchAnchor();
    const auto* targets=CapacityTargetTable();
    for(unsigned index=0;index<sizeof(kCapacityTargets)/sizeof(kCapacityTargets[0]);++index) {
        const auto& t=targets[index];uint8_t jump[5]={};
        uintptr_t targetAddr=CapacityTargetAddress(t);
        if(!Core_ReadProcessMem(targetAddr,jump,5) || jump[0]!=0xE9)continue;
        int32_t delta=0;memcpy(&delta,jump+1,4);
        uintptr_t remote=targetAddr+5+delta-0x100-index*0x200;
        for(int i=1;i<=24;++i) {
            if(remote!=aligned+i*0x4000000ULL)continue;
            char marker[16]={};
            if(Core_ReadProcessMem(remote+64,marker,16) && !memcmp(marker,kCapacityMarker,16)) {
                g_CapacityRemote=remote;return;
            }
        }
    }
    for(int i=1;i<=24;++i) {
        uintptr_t address=aligned+i*0x4000000ULL;char marker[16]={};
        if(Core_ReadProcessMem(address+64,marker,16) && !memcmp(marker,kCapacityMarker,16)) {
            g_CapacityRemote=address;return;
        }
    }
}

static uintptr_t CapacityWallet(int index) {
    uintptr_t m=GetManagersInst(), k=m?Core_ReadPtr(m+0x58):0;
    uintptr_t p=k?Core_ReadPtr(k+0x80+index*8):0;
    if (!p || !Core_ReadPtr(p+0x10) || !Core_ReadByte(p+0x220)) return 0;
    uintptr_t w=Core_ReadPtr(p+0xF0);
    return w && Core_ReadPtr(w+0x10) && Core_ReadPtr(w+0x78)==p ? w : 0;
}
static bool CapacityError(const char* reason) {
    SetNativeMessage("Capacity: %s",reason);
    return false;
}
static bool CapacityNameEquals(uintptr_t address,const char* expected) {
    char text[64]={};size_t length=strlen(expected)+1;
    return address && length<=sizeof(text) && Core_ReadProcessMem(address,text,length) && !memcmp(text,expected,length);
}
static bool CapacityValidateWallet(uintptr_t wallet) {
    // A metadata-usage RVA may still contain an encoded token after a restart.
    // Resolve the type from the actual local wallet, never that optional slot.
    uintptr_t klass=Core_ReadPtr(wallet),fields=Core_ReadPtr(klass+0x80);
    uint16_t count=0;
    if(!CapacityNameEquals(Core_ReadPtr(klass+0x10),"Wallet") ||
       !CapacityNameEquals(Core_ReadPtr(klass+0x18),"") || !fields ||
       !Core_ReadProcessMem(klass+0x124,&count,sizeof(count)) || !count || count>128)
        return CapacityError("wallet_metadata_unavailable");
    int flagOffset=-1;unsigned layout=0;
    for(unsigned i=0;i<count;++i) {
        uintptr_t field=fields+i*32,name=Core_ReadPtr(field);
        int offset=Core_ReadInt(field+24);
        if(Core_ReadPtr(field+16)!=klass)return CapacityError("wallet_metadata_unavailable");
        if(CapacityNameEquals(name,"TotalCapacity") && offset==0x54)layout|=1;
        if(CapacityNameEquals(name,"showCurrencyBag") && offset==0x51)layout|=2;
        if(CapacityNameEquals(name,"_playerRef") && offset==0x78)layout|=4;
        if(CapacityNameEquals(name,"_currencyBag") && offset==0x70)layout|=8;
        if(CapacityNameEquals(name,"<InfiniteMoney>k__BackingField")) {
            uintptr_t type=Core_ReadPtr(field+8);uint32_t bits=0;
            if(flagOffset>=0 || offset<0 || offset>=256 ||
               !Core_ReadProcessMem(type+8,&bits,sizeof(bits)) || !(bits&0x10) || ((bits>>16)&255)!=2)
                return CapacityError("wallet_metadata_unavailable");
            flagOffset=offset;
        }
    }
    uintptr_t statics=Core_ReadPtr(klass+0xB8);uint8_t infinite=255;
    if(layout!=15 || flagOffset<0 || !statics ||
       !Core_ReadProcessMem(statics+flagOffset,&infinite,1) || infinite>1)
        return CapacityError("wallet_metadata_unavailable");
    return infinite ? CapacityError("native_infinite_money_enabled") : true;
}
// Wallet entry gates capture/expand on the game thread; no host-side recapture.
static void MaintainCapacity() {}
static bool ApplyCapacityOnMainThread(bool enable,const uint64_t* handoff=nullptr);
// The same deterministic bytes verify our retained code before recovery/removal.
static int CapacityCode(const CapacityTarget& t,uintptr_t start,uintptr_t remote,uint8_t* code) {
    int n=0, exits[12], ec=0;
    auto emit=[&](std::initializer_list<uint8_t> bytes){for(auto b:bytes)code[n++]=b;};
    auto branch=[&](uint8_t condition){emit({0x0F,condition});exits[ec++]=n;n+=4;};
    emit({0x49,0xBB});memcpy(code+n,&remote,8);n+=8;
    emit({0x41,0x80,0x7B,0x30,0});branch(0x84); // disabled
    if(t.kind==0) emit({0x4C,0x8B,0x51,0x78}); // Wallet._playerRef
    else if(t.kind==1) emit({0x4C,0x8B,0x91,0xC8,0,0,0}); // CurrencyBag.player
    else emit({0x49,0x89,0xCA}); // Player
    emit({0x4D,0x85,0xD2});branch(0x84);
    emit({0x41,0x80,0xBA,0x20,0x02,0,0,0});branch(0x84); // Player.hasLocalAuthority (0x220)
    if(t.kind==0) {
        emit({0x49,0x39,0x8A,0xF0,0,0,0});branch(0x85); // owns wallet
        emit({0x45,0x8B,0x92,0xA4,0x02,0,0,0x41,0x83,0xFA,1});branch(0x87); // Player.playerId (0x2A4)
        emit({0x48,0x8B,0x41,0x10,0x48,0x85,0xC0});branch(0x84);
        emit({0x4B,0x39,0x0C,0xD3});int different=n;emit({0x75,0});
        emit({0x4B,0x39,0x44,0xD3,0x10});int same=n;emit({0x74,0});
        code[different+1]=(uint8_t)(n-different-2);
        emit({0x4B,0x89,0x0C,0xD3,0x4B,0x89,0x44,0xD3,0x10,
              0x8B,0x41,0x54,0x43,0x89,0x44,0x93,0x20,
              0x8A,0x41,0x51,0x43,0x88,0x44,0x13,0x28});
        code[same+1]=(uint8_t)(n-same-2);
        emit({0xC7,0x41,0x54,0xFF,0xFF,0xFF,0x7F,0xC6,0x41,0x51,0});
    } else {
        // Numeric purse visuals only; never skip Wallet.Remove/Drop/Has.
        emit({0x31,0xC0,0xC3});
    }
    int original=n;
    for(int i=0;i<ec;++i){int32_t d=original-exits[i]-4;memcpy(code+exits[i],&d,4);}
    memcpy(code+n,t.original,t.length);n+=t.length;emit({0xE9});
    int32_t continuation=(int32_t)(CapacityTargetAddress(t)+t.length-(start+n+4));
    memcpy(code+n,&continuation,4);n+=4;
    return n;
}
static void CapacityJump(const CapacityTarget& t,uintptr_t start,uint8_t* jump) {
    memset(jump,0x90,16);jump[0]=0xE9;
    int32_t delta=(int32_t)(start-(CapacityTargetAddress(t)+5));memcpy(jump+1,&delta,4);
}
static bool CapacityMarker(uintptr_t remote) {
    if(!remote || (remote&0xFFFF))return false;
    char marker[16]={};
    return Core_ReadProcessMem(remote+64,marker,16) && !memcmp(marker,kCapacityMarker,16);
}
static bool CapacityEntries(std::vector<int>& owned) {
    const auto* targets=CapacityTargetTable();
    for(unsigned i=0;i<sizeof(kCapacityTargets)/sizeof(kCapacityTargets[0]);++i) {
        const auto& t=targets[i];uint8_t actual[16]={};
        uintptr_t targetAddr=CapacityTargetAddress(t);
        if(Core_ReadProcessMem(targetAddr,actual,t.length) && !memcmp(actual,t.original,t.length))continue;
        uint8_t jump[16]={},expected[400]={},live[400]={};
        uintptr_t start=g_CapacityRemote+0x100+i*0x200;
        CapacityJump(t,start,jump);int size=CapacityCode(t,start,g_CapacityRemote,expected);
        bool codeMatch=Core_ReadProcessMem(start,live,size) && !memcmp(live,expected,size);
        if(!CapacityMarker(g_CapacityRemote) || memcmp(actual,jump,t.length) || !codeMatch) {
            SetNativeMessage("Capacity: entry_mismatch rva=0x%llX",(unsigned long long)t.rva);
            return false;
        }
        owned.push_back(i);
    }
    return true;
}
static bool CapacityRemoveEntries(const std::vector<int>& owned) {
    const auto* targets=CapacityTargetTable();
    for(int i:owned) {
        const auto& t=targets[i];
        uintptr_t targetAddr=CapacityTargetAddress(t);
        if(!Core_WriteProcessMem(targetAddr,t.original,t.length))return CapacityError("restore_write_failed");
        if(!NativeBytesEqual(targetAddr,t.original,t.length) ||
           !FlushInstructionCache(g_hProcess,(void*)(targetAddr),t.length))return CapacityError("restore_readback_failed");
    }
    return true;
}
static bool CapacityPageMatches() {
    if(!CapacityMarker(g_CapacityRemote))return false;
    const auto* targets=CapacityTargetTable();
    for(unsigned i=0;i<sizeof(kCapacityTargets)/sizeof(kCapacityTargets[0]);++i) {
        const auto& t=targets[i];uint8_t expected[400]={},actual[400]={};
        uintptr_t at=g_CapacityRemote+0x100+i*0x200;
        int size=CapacityCode(t,at,g_CapacityRemote,expected);
        if(!Core_ReadProcessMem(at,actual,size) || memcmp(actual,expected,size))return false;
    }
    return true;
}
static bool CapacityRecoverEntries() {
    std::vector<int> owned;
    if(!CapacityEntries(owned))return false; // Validate every entry before touching any.
    if(!g_CapacityRemote)return true;
    if(!CapacityPageMatches()) {
        if(!owned.empty())return CapacityError("entry_mismatch");
        g_CapacityRemote=0;return true; // Leave an unverified, unreferenced page untouched.
    }
    // Adopt verified retained code in place. A later bridge/install failure must
    // not switch an already-expanded wallet off or remove its recovery path.
    uint8_t active=255;
    return Core_ReadProcessMem(g_CapacityRemote+48,&active,1) && active<=1 ? true : CapacityError("state_unavailable");
}
static bool SetCapacityMode(bool enable, bool detaching=false,const uint64_t* handoff=nullptr) {
    AcquireSRWLockExclusive(&g_CapacityLock);
    BridgeGuard bridge;
    bool ok=true;
    if(g_pBridge && !BridgeIsIdle())ok=CapacityError("restore_execution_unconfirmed");
    if(ok && enable && g_CapacityInstalled) {
        uint8_t active=255;
        if(!Core_ReadProcessMem(g_CapacityRemote+48,&active,1) || active>1)ok=CapacityError("state_unavailable");
        else if(!active)g_CapacityInstalled=false;
    }
    if(ok && enable && !g_CapacityInstalled) {
        RecoverCapacityRemote();
        ok=CapacityRecoverEntries();
        bool retainedActive=false;
        if(ok && g_CapacityRemote) {
            uint8_t active=255;
            ok=Core_ReadProcessMem(g_CapacityRemote+48,&active,1) && active<=1;
            if(!ok)CapacityError("state_unavailable");
            retainedActive=ok && active==1;
            if(retainedActive)g_CapacityInstalled=true;
        }
        if(g_GameBindingLayout == kGame251FullLayout) {
            const uint8_t capacityBound251[]={0x8B,0x40,0x54,0x89,0x44,0x24,0x58};
            uint8_t currentBound251[sizeof(capacityBound251)]={};
            if(!Core_ReadProcessMem(GameAddress(0x8A9D18),currentBound251,sizeof(currentBound251)) ||
                memcmp(currentBound251,capacityBound251,sizeof(capacityBound251))) ok=CapacityError("capacity_bound_mismatch");
        } else {
            const uint8_t capacityBound[]={0x8B,0x43,0x54,0x3B,0xF8,0x7E};
            uint8_t currentBound[sizeof(capacityBound)]={};
            if(!Core_ReadProcessMem(GameAddress(0x8A9D18),currentBound,sizeof(currentBound)) ||
                memcmp(currentBound,capacityBound,sizeof(capacityBound))) ok=CapacityError("capacity_bound_mismatch");
        }
        if(g_CheatEnabled[2] || g_CheatEnabled[3] || g_CheatEnabled[4] ||
           g_CheatEnabled[5] || g_CheatEnabled[11] || g_CheatEnabled[25]) ok=CapacityError("resource_conflict");
        bool foundWallet=false;
        for(int i=0;i<2 && ok;++i) {
            uintptr_t w=CapacityWallet(i);
            if(!w)continue;
            foundWallet=true;
            if(!CapacityValidateWallet(w))ok=false;
            else if(Core_ReadByte(Core_ReadPtr(w+0x78)+0x2A8))ok=CapacityError("auto_drop_enabled");
            else if(Core_ReadInt(w+0x54)>1000000 && !CapacityOwns(w))ok=CapacityError("unowned_expansion");
        }
        if(ok && !foundWallet)ok=CapacityError("wallet_not_ready");
        if(ok && !g_CapacityRemote) {
            uintptr_t aligned=CapacitySearchAnchor();
            for(int i=1;i<=24 && !g_CapacityRemote;++i)
                g_CapacityRemote=(uintptr_t)VirtualAllocEx(g_hProcess,(void*)(aligned+i*0x4000000ULL),
                    8192,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
            ok=g_CapacityRemote ? true : CapacityError("allocation_failed");
            if(ok)Core_WriteProcessMem(g_CapacityRemote+64,kCapacityMarker,16);
        }
        const auto* targets=CapacityTargetTable();
        std::vector<int> completed;
        for(int index=0;ok && index<sizeof(kCapacityTargets)/sizeof(kCapacityTargets[0]);++index) {
            const auto& t=targets[index]; uintptr_t start=g_CapacityRemote+0x100+index*0x200;
            uintptr_t targetAddr=CapacityTargetAddress(t);
            uint8_t code[400]={};int n=CapacityCode(t,start,g_CapacityRemote,code);
            uint8_t observed[400]={};
            if(!Core_ReadProcessMem(start,observed,n))ok=false;
            else if(!memcmp(observed,code,n))ok=true;
            else if(std::all_of(observed,observed+n,[](uint8_t v){return v==0;}))ok=Core_WriteProcessMem(start,code,n);
            else ok=false;
            if(!ok)CapacityError("patch_write_failed");
            if(ok) {
                FlushInstructionCache(g_hProcess,(void*)start,n);
                uint8_t jump[16];CapacityJump(t,start,jump);
                uint8_t header[16]={};
                if(!Core_ReadProcessMem(targetAddr,header,t.length))ok=false;
                else if(!memcmp(header,jump,t.length))continue;
                else if(!memcmp(header,t.original,t.length))ok=Core_WriteProcessMem(targetAddr,jump,t.length);
                else ok=false;
                if(!ok)CapacityError("patch_write_failed");
                FlushInstructionCache(g_hProcess,(void*)(targetAddr),t.length);
                if(ok)completed.push_back(index);
            }
        }
        if(!ok && !retainedActive) for(int i:completed) {
            const auto& t=targets[i];uint8_t header[16]={},jump[16]={};
            uintptr_t targetAddr=CapacityTargetAddress(t);
            CapacityJump(t,g_CapacityRemote+0x100+i*0x200,jump);
            if(Core_ReadProcessMem(targetAddr,header,t.length) && !memcmp(header,jump,t.length)) {
                Core_WriteProcessMem(targetAddr,t.original,t.length);
                FlushInstructionCache(g_hProcess,(void*)(targetAddr),t.length);
            }
        }
        if(!ok && !completed.empty())CapacityError("patch_write_failed");
        g_CapacityInstalled=ok || retainedActive;
    }
    if(ok && enable) {
        ok=ApplyCapacityOnMainThread(true,handoff);
    } else if(ok && !enable && g_CapacityInstalled) {
        std::vector<int> owned;
        if(!CapacityEntries(owned))ok=false;
        uint8_t active=255;
        if(ok && (!Core_ReadProcessMem(g_CapacityRemote+48,&active,1) || active>1))ok=CapacityError("state_unavailable");
        if(ok && active)ok=ApplyCapacityOnMainThread(false,handoff);
        if(ok) {
            g_CheatEnabled[26]=0;
            ok=CapacityRemoveEntries(owned);
            if(ok)g_CapacityInstalled=false;
        }
        // On failure retain the full owned state for a later retry/re-attach.
    }
    if(g_CapacityRemote) {
        uint8_t active=255;
        if(Core_ReadProcessMem(g_CapacityRemote+48,&active,1) && active<=1)g_CheatEnabled[26]=active==1;
        else ok=CapacityError("state_unavailable");
    }
    if(ok)SetNativeMessage("OK");
    ReleaseSRWLockExclusive(&g_CapacityLock);
    return ok;
}
