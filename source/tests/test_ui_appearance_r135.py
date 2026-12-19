"""The alternate desktop palettes preserve existing controls and game previews."""

import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace as NS

from crownwatch_ui.appearance import (
    Appearance,
    DARK,
    LIGHT,
    SYSTEM,
    SURFACES,
    normalize_theme,
    relative_luminance,
    resolve_theme,
    tint,
)
from crownwatch_ui.detail_widgets import OutlinedButton


def selected_property(widget, name):
    return widget.tk.call(str(widget), "cget", "-" + name)


def contrast(first, second):
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


def hex_luminance(color):
    rgb = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    return relative_luminance(rgb)


def test_light_theme_uses_warm_low_glare_paper_and_distinct_surface_tiers():
    surfaces = SURFACES[LIGHT]
    # Structural surfaces are warm (more red, then green, then blue).
    for source in (
        "#0b0f19",
        "#10162a",
        "#0a0f1c",
        "#1b2440",
        "#151827",
        "#2d261c",
        "#27304a",
        "#364867",
        "#111b2a",
    ):
        red, green, blue = (int(surfaces[source][index : index + 2], 16) for index in (1, 3, 5))
        assert red > green > blue
    background = hex_luminance(surfaces["#0b0f19"])
    panel = hex_luminance(surfaces["#10162a"])
    inset = hex_luminance(surfaces["#0a0f1c"])
    assert panel > background > inset
    # The old conversion produced near-white panels (about 0.90 / 0.98).
    # The refined paper remains clearly separated without that glare.
    assert background < 0.78 and panel < 0.90
    assert panel - inset > 0.10


def test_light_theme_semantic_inks_and_secondary_tiers_remain_legible():
    backgrounds = (
        "#e8dfd0",  # exterior
        "#f6efe2",  # panel
        "#e2d6c2",  # inset well
        "#ece2cf",  # control face
        "#f3ead9",  # masthead
        "#efdcae",  # gold-tinted badge
    )
    foregrounds = (
        "#e8ebf3",
        "#93a0bb",
        "#7d8aaa",
        "#f0b429",
        "#2fbf8a",
        "#e5566b",
        "#60a5fa",
        "#38bdf8",
        "#3b82f6",
        "#a78bfa",
        "#ef6073",
        "#f59e0b",
        "#2dd4bf",
        "#22b07d",
        "#ebc686",
    )
    for foreground in foregrounds:
        mapped = tint(LIGHT, foreground, "ink")
        assert all(
            contrast(hex_luminance(mapped), hex_luminance(background)) >= 4.5
            for background in backgrounds
        ), (foreground, mapped)


def test_dark_and_light_preserve_old_preference_and_widget_content(ui_root):
    top = tk.Toplevel(ui_root)
    prefs = {"ui_hdr": True, "ui_sdr_theme": "dark"}
    owner = NS(
        _load_user_preferences=lambda: dict(prefs), _save_user_preferences=prefs.update
    )
    skin = Appearance(top, owner, prefs, system_theme=lambda: LIGHT)
    assert skin.mode == skin.ordinary.get() == "dark"
    label = tk.Label(top, text="Text", bg="#10162a", fg="#e8ebf3")
    label.pack()
    skin.ordinary.set("light")
    skin.set_ordinary()
    assert prefs == {"ui_hdr": True, "ui_sdr_theme": "light"}
    assert skin.mode == "light" and selected_property(label, "background") == "#f6efe2"
    skin.ordinary.set("dark")
    skin.set_ordinary()
    assert skin.mode == "dark"
    assert selected_property(label, "background") == "#10162a"
    assert label.cget("text") == "Text"
    top.destroy()


def test_fresh_preferences_default_to_follow_system(ui_root):
    top = tk.Toplevel(ui_root)
    preferences = {}
    skin = Appearance(top, NS(), preferences, system_theme=lambda: LIGHT)
    assert skin.ordinary.get() == SYSTEM
    assert preferences == {}
    skin.apply_saved()
    assert skin.mode == LIGHT
    top.destroy()


def test_saved_explicit_theme_wins_over_system_setting(ui_root):
    for saved, system in ((DARK, LIGHT), (LIGHT, DARK)):
        top = tk.Toplevel(ui_root)
        skin = Appearance(
            top, NS(), {"ui_sdr_theme": saved}, system_theme=lambda value=system: value
        )
        assert skin.ordinary.get() == saved
        skin.apply_saved()
        assert skin.mode == saved
        top.destroy()


def test_resolve_theme_normalizes_missing_unknown_and_system_values():
    for unknown in (None, "", "future", 3):
        assert normalize_theme(unknown) == SYSTEM
        assert resolve_theme(unknown, lambda: DARK) == DARK
        assert resolve_theme(unknown, lambda: LIGHT) == LIGHT
    assert resolve_theme(DARK, lambda: LIGHT) == DARK
    assert resolve_theme(LIGHT, lambda: DARK) == LIGHT


def test_follow_system_persists_choice_and_tracks_live_windows_theme(ui_root):
    top = tk.Toplevel(ui_root)
    preferences = {"ui_hdr": True}
    current = {"theme": DARK}
    owner = NS(
        _load_user_preferences=lambda: dict(preferences),
        _save_user_preferences=preferences.update,
    )
    skin = Appearance(
        top, owner, preferences, system_theme=lambda: current["theme"]
    )
    label = tk.Label(top, text="Text", bg="#10162a", fg="#e8ebf3")
    label.pack()
    skin.apply_saved()
    assert skin.mode == DARK and selected_property(label, "background") == "#10162a"
    assert skin._system_job is not None

    current["theme"] = LIGHT
    skin._poll_system()
    assert skin.mode == LIGHT and selected_property(label, "background") == "#f6efe2"
    assert preferences == {"ui_hdr": True}
    assert skin._system_job is not None

    skin.ordinary.set("dark")
    skin.set_ordinary()
    assert preferences["ui_sdr_theme"] == DARK
    assert skin.mode == DARK and selected_property(label, "background") == "#10162a"
    assert skin._system_job is None

    skin.ordinary.set(LIGHT)
    skin.set_ordinary()
    assert preferences["ui_sdr_theme"] == LIGHT and skin.mode == LIGHT
    assert selected_property(label, "background") == "#f6efe2"

    skin.ordinary.set(SYSTEM)
    skin.set_ordinary()
    assert preferences["ui_sdr_theme"] == SYSTEM and skin.mode == LIGHT
    assert skin._system_job is not None
    top.destroy()


def test_relaunch_restores_follow_system_choice(ui_root):
    current = {"theme": DARK}
    top = tk.Toplevel(ui_root)
    first = Appearance(
        top, NS(), {"ui_sdr_theme": SYSTEM}, system_theme=lambda: current["theme"]
    )
    first.apply_saved()
    assert first.mode == DARK
    top.destroy()

    current["theme"] = LIGHT
    second_top = tk.Toplevel(ui_root)
    second = Appearance(
        second_top,
        NS(),
        {"ui_sdr_theme": SYSTEM},
        system_theme=lambda: current["theme"],
    )
    second.apply_saved()
    assert second.ordinary.get() == SYSTEM and second.mode == LIGHT
    second_top.destroy()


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
    assert style.lookup(choice.cget("style"), "fieldbackground") == "#ece2cf"
    choice.current(1)
    assert value.get() == "Two"
    skin.ordinary.set("dark")
    skin.apply_saved()
    assert str(choice.cget("style")) == "CrownwatchTest.TCombobox"
    assert value.get() == "Two"
    top.destroy()
