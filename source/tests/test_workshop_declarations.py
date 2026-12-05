from hashlib import sha256
import struct
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from game_adaptation_metadata import metadata_names, workshop_declarations
from game_compatibility import CORE_GAME_FILES, binding_profile
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable


def write_metadata(game, version, *, wrong_owner=False):
    """Two types have the same method name, but only DebugTools has a one-argument overload."""
    names = b'\0Assembly-CSharp.dll\0DebugTools\0Other\0OnButtonSkipDay\0'
    strings = lambda s: names.index(s.encode() + b'\0')
    images = struct.pack('<IIBIBIIIII', strings('Assembly-CSharp.dll'), 0, 0, 2, 0, 0, 0, 0, 0, 0)
    types = bytearray()
    for owner, first, count in [('DebugTools', 0, 2), ('Other', 2, 1)]:
        types.extend(struct.pack('<II3iBI8I8HII', strings(owner), 0, 0, 0, 0, 0, 0, 0, first,
                                 0, 0, 0, 0, 0, 0, count, 0, 0, 0, 0, 0, 0, 0, 0, 0))
    rows = bytearray()
    for owner, arity in [(int(wrong_owner), 1), (0, 1), (1, 0)]:
        parameter_format = 'I' if version == 38 else 'B'
        rows.extend(struct.pack('<IBII' + parameter_format + 'BI4H', strings('OnButtonSkipDay'),
                                owner, 0, 0, 0, 0, 0, 0, 0, 0, arity))
    header = bytearray(struct.pack('<II', 0xFAB11BAF, version) + bytes(21 * 12))
    data = bytearray()
    for section, contents, count in [(2, names, len(names)), (5, rows, 3), (19, types, 2), (20, images, 1)]:
        struct.pack_into('<III', header, 8 + 12 * section, len(header) + len(data), len(contents), count)
        data.extend(contents)
    path = game / CORE_GAME_FILES[-1]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + data)
    return path


@pytest.mark.parametrize('version', [38, 39])
def test_declaring_type_and_arity_are_required(tmp_path, version):
    path = write_metadata(tmp_path, version)
    zero = 'DebugTools.OnButtonSkipDay/0'
    one = 'DebugTools.OnButtonSkipDay/1'
    assert metadata_names(tmp_path, ('OnButtonSkipDay',))['present'] == ['OnButtonSkipDay']
    assert workshop_declarations(tmp_path, (zero, one)) == {zero: 'missing', one: 'ambiguous'}
    raw = bytearray(path.read_bytes())
    # Remove the duplicate declaration from the owner's range.
    types_offset = struct.unpack_from('<I', raw, 8 + 12 * 19)[0]
    struct.pack_into('<H', raw, types_offset + 57, 1)
    path.write_bytes(raw)
    assert workshop_declarations(tmp_path, (zero, one)) == {zero: 'missing', one: 'found'}
    path.write_bytes(raw[:52])
    assert workshop_declarations(tmp_path, (one,)) == {}
    write_metadata(tmp_path, version, wrong_owner=True)
    assert workshop_declarations(tmp_path, (one,)) == {}


def test_workshop_resolves_reordered_type_only_in_verified_build(tmp_path, monkeypatch):
    path = write_metadata(tmp_path, 39)
    raw = bytearray(path.read_bytes())
    types_offset = struct.unpack_from('<I', raw, 8 + 12 * 19)[0]
    stride = 81
    first, second = raw[types_offset:types_offset+stride], raw[types_offset+stride:types_offset+2*stride]
    raw[types_offset:types_offset+2*stride] = second + first
    path.write_bytes(raw)
    digest = sha256(raw).hexdigest()
    file_row = {'sha256': digest}
    report = {'compatibility': {'verified': True, 'binding_family': 'ktc-game247-original'},
              'files': {CORE_GAME_FILES[-1]: file_row}}
    runtime = SimpleNamespace(game=SimpleNamespace(fingerprint_report=report), pid=123, _debug_type_index=None,
                              api=Mock(return_value=1000), text=Mock(return_value='DebugTools'),
                              ptr=Mock(return_value=1234), check_scene=Mock())
    directory = Mock(return_value=tmp_path)
    monkeypatch.setattr('game_fingerprint.process_directory', directory)
    for _ in range(2):
        assert WorkshopRuntime._workshop_type(runtime, 77) == 1000
        runtime.api.assert_called_with('il2cpp_image_get_class', 77, 1)
    directory.assert_called_once_with(123)
    runtime.text.return_value = 'Other'
    with pytest.raises(WorkshopUnavailable):
        WorkshopRuntime._workshop_type(runtime, 77)
    runtime.api.reset_mock()
    file_row['sha256'] = '0' * 64
    with pytest.raises(WorkshopUnavailable):
        WorkshopRuntime._workshop_type(runtime, 77)
    runtime.api.assert_not_called()
    report['compatibility']['verified'] = False
    with pytest.raises(WorkshopUnavailable):
        WorkshopRuntime._workshop_type(runtime, 77)
    runtime.api.assert_not_called()
    report['compatibility']['verified'] = True
    file_row['sha256'] = binding_profile('ktc-game247-original')['metadata_sha256']
    runtime.text.return_value = 'DebugTools'
    assert WorkshopRuntime._workshop_type(runtime, 77) == 1000
    runtime.api.assert_called_once_with('il2cpp_image_get_class', 77, 607)
    assert directory.call_count == 2
