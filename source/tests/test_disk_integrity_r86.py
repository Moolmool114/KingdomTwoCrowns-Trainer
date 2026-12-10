import hashlib
import json
from pathlib import Path
import struct
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import disk_integrity as di


@pytest.fixture
def files(tmp_path):
    level = tmp_path / "level0"
    dll = tmp_path / "GameAssembly.dll"
    level.write_bytes(bytes(0x4C447))
    with dll.open("wb") as stream:
        stream.truncate(0x9DDAA5)
        for offset, original, replacement in di.DLL_PATCHES:
            stream.seek(offset)
            stream.write(original)
    return level, dll


def hashes(files):
    return tuple(di.hash_file(p) for p in files)


def test_apply_restore_exact_hash_including_original_zero(files):
    before = hashes(files)
    assert di.toggle_debug_files(*files)["enabled"]
    assert hashes(files) != before
    assert not di.toggle_debug_files(*files)["enabled"]
    assert hashes(files) == before
    assert files[0].read_bytes()[0x4C446] == 0


@pytest.mark.parametrize("kind", ["short", "unknown"])
def test_preflight_refuses_without_modification(files, kind):
    if kind == "short":
        files[1].write_bytes(b"short")
    else:
        with files[1].open("r+b") as stream:
            stream.seek(di.DLL_PATCHES[0][0])
            stream.write(b"xx")
    before = hashes(files)
    with pytest.raises(ValueError):
        di.toggle_debug_files(*files)
    assert hashes(files) == before
    assert not list(files[0].parent.glob("*.bak"))


def test_corrupted_backup_refuses_restore(files):
    di.toggle_debug_files(*files)
    manifest = files[0].with_name("level0.crownwatch-debug.json")
    metadata = json.loads(manifest.read_text())
    backup = files[0].with_name(metadata["files"]["level0"]["backup"])
    backup.write_bytes(b"corrupt")
    before = hashes(files)
    with pytest.raises(ValueError):
        di.toggle_debug_files(*files)
    assert hashes(files) == before


def test_second_commit_failure_rolls_back(files, monkeypatch):
    before = hashes(files)
    replace = di.os.replace
    def fail_second(source, destination):
        if Path(destination) == files[1]:
            raise OSError("injected second commit failure")
        return replace(source, destination)
    monkeypatch.setattr(di.os, "replace", fail_second)
    with pytest.raises(OSError, match="manifest retained"):
        di.toggle_debug_files(*files)
    assert hashes(files) == before
    assert files[0].with_name("level0.crownwatch-debug.json").exists()


def test_external_changes_refuse_overwrite(files):
    di.toggle_debug_files(*files)
    with files[0].open("r+b") as stream:
        stream.write(b"externally modified")
    before = hashes(files)
    with pytest.raises(ValueError, match="externally"):
        di.toggle_debug_files(*files)
    assert hashes(files) == before


@pytest.mark.parametrize("when", [1, 2, 3])
def test_running_game_refuses(files, when):
    before = hashes(files)
    calls = 0
    def running():
        nonlocal calls
        calls += 1
        return calls >= when
    with pytest.raises(ValueError, match="Close the game"):
        di.toggle_debug_files(*files, game_running=running)
    assert hashes(files) == before


@pytest.mark.parametrize("value", ["../victim", "C:\\victim", "/tmp/victim", "other.bak"])
def test_manifest_path_traversal_refused(files, value):
    di.toggle_debug_files(*files)
    manifest = files[0].with_name("level0.crownwatch-debug.json")
    metadata = json.loads(manifest.read_text())
    metadata["files"]["level0"]["backup"] = value
    manifest.write_text(json.dumps(metadata))
    before = hashes(files)
    with pytest.raises(ValueError, match="path"):
        di.toggle_debug_files(*files)
    assert hashes(files) == before


def unity(text):
    return struct.pack("<I", len(text)) + text + b"\0" * (-len(text) % 4)


def test_localization_restores_only_owned_serialized_utf8(tmp_path):
    path = tmp_path / "level0"
    english = b"Settings and options"
    chinese = "设置".encode()
    ordinary = unity(chinese)
    original = unity(english) + ordinary + b"TAIL"
    path.write_bytes(original)
    assert di.localize_level0(path, True, [(english, chinese)]) == 1
    changed = bytearray(path.read_bytes())
    changed[-4:] = b"EDIT"
    path.write_bytes(changed)
    assert di.localize_level0(path, False, []) == 1
    assert path.read_bytes() == original[:-4] + b"EDIT"
    assert ordinary in path.read_bytes()


def test_localization_conflict_and_metadata_bounds(tmp_path):
    path = tmp_path / "level0"
    path.write_bytes(unity(b"English phrase"))
    di.localize_level0(path, True, [(b"English phrase", "中文".encode())])
    journal = path.with_name("level0.crownwatch-localization.json")
    metadata = json.loads(journal.read_text())
    metadata["records"][0]["offset"] = -1
    journal.write_text(json.dumps(metadata))
    before = path.read_bytes()
    with pytest.raises(ValueError):
        di.localize_level0(path, False, [])
    assert path.read_bytes() == before


def test_atomic_copy_failure_preserves_destination(tmp_path, monkeypatch):
    source, destination = tmp_path / "source", tmp_path / "target"
    source.write_bytes(b"new contents")
    destination.write_bytes(b"old contents")
    monkeypatch.setattr(di.os, "replace", lambda *args: (_ for _ in ()).throw(OSError("failure")))
    with pytest.raises(OSError):
        di.atomic_verified_copy(source, destination)
    assert destination.read_bytes() == b"old contents"
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_copy_source_change_rejected(tmp_path, monkeypatch):
    source, destination = tmp_path / "source", tmp_path / "target"
    source.write_bytes(b"before")
    destination.write_bytes(b"destination")
    real_hash = di.hash_file
    calls = 0
    def changing_hash(path):
        nonlocal calls
        digest = real_hash(path)
        if Path(path) == source:
            calls += 1
            if calls == 1:
                source.write_bytes(b"modified")
        return digest
    monkeypatch.setattr(di, "hash_file", changing_hash)
    with pytest.raises(ValueError):
        di.atomic_verified_copy(source, destination)
    assert destination.read_bytes() == b"destination"


def test_hash_uses_sha256_and_chunks(tmp_path):
    path = tmp_path / "large"
    content = b"x" * (di.CHUNK_SIZE + 7)
    path.write_bytes(content)
    assert di.hash_file(path) == hashlib.sha256(content).hexdigest()


def test_unknown_patched_file_without_manifest_rejected(files):
    before = hashes(files)
    di.toggle_debug_files(*files)
    files[0].with_name("level0.crownwatch-debug.json").unlink()
    patched = hashes(files)
    with pytest.raises(ValueError):
        di.toggle_debug_files(*files)
    assert hashes(files) == patched
    assert patched != before


def test_revert_second_commit_failure_restores_preoperation_state(files, monkeypatch):
    di.toggle_debug_files(*files)
    before = hashes(files)
    replace = di.os.replace
    def fail_second(source, destination):
        if Path(destination) == files[1]:
            raise OSError("injected revert failure")
        return replace(source, destination)
    monkeypatch.setattr(di.os, "replace", fail_second)
    with pytest.raises(OSError):
        di.toggle_debug_files(*files)
    assert hashes(files) == before


def test_forged_patched_hash_does_not_allow_external_overwrite(files):
    di.toggle_debug_files(*files)
    with files[0].open("r+b") as stream:
        stream.write(b"external")
    manifest = files[0].with_name("level0.crownwatch-debug.json")
    metadata = json.loads(manifest.read_text())
    metadata["files"]["level0"]["patched"] = di.hash_file(files[0])
    manifest.write_text(json.dumps(metadata))
    before = hashes(files)
    with pytest.raises(ValueError, match="derived"):
        di.toggle_debug_files(*files)
    assert hashes(files) == before


def test_localization_conflicting_owned_bytes_refused(tmp_path):
    path = tmp_path / "level0"
    path.write_bytes(unity(b"English phrase"))
    di.localize_level0(path, True, [(b"English phrase", "中文".encode())])
    data = bytearray(path.read_bytes())
    data[4] = ord("X")
    path.write_bytes(data)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="modified externally"):
        di.localize_level0(path, False, [])
    assert path.read_bytes() == before


def test_integrated_localization_and_exact_restore(files):
    english = b"Settings and options"
    with files[0].open("r+b") as stream:
        stream.seek(0x100)
        stream.write(unity(english))
    before = hashes(files)
    result = di.toggle_debug_files(*files, localize=True, terms=[(english, "设置".encode())])
    assert result["localizations"] == 1
    di.toggle_debug_files(*files)
    assert hashes(files) == before


def test_backup_names_never_overwrite_existing_data(files):
    original = di.hash_file(files[0])
    backup = files[0].with_name(files[0].name + ".crownwatch-" + original + ".bak")
    backup.write_bytes(b"existing invalid backup")
    before = hashes(files)
    with pytest.raises(ValueError, match="backup"):
        di.toggle_debug_files(*files)
    assert backup.read_bytes() == b"existing invalid backup"
    assert hashes(files) == before
