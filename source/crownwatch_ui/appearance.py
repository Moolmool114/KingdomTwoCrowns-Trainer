"""A palette scoped to Crownwatch's software windows and native widgets."""

from colorsys import hls_to_rgb, rgb_to_hls
from functools import lru_cache
import tkinter as tk
from tkinter import ttk
import weakref

DARK, LIGHT = "dark", "light"

# The pale exterior is slightly warm. Control faces stay white, and text uses
# darker versions of the original semantic colours.
SURFACES = {
    LIGHT: {
        "#0b0f19": "#f2f4f7",
        "#10162a": "#fdfdfe",
        "#0a0f1c": "#e9edf3",
        "#1b2440": "#f1f5fa",
        "#151827": "#fcfcfd",
        "#2d261c": "#f8ecd3",
        "#27304a": "#cad5e1",
        "#364867": "#a3b6ce",
        "#111b2a": "#e9edf5",
    },
}
ALIASES = {"bg": "background", "fg": "foreground", "bd": "borderwidth"}
COLOR_ROLES = {
    "background": "surface",
    "activebackground": "surface",
    "readonlybackground": "surface",
    "disabledbackground": "surface",
    "selectbackground": "surface",
    "selectcolor": "surface",
    "troughcolor": "surface",
    "fieldbackground": "surface",
    "highlightbackground": "edge",
    "highlightcolor": "accent",
    "bordercolor": "edge",
    "lightcolor": "edge",
    "darkcolor": "edge",
    "arrowcolor": "ink",
    "foreground": "ink",
    "activeforeground": "ink",
    "disabledforeground": "ink",
    "selectforeground": "ink",
    "insertbackground": "ink",
}


def relative_luminance(rgb):
    linear = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb)
    return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


def hexadecimal(rgb):
    return "#" + "".join(f"{round(channel * 255):02x}" for channel in rgb)


@lru_cache(maxsize=768)
def tint(mode, color, role):
    """Map the existing visual roles while respecting accent hue and contrast."""
    if mode == DARK or len(color) != 7 or color[0] != "#":
        return color
    try:
        rgb = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    except ValueError:
        return color
    hue, lightness, saturation = rgb_to_hls(*rgb)
    measured = relative_luminance(rgb)
    if role in ("ink", "accent"):
        if saturation < 0.24:
            level = 0.18 if lightness >= 0.84 or lightness < 0.28 else 0.36
            return hexadecimal(hls_to_rgb(0.60, level, 0.23))
        level = min(0.39, max(0.26, lightness * 0.63))
        ink = hls_to_rgb(hue, level, min(0.83, saturation))
        # Keep foreground legible on the tinted white control faces.
        while relative_luminance(ink) > 0.137:
            level -= 0.02
            ink = hls_to_rgb(hue, level, min(0.83, saturation))
        return hexadecimal(ink)
    exact = SURFACES[mode].get(color)
    if exact is not None:
        return exact
    if measured > 0.28 and saturation > 0.38:
        if role == "edge":
            return tint(mode, color, "accent")
        # Indicator bars and saturated strokes still signal the same state.
        return color
    if role == "edge":
        return hexadecimal(
            hls_to_rgb(
                hue, min(0.85, 0.81 + lightness * 0.11), min(0.36, saturation)
            )
        )
    if measured > 0.62:
        return color
    return hexadecimal(
        hls_to_rgb(hue, max(0.88, 0.993 - lightness * 0.25), min(0.34, saturation))
    )


class Appearance:
    """Recolour software chrome in place. Widget identity and input stay native."""

    def __init__(self, root, owner, preferences):
        self.root, self.owner = root, owner
        saved = preferences.get("ui_sdr_theme", DARK)
        self.ordinary = tk.StringVar(root, value=LIGHT if saved == LIGHT else DARK)
        self.mode = DARK
        self.windows = weakref.WeakKeyDictionary()
        self.paint = weakref.WeakKeyDictionary()
        self.styles = set()
        self.register(root)

    def colour(self, value, role):
        color = str(value).lower()
        if not color or self.mode == DARK:
            return value
        if not color.startswith("#"):
            try:
                color = hexadecimal(
                    channel / 65535 for channel in self.root.winfo_rgb(color)
                )
            except tk.TclError:
                return value
        return tint(self.mode, color, role)

    def register(self, top):
        if top in self.windows:
            return
        self.windows[top] = None
        top.bind("<Destroy>", self._destroyed, add="+")
        if self.mode != DARK:
            self.windows[top] = top.bind("<Map>", self._mapped, add="+")
            self._visit(top)

    def _destroyed(self, event):
        if event.widget in self.windows:
            self.windows.pop(event.widget, None)

    def _mapped(self, event):
        widget = event.widget
        if self.mode != DARK and not getattr(widget, "_desktop_keep_art", False):
            if widget.winfo_exists() and (
                not isinstance(widget, tk.Toplevel) or widget in self.windows
            ):
                self._apply(widget)

    def set_ordinary(self):
        requested = LIGHT if self.ordinary.get() == LIGHT else DARK
        if self.ordinary.get() != requested:
            self.ordinary.set(requested)
        prefs = self.owner._load_user_preferences()
        prefs["ui_sdr_theme"] = requested
        self.owner._save_user_preferences(prefs)
        self.apply_saved()

    def apply_saved(self):
        mode = self.ordinary.get()
        if mode == self.mode:
            return
        self.mode = mode
        if mode == DARK:
            for widget, record in tuple(self.paint.items()):
                self._restore(widget, record)
            self.paint.clear()
        for top, binding in tuple(self.windows.items()):
            if mode == DARK and binding:
                top.unbind("<Map>", binding)
                self.windows[top] = None
            elif mode != DARK:
                if binding is None:
                    self.windows[top] = top.bind("<Map>", self._mapped, add="+")
                self._visit(top)

    def _visit(self, widget):
        if not widget.winfo_exists() or (
            isinstance(widget, tk.Toplevel) and widget not in self.windows
        ):
            return
        if getattr(widget, "_desktop_keep_art", False):
            return
        self._apply(widget)
        for child in widget.winfo_children():
            self._visit(child)

    @staticmethod
    def _call(ref, saved, method, *args, **options):
        widget = ref()
        bound = saved.get(method)
        if bound:
            return bound(*args, **options)
        return getattr(type(widget), method)(widget, *args, **options)

    def _apply(self, widget):
        record = self.paint.get(widget)
        if record is None:
            record = self.paint[widget] = self._wrap(widget)
        if record.get("mode") == self.mode:
            return
        record["mode"] = self.mode
        options = record["options"]
        if options:
            widget.configure(**options)
        for item, fields in tuple(record["items"].items()):
            if widget.type(item):
                widget.itemconfigure(item, **fields)
            else:
                record["items"].pop(item, None)
        if isinstance(widget, ttk.Widget):
            self._themed_style(widget, record)
    def _wrap(self, widget):
        keys = set(widget.keys())
        options = {key: widget.cget(key) for key in COLOR_ROLES.keys() & keys}
        ref = weakref.ref(widget)
        names = ["configure", "config", "cget"]
        if isinstance(widget, tk.Canvas):
            names.extend(("itemconfigure", "itemconfig", "_create", "delete"))
        saved = {key: widget.__dict__.get(key) for key in names}
        record = {"options": options, "methods": saved, "items": {}}
        if isinstance(widget, ttk.Widget) and "style" in keys:
            record["style"] = widget.cget("style")

        def configure(cnf=None, **changes):
            if isinstance(cnf, dict):
                changes = {**cnf, **changes}
                cnf = None
            base_style = changes.pop("style", None) if "style" in record else None
            for key, value in tuple(changes.items()):
                canonical = ALIASES.get(key, key)
                if canonical in options:
                    options[canonical] = value
                    changes[key] = self.colour(value, COLOR_ROLES[canonical])
            result = self._call(ref, saved, "configure", cnf, **changes)
            if base_style is not None:
                record["style"] = base_style
                self._themed_style(ref(), record)
            return result

        def cget(option):
            key = ALIASES.get(option, option)
            return (
                options[key]
                if key in options
                else self._call(ref, saved, "cget", option)
            )

        widget.configure = widget.config = configure
        widget.cget = cget
        if isinstance(widget, tk.Canvas):
            self._wrap_canvas(widget, ref, record)
        return record

    def _wrap_canvas(self, widget, ref, record):
        saved, items = record["methods"], record["items"]

        def item_colours(kind, values):
            roles = {
                "fill": "ink"
                if kind == "text"
                else "accent"
                if kind == "line"
                else "surface",
                "outline": "edge",
            }
            return {
                key: self.colour(value, roles[key]) if key in roles else value
                for key, value in values.items()
            }

        def itemconfigure(tag, cnf=None, **changes):
            if isinstance(cnf, dict):
                changes = {**cnf, **changes}
                cnf = None
            original = {
                key: value
                for key, value in changes.items()
                if key in ("fill", "outline")
            }
            if original:
                canvas = ref()
                for item in canvas.find_withtag(tag):
                    items.setdefault(item, {}).update(original)
                    self._call(
                        ref,
                        saved,
                        "itemconfigure",
                        item,
                        cnf,
                        **item_colours(canvas.type(item), changes),
                    )
                return None
            result = self._call(ref, saved, "itemconfigure", tag, cnf, **changes)
            return result

        def create(kind, args, options):
            item = self._call(
                ref, saved, "_create", kind, args, item_colours(kind, options)
            )
            fields = {
                key: options[key] for key in ("fill", "outline") if key in options
            }
            if fields:
                items[item] = fields
            return item

        def delete(*tags):
            canvas = ref()
            for tag in tags:
                for item in canvas.find_withtag(tag):
                    items.pop(item, None)
            return self._call(ref, saved, "delete", *tags)

        for item in widget.find_all():
            available = self._call(ref, saved, "itemconfigure", item)
            if available and ("fill" in available or "outline" in available):
                items[item] = {
                    option: widget.itemcget(item, option)
                    for option in ("fill", "outline")
                    if option in available
                }
        widget.itemconfigure = widget.itemconfig = itemconfigure
        widget._create = create
        widget.delete = delete

    def _themed_style(self, widget, record):
        if "style" not in record:
            return
        base = str(record["style"] or widget.winfo_class())
        if not record["style"] and isinstance(widget, ttk.Scrollbar):
            base = str(widget.cget("orient")).title() + "." + base
        style = ttk.Style(self.root)
        target = f"Crownwatch{self.mode.title()}.{base}"
        if target not in self.styles:
            for suffix in ("", ".Heading", ".Tab"):
                original = base + suffix
                defaults = style.configure(original) or {}
                attributes = style.map(original) or {}
                colors = {
                    key: self.colour(value, COLOR_ROLES[key])
                    for key, value in defaults.items()
                    if key in COLOR_ROLES
                }
                states = {
                    key: [
                        (*entry[:-1], self.colour(entry[-1], COLOR_ROLES[key]))
                        for entry in entries
                    ]
                    for key, entries in attributes.items()
                    if key in COLOR_ROLES
                }
                if colors:
                    style.configure(target + suffix, **colors)
                if states:
                    style.map(target + suffix, **states)
            self.styles.add(target)
        self._call(weakref.ref(widget), record["methods"], "configure", style=target)

    def _restore(self, widget, record):
        for name, previous in record["methods"].items():
            if previous is None:
                widget.__dict__.pop(name, None)
            else:
                setattr(widget, name, previous)
        if not widget.winfo_exists():
            return
        for item, fields in record["items"].items():
            if widget.type(item):
                widget.itemconfigure(item, **fields)
        options = record["options"]
        if "style" in record:
            options = {**options, "style": record["style"]}
        if options:
            widget.configure(**options)
