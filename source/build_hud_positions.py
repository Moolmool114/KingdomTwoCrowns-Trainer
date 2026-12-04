"""Build the optional read-only helper without rebuilding trainer_core.dll."""
from pathlib import Path
from tools.build_environment import vcvars_path
import argparse
import subprocess


def main():
    root=Path(__file__).resolve().parent
    args=argparse.ArgumentParser()
    args.add_argument('--output',type=Path,default=root/'hud_positions.dll')
    args.add_argument('--vcvars',type=Path)
    options=args.parse_args();output=options.output.resolve();output.parent.mkdir(parents=True,exist_ok=True)
    command=(f'call "{vcvars_path(options.vcvars)}" >nul && cl.exe /nologo /O2 /fp:strict /MT /LD /Gy /GF /W4 /EHsc '
             f'"{root / "hud_positions_native.cpp"}" /Fo"{output.with_suffix(".obj")}" '
             f'/link /OUT:"{output}" /IMPLIB:"{output.with_suffix(".lib")}" /OPT:REF /OPT:ICF')
    subprocess.run(command,cwd=root,shell=True,check=True)


if __name__=='__main__':main()
