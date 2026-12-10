"""Process-owned local logs. Importing this module installs no hooks or handlers."""
import atexit
from collections import deque
from datetime import datetime, timezone
import faulthandler
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import uuid

_SETUP_LOCK=threading.RLock()
_SESSION_RE=re.compile(r'^(\d{8}-\d{6}-(\d+)-[0-9a-f]+)\.log$')


class UTCFormatter(logging.Formatter):
    converter=time.gmtime
    def __init__(self,session_id):
        super().__init__(f'[%(asctime)s.%(msecs)03dZ] [%(levelname)s] [%(threadName)s] [session={session_id}] %(message)s',
                         datefmt='%Y-%m-%dT%H:%M:%S')


class BoundedMemoryHandler(logging.Handler):
    def __init__(self,capacity=300):
        super().__init__();self.records=deque(maxlen=capacity);self._kingdom_owned=True
    def emit(self,record):
        value=self.format(record)
        if len(value)>8192:value=value[:1024]+'\n[... memory record truncated ...]\n'+value[-7100:]
        self.records.append(value)


def log_storage_evidence():
    """Manual export of our own storage status and bounded fallback only."""
    state=getattr(logging.getLogger('KingdomTrainer'),'_kingdom_bootstrap',None)
    if state is None:return {'status':'not_initialized'}
    result={'status':'file' if state.storage_available else 'memory',
            'session_id':state.session_id,'fallback_errors':list(state.storage_errors)}
    if not state.storage_available:
        state.handler.acquire()
        try:result['recent_records']=list(state.handler.records)
        finally:state.handler.release()
    return result


def _pid_alive(pid):
    try:
        import psutil
        return psutil.pid_exists(pid)
    except Exception:
        # A missing liveness provider is not permission to delete another
        # instance's files. In particular, os.kill(pid, 0) is unsafe on Windows.
        return True


def _prune_sessions(sessions,now=None):
    now=time.time() if now is None else now
    rows=[]
    try:
        for path in sessions.glob('*.log'):
            match=_SESSION_RE.fullmatch(path.name)
            if match:
                try:rows.append((path.stat().st_mtime,path,int(match[2])))
                except OSError:pass
    except OSError:return
    rows.sort(key=lambda row:row[0],reverse=True)
    remaining=len(rows)
    # Even a hard cap never deletes logs belonging to a live process.
    for index,(modified,path,pid) in reversed(list(enumerate(rows))):
        expired=index>=20 and now-modified>7*86400
        if not (expired or remaining>80) or _pid_alive(pid):continue
        removed=False
        for candidate in (path,Path(str(path)+'.1'),path.with_name(path.stem+'.errors.log'),
                          path.with_name(path.stem+'.errors.log.1'),path.with_name(path.stem+'.fatal.log')):
            try:candidate.unlink(missing_ok=True);removed=removed or candidate==path
            except OSError:pass
        if removed:remaining-=1


def _current_session(logger):
    value=getattr(logger,'_kingdom_session_state',None)
    if value and value.pid==os.getpid() and value.handler in logger.handlers and not value.handler._closed:
        return value
    return None


def _announce_session(logger,state,version,build):
    if not state.announced:
        state.announced=True
        logger.info('[SESSION_BEGIN] version=%s build=%s pid=%d',version,build,os.getpid())


def configure_session_log(logger,log_dir,version,build,*,_announce=True):
    """Idempotently add our session handler; leave existing handlers untouched."""
    with _SETUP_LOCK:
        previous=_current_session(logger)
        if previous:
            if _announce:_announce_session(logger,previous,version,build)
            return previous.session_id,previous.path
        session_id=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+f'-{os.getpid()}-'+uuid.uuid4().hex[:8]
        sessions=Path(log_dir)/'sessions';sessions.mkdir(parents=True,exist_ok=True)
        path=sessions/(session_id+'.log')
        handler=RotatingFileHandler(path,maxBytes=1024*1024,backupCount=1,encoding='utf-8')
        handler._kingdom_owned=True;handler.setFormatter(UTCFormatter(session_id))
        handler.setLevel(logging.DEBUG if os.environ.get('KINGDOM_VERBOSE_LOGS')=='1' else logging.INFO)
        logger.addHandler(handler)
        state=SimpleNamespace(pid=os.getpid(),session_id=session_id,path=path,handler=handler,announced=False)
        logger._kingdom_session_state=state
        def end_session():
            if handler in logger.handlers and not handler._closed:
                logger.info('[SESSION_END] process_exit')
        atexit.register(end_session)
        if _announce:_announce_session(logger,state,version,build)
        _prune_sessions(sessions)
        return session_id,path


def _candidate_dirs(base_dir):
    override=os.environ.get('KINGDOM_LOG_DIR')
    if override:yield Path(override)
    if base_dir is not None:yield Path(base_dir)/'logs'
    local=os.environ.get('LOCALAPPDATA')
    if local:yield Path(local)/'KingdomTrainer'/'logs'
    yield Path(tempfile.gettempdir())/'KingdomTrainer'/'logs'


def _probe_directory(directory):
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/('.write-probe-'+uuid.uuid4().hex)
    try:
        with path.open('xb') as handle:
            handle.write(b'KingdomTrainer log probe\n');handle.flush()
    finally:
        try:path.unlink(missing_ok=True)
        except OSError:pass


def bootstrap_logging(base_dir,version,build):
    with _SETUP_LOCK:
        logger=logging.getLogger('KingdomTrainer')
        previous=getattr(logger,'_kingdom_bootstrap',None)
        if previous and previous.pid==os.getpid() and previous.handler in logger.handlers and not previous.handler._closed:
            return previous
        logger.setLevel(logging.DEBUG if os.environ.get('KINGDOM_VERBOSE_LOGS')=='1' else logging.INFO)
        errors=[];seen=set()
        for directory in _candidate_dirs(base_dir):
            key=os.path.normcase(os.path.abspath(directory))
            if key in seen:continue
            seen.add(key)
            before=set(logger.handlers)
            old_session=getattr(logger,'_kingdom_session_state',None)
            try:
                _probe_directory(directory)
                session_id,path=configure_session_log(logger,directory,version,build,_announce=False)
                error_file=path.with_name(path.stem+'.errors.log')
                error_handler=RotatingFileHandler(error_file,maxBytes=1024*1024,backupCount=1,encoding='utf-8')
                error_handler._kingdom_owned=True;error_handler.setLevel(logging.WARNING)
                error_handler.setFormatter(UTCFormatter(session_id));logger.addHandler(error_handler)
                fatal_file=path.with_name(path.stem+'.fatal.log')
                # Opening this file now verifies the native-crash destination too.
                with fatal_file.open('a',encoding='utf-8'):pass
                result=SimpleNamespace(logger=logger,log_dir=path.parent.parent,log_file=path,
                    session_id=session_id,error_file=error_file,fatal_file=fatal_file,
                    storage_available=True,storage_errors=tuple(errors),memory_records=None,
                    pid=os.getpid(),handler=logger._kingdom_session_state.handler)
                logger._kingdom_bootstrap=result
                _announce_session(logger,logger._kingdom_session_state,version,build)
                if errors:logger.warning('[LOG_LOCATION_FALLBACK] attempts=%d active=%s',len(errors),result.log_dir)
                return result
            except (OSError,ValueError) as error:
                errors.append((str(directory),type(error).__name__,str(error)))
                for handler in list(logger.handlers):
                    if handler not in before and getattr(handler,'_kingdom_owned',False):
                        logger.removeHandler(handler);handler.close()
                logger._kingdom_session_state=old_session
        session_id=f'memory-{os.getpid()}-'+uuid.uuid4().hex[:8]
        handler=BoundedMemoryHandler();handler.setFormatter(UTCFormatter(session_id));logger.addHandler(handler)
        result=SimpleNamespace(logger=logger,log_dir=None,log_file=None,session_id=session_id,
            error_file=None,fatal_file=None,storage_available=False,storage_errors=tuple(errors),
            memory_records=handler.records,pid=os.getpid(),handler=handler)
        logger._kingdom_bootstrap=result
        logger.info('[SESSION_BEGIN] version=%s build=%s pid=%d storage=memory',version,build,os.getpid())
        logger.error('[LOG_STORAGE_UNAVAILABLE] 日志无法写入磁盘；仅保留本进程最近300条内存记录。')
        return result


def read_log_tail(path,max_bytes=65536,max_lines=300):
    """Read a bounded suffix, never the complete growing log."""
    max_bytes=max(0,min(int(max_bytes),1024*1024));max_lines=max(0,min(int(max_lines),10000))
    if path is None or not max_bytes or not max_lines:return ''
    try:
        with Path(path).open('rb') as handle:
            handle.seek(0,os.SEEK_END);size=handle.tell();start=max(0,size-max_bytes)
            handle.seek(start);data=handle.read(max_bytes)
        if start:
            # Drop a potentially partial first UTF-8 line.
            newline=data.find(b'\n')
            if newline>=0:data=data[newline+1:]
        return '\n'.join(data.decode('utf-8',errors='replace').splitlines()[-max_lines:])
    except OSError:return ''


def clear_owned_log(logger,path):
    """Truncate only a file attached to one of this module's own handlers."""
    if path is None:return False
    target=os.path.normcase(os.path.abspath(path))
    handlers=[h for h in logger.handlers if getattr(h,'_kingdom_owned',False) and
              isinstance(h,logging.FileHandler) and os.path.normcase(os.path.abspath(h.baseFilename))==target]
    if not handlers:return False
    for handler in handlers:handler.acquire()
    try:
        for handler in handlers:
            handler.flush();handler.close()
        with open(path,'w',encoding='utf-8'):pass
        for handler in handlers:
            handler._closed=False;handler.stream=handler._open()
        return True
    except OSError:
        # Preserve usable handlers if truncation was denied after closing them.
        for handler in handlers:
            if handler.stream is None:
                try:handler._closed=False;handler.stream=handler._open()
                except OSError:pass
        return False
    finally:
        for handler in reversed(handlers):handler.release()


def install_early_hooks(logger,fatal_file):
    """Explicit startup-only installation; return a conservative restore callback."""
    cached=getattr(logger,'_kingdom_early_restore',None)
    if cached and getattr(cached,'active',False):return cached
    previous=(sys.excepthook,threading.excepthook,sys.unraisablehook)
    def record(code,info):
        try:logger.error('[%s]',code,exc_info=info)
        except Exception:pass
    def main(kind,error,tb):
        record('UNCAUGHT_EXCEPTION',(kind,error,tb))
        if getattr(sys.stderr,'write',None):previous[0](kind,error,tb)
    def worker(args):
        record('THREAD_EXCEPTION',(args.exc_type,args.exc_value,args.exc_traceback))
        if getattr(sys.stderr,'write',None):previous[1](args)
    def unraisable(args):
        record('UNRAISABLE_EXCEPTION',(args.exc_type,args.exc_value,args.exc_traceback))
        if getattr(sys.stderr,'write',None):previous[2](args)
    for hook in (main,worker,unraisable):hook._kingdom_early_hook=True
    sys.excepthook=main;threading.excepthook=worker;sys.unraisablehook=unraisable
    import warnings
    old_showwarning=warnings.showwarning
    old_logging_showwarning=getattr(logging,'_warnings_showwarning',None)
    warning_logger=logging.getLogger('py.warnings');old_propagate=warning_logger.propagate
    class ForwardWarnings(logging.Handler):
        def emit(self,record):logger.handle(record)
    warning_handler=ForwardWarnings();warning_logger.addHandler(warning_handler);warning_logger.propagate=False
    logging.captureWarnings(True)
    fatal_handle=None;owned_fatal=False
    if fatal_file is not None and not faulthandler.is_enabled():
        try:
            fatal_handle=Path(fatal_file).open('a',encoding='utf-8')
            faulthandler.enable(file=fatal_handle,all_threads=True);owned_fatal=True
        except (OSError,RuntimeError) as error:
            if fatal_handle:fatal_handle.close();fatal_handle=None
            logger.warning('[FATAL_LOG_UNAVAILABLE] %s',type(error).__name__)
    def restore():
        if not restore.active:return
        restore.active=False
        if sys.excepthook is main:sys.excepthook=previous[0]
        if threading.excepthook is worker:threading.excepthook=previous[1]
        if sys.unraisablehook is unraisable:sys.unraisablehook=previous[2]
        warning_logger.removeHandler(warning_handler);warning_handler.close()
        warning_logger.propagate=old_propagate
        if warnings.showwarning is logging._showwarning:
            warnings.showwarning=old_showwarning;logging._warnings_showwarning=old_logging_showwarning
        if owned_fatal:
            faulthandler.disable();fatal_handle.close()
    restore.active=True;logger._kingdom_early_restore=restore
    return restore
