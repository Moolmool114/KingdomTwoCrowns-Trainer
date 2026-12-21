// Friendly-only movement multiplier. The game retains its original buffs,
// animation, acceleration and enemy/player movement state.
#include "npc_speed_gate_generated.h"
struct NpcSpeedEntry { uintptr_t mover, native; };
struct NpcSpeedTable {
    uint32_t count;
    float multiplier;
    uint64_t reserved;
    NpcSpeedEntry entries[4096];
};
static NpcSpeedTable g_NpcPublished = {};
static uintptr_t g_NpcPublishedRemote = 0;
static SRWLOCK g_NpcSpeedLock = SRWLOCK_INIT;

static bool NpcTypeHasField(uintptr_t object, const char* type, const char* name, int offset) {
    uintptr_t klass = Core_ReadPtr(object);
    char text[128] = {};
    if (!klass || !Core_ReadProcessMem(Core_ReadPtr(klass+0x10), text, sizeof(text)-1) || strcmp(text,type)) return false;
    uintptr_t table = Core_ReadPtr(klass+0x80);
    for (int i=0; table && i<256; ++i) {
        uintptr_t field = table+i*32;
        if (Core_ReadPtr(field+0x10)!=klass) break;
        memset(text,0,sizeof(text));
        if (Core_ReadProcessMem(Core_ReadPtr(field),text,sizeof(text)-1) && !strcmp(text,name))
            return Core_ReadInt(field+0x18)==offset;
    }
    return false;
}

struct NpcHashSlot { int hash, next; uintptr_t value; };
static bool ReadNpcSet(uintptr_t set, std::vector<NpcHashSlot>& slots) {
    if (!IsValidUserPtr(set)) return false;
    uintptr_t array = Core_ReadPtr(set+0x18);
    int count=Core_ReadInt(set+0x24), version=Core_ReadInt(set+0x28);
    if (count<0 || count>4096 || (count && (!IsValidUserPtr(array) || Core_ReadInt(array+0x18)<count))) return false;
    slots.resize(count);
    if (count && !Core_ReadProcessMem(array+0x20,slots.data(),count*sizeof(NpcHashSlot))) return false;
    return Core_ReadPtr(set+0x18)==array && Core_ReadInt(set+0x24)==count && Core_ReadInt(set+0x28)==version;
}

static bool PublishNpcTable(const NpcSpeedTable& table) {
    if (!g_NpcSpeedRemote) return false;
    if (g_NpcPublishedRemote && table.count==g_NpcPublished.count && table.multiplier==g_NpcPublished.multiplier &&
        !memcmp(table.entries,g_NpcPublished.entries,table.count*sizeof(NpcSpeedEntry))) return true;
    uintptr_t destination = g_NpcSpeedRemote +
        (g_NpcPublishedRemote==g_NpcSpeedRemote+0x1000 ? 0x12000 : 0x1000);
    if (!Core_WriteProcessMem(destination,&table,16+table.count*sizeof(NpcSpeedEntry)) ||
        !Core_WriteProcessMem(g_NpcSpeedRemote,&destination,sizeof(destination))) return false;
    g_NpcPublished=table;g_NpcPublishedRemote=destination;
    return true;
}

static bool InstallNpcSpeedGate() {
    HookResolved& hook=g_Hooks[14];
    if (hook.is_patched) return true;
    uint8_t current[5];
    if (!hook.target_address || hook.orig_len!=5 ||
        !Core_ReadProcessMem(hook.target_address,current,5) || memcmp(current,hook.orig_bytes,5)) return false;
    if (!g_NpcSpeedRemote) {
        uintptr_t aligned=hook.target_address & ~uintptr_t(0xFFFF);
        for (int i=1;i<=24 && !g_NpcSpeedRemote;++i)
            g_NpcSpeedRemote=(uintptr_t)VirtualAllocEx(g_hProcess,(void*)(aligned+i*0x4000000ULL),
                0x23000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
        if (!g_NpcSpeedRemote) return false;
        g_NpcPublishedRemote=0;
        g_NpcPublished={};
    }
    const uint8_t* tmpl = g_GameBindingLayout == kGame251FullLayout ? s_NpcSpeedGate251Template : s_NpcSpeedGateTemplate;
    const size_t tmplSize = g_GameBindingLayout == kGame251FullLayout ? sizeof(s_NpcSpeedGate251Template) : sizeof(s_NpcSpeedGateTemplate);
    std::vector<uint8_t> code(tmpl, tmpl + tmplSize);
    for (size_t i=0;i+8<=code.size();++i) {
        uint64_t marker;memcpy(&marker,code.data()+i,8);
        if (marker==0x1111222233334444ULL) memcpy(code.data()+i,&g_NpcSpeedRemote,8);
        else if (marker==0x5555666677778888ULL) { uintptr_t next=hook.target_address+5;memcpy(code.data()+i,&next,8); }
    }
    uintptr_t start=g_NpcSpeedRemote+0x100;
    if (!Core_WriteProcessMem(start,code.data(),code.size())) return false;
    NpcSpeedTable empty={};empty.multiplier=1.f;
    if (!PublishNpcTable(empty)) return false;
    FlushInstructionCache(g_hProcess,(LPCVOID)start,code.size());
    uint8_t jump[5]={0xE9};int32_t displacement=(int32_t)(start-hook.target_address-5);
    memcpy(jump+1,&displacement,4);
    if (!WriteOwnedHook(&hook, jump,sizeof(jump))) return false;
    FlushInstructionCache(g_hProcess,(LPCVOID)hook.target_address,sizeof(jump));
    hook.is_patched=1;return true;
}

static void RestoreNpcSpeed() {
    AcquireSRWLockExclusive(&g_NpcSpeedLock);
    NpcSpeedTable empty={};empty.multiplier=1.f;
    PublishNpcTable(empty);
    HookResolved& hook=g_Hooks[14];
    if (hook.is_patched && WriteOwnedHook(&hook, hook.orig_bytes,hook.orig_len)) {
        FlushInstructionCache(g_hProcess,(LPCVOID)hook.target_address,hook.orig_len);hook.is_patched=0;
    }
    // Remote pages remain allocated until game exit, for any in-flight call.
    ReleaseSRWLockExclusive(&g_NpcSpeedLock);
}

static void MaintainNpcSpeed(uintptr_t kingdom) {
    AcquireSRWLockExclusive(&g_NpcSpeedLock);
    if (g_NpcSpeedMultiplier==1.f) { ReleaseSRWLockExclusive(&g_NpcSpeedLock);return; }
    NpcSpeedTable table={};table.multiplier=g_NpcSpeedMultiplier;
    std::vector<NpcHashSlot> citizens,greedArchers,greedGolems;
    std::vector<uintptr_t> excluded;
    bool ready=IsValidUserPtr(kingdom) && Core_ReadPtr(kingdom+0x10) &&
        ReadNpcSet(Core_ReadPtr(kingdom+0x1F8),citizens) &&
        ReadNpcSet(Core_ReadPtr(kingdom+0x238),greedArchers) &&
        ReadNpcSet(Core_ReadPtr(kingdom+0x240),greedGolems);
    if (ready) {
        for (const auto* enemies : {&greedArchers, &greedGolems}) {
            for (const auto& slot : *enemies) {
                if (slot.hash<0 || !IsValidUserPtr(slot.value)) continue;
                uintptr_t native=Core_ReadPtr(slot.value+0x10);
                uintptr_t owner=native ? Core_ReadPtr(native+0x20) : 0;
                if (owner) excluded.push_back(owner);
            }
        }
        for (int i=0;i<2;++i) {
            uintptr_t player=Core_ReadPtr(kingdom+0x80+i*8),native=player ? Core_ReadPtr(player+0x10) : 0;
            uintptr_t owner=native ? Core_ReadPtr(native+0x20) : 0;
            if (owner) excluded.push_back(owner);
        }
        std::sort(excluded.begin(),excluded.end());
        uintptr_t checkedCharacterClass=0,checkedMoverClass=0;
        for (const auto& slot:citizens) {
            uintptr_t character=slot.value;
            if (slot.hash<0 || !IsValidUserPtr(character)) continue;
            uintptr_t native=Core_ReadPtr(character+0x10),owner=native ? Core_ReadPtr(native+0x20) : 0;
            if (!owner || std::binary_search(excluded.begin(),excluded.end(),owner)) continue;
            uintptr_t klass=Core_ReadPtr(character);
            if (klass!=checkedCharacterClass) {
                if (!NpcTypeHasField(character,"Character","_mover",0xD0)) continue;
                checkedCharacterClass=klass;
            }
            uintptr_t mover=Core_ReadPtr(character+0xD0),moverNative=mover ? Core_ReadPtr(mover+0x10) : 0;
            if (!IsValidUserPtr(moverNative) || Core_ReadPtr(moverNative+0x20)!=owner) continue;
            klass=Core_ReadPtr(mover);
            if (klass!=checkedMoverClass) {
                if (!NpcTypeHasField(mover,"Mover","_multiplier",0x34)) continue;
                checkedMoverClass=klass;
            }
            table.entries[table.count++]={mover,moverNative};
        }
        std::sort(table.entries,table.entries+table.count,[](const NpcSpeedEntry& a,const NpcSpeedEntry& b){return a.mover<b.mover;});
        table.count=(uint32_t)(std::unique(table.entries,table.entries+table.count,
            [](const NpcSpeedEntry& a,const NpcSpeedEntry& b){return a.mover==b.mover;})-table.entries);
    }
    if (ready && InstallNpcSpeedGate()) PublishNpcTable(table);
    else if (g_NpcSpeedRemote) { table.count=0;PublishNpcTable(table); }
    ReleaseSRWLockExclusive(&g_NpcSpeedLock);
}
