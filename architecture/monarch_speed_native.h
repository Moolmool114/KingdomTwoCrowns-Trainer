#pragma once

enum MonarchSpeedStatus : int {
    SpeedNoPlayer=1, SpeedPeer=2, SpeedOwnerUnknown=3, SpeedNoMount=4,
    SpeedUnreadable=5, SpeedCacheFull=6, SpeedConfirmed=7, SpeedWriteUnconfirmed=8,
    SpeedObserved=9
};

struct MonarchSpeedPlayer {
    int status=SpeedNoPlayer;
    float walk=0,run=0;
};

// Fixed, pointer-free receipt shared with the Python interface.
struct MonarchSpeedReport {
    float active_multiplier=1;
    int coop=-1,rollback=-1;
    MonarchSpeedPlayer players[2];
};
static_assert(sizeof(MonarchSpeedReport)==36);

struct SteedSpeedEntry {
    uintptr_t mount=0,native=0;
    float base[2]={},applied[2]={};
    unsigned owned=0;
};
static SteedSpeedEntry g_SteedCache[64];
static bool WriteSteedSpeedField(const SteedSpeedEntry& entry,int index,float previous,float desired);
static bool SteedPageReleased(uintptr_t address);

struct MonarchFreshReads {
    const int previous=g_HUDReadActive;
    MonarchFreshReads(){g_HUDReadActive=0;}
    ~MonarchFreshReads(){g_HUDReadActive=previous;}
};

struct LocalSteed {
    uintptr_t player=0,playerNative=0,mount=0,native=0;
};

static LocalSteed ReadLocalSteed(uintptr_t kingdom,int index,MonarchSpeedPlayer& row) {
    if(!IsValidUserPtr(kingdom))return {};
    LocalSteed target;
    if(!Core_ReadProcessMem(kingdom+0x80+index*8,&target.player,sizeof(target.player))) {
        row.status=SpeedOwnerUnknown;return {};
    }
    if(!IsValidUserPtr(target.player))return {};
    if(!Core_ReadProcessMem(target.player+0x10,&target.playerNative,sizeof(target.playerNative))) {
        row.status=SpeedOwnerUnknown;return {};
    }
    if(!IsValidUserPtr(target.playerNative))return {};
    uint8_t local=255;
    if(!Core_ReadProcessMem(target.player+0x220,&local,1) || local>1) {
        row.status=SpeedOwnerUnknown;return {};
    }
    if(!local) {row.status=SpeedPeer;return {};}
    if(!Core_ReadProcessMem(target.player+0x1B8,&target.mount,sizeof(target.mount)) ||
       (IsValidUserPtr(target.mount) && !Core_ReadProcessMem(target.mount+0x10,&target.native,sizeof(target.native)))) {
        row.status=SpeedOwnerUnknown;return {};
    }
    if(!IsValidUserPtr(target.native)) {row.status=SpeedNoMount;return {};}
    return target;
}

static bool StillOwnsSteed(uintptr_t kingdom,int index,const LocalSteed& target) {
    uint8_t local=0;
    return Core_ReadPtr(kingdom+0x80+index*8)==target.player &&
        Core_ReadPtr(target.player+0x10)==target.playerNative &&
        Core_ReadProcessMem(target.player+0x220,&local,1) && local==1 &&
        Core_ReadPtr(target.player+0x1B8)==target.mount && Core_ReadPtr(target.mount+0x10)==target.native;
}

static bool ReadSteedSpeed(uintptr_t mount,float (&speed)[2]) {
    return Core_ReadProcessMem(mount+0x170,speed,sizeof(speed)) &&
        isfinite(speed[0]) && isfinite(speed[1]) && speed[0]>0 && speed[1]>0;
}

static SteedSpeedEntry* FindSteedSpeed(const LocalSteed& target) {
    for(auto& entry:g_SteedCache)
        if(entry.mount==target.mount && entry.native==target.native)return &entry;
    return nullptr;
}

static bool RestoreSteedEntry(SteedSpeedEntry& entry) {
    if(!entry.owned)return true;
    uintptr_t native=0;
    if(!Core_ReadProcessMem(entry.mount+0x10,&native,sizeof(native))) {
        // Unity can already have freed the old object on a scene change.
        if(SteedPageReleased(entry.mount)) {
            entry={};return true;
        }
        return false;
    }
    if(native!=entry.native){entry={};return true;}
    for(int i=0;i<2;++i) {
        unsigned mark=1u<<i;
        if(!(entry.owned&mark))continue;
        uintptr_t address=entry.mount+0x170+i*sizeof(float);
        float seen=0;
        if(!Core_ReadProcessMem(address,&seen,sizeof(seen)))continue;
        if(seen!=entry.applied[i] || seen==entry.base[i]) {entry.owned&=~mark;continue;}
        if(WriteSteedSpeedField(entry,i,seen,entry.base[i]) &&
           Core_ReadProcessMem(address,&seen,sizeof(seen)) && seen==entry.base[i])entry.owned&=~mark;
    }
    return !entry.owned;
}

static bool RestoreAllMonarchSpeeds() {
    MonarchFreshReads fresh;
    bool restored=true;
    for(auto& entry:g_SteedCache)if(!RestoreSteedEntry(entry))restored=false;
    return restored;
}

static bool ApplySteedSpeed(uintptr_t kingdom,int index,const LocalSteed& target,float factor,MonarchSpeedPlayer& row) {
    float before[2]={};
    if(!ReadSteedSpeed(target.mount,before)) {row.status=SpeedUnreadable;return false;}
    row.walk=before[0];row.run=before[1];
    SteedSpeedEntry* entry=FindSteedSpeed(target);
    if(!entry || !entry->owned) {
        if(before[0]<.5f || before[0]>12.f || before[1]<1.f || before[1]>20.f) {
            row.status=SpeedUnreadable;return false;
        }
        if(!entry)for(auto& slot:g_SteedCache)if(!slot.owned){entry=&slot;break;}
        if(!entry) {row.status=SpeedCacheFull;return false;}
        *entry={target.mount,target.native,{before[0],before[1]},{},0};
    }
    float values[]={entry->base[0]*factor,entry->base[1]*factor};
    if(fabsf(before[0]-values[0])<=.0001f && fabsf(before[1]-values[1])<=.0001f) {
        row.status=SpeedConfirmed;return true;
    }
    if(!StillOwnsSteed(kingdom,index,target)) {row.status=SpeedOwnerUnknown;return false;}
    bool wrote=false,okay=true;
    for(int i=0;i<2;++i) {
        if(fabsf(before[i]-values[i])<=.0001f)continue;
        wrote=true;
        if(!WriteSteedSpeedField(*entry,i,before[i],values[i])) {
            okay=false;
            float check=0;
            if(!Core_ReadProcessMem(target.mount+0x170+i*sizeof(float),&check,sizeof(check)) || check!=values[i])continue;
        }
        entry->applied[i]=values[i];entry->owned|=1u<<i;
    }
    float observed[2]={before[0],before[1]};
    if(wrote && !ReadSteedSpeed(target.mount,observed))okay=false;
    if(wrote && !StillOwnsSteed(kingdom,index,target))okay=false;
    row.walk=observed[0];row.run=observed[1];
    okay=okay && fabsf(observed[0]-values[0])<=.0001f && fabsf(observed[1]-values[1])<=.0001f;
    row.status=okay?SpeedConfirmed:SpeedWriteUnconfirmed;
    return okay;
}

static bool UpdateMonarchSpeeds(uintptr_t kingdom,float factor,MonarchSpeedReport& result,bool singlePlayer=false) {
    MonarchFreshReads fresh;
    LocalSteed targets[2];
    for(int index=0;index<(singlePlayer?1:2);++index)targets[index]=ReadLocalSteed(kingdom,index,result.players[index]);
    bool applied=false,failed=false;
    // Release mounts left behind by a swap or a player leaving local co-op.
    for(auto& entry:g_SteedCache) {
        if(!entry.owned)continue;
        if((entry.mount==targets[0].mount && entry.native==targets[0].native) ||
           (entry.mount==targets[1].mount && entry.native==targets[1].native))continue;
        if(result.players[0].status==SpeedOwnerUnknown || result.players[1].status==SpeedOwnerUnknown)continue;
        if(!RestoreSteedEntry(entry))failed=true;
    }
    for(int index=0;index<2;++index) {
        if(!targets[index].mount)continue;
        if(targets[index].mount==g_PluginMount.mount && targets[index].native==g_PluginMount.native)continue;
        if(ApplySteedSpeed(kingdom,index,targets[index],factor,result.players[index]))applied=true;
        else failed=true;
    }
    return applied && !failed;
}

static void ObserveMonarchSpeeds(uintptr_t kingdom,MonarchSpeedReport& result,bool singlePlayer=false) {
    MonarchFreshReads fresh;
    for(int index=0;index<(singlePlayer?1:2);++index) {
        auto& row=result.players[index];
        auto target=ReadLocalSteed(kingdom,index,row);
        if(!target.mount)continue;
        float speed[2]={};
        if(!ReadSteedSpeed(target.mount,speed) || !StillOwnsSteed(kingdom,index,target)) {
            row.status=SpeedUnreadable;continue;
        }
        row={SpeedObserved,speed[0],speed[1]};
    }
}
