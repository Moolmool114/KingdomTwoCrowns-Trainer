"""Local, versioned feature profiles and a read-only save identity sampler."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
from game_compatibility import binding, hud_slot, hud_function
import struct
import tempfile
import threading
import time

# These switches are controlled only by their own buttons, never by profiles.
MEMORY_EXEMPT_CHEATS = frozenset({'preserve_camps'})
MEMORY_EXEMPT_WORKSHOP = frozenset({'BUILD_PRESERVE_FOREST'})

def restoration_mismatches(snapshot,configs,states,unknown,workshop,allowed_workshop):
    """Check the final result, including switches changed by later exclusions."""
    indexed={row['id']:row for row in configs}
    failed=[]
    for key,desired in snapshot['cheats'].items():
        row=indexed.get(key)
        if key in MEMORY_EXEMPT_CHEATS or key=='mouse_pointer' or not row or row.get('deprecated') or 'action_currency' in row or key.startswith('remote_'):continue
        actual=states.get(key)
        if type(actual) is not bool or actual!=desired or key in unknown:failed.append(key)
    for code,desired in snapshot['workshop'].items():
        if code not in MEMORY_EXEMPT_WORKSHOP and code in allowed_workshop and (type(workshop.get(code)) is not bool or workshop[code]!=desired):failed.append(code)
    return failed

def clean_snapshot(value):
    value=value if isinstance(value,dict) else {}
    result={name:{str(k):bool(v) for k,v in (value.get(name) if isinstance(value.get(name),dict) else {}).items() if isinstance(k,str) and isinstance(v,bool)}
        for name in ('cheats','workshop','hud')}
    for key in MEMORY_EXEMPT_CHEATS:result['cheats'].pop(key,None)
    for key in MEMORY_EXEMPT_WORKSHOP:result['workshop'].pop(key,None)
    for name in ('monarch_speed','npc_speed','camp_speed'):
        v=value.get(name,1 if name!='camp_speed' else 4)
        result[name]=float(v) if isinstance(v,(int,float)) and math.isfinite(v) and .1<=v<=100 else 1.
    return result

class FeatureMemory:
    def __init__(self,path):
        self.path=Path(path);self.data={'schema':1,'guard':True,'enabled':False,'mode':'save','profiles':{},'global':{}}
        self.error=''
        self._write_lock=threading.Lock();self._write_revision=0
        try:
            raw=json.loads(self.path.read_text(encoding='utf-8'))
            if raw.get('schema')==1:
                for key in ('guard','enabled'):
                    if isinstance(raw.get(key),bool):self.data[key]=raw[key]
                self.data['mode']='global' if raw.get('mode')=='global' else 'save'
                for key,row in list(raw.get('profiles',{}).items())[-128:]:
                    if isinstance(key,str) and isinstance(row,dict):
                        self.data['profiles'][key]={'label':str(row.get('label','存档'))[:160],
                            'enabled':row.get('enabled',True) is True,'engine':str(row.get('engine','external')),
                            'updated':self._timestamp(row.get('updated',0)),'snapshot':clean_snapshot(row['snapshot']) if row.get('snapshot') else None}
                for key,snapshot in raw.get('global',{}).items():
                    if key in ('external','plugin'):self.data['global'][key]=clean_snapshot(snapshot)
        except FileNotFoundError:pass
        except (OSError,ValueError,TypeError,AttributeError) as error:self.error=str(error)
    @staticmethod
    def _timestamp(value):
        return float(value) if isinstance(value,(int,float)) and math.isfinite(value) and 0<=value<=time.time()+86400 else 0.
    def prepare_write(self):
        with self._write_lock:
            self._write_revision+=1
            return copy.deepcopy(self.data),self._write_revision
    def write_prepared(self,data,revision):
        with self._write_lock:
            if revision!=self._write_revision:return
            self._flush_data(data)
    def flush(self):
        self.write_prepared(*self.prepare_write())
    def _flush_data(self,data):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(prefix='feature-memory-',suffix='.tmp',dir=self.path.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as stream:
                json.dump(data,stream,ensure_ascii=False,indent=2)
                stream.flush()
            os.replace(name,self.path)
        finally:
            if os.path.exists(name):os.unlink(name)
    def visit(self,identity,engine='external'):
        key=engine+':'+identity['key']
        if key not in self.data['profiles']:
            if len(self.data['profiles'])>=128:
                oldest=min(self.data['profiles'],key=lambda k:self.data['profiles'][k].get('updated',0))
                self.data['profiles'].pop(oldest)
            self.data['profiles'][key]={'label':identity['label'],'enabled':True,'engine':engine,'updated':time.time(),'snapshot':None}
        return key
    def remember(self,key,snapshot,engine='external',*,commit_global=True):
        if not self.data['enabled']:return False
        row=self.data['profiles'].get(key)
        if row is None or not row['enabled']:return False
        snapshot=clean_snapshot(snapshot);row.update(snapshot=snapshot,updated=time.time())
        if commit_global:self.data['global'][engine]=copy.deepcopy(snapshot)
        return True
    def recall(self,key,engine='external'):
        if not self.data['enabled']:return None
        row=self.data['profiles'].get(key)
        if row is None or not row['enabled']:return None
        value=self.data['global'].get(engine) if self.data['mode']=='global' else row.get('snapshot')
        return copy.deepcopy(value) if value else None

class SaveIdentityReader:
    """One existing-worker sample per second; no calls into game code or disk I/O."""
    def __init__(self,game):self.game=game;self.slot=0;self.process=None;self.due=0.;self.latest=None;self.campaign=0
    def sample(self,now=None):
        now=time.monotonic() if now is None else now
        g=self.game;process=(g.pid,g.module_base,getattr(g,'_process_generation',0))
        if process!=self.process:
            self.slot=0;self.latest=None;self.due=0.;self.process=process;self.campaign=0
        if now<self.due:return self.latest
        self.due=now+1.
        self.latest=None;self.campaign=0
        if not g.h_process or not g.module_base:self.latest=None;return None
        r=g._get_workshop_runtime()
        if not self.slot and binding(g).hud.attach_layout is not None:
            slot = hud_slot(g, 0x3FA34B0)
            if slot and r.text(g.read_ptr(g.read_ptr(slot) + 0x10)) == 'GlobalSaveData':
                self.slot = slot
            else:
                return None
        if not self.slot:
            # The existing current-save getter references GlobalSaveData's class.
            # Identify the class by name, rather than treating an encoded generic
            # MethodInfo slot as an initialized pointer (the old teleport bug).
            entry = hud_function(g, g.module_base, 0x7B5C40)
            code=g.read_mem(entry,768) or b''
            for i in range(len(code)-7):
                if code[i:i+3] not in (b'\x48\x8b\x05',b'\x48\x8b\x0d'):continue
                slot=entry+i+7+struct.unpack_from('<i',code,i+3)[0]
                klass=g.read_ptr(slot)
                if r.text(g.read_ptr(klass+0x10))=='GlobalSaveData':self.slot=slot;break
        if not self.slot:self.latest=None;return None
        klass=g.read_ptr(self.slot);static=g.read_ptr(klass+0xB8);obj=g.read_ptr(static+8)
        if r.class_name(obj)!='GlobalSaveData':self.latest=None;return None
        fields=r.fields(obj)
        if not all(k in fields for k in ('_currentCampaign','_currentChallenge','campaigns','challenges')):return None
        campaign=g.read_int(obj+fields['_currentCampaign']);challenge=g.read_int(obj+fields['_currentChallenge'])
        challenge=challenge if challenge>0 else 0
        selected=0
        if not challenge:
            collection=g.read_ptr(obj+fields['campaigns']);shape=r.fields(collection)
            count=g.read_int(collection+shape.get('_size',0x18));array=g.read_ptr(collection+shape.get('_items',0x10))
            if 0<=campaign<count<=128:selected=g.read_ptr(array+0x20+campaign*8)
        else:
            collection=g.read_ptr(obj+fields['challenges']);shape=r.fields(collection)
            count=g.read_int(collection+shape.get('_size',0x18));array=g.read_ptr(collection+shape.get('_items',0x10))
            raw=g.read_mem(array+0x20,count*8) if 0<count<=128 else b''
            if raw and len(raw)==count*8:
                for candidate, in struct.iter_unpack('<Q',raw):
                    if r.class_name(candidate)!='CampaignSaveData':continue
                    offset=r.fields(candidate).get('challengeId')
                    if offset is not None and g.read_int(candidate+offset)==challenge:selected=candidate;break
        if r.class_name(selected)!='CampaignSaveData':self.latest=None;return None
        self.campaign=selected
        shape=r.fields(selected);start=shape.get('realStartDateTime');biome=shape.get('biomeIndex')
        if start is None:self.latest=None;return None
        stamp=g.read_mem(selected+start,4)
        if not stamp or stamp==b'\0'*4:self.latest=None;return None
        kind='挑战'+str(challenge) if challenge else '战役'+str(campaign+1)
        theme=g.read_int(selected+biome) if biome is not None else -1
        raw=f'{kind}:{theme}:'.encode()+stamp
        names = {0:'经典',1:'幕府',2:'死亡之地',3:'北欧',5:'奥林匹斯',6:'法老之地'}
        self.latest={'key':hashlib.sha256(raw).hexdigest()[:24],'label':kind+' · '+names.get(theme,'其他主题')}
        return self.latest
