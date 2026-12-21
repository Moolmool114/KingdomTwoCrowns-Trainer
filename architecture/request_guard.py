"""Persistent, cross-process throttling for user initiated network requests."""
import contextlib
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import time
import uuid


class GuardBusy(OSError):
    """The shared rate-limit state is currently locked by another request."""


class RequestGuard:
    RULES = {'updates': (120, 10, 40), 'feedback': (60, 5, 20)}

    def __init__(self, directory=None, clock=time.time):
        from installation_profile import data_directory
        self.directory=Path(directory or data_directory())
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory/'request_limits.json'
        self.clock = clock
        self.lock = threading.RLock()

    @contextlib.contextmanager
    def state(self):
        if not self.lock.acquire(blocking=False):raise GuardBusy('request state busy')
        try:
            with open(self.directory/'request_limits.lock', 'a+b') as file:
                if os.name == 'nt':
                    import msvcrt
                    if os.fstat(file.fileno()).st_size==0:file.write(b'0');file.flush()
                    file.seek(0)
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                try:
                    try:
                        data = json.loads(self.path.read_text(encoding='utf-8'))
                        if not isinstance(data, dict): data = {}
                    except (OSError, ValueError): data = {}
                    yield data
                    temp = self.path.with_suffix('.tmp')
                    temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
                    temp.replace(self.path)
                finally:
                    if os.name == 'nt':
                        file.seek(0);msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
                    else:fcntl.flock(file.fileno(),fcntl.LOCK_UN)
        finally:self.lock.release()

    def begin(self, channel, fingerprint=''):
        try:return self._begin(channel,fingerprint)
        except OSError:return None, '请求记录正忙或暂不可写，请稍后重试。'

    def _begin(self, channel, fingerprint=''):
        now = self.clock(); cooldown, hourly, daily = self.RULES[channel]
        digest = hashlib.sha256(fingerprint.encode()).hexdigest() if fingerprint else ''
        with self.state() as state:
            entry = state.setdefault(channel, {})
            # A backwards clock never creates additional requests.
            now = max(now, entry.get('last', 0))
            events = [t for t in entry.get('events', []) if now-t < 86400]
            if entry.get('busy_until', 0) > now:
                return None, '已有请求正在处理，请稍候。'
            recent = [t for t in events if now-t < 3600]
            wait = max(0, entry.get('last', 0)+cooldown-now) if events else 0
            if len(recent) >= hourly: wait = max(wait, recent[-hourly]+3600-now)
            if len(events) >= daily: wait = max(wait, events[-daily]+86400-now)
            duplicates = {k:t for k,t in entry.get('duplicates', {}).items() if now-t < 600}
            if digest and digest in duplicates:
                return None, '这份反馈刚刚已打开，请继续在原网页提交；离线保存仍可使用。'
            if wait > 0: return None, f'操作较频繁，请在 {math.ceil(wait)} 秒后重试。'
            token = uuid.uuid4().hex
            entry.update(events=events+[now], last=now, token=token, busy_until=now+300, duplicates=duplicates)
            return token, ''

    def finish(self, channel, token, fingerprint='', accepted=False):
        if not token:return False
        try:return self._finish(channel,token,fingerprint,accepted)
        except OSError:return False

    def _finish(self, channel, token, fingerprint, accepted):
        with self.state() as state:
            entry = state.get(channel, {})
            if entry.get('token') != token: return False
            entry['busy_until'] = 0
            if accepted and fingerprint:
                entry.setdefault('duplicates', {})[hashlib.sha256(fingerprint.encode()).hexdigest()] = max(self.clock(), entry.get('last', 0))
            return True


_guard = None
def default_guard():
    global _guard
    if _guard is None:
        from installation_profile import data_directory
        _guard = RequestGuard(data_directory())
    return _guard
