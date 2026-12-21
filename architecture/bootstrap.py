"""Prepare a local Windows development tree. Never starts the Steam game."""
from pathlib import Path
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
PYTHON = ROOT / ".venv/Scripts/python.exe"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="store_true", help="Open the isolated preview after setup")
    args = parser.parse_args()
    if os.name != "nt" or sys.version_info[:2] != (3, 11) or struct.calcsize("P") != 8:
        parser.error("Use 64-bit CPython 3.11 on Windows: py -3.11 bootstrap.py")
    node = shutil.which("node.exe")
    npm = shutil.which("npm.cmd")
    if not node or not npm:
        parser.error("Install Node.js 22.17 or later with npm.")
    version = subprocess.check_output([node, "--version"], text=True)
    if tuple(map(int, version.lstrip("v").split(".")[:2])) < (22, 17):
        parser.error("Use Node.js 22.17 or newer.")
    if not PYTHON.exists():
        subprocess.run([sys.executable, "-m", "venv", ".venv"], cwd=ROOT, check=True)
    subprocess.run([PYTHON, "-m", "pip", "install", "-r", "requirements-development.txt"], cwd=ROOT, check=True)
    subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=FRONTEND, check=True)
    subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)
    if args.sample:
        subprocess.run([PYTHON, "v5_host.py", "--sample"], cwd=ROOT, check=True)
    else:
        print(r"Ready. Run .\.venv\Scripts\python.exe v5_host.py --sample")


if __name__ == "__main__":
    main()
