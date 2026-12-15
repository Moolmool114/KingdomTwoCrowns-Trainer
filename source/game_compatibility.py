"""Select Crownwatch's existing local game bindings using immutable ABI evidence."""

from dataclasses import dataclass, field
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import MappingProxyType

import pefile


PROFILES = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets/game_binding_families.json'
CORE_GAME_FILES = ('GameAssembly.dll', 'UnityPlayer.dll',
                   'KingdomTwoCrowns_Data/il2cpp_data/Metadata/global-metadata.dat')
GAME251_HUD_RULES = 'game251-hud'
SWITCH_ALIASES = {'day_night_pause': 'DIR_DAY_NIGHT_TOGGLE'}


@dataclass(frozen=True)
class HudBindings:
    id: str
    attach_layout: int | None = None
    slots: object = field(default_factory=lambda: MappingProxyType({}))
    reads: object = field(default_factory=lambda: MappingProxyType({}))
    indirect_reads: object = field(default_factory=lambda: MappingProxyType({}))
    relocation: tuple[int, int, int] = (0, 0, 0)
    digests: object = field(default_factory=lambda: MappingProxyType({}))

    def rva(self, original):
        start, stop, displacement = self.relocation
        return original + displacement if start <= original < stop else original

    def original_rva(self, loaded):
        start, stop, displacement = self.relocation
        return loaded - displacement if start + displacement <= loaded < stop + displacement else loaded


@dataclass(frozen=True)
class WriteBindings:
    id: str
    native_layout: int
    relocated_from: int = 0
    relocated_until: int = 0
    displacement: int = 0
    digests: object = field(default_factory=lambda: MappingProxyType({}))
    switches: object = field(default_factory=lambda: MappingProxyType({}))
    controls: frozenset[str] = frozenset()
    rva_map: object = field(default_factory=lambda: MappingProxyType({}))
    reverse_rva_map: object = field(default_factory=lambda: MappingProxyType({}))
    slots: object = field(default_factory=lambda: MappingProxyType({}))
    native_attach_layout: int | None = None
    layout_rvas: object = field(default_factory=lambda: MappingProxyType({}))
    reverse_layout_rvas: object = field(default_factory=lambda: MappingProxyType({}))

    def rva(self, original):
        if original in self.rva_map:
            return self.rva_map[original]
        if self.relocated_from <= original < self.relocated_until:
            return original + self.displacement
        return original

    def original_rva(self, loaded):
        if loaded in self.reverse_rva_map:
            return self.reverse_rva_map[loaded]
        if self.relocated_from + self.displacement <= loaded < self.relocated_until + self.displacement:
            return loaded - self.displacement
        return loaded

    def digest(self, original):
        return self.digests.get(original, original)


@dataclass(frozen=True)
class GameBindings:
    id: str
    hud: HudBindings
    write: WriteBindings | None

    @property
    def native_layout(self):
        if self.write is not None and self.write.native_layout in (0, 1, 3):
            return self.write.native_layout
        if self.hud.attach_layout is not None:
            return self.hud.attach_layout
        return self.write.native_layout

    @property
    def native_attach_layout(self):
        return (self.write.native_attach_layout if self.write else None) or self.native_layout

    @property
    def hud_only(self):
        return self.write is None

    @property
    def classic_writes(self):
        return self.write is not None and self.write.native_layout in (0, 1, 3)

    def supports_write(self, control):
        canonical = SWITCH_ALIASES.get(control, control)
        return self.classic_writes or bool(self.write and (canonical in self.write.switches or canonical in self.write.controls))

    def rva(self, original):
        return self.write.rva(original) if self.write else original

    def original_rva(self, loaded):
        return self.write.original_rva(loaded) if self.write else loaded

    def digest(self, original):
        return self.write.digest(original) if self.write else original

    def layout_rva(self, original):
        return self.write.layout_rvas.get(original, original) if self.write else original

    def layout_reference(self, loaded):
        return self.write.reverse_layout_rvas.get(loaded, loaded) if self.write else loaded


BASE_BINDINGS = GameBindings('ktc-game247-original', HudBindings('ktc-classic-hud'),
                            WriteBindings('ktc-classic-write', 0))


@lru_cache(maxsize=1)
def _catalog():
    payload = json.loads(PROFILES.read_bytes())
    if payload.get('schema') != 2:
        raise ValueError('Unsupported game binding family catalog')
    return payload


@lru_cache(maxsize=1)
def _profiles():
    payload = _catalog()
    return {row['id']: row for row in payload['families']}


@lru_cache(maxsize=8)
def _hud_profile(profile_id):
    row = _catalog()['hud_profiles'][profile_id]
    def reads(key):
        return MappingProxyType({name: (int(rva, 16), size, digest)
                                 for name, (rva, size, digest) in row.get(key, {}).items()})
    return HudBindings(profile_id, row.get('attach_layout'),
                       MappingProxyType({int(old, 16): int(new, 16)
                                         for old, new in row.get('slots', {}).items()}),
                       reads('reads'), reads('indirect_reads'), tuple(row.get('relocation', (0, 0, 0))),
                       MappingProxyType(dict(row.get('contract_digests', {}))))


@lru_cache(maxsize=8)
def _write_profile(profile_id):
    if profile_id is None:
        return None
    row = _catalog()['write_profiles'][profile_id]
    start, stop, displacement = row.get('relocation', (0, 0, 0))
    rva_map = {int(old, 16): int(new, 16) for old, new in row.get('rva_map', {}).items()}
    reverse_rva_map = {new: old for old, new in rva_map.items()}
    slots = {int(old, 16): int(new, 16) for old, new in row.get('slots', {}).items()}
    layout_rvas = {int(old, 16): int(new, 16) for old, new in row.get('layout_rvas', {}).items()}
    return WriteBindings(profile_id, row['native_layout'], start, stop, displacement,
                         MappingProxyType(dict(row.get('contract_digests', {}))),
                         MappingProxyType(dict(row.get('switches', {}))),
                         frozenset(row.get('controls', ())),
                         MappingProxyType(rva_map),
                         MappingProxyType(reverse_rva_map),
                         MappingProxyType(slots), row.get('native_attach_layout'),
                         MappingProxyType(layout_rvas), MappingProxyType({new: old for old, new in layout_rvas.items()}))


@lru_cache(maxsize=8)
def bindings_for(family):
    if not family or family == BASE_BINDINGS.id:
        return BASE_BINDINGS
    row = _profiles()[family]
    hud = _hud_profile(row['hud_profile'])
    write = _write_profile(row.get('write_profile'))
    if hud.attach_layout is None and write is None:
        raise ValueError('No native connection is declared for this game build')
    return GameBindings(family, hud, write)


def bundled_binding_families():
    return tuple(key for key in _profiles() if supports_write_approval(key))


def supports_write_approval(family):
    row = _profiles().get(family)
    write = _write_profile(row.get('write_profile')) if row else None
    return write is not None and write.native_layout in (0, 1, 3)


def binding_profile(family):
    return _profiles().get(family)


def binding(game):
    selected = getattr(game, 'game_bindings', None)
    return selected if isinstance(selected, GameBindings) else BASE_BINDINGS


HUD_ONLY_NOTICE = '当前游戏版本已接通 HUD 读取，修改游戏的功能仍待适配。'
HUD_ONLY_ACTION = '这项功能还没有适配当前游戏版本。'
PARTIAL_WRITE_NOTICE = '当前版本支持 HUD 和部分单人功能。其他游戏功能仍待适配。'


def game_switch(game, control, desired=None):
    """Read or set one game flag approved for this exact build."""
    profile = binding(game).write
    index = profile.switches.get(SWITCH_ALIASES.get(control, control)) if profile else None
    checked_switch = getattr(game.core, 'Core_Game251Switch', None)
    if index is None or checked_switch is None:
        return None
    value = checked_switch(index, -1 if desired is None else int(desired))
    return bool(value) if value in (0, 1) else None


def hud_layout_verified(game):
    profile = (getattr(game, 'fingerprint_report', None) or {}).get('compatibility', {})
    return profile.get('verified') and profile.get('rule_set') in ('game247', GAME251_HUD_RULES)


def hud_slot(game, original):
    """Address of a reviewed HUD data slot. Never use an old slot on a new layout."""
    hud = binding(game).hud
    rva = hud.slots.get(original, 0) if hud.attach_layout is not None else original
    return (game.module_base or 0) + rva if rva and game.module_base else 0


def hud_transform_layout(game):
    """Native Transform child fields used by the read-only scene index.

    Older builds store the child array/count at +0x60/+0x70; Steam 2.5.3 uses
    +0x48/+0x58. The exact verified native getter bytes gate each build.
    """
    hud = binding(game).hud
    row = _catalog()['hud_profiles'].get(hud.id, {}) if hud.attach_layout is not None else {}
    spec = row.get('native_transform') or {}
    return {'array': int(spec.get('array', '60'), 16),
            'count': int(spec.get('count', '70'), 16),
            'count_prologue': bytes.fromhex(spec.get('count_prologue', '8b4170c3')),
            'child_markers': tuple(bytes.fromhex(x) for x in
                                   spec.get('child_markers', ('3b5170', '488b41604863d2488b1cd0')))}


def write_slot(game, original):
    """Address of a reviewed write-side metadata slot. Never use an old slot on a new layout."""
    write = binding(game).write
    if write is not None and write.slots:
        rva = write.slots.get(original, 0)
    else:
        rva = original
    return (game.module_base or 0) + rva if rva and game.module_base else 0


def read_hud_method(game, name, *, indirect=False):
    """Return a verified loaded method and its bytes for read-only derivation."""
    hud = binding(game).hud
    contract = (hud.indirect_reads if indirect else hud.reads).get(name)
    if not contract or not game.module_base:
        return None
    rva, size, expected = contract
    address = game.module_base + rva
    address = game.read_ptr(address) if indirect else address
    raw = game.read_mem(address, size) if address else None
    if raw and len(raw) == size and sha256(raw).hexdigest() == expected:
        return address, raw
    return None


def verify_hud_read(game, name):
    return read_hud_method(game, name) is not None


def known_function(game, base, rva):
    return base + binding(game).rva(rva)


def layout_function(game, base, rva):
    return base + binding(game).layout_rva(rva)

def hud_function(game, base, rva):
    return base + binding(game).hud.rva(rva)

def matches_hud_contract(game, raw, expected):
    return raw is not None and sha256(raw).hexdigest() == binding(game).hud.digests.get(expected, expected)


def invoke_game(runtime, rva, *args):
    """Call a fixed game entry through the existing runtime invocation path."""
    return runtime.invoke(binding(getattr(runtime, 'game', None)).rva(rva), *args)


def matches_contract(game, raw, expected):
    return raw is not None and sha256(raw).hexdigest() == binding(game).digest(expected)


def runtime_image_identity(path):
    """Hash the loader inputs. File checksum, certificate and overlay are not mapped."""
    with pefile.PE(str(path), fast_load=True) as image:
        file_header, header = image.FILE_HEADER, image.OPTIONAL_HEADER
        if file_header.Machine != 0x8664 or header.Magic != 0x20B:
            raise ValueError('Expected the Windows x64 game assembly')
        directories = [[entry.VirtualAddress, entry.Size] for index, entry in enumerate(header.DATA_DIRECTORY)
                       if index != 4]  # Certificate table contains file positions, not RVAs.
        sections = []
        for section in image.sections:
            contents = section.get_data()
            if len(contents) != section.SizeOfRawData:
                raise ValueError('Truncated game assembly section')
            sections.append([section.Name.hex(), section.VirtualAddress, section.Misc_VirtualSize,
                             section.Characteristics, sha256(contents).hexdigest()])
        identity = [file_header.Machine, file_header.Characteristics, header.Magic, header.ImageBase,
                    header.AddressOfEntryPoint, header.SizeOfImage, header.SizeOfHeaders,
                    header.SectionAlignment, header.FileAlignment, header.Subsystem,
                    header.DllCharacteristics, header.SizeOfStackReserve, header.SizeOfStackCommit,
                    header.SizeOfHeapReserve, header.SizeOfHeapCommit, header.NumberOfRvaAndSizes,
                    directories, sections]
        return sha256(json.dumps(identity, separators=(',', ':')).encode('ascii')).hexdigest()


def find_binding_family(assembly, unity_digest, metadata_digest, *, assembly_digest=None):
    """Use a bundled family contract without a version string, Steam ID, or API."""
    candidates = [row for row in _profiles().values() if row.get('selectable', True)
                  and row['unity_sha256'] == unity_digest
                  and row['metadata_sha256'] == metadata_digest
                  and (not row.get('exact_image_only') or row['sha256'][CORE_GAME_FILES[0]] == assembly_digest)]
    if candidates:
        identity = runtime_image_identity(assembly)
        matches = [row for row in candidates if row['runtime_image'] == identity]
        if len(matches) == 1:
            return matches[0]
    return None
