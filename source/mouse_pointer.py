"""Lifetime of the opt-in, click-through game cursor sprite."""
import logging
from pathlib import Path

from hud_compositor import load_native


class PixelMousePointer:
    def __init__(self, root):
        self.root = root
        self.game = self.handle = self.backend = None
        self.input_windows = None
        root.bind('<Destroy>', self._destroyed, add='+')

    def configure(self, enabled, game):
        wanted = game if enabled else None
        if not wanted:
            self.hide()
            return
        if wanted == self.game:
            return
        self.hide()
        self.game = wanted
        try:
            if self.backend is None:
                self.backend = load_native(Path(__file__).resolve().with_name('hud_compositor.dll'))
            self.handle = self.backend.HudPointerCreate(wanted)
            if not self.handle:
                raise OSError('Could not start the pointer window')
        except (AttributeError, OSError) as error:
            logging.getLogger('KingdomTrainer').warning('[PIXEL_POINTER] %s', error)

    def set_input(self, panel, surface):
        windows=panel,surface
        if self.handle and windows!=self.input_windows:
            self.backend.HudPointerSetInput(self.handle,*windows)
            self.input_windows=windows

    def hide(self):
        if self.handle:
            self.backend.HudPointerDestroy(self.handle)
            self.handle = None
        self.game = None
        self.input_windows = None

    def _destroyed(self, event):
        if event.widget is self.root:
            self.hide()
