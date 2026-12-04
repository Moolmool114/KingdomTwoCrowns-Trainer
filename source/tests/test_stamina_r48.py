"""F2 owns a single native rule, restores legacy entries, and never refills on OFF."""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import subprocess
import pytest
from conftest import compiler_setup
from test_user_fixes_r33 import main
from test_hud_state_r38 import game,configs
from feature_status import query_features,FeatureStatusUI

def test_stamina_uses_only_the_native_rule_and_never_enables_legacy_hooks():
    g,values,flags=game();calls=[]
    def core(code,value):calls.append((code,value));flags[code]=bool(value);return 1
    g.core.Core_SetCheat=core
    assert main.ProcessHooker.set_cheat(g,1,True) and values[2000]==b'\1'
    assert not flags[1] and query_features(g,configs())['states']['infinite_stamina']
    assert main.ProcessHooker.set_cheat(g,1,False) and values[2000]==b'\0'
    assert calls==[(1,0),(1,0)]

@pytest.mark.parametrize('enabled',[True,False])
def test_unconfirmed_native_write_never_reports_success(enabled):
    g,values,flags=game();values[2000]=b'\0' if enabled else b'\1';g.write_byte=lambda *args:False
    assert not main.ProcessHooker.set_cheat(g,1,enabled)

def test_failed_legacy_restore_does_not_layer_a_new_path_or_report_off():
    g,values,flags=game();flags[1]=True;g.core.Core_SetCheat=lambda *args:0;write=Mock();g.write_byte=write
    assert not main.ProcessHooker.set_cheat(g,1,False)
    assert not main.ProcessHooker.set_cheat(g,1,True)
    write.assert_not_called()
    assert query_features(g,configs())['states']['infinite_stamina']

def test_off_does_not_fill_stamina_clear_food_or_reset_natural_fatigue():
    g=NS(write_float=lambda *args:pytest.fail('OFF changed a natural mount value'),
        is_gameplay_ready=lambda:pytest.fail('OFF should need no mount traversal'))
    assert main.ProcessHooker.reset_steed_stamina(g,False)

def test_unknown_native_state_is_not_falsely_displayed_off():
    g,values,flags=game();values[2000]=b'\xff'
    result=query_features(g,configs())
    assert result['unknown']==['infinite_stamina'] and 'infinite_stamina' not in result['states']
    owner=NS(hooker=g,cheat_states={'infinite_stamina':True},update_cheat_ui=Mock())
    FeatureStatusUI.finish_feature_status(owner,result)
    assert owner.cheat_states['infinite_stamina'] and owner._feature_unknown=={'infinite_stamina'}
    values[2000]=b'\0';FeatureStatusUI.finish_feature_status(owner,query_features(g,configs()))
    assert not owner.cheat_states['infinite_stamina'] and owner._feature_unknown==set()

def test_compiled_actual_native_branch_handles_partial_and_missing_legacy_entries(tmp_path):
    root=Path(__file__).resolve().parents[1];source=(root/'trainer_core.cpp').read_text(encoding='utf-8')
    setter=source[source.index('        case 1: // infinite_stamina'):source.index('        case 2: // free_spend')]
    getter=source[source.index('EXPORT_API int __cdecl Core_GetCheat('):source.index('// Wall protection uses')]
    program='''
#include <assert.h>
#include <stdint.h>
#define EXPORT_API
uintptr_t g_CapacityRemote = 0;
int Core_ReadProcessMem(uintptr_t,void*,size_t) { return 0; }
struct Hook { unsigned long long target_address; int is_patched; };
Hook g_Hooks[36] = {}; int g_CheatEnabled[32] = {}; int fail = -1;
int ApplyHook(int id,int enable) {
    if (!g_Hooks[id].target_address || id==fail) return 0;
    g_Hooks[id].is_patched=enable; return 1;
}
int set_legacy(int enable) { int ok=1; switch(1) { SETTER } if(ok)g_CheatEnabled[1]=enable; return ok; }
GETTER
int main() {
    g_Hooks[2]={100,1};g_Hooks[3]={200,1};g_CheatEnabled[1]=1;fail=3;
    assert(!set_legacy(0)); assert(Core_GetCheat(1)); assert(g_Hooks[3].is_patched);
    g_CheatEnabled[1]=0;assert(Core_GetCheat(1)); // Even a previously stale flag cannot hide a live hook.
    fail=-1; assert(set_legacy(0)); assert(!Core_GetCheat(1));
    g_Hooks[2]={0,0};g_Hooks[3]={200,1};assert(set_legacy(0));assert(!Core_GetCheat(1));
    g_Hooks[3]={0,0};assert(set_legacy(0));assert(!Core_GetCheat(1));
    return 0;
}
'''.replace('SETTER',setter).replace('GETTER',getter)
    cpp=tmp_path/'stamina.cpp';exe=tmp_path/'stamina.exe';cpp.write_text(program,encoding='utf-8')
    setup=compiler_setup()
    if not setup.exists():pytest.skip('MSVC is unavailable')
    command=f'call "{setup}" >nul && cl.exe /nologo /EHsc /O2 "{cpp}" /Fo"{tmp_path / "stamina.obj"}" /Fe"{exe}"'
    result=subprocess.run(command,shell=True,capture_output=True)
    assert result.returncode==0,(result.stdout+result.stderr).decode(errors='replace')
    assert subprocess.run([str(exe)],capture_output=True).returncode==0
