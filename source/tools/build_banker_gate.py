"""Build the independent banker predicate, without changing trainer_core.dll."""
from pathlib import Path
from build_environment import vcvars_path
import struct,subprocess
ROOT=Path(__file__).resolve().parents[1]
HERE=ROOT/'scratch/session_r60';HERE.mkdir(parents=True,exist_ok=True)
bat=vcvars_path()
command=f'call "{bat}" >nul && ml64.exe /nologo /c /Fo scratch\\session_r60\\banker_gate.obj banker_capacity_gate.asm'
result=subprocess.run(command,shell=True,cwd=ROOT,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
if result.returncode:raise RuntimeError(result.stdout.decode(errors='replace')+result.stderr.decode(errors='replace'))
raw=(HERE/'banker_gate.obj').read_bytes();code=None
for i in range(struct.unpack_from('<H',raw,2)[0]):
    off=20+struct.unpack_from('<H',raw,16)[0]+40*i
    if raw[off:off+8].rstrip(b'\0').startswith(b'.text'):
        size,at=struct.unpack_from('<II',raw,off+16)
        assert not struct.unpack_from('<H',raw,off+32)[0]
        code=raw[at:at+size]
assert code and len(code)<512
assert all(code.count(struct.pack('<Q',value))==1 for value in (0xA173B8469012CDEF,0xB284C9570123DEF0))
(ROOT/'banker_capacity_generated.py').write_text('# Generated from banker_capacity_gate.asm by tools/build_banker_gate.py.\nBANKER_GATE = bytes.fromhex('+repr(code.hex())+')\n',encoding='ascii')
print('Independent banker predicate assembled:',len(code),'bytes')
