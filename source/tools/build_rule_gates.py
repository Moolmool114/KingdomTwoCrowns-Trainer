"""Build isolated event predicates; never rebuild or replace trainer_core.dll."""
from pathlib import Path
from build_environment import vcvars_path
import struct,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
HERE=ROOT/'scratch/session_r56';HERE.mkdir(parents=True,exist_ok=True)
bat=vcvars_path()
command=f'call "{bat}" >nul && ml64.exe /nologo /c /Fo scratch\\session_r56\\rule_gates.obj rule_gates.asm'
result=subprocess.run(command,shell=True,cwd=ROOT,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
if result.returncode:raise RuntimeError(result.stdout.decode(errors='replace')+result.stderr.decode(errors='replace'))
raw=(HERE/'rule_gates.obj').read_bytes();code=None
for i in range(struct.unpack_from('<H',raw,2)[0]):
    off=20+struct.unpack_from('<H',raw,16)[0]+40*i
    if raw[off:off+8].rstrip(b'\0').startswith(b'.text'):
        size,at=struct.unpack_from('<II',raw,off+16)
        assert not struct.unpack_from('<H',raw,off+32)[0]
        code=raw[at:at+size]
assert code and len(code)<3072
markers=[0x1111222233334444,0x5555666677778888,0x9999AAAABBBBCCCC,0xDDDDEEEEFFFF1111,
         0x13579BDF2468ACE0,0x2468ACE013579BDF,0x9999AAAABBBBCCCD,0xDDDDEEEEFFFF1112]
assert all(code.count(struct.pack('<Q',marker))==1 for marker in markers)
# PROC alignment uses int3; preserve CAMP_GATE/DAMAGE_GATE/SPECIALIST_GATE byte-for-byte.
save=bytes.fromhex('9c 50 51 52 41 50 41 51 41 52 41 53 53 56')
starts=[i for i in range(len(code)) if code.startswith(save,i)];assert len(starts)==4
parts={'CAMP_GATE':code[:starts[1]],'DAMAGE_GATE':code[starts[1]:starts[2]].rstrip(b'\xCC'),
       'SPECIALIST_GATE':code[starts[2]:starts[3]].rstrip(b'\xCC'),
       'DAMAGE_GATE_251':code[starts[3]:].rstrip(b'\xCC')}
(ROOT/'rule_gates_generated.py').write_text('# Generated from rule_gates.asm by tools/build_rule_gates.py.\n'+''.join(f'{name} = bytes.fromhex({value.hex()!r})\n' for name,value in parts.items()),encoding='ascii')
print('Isolated gates assembled:',{k:len(v) for k,v in parts.items()})
