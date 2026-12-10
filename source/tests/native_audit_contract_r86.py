"""Precisely undo individually pinned R86 audit fixes before older contracts.

Only these reviewed bodies and explicit include/import fragments normalize.
Every function hash is fixed, and all remaining native/module/class content
must still equal the pinned R85 baseline. No wildcard body skips are allowed.
"""
import ast
import copy
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'scratch/session_r86/before'

BASE_HASHES = {'KingdomTrainer.pyw': 'c8bfa5ab7fb4e086abe7d2d1274c7a1fb47e373b44c1364c3ea839ad4eddae80',
 'trainer_core.cpp': '8708b594c6868ce9fc84a48c2fb50c5a8fdfde08617288fd24d6126279c45c67',
 'treasury_link.py': 'f824af488b01d644f20200060cd1e6b2be11290ce4f8da762e1d71e36b0e62ef',
 'workshop_runtime.py': '304ea092bd74ce38dfe2b46acdf6f1ca5e9baf117e2b4ca3c1f2c6dbd3b2d06a'}
CPP_HASHES = {'BridgeIsIdle': '1b4de743ffb78fd9a58d815abc40cd6b78a546307d541fca0e0dcd48009a751e',
 'Core_Attach': 'd070954a6ec1d09c204c8a76e96f1b7f548aac7c5cfb1be43b5697782c2116b8',
 'Core_Detach': '1684148f1e9982b50e746583c67a917366203664f326966174358bedb3ef1ee6',
 'Core_GetLastError': 'fc400332ecd13144667f3d7e34a5b93c925950aa253d61fcfbd45c62d75e8658',
 'Core_GetStatus': 'c6aa6ee58893fb188d7e2c32d0930dd878b600e492ec26ec726488264bc51cb3',
 'Core_LocalizeDebugMenu': '93ae73c560f90d17e989ae70be2032fc77490ad6f670a369f39cb98e9b7b877c',
 'Core_PatchFile': 'f72633780200995769d21d3d7b7d5b4ff9558ca58620702e1e03f78c0840eff8',
 'Core_SetCheat': '46ebf3e99c08335e8ac33faf64b254fbb5697682e3ee4ed541c1d1346257af21',
 'Core_WriteProcessMem': '1a7c39a67112de5b6a9a63c20c1f64ac84b420e2a70e98c409f41114ba2d2d62',
 'EnsureMainThreadBridge': 'c970290089fe6c724d1c3100c83e47eb0b6ec22d9693e47686658e61a31e02a8',
 'FindRemoteExport': 'b40ac05e510e78cc5a597ee478f069b19acf441e95eb938fe71ac94ad34e84d2',
 'FitsImage': 'cfd46998977cd3e45066ed8fd0bc161a7659482ae5ca7b6a095c866154557aaf',
 'SubmitBridgeCommand': '08f29092da4a0938e89c4a13ffb9a5d2ab226808faa046f0a95f0f25119440aa',
 'TeleportMonarch': 'ff81efe12bfa4ce4aaff85eaee8059066c3a60bd2dad1432ed4a7969f7b36d10'}
# R92 reviewed: the mount supplement adds cleanup, toggle and maintenance only.
PY_HASHES = {('KingdomTrainer.pyw', 'ProcessHooker'): {'maintain_custom_cheats': '76f3811475b914e233114572859f8b96d44d0ea1e062f2218f8c21a1046fb91e', '__init__': '5d892f0cb83ac78d623e7dfcff9dc8be42ebc0c35cfa37414117865b81a6e990',
                                           '_setup_core_signatures': '74bfe83a024fdd59659163d4c7757e101bddf23086c60a87fa5750867de635f1',
                                           'attach': '41e3739de661577a7cfcc61498117565efce178ec8af6c873bb5f221a61556ef',
                                           'detach': 'a5e02756938264a81ba93cca325e3e6a5712ee855a415223d9220bf412ffd9b7',
                                           'find_process': '53bc8f2a7c99947d67ddeb1a28564b1aa744b4b0b0cdf3e7e1c8f58d242a3a9f',
                                           'native_error_events': '936c7250a231bbb1f5b20f406266a4db6b0dd8340618bb319a0a903100fc4b36',
                                           'set_cheat': 'f47b04bd82ba6358606d383b27344738f936331557c501cbbd73ecbe845dd92d',
                                           'set_monarch_speed': 'c9316b06f79869125fb3c8463b55826a76441a5ad63db4895dfcd51c151d9f3c'},
 ('treasury_link.py', 'TreasuryLink'): {'find_bank': '6779cefa6f075c2a741ae70778a46d271e055ebd5d39c70731ad3f3335a94bc0',
                                        'map_amount': 'f48efde0792a1a527221b2e37a58ee35a646a1bbc8bd538affdadd26f43c1f31',
                                        'map_values': '3091cc3418dc27198ebe5d4648966ba510e0fa2a9705d0434895a2e5fe6f0e61',
                                        'other_purse_units': '9f3c378753fbad4020337fbd923041004469a1d77c3829eb67dae21fe5d2f6dc',
                                        'purse_settled': '64d418e1612a00cd19f00420d725a429951ef04c7c2b57fb3a6fb7206ab17b6c',
                                        'tick': 'f8903dd25b9237a717d41b4793c2bef78afb70cefd855f0757ba142ee959954f'},
 ('workshop_runtime.py', 'WorkshopRuntime'): {'__init__': '2bcbdf26a91f3e01c2d3e780dd8b3f67558623d51de6c7d1258fddaed064c0cb',
                                              'camera_marshaller': '4ad91de874d879bd394f61f92d5b9f31123cf62512a867572a137a759fc77d64',
                                              'ensure_debug': 'ae24fe6177d5fe068e386fd67ea8022dc9649f5c827869f4f99ee6eb463b3a5b',
                                              'float_call': '7532a9021289d77fc213091940e91e420532645798898fd96cd4b55d9528e979',
                                              'get_float': '26b12cfa758aaebcd62897c86e5655b0987ecf15171b2d77d452742b9a0f821b',
                                              'invoke': '64f38ac298cc54dcb9d2cc7af23bf4c63e03dc6be62a6f4dc5d695f3abb029e9',
                                              'managed_info': '3b084901bb6cf092f09613d800d05d9207c3a9b3cfad1b81bf4a7b9d4febeee7',
                                              'set_switch': 'b1ed5a7d03c6532653fea20e886ae4d1e3809b37b758b3e2568d66cac1a3baf7',
                                              'switch_state': '294edddac6f49f3a8f4cf92363026c8fcd906f389f336b401d7e8ef928f9a99d',
                                              'update_fps_text': 'f7ac0796364856691cf848db6b209f44dccb5aeb794798a9f2ace59fc85aa8c3'}}


def digest(text):
    return hashlib.sha256(text.encode('utf8')).hexdigest()


def baseline_bytes(filename):
    raw = (BASE / filename).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == BASE_HASHES[filename], 'R85 baseline changed: ' + filename
    return raw


def native_before_audit(source):
    from native_recovery_contract_r88 import native_before_recovery
    source=native_before_recovery(source)
    from native_wallet_contract_r83 import functions
    baseline = baseline_bytes('trainer_core.cpp').decode('utf8').replace('\r\n', '\n')
    old, current = functions(baseline), functions(source)
    assert current.keys() == old.keys() | {'FitsImage'}, 'Unreviewed native function addition/removal'
    changed = {name for name in current if name not in old or
               source[slice(*current[name])] != baseline[slice(*old[name])]}
    assert changed == CPP_HASHES.keys(), 'Unreviewed R86 native body set: ' + str(changed ^ CPP_HASHES.keys())
    edits = []
    for name, expected in CPP_HASHES.items():
        start, end = current[name]
        assert digest(source[start:end]) == expected, 'Unreviewed R86 native change: ' + name
        replacement = baseline[slice(*old[name])] if name in old else ''
        edits.append((start, end, replacement))
    for start, end, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[end:]
    replacements = {
        '#include "native_diagnostics.h"': 'static char g_LastErrorMsg[256] = "OK";',
        '#include "localization_journal.h"\n': '',
        '#include "native_file_patch.h"\n': '',
    }
    for reviewed, replacement in replacements.items():
        assert source.count(reviewed) == 1, 'Reviewed R86 include missing/duplicated: ' + reviewed
        source = source.replace(reviewed, replacement, 1)
    assert source.split() == baseline.split(), 'Native change outside pinned R86 audit fragments'
    return source


def python_before_audit(source, filename, class_name):
    key = (filename, class_name)
    if key not in PY_HASHES:
        return ast.parse(source)
    baseline = ast.parse(baseline_bytes(filename).decode('utf8'))
    current = copy.deepcopy(ast.parse(source))
    cls = lambda tree: next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    old, new = cls(baseline), cls(current)
    methods = lambda node: {item.name: item for item in node.body if isinstance(item, ast.FunctionDef)}
    old_methods, new_methods = methods(old), methods(new)
    added = set(PY_HASHES[key]) - old_methods.keys()
    assert new_methods.keys() == old_methods.keys() | added, 'Unreviewed R86 method addition/removal'
    changed = {name for name in new_methods if name not in old_methods or
               ast.dump(new_methods[name]) != ast.dump(old_methods[name])}
    assert changed == PY_HASHES[key].keys(), 'Unreviewed R86 Python method set: ' + str(changed ^ PY_HASHES[key].keys())
    for name, expected in PY_HASHES[key].items():
        assert digest(ast.dump(new_methods[name], include_attributes=False)) == expected, 'Unreviewed R86 Python change: ' + name
    new.body = [copy.deepcopy(old_methods[item.name]) if isinstance(item, ast.FunctionDef) and item.name in changed else item
                for item in new.body if not (isinstance(item, ast.FunctionDef) and item.name in added)]
    assert ast.dump(new, include_attributes=False) == ast.dump(old, include_attributes=False), 'Unreviewed R86 class content'
    if filename in ('treasury_link.py', 'workshop_runtime.py'):
        imports = ['from win32_bindings import configure_memory_api',
                   'from remote_scratch import RemoteScratch' + (', tracked_call' if filename == 'workshop_runtime.py' else '')]
        # R89 reviewed multi-currency purse accounting; exact body hashes above.
        if filename=='treasury_link.py':imports.extend(('import struct','from wallet_audit import CURRENCIES'))
        for text in imports:
            reviewed = ast.dump(ast.parse(text).body[0], include_attributes=False)
            matches = [item for item in current.body if ast.dump(item, include_attributes=False) == reviewed]
            assert len(matches) == 1, 'Reviewed R86 import missing/duplicated: ' + text
            current.body.remove(matches[0])
        assert ast.dump(current, include_attributes=False) == ast.dump(baseline, include_attributes=False), 'Unreviewed R86 module content'
    return current


def workshop_before_audit_bytes(raw):
    python_before_audit(raw.decode('utf8'), 'workshop_runtime.py', 'WorkshopRuntime')
    return baseline_bytes('workshop_runtime.py')


# These negative controls are executed explicitly with this contract module.
import pytest


@pytest.mark.parametrize('name', tuple(CPP_HASHES))
def test_each_reviewed_native_body_rejects_an_unpinned_change(name):
    from native_wallet_contract_r83 import functions
    source = (ROOT / 'trainer_core.cpp').read_text(encoding='utf8')
    start, end = functions(source)[name]
    brace = source.index('{', start, end)
    modified = source[:brace + 1] + '(void)0;' + source[brace + 1:]
    with pytest.raises(AssertionError, match='Unreviewed R86 native change|outside reviewed R91 summon exclusion'):
        native_before_audit(modified)


def test_unreviewed_native_body_and_external_declaration_are_rejected():
    from native_wallet_contract_r83 import functions
    source = (ROOT / 'trainer_core.cpp').read_text(encoding='utf8')
    start, end = functions(source)['Core_ReadProcessMem']
    brace = source.index('{', start, end)
    modified = source[:brace + 1] + '(void)0;' + source[brace + 1:]
    with pytest.raises(AssertionError, match='Unreviewed R86 native body set|outside reviewed R91 summon exclusion'):
        native_before_audit(modified)
    with pytest.raises(AssertionError, match='outside pinned R86|outside reviewed R91 summon exclusion'):
        native_before_audit(source + '\nstatic int unreviewed_r86 = 1;\n')


PY_CASES = [(filename, class_name, method) for (filename, class_name), methods in PY_HASHES.items() for method in methods]


@pytest.mark.parametrize('filename,class_name,method_name', PY_CASES)
def test_each_reviewed_python_method_rejects_an_unpinned_change(filename, class_name, method_name):
    tree = ast.parse((ROOT / filename).read_text(encoding='utf8'))
    cls = next(item for item in tree.body if isinstance(item, ast.ClassDef) and item.name == class_name)
    method = next(item for item in cls.body if isinstance(item, ast.FunctionDef) and item.name == method_name)
    method.body.append(ast.Expr(value=ast.Constant(value=90086)))
    modified = ast.unparse(ast.fix_missing_locations(tree))
    with pytest.raises(AssertionError, match='Unreviewed R86 Python change'):
        python_before_audit(modified, filename, class_name)


def test_unreviewed_python_method_and_module_import_are_rejected():
    source = (ROOT / 'workshop_runtime.py').read_text(encoding='utf8')
    tree = ast.parse(source)
    cls = next(item for item in tree.body if isinstance(item, ast.ClassDef) and item.name == 'WorkshopRuntime')
    method = next(item for item in cls.body if isinstance(item, ast.FunctionDef) and item.name == 'ptr')
    method.body.append(ast.Expr(value=ast.Constant(value=90086)))
    modified = ast.unparse(ast.fix_missing_locations(tree))
    with pytest.raises(AssertionError, match='Unreviewed R86 Python method set'):
        python_before_audit(modified, 'workshop_runtime.py', 'WorkshopRuntime')
    with pytest.raises(AssertionError, match='Unreviewed R86 module content'):
        workshop_before_audit_bytes((source + '\nimport fractions\n').encode('utf8'))
