// Runs the assembled production teleport code in this process, never in the game.
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include "native_bridge_generated.h"
#include "teleport_offsets.h"
struct Vec3 { float x,y,z; };
struct Transform { Vec3 position; };
struct Request {
    uint64_t player,steed,camera,getTransform,getPosition,setPosition,getGameObject,setTargetInfo,runtimeInvoke;
    float x,y;
    uint64_t kingdom,resolverContext,resolveLocation;
    int location,query;
};
static_assert(sizeof(Request)==0x70,"production payload layout");
static uint8_t player[0x400],mount[0x400],camera[0x200],kingdom[0x400];
static Transform pt,mt,ct;
static int calls,moves,problems,checks;
static bool cameraException,missingGameObject;
static uint64_t resolved;
static void* gameObject=(void*)0x12345678;
static void* methodInfo=(void*)0x23456789;
template<typename T> static T& at(void* p,size_t offset) { return *(T*)((uint8_t*)p+offset); }
static void check(bool success,const char* message) {
    ++checks;if(!success){++problems;fprintf(stderr,"FAIL: %s\n",message);}
}
static void* __cdecl getTransform(void* object,void*) {
    if(object==player)return &pt;if(object==mount)return &mt;if(object==camera)return &ct;
    check(false,"only verified objects reach transform API");return nullptr;
}
static Vec3* __cdecl getPosition(Vec3* out,Transform* t,void*) { *out=t->position;return out; }
static void __cdecl setPosition(Transform* t,Vec3* v,void*) { ++moves;t->position=*v; }
static void* __cdecl getGameObject(void* object,void*) {
    check(object==player,"game object belongs to monarch");return missingGameObject?nullptr:gameObject;
}
static void* __cdecl invoke(void* info,void* object,void** args,void** exception) {
    ++calls;
    check(info==methodInfo && object==camera,"validated camera MethodInfo/object");
    // IL2CPP takes reference objects directly, not the address of an object slot.
    check(args[0]==gameObject,"reference argument uses direct GameObject pointer");
    for(int i=1;i<4;++i)check(args[i] && *(uint8_t*)args[i]==1,"bool arguments use value addresses");
    if(cameraException)*exception=(void*)0x34567890;
    return nullptr;
}
static uint64_t __cdecl resolve(void*,int,void*) { return resolved; }
static void reset(Request* r) {
    memset(player,0,sizeof(player));memset(mount,0,sizeof(mount));memset(camera,0,sizeof(camera));memset(kingdom,0,sizeof(kingdom));
    at<void*>(player,0x10)=player;at<void*>(mount,0x10)=mount;at<void*>(camera,0x10)=camera;
    at<void*>(player,0x190)=mount;at<void*>(kingdom,0x80)=player;
    pt.position={1,2,3};mt.position={1,2,3};ct.position={1,8,-10};
    at<Vec3>(camera,0xB8)={3,4,5};at<float>(camera,0x20)=11;at<float>(camera,0x24)=12;
    calls=moves=0;cameraException=missingGameObject=false;resolved=0;
    *r={(uint64_t)player,(uint64_t)mount,(uint64_t)camera,(uint64_t)getTransform,(uint64_t)getPosition,
        (uint64_t)setPosition,(uint64_t)getGameObject,(uint64_t)methodInfo,(uint64_t)invoke,50,0,(uint64_t)kingdom,
        0,(uint64_t)resolve,1,0};
}
int main() {
    auto code=(uint8_t*)VirtualAlloc(nullptr,0x4000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE);
    if(!code)return 2;
    memcpy(code+0x80,s_MainThreadStubTemplate,sizeof(s_MainThreadStubTemplate));
    FlushInstructionCache(GetCurrentProcess(),code,0x4000);
    auto r=(Request*)(code+0x800);
    auto teleport=(int(__cdecl*)())(code+TELEPORT_OFFSET);
    auto landmark=(int(__cdecl*)())(code+LANDMARK_OFFSET);
    reset(r);check(teleport()==1,"normal teleport succeeds with missing cosmetic effect components");
    check(calls==1 && moves==3,"one camera invoke, three position writes");
    check(pt.position.x==50 && mt.position.x==50 && ct.position.x==50,"rider mount camera aligned");
    check(pt.position.y==2 && ct.position.y==8,"zero target Y preserves ground and camera height");
    check(at<float>(camera,0x74)==50 && at<float>(camera,0xDC)==50,"camera target and smoothed position synchronized");
    check(at<Vec3>(camera,0xB8).x==0 && at<Vec3>(camera,0xB8).y==0 && at<Vec3>(camera,0xB8).z==0,"camera vector velocity reset");
    check(at<float>(camera,0x20)==11 && at<float>(camera,0x24)==12,"camera lead and unrelated fields preserved");
    reset(r);r->y=.88f;check(teleport()==1 && pt.position.y==.88f && mt.position.y==.88f,"campfire ground reset");
    reset(r);at<void*>(player,0x190)=nullptr;check(teleport()==-3 && !moves && !calls,"mount transition cancels before movement");
    reset(r);at<void*>(kingdom,0x80)=mount;check(teleport()==-3 && !moves && !calls,"scene player mismatch cancels");
    reset(r);at<void*>(player,0x10)=nullptr;check(teleport()==-3 && !moves && !calls,"destroyed player cancels");
    reset(r);at<void*>(mount,0x10)=nullptr;check(teleport()==-3 && !moves && !calls,"destroyed mount cancels");
    reset(r);at<void*>(camera,0x10)=nullptr;check(teleport()==-3 && !moves && !calls,"destroyed camera cancels");
    reset(r);missingGameObject=true;check(teleport()==-3 && !moves && !calls,"missing player GameObject cancels");
    reset(r);cameraException=true;check(teleport()==-6 && calls==1 && moves==2,"managed exception becomes failure without another movement");
    check(pt.position.x==50 && mt.position.x==50 && ct.position.x==1 && at<float>(camera,0x74)==0,"exception leaves camera writes untouched");
    reset(r);r->steed=0;at<void*>(player,0x190)=nullptr;check(teleport()==1 && moves==2,"unmounted player supported");
    reset(r);r->query=1;float destination=-25;uint32_t bits;memcpy(&bits,&destination,4);resolved=((uint64_t)bits<<32)|1;
    check(landmark()==1 && r->x==-25 && !calls && !moves,"query uses original resolver without moving");
    reset(r);resolved=((uint64_t)bits<<32)|1;check(landmark()==1 && pt.position.x==-25 && calls==1,"workshop landmark uses protected teleport too");
    reset(r);check(landmark()==-4 && !moves,"missing landmark does not teleport");
    reset(r);resolved=((uint64_t)0x7FC00000<<32)|1;check(landmark()==-4 && !moves,"NaN landmark rejected");
    VirtualFree(code,0,MEM_RELEASE);
    printf("{\"checks\":%d,\"failures\":%d,\"game_operations\":false,\"production_asm\":true}\n",checks,problems);
    return problems?1:0;
}
