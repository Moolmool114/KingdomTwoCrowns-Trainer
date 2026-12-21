"""Compare a game build with shipped base layouts. The model can nominate a layout, never define one."""
from hashlib import file_digest, sha256
import json
from pathlib import Path
import struct
from time import monotonic
from urllib.request import build_opener

import pefile

from game_compatibility import CORE_GAME_FILES, binding_profile, bundled_binding_families, runtime_image_identity


# Metadata v39 header order, including empty sections. No file paths or contents go to the model.
SECTIONS = ('literals', 'literal_data', 'names', 'events', 'properties', 'methods', 'parameter_defaults',
            'field_defaults', 'default_data', 'marshalling', 'parameters', 'fields', 'generic_parameters',
            'generic_constraints', 'generic_containers', 'nested_types', 'interfaces', 'virtual_methods',
            'interface_offsets', 'types', 'images', 'assemblies', 'field_refs', 'assembly_refs', 'attributes',
            'attribute_ranges', 'indirect_types', 'indirect_ranges', 'windows_names', 'windows_strings',
            'exported_types')
PARTS = ('game_code', 'engine', 'metadata')
EQUIVALENT = ('same', 'equivalent')


def metadata_contract(path):
    """Compare every declared table, its length and count. Permit only zero alignment between tables."""
    with Path(path).open('rb') as stream:
        size = stream.seek(0, 2)
        if not 380 <= size <= 96 * 1024 * 1024:
            raise ValueError('metadata size')
        stream.seek(0)
        raw = stream.read(size + 1)
    if len(raw) != size or struct.unpack_from('<II', raw) != (0xFAB11BAF, 39):
        raise ValueError('metadata format')
    view = memoryview(raw)
    end = 8 + 12 * len(SECTIONS)
    result = []
    for offset, length, count in struct.iter_unpack('<III', view[8:end]):
        if not length:
            if count or offset > size:
                raise ValueError('empty metadata section')
        elif (offset % 4 or not end <= offset <= min(end + 4096, size - length)
              or any(view[end:offset])):
            raise ValueError('metadata section bounds')
        else:
            end = offset + length
        digest = sha256(struct.pack('<II', length, count))
        digest.update(view[offset:offset + length])
        result.append(digest.hexdigest())
    if size - end > 4096 or any(view[end:]):
        raise ValueError('metadata trailer')
    return result


def engine_contract(path):
    """Hash all engine bytes except the optional PE checksum, including resources and signature."""
    with pefile.PE(str(path), fast_load=True) as pe:
        if pe.FILE_HEADER.Machine != 0x8664 or pe.OPTIONAL_HEADER.Magic != 0x20B:
            raise ValueError('engine format')
        checksum = pe.OPTIONAL_HEADER.get_field_absolute_offset('CheckSum')
    with Path(path).open('rb') as stream:
        if not 0 < checksum <= 65536:
            raise ValueError('engine header')
        digest = sha256(stream.read(checksum))
        if len(stream.read(4)) != 4:
            raise ValueError('engine checksum')
        digest.update(bytes(4))
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
        return digest.hexdigest()


def compare_base(root, files):
    root = Path(root)
    computed = {}
    rows = {}
    for family in bundled_binding_families():
        ref = binding_profile(family)
        sections = ref.get('metadata_tables_v39', ())
        if len(sections) != len(SECTIONS) or not ref.get('engine_contract'):
            continue
        states = {}
        changed = []
        for part, name, normalizer, expected in zip(PARTS, CORE_GAME_FILES,
                (runtime_image_identity, engine_contract, metadata_contract),
                (ref['runtime_image'], ref['engine_contract'], sections)):
            if files.get(name) == ref['sha256'][name]:
                states[part] = 'same'
                continue
            if part not in computed:
                try:
                    computed[part] = normalizer(root / name)
                except (ValueError, OSError, pefile.PEFormatError, struct.error):
                    computed[part] = None
            current = computed[part]
            states[part] = 'unreadable' if current is None else 'equivalent' if current == expected else 'changed'
            if part == 'metadata' and current is not None:
                changed = [key for key, a, b in zip(SECTIONS, current, sections) if a != b]
        rows[family] = {'components': states, 'changed_tables': changed}
    return rows


def eligible(rows):
    return [key for key, row in rows.items() if all(row['components'].get(part) in EQUIVALENT for part in PARTS)]


def confirm_base(root, report, family):
    """Fresh reads at approval/reconnection. Never accept evidence or offsets from a history file."""
    files = {name: (report.get('files', {}).get(name) or {}).get('sha256') for name in CORE_GAME_FILES}
    if (not all(files.values()) or report.get('metadata', {}).get('status') != 'valid_header'
            or report['files'][CORE_GAME_FILES[0]].get('architecture') != 'x64'):
        return None
    paths = [Path(root) / name for name in files]
    def stamps():
        return [(s.st_size, s.st_mtime_ns) for s in (p.stat() for p in paths)]
    before = stamps()
    if eligible(compare_base(root, files)) != [family]:
        return None
    for name, digest in files.items():
        with (Path(root) / name).open('rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != digest:
                return None
    if before != stamps():
        return None
    ref = binding_profile(family)
    return {**report, 'compatibility': {**report['compatibility'], 'verified': True, 'recognized': True,
            'profile': family, 'binding_family': family, 'rule_set': ref['rule_set'], 'automatic': True,
            'base_recovery': True, 'verification_scope': ref['verification_scope'],
            'message': '基础连接已重新校验，下次连接可使用这套规则。'}}


def propose_base(rows, api, opener=None, deadline=None):
    from game_adaptation_chat import chat_key, request_message
    from game_update_check import _NoRedirect, api_endpoint, api_model

    payload = {'model': api_model(api['model']), 'max_tokens': 1600, 'messages': [
        {'role': 'system', 'content': 'Compare the supplied Crownwatch compatibility reports. '
         'Nominate a family only if exactly one has same or equivalent in every component. '
         'Return JSON {"family": "family id"} or {"family": null} if anything required differs. '
         'Only use the supplied identifiers.'},
        {'role': 'user', 'content': json.dumps(rows)}]}
    message = request_message(opener or build_opener(_NoRedirect()), min(deadline or float('inf'), monotonic() + 45),
                              api_endpoint(api['endpoint']), chat_key(api['key']), payload)
    content = message.get('content')
    if not isinstance(content, str):
        raise ValueError('missing family decision')
    content = content.strip()
    if content.startswith('```json') and content.endswith('```'):
        content = content[7:-3]
    answer = json.loads(content)
    if not isinstance(answer, dict) or set(answer) != {'family'} or (
            answer['family'] is not None and not isinstance(answer['family'], str)):
        raise ValueError('invalid base nomination')
    return answer['family']
