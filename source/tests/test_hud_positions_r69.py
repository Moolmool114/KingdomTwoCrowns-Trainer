"""Native read batching matches the original reader, including failure paths."""
from pathlib import Path
from types import SimpleNamespace as NS
import ctypes as C
import math
import random
import struct
import subprocess
import sys
from unittest.mock import Mock

import pytest
import hud_positions
from test_split_hud import m

ROOT=Path(__file__).resolve().parents[1]
CALLBACK=C.CFUNCTYPE(C.c_int,C.c_uint64,C.c_void_p,C.c_size_t)

@pytest.fixture(scope='module')
def library(tmp_path_factory):
    if sys.platform!='win32':pytest.skip('Windows x64 native helper')
    path=tmp_path_factory.mktemp('hud_reader')/'hud_positions.dll'
    subprocess.run([sys.executable,str(ROOT/'build_hud_positions.py'),'--output',str(path)],cwd=ROOT,
                   capture_output=True,check=True)
    dll=C.CDLL(str(path));dll.HUD_PositionReaderVersion.restype=C.c_uint
    assert dll.HUD_PositionReaderVersion()==0x01000001
    dll.HUD_ReadTransformPosition.argtypes=[C.c_void_p,C.c_uint64,C.POINTER(C.c_double)]
    dll.HUD_ReadTransformPosition.restype=C.c_int
    return dll,path

class Memory:
    component=0x100000;matrices=0x200000;parents=0x300000
    def __init__(self,rows):
        self.data={};self.reads=[];self.h_process=True;self.core=None
        for address,value in ((self.component+0x10,0x110000),(0x110020,0x120000),(0x120020,0x130000),
                              (0x130008,0x140000),(0x140028,0x150000),(0x150018,self.matrices),(0x150020,self.parents)):
            self.put(address,'Q',value)
        self.put(0x140030,'i4x',0)
        for i,(parent,position,rotation,scale) in enumerate(rows):
            self.put(self.parents+4*i,'i',parent)
            self.put(self.matrices+48*i,'12f',*position,0.,*rotation,*scale,0.)
        @CALLBACK
        def read(address,out,length):
            value=self.read_mem(address,length)
            if value is None:return 0
            C.memmove(out,value,length);return 1
        self.callback=read
    def put(self,address,fmt,*values):
        self.data.update({address+i:value for i,value in enumerate(struct.pack('<'+fmt,*values))})
    def read_mem(self,address,length):
        self.reads.append((address,length))
        try:return bytes(self.data[address+i] for i in range(length))
        except KeyError:return None
    def read_ptr(self,address):
        value=self.read_mem(address,8);return struct.unpack('<Q',value)[0] if value else 0
    def read_int(self,address):
        value=self.read_mem(address,4);return struct.unpack('<i',value)[0] if value else 0
    def native(self,dll,component=None):
        out=(C.c_double*3)(-999.,-999.,-999.)
        result=dll.HUD_ReadTransformPosition(C.cast(self.callback,C.c_void_p),self.component if component is None else component,out)
        return tuple(out) if result==1 else None

def row(parent=-1,position=(1.,2.,3.)):
    return parent,position,(0.,0.,0.,1.),(1.,1.,1.)

def test_native_matches_original_for_nested_rotation_scale_and_negative_positions(library):
    dll,_=library;rng=random.Random(690)
    for _ in range(120):
        count=rng.randint(1,12);rows=[]
        for n in range(count):
            q=[rng.uniform(-1,1) for _ in range(4)];length=math.sqrt(sum(x*x for x in q));q=tuple(x/length for x in q)
            rows.append((n+1 if n<count-1 else -1,tuple(rng.uniform(-50,50) for _ in range(3)),q,
                         tuple(rng.uniform(-2,2) for _ in range(3))))
        memory=Memory(rows);original=m.ProcessHooker.get_transform_position(memory,memory.component)
        assert memory.native(dll)==pytest.approx(original,rel=1e-12,abs=1e-9)

@pytest.mark.parametrize('bad',('null','guard_page','invalid_index','cycle','missing_matrix','missing_parent','null_native','invalid_parent'))
def test_invalid_reused_or_unreadable_objects_never_produce_a_position(library,bad):
    dll,_=library;memory=Memory([row()]);component=memory.component
    if bad=='null':component=0
    elif bad=='guard_page':component=0x20
    elif bad=='invalid_index':memory.put(0x140030,'i',1000000)
    elif bad=='cycle':memory.put(memory.parents,'i',0)
    elif bad=='missing_matrix':memory.data.pop(memory.matrices+4)
    elif bad=='missing_parent':memory.data.pop(memory.parents)
    elif bad=='null_native':memory.put(component+0x10,'Q',0)
    else:memory.put(memory.parents,'i',1000000)
    assert memory.native(dll,component) is None
    assert len(memory.reads)<150

@pytest.mark.parametrize('depth,valid',((64,True),(65,False)))
def test_parent_depth_is_bounded_exactly_as_the_original_reader(library,depth,valid):
    dll,_=library;memory=Memory([row(n+1 if n<depth-1 else -1) for n in range(depth)])
    original=m.ProcessHooker.get_transform_position(memory,memory.component)
    memory.reads=[];value=memory.native(dll)
    assert (value is not None)==valid and value==original
    assert len(memory.reads)<=137

def test_helper_has_no_process_open_hook_or_write_exports_or_imports(library):
    import pefile
    _,path=library;pe=pefile.PE(str(path))
    assert {s.name for s in pe.DIRECTORY_ENTRY_EXPORT.symbols}=={b'HUD_ReadTransformPosition',b'HUD_PositionReaderVersion'}
    names={entry.name for d in pe.DIRECTORY_ENTRY_IMPORT for entry in d.imports}
    assert not names.intersection({b'OpenProcess',b'WriteProcessMemory',b'VirtualAllocEx',b'CreateRemoteThread'})

def test_same_existing_native_memory_function_is_used_without_a_new_process_handle(library):
    _,path=library;memory=Memory([row()]);core=NS(Core_ReadProcessMem=memory.callback)
    reader=hud_positions.PositionReader(core,path)
    assert reader.read(memory.component)==(1.,2.,3.) and reader.core is core

def test_helper_load_is_once_per_reader_and_missing_helper_preserves_the_old_chain(monkeypatch):
    service=NS(read=Mock(return_value=(1.,2.,3.)))
    load=Mock(return_value=service);monkeypatch.setattr(hud_positions,'load_position_reader',load)
    game=NS(h_process=True,core=NS())
    for _ in range(60):assert m.ProcessHooker.get_transform_position(game,0x100000)==(1.,2.,3.)
    assert load.call_count==1 and service.read.call_count==60
    monkeypatch.setattr(hud_positions,'load_position_reader',lambda core:None)
    memory=Memory([row()]);assert m.ProcessHooker.get_transform_position(memory,memory.component)==(1.,2.,3.)

def test_missing_or_wrong_abi_falls_back_without_calling_the_new_reader(monkeypatch,tmp_path):
    core=NS(_name=str(tmp_path/'trainer_core.dll'))
    load=Mock();monkeypatch.setattr(hud_positions.C,'CDLL',load)
    assert hud_positions.load_position_reader(core) is None and not load.called
    (tmp_path/'hud_positions.dll').write_bytes(b'test')
    bad=NS(HUD_PositionReaderVersion=Mock(return_value=0));load.return_value=bad
    assert hud_positions.load_position_reader(core) is None
