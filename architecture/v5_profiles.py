"""One data set per OS user and channel, independent of extraction directory."""
import json,os,sys,uuid,tempfile,threading
from pathlib import Path
VERSION=1
_lock=threading.RLock()
_selected=None
_lease=None

class ProfileIssue(RuntimeError):pass

def rehearsal():
    folder = os.environ.get('CROWNWATCH_REHEARSAL')
    return bool(folder and folder == os.environ.get('LOCALAPPDATA') == os.environ.get('APPDATA'))


def base():
    channel='source'
    if getattr(sys,'frozen',False):
        channel='candidate' if (Path(__file__).parent/'candidate.marker').exists() else 'stable'
    if '--sample' in sys.argv and not getattr(sys,'frozen',False):channel='source-sample'
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')/'Crownwatch'/'V5'/channel

def _lease_file(parent):
    global _lease
    if _lease:return
    import msvcrt
    parent.mkdir(parents=True,exist_ok=True)
    file=(parent/'session.lock').open('a+b')
    try:
        file.seek(0)
        msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
    except OSError as exc:
        file.close()
        raise ProfileIssue('已有正式版正在使用这份数据，请先关闭该窗口。') from exc
    _lease=file

def _select(parent):
    pointer=parent/'active.json'
    if not pointer.exists():return 'default'
    try:
        item=json.loads(pointer.read_text('utf8'))
        ident=item['profile']
        if item['schema']!=VERSION or uuid.UUID(hex=ident).hex!=ident or not (parent/ident).is_dir():raise ValueError
        return ident
    except (AttributeError,ValueError,TypeError,KeyError,OSError) as exc:
        raise ProfileIssue('无法识别数据位置，已保留原件。请用兼容版本打开。') from exc

def _write(path,value):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
        json.dump(value,f)
        f.flush();os.fsync(f.fileno())
    os.replace(f.name,path)

def _open(path):
    marker=path/'format.json'
    if marker.exists():
        try:
            if json.loads(marker.read_text('utf8'))!={'schema':VERSION}:raise ValueError
        except (OSError,ValueError) as exc:
            raise ProfileIssue('此数据版本不兼容，已停止写入。请使用最新正式版。') from exc
    else:
        if path.exists() and any(path.iterdir()):raise ProfileIssue('数据缺少版本信息，已停止写入。')
        path.mkdir(exist_ok=True,parents=True)
        _write(marker,{'schema':VERSION})
    return path

def desktop_profile():
    # Read the engine's selected path without competing for its writer lease.
    parent = base()
    return parent/_select(parent)


def installation_root(app_directory=None):
    global _selected
    with _lock:
        if _selected is None:
            parent=base()
            _lease_file(parent)
            _selected=_open(parent/_select(parent))
        return _selected

def reset_for_next_launch(app_directory=None):
    with _lock:
        parent=installation_root().parent
        new=_open(parent/uuid.uuid4().hex)
        _write(parent/'active.json',{'schema':VERSION,'profile':new.name})
        return new


def scrollbar_options(data):
    """The engine owns the profile lease even before the agreement is signed."""
    import winreg
    from user_preferences import save_preferences
    choices = ('auto','scroll','always')
    forced = None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Control Panel\Accessibility') as key:
            forced = winreg.QueryValueEx(key,'DynamicScrollbars')[0] == 0
    except OSError:
        pass  # The preference is absent on older systems.
    path = installation_root()/'scrollbars.json'
    try:
        if 'value' in data:
            if data['value'] not in choices:
                return {'accepted':False}
            save_preferences(path, {'value':data['value']})
        value = json.loads(path.read_text('utf8')).get('value') if path.is_file() else None
    except (OSError, ValueError, AttributeError):
        return {'accepted':False}
    return dict(accepted=True, mode=value if value in choices else None, systemAlways=forced)
