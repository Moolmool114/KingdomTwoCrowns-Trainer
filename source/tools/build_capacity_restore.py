from pathlib import Path
from build_environment import vcvars_path
import struct,subprocess
R=Path(__file__).resolve().parents[1];H=R/'scratch/session_r83';H.mkdir(parents=True,exist_ok=True)
bat=vcvars_path();objpath=H/'wallet_capacity_restore.obj'
p=subprocess.run(f'call "{bat}" >nul && ml64.exe /nologo /c /Fo"{objpath}" wallet_capacity_restore.asm',shell=True,capture_output=True,cwd=R,timeout=120)
assert not p.returncode,(p.stdout+p.stderr).decode(errors='replace')
obj=objpath.read_bytes();code=None
for i in range(struct.unpack_from('<H',obj,2)[0]):
 off=20+struct.unpack_from('<H',obj,16)[0]+i*40
 if obj[off:off+8].rstrip(b'\0').startswith(b'.text'):
  size,at=struct.unpack_from('<II',obj,off+16);assert struct.unpack_from('<H',obj,off+32)[0]==0 and 0<size<=0x400
  code=obj[at:at+size];break
assert code is not None
lines=['// Generated from wallet_capacity_restore.asm. Do not edit.','static const uint8_t s_CapacityRestoreTemplate[] = {']
lines+=['    '+', '.join(f'0x{x:02X}' for x in code[i:i+16])+',' for i in range(0,len(code),16)];lines+=['};']
(R/'wallet_capacity_restore_generated.h').write_text('\n'.join(lines)+'\n',encoding='ascii');print('Capacity restore bytes:',len(code))
