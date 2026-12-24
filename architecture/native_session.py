"""Crownwatch Windows session for the WebView. Tk stays on this process's UI thread."""
from __future__ import annotations

import argparse
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
import tempfile
from threading import Thread
from time import perf_counter
import cwmodel as tk
from cwmodel import ttk
import traceback


WORKING = Path(__file__).resolve().parent

def load_app():
    import domain
    return domain


class Session:
    def __init__(self, root, wire, sample):
        self.root, self.wire, self.sample = root, wire, sample
        # About can be prebuilt by show_ready before ready() loads preferences.
        root._web_display = self
        self.app = None
        from native_view import NativeView
        self.view = NativeView(root=root)
        self.requests = SimpleQueue()
        self.window_opacity = {}
        self.disconnected = False
        self.closing = False
        self.started = False
        self.exposed = None
        self._capture_dialogs = True
        self.root.bind_all('<Map>', self.on_map, add='+')
        Thread(target=self.read, daemon=True, name='webui-requests').start()


    def ready(self, app):
        from native_view import NativeView
        self.app = app
        policy=app._load_user_preferences().get('v5_hud_policy','auto')
        self.hud_policy=policy if policy in ('compat','auto') else 'auto'
        self.detail=app._load_user_preferences().get('v5_detail',False) is True
        app.overlay._v5_policy=self.hud_policy
        app._web_dashboard_visible = self.dashboard_visible
        self.view = NativeView(app)
        self.started = True
        ui = app._crownwatch_ui
        prefs = app._load_user_preferences()
        self.eye_enabled = prefs.get('v5_eye_enabled') is True
        app.wallet_auto_transfer = prefs.get('v5_wallet_auto_transfer') is True
        warmth = prefs.get('v5_eye_strength')
        self.warmth = warmth if type(warmth) is int and 0 <= warmth <= 100 else 45
        ui.scaler.auto = prefs.get('ui_scale_auto') is True
        mode = prefs.get('v5_material', 'light' if ui.appearance.mode=='light' else 'classic')
        if self.sample:
            mode = 'light'
        self.set_material(mode if mode in ('system','light','classic','glass') else 'light', save=False)
        self.picker = {}
        # Keep the native controller out of the task switcher. Dialogs, overlays
        # and the game retain their normal Win32 window ownership.
        self.root.attributes('-toolwindow', True)
        self.root.attributes('-alpha', 0.)
        self.root.geometry('+0+0')
        self.root.bind('<Map>', self.hide_main, add='+')

    def dashboard_visible(self):
        desktop = getattr(self.root, '_web_desktop', None)
        return (self.started and not self.closing and not self.disconnected and self.top() is None
                and (not desktop or not desktop.user.IsIconic(desktop.main)))

    def hide_main(self, event):
        if event.widget is self.root and self.exposed is None:
            self.root.attributes('-alpha', 0.)

    def read(self):
        for line in iter(sys.stdin.buffer.raw.readline, b''):
            try:
                data = json.loads(line)
                if isinstance(data, dict):
                    self.requests.put(data)
                    self.root.tk.submit_input(self.dispatch)
            except (ValueError, UnicodeDecodeError):
                continue
        self.requests.put({'method': 'eof'})
        self.root.tk.submit_input(self.dispatch)

    def emit(self, request, response):
        if request is None or self.disconnected:
            return
        try:
            self.wire.write(json.dumps({'request': request, 'response': response}, ensure_ascii=True, allow_nan=False,
                                       separators=(',', ':')) + '\n')
            self.wire.flush()
        except (BrokenPipeError, OSError):
            self.disconnected = True

    def dispatch(self):
        message=self.requests.get_nowait()
        try:
            result=self.handle(message['method'],message.get('data') or {})
        except (KeyError,ValueError,tk.TclError,TypeError) as error:
            result={'error':str(error)}
        except Exception:
            traceback.print_exc(file=sys.stderr)
            result={'error':'Crownwatch 界面指令执行失败。'}
        self.emit(message.get('request'),result)

    def on_map(self, event):
        top = event.widget
        if (not isinstance(top, tk.Toplevel) or not top.title() or ((top.overrideredirect() or getattr(top,'_advisor_interactive',False)) and not getattr(top,'_web_tool',False)) or not self._capture_dialogs):
            return
        if self.app is None or top is not getattr(self.app.overlay, 'top', None):
            name = str(top)
            previous = self.window_opacity.pop(name, None)
            self.window_opacity[name] = previous or float(top.attributes('-alpha')) or 1.0
            top._web_exposed = False
            top.attributes('-alpha', 0.)
            editor = getattr(getattr(self.app,'_crownwatch_ui',None),'controller_settings',None)
            if editor and editor.top is top and hasattr(self.app,'_web_shell_window'):
                editor.hwnd = self.app._web_shell_window[0]
                editor.controller.editor_hwnd = editor.hwnd

    def top(self):
        for name in reversed(tuple(self.window_opacity)):
            try:
                top = self.root.nametowidget(name)
                if top.winfo_exists() and top.winfo_ismapped():
                    return top
            except (KeyError, tk.TclError):
                self.window_opacity.pop(name, None)
        return None

    def scope(self):
        game = self.app.hooker if self.app is not None else None
        return [getattr(game, name, 0) or 0 for name in (
            'pid', '_process_generation', '_scene_generation', '_feature_epoch')]

    @staticmethod
    def system_material(fallback='classic'):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return 'light' if winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] else 'classic'
        except OSError:
            return 'light' if fallback == 'light' else 'classic'

    def set_material(self, mode, *, save=True):
        ui = self.app._crownwatch_ui
        self.follow_system = mode == 'system'
        if self.follow_system:
            self.material = self.system_material(getattr(self,'material','classic'))
        else:
            self.material = mode
        ordinary = 'light' if self.material=='light' else 'dark'
        if ui.appearance.mode!=ordinary:
            ui.appearance.ordinary.set(ordinary)
            ui.appearance.apply_saved()
        if save:
            self.save_display(v5_material=mode, ui_sdr_theme=ordinary)

    def save_display(self, **fields):
        prefs = self.app._load_user_preferences()
        prefs.update(fields)
        self.app._save_user_preferences(prefs)

    def display_state(self):
        scale = self.app._crownwatch_ui.scaler
        return dict(material=self.material, follow_system=self.follow_system,
                    eye_enabled=self.eye_enabled, warmth=self.warmth, wallet_auto_transfer=self.app.wallet_auto_transfer,
                    opacity=round(self.app.window_opacity.get()), ui_scale=scale.value, scale_auto=scale.auto)

    def change_display(self, change):
        if not isinstance(change, dict) or len(change)!=1:
            return False
        key, value = next(iter(change.items()))
        if key=='material' and value in ('system','light','classic','glass'):
            self.set_material(value)
        elif key=='wallet_auto_transfer' and type(value) is bool:
            self.save_display(v5_wallet_auto_transfer=value)
            self.app.wallet_auto_transfer = value
        elif key=='eye_enabled' and type(value) is bool and self.material=='light':
            self.eye_enabled = value
            self.save_display(v5_eye_enabled=value)
        elif key=='warmth' and self.material=='light' and self.eye_enabled and type(value) is int and 0<=value<=100:
            self.warmth = value
            self.save_display(v5_eye_strength=value)
        elif key=='opacity' and type(value) is int and 35<=value<=100:
            self.app.window_opacity.set(value)
        elif key=='scale' and type(value) in (str,int) and value in ('auto',80,90,100,110,125,150,175,200):
            self.app._crownwatch_ui.scaler.set(value)
        else:
            return False
        return True

    def describe(self, previous):
        from ui_language import current_language, tr
        top = self.top()
        route_set = self.view.routes
        self.view.routes = {}
        try:
            data = self.snapshot(top, current_language(), tr)
        except Exception:
            self.view.routes = route_set
            raise
        encoded = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
        stamp = hashlib.sha256(encoded.encode('ascii')).hexdigest()[:16]
        return {'revision': stamp, 'view': data if stamp != previous else None}

    def snapshot(self, top, language, tr):
        # The isolated sample does not start the game's polling thread. Let a
        # completed local archive read update this open page without waiting for it.
        if (self.sample and top is not None and top is getattr(self.app,'_campaign_window',None)
                and self.app._campaign_future_kind=='load' and self.app._campaign_future.done()):
            self.app._campaign_drain()
            self.app._campaign_refresh()
        from v5_welcome import describe
        active = getattr(self.app, '_release_notice_window', None) if self.started else top
        welcome = describe(active) if active is not None and active.winfo_exists() else None
        if welcome:
            from domain import APP_DISPLAY_VERSION
            from v5_profiles import base
            child = (dict(id=str(top), title=top.title(), children=self.view.dialog(top))
                     if top is not None and top is not active else None)
            return dict(ready=False, language=language, sample=self.sample, scope=self.scope(),
                        version=APP_DISPLAY_VERSION, channel=base().name, welcome=welcome, dialog=child)
        data = dict(ready=self.started, language=language, sample=self.sample, scope=self.scope(),
                    dialog=dict(id=str(top), title=top.title(), children=self.view.dialog(top))
                    if top is not None else None)
        if top is not None:
            dlg = getattr(top, '_agreement_dialog', None)
            data['dialog']['agreement'] = bool(dlg and dlg.required and not dlg.read_end)
            data['dialog']['native'] = self.exposed == str(top)
            data['dialog']['workspace'] = hasattr(top,'_workspace_editor')
            title = top.title().removeprefix('Crownwatch · ').strip()
            # Native dialogs have ephemeral window IDs. Keep their presentation
            # independent of those IDs and of the user's language.
            pages = {'audio':'音效设置','memory':'功能记忆与切档保护','controller':'手柄快捷键',
                     'manual':'使用帮助','archive':'王国档案','diagnostics':'故障排查','about':'关于与更新',
                     'shortcuts':'快捷看板内容','workspace':'编辑布局','commands':'跨页指令','rights':'维权工具箱',
                     'wallet':'钱袋模式','staff':'营地管理与补员','mount':'饱食与技能','layout':'信息卡布局',
                     'gallery':'建筑卡预览','styles':'建筑信息卡样式',
                     'squads':'骑士小队','build':'造价与工匠','anchor':'岛屿落点'}
            kind = next((k for k,v in pages.items() if title in (v,tr(v))
                         or top.title()==tr('Crownwatch · '+v)),'tool')
            data['dialog']['kind']=kind
            if kind!='tool':
                for part in data['dialog']['children']:
                    self.view.describe_fields(part,title,kind,language)
        if not self.started:
            from domain import APP_DISPLAY_VERSION
            from v5_profiles import base
            data.update(version=APP_DISPLAY_VERSION,channel=base().name)
            return data
        from crownwatch_ui.layout import SECTIONS, TAB_LABELS, THEMES
        ui = self.app._crownwatch_ui
        tabs = [dict(id=key, label=tr(label)) for key, label in TAB_LABELS.items()]
        sections = []
        from presentation import preview_data
        config = ui.workspace.profile['pages'][ui.active]
        masks = self.app._workshop_masks
        locked = ui.active == 'devtools' and any(m.winfo_exists() for m in masks.get('workshop_ack', ()))
        intro = self.view.form(ui.page.intro)
        if locked:
            intro = [self.view.node(m) for m in masks['workshop_ack'] if m.winfo_exists()]
        else:
            for block in config['blocks']:
                key = block['id']
                row = ui.page.sections[key]
                if not row['visible']:
                    continue
                _, short, title, subtitle, accent, _ = next(item for item in SECTIONS[ui.active] if item[0] == key)
                form = None
                if row['opened']:
                    if ui.active == 'overlays' and key in ('hud', 'navigation', 'intelligence'):
                        ui.prepare_preview(key, actual=True)
                    form = self.view.form(row['panel'])
                sections.append(dict(id=key, label=tr(short), title=tr(title), description=tr(subtitle), accent=accent,
                                     lane=block["lane"], span=block["span"], open=row['opened'], children=form))
        if top:
            self.view.routes = {k:v for k,v in self.view.routes.items() if k.startswith(str(top)+'.')}
        app = self.app
        notice = self.view.label(app.log_label)
        if language=='en':
            notice=notice.replace('当前余额','Balance').replace('unitsCoins','coins').replace('unitsGems','gems')
        def active_info(key, widgets):
            tab = widgets['cheat']['tab']
            label = widgets['name_lbl']
            page = ui.pages.get(tab)
            section = next((name for name, row in page.sections.items()
                            if row['visible'] and str(label).startswith(str(row['panel']) + '.')), None) if page else None
            return dict(id=key, label=self.view.label(label), tab=tab, section=section)

        from v5_recovery import report
        from v5_profiles import base
        data['detail']=self.detail
        data.update(channel=base().name,hudPolicy=self.hud_policy,hudBackend=report(app.overlay,language))
        return dict(data, tabs=tabs, active=ui.active, sections=sections, version=ui.version,
                    status=self.view.label(app.status_text), notice=notice,
                    connected=bool(app.hooker.h_process and not self.sample), appearance=ui.appearance.mode,
                    effect=ui.motion_enabled.get(), pinned=app.ontop_enabled.get(),
                    sound=app.sound_enabled.get(), realm=app.current_theme,
                    realms=[dict(id=key, label=tr(label), accent=accent) for key, (label, accent) in THEMES.items()],
                    intro=intro, locked=bool(locked), integrity=app.integrity_ok,
                    library=bool(ui.easter_egg.unlocked),
                    preview=preview_data(ui) if ui.active=='overlays' else None,
                    **self.display_state(), wave=ui.wave_enabled.get(), quiet=ui.background_motion_quiet.get(),
                    speeds=[app.monarch_speed.get(), app.npc_speed.get()], columns=config['columns'],
                    enabled=[active_info(k,w)
                             for k,w in app.cheat_widgets.items() if app.cheat_states.get(k) and 'name_lbl' in w],
                    hud_on=app.boss_hud_enabled.get(), map_on=app.map_master_enabled.get(),
                    wheel_on=bool(app._radial_config.get('enabled')))

    def handle(self, method, data):
        if method == 'eof':
            self.disconnected = True
            if self.started:
                self._capture_dialogs = False
                # Unexpected shell exit must never leave an invisible prompt.
                self.root._web_controller = False
                self.root.attributes('-alpha', 1.)
                if self.sample:
                    self.root.destroy()
                else:
                    self.app.on_close()
            else:
                self.root.destroy()
            return {}
        if method=='editor_window' and self.started:
            desktop = getattr(self.root, '_web_desktop', None)
            hwnd = data.get('hwnd')
            if not desktop or not desktop.set_editor(self.app.overlay, hwnd):
                return {'accepted': False}
            self.app._web_shell_window = hwnd, desktop.pid
            self.app._web_typing = False
            editor = getattr(self.app._crownwatch_ui, 'controller_settings', None)
            if editor and editor.top is self.top() and self.top() is not None:
                editor.hwnd = editor.controller.editor_hwnd = hwnd
            return {'accepted': True}
        if method=='typing' and self.started and type(data.get('active')) is bool:
            self.app._web_typing=data['active']
            if isinstance(data.get('commands'),list):
                self.app._web_commands = frozenset(k for k in data['commands'] if isinstance(k,str) and k.startswith('ui.'))
            return {'accepted':True}
        if method == 'scrollbars':
            from v5_profiles import scrollbar_options
            return scrollbar_options(data)
        if method == 'welcome':
            from v5_welcome import handle, reopen
            if data.get('action') == 'replay':
                return reopen(self)
            return handle(self.top(), data)
        if method == 'state':
            if self.started and float(self.root.attributes('-alpha')) > 0.:
                self.root.attributes('-alpha', 0.)
            return self.describe(data.get('revision'))
        if method in ('read_end', 'original', 'dialog_close') and (not self.top() or str(self.top()) != data.get('id')):
            return {'accepted':False}
        if method == 'read_end':
            dlg = getattr(self.top(), '_agreement_dialog', None)
            if dlg is not None:
                dlg.layout.canvas.yview_moveto(1.)
                dlg._view(0.,1.)
            return {'accepted': dlg is not None}
        if method=='workspace_key':
            top=self.top()
            editor=getattr(top,'_workspace_editor',None)
            if not editor or data.get('id')!=str(top) or data.get('key') not in ('z','y','s'):
                return {'accepted':False}
            {'z':editor.undo,'y':editor.redo,'s':editor.save}[data['key']]()
            return {'accepted':True}
        if method == 'dialog_close':
            top = self.top()
            if top is not None and str(top) == data.get('id'):
                call = top.protocol('WM_DELETE_WINDOW')
                if call:
                    top.tk.call(call)
                else:
                    top.destroy()
                return {'accepted': True}
            return {'accepted': False}
        if method == 'control' and self.view is not None:
            if self.scope() != data.get('scope'):
                return {'accepted': False, 'reason': '游戏连接或岛屿已变化，请查看最新状态。'}
            # A modal dialog owns input until it closes.
            top = self.top()
            identifier = data.get('id')
            if top and (self.exposed == str(top) or not str(identifier).startswith(str(top) + '.')):
                return {'accepted': False}
            if not top and self.started and identifier in self.view.routes:
                ui=self.app._crownwatch_ui
                if ui.active in ('devtools','overlays'):
                    for key,row in ui.page.sections.items():
                        if identifier.startswith(str(row['panel'])+'.') and row['opened'] and ui.page.selected_section!=key:
                            self.focus_section(ui,key)
                            break
            return {'accepted': self.view.act(identifier, data.get('action'), data.get('value'))}
        if not self.started:
            if method=='close':
                if self.top():
                    return self.handle('dialog_close',{'id':str(self.top())})
                self.root.after_idle(self.root.destroy)
                return {'accepted':True}
            return {'accepted': False}
        app, ui = self.app, self.app._crownwatch_ui
        if method == 'close':
            if self.top():
                return self.handle('dialog_close', {'id':str(self.top())})
            if self.closing:
                return {'accepted':False}
            self.closing = True
            try:
                app.on_close()
            finally:
                self.closing = False
            return {'accepted': True}
        if method == 'system_appearance':
            if self.follow_system:
                self.set_material('system', save=False)
            return {'accepted': True}
        if method == 'layout':
            width, height = data.get('width'), data.get('height')
            if type(width) is int and type(height) is int and 480 <= width <= 16384 and 320 <= height <= 16384:
                self.root.geometry(f'{width}x{height}')
                ui.scaler.fit(width)
                return {'accepted': True}
            return {'accepted': False}
        if self.top() is not None:
            return {'accepted': False}
        if method=='detail' and type(data.get('value')) is bool:
            prefs=app._load_user_preferences()
            prefs['v5_detail']=data['value']
            app._save_user_preferences(prefs)
            self.detail=app._load_user_preferences().get('v5_detail',False) is True
            return {'accepted':self.detail==data['value']}
        if method=='hud_policy':
            policy=data.get('value')
            if policy not in ('retry','auto','compat'):return {'accepted':False}
            if policy!='retry':
                prefs=app._load_user_preferences()
                prefs['v5_hud_policy']=policy
                app._save_user_preferences(prefs)
                self.hud_policy=app.overlay._v5_policy=policy
            app.overlay._native_rejected=None
            app.overlay._v5_retry_due=0.
            app.overlay._v5_failures=0
            app.overlay._native_retry_at=0.
            app.overlay._release_hud_composition()
            return {'accepted':True}
        if method == 'tab' and data.get('id') in ui.pages:
            ui.switch_tab(data['id'])
            self.view.routes.clear()
        elif method == 'fold' and data.get('id') in ui.page.sections and type(data.get('open')) is bool:
            ui.set_fold(data['id'], data['open'], animate=False)
            self.view.routes.clear()
        elif method == 'fold_all' and type(data.get('open')) is bool:
            ui.open_all(data['open'])
            self.view.routes.clear()
        elif method == 'theme' and data.get('id') in app.theme_buttons:
            if not self.sample:
                return {'accepted':False,'reason':'文明由当前游戏自动识别。'}
            app.set_active_theme(data['id'], auto_detected=True)
        elif method == 'search' and isinstance(data.get('value'), str) and len(data['value']) <= 150:
            ui.search.set(data['value'])
            ui.apply_search()
            self.view.routes.clear()
        elif method=='viewport':
            key=data.get('id')
            if data.get('tab')!=ui.active or key not in ui.page.sections or not ui.page.sections[key]['opened']:
                return {'accepted':False}
            if ui.active == 'general' and key == 'supply':
                if self.sample or self.top() or data.get('scope') != self.scope():
                    return {'accepted':False}
                app.request_supply_read()
            else:
                self.focus_section(ui,key)
        elif method == 'catalogue':
            from presentation import command_rows
            return {'items':command_rows(ui)}
        elif method == 'command':
            from crownwatch_ui.command_palette import COMMANDS
            key=data.get('id')
            if key not in COMMANDS:
                return {'accepted':False}
            ui.prepare_commands()
            palette=ui.command_palette
            palette.query.set('')
            palette.results.select(key)
            palette.run()
        elif method == 'jump' and data.get('id') in ui.page.sections:
            ui.goto(data['id'])
        elif method == 'arrange' and data.get('tab') == ui.active:
            from copy import deepcopy
            profile = deepcopy(ui.workspace.profile)
            layout = profile['pages'][ui.active]
            ids = data.get('ids')
            known = {row['id']:row for row in layout['blocks']}
            if not isinstance(ids,list) or len(ids)!=len(known) or set(ids)!=set(known):
                return {'accepted':False}
            layout['blocks'] = [known[key] for key in ids]
            ui.workspace.save(profile)
        elif method in ('scale','material'):
            return {'accepted': self.change_display({method:data.get('value')})}
        elif method == 'tool':
            self.tool(data.get('id'))
        else:
            return {'accepted': False}
        return {'accepted': True}

    @staticmethod
    def focus_section(ui,key):
        ui.index_override=key
        ui.scroll_to(min(ui.section_top(key),max(0,ui.scroll_extent-ui.viewport_height)))
        ui.mark_section(key)
        ui.place_view()

    def tool(self, key):
        from crownwatch_ui.about_page import open_manual
        from crownwatch_ui.audio_settings import open_settings as audio
        from crownwatch_ui.controller_controls import open_controller_settings
        from crownwatch_ui.shortcut_settings import open_settings as shortcuts
        app, ui = self.app, self.app._crownwatch_ui
        actions = {
            'codex': lambda:ui.easter_egg.open_library('codex'),
            'guide': lambda:ui.easter_egg.open_library('guide'),
            'rights': app.open_rights_protection_toolbox,
            'language': app.change_ui_language,
            'wave': lambda: self.flip(ui.wave_enabled, ui.save_wave),
            'quiet': lambda: self.flip(ui.background_motion_quiet, ui.save_background_motion),
            'manual': lambda: open_manual(self.root),
            'archive': app.open_campaign_tools,
            'memory': app.open_feature_memory,
            'diagnostics': lambda: app.open_diagnostics_window(None),
            'about': app.open_about_window,
            'audio': lambda: audio(ui),
            'shortcuts': lambda: shortcuts(ui),
            'controller': lambda: open_controller_settings(ui),
            'workspace': ui.edit_workspace,
            'commands': ui.open_commands,
            'pin': lambda: self.flip(app.ontop_enabled, app.apply_topmost),
            'sound': lambda: self.flip(app.sound_enabled, app.toggle_master_sound),
            'motion': lambda: self.flip(ui.motion_enabled, ui.save_motion),
        }
        if key not in actions:
            raise ValueError('找不到此工具。')
        actions[key]()

    @staticmethod
    def flip(variable, callback):
        variable.set(not variable.get())
        callback()


def _shell_parent(pid, hwnd):
    """Accept a direct host, or verify the exact Windows venv or frozen launcher."""
    parent = os.getppid()
    if not pid or not parent:
        return False
    if pid == parent:
        return True
    frozen = getattr(sys, 'frozen', False)
    if not frozen and sys.prefix == sys.base_prefix:
        return False
    import psutil
    try:
        bootstrap = psutil.Process(parent)
        shell = bootstrap.parent()
        if not shell or shell.pid != pid:
            return False
        if not frozen:
            # On Windows, venv's python.exe can be a forwarding executable.
            # Verify both executables, the entry script and the exact HWND.
            expected = ['-B', '-u', str(Path(__file__).resolve()), '--shell-window', str(hwnd)]
            return (os.path.samefile(bootstrap.exe(), sys.executable)
                    and os.path.samefile(shell.exe(), sys._base_executable)
                    and bootstrap.cmdline()[1:] in (expected, expected + ['--sample']))
        if not all(os.path.samefile(p.exe(), sys.executable) for p in (bootstrap, shell)):
            return False
        args = bootstrap.cmdline()[1:]
        return args[:3] == ['--engine', '--shell-window', str(hwnd)]
    except (OSError, psutil.Error):
        return False


class DesktopWindows:
    """Keep both the main window and its editor eligible for HUD display."""
    def __init__(self, user, main):
        self.user, self.main, self.tool = user, main, None
        pid = self.owner(main)
        self.pid = pid if _shell_parent(pid, main) else 0

    def owner(self, hwnd):
        import ctypes
        from ctypes import wintypes
        if type(hwnd) is not int or not 0 < hwnd <= 0xffffffff or self.user.GetAncestor(hwnd, 2) != hwnd:
            return 0
        pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def accepts(self, hwnd):
        if not self.pid or self.owner(hwnd) != self.pid or self.owner(self.main) != self.pid:
            return False
        root = self.user.GetAncestor(hwnd, 3)  # GA_ROOTOWNER for owned dialogs
        return hwnd in (self.main, self.tool) or bool(root and root in (self.main, self.tool))

    def set_editor(self, overlay, hwnd):
        if not self.pid or self.owner(self.main) != self.pid or self.owner(hwnd) != self.pid:
            return False
        self.tool = None if hwnd == self.main else hwnd
        presenter = getattr(getattr(overlay, '_hud_composition', None), 'presenter', None)
        if presenter:
            self.bind(presenter)
        return True

    def bind(self, presenter):
        import ctypes
        from ctypes import wintypes as W
        register = presenter.backend.HudSetDesktop
        register.argtypes = (ctypes.c_void_p, W.HWND, W.HWND, W.DWORD)
        register.restype = W.BOOL
        if self.tool and self.owner(self.tool) != self.pid:
            self.tool = None
        if not register(presenter.handle, self.main, self.tool, self.pid):
            raise OSError('Crownwatch display window is no longer available')


def connect_window(module, app, hwnd):
    from win32_bindings import fullscreen_client, show_without_activation
    user = module.user32
    desktop = getattr(app.root, '_web_desktop', None)
    if not desktop or desktop.main != hwnd or not desktop.accepts(hwnd):
        return
    app._web_shell_window = hwnd, desktop.pid
    app.overlay._web_desktop = desktop
    desktop.set_editor(app.overlay, hwnd)
    owned = module.hud_foreground_owned
    def hud_focus(api, foreground, game):
        return owned(api, foreground, game) or desktop.accepts(foreground)
    module.hud_foreground_owned = hud_focus
    launcher = app.hud_launcher
    def activate():
        if not launcher.shown or not desktop.accepts(hwnd):
            return False
        rect = launcher.shown[0]
        launcher.hide()
        if fullscreen_client(user,rect):
            show_without_activation(user,hwnd)
        else:
            user.ShowWindow(hwnd,9 if user.IsIconic(hwnd) else 5)
            user.SetForegroundWindow(hwnd)
        if launcher.restored:
            launcher.restored()
        return True
    launcher.activate = activate


def main(sample=False, shell_window=0):
    # The wire carries only JSON. Libraries and tracebacks keep stderr.
    wire = sys.stdout
    sys.stdout = sys.stderr
    profile = tempfile.TemporaryDirectory(prefix='cw-webui-profile-', ignore_cleanup_errors=True) if sample else None
    if profile:
        folder = Path(profile.name)
        os.environ.update(LOCALAPPDATA=str(folder), APPDATA=str(folder), KINGDOM_LOG_DIR=str(folder / 'logs'))
    from v5_profiles import installation_root
    from v5_profiles import ProfileIssue
    try:
        selected=installation_root()
        os.environ['KINGDOM_LOG_DIR']=str(selected/'logs')
    except (ProfileIssue,OSError) as issue:
        reason=str(issue) if isinstance(issue,ProfileIssue) else '无法写入本地数据，请检查用户目录的权限。'
        for line in sys.stdin:
            msg=json.loads(line)
            wire.write(json.dumps(dict(request=msg['request'],response=dict(error=reason,reason=reason,accepted=False)))+'\n')
            wire.flush()
            if msg['method']=='close':break
        return
    module = load_app()
    root = tk.Tk()
    root.withdraw()
    root._web_controller = True
    if shell_window:
        desktop = DesktopWindows(module.user32, shell_window)
        if desktop.pid:
            root._web_desktop = desktop
            root._shell_pid = desktop.pid
        else:
            print('Crownwatch: desktop owner could not be verified', file=sys.stderr)
    root.geometry('1040x790')
    root.attributes('-alpha', 0.)
    root.report_callback_exception = lambda kind, value, stack: traceback.print_exception(kind, value, stack)
    module.bootstrap_language(root)
    session = Session(root, wire, sample)
    if sample:
        from native_preview import start
        app = start(module, root)
    else:
        app = module.launch_application(root)
    if app is None:
        return
    root.attributes('-alpha', 0.)
    session.ready(app)
    if shell_window:
        app._web_key=lambda key,state:session.emit('controller', [key, state])
        app._web_commands=frozenset({'ui.find','ui.commands'})
        connect_window(module, app, shell_window)
    from v5_profiles import rehearsal
    if not sample and not rehearsal():
        from crownwatch_ui.official_rule_updates import start
        start(app)
    try:
        root.mainloop()
    finally:
        if profile:
            import logging
            logging.shutdown()
            profile.cleanup()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--sample', action='store_true')
    parser.add_argument('--shell-window',type=int,default=0)
    args=parser.parse_args()
    main(args.sample,args.shell_window)
