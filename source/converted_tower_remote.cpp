// Fixed, single-frame conversion transaction. Managed calls keep their exception boundary.
#include <stdint.h>
#include "converted_tower_layout.h"
typedef uint64_t (__fastcall *CWInvoke)(uint64_t,uint64_t,uint64_t*,uint64_t*);

static __forceinline uint64_t Run(uint64_t* p,unsigned method,uint64_t object,uint64_t* args) {
    p[CW_last_method]=method;
    p[CW_exception]=0;
    return ((CWInvoke)p[CW_invoke])(p[method],object,args,&p[CW_exception]);
}
static __forceinline bool Live(uint64_t obj,uint64_t klass,uint64_t native) {
    return obj && *(uint64_t*)obj==klass && *(uint64_t*)(obj+16)==native && native;
}
static __forceinline bool OldLive(uint64_t* p) {
    return Live(p[CW_old],p[CW_old_class],p[CW_old_native]) &&
        *(uint64_t*)(p[CW_old_native]+32)==p[CW_old_go_native];
}
static __forceinline bool Component(uint64_t object,uint64_t klass,uint64_t owner) {
    return object && *(uint64_t*)object==klass && *(uint64_t*)(object+16) &&
        *(uint64_t*)(*(uint64_t*)(object+16)+32)==owner;
}
static __forceinline void Copy3(uint64_t* to,uint64_t boxed) {
    to[0]=*(uint64_t*)(boxed+16);*(uint32_t*)(to+1)=*(uint32_t*)(boxed+24);
}
static __forceinline void Copy4(uint64_t* to,uint64_t boxed) {
    to[0]=*(uint64_t*)(boxed+16);to[1]=*(uint64_t*)(boxed+24);
}

extern "C" uint64_t __fastcall ConvertedTowerRemote(uint64_t* p) {
    uint64_t a[4],value=0;uint64_t native=0;uint64_t* stock=0;unsigned moved=0;
    if (!p || p[CW_magic]!=CW_MAGIC || p[CW_version]!=1 || !OldLive(p) ||
        *(uint8_t*)(p[CW_old_go_native]+0x47)!=1) return 0;
    p[CW_stage]=1;
    p[CW_old_go]=Run(p,CW_get_go,p[CW_carrier],0);if(p[CW_exception] || !p[CW_old_go])goto rollback;
    p[CW_old_transform]=Run(p,CW_get_transform,p[CW_old_go],0);if(p[CW_exception] || !p[CW_old_transform])goto rollback;
    p[CW_parent]=Run(p,CW_get_parent,p[CW_old_transform],0);if(p[CW_exception])goto rollback;
    value=Run(p,CW_get_position,p[CW_old_transform],0);if(p[CW_exception] || !value)goto rollback;
    Copy3(p+CW_position0,value);
    value=Run(p,CW_get_rotation,p[CW_old_transform],0);if(p[CW_exception] || !value)goto rollback;
    Copy4(p+CW_rotation0,value);
    value=Run(p,CW_get_scale,p[CW_old_transform],0);if(p[CW_exception] || !value)goto rollback;
    Copy3(p+CW_scale0,value);
    p[CW_prefab_go]=Run(p,CW_get_go,p[CW_prefab],0);if(p[CW_exception] || !p[CW_prefab_go])goto rollback;
    a[0]=p[CW_prefab_go];p[CW_swapped_prefab]=Run(p,CW_asset_swap,0,a);
    if(p[CW_exception] || !p[CW_swapped_prefab])goto rollback;
    a[0]=p[CW_swapped_prefab];a[1]=(uint64_t)(p+CW_position0);a[2]=(uint64_t)(p+CW_rotation0);
    p[CW_new_go]=Run(p,CW_instantiate,0,a);if(p[CW_exception] || !p[CW_new_go])goto rollback;
    p[CW_stage]=2;
    p[CW_new_transform]=Run(p,CW_get_transform,p[CW_new_go],0);if(p[CW_exception] || !p[CW_new_transform])goto rollback;
    a[0]=p[CW_parent];a[1]=(uint64_t)(p+CW_zero);Run(p,CW_set_parent,p[CW_new_transform],a);if(p[CW_exception])goto rollback;
    a[0]=(uint64_t)(p+CW_position0);Run(p,CW_set_position,p[CW_new_transform],a);if(p[CW_exception])goto rollback;
    a[0]=(uint64_t)(p+CW_rotation0);Run(p,CW_set_rotation,p[CW_new_transform],a);if(p[CW_exception])goto rollback;
    a[0]=(uint64_t)(p+CW_scale0);Run(p,CW_set_scale,p[CW_new_transform],a);if(p[CW_exception])goto rollback;
    p[CW_register_attempted]=1;
    a[0]=p[CW_new_go];a[1]=(uint64_t)(p+CW_header_id);
    Run(p,CW_register_object,p[CW_postbox],a);if(p[CW_exception])goto rollback;
    native=*(uint64_t*)(p[CW_new_go]+16);
    a[0]=p[CW_stamp_type];p[CW_new_stamp]=Run(p,CW_get_component,p[CW_new_go],a);
    if(p[CW_exception] || !Component(p[CW_new_stamp],p[CW_stamp_class],native))goto rollback;
    p[CW_new_header]=*(uint64_t*)(p[CW_new_stamp]+32);
    if(!p[CW_new_header] || p[CW_new_header]==p[CW_header] ||
       *(uint64_t*)(p[CW_new_header]+24)!=p[CW_new_go] ||
       *(uint16_t*)(p[CW_new_header]+16)==0xFFFF ||
       *(int32_t*)(p[CW_new_header]+48)!=(int32_t)p[CW_header_id])goto rollback;
    a[0]=p[CW_construction_type];p[CW_new_construction]=Run(p,CW_get_component,p[CW_new_go],a);
    if(p[CW_exception] || !p[CW_new_construction])goto rollback;
    native=*(uint64_t*)(p[CW_new_go]+16);
    if(!Component(p[CW_new_construction],p[CW_construction_class],native))goto rollback;
    Run(p,CW_force_complete,p[CW_new_construction],0);if(p[CW_exception])goto rollback;
    if(*(int32_t*)(p[CW_new_construction]+p[CW_build_total_offset])<=0 ||
       !(*(float*)(p[CW_new_construction]+p[CW_build_done_offset])>=
         (float)*(int32_t*)(p[CW_new_construction]+p[CW_build_total_offset])))goto rollback;
    a[0]=p[CW_persistent_type];p[CW_new_persistent]=Run(p,CW_get_component,p[CW_new_go],a);
    if(p[CW_exception] || !Component(p[CW_new_persistent],p[CW_persistent_class],native))goto rollback;
    if(*(uint8_t*)(p[CW_new_persistent]+32)!=1 || *(uint8_t*)(p[CW_new_persistent]+112)!=1)goto rollback;
    a[0]=p[CW_new_persistent];value=Run(p,CW_persistent_contains,p[CW_persistents],a);
    if(p[CW_exception] || !value || *(uint8_t*)(value+16)!=1)goto rollback;
    a[0]=p[CW_tower_type];p[CW_new_tower]=Run(p,CW_get_component,p[CW_new_go],a);
    if(p[CW_exception] || !Component(p[CW_new_tower],p[CW_tower_class],native))goto rollback;
    if(*(int32_t*)(p[CW_new_tower]+p[CW_level_offset])!=(int32_t)p[CW_level])goto rollback;
    a[0]=p[CW_new_tower];value=Run(p,CW_tower_contains,p[CW_tower_registry],a);
    if(p[CW_exception] || !value || *(uint8_t*)(value+16)!=1)goto rollback;
    if(!OldLive(p) || *(uint8_t*)(p[CW_old_go_native]+0x47)!=1)goto rollback;
    // Keep purchased Droppables outside the removed building hierarchy.
    stock=(uint64_t*)p[CW_stock_data];
    for(unsigned i=0;i<(unsigned)p[CW_stock_count];++i) {
        uint64_t* item=stock+i*6;
        if(!Live(item[0],item[1],item[2]) ||
           *(uint64_t*)(p[CW_stock_array]+32+item[3]*8)!=item[0])goto rollback;
        value=Run(p,CW_get_go,item[0],0);if(p[CW_exception] || !value)goto rollback;
        item[4]=Run(p,CW_get_transform,value,0);if(p[CW_exception] || !item[4])goto rollback;
        item[5]=Run(p,CW_get_parent,item[4],0);if(p[CW_exception])goto rollback;
        a[0]=p[CW_parent];a[1]=(uint64_t)(p+CW_one);
        ++moved;
        Run(p,CW_set_parent,item[4],a);if(p[CW_exception])goto rollback;
    }
    p[CW_stage]=3;
    a[0]=p[CW_old_go];Run(p,CW_destroy,0,a);
    if(OldLive(p))goto rollback;
finish_stock:
    for(unsigned i=0;i<(unsigned)p[CW_stock_count];++i) {
        uint64_t* item=((uint64_t*)p[CW_stock_data])+i*6;
        if(!Live(item[0],item[1],item[2]))continue;
        a[0]=(uint64_t)(p+CW_drop_force);a[1]=(uint64_t)(p+CW_drop_policy);
        Run(p,CW_drop_stock,item[0],a);
        if(p[CW_exception])p[CW_stock_drop_exception]=p[CW_exception];
        else ++p[CW_stock_drop_count];
    }
    p[CW_stage]=4;p[CW_result]=1;return 1;
rollback:
    p[CW_primary_method]=p[CW_last_method];
    p[CW_primary_exception]=p[CW_exception];
    // A completed old-object destruction keeps the verified replacement.
    if(p[CW_stage]>=3 && !OldLive(p))goto finish_stock;
    if(p[CW_new_go] && *(uint64_t*)(p[CW_new_go]+16)) {
        a[0]=p[CW_new_go];Run(p,CW_destroy,0,a);
        if(p[CW_exception])p[CW_rollback_exception]=p[CW_exception];
    }
    // RegisterObject(GameObject, HeaderType) allocates a fresh native identity.
    for(unsigned i=0;i<moved;++i) {
        uint64_t* item=stock+i*6;
        if(Live(item[0],item[1],item[2]) && item[4]) {
            a[0]=item[5];a[1]=(uint64_t)(p+CW_one);
            Run(p,CW_set_parent,item[4],a);
            if(p[CW_exception])p[CW_rollback_exception]=p[CW_exception];
        }
    }
    if(OldLive(p) && *(uint8_t*)(p[CW_old_go_native]+0x47)!=1) {
        a[0]=(uint64_t)(p+CW_one);Run(p,CW_set_active,p[CW_old_go],a);
        if(p[CW_exception])p[CW_rollback_exception]=p[CW_exception];
    }
    p[CW_rollback_complete]=OldLive(p) && (!p[CW_new_go] || !*(uint64_t*)(p[CW_new_go]+16)) && !p[CW_rollback_exception];
    p[CW_stage]=p[CW_rollback_complete]?(uint64_t)-2:(uint64_t)-3;return 0;
}
