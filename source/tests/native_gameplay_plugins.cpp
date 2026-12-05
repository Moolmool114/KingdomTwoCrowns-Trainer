#define CROWNWATCH_NATIVE_TESTS
#include <cassert>
#include <limits>
#include "../trainer_core.cpp"

template<class T, size_t Size>
void put(uint8_t (&record)[Size], size_t at, T value) {
    assert(at+sizeof(T)<=Size);
    memcpy(record+at,&value,sizeof(T));
}

static uintptr_t reject=0;
static bool reject_field(uintptr_t address,const void*,size_t) {return address==reject;}

int main() {
    HANDLE process=GetCurrentProcess();
    assert(DuplicateHandle(process,process,process,&g_hProcess,0,FALSE,DUPLICATE_SAME_ACCESS));
    g_Attached=1;

    uint8_t method[0x28]={},declaration[0xC8]={},rgctx[0x18]={},singleton[0xC0]={},
        managers[0x60]={},klass[0x130]={},field[32]={},type[16]={},
        kingdom[0x90]={},first[0x228]={},second[0x228]={},mount_a[0x180]={},mount_b[0x180]={};
    char managers_name[]="Managers",field_name[]="COOP_ENABLED";
    uintptr_t static_one=(uintptr_t)managers,method_root=(uintptr_t)method;
    uint8_t coop=0;
    g_ManagersInstancePtr=(uintptr_t)&method_root;
    put(method,0x20,(uintptr_t)declaration);put(declaration,0xC0,(uintptr_t)rgctx);
    put(rgctx,0x10,(uintptr_t)singleton);put(singleton,0xB8,(uintptr_t)&static_one);
    put(managers,0,(uintptr_t)klass);put(managers,0x58,(uintptr_t)kingdom);
    put(klass,0x10,(uintptr_t)managers_name);put(klass,0x80,(uintptr_t)field);
    put(klass,0xB8,(uintptr_t)&coop);put(klass,0x124,uint16_t{1});
    put(field,0,(uintptr_t)field_name);put(field,8,(uintptr_t)type);put(field,16,(uintptr_t)klass);
    put(type,8,uint32_t{(2<<16)|0x10});
    put(kingdom,0x80,(uintptr_t)first);put(kingdom,0x88,(uintptr_t)second);
    put(first,0x10,(uintptr_t)first);put(first,0x220,uint8_t{1});
    put(second,0x10,(uintptr_t)second);put(second,0x1B8,(uintptr_t)mount_b);
    put(mount_a,0x10,(uintptr_t)mount_a);put(mount_b,0x10,(uintptr_t)mount_b);
    put(first,0x1B8,(uintptr_t)mount_a);
    put(mount_a,0x170,2.f);put(mount_a,0x174,4.f);
    put(mount_b,0x170,3.f);put(mount_b,0x174,6.f);
    auto set_a=[&](float factor){return Core_SetPluginMountSpeed((uintptr_t)kingdom,(uintptr_t)first,
                                        (uintptr_t)mount_a,(uintptr_t)mount_a,factor);};
    auto a=[&](int offset){return Core_ReadFloat((uintptr_t)mount_a+offset);};
    auto b=[&](int offset){return Core_ReadFloat((uintptr_t)mount_b+offset);};

    assert(!set_a(std::numeric_limits<float>::quiet_NaN()) && !set_a(3.01f));
    assert(!Core_SetPluginMountSpeed((uintptr_t)kingdom,(uintptr_t)second,(uintptr_t)mount_b,(uintptr_t)mount_b,2.f));
    assert(set_a(1.25f) && a(0x170)==2.5f && a(0x174)==5.f && b(0x174)==6.f);
    Core_MaintainHooks();
    assert(a(0x174)==5.f && b(0x174)==6.f);
    coop=1;
    Core_MaintainHooks();
    assert(a(0x174)==4.f && !set_a(2.f) && b(0x174)==6.f);
    coop=0;
    assert(set_a(1.5f));
    put(first,0x1B8,(uintptr_t)mount_b);
    Core_MaintainHooks();
    assert(a(0x174)==4.f && b(0x174)==6.f);
    put(first,0x1B8,(uintptr_t)mount_a);
    assert(set_a(1.25f));
    assert(Core_SetMonarchSpeed(2.f) && a(0x174)==8.f && !set_a(1.25f));
    assert(Core_SetMonarchSpeed(1.f) && a(0x174)==4.f);

    MonarchSpeedReport movement;
    coop=1;
    assert(Core_SetMonarchSpeedWithEvidence(1.5f,&movement));
    assert(movement.coop==1 && movement.players[0].status==SpeedConfirmed && movement.players[1].status==SpeedPeer);
    assert(a(0x174)==6.f && b(0x174)==6.f);
    put(second,0x220,uint8_t{1});
    Core_MaintainHooks();
    assert(Core_ReadMonarchSpeedEvidence(&movement) && movement.players[1].run==9.f);
    assert(Core_SetMonarchSpeedWithEvidence(2.f,&movement));
    assert(movement.players[0].status==SpeedConfirmed && movement.players[1].status==SpeedConfirmed);
    assert(a(0x174)==8.f && b(0x174)==12.f);
    put(first,0x220,uint8_t{0});
    put(kingdom,0x80,uintptr_t{0});
    assert(Core_SetMonarchSpeedWithEvidence(1.5f,&movement)); // Local P2 can act without P1.
    assert(movement.players[0].status==SpeedNoPlayer && movement.players[1].status==SpeedConfirmed);
    assert(a(0x174)==4.f && b(0x174)==9.f);
    reject=(uintptr_t)mount_b+0x174;g_TestRejectWrite=reject_field;
    assert(!Core_SetMonarchSpeedWithEvidence(2.f,&movement));
    assert(movement.active_multiplier==1.5f && movement.players[1].status==SpeedWriteUnconfirmed);
    assert(b(0x170)==4.5f && b(0x174)==9.f);
    g_TestRejectWrite=nullptr;
    assert(Core_SetMonarchSpeedWithEvidence(1.f,&movement) && movement.rollback==1 && b(0x174)==6.f);
    Core_BeginHUDScan();
    assert(b(0x174)==6.f);
    assert(Core_SetMonarchSpeedWithEvidence(1.5f,&movement) && movement.players[1].run==9.f);
    Core_EndHUDScan();
    assert(b(0x174)==9.f && Core_SetMonarchSpeed(1.f) && b(0x174)==6.f);
    coop=0;
    put(first,0x220,uint8_t{1});put(second,0x220,uint8_t{0});
    put(kingdom,0x80,(uintptr_t)first);

    assert(set_a(1.25f));
    reject=(uintptr_t)mount_a+0x174;g_TestRejectWrite=reject_field;
    assert(!Core_ClearPluginMountSpeed() && a(0x170)==2.f && a(0x174)==5.f);
    g_TestRejectWrite=nullptr;
    assert(Core_ClearPluginMountSpeed() && a(0x174)==4.f);
    assert(set_a(1.25f));
    put(mount_a,0x170,2.75f); // Another owner changed only the walking field.
    assert(Core_ClearPluginMountSpeed() && a(0x170)==2.75f && a(0x174)==4.f);
    put(mount_a,0x170,2.f);
    assert(set_a(1.25f));
    Core_Detach();
    assert(!g_Attached);
    float restored[2]={};memcpy(restored,mount_a+0x170,sizeof(restored));
    assert(restored[0]==2.f && restored[1]==4.f);
    puts("Gameplay plugin native restoration and co-op guards verified on the self process.");
}
