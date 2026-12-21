"""Verified local disk modifications. Backups prove local provenance, not vendor authenticity.

Each replacement is atomic for one file. The debug transaction spans two files and
keeps a recovery manifest; it deliberately makes no cross-file atomicity promise.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile

CHUNK_SIZE = 1024 * 1024
LEVEL_LIMIT = 64 * CHUNK_SIZE
DLL_LIMIT = 512 * CHUNK_SIZE
DLL_PATCHES = ((0x9CE6A6, b"\x33\xd2", b"\xb2\x01"),
               (0x9DDAA0, bytes.fromhex("bb07000000"), bytes.fromhex("bb01000000")),
               (0x53DD40, bytes.fromhex("40534883ec20"), bytes.fromhex("b802000000c3")))
_HASH = re.compile(r"[0-9a-f]{64}\Z")


def _signature(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def hash_file(path):
    """SHA-256 with bounded reads and detection of changes during hashing."""
    path = Path(path)
    before = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        if _signature(os.fstat(stream.fileno())) != _signature(before):
            raise ValueError("File changed before hashing")
        while True:
            block = stream.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
        after_fd = os.fstat(stream.fileno())
    if _signature(before) != _signature(after_fd) or _signature(before) != _signature(path.stat()):
        raise ValueError("File changed while hashing")
    return digest.hexdigest()


def _temp(destination):
    fd, name = tempfile.mkstemp(prefix="." + destination.name + ".", suffix=".tmp", dir=destination.parent)
    return fd, Path(name)


def atomic_verified_copy(source, destination):
    """Copy to a same-directory temporary file, verify, then replace destination."""
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Source and destination must differ")
    before = source.stat()
    expected = hash_file(source)
    fd, temporary = _temp(destination)
    try:
        with os.fdopen(fd, "wb") as output, source.open("rb") as incoming:
            if _signature(before) != _signature(os.fstat(incoming.fileno())):
                raise ValueError("Copy source changed")
            while True:
                block = incoming.read(CHUNK_SIZE)
                if not block:
                    break
                output.write(block)
            output.flush()
            os.fsync(output.fileno())
        if (_signature(before) != _signature(source.stat()) or hash_file(source) != expected
                or temporary.stat().st_size != before.st_size or hash_file(temporary) != expected):
            raise ValueError("Copy verification failed or source changed")
        os.replace(temporary, destination)
        return {"size": before.st_size, "sha256": expected}
    finally:
        temporary.unlink(missing_ok=True)


def _write_bytes(path, data, *, expected=None):
    fd, temporary = _temp(path)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if hash_file(temporary) != hashlib.sha256(data).hexdigest():
            raise ValueError("Temporary file verification failed")
        if expected is not None and hash_file(path) != expected:
            raise ValueError("Target changed before replacement")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_json(path, value):
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True).encode("utf-8")
    if len(encoded) > 8 * CHUNK_SIZE:
        raise ValueError("Recovery metadata exceeds the size budget")
    _write_bytes(path, encoded)


def _read_json(path):
    if path.is_symlink() or path.stat().st_size > 8 * CHUNK_SIZE:
        raise ValueError("Unsafe or oversized recovery metadata")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid recovery metadata") from exc
    if not isinstance(value, dict) or value.get("version") != 1:
        raise ValueError("Unsupported recovery metadata")
    return value


def _target(path, name, limit):
    path = Path(path).absolute()
    if path.name.lower() != name.lower() or path.is_symlink() or not path.is_file():
        raise ValueError("Unexpected target file")
    if path.stat().st_size > limit or path.stat().st_nlink != 1:
        raise ValueError("Target is oversized or has multiple hard links")
    return path


def _backup(path, sha):
    backup = path.with_name(path.name + ".crownwatch-" + sha + ".bak")
    if backup.exists():
        if backup.is_symlink() or hash_file(backup) != sha:
            raise ValueError("Existing backup failed verification")
    else:
        fd, staged = _temp(backup)
        os.close(fd)
        try:
            atomic_verified_copy(path, staged)
            if hash_file(staged) != sha:
                raise ValueError("Backup source changed")
            try:
                # A hard-link install fails if another writer created this name;
                # unlike replace(), it can never overwrite an older backup.
                os.link(staged, backup)
            except FileExistsError:
                if backup.is_symlink() or hash_file(backup) != sha:
                    raise ValueError("Existing backup failed verification")
        finally:
            staged.unlink(missing_ok=True)
    if hash_file(backup) != sha:
        raise ValueError("Backup hash mismatch")
    return backup


def _entry_backup(path, entry, limit):
    if not isinstance(entry, dict):
        raise ValueError("Invalid backup entry")
    original, patched = entry.get("original"), entry.get("patched")
    size = entry.get("size")
    if (not isinstance(original, str) or not _HASH.fullmatch(original)
            or not isinstance(patched, str) or not _HASH.fullmatch(patched)
            or type(size) is not int or not 0 <= size <= limit):
        raise ValueError("Invalid backup hash or size")
    expected_name = path.name + ".crownwatch-" + original + ".bak"
    if entry.get("name") != path.name or entry.get("backup") != expected_name:
        raise ValueError("Recovery path does not match the target")
    backup = path.with_name(expected_name)
    if backup.is_symlink() or backup.stat().st_size != size or hash_file(backup) != original:
        raise ValueError("Backup failed SHA-256 verification")
    return backup


def _records(records, size, backup):
    if not isinstance(records, list) or len(records) > 100000 or any(not isinstance(r, dict) for r in records):
        raise ValueError("Invalid localization journal")
    parsed = []
    for record in records:
        try:
            offset = record["offset"]
            original = bytes.fromhex(record["original"])
            replacement = bytes.fromhex(record["replacement"])
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError("Invalid localization range") from exc
        if (type(offset) is not int or offset < 0 or offset % 4 or len(original) < 8
                or len(original) != len(replacement) or offset + len(original) > size):
            raise ValueError("Invalid localization range")
        length = struct.unpack("<I", original[:4])[0]
        new_length = struct.unpack("<I", replacement[:4])[0]
        if (not length or 4 + (length + 3) // 4 * 4 != len(original)
                or not new_length or 4 + (new_length + 3) // 4 * 4 != len(replacement)
                or original[4 + length:] != bytes(-length % 4)
                or replacement[4 + new_length:] != bytes(-new_length % 4)):
            raise ValueError("Invalid serialized localization field")
        original[4:4 + length].decode("utf-8")
        replacement[4:4 + new_length].decode("utf-8")
        parsed.append((offset, original, replacement))
    parsed.sort()
    end = 0
    with backup.open("rb") as stream:
        for offset, original, replacement in parsed:
            if offset < end:
                raise ValueError("Overlapping localization ranges")
            end = offset + len(original)
            stream.seek(offset)
            if stream.read(len(original)) != original:
                raise ValueError("Localization original bytes do not match backup")
    return parsed


def _localized(data, terms):
    result = bytearray(data)
    records = []
    occupied = set()
    for english, chinese in terms:
        if not isinstance(english, bytes) or not isinstance(chinese, bytes) or not english:
            raise ValueError("Localization terms must be nonempty UTF-8 byte pairs")
        english.decode("utf-8")
        chinese.decode("utf-8")
        allocation=(len(english)+3)//4*4
        if len(chinese) > allocation:
            continue
        # Preserve the aligned allocation. A changed length may use the original
        # padding, but must leave the following serialized field at the same byte.
        new_length=max(len(chinese),allocation-3)
        payload = chinese + b" " * (new_length - len(chinese))
        padding = b"\0" * (-len(english) % 4)
        old = struct.pack("<I", len(english)) + english + padding
        new = struct.pack("<I", new_length) + payload + b"\0" * (allocation-new_length)
        start = 0
        while True:
            offset = data.find(old, start)
            if offset < 0:
                break
            start = offset + len(old)
            if offset % 4 or any(i in occupied for i in range(offset, start)) or old == new:
                continue
            occupied.update(range(offset, start))
            result[offset:start] = new
            records.append({"offset": offset, "original": old.hex(), "replacement": new.hex()})
    return bytes(result), records


def _read_level(path):
    with path.open("rb") as stream:
        data = stream.read(LEVEL_LIMIT + 1)
    if len(data) > LEVEL_LIMIT:
        raise ValueError("level0 exceeds the size budget")
    return data


def localize_level0(path, enable, terms):
    path = _target(path, "level0", LEVEL_LIMIT)
    sidecar = path.with_name(path.name + ".crownwatch-localization.json")
    if enable and sidecar.exists():
        raise ValueError("Localization journal already exists; restore it first")
    if not enable:
        if not sidecar.exists():
            return 0
        metadata = _read_json(sidecar)
        if metadata.get("kind") != "localization":
            raise ValueError("Wrong recovery metadata kind")
        backup = _entry_backup(path, metadata, LEVEL_LIMIT)
        current = hash_file(path)
        data = bytearray(_read_level(path))
        records = _records(metadata.get("records"), len(data), backup)
        for offset, original, replacement in records:
            end = offset + len(original)
            if data[offset:end] not in (original, replacement):
                raise ValueError("Localization range was modified externally")
            data[offset:end] = original
        if hash_file(path) != current:
            raise ValueError("Target changed during restoration")
        _write_bytes(path, data, expected=current)
        sidecar.unlink()
        return len(records)
    original = hash_file(path)
    source_data = _read_level(path)
    if hashlib.sha256(source_data).hexdigest() != original:
        raise ValueError("Target changed while reading localization")
    data, records = _localized(source_data, terms)
    if not records:
        return 0
    backup = _backup(path, original)
    metadata = {"version": 1, "kind": "localization", "name": path.name,
                "backup": backup.name, "original": original,
                "patched": hashlib.sha256(data).hexdigest(), "size": len(data), "records": records}
    _write_json(sidecar, metadata)
    if hash_file(path) != original:
        raise ValueError("Target changed before localization")
    _write_bytes(path, data, expected=original)
    return len(records)


def _running(check):
    if check():
        raise ValueError("Close the game before changing game files")


def _check_bytes(path, patches):
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        for offset, original, replacement in patches:
            if offset < 0 or offset + len(original) > size or len(original) != len(replacement):
                raise ValueError("Unsupported file size or patch range")
            stream.seek(offset)
            if stream.read(len(original)) != original:
                raise ValueError("Unsupported game bytes; verified recovery metadata is required")


def _stage(path, patches=(), terms=()):
    fd, staged = _temp(path)
    os.close(fd)
    try:
        atomic_verified_copy(path, staged)
        records = []
        if terms:
            data, records = _localized(_read_level(staged), terms)
            _write_bytes(staged, data)
        with staged.open("r+b") as stream:
            for offset, original, replacement in patches:
                stream.seek(offset)
                if stream.read(len(original)) != original:
                    raise ValueError("Staged bytes changed")
                stream.seek(offset)
                stream.write(replacement)
            stream.flush()
            os.fsync(stream.fileno())
        return staged, records
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def _level_patches(path):
    with path.open("rb") as stream:
        stream.seek(0x4C446)
        old = stream.read(1)
    if old not in (b"\0", b"\1"):
        raise ValueError("Unsupported level0 bytes")
    return [(0x40676, b"\0", b"\1"), (0x4C446, old, b"\0")]


def _validate_derivation(backup, key, entry, records):
    patches = _level_patches(backup) if key == "level0" else DLL_PATCHES
    _check_bytes(backup, patches)
    parsed = _records(records, entry["size"], backup) if key == "level0" else []
    for offset, original, replacement in parsed:
        if any(offset < p + len(old) and offset + len(original) > p for p, old, new in patches):
            raise ValueError("Localization overlaps a debug patch")
    staged, _ = _stage(backup, patches)
    try:
        with staged.open("r+b") as stream:
            for offset, original, replacement in parsed:
                stream.seek(offset)
                stream.write(replacement)
            stream.flush()
            os.fsync(stream.fileno())
        if hash_file(staged) != entry["patched"]:
            raise ValueError("Patched hash cannot be derived from the verified backup")
    finally:
        staged.unlink(missing_ok=True)


def toggle_debug_files(level0, dll, *, terms=(), localize=False,
                       game_running=lambda: False, logger=None):
    """Toggle only fully verified supported bytes or a recorded local transaction."""
    _running(game_running)
    level0 = _target(level0, "level0", LEVEL_LIMIT)
    dll = _target(dll, "GameAssembly.dll", DLL_LIMIT)
    manifest = level0.with_name(level0.name + ".crownwatch-debug.json")
    paths = {"level0": level0, "dll": dll}
    limits = {"level0": LEVEL_LIMIT, "dll": DLL_LIMIT}
    stages, backups, current, entries, rollback = {}, {}, {}, {}, {}
    reverting = manifest.exists()
    count = 0
    try:
        if reverting:
            metadata = _read_json(manifest)
            if metadata.get("kind") != "debug" or set(metadata.get("files", {})) != set(paths):
                raise ValueError("Invalid debug recovery manifest")
            entries = metadata["files"]
            count = metadata.get("localizations", 0)
            if type(count) is not int or not 0 <= count <= 100000:
                raise ValueError("Invalid localization count")
            if not isinstance(metadata.get("records"), list) or len(metadata["records"]) != count:
                raise ValueError("Localization count does not match the journal")
            for key, path in paths.items():
                backups[key] = _entry_backup(path, entries[key], limits[key])
                _validate_derivation(backups[key], key, entries[key], metadata.get("records"))
                current[key] = hash_file(path)
                if current[key] not in (entries[key]["original"], entries[key]["patched"]):
                    raise ValueError("Game file changed externally; refusing to overwrite it")
                fd, stages[key] = _temp(path)
                os.close(fd)
                atomic_verified_copy(backups[key], stages[key])
                fd, rollback[key] = _temp(path)
                os.close(fd)
                atomic_verified_copy(path, rollback[key])
        else:
            level_patches = _level_patches(level0)
            _check_bytes(level0, level_patches)
            _check_bytes(dll, DLL_PATCHES)
            for key, path in paths.items():
                current[key] = hash_file(path)
            stages["level0"], records = _stage(level0, level_patches, terms if localize else ())
            count = len(records)
            for record in records:
                offset, length = record["offset"], len(bytes.fromhex(record["original"]))
                if any(offset < p + len(old) and offset + length > p for p, old, new in level_patches):
                    raise ValueError("Localization overlaps a debug patch")
            stages["dll"], _ = _stage(dll, DLL_PATCHES)
            for key, path in paths.items():
                backups[key] = _backup(path, current[key])
                rollback[key] = backups[key]
                entries[key] = {"name": path.name, "backup": backups[key].name,
                                "size": path.stat().st_size, "original": current[key],
                                "patched": hash_file(stages[key])}
            metadata = {"version": 1, "kind": "debug", "files": entries,
                        "localizations": count, "records": records, "state": "prepared"}
            _write_json(manifest, metadata)
        _running(game_running)
        for key, path in paths.items():
            if hash_file(path) != current[key]:
                raise ValueError("Game file changed before commit")
        committed = []
        try:
            for key, path in paths.items():
                _running(game_running)
                if hash_file(path) != current[key]:
                    raise ValueError("Game file changed during commit")
                os.replace(stages[key], path)
                committed.append(key)
                expected = entries[key]["original" if reverting else "patched"]
                if hash_file(path) != expected:
                    raise ValueError("Committed file hash mismatch")
        except BaseException as exc:
            if not committed:
                raise
            failures = []
            for key in reversed(committed):
                try:
                    if hash_file(paths[key]) != entries[key]["original" if reverting else "patched"]:
                        failures.append(key)
                        continue
                    atomic_verified_copy(rollback[key], paths[key])
                except BaseException:
                    failures.append(key)
            metadata["state"] = "recovery_required" if failures else "rolled_back"
            try:
                _write_json(manifest, metadata)
            except OSError:
                pass
            raise OSError("Two-file commit failed; recovery manifest retained" +
                          ("; rollback incomplete: " + ", ".join(failures) if failures else "")) from exc
        if reverting:
            manifest.unlink()
        else:
            metadata["state"] = "applied"
            _write_json(manifest, metadata)
        result = {"enabled": not reverting, "restored": reverting,
                  "localizations": count, "manifest": str(manifest),
                  "verified_local_backup": True}
        if logger:
            try:
                logger("Verified local backups " + ("restored" if reverting else "created"))
            except Exception:
                pass  # Logging must not turn a successful disk commit into a failure.
        return result
    finally:
        for staged in stages.values():
            staged.unlink(missing_ok=True)
        if reverting:
            for staged in rollback.values():
                staged.unlink(missing_ok=True)
