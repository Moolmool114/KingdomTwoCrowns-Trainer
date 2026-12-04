"""Small manual-export hardware profile. No identifiers, subprocesses or network."""
from copy import deepcopy
from datetime import datetime,timezone
import ctypes as C
import os,platform,sys,threading,time
from diagnostic_report import system_description

_cache=None;_cache_at=0.;_lock=threading.Lock()

def _utc():return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def ui_environment(root,window_state=None):
    result={'screen_width':root.winfo_screenwidth(),'screen_height':root.winfo_screenheight(),
        'tk_scaling':float(root.tk.call('tk','scaling')),'tcl_version':str(root.tk.call('info','patchlevel')),
        'app_dpi':None,'game_window_dpi':None}
    result['hud_font_units']='physical_pixels'
    if os.name=='nt':
        try:
            from ctypes import wintypes as W
            function=C.WinDLL('user32').GetDpiForWindow;function.argtypes=[W.HWND];function.restype=W.UINT
            result['app_dpi']=function(root.winfo_id()) or None
            if window_state and window_state[0]:result['game_window_dpi']=function(window_state[0]) or None
        except (OSError,AttributeError):pass
    result['app_windows_scale_percent']=round(result['app_dpi']/96*100) if result['app_dpi'] else None
    result['game_windows_scale_percent']=round(result['game_window_dpi']/96*100) if result['game_window_dpi'] else None
    return result

def _windows_hardware():
    import winreg
    from ctypes import wintypes as W
    result={'cpu_model':None,'display_adapters':[]}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
            result['cpu_model']=str(winreg.QueryValueEx(key,'ProcessorNameString')[0]).strip()[:120]
    except OSError:pass
    class Device(C.Structure):
        _fields_=[('cb',W.DWORD),('name',W.WCHAR*32),('description',W.WCHAR*128),
                  ('flags',W.DWORD),('device_id',W.WCHAR*128),('device_key',W.WCHAR*128)]
    class Mode(C.Structure):
        _fields_=[('name',W.WCHAR*32),('spec',W.WORD),('driver',W.WORD),('size',W.WORD),('extra',W.WORD),
            ('fields',W.DWORD),('union',W.BYTE*16),('color',W.SHORT),('duplex',W.SHORT),('yres',W.SHORT),
            ('tt',W.SHORT),('collate',W.SHORT),('form',W.WCHAR*32),('pixels',W.WORD),('bits',W.DWORD),
            ('width',W.DWORD),('height',W.DWORD),('display_flags',W.DWORD),('frequency',W.DWORD),
            ('icm_method',W.DWORD),('icm_intent',W.DWORD),('media',W.DWORD),('dither',W.DWORD),
            ('reserved1',W.DWORD),('reserved2',W.DWORD),('pan_width',W.DWORD),('pan_height',W.DWORD)]
    api=C.WinDLL('user32',use_last_error=True)
    devices=api.EnumDisplayDevicesW;devices.argtypes=[W.LPCWSTR,W.DWORD,C.POINTER(Device),W.DWORD];devices.restype=W.BOOL
    settings=api.EnumDisplaySettingsW;settings.argtypes=[W.LPCWSTR,W.DWORD,C.POINTER(Mode)];settings.restype=W.BOOL
    for index in range(8):
        device=Device();device.cb=C.sizeof(device)
        if not devices(None,index,C.byref(device),0):break
        if device.flags&8:continue  # Mirroring pseudo-adapters are not physical GPUs.
        row={'model':device.description[:120],'active':bool(device.flags&1),'primary':bool(device.flags&4),'driver_version':None}
        prefix='\\Registry\\Machine\\'
        if device.device_key.startswith(prefix):
            relative=device.device_key[len(prefix):]
            if relative.casefold().startswith('system\\currentcontrolset\\control\\video\\'):
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,relative) as key:
                        row['driver_version']=str(winreg.QueryValueEx(key,'DriverVersion')[0])[:80]
                except OSError:pass
        mode=Mode();mode.size=C.sizeof(mode)
        if settings(device.name,0xFFFFFFFF,C.byref(mode)):
            row['current_display']={'width':int(mode.width),'height':int(mode.height),'refresh_hz':int(mode.frequency)}
        result['display_adapters'].append(row)
    return result

def collect_environment():
    """Called only by the existing manual report worker, never by the HUD loop."""
    import psutil
    global _cache,_cache_at
    now=time.monotonic()
    with _lock:
        if _cache is None or now-_cache_at>300:
            hardware={}
            if os.name=='nt':
                try:hardware=_windows_hardware()
                except Exception as error:hardware={'display_status':'unavailable','error_type':type(error).__name__}
            _cache={**hardware,'source':'manual_system_query','captured_at':_utc(),'os':platform.platform(),'os_version':system_description(),
                'architecture':platform.machine(),'python':platform.python_version(),'process_bits':C.sizeof(C.c_void_p)*8,
                'cpu_model':hardware.get('cpu_model') or platform.processor(),
                'logical_cpus':psutil.cpu_count(),'physical_cores':psutil.cpu_count(logical=False),
                'ram_total_mib':round(psutil.virtual_memory().total/1024**2)}
            _cache_at=now
        result=deepcopy(_cache)
    memory=psutil.virtual_memory();process=psutil.Process();usage=process.memory_info();cpu=process.cpu_times()
    result['at_export']={'captured_at':_utc(),'ram_available_mib':round(memory.available/1024**2),
        'self_rss_mib':round(usage.rss/1024**2,2),'self_private_mib':round(getattr(usage,'private',usage.vms)/1024**2,2),
        'self_cpu_seconds':round(cpu.user+cpu.system,3),'self_threads':process.num_threads()}
    result['privacy']='Model/driver/display and aggregate resources only; no serial, MAC, account, host name or installed-program inventory.'
    return result
