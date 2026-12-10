"""Optional, stateless native batching of the unchanged Transform read chain."""
import ctypes as C
import logging
from pathlib import Path


class PositionReader:
    def __init__(self,core,path):
        self.core=core  # Keep the supplied native function's module alive.
        self.library=C.CDLL(str(path))
        version=self.library.HUD_PositionReaderVersion
        version.argtypes=[];version.restype=C.c_uint
        if version()!=0x01000001:raise ValueError('unsupported position reader ABI')
        self.read_memory=C.cast(core.Core_ReadProcessMem,C.c_void_p)
        self.position=self.library.HUD_ReadTransformPosition
        self.position.argtypes=[C.c_void_p,C.c_uint64,C.POINTER(C.c_double)]
        self.position.restype=C.c_int

    def read(self,component):
        values=(C.c_double*3)()
        return tuple(values) if self.position(self.read_memory,component,values)==1 else None


def load_position_reader(core):
    """Only load beside the actual core. Missing/unsupported helpers use Python.

    No new timer, thread, process, object cache or game function call. The core
    still owns process access, pointer checks and the per-scan memory cache.
    """
    try:
        name=getattr(core,'_name',None)
        if not isinstance(name,(str,bytes)):return None
        path=Path(name).resolve().with_name('hud_positions.dll')
        if not path.is_file():return None
        return PositionReader(core,path)
    except (AttributeError,OSError,TypeError,ValueError):
        logging.getLogger('KingdomTrainer').warning('[HUD_POSITION_READER] helper unavailable; original reader retained',exc_info=True)
        return None
