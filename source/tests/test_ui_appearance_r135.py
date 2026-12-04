"""The alternate desktop palettes preserve existing controls and game previews."""

import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace as NS

from crownwatch_ui.appearance import Appearance, LIGHT, tint
from crownwatch_ui.detail_widgets import OutlinedButton


def selected_property(widget, name):
    return widget.tk.call(str(widget), "cget", "-" + name)


def test_dark_and_light_preserve_old_preference_and_widget_content(ui_root):
    top = tk.Toplevel(ui_root)
    prefs = {"ui_hdr": True, "ui_sdr_theme": "future"}
    owner = NS(
        _load_user_preferences=lambda: dict(prefs), _save_user_preferences=prefs.update
    )
    skin = Appearance(top, owner, prefs)
    assert skin.mode == skin.ordinary.get() == "dark"
    label = tk.Label(top, text="Text", bg="#10162a", fg="#e8ebf3")
    label.pack()
    skin.ordinary.set("light")
    skin.set_ordinary()
    assert prefs == {"ui_hdr": True, "ui_sdr_theme": "light"}
    assert skin.mode == "light" and selected_property(label, "background") == "#fdfdfe"
    skin.ordinary.set("dark")
    skin.set_ordinary()
    assert skin.mode == "dark"
    assert selected_property(label, "background") == "#10162a"
    assert label.cget("text") == "Text"
    top.destroy()


def test_original_command_variable_content_and_rim_survive_palette_change(ui_root):
    top = tk.Toplevel(ui_root)
    owner = NS()
    calls = []
    button = OutlinedButton(
        top,
        text="Crownwatch",
        bg="#1b2440",
        fg="#60a5fa",
        highlightbackground="#27304a",
        command=lambda: calls.append(1),
    )
    button.pack()
    text = tk.StringVar(top, value="Window state")
    value = tk.Label(top, textvariable=text, bg="#10162a", fg="#e8ebf3")
    value.pack()
    command = str(button.cget("command"))
    skin = Appearance(top, owner, {"ui_sdr_theme": "light"})
    skin.apply_saved()
    assert button.cget("fg") == "#60a5fa"
    assert selected_property(button, "foreground") == tint(LIGHT, "#60a5fa", "ink")
    button.invoke()
    assert calls == [1] and str(value.cget("textvariable")) == str(text)
    button.configure(bg="#223b54", text="Updated")
    assert button.cget("bg") == "#223b54"
    assert button._rim.itemcget(button._rim_shape, "fill") == tint(
        LIGHT, "#223b54", "surface"
    )
    skin.ordinary.set("dark")
    skin.apply_saved()
    assert selected_property(button, "background") == "#223b54"
    assert str(button.cget("command")) == command and button.cget("text") == "Updated"
    assert button._rim.itemcget(button._rim_shape, "fill") == "#223b54"
    top.destroy()


def test_theme_keeps_other_top_levels_and_game_picture_canvases_untouched(ui_root):
    top = tk.Toplevel(ui_root)
    hud = tk.Toplevel(top, bg="#0a0f1c")
    preview = tk.Canvas(top, bg="#0a0f1c")
    preview._desktop_keep_art = True
    preview.pack()
    item = preview.create_rectangle(2, 2, 18, 18, fill="#1b2440")
    palette = Appearance(top, NS(), {"ui_sdr_theme": "light"})
    palette.apply_saved()
    assert hud.cget("bg") == preview.cget("bg") == "#0a0f1c"
    assert preview.itemcget(item, "fill") == "#1b2440"
    assert preview not in palette.paint and hud not in palette.paint
    top.destroy()


def test_new_modal_dropdown_gets_its_own_palette_and_restores_style(ui_root):
    top = tk.Toplevel(ui_root)
    skin = Appearance(top, NS(), {"ui_sdr_theme": "light"})
    skin.apply_saved()
    sub = tk.Toplevel(top)
    skin.register(sub)
    style = ttk.Style(top)
    style.configure(
        "CrownwatchTest.TCombobox", fieldbackground="#1b2440", foreground="#e8ebf3"
    )
    value = tk.StringVar(sub, value="One")
    choice = ttk.Combobox(
        sub,
        values=("One", "Two"),
        textvariable=value,
        state="readonly",
        style="CrownwatchTest.TCombobox",
    )
    choice.pack()
    sub.update()
    assert str(choice.cget("style")) == "CrownwatchLight.CrownwatchTest.TCombobox"
    assert style.lookup(choice.cget("style"), "fieldbackground") == "#f1f5fa"
    choice.current(1)
    assert value.get() == "Two"
    skin.ordinary.set("dark")
    skin.apply_saved()
    assert str(choice.cget("style")) == "CrownwatchTest.TCombobox"
    assert value.get() == "Two"
    top.destroy()

