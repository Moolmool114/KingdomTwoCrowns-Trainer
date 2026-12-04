import ast,os,re,sys
from pathlib import Path
from types import SimpleNamespace as NS
from warning_wave import COLORS

ROOT=Path(__file__).resolve().parents[1]

def test_wave_severity_is_yellow_orange_red_with_original_lifecycle_keys():
    assert COLORS=={'yellow':'#DCC074','red':'#FF9B42','black':'#FF354A'}

def test_source_core_prefers_matching_private_build_without_changing_frozen_order(tmp_path):
    tree=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_find_trainer_core_dll')
    source=tmp_path/'KingdomTrainer.pyw';source.touch()
    old=tmp_path/'trainer_core.dll';old.touch()
    current=tmp_path/'scratch/session_r76/native/trainer_core.dll';current.parent.mkdir(parents=True);current.touch()
    frozen=tmp_path/'frozen';frozen.mkdir();(frozen/'trainer_core.dll').touch()
    values=dict(os=os,re=re,sys=NS(frozen=False),BUILD_ID='crownwatch-r76',__file__=str(source))
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'loader','exec'),values)
    assert values['_find_trainer_core_dll']()==str(current)
    values['sys']=NS(frozen=True,_MEIPASS=str(frozen),executable=str(source))
    assert values['_find_trainer_core_dll']()==str(frozen/'trainer_core.dll')

def test_ctrl_z_is_rising_edge_game_foreground_only_and_excludes_alt_shift():
    source=(ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig')
    tree=ast.parse(source)
    method=next(n for c in tree.body if isinstance(c,ast.ClassDef) and c.name=='TrainerGUI' for n in c.body if isinstance(n,ast.FunctionDef) and n.name=='hotkey_listener_loop')
    text=ast.unparse(method)
    assert 'GetAsyncKeyState(90)' in text and 'not alt_down' in text
    assert 'not user32.GetAsyncKeyState(16)' in text
    assert 'downgrade_down and (not downgrade_was_down)' in text
    assert 'foreground_pid.value == self.hooker.pid' in text
