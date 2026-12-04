"""User-selected report worker only. Bounded local file/OS evidence, no game calls."""
import ctypes as C
from ctypes import wintypes as W
from collections import OrderedDict
from datetime import datetime,timezone
import hashlib
import os
from pathlib import Path,PureWindowsPath
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET

GAME_EXE='kingdomtwocrowns.exe'
MODULE_NAMES=frozenset(('gameassembly.dll','unityplayer.dll','winhttp.dll','version.dll',
    'winmm.dll','dinput8.dll','doorstop.dll','bepinex.dll','coreclr.dll','hostfxr.dll',
    'hostpolicy.dll','mono-2.0-bdwgc.dll'))
LOADER_FILES=('winhttp.dll','version.dll','winmm.dll','dinput8.dll','doorstop_config.ini','doorstop.ini')
_hash_cache=OrderedDict();_hash_lock=threading.Lock()


def _utc():return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def file_identity(path):
    """Only explicitly selected executable/core paths. Never an installed-app scan."""
    result={'status':'unavailable','source':'disk_file_at_export_not_loaded_image_hash'}
    if not path:return dict(result,reason='file_path_unavailable')
    path=Path(path)
    if path.suffix.lower() not in ('.exe','.dll','.pyw'):
        return dict(result,reason='unsupported_file_type')
    try:
        before=path.stat();key=(str(path.resolve()),before.st_size,before.st_mtime_ns)
        if before.st_size>64*1024*1024:return dict(result,reason='hash_size_limit',size=before.st_size)
        with _hash_lock:cached=_hash_cache.get(key)
        if cached:return dict(cached,cache_hit=True)
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(256*1024),b''):digest.update(block)
        after=path.stat()
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
            return dict(result,reason='file_changed_during_hash')
        result.update(status='captured',name=path.name,size=before.st_size,
            modified_at=datetime.fromtimestamp(before.st_mtime,timezone.utc).isoformat(),sha256=digest.hexdigest(),cache_hit=False)
        with _hash_lock:
            _hash_cache[key]=dict(result)
            while len(_hash_cache)>4:_hash_cache.popitem(last=False)
        return result
    except OSError as error:return dict(result,reason='file_unreadable',error_code=getattr(error,'winerror',None) or error.errno)


def loaded_core_path(core):
    """Resolve the module already loaded by this trainer, not a guessed DLL nearby."""
    try:
        handle=getattr(core,'_handle',None)
        if handle and os.name=='nt':
            function=C.WinDLL('kernel32',use_last_error=True).GetModuleFileNameW
            function.argtypes=[W.HMODULE,W.LPWSTR,W.DWORD];function.restype=W.DWORD
            buffer=C.create_unicode_buffer(32768);length=function(handle,buffer,len(buffer))
            if 0<length<len(buffer):return buffer.value,'loaded_module_file_name'
        return getattr(core,'_name',None),'ctypes_requested_path_not_module_verified'
    except Exception:return None,'module_path_unavailable'


def _location(path,game_folder):
    if game_folder and str(Path(path).parent).casefold()==str(Path(game_folder)).casefold():return 'game_directory'
    root=os.environ.get('SystemRoot')
    if root:
        try:Path(path).resolve().relative_to(Path(root).resolve());return 'windows_directory'
        except ValueError:pass
    return 'other_directory'


def loaded_game_modules(pid,game_folder=None):
    result={'source':'manual_toolhelp_snapshot','status':'unavailable','modules':[],
        'scope':'known_game_and_loader_dlls_only_not_proof_of_mod_absence'}
    if not pid:return dict(result,reason='game_not_connected')
    if os.name!='nt':return dict(result,reason='windows_only')
    class Module(C.Structure):
        _fields_=[('dwSize',W.DWORD),('th32ModuleID',W.DWORD),('th32ProcessID',W.DWORD),
            ('GlblcntUsage',W.DWORD),('ProccntUsage',W.DWORD),('modBaseAddr',C.c_void_p),
            ('modBaseSize',W.DWORD),('hModule',W.HMODULE),('szModule',W.WCHAR*256),('szExePath',W.WCHAR*260)]
    api=C.WinDLL('kernel32',use_last_error=True)
    api.CreateToolhelp32Snapshot.argtypes=[W.DWORD,W.DWORD];api.CreateToolhelp32Snapshot.restype=W.HANDLE
    for name in ('Module32FirstW','Module32NextW'):
        function=getattr(api,name);function.argtypes=[W.HANDLE,C.POINTER(Module)];function.restype=W.BOOL
    api.CloseHandle.argtypes=[W.HANDLE];api.CloseHandle.restype=W.BOOL
    snapshot=api.CreateToolhelp32Snapshot(0x18,pid)
    if snapshot in (None,0,C.c_void_p(-1).value):return dict(result,reason='snapshot_failed',error_code=C.get_last_error())
    try:
        row=Module();row.dwSize=C.sizeof(row)
        ok=api.Module32FirstW(snapshot,C.byref(row));seen=0
        if not ok:return dict(result,reason='module_query_failed',error_code=C.get_last_error())
        while ok and seen<512:
            seen+=1;name=row.szModule.lower()
            if name in MODULE_NAMES:result['modules'].append(dict(name=name,size=row.modBaseSize,location=_location(row.szExePath,game_folder)))
            ok=api.Module32NextW(snapshot,C.byref(row))
        error=C.get_last_error() if not ok else 0
        return dict(result,status='captured' if not ok and error==18 else 'partial',enumerated=seen,limit=512,
            reason='module_limit' if ok else None if error==18 else 'module_iteration_failed',error_code=error or None)
    finally:api.CloseHandle(snapshot)


def parse_crash_event(xml):
    """Whitelist fields; never export rendered messages, paths, SID or Computer."""
    if len(xml)>32768:return None
    try:
        root=ET.fromstring(xml);ns={'e':'http://schemas.microsoft.com/win/2004/08/events/event'}
        system=root.find('e:System',ns);data=root.find('e:EventData',ns)
        if system is None or data is None:return None
        provider=system.find('e:Provider',ns);event=system.findtext('e:EventID',None,ns)
        if provider is None or provider.get('Name')!='Application Error' or event!='1000':return None
        fields={row.get('Name'):row.text or '' for row in data}
        app=PureWindowsPath(fields.get('AppName','')).name
        if app.casefold()!=GAME_EXE:return None
        created=system.find('e:TimeCreated',ns)
        result={'source':'Windows_Application_Error_1000','event_id':1000,'app':app,
            'time':created.get('SystemTime') if created is not None else None,
            'correlation':'game_name_and_time_only_not_proof_of_trainer_causation'}
        for name,key in (('ExceptionCode','exception_code'),('FaultingOffset','fault_offset'),('ProcessId','game_pid')):
            text=fields.get(name,'')
            if re.fullmatch(r'(?:0x)?[0-9a-fA-F]{1,16}',text):result[key]=text
        for name,key in (('AppVersion','app_version'),('ModuleVersion','module_version')):
            text=fields.get(name,'')
            if re.fullmatch(r'[0-9.]{1,40}',text):result[key]=text
        module=PureWindowsPath(fields.get('ModuleName','')).name
        if re.fullmatch(r'[A-Za-z0-9_. -]{1,100}',module):result['module']=module
        return result
    except (ET.ParseError,ValueError):return None


def recent_game_crashes():
    """Only this game's Application Error events, last 48h, max 8 summaries."""
    result={'status':'unavailable','source':'manual_windows_event_query','lookback_hours':48,
        'limit':8,'events':[],'absence_is_not_proof_of_no_crash':True}
    if os.name!='nt':return dict(result,reason='windows_only')
    try:
        api=C.WinDLL('wevtapi',use_last_error=True)
        api.EvtQuery.argtypes=[W.HANDLE,W.LPCWSTR,W.LPCWSTR,W.DWORD];api.EvtQuery.restype=W.HANDLE
        api.EvtNext.argtypes=[W.HANDLE,W.DWORD,C.POINTER(W.HANDLE),W.DWORD,W.DWORD,C.POINTER(W.DWORD)];api.EvtNext.restype=W.BOOL
        api.EvtRender.argtypes=[W.HANDLE,W.HANDLE,W.DWORD,W.DWORD,C.c_void_p,C.POINTER(W.DWORD),C.POINTER(W.DWORD)];api.EvtRender.restype=W.BOOL
        api.EvtClose.argtypes=[W.HANDLE];api.EvtClose.restype=W.BOOL
        query="*[System[Provider[@Name='Application Error'] and (EventID=1000) and TimeCreated[timediff(@SystemTime)<=172800000]]] and *[EventData[Data[@Name='AppName']='KingdomTwoCrowns.exe']]"
        handle=api.EvtQuery(None,'Application',query,0x201)
        if not handle:return dict(result,reason='event_query_failed',error_code=C.get_last_error())
        start=time.perf_counter();complete=False;render_failures=0;fetched=0
        try:
            for _ in range(20):
                if time.perf_counter()-start>1.5 or fetched>=8:break
                events=(W.HANDLE*1)();count=W.DWORD()
                if not api.EvtNext(handle,1,events,100,0,C.byref(count)):
                    error=C.get_last_error()
                    if error==259:complete=True;break  # ERROR_NO_MORE_ITEMS
                    if error==1460:continue  # Local event filtering may need another bounded wait.
                    return dict(result,status='partial',reason='event_next_failed',error_code=error)
                event=events[0]
                fetched+=1
                try:
                    used=W.DWORD();properties=W.DWORD()
                    api.EvtRender(None,event,1,0,None,C.byref(used),C.byref(properties))
                    if not 0<used.value<=65536:render_failures+=1;continue
                    buffer=C.create_unicode_buffer((used.value+1)//2)
                    if not api.EvtRender(None,event,1,C.sizeof(buffer),buffer,C.byref(used),C.byref(properties)):
                        render_failures+=1;continue
                    row=parse_crash_event(buffer.value)
                    if row:result['events'].append(row)
                    else:render_failures+=1
                finally:api.EvtClose(event)
            return dict(result,status='captured' if complete and not render_failures else 'partial',
                limit_reached=fetched>=8,complete=complete,unparsed_events=render_failures,
                reason=None if complete else 'event_limit' if fetched>=8 else 'query_time_budget',
                elapsed_ms=round((time.perf_counter()-start)*1000,3))
        finally:api.EvtClose(handle)
    except Exception as error:return dict(result,reason='event_query_unavailable',error_type=type(error).__name__)


def collect_support_evidence(game,build=None,version=None):
    """Only called after the existing diagnostic checkbox is selected."""
    started=time.perf_counter();identity=(getattr(game,'pid',None),getattr(game,'_process_generation',0))
    result={'schema':1,'source':'manual_feedback_worker','captured_at':_utc(),'build':build,'trainer_version':version,
        'process_scope':{'pid':identity[0],'process_generation':identity[1]},
        'privacy':'No full dump, save, account, machine ID, full module paths or unrelated event messages.'}
    def collect(call,*args):
        try:return call(*args)
        except Exception as error:return {'status':'unavailable','error_type':type(error).__name__}
    core_path,resolution=loaded_core_path(getattr(game,'core',None))
    result['core_file']=dict(collect(file_identity,core_path),resolution=resolution)
    trainer=sys.executable if getattr(sys,'frozen',False) else Path(__file__).with_name('KingdomTrainer.pyw')
    result['trainer_file']=collect(file_identity,trainer)
    report=getattr(game,'fingerprint_report',None) or {};folder=report.get('game_directory') or report.get('game_folder')
    # Fingerprint collectors intentionally do not export private directories;
    # resolve from their cached, local-only source if available.
    if not folder and getattr(game,'pid',None):
        try:
            from game_fingerprint import process_directory
            folder=process_directory(game.pid)
        except Exception:pass
    result['loaded_modules']=collect(loaded_game_modules,identity[0] if getattr(game,'h_process',None) else None,folder)
    files=[]
    if folder:
        for name in LOADER_FILES:
            try:files.append({'name':name,'present':(Path(folder)/name).is_file()})
            except OSError:files.append({'name':name,'present':None})
    result['known_loader_files']={'status':'captured' if folder else 'unavailable','files':files,
        'interpretation':'Presence does not prove active modification; absence does not exclude other mods.'}
    if identity!=(getattr(game,'pid',None),getattr(game,'_process_generation',0)):
        result['loaded_modules']={'status':'unavailable','reason':'process_changed_during_capture'}
        result['known_loader_files']={'status':'unavailable','reason':'process_changed_during_capture'}
    result['game_crash_events']=collect(recent_game_crashes)
    if hasattr(game,'native_error_events'):
        result['native_error_events']=collect(game.native_error_events)
    from logging_setup import log_storage_evidence
    result['log_storage']=collect(log_storage_evidence)
    result['elapsed_ms']=round((time.perf_counter()-started)*1000,3)
    return result
