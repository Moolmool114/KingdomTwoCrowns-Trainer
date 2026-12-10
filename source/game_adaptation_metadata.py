"""Read registered name clues from the IL2CPP metadata string table."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct

from game_compatibility import CORE_GAME_FILES


_PREFIX = struct.Struct('<II')
_LEGACY_SECTION = struct.Struct('<II')
_COUNTED_SECTION = struct.Struct('<III')
_MAX_STRING_DATA = 32 * 1024 * 1024
_FORMATS = {24, 27, 29, 31}


def workshop_declarations(directory, methods):
    """Check registered workshop names and arities in Assembly-CSharp."""
    if not methods:
        return {}
    try:
        with (Path(directory) / CORE_GAME_FILES[-1]).open('rb') as stream:
            return _workshop_metadata(stream, methods)[1]
    except (OSError, ValueError, struct.error):
        return {}


def workshop_class_index(directory, expected_digest):
    """Read the image-relative class number from the exact metadata verified at connection."""
    path = Path(directory) / CORE_GAME_FILES[-1]
    try:
        with path.open('rb') as file:
            size = file.seek(0, 2)
            if not 0 < size <= 64 * 1024 * 1024:
                return None
            file.seek(0)
            raw = file.read(size + 1)
        if len(raw) == size and sha256(raw).hexdigest() == expected_digest:
            return _workshop_metadata(BytesIO(raw), ())[0]
    except (OSError, ValueError, struct.error):
        pass
    return None


class GameDeclarations:
    """Assembly-CSharp declaration names, with no runtime addresses or executable data."""

    def __init__(self, stream):
        self.stream = stream
        self.size = stream.seek(0, 2)
        stream.seek(0)
        magic, version = _PREFIX.unpack(stream.read(_PREFIX.size))
        if magic != 0xFAB11BAF or version not in (38, 39):
            raise ValueError('unsupported declarations')
        self.header_size = _PREFIX.size + 21 * _COUNTED_SECTION.size
        self.tables = [_COUNTED_SECTION.unpack(stream.read(_COUNTED_SECTION.size)) for _ in range(21)]
        self.sections = {}

        def width(index):
            count = self.tables[index][2]
            return 1 if count <= 255 else 2 if count <= 65535 else 4

        self.type_width = width(19)
        generic_width = width(14)
        parameter_width = width(10) if version == 39 else 4
        _, pair_bytes, pairs = self.tables[18]
        ref_width = pair_bytes // pairs - 4 if pairs else 4
        if ref_width not in (1, 2, 4) or pair_bytes != pairs * (ref_width + 4):
            raise ValueError('unsupported reference width')
        self.type_stride = 68 + 3 * ref_width + generic_width
        self.method_stride = 20 + self.type_width + ref_width + generic_width + parameter_width
        self.field_stride = 8 + ref_width
        image_stride = 32 + 2 * self.type_width
        images = self.table(20, image_stride)
        self.names = self.table(2)
        self.types = self.table(19, self.type_stride)
        spans = []
        for pos in range(0, len(images), image_stride):
            if self.name(struct.unpack_from('<I', images, pos)[0]) == b'Assembly-CSharp.dll':
                start = int.from_bytes(images[pos + 8:pos + 8 + self.type_width], 'little')
                count = struct.unpack_from('<I', images, pos + 8 + self.type_width)[0]
                spans.append((start, count))
        if len(spans) != 1:
            raise ValueError('game assembly unavailable')
        self.start, count = spans[0]
        self.end = self.start + count
        if self.end > self.tables[19][2]:
            raise ValueError('invalid type range')

    @classmethod
    def load(cls, directory, expected_digest):
        with (Path(directory) / CORE_GAME_FILES[-1]).open('rb') as stream:
            raw = stream.read(64 * 1024 * 1024 + 1)
        if len(raw) > 64 * 1024 * 1024 or sha256(raw).hexdigest() != expected_digest:
            raise ValueError('game metadata changed')
        return cls(BytesIO(raw))

    def table(self, index, stride=None):
        offset, length, count = self.tables[index]
        if not (self.header_size <= offset <= self.size and 0 < length <= min(self.size - offset, _MAX_STRING_DATA)):
            raise ValueError('invalid declaration table')
        if stride is not None and length != count * stride:
            raise ValueError('unexpected declaration size')
        if index not in self.sections:
            self.stream.seek(offset)
            data = self.stream.read(length)
            if len(data) != length:
                raise ValueError('truncated declaration table')
            self.sections[index] = data
        return self.sections[index]

    def name(self, index):
        end = self.names.find(b'\0', index, index + 1024)
        if end < 0:
            raise ValueError('invalid declaration name')
        return self.names[index:end]

    def type_names(self):
        for index in range(self.start, self.end):
            name, namespace = struct.unpack_from('<II', self.types, index * self.type_stride)
            yield index, self.name(name), self.name(namespace)

    def members(self, owner, *, fields):
        pos = owner * self.type_stride + self.type_stride
        if fields:
            start_at, count_at, index, stride = pos - 56, pos - 20, 11, self.field_stride
        else:
            start_at, count_at, index, stride = pos - 52, pos - 24, 5, self.method_stride
        first = struct.unpack_from('<I', self.types, start_at)[0]
        count = struct.unpack_from('<H', self.types, count_at)[0]
        if not count:
            return
        if first + count > self.tables[index][2]:
            raise ValueError('invalid member range')
        rows = self.table(index, stride)
        for offset in range(first * stride, (first + count) * stride, stride):
            name = self.name(struct.unpack_from('<I', rows, offset)[0]).decode('utf-8')
            if fields:
                yield name, None
            else:
                if int.from_bytes(rows[offset + 4:offset + 4 + self.type_width], 'little') != owner:
                    raise ValueError('wrong declaring type')
                yield name, struct.unpack_from('<H', rows, offset + stride - 2)[0]


def _workshop_metadata(stream, methods):
    catalog = GameDeclarations(stream)
    owners = [index for index, name, namespace in catalog.type_names()
              if name == b'DebugTools' and not namespace]
    if len(owners) != 1:
        return None, ({key: 'class_missing' for key in methods} if not owners else {})
    owner = owners[0]
    if not methods:
        return owner - catalog.start, {}
    found = dict.fromkeys(methods, 0)
    for method, arity in catalog.members(owner, fields=False):
        key = f'DebugTools.{method}/{arity}'
        if key in found:
            found[key] += 1
    return owner - catalog.start, {
        key: ('missing' if n == 0 else 'found' if n == 1 else 'ambiguous') for key, n in found.items()}


def metadata_names(directory, names):
    """Return name presence only. Names do not establish a type or function binding."""
    if not names:
        return {'status': 'not_needed', 'present': [], 'missing': []}
    path = Path(directory) / CORE_GAME_FILES[-1]
    try:
        with path.open('rb') as file:
            header = file.read(_PREFIX.size)
            if len(header) != _PREFIX.size:
                return {'status': 'unavailable'}
            magic, version = _PREFIX.unpack(header)
            if magic != 0xFAB11BAF or version not in (_FORMATS | {38, 39}):
                return {'status': 'unavailable'}
            # The third section is the names table. v38 added a count to each descriptor.
            section = _COUNTED_SECTION if version in (38, 39) else _LEGACY_SECTION
            file.seek(_PREFIX.size + 2 * section.size)
            descriptor = file.read(section.size)
            if len(descriptor) != section.size:
                return {'status': 'unavailable'}
            offset, length, *_ = section.unpack(descriptor)
            size = file.seek(0, 2)
            if not (_PREFIX.size + 3 * section.size <= offset <= size and 0 < length <= min(_MAX_STRING_DATA, size - offset)):
                return {'status': 'unavailable'}
            file.seek(offset)
            data = file.read(length)
    except OSError:
        return {'status': 'unavailable'}
    if len(data) != length or not data.endswith(b'\0'):
        return {'status': 'unavailable'}
    present, missing = [], []
    for name in names:
        word = name.encode('utf-8') + b'\0'
        (present if data.startswith(word) or b'\0' + word in data else missing).append(name)
    return {'status': 'checked', 'present': present, 'missing': missing}


def dependency_evidence(directory, names, exports, check, *, tested_names=None):
    observed = check.get('runtime_exports') or (check.get('inspection') or {}).get('exports', {})
    if tested_names is None or not names:
        metadata = metadata_names(directory, names)
    elif tested_names['status'] == 'checked':
        present = set(tested_names['present'])
        metadata = {'status': 'checked', 'present': [name for name in names if name in present],
                    'missing': [name for name in names if name not in present]}
    else:
        metadata = tested_names
    return {'metadata': metadata,
            'exports': {name: observed.get(name) for name in exports},
            'base_rules': check.get('status')}


def build_evidence(fingerprint, check):
    comparisons = fingerprint.get('build_checks') or {}
    return {'reference_matches': [comparisons.get(name) for name in CORE_GAME_FILES],
            'metadata_header': fingerprint.get('metadata', {}).get('status'),
            'rule_status': check['status']}


def coverage_evidence(check):
    states = tuple(row.get('state') for row in check.get('entries', ()))
    return {'checked': len(states), 'same': states.count('same_address'), 'moved': states.count('moved_exact'),
            'ambiguous': states.count('ambiguous'), 'unconfirmed': len(states) - sum(
                states.count(state) for state in ('same_address', 'moved_exact', 'ambiguous'))}
