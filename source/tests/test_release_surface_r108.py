"""Keep shipped controls present and routed through the real desktop widgets."""
from collections import Counter
import inspect
from pathlib import Path
import json
import threading
import tkinter as tk

from test_split_hud import m

HUD_SWITCHES = {
    'boss_hud_enabled': 'toggle_master_hud',
    'boss_bar_enabled': 'toggle_boss_bar',
    'boss_radar_enabled': 'toggle_boss_radar',
    'greed_bar_enabled': 'toggle_greed_bar',
    'citizen_bar_enabled': 'toggle_citizen_bar',
    'structure_bar_enabled': 'toggle_structure_bar',
    'stamina_bar_enabled': 'toggle_stamina_bar',
    'stats_hud_enabled': 'toggle_stats_hud',
    'merge_bars_enabled': 'toggle_merge_bars',
    'map_master_enabled': 'toggle_map_master',
    'minimap_enabled': 'toggle_navigation_hud',
    'clock_enabled': 'toggle_navigation_hud',
}


def widgets(parent):
    for widget in parent.winfo_children():
        yield widget
        yield from widgets(widget)


def callback_names(callback, seen=None):
    function = getattr(callback, '__func__', callback)
    if not hasattr(function, '__code__'):
        return set()
    if seen is None:seen = set()
    if id(function) in seen:return set()
    seen.add(id(function))
    names = {function.__name__, *function.__code__.co_names}
    for child in (*inspect.getclosurevars(function).nonlocals.values(), *(function.__defaults__ or ())):
        names.update(callback_names(child, seen))
    return names


def test_required_features_settings_and_workshop_controls_reach_their_handlers(monkeypatch, isolated_gui_root):
    fixtures = Path(__file__).with_name('fixtures')
    expected = json.loads((fixtures/'release_controls.json').read_text(encoding='utf-8'))
    baseline = json.loads((fixtures/'pre_ui_surface_r97.json').read_text(encoding='utf-8'))
    events = []
    registered = {}
    register = tk.Misc._register

    def remember_callback(widget, callback, *args, **kwargs):
        name = register(widget, callback, *args, **kwargs)
        registered[name] = callback
        return name

    def blocked(*args):
        raise AssertionError('The desktop control test must never attach to a game')

    def record(name):
        def call(self, *args):
            events.append((name, args))
        call.__name__ = name
        return call

    monkeypatch.setattr(tk.Misc, '_register', remember_callback)
    monkeypatch.setattr(threading.Thread, 'start', lambda self: None)
    monkeypatch.setattr(m.ProcessHooker, 'attach', blocked)
    monkeypatch.setattr(m, 'memory_allowed', lambda app: True)
    commands = {'action_execute_devtool_cmd', 'workshop_action'}
    speeds = {'set_monarch_speed', 'set_npc_speed'}
    for method in {'toggle_cheat', *commands, *speeds, *HUD_SWITCHES.values()}:
        monkeypatch.setattr(m.TrainerGUIBase, method, record(method))
    root = isolated_gui_root
    monkeypatch.setattr(root, '_crownwatch_agreement_checked', True, raising=False)
    callbacks = []
    monkeypatch.setattr(root, 'report_callback_exception', lambda error, value, trace: callbacks.append(value))
    original_after = root.after

    def interface_only(delay, callback=None, *args):
        origin = getattr(callback, '__module__', '')
        if origin.startswith('crownwatch_ui.') or origin == 'speed_controls':
            return original_after(delay, callback, *args)
        return None

    monkeypatch.setattr(root, 'after', interface_only)
    app = None
    try:
        app = m.TrainerGUI(root)
        app.running = False
        app._memory_workers_active = True
        app._crownwatch_ui.motion.set_enabled(False)
        for key in ('general', 'campaign', 'challenge', 'devtools'):
            app.switch_tab(key)
            root.update_idletasks()

        absent = set(expected['features']) - app.cheat_widgets.keys()
        assert not absent, ('missing feature controls', sorted(absent))
        assert set(baseline['features']) <= set(expected['features'])
        for key, handler in expected['features'].items():
            row = app.cheat_widgets[key]
            button = row['button']
            if handler == 'deprecated_disabled':
                assert button.cget('state') == 'disabled', key
                continue
            events.clear()
            button.configure(state='normal')
            button.invoke()
            assert events == [('toggle_cheat', (key,))], (key, events)

        absent = set(expected['workshop_switches']) - app._workshop_buttons.keys()
        assert not absent, ('missing workshop controls', sorted(absent))
        for code, minimum in expected['workshop_switches'].items():
            buttons = app._workshop_buttons[code]
            assert len(buttons) >= minimum, code
            for button in buttons:
                events.clear()
                button.configure(state='normal')
                button.invoke()
                assert len(events) == 1 and events[0][0] in ('action_execute_devtool_cmd', 'workshop_action')
                assert events[0][1][1] == code, (code, events)

        actions, presets = {}, {}
        for button in widgets(root):
            if not isinstance(button, tk.Button):
                continue
            routes = callback_names(registered.get(str(button.cget('command'))))
            if not routes & (commands | speeds):
                continue
            events.clear()
            state = button.cget('state')
            button.configure(state='normal')
            button.invoke()
            button.configure(state=state)
            assert len(events) == 1, (button.cget('text'), routes, events)
            handler, args = events[0]
            if handler in speeds:
                presets.setdefault(handler, Counter())[float(args[0])] += 1
            else:
                assert handler in commands and len(args) >= 2, (handler, args)
                actions.setdefault(str(args[1]), Counter())[handler] += 1
        for code, value in baseline['workshop'].items():
            assert actions.get(code, Counter()) >= Counter(value['routes']), (code, actions.get(code))
        assert presets == {route: Counter(baseline['speed_presets']) for route in speeds}

        known = {str(value): name for name, value in vars(app).items() if isinstance(value, tk.Variable)}
        for name in ('advisor_vars', '_campaign_vars', 'minimap_categories'):
            known.update({str(value): name + '.' + key for key, value in getattr(app, name, {}).items()})
        bindings = {}
        for widget in widgets(root):
            if isinstance(widget, (tk.Checkbutton, tk.Radiobutton, tk.Menubutton)):
                option = 'textvariable' if isinstance(widget, tk.Menubutton) else 'variable'
                name = known.get(str(widget.cget(option)))
                if name:
                    bindings[name] = widget
        missing = (set(expected['settings']) | set(baseline['settings'])) - bindings.keys()
        assert not missing, ('missing settings', sorted(missing))
        for name, handler in HUD_SWITCHES.items():
            toggle = bindings[name]
            var = getattr(app, name)
            old = var.get()
            events.clear()
            toggle.invoke()
            assert var.get() != old, name
            toggle.invoke()
            assert var.get() == old and events == [(handler, ()), (handler, ())], (name, events)

        # Check the actual production page, not an isolated copy of the
        # workshop builders. R145 shipped with these builders left unwired.
        from workshop_play import ACTIONS
        for code, action in ACTIONS.items():
            controls = [w for w in widgets(app.devtool_sections[action.section]) if isinstance(w, tk.Button)
                        and w.cget('text') == action.title]
            target, = controls
            assert 'native_play_action' in callback_names(registered.get(str(target.cget('command')))), code
        assert not getattr(app, '_selfcheck_launcher', None)
        monkeypatch.setattr(root, '_crownwatch_can_debug', True, raising=False)
        monkeypatch.setattr(root, '_crownwatch_author_debug', True, raising=False)
        app.sync_author_selfcheck()
        assert app._selfcheck_launcher.winfo_manager() == 'pack'
        assert app._selfcheck_launcher.winfo_toplevel() is root
        root._crownwatch_author_debug = False
        app.sync_author_selfcheck()
        assert not app._selfcheck_launcher.winfo_manager()
        assert not callbacks
        assert not app.hooker.h_process
    finally:
        if app is not None:
            app.running = False
            app.overlay.close()
            app.mouse_pointer.hide()
            app._workshop_executor.shutdown(wait=False,cancel_futures=True)
            app.shutdown_standalone_runtime()
            app.hooker.detach()
