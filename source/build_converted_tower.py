from pathlib import Path
from tools.build_environment import vcvars_path
import subprocess,struct,hashlib,json,sys
R=Path(__file__).resolve().parent;H=R/'scratch/converted_tower_build';H.mkdir(parents=True,exist_ok=True);sys.path.insert(0,str(R))
from converted_tower_fields import FIELDS,MAGIC
layout='#pragma once\n#include <stdint.h>\n#define CW_MAGIC '+hex(MAGIC)+'ULL\nenum CWConvertedField {\n'+''.join(' CW_'+name+'='+str(i)+',\n' for i,name in enumerate(FIELDS))+' CW_FIELD_COUNT='+str(len(FIELDS))+'\n};\n'
(R/'converted_tower_layout.h').write_text(layout,encoding='ascii')
bat=vcvars_path()
obj=H/'converted_tower_remote.obj'
subprocess.run(f'call "{bat}" >nul && cl.exe /nologo /c /O2 /GS- /GR- /Zl /EHs-c- /Fo"{obj}" converted_tower_remote.cpp',shell=True,cwd=R,check=True)
raw=obj.read_bytes();code=None;symbols,count=struct.unpack_from('<II',raw,8);strings=symbols+count*18;selected=None
for i in range(count):
    at=symbols+i*18;name=raw[at:at+8]
    if name[:4]==b'\0'*4:
        pos=strings+struct.unpack_from('<I',name,4)[0];name=raw[pos:raw.index(b'\0',pos)]
    else:name=name.split(b'\0')[0]
    if name==b'ConvertedTowerRemote':selected=struct.unpack_from('<h',raw,at+12)[0]
assert selected
for i in range(struct.unpack_from('<H',raw,2)[0]):
    off=20+struct.unpack_from('<H',raw,16)[0]+i*40
    if i+1==selected and raw[off:off+8].startswith(b'.text'):
        size,at=struct.unpack_from('<II',raw,off+16);assert struct.unpack_from('<H',raw,off+32)[0]==0,'Remote template has relocations'
        if size:assert code is None;code=raw[at:at+size]
assert code and len(code)<4096
(R/'converted_tower_generated.py').write_text('"""Generated from converted_tower_remote.cpp; no external relocations."""\nCONVERTED_TOWER=bytes.fromhex('+repr(code.hex())+')\n',encoding='ascii')
(R/'converted_tower_generated.h').write_text('// Generated from converted_tower_remote.cpp.\nstatic const uint8_t s_ConvertedTowerTemplate[] = {'+','.join('0x%02X'%b for b in code)+'};\n',encoding='ascii')
(H/'template_verified.json').write_text(json.dumps(dict(size=len(code),sha256=hashlib.sha256(code).hexdigest(),relocations=0,context_fields=len(FIELDS)),indent=2),encoding='utf8')
print('Converted template:',len(code),'bytes,',len(FIELDS),'fields, no relocations')
