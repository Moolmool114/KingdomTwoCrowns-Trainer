"""Resolve an opt-in, per-extraction local profile without migrating old data.

Release packages enable isolation with a policy beside the executable. Source
checkouts and older releases without that policy keep their existing paths.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager


POLICY_FILE = 'crownwatch-profile.json'
IDENTITY_FILE = '.crownwatch-installation.json'
_MAX_BYTES = 4096
_ID = re.compile(r'[0-9a-f]{32}\Z')
_CACHE_LOCK = threading.RLock()
_PROCESS_PROFILES = {}


class ProfileError(ValueError):
    """A present profile policy or identity is invalid or unreadable."""


def _application_directory():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _local_directory():
    return Path(os.environ.get('LOCALAPPDATA') or (Path.home() / 'AppData' / 'Local'))


def _read_json(path):
    try:
        with path.open('rb') as stream:
            payload = stream.read(_MAX_BYTES + 1)
        if len(payload) > _MAX_BYTES:
            raise ValueError('too large')
        value = json.loads(payload.decode('utf-8'))
        if not isinstance(value, dict):
            raise ValueError('not an object')
        return value
    except (OSError, ValueError, UnicodeError) as error:
        raise ProfileError('Cannot read installation profile: ' + path.name) from error


def _exists(path):
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False
    except OSError as error:
        raise ProfileError('Cannot inspect installation profile: ' + path.name) from error


def _policy_enabled(directory):
    path = directory / POLICY_FILE
    if not _exists(path):
        bundle=getattr(sys,'_MEIPASS',None) if getattr(sys,'frozen',False) else None
        if not bundle or not _exists(Path(bundle)/POLICY_FILE):return False
        path=Path(bundle)/POLICY_FILE
    value = _read_json(path)
    if type(value.get('schema')) is not int or value['schema'] != 1 or value.get('mode') != 'installation':
        raise ProfileError('Invalid installation profile policy')
    return True


def _read_identity(path):
    value = _read_json(path)
    identifier = value.get('installation_id')
    if type(value.get('schema')) is not int or value['schema'] != 1 or not isinstance(identifier, str) or not _ID.fullmatch(identifier):
        raise ProfileError('Invalid installation identity')
    return identifier


def _create_identity(directory):
    """Publish a complete identity exclusively; concurrent callers read the winner."""
    marker = directory / IDENTITY_FILE
    identifier = uuid.uuid4().hex
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix='.crownwatch-installation-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps({'schema': 1, 'installation_id': identifier}).encode('utf-8'))
            stream.flush()
            os.fsync(stream.fileno())
        try:
            # Windows rename does not replace an existing target. On POSIX,
            # hard-link creation has the same atomic and exclusive property.
            if os.name == 'nt':
                os.rename(temporary, marker)
            else:
                os.link(temporary, marker)
        except FileExistsError:
            return _read_identity(marker)
        return identifier
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


@contextmanager
def _installation_lock(installations, path_id):
    """Serialize ID and read-only fallback selection across app processes."""
    installations.mkdir(parents=True, exist_ok=True)
    with (installations / (path_id + '.lock')).open('a+b') as stream:
        if os.name == 'nt':
            import msvcrt
            if os.fstat(stream.fileno()).st_size == 0:
                stream.write(b'0')
                stream.flush()
            deadline = time.monotonic() + 10
            while True:
                try:
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.01)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == 'nt':
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _context(app_directory=None):
    directory = Path(app_directory).resolve() if app_directory is not None else _application_directory()
    installations = _local_directory() / 'Crownwatch' / 'installations'
    canonical = os.path.normcase(os.path.abspath(str(directory)))
    path_id = 'path-' + hashlib.sha256(canonical.encode('utf-8')).hexdigest()
    key = (os.getpid(), canonical, os.path.normcase(os.path.abspath(str(installations))))
    return directory, installations, path_id, key


def _base_installation(directory, installations, path_id):
    fallback = installations / path_id
    marker = directory / IDENTITY_FILE
    if _exists(marker):
        identifier = _read_identity(marker)
        return installations / identifier, 'id:' + identifier
    if fallback.is_dir():
        return fallback, 'path:' + path_id
    try:
        identifier = _create_identity(directory)
    except OSError:
        # The fallback directory also records the choice so changing write
        # permissions later does not silently switch an existing profile.
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback, 'path:' + path_id
    return installations / identifier, 'id:' + identifier


def _read_route(path):
    value = _read_json(path)
    identifier, mode, anchor = value.get('installation_id'), value.get('mode'), value.get('anchor')
    valid_anchor = (anchor == 'legacy' if mode == 'legacy' else
                    isinstance(anchor, str) and
                    (re.fullmatch(r'id:[0-9a-f]{32}', anchor) or
                     re.fullmatch(r'path:path-[0-9a-f]{64}', anchor)))
    if (type(value.get('schema')) is not int or value['schema'] != 1 or
            mode not in ('legacy', 'installation') or not valid_anchor or
            not isinstance(identifier, str) or not _ID.fullmatch(identifier)):
        raise ProfileError('Invalid installation profile route')
    return value


def _resolve_root(directory, installations, path_id):
    enabled = _policy_enabled(directory)
    route = installations / (path_id + '.route.json')
    if not enabled and not _exists(route):
        return None
    with _installation_lock(installations, path_id):
        selection = _read_route(route) if _exists(route) else None
        if not enabled:
            return installations / selection['installation_id'] if selection and selection['mode'] == 'legacy' else None
        base, anchor = _base_installation(directory, installations, path_id)
        if selection and selection['mode'] == 'installation' and selection['anchor'] == anchor:
            return installations / selection['installation_id']
        return base


def installation_root(app_directory=None):
    """Return this process's stable profile root, or None for the legacy path.

    A read-only installation uses a stable absolute-path hash instead of the
    shared legacy profile. Explicit reset changes only the next process's route.
    """
    directory, installations, path_id, key = _context(app_directory)
    with _CACHE_LOCK:
        if key not in _PROCESS_PROFILES:
            _PROCESS_PROFILES[key] = _resolve_root(directory, installations, path_id)
        return _PROCESS_PROFILES[key]


def _write_route(path, value):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.crownwatch-route-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(value).encode('utf-8'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def reset_for_next_launch(app_directory=None):
    """Choose an empty profile for a future process without deleting old data.

    Current-process lookups keep their already selected profile. A failed write
    is propagated; it must never be presented to the user as a successful reset.
    """
    installation_root(app_directory)  # Freeze the current process's selection.
    directory, installations, path_id, _ = _context(app_directory)
    enabled = _policy_enabled(directory)
    with _installation_lock(installations, path_id):
        if enabled:
            _, anchor = _base_installation(directory, installations, path_id)
            mode = 'installation'
        else:
            anchor = mode = 'legacy'
        for _attempt in range(3):
            identifier = uuid.uuid4().hex
            target = installations / identifier
            try:
                target.mkdir()
                break
            except FileExistsError:
                continue
        else:
            raise FileExistsError('Could not allocate an empty installation profile')
        _write_route(installations / (path_id + '.route.json'),
                     {'schema': 1, 'mode': mode, 'anchor': anchor, 'installation_id': identifier})
        return target


def preferences_path():
    root = installation_root()
    if root is not None:
        return root / 'kingdom_trainer_user_preferences.json'
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'kingdom_trainer_user_preferences.json'


def data_directory():
    root = installation_root()
    if root is not None:
        return root / 'KingdomTrainer'
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local'))) / 'KingdomTrainer'

from v5_profiles import installation_root, reset_for_next_launch
