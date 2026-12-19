"""R171: the HUD launcher tab can be closed natively without wedging trainer shutdown."""
import ctypes
from ctypes import wintypes
import tkinter as tk

from hud_launcher import HudLauncher
from test_single_screen_r127 import hwnd, m
from test_window_input_r126 import pump


user32 = ctypes.WinDLL('user32', use_last_error=True)
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL


def test_native_close_of_launcher_tab_is_reaped_and_the_tab_can_reopen(ui_root):
    game, trainer = tk.Toplevel(ui_root), tk.Toplevel(ui_root)
    game.geometry('900x590+22+35')
    trainer.geometry('400x310+200+72')
    launcher = HudLauncher(trainer, m.user32)
    try:
        ui_root.update()
        rect = (hwnd(game), game.winfo_rootx(), game.winfo_rooty(), 900, 590)
        launcher.sync(rect, rect[0], True, (613, 309), 'norse_lands')
        ui_root.update()
        first, first_hwnd = launcher.window, launcher.hwnd
        assert first is not None and first_hwnd and launcher.shown is not None
        assert first.winfo_exists()

        # A direct WM_CLOSE to the overrideredirect Toplevel is handled by Tk itself,
        # bypassing trainer.on_close. The launcher must forget that dead window.
        assert user32.PostMessageW(wintypes.HWND(first_hwnd), 0x0010, 0, 0)
        assert pump(ui_root, lambda: launcher.window is None)
        assert not first.winfo_exists()
        assert launcher.hwnd is None and launcher.shown is None

        # Trainer shutdown cleanup may still call hide/close afterwards.
        launcher.hide()
        launcher.close()
        launcher.close()
        assert trainer.winfo_exists()

        # A later sync must recreate the tab rather than reusing the destroyed path.
        launcher.sync(rect, rect[0], True, (613, 309), 'norse_lands')
        ui_root.update()
        second = launcher.window
        assert second is not None and second is not first
        assert second.winfo_exists() and second.state() == 'normal'
        assert launcher.hwnd and launcher.shown is not None

        # Closing our own live Toplevel is still a clean, idempotent teardown.
        launcher.close()
        assert launcher.window is None and launcher.hwnd is None and launcher.shown is None
        assert not second.winfo_exists()
        launcher.close()
    finally:
        launcher.close()
        trainer.destroy()
        game.destroy()


def test_launcher_hide_and_close_tolerate_an_externally_destroyed_window(ui_root):
    trainer = tk.Toplevel(ui_root)
    launcher = HudLauncher(trainer, m.user32)
    try:
        ui_root.update()
        top = launcher._window()
        launcher.shown = ((1, 2, 3, 4), (10, 10), 'medieval')
        top.destroy()
        assert launcher.window is None and launcher.hwnd is None and launcher.shown is None
        launcher.hide()
        launcher.close()
        assert trainer.winfo_exists()
    finally:
        launcher.close()
        trainer.destroy()
