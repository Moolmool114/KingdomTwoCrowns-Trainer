"""Coordinate the debug patch and its independent, reversible text journal."""
from pathlib import Path
from disk_integrity import toggle_debug_files,localize_level0


def toggle_support(level0,dll,terms,localize,game_running):
    path=Path(level0)
    journal=path.with_name(path.name+'.crownwatch-localization.json')
    previously_localized=journal.exists()
    if game_running():raise RuntimeError('Game is running')
    # Debug hashes describe unlocalized files. Undo only our owned text journal
    # before changing support, then rebuild it independently if enabling Chinese.
    if previously_localized:localize_level0(path,False,terms)
    receipt=None
    try:
        receipt=toggle_debug_files(path,dll,game_running=game_running)
        if receipt['enabled'] and localize:
            if game_running():raise RuntimeError('Game is running')
            receipt['localizations']=localize_level0(path,True,terms)
        return receipt
    except BaseException as error:
        if receipt is None and previously_localized and game_running():
            return dict(partial=True,enabled=None,localization_applied=False,
                warning='汉化已关闭，底层支持切换未完成；退出游戏后重试',
                error_type=type(error).__name__)
        if receipt and receipt['enabled'] and game_running():
            return dict(receipt,partial=True,localization_applied=False,
                warning='底层支持已启用，汉化未完成；退出游戏后再开启菜单汉化',
                error_type=type(error).__name__)
        if receipt and receipt['enabled']:
            # A localization failure must not leave an unnoticed base-file edit.
            try:
                if journal.exists():localize_level0(path,False,terms)
                toggle_debug_files(path,dll,game_running=game_running)
            except BaseException as rollback_error:
                return dict(receipt,partial=True,localization_applied=journal.exists(),
                    warning='底层支持已启用，恢复未完成；退出游戏后再关闭底层支持',
                    error_type=type(error).__name__,rollback_error=type(rollback_error).__name__)
        if previously_localized and not journal.exists() and not game_running():
            localize_level0(path,True,terms)
        raise
