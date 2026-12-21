"""Explicit disk actions, isolated staging and verified local rollback receipts."""
import json
import os
from pathlib import Path
import tempfile
from disk_integrity import atomic_verified_copy,hash_file


def _path(value):
    path=Path(value).absolute()
    if path.name!='GameAssembly.dll' or path.is_symlink() or not path.is_file():
        raise ValueError('Expected a regular GameAssembly.dll')
    stat=path.stat()
    if stat.st_nlink!=1 or not 64<=stat.st_size<=512*1024*1024:
        raise ValueError('Unexpected game file size or link')
    return path


def _stopped(check):
    if check():raise RuntimeError('Game is running')


def _journal(path):return path.with_name(path.name+'.crownwatch-permanent.json')


def _write_json(path,data):
    fd,name=tempfile.mkstemp(prefix='.crownwatch-',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf8') as out:
            json.dump(data,out,ensure_ascii=False);out.flush();os.fsync(out.fileno())
        os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)


def apply_permanent_patch(value,patch,game_running):
    path=_path(value);_stopped(game_running)
    manifest=_journal(path)
    if manifest.exists():raise ValueError('Restore the existing file patch first')
    original=hash_file(path)
    backup=path.with_name(path.name+'.crownwatch-'+original+'.bak')
    if backup.exists():
        if backup.is_symlink() or hash_file(backup)!=original:raise ValueError('Backup verification failed')
    else:atomic_verified_copy(path,backup)
    fd,name=tempfile.mkstemp(prefix='.crownwatch-patch-',suffix='.dll',dir=path.parent);os.close(fd)
    stage=Path(name)
    try:
        atomic_verified_copy(path,stage)
        count=int(patch(stage))
        if count<=0:raise RuntimeError('Core file patch failed, code='+str(count))
        if stage.stat().st_size!=path.stat().st_size:raise ValueError('Patched file size changed')
        patched=hash_file(stage)
        if original==patched:raise ValueError('No file patch was applied')
        _stopped(game_running)
        if hash_file(path)!=original:raise ValueError('Game file changed during staging')
        receipt=dict(schema=1,original=original,patched=patched,backup=backup.name,count=count,state='prepared')
        _write_json(manifest,receipt)
        _stopped(game_running)
        if hash_file(path)!=original:raise ValueError('Game file changed before commit')
        os.replace(stage,path)
        if hash_file(path)!=patched:raise ValueError('Patched file verification failed')
        receipt['state']='applied';_write_json(manifest,receipt)
        return receipt
    finally:stage.unlink(missing_ok=True)


def restore_permanent_patch(value,game_running):
    path=_path(value);_stopped(game_running);manifest=_journal(path)
    if manifest.is_symlink() or manifest.stat().st_size>8192:raise ValueError('Invalid patch receipt')
    data=json.loads(manifest.read_text(encoding='utf8'))
    original=data.get('original');patched=data.get('patched')
    import re
    if not all(isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) for v in (original,patched)):
        raise ValueError('Invalid patch hashes')
    expected=path.name+'.crownwatch-'+original+'.bak'
    if data.get('backup')!=expected:raise ValueError('Invalid backup name')
    backup=path.with_name(expected)
    if backup.is_symlink() or hash_file(backup)!=original:raise ValueError('Backup verification failed')
    current=hash_file(path)
    if current not in (original,patched):raise ValueError('Game file changed externally')
    _stopped(game_running)
    if hash_file(path)!=current:raise ValueError('Game file changed before restore')
    atomic_verified_copy(backup,path)
    manifest.unlink()
    return dict(restored=True,sha256=original)
