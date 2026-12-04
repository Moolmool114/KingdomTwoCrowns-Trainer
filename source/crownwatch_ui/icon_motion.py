"""Event-driven icon playback on the review's existing Tk timer."""
import tkinter as tk

from PIL import Image, ImageTk

from .detail_widgets import ease_in_out
from .icon_choreography import gesture, rhythm
from .sprite_art import resolve_mark


SELECT_MS = 1120
DESELECT_MS = 560
TAP_MS = 560
FRAME_MS = 16
MAX_ACTIVE_ICONS = 8


def attach_icon(widget, mark, accent, extent=None):
    """Bind the existing artwork to a state or a one-shot action."""
    photo = widget._review_art
    name = mark if mark in ('ring', 'badge', 'arrow') else resolve_mark(mark)
    icon = IconMotion(widget, name, accent, extent or photo.width(), photo)
    widget._review_icon = icon
    return icon


class IconMotion:
    def __init__(self, widget, name, accent, extent, photo):
        self.widget = widget
        self.motion = widget._root()._review_motion
        self.key = ('icon', widget)
        self.name = name
        self.accent = accent
        self._scale_extent = extent
        self.extent = max(1, round(extent * getattr(widget._root(), '_software_scale_factor', 1.)))
        self.rest = self.shown = photo
        self.selection = None
        self.buffer = self.frame = self.phase = None
        self.widget.bind('<Unmap>', self._hide, add='+')
        self.widget.bind('<Destroy>', self._destroy, add='+')

    def _visible(self):
        widget = self.widget
        if widget.cget('state') == 'disabled' or not widget.winfo_viewable():
            return False
        left, top = widget.winfo_rootx(), widget.winfo_rooty()
        right, bottom = left + widget.winfo_width(), top + widget.winfo_height()
        viewport = widget._root()._review_viewport
        parent = widget.master
        while parent is not None:
            presentation = getattr(widget._root(),'_crownwatch_ui',None)
            page = getattr(parent,'_crownwatch_page',None)
            if presentation is not None and page is not None:
                if page is not presentation.page:
                    return False
            if parent is viewport or isinstance(parent, (tk.Canvas, tk.Tk, tk.Toplevel)):
                x, y = parent.winfo_rootx(), parent.winfo_rooty()
                if right <= x or left >= x + parent.winfo_width() or bottom <= y or top >= y + parent.winfo_height():
                    return False
                if isinstance(parent, (tk.Tk, tk.Toplevel)):
                    break
            parent = parent.master
        return True

    def _show(self, photo):
        if self.shown is not photo and self.widget.winfo_exists():
            # Every frame has the dimensions of the original art, including the keycap.
            tk.Widget.configure(self.widget, image=photo)
            self.shown = photo

    def _finish(self):
        self._show(self.rest)
        self.buffer = self.frame = self.phase = None

    def _hide(self, event):
        if event.widget == self.widget:
            self.motion.cancel(self.key)
            self._finish()

    def _destroy(self, event):
        if event.widget == self.widget:
            self.motion.cancel(self.key)
            self.buffer = self.frame = self.phase = None
            self.shown = self.rest

    def select(self, selected, photo=None, *, animate=True, duration=None):
        ui = getattr(self.widget._root(), '_crownwatch_ui', None)
        scaler = getattr(ui, 'scaler', None)
        target = self.rest if photo is None else scaler.scale_photo(self.widget, photo) if scaler else photo
        if ui is not None:
            animate = animate and ui.ready and not getattr(ui.owner, '_memory_restore_active', False)
        before = self.selection
        self.selection = selected
        if before is not None and before != selected and animate:
            default = (TAP_MS if self.name == 'ring' else SELECT_MS) if selected else DESELECT_MS
            self._play(target, 'on' if selected else 'off', default if duration is None else duration)
        elif before != selected or self.rest is not target or not animate:
            self.rest = target
            if not animate or before != selected or self.key not in self.motion.tracks:
                self.motion.cancel(self.key)
                self._finish()

    def tap(self):
        self._play(self.rest, 'tap', TAP_MS)

    def _play(self, target, mode, duration):
        previous = self.rest
        self.rest = target
        self.motion.cancel(self.key)
        if not self._visible() or not self.motion.can_start():
            self._finish()
            return
        active = [key for key in self.motion.tracks if isinstance(key, tuple) and key[0] == 'icon']
        if len(active) >= MAX_ACTIVE_ICONS:
            self.motion.cancel(active[0], finish=True)
        previous_pixels = getattr(previous, '_software_pixels', None)
        if previous_pixels is None:
            previous_pixels = ImageTk.getimage(previous)
        origin = self.frame if self.frame is not None else previous_pixels
        settled = getattr(target, '_software_pixels', None)
        if settled is None:
            settled = ImageTk.getimage(target)
        front = previous_pixels if mode == 'off' else settled
        area = (0, 0, min(front.width, self.extent), front.height)
        sprite = front.crop(area)
        bounds = sprite.getbbox()
        if not bounds:
            self._finish()
            return
        start_phase = self.phase or 0.
        laps = 2. if mode == 'on' and duration == SELECT_MS and self.name != 'ring' else 1.
        if self.name == 'radar' and mode == 'off':
            # Reverse from the last visible bearing and finish at the home bearing.
            start_phase %= 1.
            laps = -(start_phase if start_phase >= .45 else 1. + start_phase)
        else:
            start_phase = 0.
        count = round(duration / FRAME_MS)
        last = -1

        def paint(progress):
            nonlocal last
            index = min(count - 1, round(progress * count))
            if progress >= 1. or index == last:
                return
            last = index
            t = index / count
            distance, velocity = rhythm(t)
            self.phase = start_phase + laps * distance
            if not index:
                pixels = origin
            else:
                mark = gesture(sprite, bounds, self.name, self.accent, mode, t, self.phase, velocity)
                pixels = settled.copy()
                pixels.paste(mark, area[:2])
                intro = .060 if self.name == 'radar' else .105
                outro = .20 if mode == 'off' else .085
                if t < intro:
                    pixels = Image.blend(origin, pixels, ease_in_out(t / intro))
                elif t > 1 - outro:
                    pixels = Image.blend(pixels, settled, ease_in_out((t - 1 + outro) / outro))
            if self.buffer is None:
                self.buffer = ImageTk.PhotoImage(pixels, master=self.widget)
                self._show(self.buffer)
            else:
                self.buffer.paste(pixels)
            self.frame = pixels

        self.motion.animate(self.key, duration, paint, self._finish, curve=lambda t: t)
