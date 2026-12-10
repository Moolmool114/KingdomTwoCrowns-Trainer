#include <assert.h>
#include <thread>
#include "../trainer_core.cpp"

int main() {
    g_hProcess=GetCurrentProcess();g_Attached=1;
    auto image=(uint8_t*)VirtualAlloc(NULL,8192,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);assert(image);
    auto dos=(IMAGE_DOS_HEADER*)image;dos->e_magic=IMAGE_DOS_SIGNATURE;dos->e_lfanew=0x80;
    auto nt=(IMAGE_NT_HEADERS64*)(image+0x80);nt->Signature=IMAGE_NT_SIGNATURE;
    nt->OptionalHeader.Magic=IMAGE_NT_OPTIONAL_HDR64_MAGIC;nt->OptionalHeader.SizeOfImage=8192;
    nt->OptionalHeader.NumberOfRvaAndSizes=16;nt->OptionalHeader.DataDirectory[0]={0x200,0x100};
    auto dir=(IMAGE_EXPORT_DIRECTORY*)(image+0x200);dir->NumberOfNames=2;dir->NumberOfFunctions=1;
    dir->AddressOfNames=0x340;dir->AddressOfNameOrdinals=0x380;dir->AddressOfFunctions=0x300;
    *(DWORD*)(image+0x300)=0x1000;
    ((DWORD*)(image+0x340))[0]=0x500;((DWORD*)(image+0x340))[1]=0x540;
    ((WORD*)(image+0x380))[0]=0;((WORD*)(image+0x380))[1]=0;
    strcpy((char*)image+0x500,"il2cpp_test");strcpy((char*)image+0x540,"il2cpp_alias");
    assert(FindRemoteExport((uintptr_t)image,"il2cpp_test")==((uintptr_t)image+0x1000));
    assert(FindRemoteExport((uintptr_t)image,"il2cpp_alias")==((uintptr_t)image+0x1000));
    dir->NumberOfNames=0xFFFFFFFF;assert(!FindRemoteExport((uintptr_t)image,"il2cpp_test"));dir->NumberOfNames=2;
    dir->AddressOfFunctions=8190;assert(!FindRemoteExport((uintptr_t)image,"il2cpp_test"));dir->AddressOfFunctions=0x300;
    ((WORD*)(image+0x380))[0]=2;assert(!FindRemoteExport((uintptr_t)image,"il2cpp_test"));((WORD*)(image+0x380))[0]=0;
    *(DWORD*)(image+0x300)=0x250;assert(!FindRemoteExport((uintptr_t)image,"il2cpp_test"));*(DWORD*)(image+0x300)=0x1000;
    DWORD protection;dir->AddressOfFunctions=4096;
    assert(VirtualProtect(image+4096,4096,PAGE_NOACCESS,&protection));
    assert(!FindRemoteExport((uintptr_t)image,"il2cpp_test"));
    assert(VirtualProtect(image+4096,4096,protection,&protection));
    VirtualFree(image,0,MEM_RELEASE);

    auto memory=(uint8_t*)VirtualAlloc(NULL,4096,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);assert(memory);
    memset(memory,0xCC,4096);
    uint8_t original[36]={},translated[36]={};*(int32_t*)original=16;*(int32_t*)translated=2;
    memcpy(original+4,L"DEFEAT GREED NOW",30);memcpy(translated+4,L"\x8425\x5730",4);
    memcpy(memory+32,original,sizeof(original));
    assert(WriteOwnedLocalization((uintptr_t)(memory+32),original,translated,sizeof(original)));
    assert(!memcmp(memory+32,translated,sizeof(original)));
    assert(Core_LocalizeDebugMenu(0)==1);
    assert(!memcmp(memory+32,original,sizeof(original)) && memory[68]==0xCC);
    memcpy(memory+128,translated,sizeof(translated));
    assert(Core_LocalizeDebugMenu(0)==0 && !memcmp(memory+128,translated,sizeof(translated)));
    assert(WriteOwnedLocalization((uintptr_t)(memory+32),original,translated,sizeof(original)));
    memory[40]=0x42;uint8_t modified[36];memcpy(modified,memory+32,36);
    assert(Core_LocalizeDebugMenu(0)==0 && !memcmp(memory+32,modified,36));
    g_LocalizedTexts.clear();VirtualFree(memory,0,MEM_RELEASE);

    char text[256];DWORD code;int operation;
    uint64_t before=Core_GetErrorSnapshot(text,256,&code,&operation);
    auto publish=[](DWORD code){for(int i=0;i<100;++i)SetNativeWin32Error("synthetic native audit",code);};
    std::thread first(publish,5),second(publish,6);first.join();second.join();
    uint64_t after=Core_GetErrorSnapshot(text,256,&code,&operation);
    assert(after==before+200 && (code==5 || code==6));
    assert(Core_GetErrorEvent(15,text,256,&code,&operation)==after-15);
    assert(!Core_GetErrorEvent(16,text,256,&code,&operation));
    assert(!Core_SetCheat(6,1));
    Core_GetErrorSnapshot(text,256,&code,&operation);assert(operation==6 && strstr(text,"failed"));
    g_hProcess=NULL;g_Attached=0;
    puts("R86 native safety: exports, owned text restore, boundaries and diagnostics passed (self-process only)");
    return 0;
}
