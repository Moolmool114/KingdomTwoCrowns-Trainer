"""Wheel integration: cached observations and the application's existing actions."""
import ctypes as C
from ctypes import wintypes as W
import logging
import os
import time

from radial_model import Gesture,HOTKEYS,HUD_BY_KEY,build_catalog,normalize_config
from standalone_runtime import post_ui
from ui_language import tr

ADVISOR_LABELS=(('staff','经营建议'),('frontline','前沿预警'),('frontline_effect','预警波动效'),
    ('construction','施工进度'),('construction_list','左右施工清单'),('facilities','农庄与马厩'),
    ('skills','坐骑技能状态'),('enemy_types','敌群分型'))

class RadialUI:
    def init_radial(self,prefs):
        from campaign_tools_ui import LABELS
        from workshop_switches import SWITCH_LABELS
        self._radial_catalog=build_catalog(self._feature_configs,ADVISOR_LABELS,LABELS.items(),SWITCH_LABELS.items())
        self._radial_config=normalize_config(prefs.get('radial_wheel'),self._radial_catalog)
        self._radial_gesture=Gesture();self._radial_window=None;self._radial_timer=None
        self._radial_token=None
        self._radial_scope=None;self._radial_pointer=None;self._radial_key_states={}
        self._radial_refresh_due=0.;self._radial_last_cursor=None
        self._radial_faulted=False
        self._radial_physical=False
        self._radial_pad_open=False

    def _radial_context(self):
        game=self.hooker
        return (getattr(game,'pid',0),getattr(game,'_process_generation',0),
            getattr(game,'_scene_generation',0),getattr(game,'_feature_epoch',0))

    def _radial_ready(self):
        # Cached lifecycle flags only: opening the wheel adds no game query.
        return bool(getattr(self,'running',False) and not getattr(self,'_native_closing',False)
            and self._radial_config['enabled']
            and getattr(self.hooker,'h_process',0) and getattr(self,'_protected_scene_was_ready',False)
            and getattr(self,'_memory_workers_active',True)
            and not any(getattr(self,name,False) for name in ('_memory_busy','_memory_guard_pending',
                '_memory_sampling_paused','_restarting','_advisor_input_owned','_campaign_closing')))

    def poll_radial_keys(self,api,alt_down,ctrl_down):
        """Called by the existing 30ms listener. Only one key read while closed."""
        if self._radial_faulted:return False
        try:return self._poll_radial_keys(api,alt_down,ctrl_down)
        except Exception:
            self._radial_faulted=True
            logging.getLogger('KingdomTrainer').exception('[RADIAL_INPUT_FAILED]')
            post_ui(self,self.close_radial,priority=True)
            return False

    def _poll_radial_keys(self,api,alt_down,ctrl_down):
        gesture=self._radial_gesture;config=self._radial_config
        if self._radial_pad_open:return False
        if not config['enabled'] and not gesture.active:return False
        vk,mods=HOTKEYS[config['hotkey']]
        physical=bool(api.GetAsyncKeyState(vk)&0x8000)
        was_physical=self._radial_physical;self._radial_physical=physical
        if not physical and not gesture.active and not gesture.down and not gesture.blocked and self._radial_token is None:return False
        shift=bool(api.GetAsyncKeyState(0x10)&0x8000)
        current={key for key,value in (('alt',alt_down),('ctrl',ctrl_down),('shift',shift)) if value}
        down=physical and current==set(mods)
        pid=W.DWORD();api.GetWindowThreadProcessId(api.GetForegroundWindow(),C.byref(pid))
        allowed=self._radial_ready() and pid.value==self.hooker.pid and (gesture.active or not physical or not was_physical)
        cancel=bool(any(api.GetAsyncKeyState(vk)&0x8000 for vk in (0x1B,0x02,0x09,0x5B,0x5C)))
        consumed=gesture.active or gesture.blocked or self._radial_token is not None
        event=gesture.step(down,allowed,self._radial_context(),cancel)
        if event:
            release_point=None
            if event[0]=='release':
                point=W.POINT()
                if api.GetCursorPos(C.byref(point)):release_point=(point.x,point.y)
            post_ui(self,lambda event=event,point=release_point:self._radial_dispatch(*event,point),priority=True)
            consumed=True
        if gesture.active:
            for index in range(8):
                pressed=bool(api.GetAsyncKeyState(0x31+index)&0x8000)
                if pressed and not self._radial_key_states.get(index):
                    token=gesture.token
                    post_ui(self,lambda i=index,t=token:self._radial_key_select(i,t),priority=True)
                self._radial_key_states[index]=pressed
        else:self._radial_key_states.clear()
        return bool(consumed or gesture.active or gesture.blocked)

    def _radial_api(self):
        api=getattr(self,'_radial_user32',None)
        if api is None:
            api=C.WinDLL('user32',use_last_error=True)
            api.GetForegroundWindow.restype=W.HWND
            api.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)]
            api.GetClientRect.argtypes=[W.HWND,C.POINTER(W.RECT)]
            api.ClientToScreen.argtypes=[W.HWND,C.POINTER(W.POINT)]
            api.GetCursorPos.argtypes=[C.POINTER(W.POINT)]
            api.SetCursorPos.argtypes=[C.c_int,C.c_int]
            self._radial_user32=api
        return api

    def _radial_rect(self):
        api=self._radial_api();hwnd=api.GetForegroundWindow();pid=W.DWORD()
        api.GetWindowThreadProcessId(hwnd,C.byref(pid))
        if pid.value!=self.hooker.pid:return None
        rect=W.RECT();origin=W.POINT()
        if not api.GetClientRect(hwnd,C.byref(rect)) or not api.ClientToScreen(hwnd,C.byref(origin)):return None
        width=rect.right-rect.left;height=rect.bottom-rect.top
        if width<460 or height<460:return None
        return (hwnd,origin.x,origin.y,width,height)

    def _radial_dispatch(self,action,token,scope,point=None):
        try:self._radial_handle(action,token,scope,point)
        except Exception:
            self._radial_faulted=True
            logging.getLogger('KingdomTrainer').exception('[RADIAL_OPEN_FAILED]')
            self.close_radial()

    def _radial_handle(self,action,token,scope,point=None):
        if action in ('open','controller'):
            pad = action == 'controller'
            if scope!=self._radial_context() or not self._radial_ready() or self._radial_faulted:return
            if pad:
                if self._radial_gesture.active or self._radial_token is not None:return
            elif self._radial_gesture.token!=token or not self._radial_gesture.active:return
            rect=self._radial_rect()
            if rect is None:self.close_radial();return
            from radial_view import WheelWindow
            size=min(max(440,round(rect[4]*.52)),760,rect[3]-20,rect[4]-20)
            window=self._radial_window
            if window is not None and window.canvas.size!=size:
                window.close();window=None;self._radial_window=None
            if window is None:
                window=self._radial_window=WheelWindow(self.root,size,self._radial_click,self.close_radial)
            self._radial_token=token;self._radial_scope=scope;self._radial_game_rect=rect
            self._radial_pad_open=pad
            self._radial_original_cursor=None
            point=W.POINT();api=self._radial_api()
            if not pad and api.GetCursorPos(C.byref(point)):self._radial_original_cursor=(point.x,point.y)
            window.canvas.select(None)
            window.canvas.set_rows(self.radial_rows(),self._radial_config['hotkey'],controller=pad)
            x=rect[1]+(rect[3]-size)//2;y=rect[2]+(rect[4]-size)//2
            window.show(x,y)
            if not pad:
                center=(round(x+size/2),round(y+size/2))
                api.SetCursorPos(*center);self._radial_last_cursor=center
                window.canvas.pointer(size/2,size/2)
            else:
                window.canvas.itemconfigure(window.canvas.cursor,state='hidden')
            self._radial_refresh_due=0.;self._radial_tick()
        elif token==self._radial_token:
            if action=='release':self._radial_commit(point)
            else:self.close_radial()

    def _radial_key_select(self,index,token):
        window=self._radial_window
        if token==self._radial_token and window and window.visible:window.canvas.select(index)

    def _radial_cursor(self,position=None):
        point=W.POINT();window=self._radial_window
        if not window or not window.visible:return
        if position is None:
            if not self._radial_api().GetCursorPos(C.byref(point)):return
            xy=(point.x,point.y)
        else:xy=position
        if xy!=self._radial_last_cursor:
            self._radial_last_cursor=xy
            x=xy[0]-window.position[0];y=xy[1]-window.position[1]
            window.canvas.select(window.canvas.hit(x,y));window.canvas.pointer(x,y)

    def _radial_tick(self):
        try:self._radial_paint_tick()
        except Exception:
            self._radial_faulted=True
            logging.getLogger('KingdomTrainer').exception('[RADIAL_RENDER_FAILED]')
            self.close_radial()

    def _radial_paint_tick(self):
        self._radial_timer=None;window=self._radial_window
        if not window or not window.visible:return
        if (not self._radial_ready() or self._radial_scope!=self._radial_context() or
            self._radial_rect()!=self._radial_game_rect):self.close_radial();return
        if not self._radial_pad_open:self._radial_cursor()
        now=time.monotonic()
        if now>=self._radial_refresh_due:
            window.canvas.set_rows(self.radial_rows(),self._radial_config['hotkey'],controller=self._radial_pad_open)
            self._radial_refresh_due=now+.25
        self._radial_timer=self.root.after(16,self._radial_tick)

    def _radial_click(self):
        self._radial_commit()

    def _radial_commit(self,point=None):
        window=self._radial_window
        if not window or not window.visible:return
        if not self._radial_pad_open:self._radial_cursor(point)
        index=window.canvas.selected;scope=self._radial_scope;token=self._radial_token
        key=self._radial_config['slots'][index] if index is not None else ''
        expected=window.canvas.rows[index]['state'] if index is not None and index<len(window.canvas.rows) else None
        valid=self._radial_ready() and scope==self._radial_context() and self._radial_rect()==self._radial_game_rect
        self.close_radial(completed=token)
        if valid and key:self.radial_toggle(key,scope,expected)

    def close_radial(self,completed=None):
        self._radial_pad_open=False
        self._radial_token=None;self._radial_scope=None
        gesture=getattr(self,'_radial_gesture',None)
        if gesture and (completed is None or gesture.token==completed):gesture.cancel()
        timer=getattr(self,'_radial_timer',None)
        if timer is not None:
            self.root.after_cancel(timer);self._radial_timer=None
        window=getattr(self,'_radial_window',None)
        if window and window.visible:
            window.hide()
            original=getattr(self,'_radial_original_cursor',None)
            if original and self._radial_rect()==getattr(self,'_radial_game_rect',None):self._radial_api().SetCursorPos(*original)

    def radial_state(self,entry):
        if entry.kind=='hud':
            var=HUD_BY_KEY[entry.target][2]
            return 'on' if getattr(self,var).get() else 'off'
        if entry.kind=='card':
            return 'on' if entry.target in self.building_card_options.fields else 'off'
        if entry.kind=='footer':
            return 'on' if getattr(self,entry.target).get() else 'off'
        if entry.kind in ('advisor','campaign'):
            name='advisor_vars' if entry.kind=='advisor' else '_campaign_vars'
            var=getattr(self,name,{}).get(entry.target)
            return ('on' if var.get() else 'off') if var is not None else 'unavailable'
        if not self._radial_ready():return 'unavailable'
        key=entry.target
        if entry.kind=='workshop':
            if key in getattr(self,'_workshop_pending',()):return 'pending'
            value=getattr(self,'_workshop_states',{}).get(key)
            return 'unknown' if value is None else 'on' if value else 'off'
        if (key in getattr(self,'_rule_jobs',()) or
            key=='wallet_capacity' and getattr(self,'_capacity_preparing',False) or
            key=='treasury_link' and getattr(self,'_treasury_preparing',False) or
            key in ('fast_beggars','archers_no_queue','worker_courage','fast_coins') and getattr(self,'_basic_job',False)):
            return 'pending'
        if key in getattr(self,'_feature_unknown',()):return 'unknown'
        # Respect the existing map-specific specialist switch.
        roles=('pike_durability','ninja_durability','berserker_durability')
        role={'shogun':'ninja_durability','norse_lands':'berserker_durability'}.get(getattr(self,'current_theme',''),'pike_durability')
        if key in roles and key!=role:return 'unavailable'
        return 'on' if self.cheat_states.get(key,False) else 'off'

    def radial_rows(self,config=None):
        config=self._radial_config if config is None else config
        return tuple(dict(key=key,label=tr(self._radial_catalog[key].label),icon=self._radial_catalog[key].icon,
            state=self.radial_state(self._radial_catalog[key])) if key else dict(key='',label=tr('空位'),icon='',state='empty')
            for key in config['slots'])

    def radial_toggle(self,key,scope,expected=None):
        if scope!=self._radial_context() or not self._radial_ready():return False
        entry=self._radial_catalog.get(key)
        if entry is None:return False
        state=self.radial_state(entry)
        if state in ('unknown','pending','unavailable') or expected is not None and expected!=state:return False
        try:
            if entry.kind=='cheat':return self.toggle_cheat(entry.target,diagnostic_origin='radial_wheel')
            if entry.kind=='workshop':return self.workshop_action(entry.label,entry.target)
            if entry.kind=='hud':
                _,_,variable,handler,_=HUD_BY_KEY[entry.target]
                var=getattr(self,variable);var.set(not var.get())
                if handler:
                    getattr(self,handler)()
                else:
                    from context_hud import save_context_option
                    save_context_option(self,variable)
            elif entry.kind=='card':
                from dataclasses import replace
                from context_hud import apply_card_options
                from software_sound import play_toggle
                settings=self.building_card_options
                apply_card_options(self,replace(settings,fields=settings.fields ^ frozenset((entry.target,))))
                play_toggle(self,state=='off')
            elif entry.kind=='footer':
                getattr(self,entry.target).set(state=='off')
                self.toggle_footer_text_background(entry.target)
            elif entry.kind=='advisor':
                var=self.advisor_vars[entry.target];var.set(not var.get());self.advisor_options_changed(entry.target)
            elif entry.kind=='campaign':
                var=self._campaign_vars[entry.target];var.set(not var.get());self.campaign_option_changed(entry.target)
            else:return False
            state=self.radial_state(entry)
            self.overlay.notify_workshop(entry.label+' · '+('已开启' if state=='on' else '已关闭'),state=='on')
            return True
        except Exception:
            logging.getLogger('KingdomTrainer').exception('[RADIAL_ACTION_FAILED] key=%s',key)
            return False

    def open_radial_settings(self):
        ui=getattr(self,'_crownwatch_ui',None)
        if ui is not None:
            ui.switch_tab('overlays')
            ui.goto('wheel')
            return ui.wheel_editor

    def save_radial_config(self,config):
        config=normalize_config(config,self._radial_catalog)
        prefs=self._load_user_preferences();prefs['radial_wheel']=config
        if not self._save_user_preferences(prefs):return False
        self.close_radial();self._radial_config=config;self._radial_faulted=False
        controller=getattr(self,'_controller',None)
        if controller is not None:controller.wheel_key_changed()
        return True

    def finish_radial(self):
        self.close_radial()
        if self._radial_window:
            self._radial_window.close();self._radial_window=None
