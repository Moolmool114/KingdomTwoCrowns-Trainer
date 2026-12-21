"""Whole-file save snapshots. No decryption, memory writes or save editing.

Only this module's own validated entries may be pruned. Recovery always creates
a pinned recovery point first, and refuses a running game or a changing file.
All calls belong on the application's existing background executor.
"""
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import uuid

MAX_SAVE = 32 * 1024 * 1024
MAX_BYTES = 256 * 1024 * 1024
MAX_POINTS = 20
MAX_PINNED = 8
ID = re.compile(r'^[0-9a-f]{32}$')
BUILD_PART = re.compile(r'^[0-9A-Za-z.+_-]{1,64}$')
SHA256 = re.compile(r'^[0-9a-f]{64}$')


@dataclass(frozen=True)
class GameBuild:
    version: str = ''
    revision: str = ''
    hashes: tuple = ()

    @classmethod
    def from_record(cls, value):
        if not isinstance(value, dict):
            return cls()
        parts = [value.get(part) for part in ('version', 'revision')]
        hashes = value.get('hashes')
        if not (isinstance(hashes, (list, tuple)) and len(hashes) == 3 and
                all(isinstance(digest, str) and SHA256.fullmatch(digest) for digest in hashes)):
            hashes = ()
        return cls(*(part if isinstance(part, str) and BUILD_PART.fullmatch(part) else '' for part in parts),
                   hashes=tuple(hashes))

    def record(self):
        return dict(version=self.version, revision=self.revision, hashes=list(self.hashes))

    def compare(self, other):
        fields = ('version', 'revision', 'hashes')
        known = [(getattr(self, field), getattr(other, field)) for field in fields]
        if any(left and right and left != right for left, right in known):
            return 'different'
        return 'same' if all(left and right for left, right in known) else 'unknown'


@dataclass(frozen=True)
class RestoreCheck:
    key: str
    snapshot: GameBuild
    installed: GameBuild

    @property
    def status(self):
        return self.snapshot.compare(self.installed)


def default_save():
    return Path.home() / 'AppData/LocalLow/noio/KingdomTwoCrowns/Release/global-v35'


def game_running():
    import psutil
    try:
        for proc in psutil.process_iter(['name']):
            if (proc.info['name'] or '').lower() == 'kingdomtwocrowns.exe':
                return True
    except (psutil.Error, OSError):
        return True
    return False


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='cw-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def stamp(path):
    value = Path(path).stat()
    return value.st_mtime_ns, value.st_size, value.st_ino


def stable_bytes(path, allow_empty=False):
    before = stamp(path)
    if not (0 if allow_empty else 1) <= before[1] <= MAX_SAVE:
        raise ValueError('存档大小异常，未创建回档点')
    with Path(path).open('rb') as stream:
        data = stream.read(MAX_SAVE + 1)
    if len(data) != before[1] or stamp(path) != before:
        raise ValueError('游戏正在保存，请稍后重试')
    # Windows may defer mtime updates until the writer closes its handle.
    # Re-read through a bounded hash buffer; matching metadata alone is not
    # sufficient evidence of a coherent snapshot during a buffered write.
    check=hashlib.sha256();count=0
    with Path(path).open('rb') as stream:
        while True:
            block=stream.read(256*1024)
            if not block:break
            count+=len(block)
            if count>MAX_SAVE:raise ValueError('游戏正在保存，请稍后重试')
            check.update(block)
    if count!=len(data) or check.digest()!=hashlib.sha256(data).digest() or stamp(path)!=before:
        raise ValueError('游戏正在保存，请稍后重试')
    return data, before


class SaveVault:
    def __init__(self, directory, source=None, alive=game_running, *, build_provider=None):
        self.directory = Path(directory)
        self.source = Path(source) if source is not None else default_save()
        self.alive = alive
        self.build_provider = build_provider
        self.lock = threading.RLock()
        self.error = ''
        self.entries = []
        self._observed = None
        self._read_index()

    def _read_index(self):
        try:
            path = self.directory / 'index.json'
            if path.stat().st_size > 256 * 1024:
                raise ValueError('回档目录索引过大')
            raw = json.loads(path.read_text(encoding='utf-8'))
            if raw.get('schema') != 1:
                raise ValueError('回档目录版本未识别')
            for row in raw.get('entries', [])[:MAX_POINTS + MAX_PINNED + 4]:
                if (isinstance(row, dict) and ID.fullmatch(str(row.get('id', ''))) and
                    re.fullmatch('[0-9a-f]{64}', str(row.get('sha256', ''))) and
                    isinstance(row.get('size'), int) and 0 <= row['size'] <= MAX_SAVE and
                    isinstance(row.get('created'),(int,float)) and math.isfinite(row['created']) and
                    isinstance(row.get('reason'),str) and isinstance(row.get('label'),str)):
                    self.entries.append(dict(row, pinned=row.get('pinned') is True))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as error:
            self.error = str(error)

    def _file(self, entry):
        key = str(entry.get('id', ''))
        if not ID.fullmatch(key):
            raise ValueError('回档点编号无效')
        path = self.directory / (key + '.save')
        if path.is_symlink():
            raise ValueError('回档点不是本地普通文件')
        return path

    def _write_index(self):
        atomic_bytes(self.directory / 'index.json', json.dumps(
            dict(schema=1, entries=self.entries), ensure_ascii=False, indent=2).encode('utf-8'))

    def listing(self):
        with self.lock:
            return tuple(self._copy_row(row) for row in reversed(self.entries))

    @staticmethod
    def _copy_row(row):
        copy = dict(row)
        if 'game_build' in copy:
            copy['game_build'] = GameBuild.from_record(copy['game_build']).record()
        return copy

    def _installed_build(self):
        return GameBuild.from_record(self.build_provider()) if self.build_provider else GameBuild()

    def snapshot(self, reason='手动', context=None, pin=False, force=False, allow_empty=False, *, expected_stamp=None):
        with self.lock:
            if self.error:
                raise ValueError('回档索引读取失败，请先检查回档目录')
            data, observed = stable_bytes(self.source,allow_empty)
            if expected_stamp is not None and observed != expected_stamp:
                raise ValueError('游戏正在保存，请稍后重试')
            digest = hashlib.sha256(data).hexdigest()
            build = self._installed_build()
            if not force and self.entries and digest == self.entries[-1]['sha256']:
                previous = self.entries[-1]
                if not self.build_provider or build == GameBuild.from_record(previous.get('game_build')):
                    return self._copy_row(previous)
            if pin and sum(bool(r.get('pinned')) for r in self.entries) >= MAX_PINNED:
                raise ValueError('固定回档点已达8个，请先取消一个固定')
            if sum(r['size'] for r in self.entries if r.get('pinned')) + len(data) > MAX_BYTES:
                raise ValueError('固定回档点已占满保留空间，请先取消一个固定')
            # Never persist raw file paths, save content, account IDs or pointers.
            context = context if isinstance(context, dict) else {}
            row = dict(id=uuid.uuid4().hex, created=time.time(), size=len(data), sha256=digest,
                       reason=str(reason)[:40], pinned=bool(pin),
                       label=str(context.get('label', '未连接游戏'))[:80],
                       island=context.get('island') if isinstance(context.get('island'), int) else None)
            if build != GameBuild():
                row['game_build'] = build.record()
            atomic_bytes(self._file(row), data)
            self.entries.append(row)
            try:
                self._write_index()
            except OSError:
                self.entries.pop()
                self._file(row).unlink(missing_ok=True)
                raise
            self._observed = observed
            self._prune()
            return self._copy_row(row)

    def _prune(self):
        removed = []
        while (sum(not r.get('pinned') for r in self.entries) > MAX_POINTS or
               sum(r['size'] for r in self.entries) > MAX_BYTES):
            old = next((r for r in self.entries[:-1] if not r.get('pinned')), None)
            if old is None:
                break
            self.entries.remove(old)
            removed.append(old)
        if removed:
            self._write_index()
            for row in removed:
                self._file(row).unlink(missing_ok=True)

    def auto_snapshot(self, context=None):
        with self.lock:
            try:
                current = stamp(self.source)
            except FileNotFoundError:
                self._observed = None
                return None
            # Two unchanged observations, never copy an in-flight save write.
            if self._observed != current:
                self._observed = current
                return None
            if self.entries and self.entries[-1].get('source_stamp') == list(current):
                return None
            row = self.snapshot('自动', context)
            item = next(r for r in self.entries if r['id'] == row['id'])
            item['source_stamp'] = list(current)
            self._write_index()
            return row

    def pin(self, key, enabled):
        with self.lock:
            row = next((r for r in self.entries if r['id'] == key), None)
            if row is None:
                raise ValueError('回档点不存在')
            if enabled and not row['pinned'] and sum(r['pinned'] for r in self.entries) >= MAX_PINNED:
                raise ValueError('最多固定8个回档点')
            row['pinned'] = bool(enabled)
            self._write_index()

    def _restorable_row(self, key):
        if self.alive():
            raise ValueError('请退出游戏后再恢复整份存档')
        row = next((r for r in self.entries if r['id'] == key), None)
        if row is None:
            raise ValueError('回档点不存在')
        if row['size'] == 0:
            raise ValueError('空文件回档点仅用于保留原状，不能恢复')
        return row

    def inspect_restore(self, key):
        with self.lock:
            row = self._restorable_row(key)
            return RestoreCheck(key, GameBuild.from_record(row.get('game_build')), self._installed_build())

    def restore(self, key, *, confirmed=None):
        with self.lock:
            row = self._restorable_row(key)
            def check_build():
                if self.build_provider and self.inspect_restore(key) != confirmed:
                    raise ValueError('游戏版本需要重新核对，请重新选择回档点。')

            check_build()
            data, _ = stable_bytes(self._file(row))
            if len(data) != row['size'] or hashlib.sha256(data).hexdigest() != row['sha256']:
                raise ValueError('回档点校验失败，原存档未更改')
            if self.source.is_symlink():
                raise ValueError('游戏存档不是本地普通文件')
            try:_,before=stable_bytes(self.source,allow_empty=True)
            except FileNotFoundError:before=None
            recovery=self.snapshot('恢复前',pin=True,force=True,allow_empty=True) if before is not None else None
            check_build()
            try:current=stamp(self.source)
            except FileNotFoundError:current=None
            if self.alive() or current != before:
                raise ValueError('游戏或存档状态已变化，未执行恢复')
            atomic_bytes(self.source, data)
            return dict(restored=row['id'], recovery=recovery['id'] if recovery else None)
