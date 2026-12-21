"""Private stdio transport between the desktop shell and Crownwatch's session process."""
from concurrent.futures import Future, TimeoutError
from itertools import count
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Thread


class NativeProcess:
    def __init__(self, *, sample=False, on_exit=None, shell_hwnd=0, on_controller=None):
        root = Path(__file__).resolve().parent
        python = os.environ.get('CROWNWATCH_ENGINE_PYTHON') or sys.executable
        self.pending = {}
        self.delayed = {}
        self.request_ids = count(1)
        self.lock = Lock()
        self.on_exit = on_exit
        self.on_controller=on_controller
        args = [python, '-B', '-u', str(root / 'native_session.py')]
        if getattr(sys,'frozen',False):
            args=[sys.executable,'--engine']
        if shell_hwnd:
            args.extend(['--shell-window',str(shell_hwnd)])
        if sample:
            args.append('--sample')
        self.process = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None, cwd=root,
            text=True, encoding='utf-8', errors='replace', bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW)
        Thread(target=self.read, daemon=True, name='webui-native-receipts').start()

    def read(self):
        for line in self.process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get('request')=='controller':
                if self.on_controller:
                    self.on_controller(message['response'])
                continue
            with self.lock:
                future = self.pending.pop(message['request'], None)
            if future is not None:
                future.set_result(message['response'])
        code = self.process.wait()
        with self.lock:
            pending = list(self.pending.values())
            self.pending.clear()
        for future in pending:
            future.set_result({'ended': code})
        if self.on_exit is not None:
            self.on_exit(code)

    def request(self, method, data=None, *, wait=1.5):
        future = Future()
        with self.lock:
            result = self.process.poll()
            if result is not None:
                return {'ended': result}
            fingerprint=None
            if method in ('control','tool','command','hud_policy','dialog_close'):
                fingerprint=(method,json.dumps(data,sort_keys=True,ensure_ascii=True))
                for token,item in tuple(self.delayed.items()):
                    if item.done() and token!=fingerprint:self.delayed.pop(token,None)
                if fingerprint in self.delayed:
                    prior=self.delayed[fingerprint]
                    if not prior.done():return {'pending':True,'reason':'上一笔操作仍待确认，请稍候。'}
                    self.delayed.pop(fingerprint)
                    receipt=prior.result()
                    return dict(receipt,reason=receipt.get('reason') or receipt.get('error') or '上一笔操作已返回，未重复提交。')
            key = next(self.request_ids)
            if len(self.pending) >= 12:
                return {'reason': '还有操作正在处理，请稍候。'}
            self.pending[key] = future
            line = json.dumps(dict(request=key, method=method, data=data), ensure_ascii=True, allow_nan=False)
            try:
                self.process.stdin.write(line + '\n')
                self.process.stdin.flush()
            except OSError:
                self.pending.pop(key, None)
                return {'ended': self.process.poll()}
        try:
            return dict(future.result(wait),receipt=key)
        except TimeoutError:
            with self.lock:
                if fingerprint:self.delayed[fingerprint]=future
                else:self.pending.pop(key,None)
            return {'pending': True,'receipt':key}
