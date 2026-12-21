"""Atomic local settings writes, used only when the user changes preferences."""
import json
import os
from pathlib import Path
import tempfile
import threading

_lock=threading.RLock()
MAX_BYTES=1024*1024

def save_preferences(path,preferences):
    data=json.dumps(preferences,ensure_ascii=False,indent=2).encode('utf8')
    if len(data)>MAX_BYTES:raise ValueError('preferences_size_limit')
    path=Path(path);temporary=None
    with _lock:
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.crownwatch-prefs-',suffix='.tmp',delete=False) as stream:
                temporary=Path(stream.name);stream.write(data);stream.flush();os.fsync(stream.fileno())
            os.replace(temporary,path)
        finally:
            if temporary is not None:temporary.unlink(missing_ok=True)
    return True
