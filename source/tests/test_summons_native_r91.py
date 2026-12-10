"""Compiled production citizen protection, no game process."""
from pathlib import Path
import ctypes as C
import subprocess
import pytest
from conftest import compiler_setup

@pytest.fixture(scope='module')
def protection(tmp_path_factory):
    root=Path(__file__).resolve().parents[1];out=tmp_path_factory.mktemp('summons_r91')
    bat=compiler_setup();dll=out/'probe.dll'
    cmd=f'call "{bat}" >nul && cl.exe /nologo /O2 /LD /EHsc "{root / "tests/native_summons_r91.cpp"}" /Fo"{out / "probe.obj"}" /link /OUT:"{dll}" /IMPLIB:"{out / "probe.lib"}"'
    p=subprocess.run(cmd,shell=True,capture_output=True)
    assert p.returncode==0,(p.stdout+p.stderr).decode(errors='replace')
    n=C.CDLL(str(dll));n.ProbeSummonProtection.argtypes=[C.c_int];n.ProbeSummonProtection.restype=C.c_int
    return n

def test_permanent_citizen_protected_and_restored(protection):
    assert protection.ProbeSummonProtection(0)==7

@pytest.mark.parametrize('kind',[1,2,3])
def test_temporary_summon_and_unknown_list_never_receive_protection(protection,kind):
    assert protection.ProbeSummonProtection(kind)==0
