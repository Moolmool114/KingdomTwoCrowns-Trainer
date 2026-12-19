"""A palette scoped to Crownwatch's software windows and native widgets."""

from colorsys import hls_to_rgb, rgb_to_hls
from functools import lru_cache
import tkinter as tk
from tkinter import ttk
import weakref

DARK, LIGHT, SYSTEM = "dark", "light", "system"
THEME_CHOICES = (SYSTEM, DARK, LIGHT)
SYSTEM_POLL_MS = 1000


def normalize_theme(value):
    """Keep explicit appearances; treat a fresh or unknown value as auto."""
    return value if value in THEME_CHOICES else SYSTEM


def detect_system_theme():
    """Read the Windows app appearance; fall back to dark when unavailable."""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return LIGHT if int(value) else DARK
    except (ImportError, OSError, TypeError, ValueError):
        return DARK


def resolve_theme(value, detect=None):
    """Turn a saved selection (including auto) into the effective palette."""
    choice = normalize_theme(value)
    if choice != SYSTEM:
        return choice
    return LIGHT if (detect or detect_system_theme)() == LIGHT else DARK

# A separately tuned, low-glare paper palette. The exterior, cards and inset
# wells use distinct warm tones instead of a cold white conversion of the
# dark surfaces. Semantic accent hues and contrast are preserved below.
SURFACES = {
    LIGHT: {
        "#0b0f19": "#e8dfd0",
        "#10162a": "#f6efe2",
        "#0a0f1c": "#e2d6c2",
        "#1b2440": "#ece2cf",
        "#151827": "#f3ead9",
        "#2d261c": "#efdcae",
        "#27304a": "#c7b8a1",
        "#364867": "#93826c",
        "#111b2a": "#ebe1d0",
    },
}

# Warm paper from light ivory down to a deeper sand for less prominent dark
# surfaces. Anchors are ordinary RGB so hue contributions can be mixed without
# pushing the whole light UI back towards cold grey.
_WARM_PAPER = (
    (0.035, (244, 237, 224)),
    (0.085, (241, 232, 217)),
    (0.135, (237, 225, 208)),
    (0.185, (232, 217, 197)),
    (0.235, (226, 208, 185)),
    (0.300, (218, 199, 174)),
    (0.620, (197, 177, 151)),
)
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


def _paper_surface(hue, lightness, saturation):
    """Map a dark surface to warm paper, retaining restrained colour accents."""
    for (first_l, first_rgb), (last_l, last_rgb) in zip(_WARM_PAPER, _WARM_PAPER[1:]):
        if lightness <= last_l:
            amount = min(1.0, max(0.0, (lightness - first_l) / (last_l - first_l)))
            base = [
                (old + (new - old) * amount) / 255
                for old, new in zip(first_rgb, last_rgb)
            ]
            break
    else:
        base = [channel / 255 for channel in _WARM_PAPER[-1][1]]
    # Deep navy is this UI's structural colour, not an accent. Other hues keep
    # a faint pastel version so coloured panels still read apart from chrome.
    if saturation > 0.18 and not 0.55 <= hue <= 0.68:
        pastel = hls_to_rgb(hue, 0.83, min(0.30, saturation * 0.42))
        strength = min(0.20, (saturation - 0.18) * 0.32)
        base = [first * (1 - strength) + second * strength for first, second in zip(base, pastel)]
    return hexadecimal(base)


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
        if max(rgb) - min(rgb) < 0.30:
            # Warm charcoal tiers replace the old cool grey-blue inks.
            if lightness >= 0.84:
                return "#2e2924"
            if lightness < 0.28:
                return "#3f382f"
            return "#5b5247" if lightness >= 0.62 else "#62594d"
        level = min(0.38, max(0.26, lightness * 0.60))
        ink = hls_to_rgb(hue, level, min(0.88, saturation))
        # Keep semantic foregrounds legible on both ivory cards and sand wells.
        while relative_luminance(ink) > 0.105:
            level -= 0.02
            ink = hls_to_rgb(hue, level, min(0.88, saturation))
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
        # Dark blue structural outlines become warm stone, while actual colour
        # accents keep their own pastel rim.
        if 0.55 <= hue <= 0.68 and lightness < 0.36:
            return SURFACES[mode]["#27304a"]
        return hexadecimal(
            hls_to_rgb(
                hue, min(0.80, 0.70 + lightness * 0.10), min(0.36, saturation)
            )
        )
    if measured > 0.62:
        return color
    return _paper_surface(hue, lightness, saturation)


class Appearance:
    """Recolour software chrome in place. Widget identity and input stay native."""

    def __init__(self, root, owner, preferences, system_theme=None):
        self.root, self.owner = root, owner
        self._detect_system_theme = system_theme or detect_system_theme
        saved = normalize_theme(preferences.get("ui_sdr_theme", SYSTEM))
        self.ordinary = tk.StringVar(root, value=saved)
        self.mode = DARK
        self._system_job = None
        self._closed = False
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
        if event.widget is self.root or not self.windows:
            self._closed = True
            self._cancel_system_poll()

    def _mapped(self, event):
        widget = event.widget
        if self.mode != DARK and not getattr(widget, "_desktop_keep_art", False):
            if widget.winfo_exists() and (
                not isinstance(widget, tk.Toplevel) or widget in self.windows
            ):
                self._apply(widget)

    def set_ordinary(self):
        requested = normalize_theme(self.ordinary.get())
        if self.ordinary.get() != requested:
            self.ordinary.set(requested)
        prefs = self.owner._load_user_preferences()
        prefs["ui_sdr_theme"] = requested
        self.owner._save_user_preferences(prefs)
        self.apply_saved()

    def _cancel_system_poll(self):
        if self._system_job is not None:
            try:
                self.root.after_cancel(self._system_job)
            except tk.TclError:
                pass
            self._system_job = None

    def _schedule_system_poll(self):
        if self._closed or self._system_job is not None:
            return
        try:
            self._system_job = self.root.after(SYSTEM_POLL_MS, self._poll_system)
        except tk.TclError:
            self._closed = True

    def _poll_system(self):
        self._system_job = None
        if self._closed or normalize_theme(self.ordinary.get()) != SYSTEM:
            return
        self.apply_saved()

    def apply_saved(self):
        requested = normalize_theme(self.ordinary.get())
        if self.ordinary.get() != requested:
            self.ordinary.set(requested)
        mode = resolve_theme(requested, self._detect_system_theme)
        if requested == SYSTEM:
            self._schedule_system_poll()
        else:
            self._cancel_system_poll()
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
