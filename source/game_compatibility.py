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


@dataclass(frozen=True)
class GameBindings:
    id: str
    native_layout: int
    relocated_from: int = 0
    relocated_until: int = 0
    displacement: int = 0
    digests: object = field(default_factory=lambda: MappingProxyType({}))

    def rva(self, original):
        if self.relocated_from <= original < self.relocated_until:
            return original + self.displacement
        return original

    def original_rva(self, loaded):
        if self.relocated_from + self.displacement <= loaded < self.relocated_until + self.displacement:
            return loaded - self.displacement
        return loaded

    def digest(self, original):
        return self.digests.get(original, original)


BASE_BINDINGS = GameBindings('ktc-game247-original', 0)


@lru_cache(maxsize=1)
def _profiles():
    payload = json.loads(PROFILES.read_bytes())
    if payload.get('schema') != 1:
        raise ValueError('Unsupported game binding family catalog')
    return {row['id']: row for row in payload['families']}


@lru_cache(maxsize=2)
def bindings_for(family):
    if not family or family == BASE_BINDINGS.id:
        return BASE_BINDINGS
    row = _profiles()[family]
    start, stop, displacement = row['relocation']
    return GameBindings(family, row['native_layout'], start, stop, displacement,
                        MappingProxyType(dict(row['contract_digests'])))


def bundled_binding_families():
    return tuple(_profiles())


def binding_profile(family):
    return _profiles().get(family)


def binding(game):
    selected = getattr(game, 'game_bindings', None)
    return selected if isinstance(selected, GameBindings) else BASE_BINDINGS


def known_function(game, base, rva):
    return base + binding(game).rva(rva)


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


def find_binding_family(assembly, unity_digest, metadata_digest):
    """Use a bundled family contract without a version string, Steam ID, or API."""
    candidates = [row for row in _profiles().values() if row['unity_sha256'] == unity_digest
                  and row['metadata_sha256'] == metadata_digest]
    if candidates:
        identity = runtime_image_identity(assembly)
        matches = [row for row in candidates if row['runtime_image'] == identity]
        if len(matches) == 1:
            return matches[0]
    return None
