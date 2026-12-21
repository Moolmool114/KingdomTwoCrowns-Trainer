from pathlib import Path
import struct
import subprocess

from build_environment import vcvars_path


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'scratch/session_r83'
VCVARS = vcvars_path()


def build(name, define=''):
    objpath = BUILD / (name + '.obj')
    command = f'call "{VCVARS}" >nul && ml64.exe /nologo /c {define} /Fo"{objpath}" wallet_capacity_restore.asm'
    result = subprocess.run(command, shell=True, capture_output=True, cwd=ROOT, timeout=120)
    if result.returncode:
        raise RuntimeError((result.stdout + result.stderr).decode(errors='replace'))
    obj = objpath.read_bytes()
    sections, optional = struct.unpack_from('<H12xH', obj, 2)
    for index in range(sections):
        section = 20 + optional + index * 40
        if obj[section:section+8].rstrip(b'\0').startswith(b'.text'):
            size, start = struct.unpack_from('<II', obj, section+16)
            relocations = struct.unpack_from('<H', obj, section+32)[0]
            if relocations or not 0 < size <= 0x400:
                raise RuntimeError('Capacity template must be relocatable and fit its owned region')
            return obj[start:start+size]
    raise RuntimeError('Capacity template code section is missing')


def emit(code, name, symbol):
    lines = ['// Generated from wallet_capacity_restore.asm. Do not edit.',
             f'static const uint8_t {symbol}[] = {{']
    lines.extend('    ' + ', '.join(f'0x{byte:02X}' for byte in code[index:index+16]) + ','
                 for index in range(0, len(code), 16))
    lines.append('};')
    (ROOT / f'{name}_generated.h').write_text('\n'.join(lines)+'\n', encoding='ascii')
    print(f'{name}: {len(code)} bytes')


if __name__ == '__main__':
    BUILD.mkdir(parents=True, exist_ok=True)
    emit(build('wallet_capacity_restore'), 'wallet_capacity_restore', 's_CapacityRestoreTemplate')
    emit(build('wallet_capacity_handoff', '/DPHYSICAL_HANDOFF'), 'wallet_capacity_handoff', 's_CapacityHandoffTemplate')
