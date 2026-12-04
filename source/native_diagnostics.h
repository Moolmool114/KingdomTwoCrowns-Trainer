#pragma once
#include <stdarg.h>

struct NativeDiagnosticEvent {
    uint64_t sequence, tick;
    DWORD win32;
    int operation;
    char message[256];
};
static SRWLOCK g_NativeDiagnosticLock=SRWLOCK_INIT;
static NativeDiagnosticEvent g_NativeDiagnosticEvents[16]={};
static uint64_t g_NativeDiagnosticSequence=0;
static char g_LastErrorMsg[256]="OK";
static DWORD g_LastNativeCode=0;
static int g_LastNativeOperation=-1;
static __declspec(thread) int g_NativeOperation=-1;
static __declspec(thread) char g_OperationMessage[256]={};
static __declspec(thread) DWORD g_OperationCode=0;

static void PublishNativeMessage(const char* text,DWORD code=0) {
    AcquireSRWLockExclusive(&g_NativeDiagnosticLock);
    snprintf(g_LastErrorMsg,sizeof(g_LastErrorMsg),"%s",text);
    g_LastNativeCode=code;g_LastNativeOperation=g_NativeOperation;
    NativeDiagnosticEvent& event=g_NativeDiagnosticEvents[g_NativeDiagnosticSequence%16];
    event.sequence=++g_NativeDiagnosticSequence;event.tick=GetTickCount64();
    event.win32=code;event.operation=g_NativeOperation;
    snprintf(event.message,sizeof(event.message),"%s",text);
    ReleaseSRWLockExclusive(&g_NativeDiagnosticLock);
    if(g_NativeOperation>=0) {
        snprintf(g_OperationMessage,sizeof(g_OperationMessage),"%s",text);g_OperationCode=code;
    }
}
static void SetNativeMessage(const char* format,...) {
    char text[256];va_list args;va_start(args,format);
    vsnprintf(text,sizeof(text),format,args);va_end(args);text[255]=0;
    PublishNativeMessage(text);
}
static void SetNativeWin32Error(const char* stage,DWORD code) {
    char text[256];snprintf(text,sizeof(text),"%s failed, Win32=%lu",stage,code);
    PublishNativeMessage(text,code);
}
static void NativeMessageSnapshot(char* out,size_t length) {
    if(!out || !length)return;
    AcquireSRWLockShared(&g_NativeDiagnosticLock);
    snprintf(out,length,"%s",g_LastErrorMsg);
    ReleaseSRWLockShared(&g_NativeDiagnosticLock);
}
struct NativeOperation {
    int previous,id,enable;bool finished;
    char prior[256];DWORD priorCode;
    NativeOperation(int value,int requested):previous(g_NativeOperation),id(value),enable(requested),finished(false) {
        memcpy(prior,g_OperationMessage,sizeof(prior));priorCode=g_OperationCode;
        g_NativeOperation=value;g_OperationMessage[0]=0;g_OperationCode=0;
    }
    void finish(bool success) {
        char text[256];DWORD code=g_OperationCode;
        if(!g_OperationMessage[0] || (!success && !strcmp(g_OperationMessage,"OK")))
            snprintf(text,sizeof(text),"Core_SetCheat id=%d requested=%d %s",id,enable,success?"OK":"failed");
        else snprintf(text,sizeof(text),"%s",g_OperationMessage);
        PublishNativeMessage(text,code);finished=true;
    }
    ~NativeOperation() {
        if(!finished)finish(false);
        g_NativeOperation=previous;memcpy(g_OperationMessage,prior,sizeof(prior));g_OperationCode=priorCode;
    }
};
EXPORT_API uint64_t __cdecl Core_GetErrorSnapshot(char* out,int length,DWORD* win32,int* operation) {
    AcquireSRWLockShared(&g_NativeDiagnosticLock);
    if(out && length>0)snprintf(out,length,"%s",g_LastErrorMsg);
    if(win32)*win32=g_LastNativeCode;if(operation)*operation=g_LastNativeOperation;
    uint64_t sequence=g_NativeDiagnosticSequence;
    ReleaseSRWLockShared(&g_NativeDiagnosticLock);return sequence;
}
EXPORT_API uint64_t __cdecl Core_GetErrorEvent(int newest,char* out,int length,DWORD* win32,int* operation) {
    if(newest<0 || newest>=16)return 0;
    AcquireSRWLockShared(&g_NativeDiagnosticLock);
    uint64_t sequence=0;
    if(g_NativeDiagnosticSequence>(uint64_t)newest) {
        const NativeDiagnosticEvent& event=g_NativeDiagnosticEvents[(g_NativeDiagnosticSequence-1-newest)%16];
        sequence=event.sequence;
        if(out && length>0)snprintf(out,length,"%s",event.message);
        if(win32)*win32=event.win32;if(operation)*operation=event.operation;
    }
    ReleaseSRWLockShared(&g_NativeDiagnosticLock);return sequence;
}
