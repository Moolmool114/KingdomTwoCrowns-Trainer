"""Gold click-through cursor for the game, including the HUD's actual input regions."""
import ctypes as C
from ctypes import wintypes as W
import logging
from math import ceil, floor
from pathlib import Path

from hud_compositor import input_frame, load_native


def hud_targets(frame, map_enabled):
    """Only map input is already in full-game coordinates on split screens."""
    boxes = []
    def add(rect, x=0, y=0):
        if rect:
            a, b, c, d = rect[:4]
            boxes.append((ceil(x+a), ceil(y+b), floor(x+c), floor(y+d)))

    main = frame.canvas
    if map_enabled:
        area = getattr(main, '_map_gesture_area', None)
        add(area)
        # Expanded group rows, search and enemy details can extend outside the map.
        for attr in ('_map_hitboxes', '_map_details'):
            for row in getattr(main, attr, ()):
                if not area or row[0]<area[0] or row[1]<area[1] or row[2]>area[2] or row[3]>area[3]:
                    add(row)
    battle = blessings = garrison = False
    for canvas in (main, *getattr(frame, '_split_canvases', {}).values()):
        if canvas is None:
            continue
        x, y, *_ = getattr(canvas, '_viewport_geometry', (0, 0))
        if map_enabled:
            add(getattr(canvas, '_map_folded_bounds', None), x, y)
        for attr in ('_campaign_battle_hit', '_garrison_card_hit'):
            hit = getattr(canvas, attr, None)
            if hit:
                add(hit['bounds'], x, y)
                battle |= attr == '_campaign_battle_hit'
                garrison |= attr == '_garrison_card_hit'
        buff = getattr(canvas, '_campaign_blessings_hit', None)
        if buff:
            add(buff, x, y)
            blessings = True
        for row in getattr(canvas, '_construction_list_hits', ()):
            add(row, x, y)
    return tuple(boxes), battle, blessings, garrison


class PixelMousePointer:
    def __init__(self, root):
        self.root = root
        self.game = self.handle = self.backend = self.publish = None
        self.inputs = self.targets = self.cached = None
        root.bind('<Destroy>', self._destroyed, add='+')

    def sync(self, owner, *, hud=True):
        rect = getattr(owner, '_hud_window_state', None)
        if not rect or not rect[0]:
            self.hide()
            return
        game, overlay = rect[0], owner.overlay
        permanent = owner.cheat_states.get('mouse_pointer', False)
        prompt = getattr(owner, '_wallet_prompt', None)
        wallet = prompt.top.winfo_id() if prompt and prompt.rect else None
        explicit = bool(wallet)
        panel = surface = launcher = None
        boxes = ()
        if hud and overlay.hud_enabled and overlay.is_visible:
            frame = input_frame(overlay)
            enabled = overlay.minimap_enabled and owner._hud_options.get('minimap', False)
            if self.cached is None or frame is not self.cached[0] or enabled != self.cached[1]:
                data = hud_targets(frame, enabled)
                # Native frames are immutable. Compatibility canvases are reused in place.
                self.cached = (frame, enabled, data) if frame is not overlay else None
            else:
                data = self.cached[2]
            boxes, battle, blessings, garrison = data
            if enabled:
                search = getattr(owner, '_map_search_hotspot', None)
                surface = search.window_for(game) if search else None
                panel = getattr(owner, '_advisor_search_hwnd', None)
                popup = getattr(overlay, 'map_popup', None)
                explicit |= bool(panel or getattr(owner, '_map_dragging', False) or
                                 (popup and getattr(frame, 'map_popup_bounds', popup.get('_bounds'))))
            explicit |= bool((battle and (getattr(overlay, 'campaign_battle', None) or {}).get('expanded'))
                             or (blessings and getattr(overlay, 'campaign_blessings_expanded', False))
                             or (garrison and getattr(overlay, 'garrison_card', None)))
            button = getattr(owner, 'hud_launcher', None)
            if button and button.shown:
                launcher = button.hwnd
        else:
            self.cached = None
        self.configure(permanent, game, temporary=explicit, panel=panel, surface=surface,
                       launcher=launcher, wallet=wallet, boxes=boxes)

    def configure(self, enabled, game, *, temporary=False, panel=None, surface=None,
                  launcher=None, wallet=None, boxes=()):
        explicit = bool(enabled or temporary)
        if not game or not (explicit or boxes or surface or launcher):
            self.hide()
            return
        if game != self.game:
            self.hide()
            self.game = game
            try:
                if self.backend is None:
                    self.backend = load_native(Path(__file__).resolve().with_name('hud_compositor.dll'))
                    self.publish = getattr(self.backend, 'HudPointerSetTargets', None)
                    if self.publish:
                        self.publish.argtypes = (C.c_void_p, W.BOOL, W.HWND, W.HWND, C.POINTER(W.RECT), C.c_uint)
                        self.publish.restype = W.BOOL
            except (AttributeError, OSError) as error:
                logging.getLogger('KingdomTrainer').warning('[PIXEL_POINTER] %s', error)
                return
        if self.backend is None:
            return
        if not self.publish and not enabled:  # previous optional presenter
            self.hide()
            return
        if not self.handle:
            self.handle = self.backend.HudPointerCreate(game)
            if not self.handle:
                logging.getLogger('KingdomTrainer').warning('[PIXEL_POINTER] Could not start the pointer window')
                return
        self.set_input(panel, surface)
        targets = explicit, launcher, wallet, boxes
        if self.publish and targets != self.targets:
            values = (W.RECT * len(boxes))(*(W.RECT(*bounds) for bounds in boxes))
            if not self.publish(self.handle, explicit, launcher, wallet, values, len(values)):
                self.hide()
                return
            self.targets = targets

    def set_input(self, panel, surface):
        inputs = panel, surface
        if self.handle and inputs != self.inputs:
            self.backend.HudPointerSetInput(self.handle, *inputs)
            self.inputs = inputs

    def hide(self):
        if self.handle:
            self.backend.HudPointerDestroy(self.handle)
            self.handle = None
        self.game = self.inputs = self.targets = self.cached = None

    def _destroyed(self, event):
        if event.widget is self.root:
            self.hide()
