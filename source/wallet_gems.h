// R75: allow a zero-balance gem drop only for the local ruler's F3 wallet.
// This is a call-site gate, not a global CurrencyMap getter modification.
static uintptr_t g_GemDropSite=0;
static constexpr uintptr_t kGemDropRva=0x8A793B;
static uint8_t g_GemDropPatch[8]={};
static const uint8_t s_GemDropOriginal[8]={0x85,0xC0,0x0F,0x8E,0xF2,0x02,0x00,0x00};
static BOOL ApplyGemDropGate(bool enabled) {
    uintptr_t site=GameAddress(kGemDropRva);
    uint8_t observed[8]={};
    if (!Core_ReadProcessMem(site,observed,8)) return FALSE;
    if (!enabled) {
        if (memcmp(observed,s_GemDropOriginal,8)==0) {g_GemDropSite=0;return TRUE;}
        if (!g_GemDropSite) return FALSE;
        if (memcmp(observed,g_GemDropPatch,8)!=0) return FALSE;
        if (!Core_WriteProcessMem(site,s_GemDropOriginal,8)) return FALSE;
        FlushInstructionCache(g_hProcess,(LPCVOID)site,8);g_GemDropSite=0;
        return TRUE;
    }
    if (g_GemDropSite) return memcmp(observed,g_GemDropPatch,8)==0;
    if (!g_WalletGate || memcmp(observed,s_GemDropOriginal,8)!=0) return FALSE;
    uintptr_t start=g_WalletGate+0xD00;
    uint8_t code[128]={};int n=0;
    auto byte=[&](uint8_t v){code[n++]=v;};
    auto rel=[&](uint8_t op,uintptr_t target){byte(op);int32_t d=(int32_t)(target-(start+n+4));memcpy(code+n,&d,4);n+=4;};
    byte(0x49);byte(0xBB);memcpy(code+n,&g_WalletGate,8);n+=8;
    byte(0x83);byte(0xFF);byte(1);byte(0x75);int kind=n++;
    byte(0x41);byte(0x83);byte(0x7B);byte(0x20);byte(1);byte(0x75);int flag=n++;
    byte(0x83);byte(0xFD);byte(4);byte(0x73);int policy=n++;
    byte(0x49);byte(0x3B);byte(0x1B);byte(0x74);int p1=n++;
    byte(0x49);byte(0x3B);byte(0x5B);byte(8);byte(0x75);int p2=n++;
    int allow=n;byte(0xB8);byte(1);byte(0);byte(0);byte(0);
    int original=n;code[kind]=(uint8_t)(original-kind-1);code[flag]=(uint8_t)(original-flag-1);
    code[policy]=(uint8_t)(original-policy-1);
    code[p1]=(uint8_t)(allow-p1-1);code[p2]=(uint8_t)(original-p2-1);
    byte(0x85);byte(0xC0);byte(0x0F);rel(0x8E,site+sizeof(s_GemDropOriginal)+0x2F2);
    rel(0xE9,site+8);
    if (!Core_WriteProcessMem(start,code,n)) return FALSE;
    FlushInstructionCache(g_hProcess,(LPCVOID)start,n);
    memset(g_GemDropPatch,0x90,8);g_GemDropPatch[0]=0xE9;
    int32_t delta=(int32_t)(start-site-5);memcpy(g_GemDropPatch+1,&delta,4);
    g_GemDropSite=site; // Preserve ownership even if publication returns unconfirmed.
    if (!Core_WriteProcessMem(site,g_GemDropPatch,8) || !NativeBytesEqual(site,g_GemDropPatch,8)) return FALSE;
    return FlushInstructionCache(g_hProcess,(LPCVOID)site,8);
}
