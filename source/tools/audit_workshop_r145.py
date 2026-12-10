"""Read-only comparison against the stock, fingerprinted Windows build.

Run in a new Python process after editing. This checker never loads a Crownwatch
runtime module, attaches to a process or executes a game action.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import struct

from capstone import CS_ARCH_X86, CS_MODE_64, Cs
import pefile


SOURCE = Path(__file__).resolve().parents[1]
CONTRACTS = {
    'save_bookmark': (0x9D5E40, 0xC0, (0x2CCB880,)),
    'load_bookmark': (0x9D4F70, 0xB0, (0x5F1020,)),
    'record_pan_mark': (0x9D6300, 0x40, (0x2CCB880,)),
    'pan_to_mark': (0x9D5940, 0x40, (0x5F0AF0,)),
    'arm_unlock_at_mark': (0x9D8E40, 8, ()),
    'unlock_at_mark_update': (0x9DF71D, 0xA1, (0x2CCB880, 0x5F1020)),
    'spawn_prefab': (0x9DBB00, 0x640, (0x7E2900, 0x6C7490)),
    'stop_pan': (0x9D6CE0, 0x30, (0x5F1A60,)),
    'follow_ruler_without_lead': (0x9D5020, 0xE0, (0x5F1190,)),
    'follow_recent_unit': (0x9D5100, 0x90, (0x5F1190,)),
    'take_recent_unit': (0x9D1DD0, 0x215, (0x9DA6C0, 0x699C40, 0x5F1190)),
    'return_ruler_control': (0x9D1FF0, 0x20, (0x9DA6C0,)),
    'clock_native_setter': (0x9D6210, 0xE0, (0x4E4B30,)),
    'clock_native_increase': (0x9D4B00, 0x120, (0x4E4B30, 0x4E8660)),
    'hide_sprite': (0x693080, 0x34, (0x2C838F0, 0x2C873C0)),
    'local_coop_prompt': (0x9D3B70, 0x90, (0x53CFD0, 0x53D110)),
    'selected_payment_coroutine': (0x693140, 0x80, (0x2C8AEE0,)),
    'open_portals': (0x9D0D20, 0x145, (0x6CC220,)),
    'dead_lands_group': (0x9D8A70, 0x198, (0x724540, 0x725F30)),
    'norse_items_group': (0x9D8D00, 0xD0, (0x725EA0,)),
    'appearance_group': (0x9D5BE0, 0x9B, (0x724B90, 0x725130, 0x725160)),
    **{f'quest_{i}': (address, 0x110, (0x70F570, 0x711180))
       for i, address in enumerate((0x9D91F0, 0x9D90E0, 0x9D9300, 0x9D9410), 5)},
}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def collect(game):
    profiles = json.loads((SOURCE / 'assets/game_build_profiles.json').read_bytes())['profiles']
    wanted = next(profile for profile in profiles if profile.get('rule_set') == 'game243')
    fingerprints = {name: digest(game / name) for name in wanted['sha256']}
    if fingerprints != wanted['sha256']:
        raise SystemExit('Game fingerprint differs from the audited Windows build.')
    image = pefile.PE(str(game / 'GameAssembly.dll'), fast_load=True)
    cap = Cs(CS_ARCH_X86, CS_MODE_64)
    rows = {}
    try:
        for name, (rva, size, calls) in CONTRACTS.items():
            native = image.get_data(rva, size)
            instructions = list(cap.disasm(native, rva))
            targets = {int(i.op_str, 16) for i in instructions
                       if i.mnemonic in ('call', 'jmp') and i.op_str.startswith('0x')}
            missing = set(calls) - targets
            if missing:
                raise AssertionError(f'{name}: missing stock calls {[hex(i) for i in sorted(missing)]}')
            rows[name] = {'rva': hex(rva), 'calls': [hex(i) for i in calls],
                          'bytes_sha256': hashlib.sha256(native).hexdigest()}
        if (image.get_data(0x9D8E40, 8) != bytes.fromhex('c681db04000001c3')
                or struct.unpack('<f', image.get_data(0x9DF775 + 0x26D19C7, 4))[0] != 0.1875):
            raise AssertionError('The stock unlock-at-mark flag or distance differs.')
        # Verify the observed prologues for every capacity gate the runner logs.
        capacity = (SOURCE / 'capacity_hook_targets.h').read_text(encoding='utf-8')
        for address, length, data in re.findall(r'\{(0x[\da-fA-F]+),\s*\d+,\s*(\d+),\s*\{([^}]+)\}', capacity):
            expected = bytes(int(part, 16) for part in data.split(','))
            if image.get_data(int(address, 16), int(length)) != expected:
                raise AssertionError(f'Native wallet entry {address} does not match its baseline.')
            rows[f'capacity_{address}'] = {'rva': address, 'original_length': int(length)}
    finally:
        image.close()
    audited = ('workshop_play.py', 'workshop_spawn.py', 'workshop_author_ui.py', 'workshop_runtime.py',
               'developer_selfcheck.py', 'trainer_core.cpp', 'wallet_gems.h', 'KingdomTrainer.pyw',
               'workshop_ui.py', 'calendar_rewind.py', 'crownwatch_ui/developer_debug_dialog.py',
               'crownwatch_ui/sections.py', 'assets/locales/en.json')
    sources = {}
    for name in audited:
        source = SOURCE / name
        if source.suffix in ('.py', '.pyw'):
            ast.parse(source.read_bytes(), filename=name)
        sources[name] = digest(source)
    return {'game_profile': wanted['id'], 'game_sha256': fingerprints, 'native_contracts': rows, 'sources': sources}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('game', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    evidence = collect(args.game.resolve())
    args.report.write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    print(f'Checked {len(evidence["native_contracts"])} native contracts and {len(evidence["sources"])} source files.')
