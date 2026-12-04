"""Assemble the standalone R83 grant template; never build the shipping core."""
from pathlib import Path
from build_environment import vcvars_path
import os
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def build():
    bat = vcvars_path(os.environ.get('WALLET_GRANT_VCVARS'))
    with tempfile.TemporaryDirectory(prefix='wallet_grant_') as directory:
        obj = Path(directory) / 'wallet_grant.obj'
        command = f'call "{bat}" >nul && ml64.exe /nologo /c /Fo"{obj}" wallet_grant.asm'
        result = subprocess.run(command, shell=True, cwd=ROOT, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise RuntimeError(result.stdout.decode(errors='replace') + result.stderr.decode(errors='replace'))
        raw = obj.read_bytes()
    code = None
    for index in range(struct.unpack_from('<H', raw, 2)[0]):
        offset = 20 + struct.unpack_from('<H', raw, 16)[0] + 40 * index
        if raw[offset:offset + 8].rstrip(b'\0').startswith(b'.text'):
            size, position = struct.unpack_from('<II', raw, offset + 16)
            assert struct.unpack_from('<H', raw, offset + 32)[0] == 0, 'external relocation forbidden'
            code = raw[position:position + size]
    assert code and len(code) < 0x600, f'invalid template length: {None if code is None else len(code)}'
    rows = [', '.join(f'0x{byte:02X}' for byte in code[index:index + 16]) for index in range(0, len(code), 16)]
    header = ('// Generated from wallet_grant.asm by tools/build_wallet_grant.py.\n'
              '#pragma once\nstatic const unsigned char s_WalletGrantTemplate[] = {\n    '
              + ',\n    '.join(rows) + '\n};\n')
    (ROOT / 'wallet_grant_generated.h').write_text(header, encoding='ascii')
    print(f'Wallet grant template: {len(code)} bytes, no relocations')


if __name__ == '__main__':
    build()
