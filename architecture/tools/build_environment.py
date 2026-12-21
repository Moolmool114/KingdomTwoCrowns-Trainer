"""Find the Visual Studio x64 compiler without changing shell settings."""
import os
from pathlib import Path
import subprocess


def vcvars_path(override=None):
    configured = override or os.environ.get('CROWNWATCH_VCVARS64')
    if configured:
        return Path(configured).resolve(strict=True)
    program_files = os.environ.get('ProgramFiles(x86)')
    if not program_files:
        raise RuntimeError('Use 64-bit Windows with Visual Studio 2022 Build Tools.')
    vswhere = Path(program_files) / 'Microsoft Visual Studio/Installer/vswhere.exe'
    if not vswhere.is_file():
        raise RuntimeError('Install Visual Studio 2022 Build Tools with Desktop development with C++.')
    installation = subprocess.check_output([
        str(vswhere), '-latest', '-products', '*', '-requires',
        'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath',
    ], text=True).strip()
    if not installation:
        raise RuntimeError('Install the MSVC x64 compiler and a Windows SDK.')
    return Path(installation, 'VC/Auxiliary/Build/vcvars64.bat').resolve(strict=True)


def compiler_environment(setup):
    configured = {**os.environ, 'CROWNWATCH_BUILD_VCVARS': str(setup)}
    result = subprocess.run('call "%CROWNWATCH_BUILD_VCVARS%" >nul && set',
                            shell=True, env=configured, capture_output=True,
                            text=True, encoding='mbcs', errors='replace', check=True)
    return dict(row.split('=', 1) for row in result.stdout.splitlines()
                if '=' in row and not row.startswith('='))
