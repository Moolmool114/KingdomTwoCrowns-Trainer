"""Route a selected controller through the keyboard actions and through Tk focus."""
from time import monotonic
import cwmodel as tk
from cwmodel import ttk

from gamepad_shortcuts import (BUTTONS, MENU_BUTTONS, STICK_MOVE, STICK_NEUTRAL,
                              Edges, XInput, build_catalog, normalize, pair)
from shortcut_deck import shortcut_target
from standalone_runtime import post_ui
from win32_bindings import window_client_rect


APP_BUTTONS = {BUTTONS[name]: key for name, key in (
    ('↑', 'Up'), ('↓', 'Down'), ('←', 'Left'), ('→', 'Right'), ('A', 'Return'), ('B', 'Escape'),
    ('LB', 'PreviousFocus'), ('RB', 'NextFocus'),
)}
INVOKABLE = (tk.Button, tk.Checkbutton, tk.Radiobutton, ttk.Button, ttk.Checkbutton, ttk.Radiobutton)
NAVIGABLE = {'Listbox', 'Treeview', 'Scale', 'TScale', 'Scrollbar', 'TScrollbar', 'Spinbox', 'TSpinbox', 'TCombobox'}
KEY_PREFIX = {0: '', 1: 'Shift-', 4: 'Control-'}


def focused_widget(root, api, hwnd):
    try:
        widget = root.focus_get()
        if widget is None:
            widget = next((top for top in (root, *root.winfo_children())
                           if isinstance(top, (tk.Tk, tk.Toplevel)) and top.winfo_viewable()
                           and api.GetAncestor(top.winfo_id(), 2) == hwnd), None)
        if widget is None or not widget.winfo_viewable():return None
        top = widget.winfo_toplevel()
        if api.GetAncestor(top.winfo_id(), 2) != hwnd:
            return None
        grab = root.grab_current()
        return widget if grab is None or grab.winfo_toplevel() == top else None
    except (tk.TclError, KeyError):
        return None


def has_binding(widget, keysym, state):
    if widget is None:
        return False
    sequence = '<' + KEY_PREFIX[state] + keysym + '>'
    tags = (str(widget), str(widget.winfo_toplevel()))
    if any(widget.tk.call('bind', tag, sequence) for tag in tags if tag in widget.bindtags()):
        return True
    return keysym in ('Home', 'End') and widget.winfo_class() in NAVIGABLE and bool(
        widget.bind_class(widget.winfo_class(), sequence))


def app_key(widget, keysym, state=0, *, navigation=False):
    """Reuse the active widget's bindings without generating operating system input."""
    if widget is None:
        return False
    if has_binding(widget, keysym, state):
        if widget.focus_get() is None:
            widget.focus_set()
        widget.event_generate('<KeyPress>', keysym=keysym, state=state)
        return True
    if not navigation:
        return False
    if keysym == 'Return' and isinstance(widget, INVOKABLE):
        widget.invoke()
        return True
    if keysym in ('Up', 'Down', 'Left', 'Right') and widget.winfo_class() in NAVIGABLE:
        widget.event_generate('<KeyPress>', keysym=keysym)
        return True
    if keysym in ('Up', 'Down', 'Left', 'Right', 'NextFocus', 'PreviousFocus'):
        target = widget.tk_focusPrev() if keysym in ('Up', 'Left', 'PreviousFocus') else widget.tk_focusNext()
        if target is not None:
            target.focus_set()
            return True
    return False


class ControllerShortcuts:
    def __init__(self, owner, cheats, speeds, prefs):
        self.owner = owner
        self.cheats = cheats
        self.speeds = speeds
        self.catalogue = build_catalog(cheats, speeds, owner._radial_config['hotkey'])
        self.configuration = self._prepare(prefs.get('controller_shortcuts'))
        self.hardware = None
        self.status = '等待手柄' if self.preferences['enabled'] else '已关闭'
        self.context = None
        self.api = None
        self.generation = 0
        self.due = 0.
        self.edges = Edges()
        self.mode = self.last_mode = None
        self.view_generation = 0
        self.wheel_selection = None
        self.menu = None
        self.editor_hwnd = None
        self.capture_request = self.captured_pair = None
        self._capture_seen = None
        self._capture_armed = False
        self.pending_navigation = None
        self.repeat_direction = None
        self.repeat_due = 0.

    @property
    def preferences(self):
        return self.configuration[0]

    def _prepare(self, raw):
        config = normalize(raw, self.catalogue)
        return config, {pair(*names): key for key, names in config['bindings'].items()}, object()

    def save(self, raw):
        configuration = self._prepare(raw)
        prefs = self.owner._load_user_preferences()
        prefs['controller_shortcuts'] = configuration[0]
        if self.owner._save_user_preferences(prefs) is False:
            return False
        if self.preferences['slot'] != configuration[0]['slot'] or not self.preferences['enabled']:
            self.status = '等待手柄'
        self.configuration = configuration
        if not self.preferences['enabled']:
            self.status = '已关闭'
        self.dismiss()
        return True

    def wheel_key_changed(self):
        self.catalogue = build_catalog(self.cheats, self.speeds, self.owner._radial_config['hotkey'])

    def _invalidate(self):
        self.edges.reset()
        self.pending_navigation = None
        self.repeat_direction = None
        self.generation += 1
        if self.mode:
            post_ui(self.owner, self.dismiss, priority=True, latest='controller_dismiss')

    def poll(self, api, hwnd, app_focus, game_focus, reserved=False):
        """Run on the existing shortcut worker. Closed and inactive paths stay idle."""
        config, routes, revision = self.configuration
        if not config['enabled']:
            if self.context is not None:
                self.context = None
                self._invalidate()
            return False
        if self.mode == 'wheel' and not self.owner._radial_pad_open:
            self.mode = None
        self.api = api
        active = not (reserved or getattr(self.owner, '_native_closing', False))
        route = ('game' if game_focus else 'app' if app_focus else None) if active else None
        context = (hwnd, route, self.owner._radial_context(), revision) if route and hwnd else None
        if self.context != context:
            self.context = context
            self._invalidate()
            self.due = 0.
            if hwnd != self.editor_hwnd:
                self.capture_request = None
        if context is None:
            return False
        now = monotonic()
        if now < self.due:
            return bool(self.mode)
        if self.hardware is None:
            self.hardware = XInput()
        sample = self.hardware.sample(config['slot'])
        if sample is None:
            if self.status == '手柄已连接':
                self._invalidate()
            self.status = '等待手柄' if self.hardware.read is not None else '系统未提供 XInput'
            self.due = now + .55
            return False
        self.status = '手柄已连接'
        self.due = now + .012
        capturing = self.capture_request
        if capturing is not None:
            if hwnd == self.editor_hwnd:
                self._record(sample.buttons, capturing)
                return False
            self.capture_request = None
        if self.last_mode != self.mode:
            self.last_mode = self.mode
            self.edges.reset()
            self.pending_navigation = None
            self.repeat_direction = None
        pressed, turn = self.edges.read(sample)
        if self.mode:
            event = None
            if pressed in (BUTTONS['LS'], MENU_BUTTONS):
                event = ('close', None)
            elif pressed == BUTTONS['RS']:
                selected = self.menu.selection if self.mode == 'menu' else self.wheel_selection
                event = ('activate', selected)
            elif self.mode == 'menu':
                direction = self.menu_direction(sample, turn, now)
                if direction is not None:
                    event = ('move', direction)
            elif self.mode == 'wheel' and self.edges.armed:
                from radial_model import hit_slot
                slot = hit_slot(sample.x, -sample.y, 15500, 48000)
                if slot is not None and slot != getattr(self, '_last_wheel_slot', None):
                    self._last_wheel_slot = slot
                    event = ('wheel_slot', slot)
            if event:
                self._post(context, event)
            return True
        if pressed.bit_count() > 1:
            self.pending_navigation = None
        editing = hwnd == self.editor_hwnd
        if pressed == MENU_BUTTONS and not editing:
            self._post(context, ('open', None))
        elif pressed in routes and not editing:
            self._post(context, ('shortcut', routes[pressed]))
        elif pressed in APP_BUTTONS and route == 'app':
            if not editing and any(mask & pressed for mask in routes):
                self.pending_navigation = (APP_BUTTONS[pressed], now + .13)
            else:
                self._post(context, ('navigation', APP_BUTTONS[pressed]))
        if self.pending_navigation is not None:
            key, due = self.pending_navigation
            if now >= due or not sample.buttons:
                self.pending_navigation = None
                self._post(context, ('navigation', key))
        return False

    def menu_direction(self, sample, turn, now):
        x, y = sample.x, sample.y
        extent = max(abs(x), abs(y))
        if extent <= STICK_NEUTRAL:
            self.repeat_direction = None
        direction = ((1 if x > 0 else -1), 0) if abs(x) > abs(y) else (0, 1 if y > 0 else -1)
        if turn:
            self.repeat_direction, self.repeat_due = direction, now + .34
            return direction
        if extent >= STICK_MOVE and direction == self.repeat_direction and now >= self.repeat_due:
            self.repeat_due = now + .15
            return direction
        return None

    def _record(self, buttons, request):
        if request is not self._capture_seen:
            self._capture_seen = request
            self._capture_armed = False
            self.edges.reset()
            self.pending_navigation = None
        if buttons == 0:
            self._capture_armed = True
        elif self._capture_armed and buttons.bit_count() == 2:
            self.captured_pair = (request, tuple(name for name, bit in BUTTONS.items() if buttons & bit))
            self._capture_armed = False

    def _post(self, context, event):
        generation, window = self.generation, self.view_generation
        latest = 'controller_stick' if event[0] in ('wheel_slot', 'move') else None
        post_ui(self.owner, lambda: self._deliver(context, generation, window, event), priority=True, latest=latest)

    def _deliver(self, context, generation, view, event):
        window, route, scene, revision = context
        if (self.context != context or generation != self.generation or self.configuration[2] is not revision
                or not self.owner.running or getattr(self.owner, '_native_closing', False)
                or self.owner._radial_context() != scene or self.api.GetForegroundWindow() != window):
            return
        kind, value = event
        if kind in ('close', 'activate', 'move', 'wheel_slot') and view != self.view_generation:
            return
        if kind == 'close':
            self.dismiss()
        elif kind == 'open' and self.mode is None:
            self.open_menu(context)
        elif kind == 'shortcut' and self.mode is None:
            action = self.catalogue[value]
            if not self.unavailable(action, context):
                self.run(action, context)
        elif kind == 'navigation' and route == 'app' and self.mode is None:
            if getattr(self.owner, '_web_shell_window', (None,))[0] == window:
                self.owner._web_key(value, 0)
            else:
                app_key(focused_widget(self.owner.root, self.api, window), value, navigation=True)
        elif self.mode == 'menu':
            if kind == 'move':
                self.menu.move(*value)
            elif kind == 'activate' and value == self.menu.selection:
                action = self.menu.selection
                reason = self.unavailable(action, context)
                if reason:
                    self.menu.show_reason(reason)
                else:
                    self.dismiss()
                    self.run(action, context)
        elif self.mode == 'wheel':
            if kind == 'wheel_slot':
                self.owner._radial_key_select(value, 'controller')
                self.wheel_selection = self.owner._radial_window.canvas.selected
            elif kind == 'activate' and value is not None and value == self.wheel_selection and self.owner._radial_pad_open:
                self.owner._radial_commit()
                self.dismiss()

    def unavailable(self, action, context):
        owner = self.owner
        window, route, _, _ = context
        scope = action.scope
        if scope == 'app':
            if route == 'app' and getattr(owner, '_web_shell_window', (None,))[0] == window:
                return '' if action.key in owner._web_commands else '当前窗口没有此操作'
            widget = focused_widget(owner.root, self.api, window) if route == 'app' else None
            return '' if has_binding(widget, *action.value) else '当前窗口没有此操作'
        if scope == 'either':
            return ''
        if not owner.hooker.h_process:
            return '请先连接游戏'
        if scope in ('game', 'island') and route != 'game':
            return '请先回到游戏窗口'
        typing = '_web_typing' if getattr(owner, '_web_shell_window', (None,))[0] == window else '_basic_typing'
        if route == 'app' and getattr(owner, typing, False):
            return '请先退出正在编辑的输入框'
        if scope == 'island' and (not getattr(owner, '_protected_scene_was_ready', False)
                                  or getattr(owner, '_advisor_input_owned', False)):
            return '请先进入可操控岛屿'
        if scope == 'pointer' and route != 'game' and not getattr(owner, '_advisor_pointer_override', False):
            return '请先回到游戏窗口'
        if action.key == 'wheel' and not owner._radial_ready():
            return '请开启轮盘并进入可操控岛屿'
        if action.key.startswith('pan_') and not (owner.overlay.hud_enabled and owner.overlay.minimap_enabled):
            return '请先显示小地图'
        return ''

    def run(self, action, context):
        owner = self.owner
        key, value = action.key, action.value
        if key.startswith('cheat.'):
            target = shortcut_target(value, owner.current_theme)
            if context[1] == 'game' and target in ('treasury_link', 'wallet_capacity'):
                owner.toggle_cheat(target, diagnostic_origin='game_shortcut')
            else:
                owner.toggle_cheat(target)
        elif key.startswith('monarch.'):
            owner.set_monarch_speed(value, play_beep=True)
        elif key.startswith('npc.'):
            owner.set_npc_speed(value, play_beep=True)
        elif key.startswith('zoom_'):
            owner._map_zoom_shortcut(value)
        elif key.startswith('pan_'):
            owner.pan_minimap(value)
        elif key == 'hud':
            owner.toggle_master_hud_hotkey()
        elif key == 'deck':
            owner.toggle_hotkey_deck()
        elif key == 'advisor':
            owner.queue_advisor_action('details')
        elif key == 'downgrade':
            owner.downgrade_nearby()
        elif key == 'diagnostics':
            owner.open_diagnostics_window(None)
        elif key == 'rights':
            owner.open_rights_protection_toolbox()
        elif key == 'wheel':
            owner._radial_dispatch('controller', 'controller', context[2])
            if owner._radial_pad_open:
                self._last_wheel_slot = None
                self.wheel_selection = None
                self.view_generation += 1
                self.mode = 'wheel'
        elif action.scope == 'app':
            if getattr(owner, '_web_shell_window', (None,))[0] == context[0]:
                owner._web_key(*value)
            else:
                app_key(focused_widget(owner.root, self.api, context[0]), *value)

    def open_menu(self, context):
        rect = window_client_rect(self.api, context[0])
        if rect is None:
            return
        from crownwatch_ui.controller_controls import ControllerMenu
        if self.menu is None:
            self.menu = ControllerMenu(self.owner.root, self.api)
        if context[1] == 'app':
            actions = sorted((action for action in self.catalogue.values() if action.scope not in ('game', 'island')),
                             key=lambda action: (action.group != '软件工具', action.scope != 'app'))
        else:
            actions = (action for action in self.catalogue.values() if action.scope != 'app')
        if self.menu.show(rect, actions, self.preferences['bindings'], lambda action: self.unavailable(action, context)):
            self.view_generation += 1
            self.mode = 'menu'

    def dismiss(self):
        if self.mode == 'wheel' and self.owner._radial_pad_open:
            self.owner.close_radial()
        elif self.menu is not None:
            self.menu.hide()
        self.view_generation += 1
        self.wheel_selection = None
        self.mode = None
