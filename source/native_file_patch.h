#pragma once
// Stage output beside the selected file; never truncate the original on failure.
static bool WritePatchedFileAtomically(const wchar_t* path,const uint8_t* bytes,size_t length) {
    if(!path || wcslen(path)>32600)return false;
    wchar_t temporary[32768];HANDLE file=INVALID_HANDLE_VALUE;
    static LONG serial=0;
    for(int attempt=0;attempt<8 && file==INVALID_HANDLE_VALUE;++attempt) {
        _snwprintf_s(temporary,_countof(temporary),_TRUNCATE,L"%s.crownwatch-%lu-%ld.tmp",path,GetCurrentProcessId(),InterlockedIncrement(&serial));
        file=CreateFileW(temporary,GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
        if(file==INVALID_HANDLE_VALUE && GetLastError()!=ERROR_FILE_EXISTS)break;
    }
    if(file==INVALID_HANDLE_VALUE)return false;
    bool ok=true;DWORD error=0;
    for(size_t at=0;ok && at<length;) {
        DWORD count=(DWORD)min((size_t)(1024*1024),length-at),written=0;
        BOOL returned=WriteFile(file,bytes+at,count,&written,NULL);
        ok=returned && written==count;
        if(!ok)error=returned?ERROR_WRITE_FAULT:GetLastError();
        at+=written;
    }
    if(ok && !FlushFileBuffers(file)){ok=false;error=GetLastError();}
    if(!CloseHandle(file) && ok){ok=false;error=GetLastError();}
    if(ok && !MoveFileExW(temporary,path,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)){ok=false;error=GetLastError();}
    if(!ok){DeleteFileW(temporary);SetLastError(error);}
    return ok;
}
