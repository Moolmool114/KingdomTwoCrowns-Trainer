// Production maintenance/restoration on this process's artificial objects only.
#include "../trainer_core.cpp"
EXPORT_API int __cdecl ProbeSummonProtection(int ghost) {
    g_hProcess=GetCurrentProcess();g_CitizenProtectionCount=0;g_CheatEnabled[10]=1;
    alignas(8) uint8_t kingdom[0x300]={},set[0x40]={},slots[0x80]={},character[0x110]={},damage[0x120]={};
    alignas(8) uint8_t native[0x40]={},go[0x60]={},components[32]={},component[0x40]={},managed[0x20]={},klass[0x140]={},parent[0x140]={};
    auto put=[](void* p,int at,uintptr_t v){memcpy((char*)p+at,&v,8);};
    uintptr_t handle=(uintptr_t)managed;
    put(kingdom,0x1F8,(uintptr_t)set);put(set,0x18,(uintptr_t)slots);*(int*)(set+0x24)=1;
    put(slots,0x28,(uintptr_t)character);put(character,0x10,(uintptr_t)native);
    put(character,0xC8,(uintptr_t)damage);put(damage,0x10,123);
    put(native,0x20,(uintptr_t)go);put(go,0x20,(uintptr_t)components);*(int*)(go+0x30)=1;
    put(components,8,(uintptr_t)component);put(component,0x18,(uintptr_t)&handle);
    put(managed,0,(uintptr_t)klass);put(klass,0x10,(uintptr_t)(ghost?"WarriorGhost":"Character"));
    if(ghost==2) {
        put(klass,0x10,(uintptr_t)"WarriorGhostLeaderGreece");
        put(klass,0x58,(uintptr_t)parent);put(parent,0x10,(uintptr_t)"HelsGhost");
    }
    if(ghost==3)*(int*)(go+0x30)=97;
    character[0x6C]=1;
    MaintainCitizenProtection((uintptr_t)kingdom);
    int result=(damage[0x100]?1:0)|(character[0x41]?2:0)|(!character[0x6C]?4:0);
    if(!RestoreCitizenProtection())return -99;
    if(damage[0x100] || character[0x41] || character[0x6C]!=1)return -98;
    g_CheatEnabled[10]=0;
    return result;
}
