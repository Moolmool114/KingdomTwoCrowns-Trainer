"""Read the Windows game image and check candidates against reviewed entry shapes."""
from functools import lru_cache
from hashlib import file_digest, sha256
from heapq import nsmallest
import json
from pathlib import Path
import struct
import sys

import pefile

from game_compatibility import CORE_GAME_FILES
from rule_contracts import CONTRACTS


RECIPE_PATH = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets/game_discovery_contracts.json'
CAMP_ENTRY = 'Forest.UpdateRegion'
CAMP_CALLEE = 'ForestItem.FadeAndRemove'
ENTRY_LABELS = {
    CAMP_ENTRY: '砍树保留营地',
    'Pikeman.DecrementPikeUses': '长矛使用次数不减',
    'Boulder.HitObject': '投石车无误伤 · 石弹',
    'DamagingArea.OnTriggerEnter2D': '投石车无误伤 · 火焰',
    'Pool.GetPoolByInstance': '投石车无误伤 · 火桶来源',
    'Banker.Payout': '国库 · 税官出款',
    'DebugTools.SpawnPrefab': '开发者工坊 · 生成单位',
    'NetworkBigBoss.get_HasWorldAuth': '世界权限 · 核对入口',
}
MAX_MATCHES = 8
MAX_REFERENCE_CANDIDATES = 4096


@lru_cache(maxsize=1)
def recipes():
    document = json.loads(RECIPE_PATH.read_bytes())
    if document['schema'] != 1:
        raise ValueError('游戏入口对照表版本不受支持')
    return {row['symbol']: row for row in document['targets']}


def game_files(report):
    files = report.get('files', {})
    return {name: files.get(name, {}).get('sha256') for name in CORE_GAME_FILES}


def file_sha256(path):
    with Path(path).open('rb') as handle:
        return file_digest(handle, 'sha256').hexdigest()


class GameEntryEvidence:
    def __init__(self, directory, symbol):
        if symbol not in ENTRY_LABELS:
            raise ValueError('这个入口没有可用的旧版对照')
        self.path = Path(directory) / 'GameAssembly.dll'
        self.symbol = symbol
        self.index = {}
        self.results = {}

    def __enter__(self):
        if not 0 < self.path.stat().st_size <= 512 * 1024 * 1024:
            raise ValueError('游戏程序集大小异常')
        self.image = pefile.PE(str(self.path), fast_load=True)
        try:
            if self.image.FILE_HEADER.Machine != 0x8664:
                raise ValueError('需要 Windows 64 位游戏')
            directory = self.image.OPTIONAL_HEADER.DATA_DIRECTORY[3]
            if not 0 < directory.Size <= 16 * 1024 * 1024 or directory.Size % 12:
                raise ValueError('游戏函数边界表无法读取')
            raw = self.image.get_data(directory.VirtualAddress, directory.Size)
            if len(raw) != directory.Size:
                raise ValueError('游戏函数边界表不完整')
            self.function_table = directory.VirtualAddress, directory.Size
            symbols = [self.symbol, CAMP_CALLEE] if self.symbol == CAMP_ENTRY else [self.symbol]
            self.index = {recipes()[name]['span']: set() for name in symbols}
            for start, stop, _ in struct.iter_unpack('<III', raw):
                span = stop - start
                if start > 0 and span in self.index:
                    self.index[span].add(start)
            return self
        except (OSError, ValueError, KeyError, IndexError, struct.error, pefile.PEFormatError):
            self.image.close()
            raise

    def __exit__(self, *_):
        self.image.close()

    def context(self, local_state):
        row = recipes()[self.symbol]
        facts = {'game': 'Kingdom Two Crowns', 'entry': self.symbol, 'feature': ENTRY_LABELS[self.symbol],
                 'reference_function_length': row['span'], 'reference_relocations': len(row['references']),
                 'initial_local_check': local_state, 'functions_with_reference_length': len(self.index[row['span']])}
        if self.symbol == CAMP_ENTRY:
            facts.update(owner='Forest', parameters=[], dependent_call='ForestItem.FadeAndRemove(float)',
                         behaviour='The existing switch preserves the beggar and merchant camps during forest clearing.')
        return facts

    def _section_name(self, address):
        section = self.image.get_section_by_rva(address)
        return section.Name.rstrip(b'\0').decode('ascii') if section is not None else None

    def _shape_matches(self, row, address, body):
        normalized = bytearray(body)
        for offset, width, end, _ in row['references']:
            normalized[offset:offset + width] = bytes(width)
        if sha256(normalized).hexdigest() != row['normalized']:
            return False
        return self._references_match(row['references'], address, body)

    def _references_match(self, references, address, body):
        for offset, width, end, section in references:
            displacement = int.from_bytes(body[offset:offset + width], 'little', signed=True)
            if self._section_name(address + end + displacement) != section:
                return False
        return True

    def locations(self, symbol, strategy):
        key = symbol, strategy
        if key in self.results:
            return self.results[key]
        row = recipes()[symbol]
        span = row['span']
        hits = []
        for address in sorted(self.index[span]):
            section = self.image.get_section_by_rva(address)
            if section is None or section.Characteristics & 0x20000000 == 0:
                continue
            body = self.image.get_data(address, span + row['tail_size'])
            if len(body) != span + row['tail_size'] or sha256(body[span:]).hexdigest() != row['tail_sha256']:
                continue
            exact = sha256(body[:span]).hexdigest() == row['sha256']
            if exact or (strategy == 'relocations' and self._shape_matches(row, address, body[:span])):
                hits.append((address, exact))
                if len(hits) > MAX_MATCHES:
                    break
        self.results[key] = tuple(hits)
        return self.results[key]

    def reference_candidates(self, cancelled=None):
        """Find leads for review when the old function body no longer matches."""
        row = recipes()[self.symbol]
        references = tuple(ref for ref in row['references'] if ref[1] == 4)
        if len({(offset, end) for offset, _, end, _ in references}) < 4:
            return None, False
        span = row['span']
        minimum = max(max(offset + size, end) for offset, size, end, _ in references)
        positions = sorted(self.index[span])
        hits = self._reference_hits(positions[:MAX_REFERENCE_CANDIDATES], minimum, references, cancelled)
        limited = len(positions) > MAX_REFERENCE_CANDIDATES
        if hits or limited:
            return hits, limited

        # A small code change can change the function's length as well. Reuse
        # the existing function table and compare only entries near that length.
        table = self.image.get_data(*self.function_table)
        if len(table) != self.function_table[1]:
            raise ValueError('游戏函数边界表不完整')
        width = min(64, max(8, span // 10))
        nearby = ((abs(size - span), start, size) for start, size in _function_spans(table, cancelled)
                  if size != span and size >= minimum and abs(size - span) <= width)
        allowance = MAX_REFERENCE_CANDIDATES - len(positions)
        candidates = nsmallest(allowance + 1, nearby)
        addresses = (address for _, address, _ in candidates[:allowance])
        return self._reference_hits(addresses, minimum, references, cancelled), len(candidates) > allowance

    def _reference_hits(self, addresses, minimum, references, cancelled):
        # These matches use only reference structure. They never feed a rule installer.
        hits = []
        visited = set()
        for index, address in enumerate(addresses):
            if cancelled and index % 128 == 0 and cancelled():
                raise InterruptedError
            if address in visited:
                continue
            visited.add(address)
            section = self.image.get_section_by_rva(address)
            if section is None or not section.Characteristics & 0x20000000:
                continue
            body = self.image.get_data(address, minimum)
            if len(body) == minimum and self._references_match(references, address, body):
                hits.append((address, False))
                if len(hits) > MAX_MATCHES:
                    break
        return tuple(hits)

    def facts(self, address, exact):
        row = recipes()[self.symbol]
        facts = {'same_location_as_reference': address == row['rva'], 'exact_code': exact,
                 'matched_instruction_shape': True, 'executable_function_boundary': True}
        if self.symbol == CAMP_ENTRY:
            facts['named_removal_call_matches'] = self.camp_proof(address) is not None
        return facts

    def reference_facts(self, address):
        row = recipes()[self.symbol]
        return {'same_location_as_reference': address == row['rva'], 'reference_sections_match': True,
                'matched_instruction_shape': False, 'evidence': 'reference_layout_only'}

    def camp_proof(self, address):
        if self.symbol != CAMP_ENTRY:
            return None
        hits = self.locations(CAMP_ENTRY, 'relocations')
        if len(hits) != 1 or hits[0][0] != address:
            return None
        callees = self.locations(CAMP_CALLEE, 'relocations')
        if len(callees) != 1:
            return None
        callee = callees[0][0]
        rule = CONTRACTS['camp']
        body = self.image.get_data(address, rule['size'])
        original = body[rule['site']:rule['site'] + 5]
        if len(body) != rule['size'] or len(original) != 5 or original[0] != 0xE8:
            return None
        if address + rule['site'] + 5 + struct.unpack_from('<i', original, 1)[0] != callee:
            return None
        dependency = recipes()[CAMP_CALLEE]
        return {'entry': CAMP_ENTRY, 'rva': address, 'sha256': sha256(body).hexdigest(),
                'callee_rva': callee, 'callee_sha256': sha256(self.image.get_data(callee, dependency['span'])).hexdigest()}


def _function_spans(table, cancelled):
    for index, (start, end, _) in enumerate(struct.iter_unpack('<III', table)):
        if cancelled and index % 4096 == 0 and cancelled():
            raise InterruptedError
        if 0 < start < end:
            yield start, end - start


# Installable rules need a feature-specific verifier. The other recipes can
# narrow a search, but do not authorize a rule change by themselves.
def _verify_camp(evidence, candidate):
    return evidence.camp_proof(candidate)


ENTRY_VALIDATORS = {CAMP_ENTRY: _verify_camp}
