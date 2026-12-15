"""Event-driven software magnification. Never changes Tk/global DPI or game HUD."""
import logging
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image, ImageTk

VALUES = (80, 90, 100, 110, 125, 150, 175, 200)
AUTO_LABEL = '自动'
_AUTO_ALIASES = {AUTO_LABEL, '自动（随窗口）', 'auto'}
LOGGER = logging.getLogger('KingdomTrainer')


def auto_scale_for_width(width):
    """Choose a supported type scale from the main window's client width.

    The 1040px default width keeps the 125% scale the user already selected;
    dragging the border wider steps the type up, and narrowing it steps back.
    """
    try:
        width = int(width)
    except (TypeError, ValueError):
        return 100
    for threshold, value in ((1640, 200), (1400, 175), (1200, 150), (1000, 125),
                             (900, 110), (800, 100), (720, 90)):
        if width >= threshold:
            return value
    return 80


class UIScale:
    def __init__(self, ui, value=100, auto=False):
        self.ui = ui
        self.auto = bool(auto)
        self.value = value if type(value) is int and value in VALUES else 100
        self.fonts = {}
        self.photos = {}
        self.busy = False
        self._auto_job = None
        self._set_factors()
        self._bind_auto()

    def _set_factors(self):
        # Large type stays readable without giving icons and chrome the same growth.
        self.ui.window._software_text_scale_factor = self.value / 100
        self.ui.window._software_scale_factor = min(self.value, 125) / 100

    def _bind_auto(self):
        window = getattr(self.ui, 'window', None)
        if window is None:
            return
        try:
            window.bind('<Configure>', self._auto_configured, add='+')
            window.after(120, self._auto_initial)
        except tk.TclError:
            pass

    def _auto_initial(self):
        if self.auto:
            self._schedule_auto(0)

    def _auto_configured(self, event):
        if self.auto and event.widget is self.ui.window and event.width >= 200:
            self._schedule_auto()

    def _schedule_auto(self, delay=140):
        window = getattr(self.ui, 'window', None)
        if window is None or not self.auto:
            return
        try:
            if self._auto_job is not None:
                window.after_cancel(self._auto_job)
            self._auto_job = window.after(delay, self._auto_tick)
        except tk.TclError:
            self._auto_job = None

    def _auto_tick(self):
        self._auto_job = None
        if not self.auto:
            return
        if not getattr(self.ui, 'ready', True):
            self._schedule_auto(160)
            return
        window = self.ui.window
        try:
            if not window.winfo_exists():
                return
            from .resize_native import pointer_down
            down = pointer_down()
        except (tk.TclError, ImportError, AttributeError):
            down = False
        # Commit one readable scale after the border drag, not in the middle of it.
        if down or self.busy:
            self._schedule_auto(110)
            return
        self.auto_fit()

    def auto_fit(self, width=None):
        if not self.auto or not getattr(self.ui, 'ready', True):
            return
        window = getattr(self.ui, 'window', None)
        if window is None:
            return
        try:
            width = window.winfo_width() if width is None else width
            if width is None or int(width) < 200:
                return
            target = auto_scale_for_width(int(width))
        except (tk.TclError, TypeError, ValueError):
            return
        if target == self.value:
            return
        LOGGER.info('[UI_SCALE_AUTO] width=%s scale=%s', int(width), target)
        self._apply_value(target)

    def _apply_value(self, value):
        self.value = value
        self._set_factors()
        self.photos.clear()
        self.ui.art.bitmaps.clear()
        self.ui.motion.settle()
        self.apply()
        for child in self.ui.window.winfo_children():
            if isinstance(child,tk.Toplevel) and hasattr(child,'_crownwatch_workspace'):self.apply(child)

    def set(self, value):
        text = str(value).strip()
        if text in _AUTO_ALIASES:
            self.auto = True
            self.auto_fit()
            self._schedule_auto(0)
            preferences = self.ui.owner._load_user_preferences()
            preferences['ui_scale_auto'] = True
            self.ui.owner._save_user_preferences(preferences)
            return
        try:
            value = int(text.rstrip('%'))
        except ValueError:
            return
        if value not in VALUES:
            return
        was_auto = self.auto
        if value == self.value and not was_auto:
            return
        self.auto = False
        if value != self.value:
            self._apply_value(value)
        preferences = self.ui.owner._load_user_preferences()
        preferences['ui_scale'] = value
        preferences['ui_scale_auto'] = False
        self.ui.owner._save_user_preferences(preferences)

    def scale_photo(self, widget, photo):
        factor = self.ui.window._software_scale_factor
        if getattr(photo,'_software_factor',1.) == factor:
            return photo
        key = str(photo), factor
        if key not in self.photos:
            source = getattr(photo, '_software_base_pixels', None)
            if source is None:
                source = ImageTk.getimage(photo)
            size = max(1,round(source.width*factor)), max(1,round(source.height*factor))
            pixels = source.resize(size, Image.Resampling.NEAREST)
            scaled = ImageTk.PhotoImage(pixels, master=widget)
            scaled._software_base_pixels = source
            scaled._software_pixels = pixels
            scaled._software_factor = factor
            self.photos[key] = scaled
            if len(self.photos)>320:
                self.photos.pop(next(iter(self.photos)))
        return self.photos[key]

    def apply(self, top=None):
        if self.busy:return
        top = top or self.ui.window
        if not top.winfo_exists():return
        if top is not self.ui.window and (not hasattr(top, '_crownwatch_workspace') or
                isinstance(top, tk.Toplevel) and top.overrideredirect()):return
        if self.value == 100 and not getattr(top, '_software_scaled_once', False):return
        top._software_scaled_once = True
        self.busy = True
        factor = self.ui.window._software_scale_factor
        text_factor = self.ui.window._software_text_scale_factor
        try:
            def visit(widget, inherited_factor):
                if isinstance(widget, tk.Toplevel):return
                size_factor = min(inherited_factor, getattr(widget, '_software_text_scale_limit', inherited_factor))
                keys = widget.keys()
                if not hasattr(widget, '_software_scale_base'):
                    base = {}
                    if 'font' in keys:
                        try:
                            raw = widget.cget('font')
                            spec = tkfont.Font(widget, raw).actual()
                            parts = widget.tk.splitlist(raw)
                            if len(parts)>1 and str(parts[1]).lstrip('-').isdigit():
                                spec['size'] = int(parts[1])
                            else:
                                spec['size'] = int(widget.tk.call('font','configure',raw,'-size'))
                            base['font'] = spec
                        except tk.TclError:pass
                    for name in ('padx', 'pady'):
                        if name in keys:
                            try:base[name] = widget.winfo_pixels(widget.cget(name))
                            except tk.TclError:pass
                    widget._software_scale_base = base
                base = widget._software_scale_base
                options = {}
                if 'font' in base:
                    spec = dict(base['font'])
                    # Work in the original font's units; Tk's shared scaling is unchanged.
                    spec['size'] = round(spec['size'] * size_factor) or -1
                    key = tuple(sorted(spec.items()))
                    if key not in self.fonts:self.fonts[key] = tkfont.Font(widget, **spec)
                    widget._software_scale_font = self.fonts[key]
                    options['font'] = widget._software_scale_font
                    if len(self.fonts)>128:self.fonts.pop(next(iter(self.fonts)))
                for name in ('padx', 'pady'):
                    if name in base:options[name] = round(base[name]*factor)
                if options:widget.configure(**options)
                icon = getattr(widget, '_review_icon', None)
                photo = icon.rest if icon is not None else getattr(widget, '_review_art', None)
                if photo is not None and 'image' in keys:
                    scaled = self.scale_photo(widget, photo)
                    widget.configure(image=scaled)
                    if icon is not None:
                        icon.extent = max(1,round(icon._scale_extent*factor))
                        icon.rest = icon.shown = scaled
                    else:
                        widget._review_art = scaled
                if hasattr(widget, 'last_layout'):widget.last_layout=None
                for child in widget.winfo_children():visit(child, size_factor)
                refresh_layout = getattr(widget, 'request_text_layout', None)
                if refresh_layout is not None:
                    refresh_layout()
            for child in top.winfo_children():visit(child, text_factor)
            refresh_typography = getattr(top, '_software_refresh_typography', None)
            if refresh_typography:
                refresh_typography(text_factor)
            top.update_idletasks()
            if top is self.ui.window:
                self.ui._header_geometry=None
                self.ui.layout_header()
                for page in self.ui.pages.values():
                    for key in page.sections:
                        self.ui.fit_section(page, key)
                if self.ui.page is not None:self.ui.arrange_sections(self.ui.page)
                self.ui.queue_previews()
        finally:self.busy=False
