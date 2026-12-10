#pragma once
// Only explicit localization actions visit this journal; no HUD/scan maintenance.
struct OwnedLocalizedText {
    uintptr_t address;DWORD pid;SIZE_T size;
    uint8_t original[72],replacement[72];
};
static std::vector<OwnedLocalizedText> g_LocalizedTexts;
static SRWLOCK g_LocalizationLock=SRWLOCK_INIT;
static const size_t MAX_LOCALIZED_TEXTS=4096;
struct LocalizationGuard {
    LocalizationGuard(){AcquireSRWLockExclusive(&g_LocalizationLock);}
    ~LocalizationGuard(){ReleaseSRWLockExclusive(&g_LocalizationLock);}
};
static bool WriteOwnedLocalization(uintptr_t address,const uint8_t* before,const uint8_t* after,SIZE_T size) {
    if(!size || size>72 || g_LocalizedTexts.size()>=MAX_LOCALIZED_TEXTS)return false;
    for(const auto& item:g_LocalizedTexts)if(item.address==address)return false;
    uint8_t current[72]={};
    if(!Core_ReadProcessMem(address,current,size) || memcmp(current,before,size))return false;
    OwnedLocalizedText item={};item.address=address;item.pid=GetProcessId(g_hProcess);item.size=size;
    memcpy(item.original,before,size);memcpy(item.replacement,after,size);
    // Retain ownership even after a short write, so an uncertain write is never
    // followed by a blind full-length scan of unrelated Chinese strings.
    g_LocalizedTexts.push_back(item);
    return Core_WriteProcessMem(address,after,size)!=0;
}
static int RestoreOwnedLocalization() {
    int restored=0;size_t retained=0;
    DWORD pid=GetProcessId(g_hProcess);
    for(size_t i=0;i<g_LocalizedTexts.size();++i) {
        const auto item=g_LocalizedTexts[i];uint8_t current[72]={};
        if(item.pid!=pid)continue;
        bool readable=Core_ReadProcessMem(item.address,current,item.size)!=0;
        if(readable && !memcmp(current,item.original,item.size))continue;
        if(readable && !memcmp(current,item.replacement,item.size) &&
           Core_WriteProcessMem(item.address,item.original,item.size)){++restored;continue;}
        g_LocalizedTexts[retained++]=item;
    }
    g_LocalizedTexts.resize(retained);
    if(retained)SetNativeMessage("Localization restored=%d; unconfirmed owned labels=%llu",restored,(unsigned long long)retained);
    return restored;
}
