"""Local media store. No user-supplied paths, external URLs or engine traffic."""
import base64
import os
import threading
from pathlib import Path
from uuid import uuid4

MAX_BYTES = 24 * 1024 * 1024
CHUNK = 384 * 1024


def media_type(header):
    if header.startswith(b'\x89PNG\r\n\x1a\n'): return 'image/png'
    if header.startswith(b'\xff\xd8\xff'): return 'image/jpeg'
    if header.startswith((b'GIF87a', b'GIF89a')): return 'image/gif'
    if header.startswith(b'RIFF') and header[8:12] == b'WEBP': return 'image/webp'
    if header[4:8] == b'ftyp': return 'video/mp4'
    if header.startswith(b'\x1aE\xdf\xa3'): return 'video/webm'
    raise ValueError('文件类型不支持，请换一张图片或一段短视频。')


class Background:
    def __init__(self, profile: Path):
        self.path = profile / 'background.media'
        self.lock = threading.Lock()
        self.upload = None
        self.revision = uuid4().hex

    def call(self, data, can_write=True):
        with self.lock:
            try:
                return dict(accepted=True, **self.request(data, can_write))
            except OSError:
                self.upload = None
                return dict(accepted=False, reason='无法读写本机背景，请检查磁盘空间和目录权限。')
            except (TypeError, ValueError) as exc:
                return dict(accepted=False, reason=str(exc))

    def request(self, data, can_write):
        action = data.get('op')
        if action == 'info':
            if not self.path.exists(): return dict(size=0)
            size = self.path.stat().st_size
            if not 0 < size <= MAX_BYTES: raise ValueError('背景文件已损坏，请重新选择。')
            with self.path.open('rb') as src:
                return dict(size=size, mime=media_type(src.read(16)), revision=self.revision)
        offset = data.get('offset')
        if action == 'read' and data.get('revision') == self.revision:
            if type(offset) is not int or not 0 <= offset < MAX_BYTES: raise ValueError('背景读取位置无效。')
            with self.path.open('rb') as src:
                src.seek(offset)
                return dict(chunk=base64.b64encode(src.read(CHUNK)).decode('ascii'))
        if not can_write: raise ValueError('请在当前设置窗口更换背景。')
        if action == 'reset':
            self.upload = None
            self.path.unlink(missing_ok=True)
        elif action == 'start':
            size = data.get('size')
            if type(size) is not int or not 0 < size <= MAX_BYTES: raise ValueError('请选择 24 MB 以内的文件。')
            ticket = uuid4().hex
            self.upload = (ticket, size, bytearray())
            return dict(ticket=ticket)
        elif action == 'write' and self.upload and data.get('ticket') == self.upload[0]:
            ticket, size, buffer = self.upload
            chunk = data.get('chunk')
            if type(offset) is not int or offset != len(buffer) or not isinstance(chunk, str) or len(chunk) > CHUNK*4//3:
                self.upload = None
                raise ValueError('背景导入中断，请重试。')
            block = base64.b64decode(chunk, validate=True)
            if not block or len(buffer)+len(block)>size: raise ValueError('背景文件大小不符。')
            buffer.extend(block)
            if len(buffer) < size: return dict(offset=len(buffer))
            self.upload = None
            media_type(buffer[:16])
            tmp = self.path.with_suffix('.'+ticket+'.tmp')
            try:
                tmp.write_bytes(buffer)
                os.replace(tmp, self.path)
            finally:
                tmp.unlink(missing_ok=True)
        else:
            raise ValueError('背景已切换，请重新选择。')
        self.revision = uuid4().hex
        return dict(changed=True)
