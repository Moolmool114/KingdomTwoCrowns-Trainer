"""Privilege level is context, not proof that game access has failed."""
from types import SimpleNamespace as NS
from unittest.mock import patch
import pytest
from test_user_fixes_r33 import main


@pytest.mark.parametrize('connected',[False,True])
@pytest.mark.parametrize('admin',[False,True])
def test_privilege_level_does_not_invent_an_access_failure(connected,admin):
    hooker=NS(h_process=1 if connected else None,pid=42 if connected else None,
        get_core_status=lambda:'Attached=1, Resolved=36/36, Patched=0',
        fingerprint_report={'compatibility':{'verified':True,'message':'verified build'}},
        fingerprint_collector=NS(last_report=None))
    owner=NS(hooker=hooker,inspect_game_assembly=lambda:dict(found=True,size=100),detect_antivirus_software=lambda:[])
    with patch.object(main.ctypes.windll.shell32,'IsUserAnAdmin',return_value=int(admin)),\
         patch.object(main.kernel32,'GetExitCodeProcess',return_value=0):
        result=main.TrainerGUI.run_diagnostics(owner)
    privileges=next(row for row in result['results'] if row['category']=='运行权限')
    assert privileges['status']==('PASS' if admin else 'INFO')
    assert not any('管理员' in message for message in result['summary_issues'])
    assert result['connected'] is connected
    if not admin:
        assert '无需管理员权限' in privileges['detail']
        assert '访问被拒绝' in privileges['tip']
