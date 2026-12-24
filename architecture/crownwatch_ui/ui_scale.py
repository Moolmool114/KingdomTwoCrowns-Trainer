"""Event-driven software magnification. Never changes Tk/global DPI or game HUD."""
import cwmodel as tk
from cwmodel import font as tkfont
from PIL import Image
import cwmodel as ImageTk

VALUES = (80, 90, 100, 110, 125, 150, 175, 200)


def scale_for_width(width):
    """Client width in CSS pixels. The WebView reports it after a resize settles."""
    from bisect import bisect_right
    return VALUES[bisect_right((720,800,900,1000,1200,1400,1640),width)]


class UIScale:
    def __init__(self, ui, value=100):
        self.ui = ui
        self.value = value if type(value) is int and value in VALUES else 100
        self.auto = False
        self.client_width = 0
        self.fonts = {}
        self.photos = {}
        self.busy = False
        self._set_factors()

    def _set_factors(self):
        # Large type stays readable without giving icons and chrome the same growth.
        self.ui.window._software_text_scale_factor = self.value / 100
        self.ui.window._software_scale_factor = min(self.value, 125) / 100

    def fit(self, width):
        self.client_width = width
        if self.auto:
            self._apply_value(scale_for_width(width))

    def set(self, value):
        auto = value in ('自动', 'auto')
        if auto:
            value = scale_for_width(self.client_width or self.ui.window.winfo_width())
        else:
            try:
                value = int(str(value).rstrip('%'))
            except ValueError:
                return
        if value not in VALUES or (auto == self.auto and value == self.value):
            return
        self.auto = auto
        self._apply_value(value)
        preferences = self.ui.owner._load_user_preferences()
        preferences['ui_scale_auto'] = auto
        if not auto:
            preferences['ui_scale'] = value
        self.ui.owner._save_user_preferences(preferences)

    def _apply_value(self, value):
        if value == self.value:
            return
        self.value = value
        self._set_factors()
        self.photos.clear()
        self.ui.art.bitmaps.clear()
        self.ui.motion.settle()
        self.apply()
        for child in self.ui.window.winfo_children():
            if isinstance(child,tk.Toplevel) and hasattr(child,'_crownwatch_workspace'):self.apply(child)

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
