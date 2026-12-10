"""Precisely undo pinned R83 wallet edits for earlier preservation contracts.

Hashes pin each reviewed fragment; the remainder must still equal R82. This
does not authorize changes to other native functions or Python class methods.
"""
import ast
import copy
import hashlib
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'scratch/session_r83/before'
CHANGED = ('Core_Detach', 'ApplyOverflowObserver', 'Core_SetCheat',
           'Core_GetCheat', 'BridgeIsIdle', 'Core_TransferTreasury', 'ResetProcessCaches')
ADDED = ('OverflowCounterCode', 'OverflowRoutingCode', 'CapacityCoopFlag',
         'ApplyCapacityOnMainThread', 'TransferTreasury', 'Core_StoreCapacityOverflow',
         'Core_GetWalletCapacityOriginal', 'WalletGrantMethod', 'Core_GrantResource')
CPP_HASHES = {'Core_Detach': '8a5c008f10b0518d7e90023b90ecf90b948b73f9ac0b15127fe5520f07fbeee9',
 'ApplyOverflowObserver': '52d5fae84e1487c256e53ffdd4e1a20498bb161d77320b021f7c2967f2ec966e',
 'Core_SetCheat': '88328d385c4b62265fdb2f6ad152a58ea4a63c120e454a46135014c16cc4bea9',
 'Core_GetCheat': '7be39df204c36d3791928c8a08f4d6658d4e4222e53f4761cd4269c3403f0276',
 'BridgeIsIdle': '950e26f49fb97665f822c171350da9402d036b10b9bce3f2f222ba4348688771',
 'Core_TransferTreasury': '7710ca83ef02cca9df9fe493a1c874211c7565f6ba84491dd02291eb3c2d2ca5',
 'ResetProcessCaches': '69958159011016b4a4d679fb74366b716a7f25fb491e2e5edb6ac2b9c01d1a26',
 'OverflowCounterCode': 'ff09e71b84cd7267a9dc7220dd62231b962bc6c04319ae4ef7e409eca542befc',
 'OverflowRoutingCode': '323741e28bbcb79091d646972fbd337364063ac6e79050aacf37c6b0fb83161d',
 'CapacityCoopFlag': '304b268a25b38e63e1af7225f7b513e132cc180a644460340b9c51e77f3b4f73',
 'ApplyCapacityOnMainThread': 'bd9f0f2ca5d1bcf5f2eea250d141e6fe23f7bab93ae0b35c3d2fc4be3e5972d5',
 'TransferTreasury': 'fa579ab76bc3df00a67be8c7ac6f9136f5039c056d429aa51018678f1d3bbb2e',
 'Core_StoreCapacityOverflow': '27118b91a3813ebd7d1b05285f20cfce6ba087ebfc58057851c702bc6448b6ca',
 'Core_GetWalletCapacityOriginal': '52b8634ad66e7d4e914c1d6a5f31f2c0dd83a47bac27407922b07bc381c97472',
 'WalletGrantMethod': '29218ce18b6cac51ae967e58265cad0587b4c16c8e3b62708b0ffd4acaa747c5',
 'Core_GrantResource': '57850a3cf21ba711d5a218b8ac8cf8c9cf5a02d244426c22c8c865247d562de0',
 'bridge_declaration': 'cbf76f11ff4a5e66477be54de9db91732ee0da56b83fc7157d5b039186c16924',
 'restore_include': '9f21b4fc7da06664e7941c42801f5b03d5ab5fcf35c2edb043daddc7ae1c9f9b',
 'grant_include': 'be6b178c557265fb09d0e94cb25a2ed6d9b2dac7284135f85bd57921ea2b1087',
 'money_locks': 'dfe8bc665b4751bf16a8e4112a3738aa1f4bd79b5fecec5fdc8f06a7025316fc'}
PY_HASHES = {
    'transfer': 'bc06534668f1e44a4f25eca46ed3b7a4f4b115dd374eb470a6293afc43d0872e',
    'grant_resource': 'd6de26095a0a4e47a167348154174213fcf1d1917436e10d7fde347fb9301b9f',
    'close_wallet_capacity': '3ae73ebc9898c80176e3c5ed17ff63144f3d3b859422cb20401b053dba7a0cd4',
}


def digest(text):
    return hashlib.sha256(text.encode('utf8')).hexdigest()


def functions(source):
    # Mask comments/string literals before balancing, preserving all offsets.
    mask = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                  lambda m: ''.join('\n' if c == '\n' else ' ' for c in m[0]), source)
    result = {}
    pattern = r'^(?:static|EXPORT_API) [^;{}\n]*?\b(\w+)\([^;{}]*\)\s*\{'
    for match in re.finditer(pattern, mask, re.M):
        # Function candidates must start at file scope, never inside a body.
        if mask[:match.start()].count('{') != mask[:match.start()].count('}'):
            continue
        end = match.end()
        depth = 1
        while depth:
            assert end < len(mask), match[1]
            depth += (mask[end] == '{') - (mask[end] == '}')
            end += 1
        assert match[1] not in result, match[1]
        result[match[1]] = (match.start(), end)
    return result


def fragments(source):
    found = functions(source)
    assert set(CHANGED + ADDED) <= found.keys(), 'Reviewed native function missing or changed signature'
    result = {name: (found[name][0], found[name][1], source[slice(*found[name])])
              for name in CHANGED + ADDED}
    pieces = {
        'bridge_declaration': 'static bool BridgeIsIdle();\n',
        'restore_include': '#include "wallet_capacity_restore_generated.h"\n',
        'grant_include': '#include "wallet_grant_generated.h"\n',
    }
    start = source.index('static SRWLOCK g_MoneyModeLock=SRWLOCK_INIT;')
    end = source.index('\n};', source.index('struct MoneyReadGuard {', start)) + len('\n};\n')
    pieces['money_locks'] = source[start:end]
    for name, piece in pieces.items():
        assert source.count(piece) == 1, name
        start = source.index(piece)
        result[name] = (start, start + len(piece), piece)
    return result


def native_before_wallet(source):
    from native_audit_contract_r86 import native_before_audit
    source = native_before_audit(source)
    baseline = (BASE / 'trainer_core.cpp').read_text(encoding='utf8')
    old = functions(baseline)
    reviewed = fragments(source)
    assert reviewed.keys() == CPP_HASHES.keys()
    edits = []
    for name, (start, end, text) in reviewed.items():
        assert digest(text) == CPP_HASHES[name], 'Unreviewed native change: ' + name
        replacement = baseline[slice(*old[name])] if name in CHANGED else ''
        edits.append((start, end, replacement))
    for start, end, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[end:]
    assert source.split() == baseline.split(), 'Native change outside pinned R83 wallet fragments'
    return source


def python_before_wallet(source, filename, class_name, changed, added=()):
    baseline = ast.parse((BASE / filename).read_text(encoding='utf8'))
    from native_audit_contract_r86 import python_before_audit
    current = copy.deepcopy(python_before_audit(source, filename, class_name))
    cls = lambda t: next(n for n in t.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    old, new = cls(baseline), cls(current)
    old_methods = {n.name: n for n in old.body if isinstance(n, ast.FunctionDef)}
    new_methods = {n.name: n for n in new.body if isinstance(n, ast.FunctionDef)}
    assert new_methods.keys() == old_methods.keys() | set(added)
    assert {k for k in old_methods if ast.dump(old_methods[k]) != ast.dump(new_methods[k])} == set(changed)
    for name in tuple(changed) + tuple(added):
        assert digest(ast.dump(new_methods[name], include_attributes=False)) == PY_HASHES[name], name
    new.body = [copy.deepcopy(old_methods[n.name]) if isinstance(n, ast.FunctionDef) and n.name in changed else n
                for n in new.body if not (isinstance(n, ast.FunctionDef) and n.name in added)]
    assert ast.dump(new, include_attributes=False) == ast.dump(old, include_attributes=False)
    if filename == 'treasury_link.py':
        assert ast.dump(current, include_attributes=False) == ast.dump(baseline, include_attributes=False)
    return current
