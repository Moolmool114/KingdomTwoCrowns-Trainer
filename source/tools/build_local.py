"""Compile Crownwatch's four runtime DLLs for running from Python source."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

from build_environment import compiler_environment, vcvars_path

ROOT = Path(__file__).resolve().parents[1]


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--vcvars', type=Path, help='Path to vcvars64.bat if Visual Studio is not registered')
    settings = args.parse_args()
    if os.name != 'nt' or struct.calcsize('P') != 8:
        args.error('This project requires 64-bit Python on Windows.')

    setup = vcvars_path(settings.vcvars)
    environment = compiler_environment(setup)
    search = next(value for key, value in environment.items() if key.upper() == 'PATH')
    compiler = shutil.which('cl.exe', path=search)
    if compiler is None or shutil.which('fxc.exe', path=search) is None:
        args.error('MSVC x64 and the Windows SDK shader compiler (fxc.exe) are required.')

    main_source = (ROOT / 'KingdomTrainer.pyw').read_text(encoding='utf-8')
    build = re.search(r"(?m)^BUILD_ID = '([a-z0-9.-]+)'$", main_source)
    if build is None:
        raise ValueError('Could not identify the matching application build.')
    output = ROOT / 'build/native'
    output.mkdir(parents=True, exist_ok=True)
    core = output / 'trainer_core.dll'
    subprocess.run([compiler, '/nologo', '/O2', '/LD', '/Gy', '/GF', '/W3', '/EHsc',
                    str(ROOT / 'trainer_core.cpp'), '/link', f'/OUT:{core}', '/OPT:REF', '/OPT:ICF'],
                   cwd=output, env=environment, check=True)

    for component in ('hud_positions', 'hud_compositor'):
        subprocess.run([sys.executable, str(ROOT / f'build_{component}.py'), '--vcvars', str(setup),
                        '--output', str(output / f'{component}.dll')], cwd=ROOT, check=True)
    subprocess.run([sys.executable, str(ROOT / 'tools/build_ui_wave.py'), '--vcvars', str(setup)],
                   cwd=ROOT, check=True)

    runtime = ROOT / 'runtime_components' / build[1]
    runtime.mkdir(parents=True, exist_ok=True)
    for name in ('trainer_core.dll', 'hud_positions.dll'):
        shutil.copyfile(output / name, runtime / name)
    manifest = json.loads((ROOT / 'core_manifest.json').read_text(encoding='utf-8'))
    manifest['core_sha256'] = sha256(core.read_bytes()).hexdigest()
    manifest['hud_compositor_sha256'] = sha256((output / 'hud_compositor.dll').read_bytes()).hexdigest()
    # Keep the checked-in root manifest packable too: locate_core compares its
    # expected hashes with the shipped DLLs, and PyInstaller bundles this copy.
    (ROOT / 'core_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    (runtime / 'core_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    shutil.copyfile(output / 'hud_compositor.dll', ROOT / 'hud_compositor.dll')
    print('Crownwatch runtime built. Start the application with python KingdomTrainer.pyw.')


if __name__ == '__main__':
    main()
