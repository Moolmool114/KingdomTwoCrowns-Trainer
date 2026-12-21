#pragma once

static bool NativeBytesEqual(uintptr_t at,const void* bytes,size_t size) {
    if(!size || size>64)return false;
    uint8_t actual[64]={};
    return Core_ReadProcessMem(at,actual,size) && !memcmp(actual,bytes,size);
}

// Keep the whole original span, including bytes beyond a short patch. A failed
// API call can still have published bytes; ownership is determined by readback.
static BOOL WriteOwnedHook(HookResolved* hook,const void* input,size_t size) {
    if(!hook || !hook->target_address || hook->orig_len<=0 || hook->orig_len>64 || size>(size_t)hook->orig_len)return FALSE;
    uint8_t before[64]={},desired[64]={},actual[64]={};size_t length=hook->orig_len;
    if(!Core_ReadProcessMem(hook->target_address,before,length))return FALSE;
    bool original=!memcmp(before,hook->orig_bytes,length);
    if(!original && !(hook->owned_len==(int)length && !memcmp(before,hook->owned_bytes,length))) {
        SetNativeMessage("Hook %d changed outside this core; restore not confirmed",hook->id);return FALSE;
    }
    memcpy(desired,hook->orig_bytes,length);memcpy(desired,input,size);
    if(!memcmp(before,desired,length)) {
        hook->is_patched=memcmp(desired,hook->orig_bytes,length)!=0;
        hook->owned_len=hook->is_patched?(int)length:0;
        if(hook->owned_len)memcpy(hook->owned_bytes,desired,length);
        return TRUE;
    }
    BOOL written=Core_WriteProcessMem(hook->target_address,input,size);
    bool read=Core_ReadProcessMem(hook->target_address,actual,length)!=0;
    bool confirmed=read && !memcmp(actual,desired,length);
    // Preserve the last known published span even if the write failed after
    // changing bytes, so close/rollback can retry without adopting another mod.
    if(read) {
        bool ours=true;
        for(size_t i=0;i<length;++i)if(actual[i]!=before[i] && actual[i]!=desired[i])ours=false;
        if(ours) {
            hook->is_patched=memcmp(actual,hook->orig_bytes,length)!=0;
            hook->owned_len=hook->is_patched?(int)length:0;
            if(hook->owned_len)memcpy(hook->owned_bytes,actual,length);
        } else hook->is_patched=1;
    } else {
        hook->is_patched=1;hook->owned_len=(int)length;memcpy(hook->owned_bytes,desired,length);
    }
    BOOL flushed=confirmed?FlushInstructionCache(g_hProcess,(LPCVOID)hook->target_address,length):FALSE;
    return written && confirmed && flushed;
}

static BOOL RestoreOwnedHook(HookResolved* hook) {
    if(!hook->is_patched)return TRUE;
    return WriteOwnedHook(hook,hook->orig_bytes,hook->orig_len);
}
