"""Portable feature profiles; no saves, device IDs, paths or immediate writes to game."""
from copy import deepcopy
import json
import os
from pathlib import Path
from feature_memory import FeatureMemory, clean_snapshot

FORMAT = 'Crownwatch.FeatureMemory'
MAX_BYTES = 2 * 1024 * 1024


def legacy_path(memory):
    base = Path(os.environ.get('LOCALAPPDATA') or (Path.home() / 'AppData' / 'Local'))
    path = base / 'KingdomTrainer' / 'feature_memory.json'
    return path if path.resolve() != memory.path.resolve() and path.is_file() else None


def normalise(raw):
    if not isinstance(raw, dict):raise ValueError('记忆文件格式不正确')
    if raw.get('format') == FORMAT:raw = raw.get('data')
    if not isinstance(raw, dict) or raw.get('schema') != 1:
        raise ValueError('记忆文件版本暂不支持')
    profiles, global_ = raw.get('profiles', {}), raw.get('global', {})
    if not isinstance(profiles, dict) or not isinstance(global_, dict):raise ValueError('记忆记录不正确')
    data = dict(schema=1, guard=raw.get('guard', True) is True,
                enabled=raw.get('enabled', False) is True,
                mode='global' if raw.get('mode') == 'global' else 'save', profiles={})
    data['global'] = {}
    for key, row in list(profiles.items())[-128:]:
        if not isinstance(key, str) or not 1 <= len(key) <= 240 or not isinstance(row, dict):continue
        if not key.startswith(('external:', 'plugin:')):continue
        snapshot = row.get('snapshot')
        data['profiles'][key] = dict(label=str(row.get('label', '存档'))[:160],
            enabled=row.get('enabled', True) is True,
            engine='plugin' if key.startswith('plugin:') else 'external',
            updated=FeatureMemory._timestamp(row.get('updated', 0)),
            snapshot=clean_snapshot(snapshot) if isinstance(snapshot, dict) and snapshot else None)
    for key in ('external', 'plugin'):
        if isinstance(global_.get(key), dict):data['global'][key] = clean_snapshot(global_[key])
    return data


def export_file(memory, path):
    # Keep schema-1 fields at the root so older versions can read the same file.
    payload = normalise(memory.data)
    payload['_exchange'] = dict(format=FORMAT, version=1)
    destination = Path(path)
    raw = json.dumps(payload, ensure_ascii=False, indent=2)
    if len(raw.encode('utf-8')) > MAX_BYTES:raise ValueError('记忆记录过大')
    destination.write_text(raw, encoding='utf-8')
    return len(payload['profiles'])


def import_file(memory, path):
    source = Path(path)
    if source.stat().st_size > MAX_BYTES:raise ValueError('记忆文件超过2MB')
    incoming = normalise(json.loads(source.read_text(encoding='utf-8-sig')))
    before = deepcopy(memory.data)
    merged = normalise(before)
    merged.update({key:incoming[key] for key in ('guard', 'enabled', 'mode')})
    for key, row in incoming['profiles'].items():
        old = merged['profiles'].get(key)
        if old is None:
            merged['profiles'][key] = row
            continue
        latest, other = (row, old) if row['updated'] >= old['updated'] else (old, row)
        if latest['snapshot'] is None and other['snapshot'] is not None:
            latest = dict(latest, snapshot=other['snapshot'], enabled=latest['enabled'] and other['enabled'])
        merged['profiles'][key] = latest
    merged['profiles'] = dict(sorted(merged['profiles'].items(), key=lambda item:item[1]['updated'])[-128:])
    merged['global'].update(incoming['global'])
    # Keep a local, portable undo copy before replacing the live memory file.
    if memory.path.exists():
        export_file(memory, memory.path.with_suffix('.before-import.json'))
    try:
        memory.data = merged
        memory.flush()
    except Exception:
        memory.data = before
        raise
    return len(incoming['profiles'])
