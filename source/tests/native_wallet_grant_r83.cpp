// Production machine code, artificial IL2CPP objects in THIS process only.
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include "../wallet_grant_generated.h"

struct Fixture {
    unsigned char player[0x300]{}, wallet[0x100]{}, kingdom[0x100]{};
    unsigned char amounts[0x80]{}, dictionary[0x80]{}, entries[0x100]{};
    uint64_t context[64]{};
    uint64_t liveKingdom=0;
    int mode=0, addCalls=0, sendCalls=0, badCalls=0;
};
static Fixture* active=nullptr;
template<class T> static T& field(void* object,int offset) {
    return *reinterpret_cast<T*>(static_cast<unsigned char*>(object)+offset);
}
static void* __fastcall invoke(void* info,void* object,void** args,void** exception) {
    auto& f=*active;
    if(*exception)++f.badCalls; // Both exception slots must start cleared.
    int currency=*static_cast<int*>(args[0]);
    if(currency!=int(f.context[6]))++f.badCalls;
    if(info==reinterpret_cast<void*>(0x1111)) {
        ++f.addCalls;
        if(object!=f.wallet || *static_cast<int*>(args[1])!=int(f.context[7]))++f.badCalls;
        if(f.mode!=4)
            field<int>(f.entries,0x20+currency*16+12)+=int(f.context[7])-(f.mode==6?1:0);
        if(f.mode==4 || f.mode==5)*exception=reinterpret_cast<void*>(0x5555);
        if(f.mode==8)field<uint64_t>(f.player,0xF0)=0;
        if(f.mode==9)field<uint64_t>(f.wallet,0x10)=0;
        if(f.mode==10)f.liveKingdom=0;
        if(f.mode==19)field<uint64_t>(f.kingdom,0x80)=0;
        if(f.mode==20)field<uint64_t>(f.wallet,0x78)=0;
    } else if(info==reinterpret_cast<void*>(0x2222)) {
        ++f.sendCalls;
        if(object!=f.player)++f.badCalls;
        if(f.mode==7)*exception=reinterpret_cast<void*>(0x7777);
    } else ++f.badCalls;
    return nullptr;
}

extern "C" __declspec(dllexport) int __cdecl ProbeGrant(int mode,int currency,int amount,int capacity,
    int before,int otherCurrency,int otherAmount,int64_t* receipt,int* stats) {
    Fixture f;f.mode=mode;active=&f;
    auto p=reinterpret_cast<uint64_t>(f.player),w=reinterpret_cast<uint64_t>(f.wallet),k=reinterpret_cast<uint64_t>(f.kingdom);
    field<uint64_t>(f.player,0x10)=0x1010;
    field<unsigned char>(f.player,0x220)=1;
    field<uint64_t>(f.player,0xF0)=w;
    field<uint64_t>(f.wallet,0x10)=0x2020;
    field<int>(f.wallet,0x54)=capacity;
    field<uint64_t>(f.wallet,0x78)=p;
    field<uint64_t>(f.wallet,0x60)=reinterpret_cast<uint64_t>(f.amounts);
    field<uint64_t>(f.amounts,0x30)=reinterpret_cast<uint64_t>(f.dictionary);
    field<uint64_t>(f.dictionary,0x18)=reinterpret_cast<uint64_t>(f.entries);
    field<int>(f.dictionary,0x20)=8;
    field<uint64_t>(f.entries,0x18)=8;
    for(int index=0;index<8;++index) {
        field<int>(f.entries,0x20+index*16)=index;
        field<int>(f.entries,0x20+index*16+8)=index;
        field<int>(f.entries,0x20+index*16+12)=index==currency?before:(index==otherCurrency?otherAmount:0);
    }
    field<uint64_t>(f.kingdom,0x80)=p;f.liveKingdom=k;
    uint64_t input[]={p,0x1010,w,0x2020,0x1111,0x2222,uint64_t(currency),uint64_t(amount),reinterpret_cast<uint64_t>(&invoke),k};
    memcpy(f.context,input,sizeof(input));f.context[10]=reinterpret_cast<uint64_t>(&f.liveKingdom);
    if(mode==2)field<uint64_t>(f.kingdom,0x80)=0;
    if(mode==3)field<uint64_t>(f.wallet,0x10)=0;
    if(mode==11)field<int>(f.entries,0x20+12)=-1;
    if(mode==12)field<int>(f.entries,0x20+16+8)=0;
    if(mode==13)field<int>(f.dictionary,0x20)=129;
    if(mode==14)field<int>(f.wallet,0x54)=0;
    if(mode==15)field<uint64_t>(f.player,0x10)=0;
    if(mode==16)f.liveKingdom=0;
    if(mode==17)f.context[10]=0;
    if(mode==18) {field<uint64_t>(f.kingdom,0x80)=0;field<uint64_t>(f.kingdom,0x88)=p;}
    if(mode==21)field<int>(f.entries,0x20+8)=8;
    if(mode==22)field<uint64_t>(f.entries,0x18)=7;
    if(mode==23)field<unsigned char>(f.player,0x220)=0;
    if(mode==24)field<uint64_t>(f.wallet,0x78)=0;
    if(mode==25)field<uint64_t>(f.wallet,0x60)=0;
    if(mode==26)field<int>(f.entries,0x20)=-1; // Inactive entry is ignored.
    auto code=VirtualAlloc(nullptr,4096,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE);
    if(!code)return 0;
    memcpy(code,s_WalletGrantTemplate,sizeof(s_WalletGrantTemplate));
    FlushInstructionCache(GetCurrentProcess(),code,sizeof(s_WalletGrantTemplate));
    int64_t result=reinterpret_cast<int64_t(__fastcall*)(void*)>(code)(f.context);
    memcpy(receipt,reinterpret_cast<unsigned char*>(f.context)+0xA0,64);
    stats[0]=f.addCalls;stats[1]=f.sendCalls;stats[2]=f.badCalls;stats[3]=int(result);
    VirtualFree(code,0,MEM_RELEASE);active=nullptr;
    return 1;
}
