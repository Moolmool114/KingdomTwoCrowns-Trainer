"""File fingerprints are collected only by an explicit background report job."""
from pathlib import Path
from disk_integrity import hash_file

FILES=(('游戏主程序','KingdomTwoCrowns.exe'),('IL2CPP核心库','GameAssembly.dll'),
       ('本地核心库备份','GameAssembly.dll.original'),('初始场景文件','KingdomTwoCrowns_Data/level0'),
       ('本地场景备份','KingdomTwoCrowns_Data/level0.original'),('原生辅助库','trainer_core.dll'))


def collect_file_hashes(folder,core_path=None):
    rows=[]
    for title,relative in FILES:
        path=Path(core_path) if relative=='trainer_core.dll' and core_path else Path(folder)/relative
        row=dict(title=title,path=relative)
        try:
            row.update(size=path.stat().st_size,sha256=hash_file(path),status='ok')
        except OSError as exc:
            row.update(status='unavailable',error=type(exc).__name__)
        except ValueError as exc:
            row.update(status='changed',error=str(exc))
        rows.append(row)
    return rows
