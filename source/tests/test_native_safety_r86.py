"""Compile the dedicated native self-process harness, never attach to a game."""
from pathlib import Path
import subprocess
import sys
import pytest
from conftest import compiler_setup


def test_native_safety_boundaries_and_diagnostic_concurrency():
    compiler_setup()
    root=Path(__file__).resolve().parents[1]
    runner=root/'scratch/session_r86/run_native_safety.py'
    if not runner.is_file():pytest.skip('Run tests/native_safety_r86.cpp with the local MSVC toolchain; workspace runner not included')
    result=subprocess.run([sys.executable,str(runner)],cwd=root,capture_output=True,text=True,timeout=120)
    assert result.returncode==0,(result.stdout+result.stderr)
    assert 'self-process only' in result.stdout
