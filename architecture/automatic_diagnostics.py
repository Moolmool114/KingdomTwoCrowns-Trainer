"""Opt-in, bounded diagnostics. No application logs enter the upload path."""
import atexit
from functools import lru_cache
from hashlib import sha256
from heapq import nlargest
from http.client import HTTPException
import json
import logging
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import sys
from threading import Event, Thread
from time import monotonic, time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

KEY = 'automatic_diagnostics'
REVISION = 1
REPORTING_PAUSED = True
LIMIT = 12
MAX_BYTES = 2048
KEEP_SECONDS = 7*86400
RETRY_SECONDS = 300
EVENTS = frozenset(('UNCAUGHT_EXCEPTION','THREAD_EXCEPTION','TK_CALLBACK_FAILED',
                    'APPLICATION_STARTUP_FAILED','HUD_FRAME_FAILED','HUD_SCAN_FAILED',
                    'UI_CALLBACK_FAILED','UNCLEAN_EXIT'))
KNOWN_COMPONENTS = frozenset(('crownwatch_ui.production','crownwatch_ui.layout','hud_compositor',
    'map_clock_hud','map_focus_hud','advisor_ui','standalone_runtime','startup_agreement',
    'hud_support','hud_viewports','KingdomTrainer','__main__'))
SAFE_NAME = re.compile(r'^[A-Za-z_][A-Za-z_0-9]{0,63}$')
SAFE_BUILD = re.compile(r'^[A-Za-z0-9_. -]{1,100}$')
REPORT_NAME = re.compile(r'^[a-f0-9]{32}\.json$')
REPORT_FIELDS = {'schema','id','event','version','build','exception','frames'}


@lru_cache(maxsize=1)
def configured_endpoint():
    if REPORTING_PAUSED:
        return None
    root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
    try:
        data=json.loads((root/'assets/diagnostics.json').read_text(encoding='utf-8'))
        url=data['endpoint']
        parts=urlsplit(url)
        if (data['schema']==1 and parts.scheme=='https' and parts.hostname and not parts.username
                and not parts.password and not parts.query and not parts.fragment and parts.port in (443,None)
                and parts.path=='/api/diagnostics/v1' and not any(ord(ch)<=32 for ch in url)):
            return url
    except (OSError,TypeError,KeyError,ValueError,AttributeError):
        pass
    return None


def consent_value(endpoint,enabled,previous=None):
    if not endpoint or not enabled:return None
    if _valid_consent(previous,endpoint):return previous
    return dict(revision=REVISION,endpoint=endpoint,epoch=uuid4().hex)


def _valid_consent(value,endpoint):
    return (isinstance(value,dict) and value.get('revision')==REVISION and value.get('endpoint')==endpoint
            and isinstance(value.get('epoch'),str) and bool(re.fullmatch(r'[a-f0-9]{32}',value['epoch'])))


def opted_in(prefs,endpoint):
    return bool(endpoint and prefs.get('agreement_accepted') is True and
                _valid_consent(prefs.get(KEY),endpoint))


def event_code(record):
    if not record.exc_info or not record.exc_info[0]:return None
    if record.msg=='[%s]' and isinstance(record.args,tuple) and len(record.args)==1:
        key=record.args[0]
    elif isinstance(record.msg,str) and record.msg.startswith('['):
        key=record.msg.partition(']')[0][1:]
    else:return None
    return key if isinstance(key,str) and key in EVENTS else None


def report_payload(code,version,build,info=None):
    kind,_,tb=info or (None,None,None)
    name=kind.__name__ if kind and kind.__module__ in ('builtins','tkinter','_tkinter') else 'Error'
    if not SAFE_NAME.fullmatch(name):name='Error'
    frames=[]
    while tb is not None:
        frame=tb.tb_frame
        module=frame.f_globals.get('__name__')
        function=frame.f_code.co_name
        if module in KNOWN_COMPONENTS and SAFE_NAME.fullmatch(function) and 0<tb.tb_lineno<100000:
            frames.append(['KingdomTrainer' if module=='__main__' else module,function,tb.tb_lineno])
        tb=tb.tb_next
    return dict(schema=REVISION,id=uuid4().hex,event=code,
                version=version,build=build,exception=name,frames=frames[-6:])


def valid_report(value):
    if not isinstance(value,dict) or set(value)!=REPORT_FIELDS or type(value['schema']) is not int or value['schema']!=REVISION:
        return False
    if not all(isinstance(value[key],str) for key in ('id','version','build','exception','event')):return False
    frames=value['frames']
    return bool(REPORT_NAME.fullmatch(value['id']+'.json') and value['event'] in EVENTS and
        all(SAFE_BUILD.fullmatch(value[key]) for key in ('version','build')) and
        SAFE_NAME.fullmatch(value['exception']) and isinstance(frames,list) and len(frames)<=6 and
        all(isinstance(row,list) and len(row)==3 and isinstance(row[0],str) and row[0] in KNOWN_COMPONENTS
            and isinstance(row[1],str) and SAFE_NAME.fullmatch(row[1]) and type(row[2]) is int
            and 0<row[2]<100000 for row in frames))


class _NeverRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def send_report(endpoint,data):
    request=Request(endpoint,data=data,method='POST',
                    headers={'Content-Type':'application/json','User-Agent':'Crownwatch-Diagnostics/1'})
    try:
        with build_opener(_NeverRedirect()).open(request,timeout=4) as response:
            if response.status != 202:
                return False
            receipt = json.loads(response.read(128))
            return isinstance(receipt,dict) and receipt.get('accepted') is True
    except (OSError, ValueError, HTTPException):
        return False


def _read(path):
    try:
        with path.open('rb') as stream: data=stream.read(MAX_BYTES+1)
        if len(data)<=MAX_BYTES:return json.loads(data)
    except (OSError,ValueError):
        pass
    return None


def _write(path,value):
    data=json.dumps(value,separators=(',',':'),ensure_ascii=True).encode('ascii')
    if len(data)>MAX_BYTES:return
    temp=path.with_suffix('.tmp')
    try:
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class Collector(logging.Handler):
    """Captures event types only after consent and hands disk/network to one worker."""
    def __init__(self,logger,directory,preferences,endpoint,version,build,consent,*,transport=send_report):
        super().__init__(logging.ERROR)
        self.logger,self.directory,self.preferences=logger,Path(directory),Path(preferences)
        self.endpoint,self.version,self.build=endpoint,version,build
        self.consent=consent
        self.transport=transport
        self.pending=Queue(maxsize=LIMIT)
        self.stop=Event()
        self.worker=None
        self.last={}
        self.retry_at=0.
        self.marker=self.directory/('active-'+str(os.getpid())+'.run')

    def allowed(self):
        if not self.endpoint:return False
        # The regular preferences contain other user choices and can be larger
        # than a report. Read only this app's own preferences, on the worker.
        try:
            prefs=json.loads(self.preferences.read_bytes())
        except (OSError,ValueError):
            return False
        return isinstance(prefs,dict) and opted_in(prefs,self.endpoint) and prefs[KEY]==self.consent

    def activate(self):
        if self.worker is not None or not self.endpoint:return
        self.logger.addHandler(self)
        self.worker=Thread(target=self._run,name='Crownwatch-Diagnostics',daemon=True)
        self.worker.start()
        atexit.register(self.finish,wait=True)

    def emit(self,record):
        code=event_code(record)
        if code is None or self.stop.is_set():return
        now=monotonic()
        if now-self.last.get(code,-1000)<60:return
        try:
            self.pending.put_nowait(report_payload(code,self.version,self.build,record.exc_info))
            self.last[code]=now
        except Full:
            pass

    def _save_report(self,value):
        if valid_report(value):_write(self.directory/(value['id']+'.json'),value)

    def _prior_sessions(self):
        from psutil import pid_exists
        paths=tuple(self.directory.glob('active-*.run'))
        for path in paths[:LIMIT]:
            if path==self.marker or not path.stem[7:].isdigit():continue
            if pid_exists(int(path.stem[7:])):continue
            saved=_read(path)
            path.unlink(missing_ok=True)
            if (not isinstance(saved,dict) or saved.get('endpoint')!=self.endpoint or
                type(saved.get('started')) not in (int,float) or time()-saved['started']>KEEP_SECONDS or
                not all(isinstance(saved.get(k),str) for k in ('version','build'))):continue
            self._save_report(report_payload('UNCLEAN_EXIT',saved['version'],saved['build']))
        _write(self.marker,dict(endpoint=self.endpoint,started=time(),version=self.version,build=self.build))

    def _files(self):
        rows=[]
        for path in self.directory.iterdir():
            if not REPORT_NAME.fullmatch(path.name) or path.is_symlink():continue
            stamp=path.stat().st_mtime
            if time()-stamp>KEEP_SECONDS:path.unlink(missing_ok=True)
            else:rows.append((stamp,path))
        rows.sort()
        for _,path in rows[:-LIMIT]:path.unlink(missing_ok=True)
        return [path for _,path in rows[-LIMIT:]]

    def _send_pending(self):
        paths=self._files()
        if monotonic()<self.retry_at:return
        for path in paths[:3]:
            if self.stop.is_set() or not self.allowed():return
            value=_read(path)
            if not valid_report(value):
                path.unlink(missing_ok=True)
                continue
            data=json.dumps(value,separators=(',',':'),ensure_ascii=True).encode('ascii')
            if not self.transport(self.endpoint,data):
                self.retry_at=monotonic()+RETRY_SECONDS
                return
            path.unlink(missing_ok=True)

    def _run(self):
        try:
            if self.allowed():
                self.directory.mkdir(parents=True,exist_ok=True)
                self._prior_sessions()
            while self.allowed() and not self.stop.is_set():
                self._send_pending()
                try:row=self.pending.get(timeout=RETRY_SECONDS)
                except Empty:continue
                if row is not None and self.allowed() and not self.stop.is_set():
                    self._save_report(row)
        except (OSError,ValueError):
            pass
        finally:
            # A Python exception is queued quickly even during shutdown.
            if self.allowed():
                try:
                    while not self.pending.empty():
                        row=self.pending.get_nowait()
                        if row is not None:self._save_report(row)
                    self._files()
                except (Empty,OSError):
                    pass
            elif self.stop.is_set():
                discard_pending(self.directory)
            try:self.marker.unlink(missing_ok=True)
            except OSError:pass

    def finish(self,*,wait=False):
        self.logger.removeHandler(self)
        if not self.stop.is_set():
            self.stop.set()
            try:self.pending.put_nowait(None)
            except Full:pass
        if wait and self.worker is not None:
            self.worker.join(timeout=.20)
            try:self.marker.unlink(missing_ok=True)
            except OSError:pass


def discard_pending(directory):
    # Delete only this profile's diagnostic reports and run markers.
    for path in Path(directory).glob('*'):
        if REPORT_NAME.fullmatch(path.name) or re.fullmatch(r'active-[0-9]+\.run',path.name):
            try:path.unlink(missing_ok=True)
            except OSError:pass


def pending_snapshot(directory):
    """Read only already redacted summaries belonging to the active consent."""
    def candidates():
        try:
            for path in Path(directory).glob('*.json'):
                if not REPORT_NAME.fullmatch(path.name) or path.is_symlink():
                    continue
                try:
                    stamp = path.stat().st_mtime
                except OSError:
                    continue
                if time()-stamp <= KEEP_SECONDS:
                    value = _read(path)
                    if valid_report(value) and path.stem == value['id']:
                        yield stamp, value
        except OSError:
            pass
    return [value for _, value in nlargest(LIMIT, candidates(), key=lambda pair: pair[0])]


def sync_owner(owner,version,build,logger):
    from installation_profile import data_directory
    root=owner.root
    endpoint=configured_endpoint()
    prefs=owner._load_user_preferences() if endpoint and not getattr(root,'_crownwatch_author_debug',False) else {}
    active=opted_in(prefs,endpoint)
    current=getattr(root,'_automatic_diagnostics',None)
    if active and current is None:
        consent=prefs[KEY]
        site=sha256((endpoint+consent['epoch']).encode('utf-8')).hexdigest()[:24]
        folder=data_directory()/'automatic_diagnostics'/site
        service=Collector(logger,folder,owner._get_user_preferences_path(),endpoint,version,build,consent)
        root._automatic_diagnostics=service
        service.activate()
    elif not active and current is not None:
        root._automatic_diagnostics=None
        current.finish()
