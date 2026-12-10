"""User-selected report worker only. Bounded local file/OS evidence, no game calls."""
import ctypes as C
from ctypes import wintypes as W
from collections import OrderedDict
from datetime import datetime,timezone
import hashlib
import os
from pathlib import Path,PureWindowsPath
import re
import stat
import sys
import threading
import time
import xml.etree.ElementTree as ET

GAME_EXE='kingdomtwocrowns.exe'
MODULE_NAMES=frozenset(('gameassembly.dll','unityplayer.dll','winhttp.dll','version.dll',
    'winmm.dll','dinput8.dll','doorstop.dll','bepinex.dll','bepinex.core.dll','melonloader.dll','coreclr.dll','hostfxr.dll',
    'hostpolicy.dll','mono-2.0-bdwgc.dll'))
LOADER_FILES=('winhttp.dll','version.dll','winmm.dll','dinput8.dll','doorstop_config.ini','doorstop.ini',
              'BepInEx/core/BepInEx.dll','BepInEx/core/BepInEx.Core.dll','MelonLoader/net6/MelonLoader.dll')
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
    if game_folder:
        try:Path(path).resolve().relative_to(Path(game_folder).resolve());return 'game_directory'
        except (OSError,ValueError):pass
    root=os.environ.get('SystemRoot')
    if root:
        try:Path(path).resolve().relative_to(Path(root).resolve());return 'windows_directory'
        except (OSError,ValueError):pass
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


def _observed_game_identity(pid):
    import psutil
    try:
        process=psutil.Process(pid)
        if process.name().casefold()==GAME_EXE:
            return pid,process.create_time()
    except psutil.Error:
        pass
    return None


def loader_file_evidence(folder, source, fingerprint):
    files=[]
    if folder:
        for name in LOADER_FILES:
            try:
                present=stat.S_ISREG((Path(folder)/name).stat().st_mode)
            except (FileNotFoundError,NotADirectoryError):present=False
            except OSError:present=None
            files.append(dict(name=name,present=present))
    else:
        states=fingerprint.get('files') or {}
        if any(name in states for name in LOADER_FILES):
            source='cached_game_fingerprint'
            for name in LOADER_FILES:
                status=(states.get(name) or {}).get('status')
                files.append(dict(name=name,present=True if status=='ok' else False if status=='absent' else None))
    return {'status':'captured' if any(row['present'] is not None for row in files) else 'unavailable',
            'source':source,'files':files,
            'interpretation':'Disk presence and observed process loading are separate evidence.'}


def collect_support_evidence(game,build=None,version=None,*,game_folder=None):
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
    attached=identity[0] if getattr(game,'h_process',None) else None
    find=getattr(game,'find_process',None)
    observed=attached
    if not observed and callable(find):
        try:observed=find()
        except OSError:pass
    observed_identity=_observed_game_identity(observed) if observed and not attached else None
    pid=attached or (observed_identity[0] if observed_identity else None)
    result['process_scope'].update(detected=bool(observed),
        observation='attached' if attached else 'observed_without_attach' if observed else 'not_observed')
    report=getattr(game,'fingerprint_report',None) or getattr(getattr(game,'fingerprint_collector',None),'last_report',None) or {}
    folder=report.get('game_directory') or report.get('game_folder')
    source='known_local_installation' if folder else None
    if not folder:
        from compatibility_checks import resolve_game_installation
        try:folder,source,_=resolve_game_installation(game_folder,pid)
        except (OSError,ValueError):pass
    if observed and not pid:
        result['loaded_modules']={'status':'unavailable','reason':'process_identity_unverified'}
    else:
        result['loaded_modules']=collect(loaded_game_modules,pid,folder)
    if observed_identity is not None and _observed_game_identity(pid)!=observed_identity:
        result['loaded_modules']={'status':'unavailable','reason':'process_changed_during_capture'}
        if source=='running_game_files':folder,source=None,None
    result['known_loader_files']=loader_file_evidence(folder,source,report)
    from monarch_speed import collect_speed_evidence
    result['monarch_speed_now']=collect(collect_speed_evidence,game)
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
