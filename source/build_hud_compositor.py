"""Build the optional game HUD compositor with MSVC x64."""
import argparse
from pathlib import Path
from tools.build_environment import vcvars_path
import subprocess


def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--vcvars', type=Path)
    options = parser.parse_args()
    output = options.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    command = (f'call "{vcvars_path(options.vcvars)}" >nul && '
               'cl.exe /nologo /std:c++17 /O2 /fp:strict /MT /LD /W4 /EHsc /utf-8 '
               f'"{root / "hud_compositor.cpp"}" /Fo"{output.with_suffix(".obj")}" '
               f'/link /OUT:"{output}" /IMPLIB:"{output.with_suffix(".lib")}" '
               'd3d11.lib dcomp.lib user32.lib gdi32.lib')
    subprocess.run(command, cwd=root, shell=True, check=True)


if __name__ == '__main__':
    main()
