"""Compile the section motion shaders and native player with MSVC and the Windows SDK."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from build_environment import compiler_environment, vcvars_path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT/'build/ui_wave'
SHADER = ROOT/'ui_wave_shader.hlsl'


def environment(setup):
    if setup is None and shutil.which('cl.exe') and shutil.which('fxc.exe'):
        return os.environ.copy()
    return compiler_environment(vcvars_path(setup))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vcvars',type=Path)
    setup=environment(parser.parse_args().vcvars)
    search=next(paths for key,paths in setup.items() if key.upper()=='PATH')

    def run(tool,*args):
        binary=shutil.which(tool,path=search)
        if not binary:raise RuntimeError(f'{tool} is required')
        result=subprocess.run([binary,*map(str,args)],cwd=ROOT,env=setup,
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='mbcs',
            errors='replace',creationflags=subprocess.CREATE_NO_WINDOW)
        if result.stdout:print(result.stdout,end='')
        result.check_returncode()

    OUTPUT.mkdir(parents=True,exist_ok=True)
    for filename,profile,entry,symbol in (('wave_vs.h','vs_4_0','WaveVS','CwWaveVS'),
                                         ('wave_ps.h','ps_4_0','WavePS','CwWavePS')):
        run('fxc.exe','/nologo','/O3','/Ges','/WX','/T',profile,'/E',entry,
            '/Fh',OUTPUT/filename,'/Vn',symbol,SHADER)
    output=OUTPUT/'ui_wave.dll'
    run('cl.exe','/nologo','/std:c++17','/O2','/EHsc','/LD','/MD','/guard:cf',
        '/I'+str(OUTPUT),'/Fo'+str(OUTPUT/'ui_wave.obj'),ROOT/'ui_wave.cpp','/link',
        '/OUT:'+str(output),'/IMPLIB:'+str(OUTPUT/'ui_wave.lib'),
        'd3d11.lib','dxgi.lib','dcomp.lib','user32.lib','gdi32.lib')
    manifest=dict(schema=1,sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                  shader_sha256=hashlib.sha256(SHADER.read_bytes()).hexdigest())
    (OUTPUT/'ui_wave.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
