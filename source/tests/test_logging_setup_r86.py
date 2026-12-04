"""Local-only logging lifecycle tests, with every file under tmp_path."""
import io
import logging
import os
import json
from pathlib import Path
import sys
import subprocess
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock
import warnings

import pytest
import logging_setup as setup


@pytest.fixture
def logger(tmp_path,monkeypatch):
    value=logging.getLogger('KingdomTrainer')
    old_handlers=value.handlers[:];old_level=value.level;old_propagate=value.propagate
    names=('_kingdom_bootstrap','_kingdom_session_state','_kingdom_early_restore')
    old_attrs={name:getattr(value,name,None) for name in names}
    value.handlers=[];value.setLevel(logging.INFO);value.propagate=False
    for name in names:
        if hasattr(value,name):delattr(value,name)
    monkeypatch.setenv('KINGDOM_LOG_DIR',str(tmp_path/'override'))
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    monkeypatch.delenv('KINGDOM_VERBOSE_LOGS',raising=False)
    monkeypatch.setattr(setup.tempfile,'gettempdir',lambda:str(tmp_path/'temp'))
    monkeypatch.setattr(setup,'_pid_alive',lambda pid:False)
    yield value
    restore=getattr(value,'_kingdom_early_restore',None)
    if restore and getattr(restore,'active',False):restore()
    for handler in value.handlers[:]:value.removeHandler(handler);handler.close()
    value.handlers=old_handlers;value.setLevel(old_level);value.propagate=old_propagate
    for name,previous in old_attrs.items():
        if previous is None:
            if hasattr(value,name):delattr(value,name)
        else:setattr(value,name,previous)


def flush(logger):
    for handler in logger.handlers:handler.flush()


def test_bootstrap_priority_utc_levels_unique_files_and_no_legacy_write(logger,tmp_path):
    legacy=tmp_path/'logs'/'debug.log';legacy.parent.mkdir();legacy.write_text('legacy stays')
    result=setup.bootstrap_logging(tmp_path,'3.0.0','R86')
    assert result.logger is logger and result.log_dir==tmp_path/'override'
    assert all(path.is_file() for path in (result.log_file,result.error_file,result.fatal_file))
    assert result.log_file.name.startswith(result.session_id)
    logger.debug('detail hidden');logger.info('normal event');logger.warning('warning event');flush(logger)
    text=result.log_file.read_text(encoding='utf-8');errors=result.error_file.read_text(encoding='utf-8')
    assert 'detail hidden' not in text and 'normal event' in text and 'warning event' in text
    assert 'normal event' not in errors and 'warning event' in errors
    assert 'Z] [INFO] [MainThread] [session=' in text
    assert legacy.read_text()=='legacy stays'


def test_configure_and_bootstrap_are_idempotent_without_reformatting_other_handlers(logger,tmp_path,monkeypatch):
    stream=io.StringIO();external=logging.StreamHandler(stream);formatter=logging.Formatter('external:%(message)s')
    external.setFormatter(formatter);logger.addHandler(external)
    registrations=[];monkeypatch.setattr(setup.atexit,'register',lambda callback:registrations.append(callback))
    result=setup.bootstrap_logging(tmp_path,'3.0.0','R86');initial=logger.handlers[:]
    from feedback import configure_session_log
    assert configure_session_log(logger,tmp_path/'another','3.0.0','R86')==(result.session_id,result.log_file)
    assert setup.bootstrap_logging(tmp_path,'3.0.0','R86') is result
    flush(logger)
    assert logger.handlers==initial and external.formatter is formatter
    assert len(registrations)==1
    assert result.log_file.read_text(encoding='utf-8').count('[SESSION_BEGIN]')==1


def test_verbose_requires_explicit_one(logger,tmp_path,monkeypatch):
    monkeypatch.setenv('KINGDOM_VERBOSE_LOGS','1')
    result=setup.bootstrap_logging(tmp_path,'v','b');logger.debug('verbose detail');flush(logger)
    assert 'verbose detail' in result.log_file.read_text(encoding='utf-8')


def test_directory_candidate_order(logger,tmp_path,monkeypatch):
    assert list(setup._candidate_dirs(tmp_path/'base'))==[
        tmp_path/'override',tmp_path/'base'/'logs',tmp_path/'local'/'KingdomTrainer'/'logs',
        tmp_path/'temp'/'KingdomTrainer'/'logs']


def test_existing_unwritable_directory_falls_back_after_actual_probe(logger,tmp_path,monkeypatch):
    first=tmp_path/'override';first.mkdir()
    original=Path.open;attempted=[]
    def opened(path,*args,**kwargs):
        if path.parent==first and path.name.startswith('.write-probe-'):
            attempted.append(path);raise PermissionError('synthetic access denied')
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,'open',opened)
    result=setup.bootstrap_logging(tmp_path/'base','v','b')
    assert attempted and result.log_dir==tmp_path/'base'/'logs'
    assert result.storage_available and len(result.storage_errors)==1
    assert 'LOG_LOCATION_FALLBACK' in setup.read_log_tail(result.log_file)


def test_complete_storage_failure_reports_bounded_memory_without_fake_paths(logger,tmp_path,monkeypatch):
    monkeypatch.setattr(setup,'_probe_directory',Mock(side_effect=PermissionError('synthetic')))
    result=setup.bootstrap_logging(tmp_path,'v','b')
    assert not result.storage_available and len(result.storage_errors)==4
    assert (result.log_dir,result.log_file,result.error_file,result.fatal_file)==(None,None,None,None)
    assert 'LOG_STORAGE_UNAVAILABLE' in result.memory_records[-1]
    for i in range(500):logger.warning('memory event %d',i)
    assert len(result.memory_records)==300 and 'memory event 499' in result.memory_records[-1]
    logger.error('x'*100000)
    assert len(result.memory_records[-1])<=8192


def test_two_real_processes_use_separate_session_files(logger,tmp_path):
    script='import json,logging_setup; r=logging_setup.bootstrap_logging(None,"synthetic","R86"); print(json.dumps([r.session_id,str(r.log_file)]))'
    processes=[subprocess.Popen([sys.executable,'-c',script],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
    values=[]
    try:
        for process in processes:
            out,error=process.communicate(timeout=15)
            assert process.returncode==0,error
            values.append(json.loads(out))
        assert values[0][0]!=values[1][0] and values[0][1]!=values[1][1]
        for session_id,filename in values:
            path=Path(filename)
            assert path.parent.parent==tmp_path/'override'
            assert path.read_text(encoding='utf-8').count('[SESSION_BEGIN]')==1
    finally:
        for process in processes:
            if process.poll() is None:process.kill();process.communicate()


def test_tail_is_byte_and_line_bounded_and_handles_missing_file(logger,tmp_path):
    path=tmp_path/'tail.log';path.write_text('\n'.join(f'line {i} 中文' for i in range(1000)),encoding='utf-8')
    text=setup.read_log_tail(path,max_bytes=512,max_lines=4)
    assert len(text.encode('utf-8'))<=512 and len(text.splitlines())==4
    assert 'line 999' in text and 'line 995' not in text
    assert setup.read_log_tail(tmp_path/'missing')==''
    assert setup.read_log_tail(path,max_bytes=0)==''


def test_clear_only_owned_handler_and_reopens_for_further_writes(logger,tmp_path):
    result=setup.bootstrap_logging(tmp_path,'v','b')
    other=tmp_path/'other.log';other.write_text('external untouched')
    external=logging.FileHandler(other,encoding='utf-8');logger.addHandler(external)
    assert not setup.clear_owned_log(logger,other)
    logger.info('before clear');flush(logger)
    assert setup.clear_owned_log(logger,result.log_file)
    assert result.log_file.read_text(encoding='utf-8')==''
    logger.info('after clear');flush(logger)
    text=result.log_file.read_text(encoding='utf-8')
    assert 'after clear' in text and 'before clear' not in text
    assert 'external untouched' in other.read_text(encoding='utf-8')


def test_retention_soft_age_and_count_hard_cap_and_live_pid(logger,tmp_path,monkeypatch):
    sessions=tmp_path/'sessions';sessions.mkdir();now=time.time()
    def make(index,age,pid=900000):
        path=sessions/f'20260101-000000-{pid}-{index:08x}.log';path.write_text('synthetic')
        os.utime(path,(now-age,now-age));return path
    old=[make(i,9*86400+i) for i in range(25)]
    fresh=[make(100+i,i) for i in range(5)]
    live=make(999,30*86400,os.getpid())
    monkeypatch.setattr(setup,'_pid_alive',lambda pid:pid==os.getpid())
    setup._prune_sessions(sessions,now)
    assert all(path.exists() for path in fresh) and live.exists()
    assert sum(path.exists() for path in old)==15
    for i in range(1000,1100):make(i,1)
    setup._prune_sessions(sessions,now)
    assert len(list(sessions.glob('*.log')))==80 and live.exists()


def test_early_hooks_are_explicit_marked_idempotent_restore_and_capture_warnings(logger,tmp_path,monkeypatch):
    result=setup.bootstrap_logging(tmp_path,'v','b')
    before=(sys.excepthook,threading.excepthook,sys.unraisablehook,warnings.showwarning)
    monkeypatch.setattr(sys,'stderr',None)
    fake_fatal=NS(is_enabled=lambda:False,enable=Mock(),disable=Mock())
    monkeypatch.setattr(setup,'faulthandler',fake_fatal)
    restore=setup.install_early_hooks(logger,result.fatal_file)
    try:
        assert getattr(sys.excepthook,'_kingdom_early_hook',False)
        assert setup.install_early_hooks(logger,result.fatal_file) is restore
        try:raise RuntimeError('synthetic early error')
        except RuntimeError:
            info=sys.exc_info();sys.excepthook(*info)
            threading.excepthook(NS(exc_type=info[0],exc_value=info[1],exc_traceback=info[2]))
            sys.unraisablehook(NS(exc_type=info[0],exc_value=info[1],exc_traceback=info[2]))
        with warnings.catch_warnings():
            warnings.simplefilter('always');warnings.warn('synthetic warning',RuntimeWarning)
        flush(logger);text=result.log_file.read_text(encoding='utf-8')
        assert all(code in text for code in ('UNCAUGHT_EXCEPTION','THREAD_EXCEPTION','UNRAISABLE_EXCEPTION','synthetic warning'))
        fake_fatal.enable.assert_called_once()
    finally:restore()
    assert before==(sys.excepthook,threading.excepthook,sys.unraisablehook,warnings.showwarning)
    fake_fatal.disable.assert_called_once()


def test_existing_faulthandler_configuration_is_preserved(logger,tmp_path,monkeypatch):
    fake_fatal=NS(is_enabled=lambda:True,enable=Mock(),disable=Mock())
    monkeypatch.setattr(setup,'faulthandler',fake_fatal)
    restore=setup.install_early_hooks(logger,tmp_path/'fatal.log');restore()
    fake_fatal.enable.assert_not_called();fake_fatal.disable.assert_not_called()
