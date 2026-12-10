"""Action-time failure evidence. No timers, game calls, writes or attach attempts."""
import json
import re
import struct
import time
from game_compatibility import binding, hud_slot
from game_fingerprint import SUPPORTED_GAME_RULES
from runtime_diagnostics import cached_wallet,record_diagnostic_failure,utc_now

# Same unpatched entries as capacity_hook_targets.h. Evidence only, never used
# to decide whether a feature may run. Tests compare this list with production.
CAPACITY_ENTRIES=(
    (0x8A9C60,'48895c2410'),(0x8A6E70,'48895c2408'),(0x8AA590,'48895c2418'),
    (0x8AADE0,'48895c2408'),(0x8A8D90,'48895c2418'),(0x8A7C40,'48895c2408'),
    (0xA75760,'48895c2410'),(0xA76190,'40534883ec40'),(0xA73820,'48895c2408'),
    (0xA75210,'405355564883ec20'),(0xA75BA0,'4053564883ec48'),(0xA73B00,'4889742420'),
    (0x7045D0,'48895c2410'))
CAPACITY_BOUND=(0x8A9D18,'8b43543bf87e')
CAPACITY_ENTRIES_251=(
    (0x21189B0,'4c894c2420'),(0x2113F50,'4c894c2420'),(0x21199A0,'4c894c2420'),
    (0x211A8F0,'4c89442418'),(0x2117360,'4c89442418'),(0x2115680,'4c894c2420'),
    (0x24BE7B0,'4c89442418'),(0x24BFC30,'4889542410'),(0x24BA990,'4c894c2420'),
    (0x24BDD80,'4c894c2420'),(0x24BEF20,'4c89442418'),(0x24BAF10,'4c89442418'),
    (0x1DCA7E0,'4c89442418'))
CAPACITY_BOUND_251=(0x2118AC9,'8b405489442458')
LAYOUT={'TotalCapacity':0x54,'showCurrencyBag':0x51,'_playerRef':0x78,'_currencyBag':0x70}
MONEY_FLAGS=(2,3,4,5,11,25,26)


class EvidenceUnavailable(Exception):pass


class LimitedReader:
    """Small fixed budget on a failed user action, independent of the HUD scan."""
    def __init__(self,game,clock=time.perf_counter):
        self.game=game;self.clock=clock;self.start=clock();self.reads=0;self.bytes=0
    def read(self,address,size):
        if self.reads>=384 or self.bytes+size>24*1024 or self.clock()-self.start>.025:
            raise EvidenceUnavailable('capture_budget_exhausted')
        if not isinstance(address,int) or address<0x10000 or address>=0x0000800000000000:
            raise EvidenceUnavailable('pointer_unavailable')
        self.reads+=1;self.bytes+=size
        raw=self.game.read_mem(address,size)
        if not isinstance(raw,bytes) or len(raw)!=size:raise EvidenceUnavailable('memory_unavailable')
        return raw
    def value(self,address,fmt):return struct.unpack(fmt,self.read(address,struct.calcsize(fmt)))[0]
    def ptr(self,address):return self.value(address,'<Q')
    def name(self,address):
        result=b''
        for offset in range(0,64,16):
            raw=self.read(address+offset,16);result+=raw.split(b'\0',1)[0]
            if b'\0' in raw:return result.decode('utf-8',errors='replace')
        raise EvidenceUnavailable('metadata_name_unavailable')


def native_error(core):
    getter=getattr(core,'Core_GetLastError',None)
    raw=getter() if getter else b''
    return (raw.decode('utf-8',errors='replace') if isinstance(raw,bytes) else str(raw or ''))[:256]


def _metadata(reader,wallet):
    """Break down the production guard without exporting pointers or field data."""
    klass=reader.ptr(wallet);name=reader.name(reader.ptr(klass+0x10))
    namespace=reader.name(reader.ptr(klass+0x18))
    result={'class_is_wallet':name=='Wallet','namespace_is_empty':namespace=='',
        'field_count':None,'owners_match':None,'layout':{},'native_infinite_money':None}
    if name!='Wallet' or namespace:return dict(result,status='unverified',reason='wallet_type_mismatch'),klass
    count=reader.value(klass+0x124,'<H');result['field_count']=count
    if not 0<count<=128:return dict(result,status='unverified',reason='field_count_out_of_range'),klass
    fields=reader.ptr(klass+0x80);raw=reader.read(fields,count*32);flag=[];owners=True
    for i in range(count):
        at=i*32;name_at,kind,owner,offset=struct.unpack_from('<QQQi',raw,at)
        owners=owners and owner==klass
        name=reader.name(name_at)
        if name in LAYOUT:result['layout'][name]={'offset':offset,'expected':LAYOUT[name],'matches':offset==LAYOUT[name]}
        elif name=='<InfiniteMoney>k__BackingField':
            bits=reader.value(kind+8,'<I')
            flag.append(dict(offset=offset,is_static=bool(bits&0x10),is_boolean=((bits>>16)&255)==2))
    result.update(owners_match=owners,static_flag_candidates=flag[:2],static_flag_unique=len(flag)==1)
    layout_ok=all(result['layout'].get(n,{}).get('matches') for n in LAYOUT)
    flag_ok=len(flag)==1 and flag[0]['is_static'] and flag[0]['is_boolean'] and 0<=flag[0]['offset']<256
    if owners and layout_ok and flag_ok:
        static=reader.ptr(klass+0xB8);value=reader.value(static+flag[0]['offset'],'<B') if static else None
        result['native_infinite_money']=bool(value) if value in (0,1) else None
        return dict(result,status='verified' if value in (0,1) else 'unverified',reason=None if value in (0,1) else 'static_flag_unavailable'),klass
    return dict(result,status='unverified',reason='owner_layout_or_static_flag_mismatch'),klass


def _entries(reader,base):
    rows=[]
    layout = binding(reader.game)
    items = (CAPACITY_BOUND_251,)+CAPACITY_ENTRIES_251 if layout.native_layout == 3 else (CAPACITY_BOUND,)+CAPACITY_ENTRIES
    for rva,expected in items:
        rva = layout.layout_rva(rva) if layout.native_layout == 3 else layout.rva(rva)
        row={'rva':hex(rva),'expected_unpatched':expected}
        try:
            actual=reader.read(base+rva,len(bytes.fromhex(expected))).hex()
            row.update(actual=actual,status='original' if actual==expected else 'different')
        except EvidenceUnavailable as error:row.update(status='unavailable',reason=str(error))
        rows.append(row)
    return rows


def _capacity_details(game):
    report=getattr(game,'fingerprint_report',None) or {};compatibility=report.get('compatibility') or {}
    result={'source':'read_only_after_failed_native_request_before_cleanup','cost':{},
        'profile':compatibility.get('profile'),'scope':'capacity_guard_only_not_all_game_memory',
        'limits':{'reads':384,'bytes':24576,'soft_budget_ms':25},
        'interpretation':'Different entry bytes alone do not identify another mod; compare requested state and owned hooks.'}
    if not getattr(game,'h_process',None):return dict(result,status='unavailable',reason='game_not_connected')
    # Evidence must never probe an unverified layout, or affect permission to run.
    if not compatibility.get('verified') or compatibility.get('rule_set')!=SUPPORTED_GAME_RULES:
        return dict(result,status='unavailable',reason='build_not_verified_for_detailed_reads')
    identity=(getattr(game,'pid',None),getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
    lock=getattr(game,'_workshop_lock',None)
    if lock is None or not lock.acquire(blocking=False):return dict(result,status='unavailable',reason='game_operation_busy')
    reader=LimitedReader(game)
    try:
        base=getattr(game,'module_base',None)
        if not base:return dict(result,status='unavailable',reason='module_base_unavailable')
        result['entries']=_entries(reader,base)
        flags={}
        for code in MONEY_FLAGS:
            try:value=game.core.Core_GetCheat(code);flags[str(code)]=bool(value) if value in (0,1) else None
            except Exception:flags[str(code)]=None
        result['observed_core_flags']=flags
        scope=game.scene_identity()
        if not scope:return dict(result,status='partial',reason='scene_not_ready')
        wallets=[];wallet_class=None
        for index in (0,1):
            player=reader.ptr(scope[1]+0x80+index*8)
            if not player or not reader.ptr(player+0x10):continue
            local=reader.value(player+0x220,'<B')
            if local!=1:continue
            wallet=reader.ptr(player+0xF0)
            row={'player':index+1,'status':'unavailable'};wallets.append(row)
            if not wallet or not reader.ptr(wallet+0x10):continue
            row['owner_matches']=reader.ptr(wallet+0x78)==player
            if not row['owner_matches']:continue
            row.update(capacity=reader.value(wallet+0x54,'<i'),physical_display=reader.value(wallet+0x51,'<B'),
                auto_drop=reader.value(player+0x2A8,'<B'))
            try:row['metadata'],wallet_class=_metadata(reader,wallet);row['status']='captured'
            except EvidenceUnavailable as error:row.update(status='partial',reason=str(error))
        result['wallets']=wallets
        # Explain the R49 bug if a future report is compared with the old build.
        # This optional slot is never used for validation or feature control.
        try:
            slot_addr=hud_slot(game, 0x3FF6940) if binding(game).hud.attach_layout is not None else base+0x3FF6940
            value=reader.ptr(slot_addr)
            result['legacy_usage_slot']={'rva':hex(slot_addr-base),'used_by_current_feature':False,
                'state':'null' if value==0 else 'encoded_metadata_value' if value<0x100000000 else 'pointer_candidate',
                'matches_actual_wallet_class':value==wallet_class if wallet_class else None}
        except EvidenceUnavailable as error:result['legacy_usage_slot']={'status':'unavailable','reason':str(error)}
        if identity!=(getattr(game,'pid',None),getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0)) or game.scene_identity()!=scope:
            return dict(source=result['source'],status='unavailable',reason='scene_changed_during_capture')
        return dict(result,status='captured')
    except EvidenceUnavailable as error:return dict(result,status='partial',reason=str(error))
    finally:
        result['cost'].update(read_calls=reader.reads,requested_bytes=reader.bytes,elapsed_ms=round((reader.clock()-reader.start)*1000,3))
        lock.release()


def record_native_failure(game,code,enabled,raw_error=None):
    """Never propagates a collection error into a feature's result or cleanup."""
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary is None:return
        detail=native_error(game.core) if raw_error is None else str(raw_error)[:256]
        match=re.fullmatch(r'Capacity: ([a-z_]+)(?: rva=(0x[0-9A-Fa-f]+))?',detail) if code==26 else None
        reason=match[1] if match else 'native_reason_unavailable' if not detail else 'unclassified_native_message'
        # Only the known capacity namespace proves this message belongs to this
        # operation; generic native messages can be retained from an older call.
        evidence={'feature_id':code,'requested':bool(enabled),'native_success':False,'native_message':detail,
            'reason':reason,'reason_attributed_to_request':bool(match),'pid':getattr(game,'pid',None),
            'native_message_source':'last_error_immediately_at_return_no_native_error_sequence',
            'process_generation':getattr(game,'_process_generation',0),'scene_generation':getattr(game,'_scene_generation',0),
            'cached_wallet':cached_wallet(game,time.monotonic())}
        now=time.monotonic();key=(code,bool(enabled),detail,evidence['pid'],evidence['process_generation'],evidence['scene_generation'])
        previous=getattr(game,'_diagnostic_failure_capture',None)
        if code==26 and (not previous or previous[0]!=key or now-previous[1]>=5):
            evidence['guard_capture']=_capacity_details(game)
        elif code==26:evidence['guard_capture']={'status':'rate_limited','previous_capture_sequence':previous[2],'minimum_interval_s':5}
        event=diary.native_failure(evidence)
        if code==26 and evidence['guard_capture']['status']!='rate_limited':game._diagnostic_failure_capture=(key,now,event['sequence'])
    except Exception as error:record_diagnostic_failure(game,'native_failure_capture',error)


def process_exit_state(handle):
    """One OS query while the existing handle is still open, only on detach."""
    import ctypes as C
    from ctypes import wintypes as W
    result={'source':'GetExitCodeProcess_before_detach','captured_at':utc_now(),'state':'unavailable',
        'exit_code':None,'exit_code_hex':None,'crash_confirmed':None}
    if not handle:return dict(result,reason='no_existing_process_handle')
    try:
        api=C.WinDLL('kernel32',use_last_error=True).GetExitCodeProcess
        api.argtypes=[W.HANDLE,C.POINTER(W.DWORD)];api.restype=W.BOOL
        code=W.DWORD()
        if not api(handle,C.byref(code)):return dict(result,reason='query_failed',error_code=C.get_last_error())
        value=code.value
        if value==259:return dict(result,state='still_active',reason='process_running_at_detach')
        return dict(result,state='exited',exit_code=value,exit_code_hex=f'0x{value:08X}',
            reason='exit_observed_cause_not_proven',exception_code_hint={0xC0000005:'access_violation',0xC0000409:'fail_fast',0xC000001D:'illegal_instruction',0xC00000FD:'stack_overflow'}.get(value))
    except Exception as error:return dict(result,reason='query_unavailable',error_type=type(error).__name__)


def record_process_end(game,reason):
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary is None or not getattr(game,'h_process',None):return
        diary.process_end(dict(process_exit_state(game.h_process),pid=getattr(game,'pid',None),
            process_generation=getattr(game,'_process_generation',0),scene_generation=getattr(game,'_scene_generation',0),
            disconnect_reason=reason))
    except Exception as error:record_diagnostic_failure(game,'process_exit_capture',error)
