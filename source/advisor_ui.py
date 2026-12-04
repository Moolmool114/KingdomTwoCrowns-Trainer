"""Optional information controls. Existing executor, cached HUD data, no new threads."""
import time
import tkinter as tk
from functools import wraps

from advisor_model import (OPTIONS, LOCKS, CURRENCIES, AdvisorAlerts, filtered_locations,
                           direction_text,finite)
from advisor_reader import AdvisorReader
from workshop_runtime import bind_scene_task
from standalone_runtime import post_ui
from ui_language import tr

BG='#1A1C29';PANEL='#121923';TEXT='#DCE6ED';GOLD='#D6B879';MUTED='#98ABB8'

def advisor_close_guard(method):
    """Drain read queries asynchronously before the original shutdown sequence."""
    @wraps(method)
    def close(owner):
        if not hasattr(owner,'_advisor_future'):return method(owner)
        if getattr(owner,'_advisor_draining',False):return
        owner._advisor_draining=True
        pending=owner._advisor_future
        if pending:pending.cancel()
        def finish():
            if pending and not pending.done():owner.root.after(50,finish);return
            if pending and pending.cancelled():owner._advisor_future=None
            try:return method(owner)
            finally:
                owner._advisor_draining=False
                if getattr(owner,'running',False) and not getattr(owner,'_campaign_closing',False):owner._advisor_wake()
        return finish()
    return close

class AdvisorUI:
    def init_advisor(self,prefs):
        values=prefs.get('advisor',{})
        if not isinstance(values,dict):values={}
        # Older versions used the same label for the card field and the world
        # switch. Honor a saved card selection if the world switch was unset.
        card = prefs.get('building_card')
        fields = card.get('fields') if isinstance(card, dict) else None
        migrated = dict(values)
        if 'construction' not in values and isinstance(fields, list) and 'work' in fields:
            migrated['construction'] = True
        if migrated.get('construction') and 'construction_list' not in migrated:
            migrated['construction_list'] = True
        if migrated != values:
            values = migrated
            prefs['advisor'] = values
            self._save_user_preferences(prefs)
        self._construction_list_configured = 'construction_list' in values
        self.advisor_vars={key:tk.BooleanVar(master=self.root,value=bool(values.get(key,False))) for key in OPTIONS}
        if self.advisor_vars['frontline_effect'].get():self.advisor_vars['frontline'].set(True)
        self._advisor_options={key:var.get() for key,var in self.advisor_vars.items()}
        self._advisor_reader=AdvisorReader();self._advisor_alerts=AdvisorAlerts()
        self._advisor_facts={};self._advisor_future=None;self._advisor_timer=None;self._advisor_epoch=0
        self._advisor_window=None;self._advisor_search=None;self._advisor_search_hwnd=None
        self._advisor_request=None;self._advisor_lock_requested=False
        self._advisor_pending_notices=[];self._advisor_pointer_override=False
        self._advisor_ui_scope=None;self._advisor_input_owned=False

    def build_advisor_controls(self,settings):
        groups = (
            ('combat','预警与技能',(('frontline','前沿预警'),('frontline_effect','预警波动效'),
                                 ('enemy_types','敌群分型'),('skills','坐骑技能状态'))),
            ('building','施工与工匠',(('construction','施工进度'),('construction_list','左右施工清单'))),
            ('kingdom','岛屿情报',(('staff','经营建议'),('facilities','农庄与马厩'))),
        )
        for group,title,items in groups:
            settings.checks(group,title,tuple((label,TEXT,self.advisor_vars[key],
                lambda key=key:self.advisor_options_changed(key)) for key,label in items if key in self.advisor_vars))
        if hasattr(self,'build_campaign_controls'):
            card=tk.Frame(settings.panels['kingdom'],bg=BG)
            card.pack(fill='x',padx=12,pady=(1,6))
            self.build_campaign_controls(card)
        if any(self._advisor_options.values()):self._advisor_wake()

    def advisor_options_changed(self,changed=None):
        if changed=='frontline_effect' and self.advisor_vars['frontline_effect'].get():self.advisor_vars['frontline'].set(True)
        if changed=='frontline' and not self.advisor_vars['frontline'].get():self.advisor_vars['frontline_effect'].set(False)
        if changed == 'construction_list':
            self._construction_list_configured = True
        if (changed == 'construction' and self.advisor_vars['construction'].get()
                and not getattr(self, '_construction_list_configured', False)):
            self.advisor_vars['construction_list'].set(True)
            self._construction_list_configured = True
        self._advisor_options={key:var.get() for key,var in self.advisor_vars.items()}
        self._advisor_epoch+=1;self._advisor_facts={}
        campaign=getattr(self._advisor_reader,'campaign',None)
        if campaign is not None:self._workshop_executor.submit(campaign.close)
        self._advisor_reader=AdvisorReader()
        prefs=self._load_user_preferences()
        saved = dict(self._advisor_options)
        if not getattr(self, '_construction_list_configured', True):
            saved.pop('construction_list', None)
        prefs['advisor']=saved
        self._save_user_preferences(prefs)
        self.overlay.advisor_enemy_types=self._advisor_options['enemy_types']
        self.overlay.advisor_skills=self._advisor_options['skills']
        self.overlay.advisor_construction_list=self._advisor_options['construction_list']
        self.overlay.advisor_facilities=self._advisor_options.get('facilities',False)
        self.overlay.advisor_frontline_effect=self._advisor_options.get('frontline_effect',False)
        self.overlay.advisor_frontline={}
        self.overlay.advisor_wave_events={}
        self._hud_last_signature=None;self._advisor_wake()
        if changed in self._advisor_options:
            from software_sound import play_toggle
            play_toggle(self,self._advisor_options[changed])

    def _advisor_wake(self):
        if self._advisor_timer is None:self._advisor_timer=self.root.after(100,self._advisor_pulse)

    def _advisor_resume_visible(self):
        """Restart an idle collector from the existing HUD status callback."""
        if (self._advisor_timer is not None or not self.running or
                getattr(self, '_advisor_draining', False) or getattr(self, '_campaign_closing', False)):
            return
        if (not self.hooker.h_process or not getattr(self, '_protected_scene_was_ready', False) or
                not self.overlay.hud_enabled or not getattr(self, '_hud_sampling_visible', True) or
                getattr(self, '_hud_pause_hidden', False)):
            return
        options = self._advisor_options
        hud = getattr(self, '_hud_options', {})
        map_visible = self.overlay.map_master_enabled and self.overlay.minimap_enabled
        if (any(options.get(key) for key in ('staff', 'construction', 'construction_list', 'frontline')) or
                hud.get('upgrade_hint') or hud.get('wall_cards') or (options.get('skills') and self.overlay.stamina_bar_enabled) or
                (options.get('facilities') and map_visible)):
            self._advisor_due = 0.
            self._advisor_wake()

    def _advisor_alive(self,window):
        try:return window is not None and bool(window.winfo_exists())
        except tk.TclError:return False

    def _advisor_context(self):
        """Cached lifecycle identity only; safe to capture on the hotkey thread."""
        game=self.hooker
        return (getattr(game,'pid',0),getattr(game,'_process_generation',0),
                getattr(game,'_scene_generation',0),getattr(game,'_feature_epoch',0))

    def queue_advisor_action(self,action):
        """A delayed key/click must never open a panel in the next save."""
        scope=self._advisor_context()
        post_ui(self,lambda:self._advisor_dispatch(action,scope),priority=True)

    def _advisor_dispatch(self,action,scope):
        if action not in ('search','details') or scope!=self._advisor_context():return
        status=getattr(self,'_latest_hud_status',None) or {}
        if (not getattr(self,'running',True) or not getattr(self.hooker,'h_process',0) or
            not getattr(self,'_protected_scene_was_ready',False) or not status or
            not getattr(self.overlay,'hud_enabled',False) or
            not getattr(self,'_hud_options',{}).get('hud',True) or
            getattr(self,'_hud_pause_hidden',False) or not getattr(self,'_hud_sampling_visible',True)):
            return
        if action=='search':
            if not status.get('navigation') or not getattr(self.overlay,'map_master_enabled',True) or not getattr(self.overlay,'minimap_enabled',True):return
            self.open_advisor_search()
        else:self.toggle_advisor_details()

    def _advisor_cancel_interaction(self):
        """Destroy old-scene UI and discard work, rather than remapping it later."""
        if hasattr(self,'close_garrison'):self.close_garrison()
        self._advisor_close_search(restore_focus=False)
        self._advisor_close_details(restore_focus=False)
        self.overlay.advisor_focus=None
        pending=getattr(self,'_advisor_future',None)
        if pending and pending.cancel():self._advisor_future=None
        self._advisor_ui_scope=None;self._advisor_lock_requested=False
        self._advisor_request=None;self._advisor_facts={}
        self._advisor_pending_notices=[]

    def _advisor_pulse(self):
        self._advisor_timer=None
        if not getattr(self,'running',True) or getattr(self,'_advisor_draining',False) or getattr(self,'_campaign_closing',False):return
        options=dict(self._advisor_options)
        option=getattr(self,'upgrade_hint',None)
        options['upgrades']=bool(option is not None and option.get())
        options.update(getattr(self,'_campaign_options',{}))
        details=self._advisor_alive(self._advisor_window);search=self._advisor_alive(self._advisor_search)
        status=getattr(self,'_latest_hud_status',None) or {};now=time.monotonic()
        paused=bool(getattr(self,'_hud_pause_hidden',False))
        ready=bool(getattr(self.hooker,'h_process',0) and getattr(self,'_protected_scene_was_ready',bool(status)))
        ui_scope=getattr(self,'_advisor_ui_scope',None)
        if (details or search) and (not ready or ui_scope is not None and ui_scope!=self._advisor_context()):
            self._advisor_cancel_interaction();details=search=False
        if paused:self._advisor_progress_pause=True
        future=self._advisor_future
        if future and future.done():
            self._advisor_future=None
            try:
                epoch,value=future.result()
                if epoch==self._advisor_epoch and getattr(self,'_advisor_future_scope',self._advisor_context())==self._advisor_context():self._advisor_facts=value
            except Exception as error:
                if (getattr(self,'_advisor_future_epoch',self._advisor_epoch)==self._advisor_epoch and
                    getattr(self,'_advisor_future_scope',self._advisor_context())==self._advisor_context()):
                    self._advisor_facts={'error':str(error),'facilities':(),'skills':{}}
        scope=self._advisor_facts.get('scope')
        if not ready or scope and scope[:3]!=(self.hooker.pid,getattr(self.hooker,'_process_generation',0),getattr(self.hooker,'_scene_generation',0)):
            self._advisor_facts={}
        hud_visible=bool(getattr(self,'_hud_options',{}).get('hud',True) and getattr(self,'_hud_sampling_visible',True))
        if ready and not paused and hud_visible:
            if (options.get('frontline') and '_advisor_wall_identity' not in status
                    and hasattr(self.hooker,'wall_records')):
                records=tuple(self.hooker.wall_records.values());identities={}
                for side,wall in (status.get('front_walls') or {}).items():
                    record=next((r for r in records if r.get('intact') and not r.get('destroyed') and finite(r.get('x')) and finite(wall.get('x')) and
                        abs(r.get('x',1e9)-wall.get('x',-1e9))<.01),None)
                    identities[side]=(record.get('native'),record.get('class')) if record else None
                status=dict(status,_advisor_wall_identity=identities)
            alert_options=dict(options,map_fog=bool(getattr(self,'_hud_options',{}).get('map_fog',False)))
            fresh=self._advisor_alerts.update(status,self._advisor_facts,alert_options,now,paused=bool(self._advisor_facts.get('paused')))
            self.overlay.advisor_frontline=dict(self._advisor_alerts.panels)
            self.overlay.advisor_wave_events=dict(self._advisor_alerts.wave_panels)
            cues=getattr(self.overlay,'_alert_cues',None)
            if cues is not None:
                cues.warnings(self.overlay,self.overlay.advisor_wave_events,now,
                    options.get('frontline_effect') and getattr(self.overlay,'minimap_enabled',True)
                    and getattr(self.overlay,'map_master_enabled',True))
            active=tuple(t for t in self._advisor_alerts.latest if '前沿' not in t)
            fresh=tuple(t for t in fresh if t in active)
            pending=[text for text in self._advisor_pending_notices if text in active]
            pending.extend(text for text in fresh if text not in pending)
            self._advisor_pending_notices=pending[:10]
            if pending and not self.overlay.workshop_notice_active() and not status.get('breach'):
                self.overlay.notify_workshop('\n'.join(pending[:2]),False)
                del self._advisor_pending_notices[:2]
        else:
            self._advisor_alerts.latest=()
            self._advisor_alerts.reset_frontline()
            if hasattr(self,'overlay'):
                self.overlay.advisor_frontline={};self.overlay.advisor_wave_events={}
        if details or search:
            self._advisor_position_windows(status,paused,ready)
        self._advisor_pointer_override=any(self._advisor_alive(top) and top.state()!='withdrawn' for top in (self._advisor_window,self._advisor_search))
        details=self._advisor_alive(self._advisor_window);search=self._advisor_alive(self._advisor_search)
        if details and self._advisor_window.state()!='withdrawn':self._advisor_update_details(status)
        if search and self._advisor_search.state()!='withdrawn':self._advisor_update_search(status)
        options['staff']=bool(options.get('staff') and hud_visible)
        options['skills']=bool(options.get('skills') and hud_visible and getattr(self.overlay,'stamina_bar_enabled',True))
        options['construction']=bool(options.get('construction') and hud_visible)
        options['construction_list']=bool(options.get('construction_list') and hud_visible)
        upgrade_requested=bool(options.get('upgrades') and hud_visible)
        options['upgrades']=bool(upgrade_requested and status.get('_upgrade_candidates'))
        options['facilities']=bool(options.get('facilities') and hud_visible and
            getattr(self.overlay,'map_master_enabled',True) and getattr(self.overlay,'minimap_enabled',True))
        options['garrison_hud']=False
        options['wall_cards']=bool(hud_visible and
            'garrison' in getattr(getattr(self,'building_card_options',None),'fields',()) and
            any(row.get('type')=='wall' and row.get('hp',0)>0 for row in status.get('on_screen_structures',())))
        wall_card=bool(hasattr(self,'garrison_active') and self.garrison_active())
        detail_visible=bool(((details and self._advisor_window.state()!='withdrawn') or wall_card) and
            hud_visible and getattr(self.overlay,'hud_enabled',True) and status and ready)
        collect=bool(options.get('upgrades') or options.get('staff') or options.get('construction') or options.get('construction_list') or options.get('skills') or options.get('facilities') or options.get('garrison_hud') or options['wall_cards'] or options.get('blessings') or options.get('history') or options.get('battle') or detail_visible)
        if ready and not paused and collect and self._advisor_future is None and now>=getattr(self,'_advisor_due',0):
            campaign=getattr(self._advisor_reader,'campaign',None)
            roster=getattr(campaign,'garrison',None)
            fronts=getattr(campaign,'front_garrison',None)
            cards=getattr(campaign,'wall_cards',None)
            pending=bool(detail_visible and roster and roster.pending or options['garrison_hud'] and fronts and fronts.pending
                         or options['wall_cards'] and cards and cards.pending)
            self._advisor_due=now+(.15 if pending else 1.);epoch=self._advisor_epoch
            query=self._advisor_lock_requested;self._advisor_lock_requested=False
            request=(self._garrison_selection['target'],1) if wall_card else self._advisor_request if detail_visible else None
            player=int(self._advisor_player.get()[1]) if details and detail_visible else 1
            opts=dict(options,detail=detail_visible,player=player,reset_progress=getattr(self,'_advisor_progress_pause',False))
            self._advisor_progress_pause=False
            reader=self._advisor_reader
            def read():
                with self.hooker._workshop_lock:
                    value=reader.read(self.hooker,status,opts,request,query)
                return epoch,value
            self._advisor_future_epoch=epoch;self._advisor_future_scope=self._advisor_context()
            self._advisor_future=self._workshop_executor.submit(bind_scene_task(self.hooker,read))
        # No new timer or game read when the optional information is entirely off.
        if collect or details or options.get('frontline') or search or self._advisor_future or upgrade_requested:
            campaign=getattr(self._advisor_reader,'campaign',None)
            selected_pending=bool(detail_visible and getattr(getattr(campaign,'garrison',None),'pending',None))
            front_pending=bool(options['garrison_hud'] and getattr(getattr(campaign,'front_garrison',None),'pending',None))
            card_pending=bool(options['wall_cards'] and getattr(getattr(campaign,'wall_cards',None),'pending',None))
            eager = selected_pending or front_pending or card_pending or upgrade_requested and not options['upgrades']
            self._advisor_timer=self.root.after(150 if eager else 500,self._advisor_pulse)
        if hasattr(self,'_campaign_sync_hud'):self._campaign_sync_hud(now)

    def _advisor_top(self,title):
        top=tk.Toplevel(self.root);top.title(title);top.configure(bg=BG);top.transient(self.root)
        top.geometry('780x540');top.minsize(640,420)
        return top

    def toggle_advisor_details(self):
        if self._advisor_alive(self._advisor_window):self._advisor_close_details();return
        if not getattr(self.overlay,'hud_enabled',False) or getattr(self,'_hud_pause_hidden',False):return
        self.open_advisor_details()

    def _advisor_position_windows(self,status,paused=False,ready=True):
        from advisor_hud import move_window
        from map_clock_hud import navigation_height
        overlay=getattr(self,'overlay',None);nav=status.get('navigation') or {}
        enabled=bool(ready and getattr(overlay,'hud_enabled',False) and getattr(self,'_hud_sampling_visible',True) and not paused and status)
        # HUD off and scene loss end the interaction. Background/pause merely
        # hide it; returning to the same save never reactivates or steals focus.
        if not ready or not getattr(overlay,'hud_enabled',False) or not getattr(self,'_hud_options',{}).get('hud',True):
            self._advisor_cancel_interaction();return
        rect=getattr(self,'_hud_window_state',None)
        if rect:
            self._advisor_map_height=navigation_height(rect[3],getattr(overlay,'minimap_mode','panorama'),
                getattr(overlay,'minimap_zoom',1.0),len(status.get('views',()))>1,
                getattr(overlay,'minimap_collapsed',False) and not self._advisor_alive(self._advisor_search))
        for top in (self._advisor_window,self._advisor_search):
            if not self._advisor_alive(top):continue
            visible=enabled
            if getattr(top,'_advisor_kind',None)=='search':
                if not getattr(overlay,'map_master_enabled',True) or not getattr(overlay,'minimap_enabled',True):
                    self._advisor_close_search();continue
                visible=visible and bool(nav)
            if visible:
                move_window(top,rect,getattr(self,'_advisor_map_height',302))
                if top.state()=='withdrawn':
                    if getattr(top,'_advisor_passive',False):
                        from advisor_hud import show_passive
                        show_passive(top,self._map_search_hotspot.user)
                    else:
                        top.deiconify();top.lift()
            elif top.state()!='withdrawn':top.withdraw()

    def _advisor_restore_cursor(self):
        self._advisor_pointer_override=self._advisor_alive(self._advisor_window) or self._advisor_alive(self._advisor_search)
        focus = getattr(self, '_edit_focus', None)
        if focus is not None:
            self._advisor_input_owned = self._advisor_alive(self._advisor_search)
            focus.queue()
        elif self._advisor_alive(self._advisor_search):
            self._basic_typing=True
        elif getattr(self,'_advisor_input_owned',False):
            self._basic_typing=bool(getattr(self,'_advisor_typing_before',False));self._advisor_input_owned=False

    def _advisor_close_search(self,restore_focus=True):
        pending=getattr(self,'_advisor_search_due',None)
        if pending:
            try:self.root.after_cancel(pending)
            except tk.TclError:pass
        self._advisor_search_due=None
        top=self._advisor_search
        if self._advisor_alive(top):
            if restore_focus:
                from advisor_hud import return_to_game
                return_to_game(self,top)
            if top is getattr(self,'_advisor_search_cache',None):
                top.withdraw()
            else:
                top.destroy()
        self._advisor_search=None;self._advisor_search_hwnd=None
        self._advisor_search_rows=();self._advisor_search_signature=None
        self._advisor_search_roster=None
        self._advisor_restore_cursor()

    def _advisor_construction_click(self,x,y):
        from construction_overlay import construction_list_click
        from hud_compositor import input_frame
        overlay=getattr(self,'overlay',None)
        shown=input_frame(overlay)
        all_canvases=[('canvas',getattr(overlay,'canvas',None)),*getattr(overlay,'_split_canvases',{}).items()]
        for player,canvas in all_canvases:
            if canvas is None:continue
            if not canvas.winfo_manager():continue
            dx,dy,_,_=getattr(canvas,'_viewport_geometry',(0,0,0,0))
            if shown is overlay:
                clicked=construction_list_click(canvas,x-dx,y-dy)
            else:
                displayed=shown.canvas if player=='canvas' else shown._split_canvases.get(player)
                visible=getattr(displayed,'_construction_list_hits',())
                clicked=construction_list_click(canvas,x-dx,y-dy,visible)
            if clicked:
                self._hud_last_signature=None;self._hud_quick_signature=None;return True
        return False

    def open_advisor_details(self):
        if hasattr(self,'close_garrison'):self.close_garrison()
        from advisor_hud import make_window,show_window,DetailPanel,QuietScrollbar,panel_button,BG as HUD_BG,TEXT as HUD_TEXT,GOLD as HUD_GOLD,RULE,FACE
        if self._advisor_alive(self._advisor_window):show_window(self._advisor_window);return
        self._advisor_window=make_window(self,'设施情报  Ctrl+I',self._advisor_close_details,'details',460,350)
        top=self._advisor_window
        row=tk.Frame(top,bg=HUD_BG);row.pack(fill='x',padx=20,pady=(0,6))
        self._advisor_player=tk.StringVar(master=self.root,value='P1')
        marks={}
        def select(player):
            self._advisor_player.set(player)
            for key,mark in marks.items():mark.configure(bg=HUD_GOLD if key==player else RULE)
            self._advisor_select_nearby()
        for player in ('P1','P2'):
            column=tk.Frame(row,bg=HUD_BG);column.pack(side='left',padx=(0,6))
            panel_button(column,player,lambda value=player:select(value)).pack()
            mark=tk.Frame(column,bg=HUD_GOLD if player=='P1' else RULE,height=1);mark.pack(fill='x');marks[player]=mark
        panel_button(row,tr('刷新'),self._advisor_select_nearby).pack(side='left',padx=(4,0))
        panel_button(row,tr('交互条件'),self._advisor_query_lock).pack(side='right')
        tk.Frame(top,bg=RULE,height=1).pack(fill='x',padx=20)
        body=tk.Frame(top,bg=HUD_BG);body.pack(fill='both',expand=True,pady=(0,8))
        self._advisor_detail_text=DetailPanel(body,icon_pack=getattr(self.overlay,'minimap_icon_pack','style_1'))
        scroll=QuietScrollbar(body,command=self._advisor_detail_text.yview)
        self._advisor_detail_scroll=scroll
        def position(first,last):
            scroll.set(first,last)
            if float(first)>0 or float(last)<.999:
                if not scroll.winfo_manager():scroll.pack(side='right',fill='y')
            elif scroll.winfo_manager():scroll.pack_forget()
        self._advisor_detail_text.configure(yscrollcommand=position)
        self._advisor_detail_text.pack(side='left',fill='both',expand=True)
        self._advisor_request=None;self._advisor_detail_signature=None;self._advisor_pointer_override=True
        self._advisor_epoch+=1;self._advisor_due=0;self._advisor_facts={}
        self._advisor_ui_scope=self._advisor_context()
        top.protocol('WM_DELETE_WINDOW',self._advisor_close_details)
        self._advisor_update_details(getattr(self,'_latest_hud_status',None) or {})
        show_window(top)
        self._advisor_wake()

    def _advisor_close_details(self,restore_focus=True):
        if self._advisor_alive(self._advisor_window):
            if restore_focus:
                from advisor_hud import return_to_game
                return_to_game(self,self._advisor_window)
            self._advisor_window.destroy()
        self._advisor_window=None;self._advisor_request=None;self._advisor_lock_requested=False
        self._advisor_restore_cursor()
        self._advisor_epoch+=1;self._advisor_facts={}

    def _advisor_select_nearby(self):
        self._advisor_request=None;self._advisor_lock_requested=False;self._advisor_due=0
        self._advisor_epoch+=1;self._advisor_facts={};self._advisor_wake()

    def _advisor_query_lock(self):
        self._advisor_lock_requested=True;self._advisor_due=0;self._advisor_wake()

    def _advisor_update_details(self,status):
        from advisor_hud import detail_sections,detail_layout,move_window
        facts=self._advisor_facts;row=facts.get('detail')
        player=getattr(self,'_advisor_player',None)
        selected=int(player.get()[1]) if player is not None else 1
        view=next((v for v in status.get('views',()) if v.get('player')==selected),None)
        if row and view and finite(view.get('player_x')):row=dict(row,player_x=view['player_x'])
        sections=tuple((tag,tr(value)) for tag,value in detail_sections(row,status,getattr(self,'_hud_pause_hidden',False)))
        layout=detail_layout(row,status,getattr(self,'_hud_pause_hidden',False));box=self._advisor_detail_text
        signature=(sections,layout)
        if signature!=getattr(self,'_advisor_detail_signature',None):
            self._advisor_detail_signature=signature
            if hasattr(box,'render'):
                box.render(layout,sections)
                top=getattr(self,'_advisor_window',None)
                if self._advisor_alive(top):
                    top.update_idletasks()
                    top._advisor_requested_size=(460,min(590,box.content_height+104))
                    move_window(top,getattr(self,'_hud_window_state',None),getattr(self,'_advisor_map_height',302))
            else:
                # Existing diagnostic/UI test adapters still accept semantic text.
                box.configure(state='normal');box.delete('1.0','end')
                for tag,value in sections:box.insert('end',value+'\n',tag)
                box.configure(state='disabled')

    def prepare_advisor_search(self):
        from advisor_hud import make_window,SearchResults,QuietScrollbar,panel_button,BG as HUD_BG,TEXT as HUD_TEXT,MUTED as HUD_MUTED,RULE,FACE
        from ui_language import current_language
        language=current_language()
        prior=getattr(self,'_advisor_search_cache',None)
        if self._advisor_alive(prior):
            if prior._advisor_language==language:return prior
            prior.destroy()
        top=self._advisor_search_cache=make_window(self,tr('搜索地点'),self._advisor_close_search,'search',560,432)
        top._advisor_language=language
        row=tk.Frame(top,bg='#243039',highlightbackground=RULE,highlightthickness=1);row.pack(fill='x',padx=20,pady=(4,12))
        tk.Label(row,text='⌕',font=('Segoe UI',-23),bg='#243039',fg=HUD_MUTED).pack(side='left',padx=(10,6))
        query = self._advisor_query = tk.StringVar(master=self.root)
        entry=tk.Entry(row,textvariable=query,bg='#243039',fg=HUD_TEXT,
            insertbackground=HUD_TEXT,relief='flat',font=(FACE,-16));entry.pack(side='left',fill='x',expand=True,ipady=9,padx=(0,12))
        self._advisor_entry=entry
        def focus_entry(_):
            if getattr(top,'_advisor_passive',False):
                from advisor_hud import show_window
                top.after_idle(lambda: show_window(top,entry) if self._advisor_search is top else None)
        entry.bind('<Button-1>',focus_entry,add='+')
        from crownwatch_ui.text_entry import clear_affordance
        self._advisor_search_clear = clear_affordance(row, entry, self._advisor_query,
            background='#243039', foreground=HUD_TEXT, font=(FACE,-17,'bold'))
        summary=tk.Frame(top,bg=HUD_BG);summary.pack(fill='x',padx=24,pady=(0,7))
        self._advisor_search_status=tk.Label(summary,text='',bg=HUD_BG,fg=HUD_MUTED,font=(FACE,-13))
        self._advisor_search_status.pack(side='left')
        tk.Label(summary,text=tr('方向 / 距离'),bg=HUD_BG,fg=HUD_MUTED,font=(FACE,-13)).pack(side='right',padx=(0,8))
        frame=tk.Frame(top,bg=HUD_BG);frame.pack(fill='both',expand=True,padx=8)
        self._advisor_results=SearchResults(frame)
        scroll=QuietScrollbar(frame,command=self._advisor_results.yview);scroll.pack(side='right',fill='y')
        self._advisor_results.configure(yscrollcommand=scroll.set);self._advisor_results.pack(side='left',fill='both',expand=True)
        tk.Frame(top,bg=RULE,height=1).pack(fill='x',padx=20,pady=(4,0))
        footer=tk.Frame(top,bg=HUD_BG);footer.pack(fill='x',padx=20,pady=9)
        tk.Label(footer,text=tr('名称 · 拼音 · 首字母'),bg=HUD_BG,fg=HUD_MUTED,font=(FACE,-13)).pack(side='left')
        panel_button(footer,tr('定位')+'  ↵',self._advisor_activate_result,primary=True).pack(side='right')
        self._advisor_search_rows=();self._advisor_search_signature=None
        self._advisor_results.bind('<Double-Button-1>',lambda _:self._advisor_activate_result())
        self._advisor_results.bind('<<ListboxSelect>>',lambda _:self._advisor_focus())
        self._advisor_results.bind('<Return>',lambda _:self._advisor_activate_result())
        entry.bind('<Return>',lambda _:self._advisor_activate_result())
        entry.bind('<Down>',lambda _:self._advisor_results.focus_set())
        trace=query.trace_add('write',lambda *_:self._advisor_queue_search())
        def remove_query_trace(event):
            if event.widget is top:
                query.trace_remove('write',trace)
        top.bind('<Destroy>',remove_query_trace,add='+')
        top.protocol('WM_DELETE_WINDOW',self._advisor_close_search)
        return top

    def open_advisor_search(self):
        from advisor_hud import move_window,panel_hwnd,show_passive,show_window
        from map_clock_hud import navigation_height
        from win32_bindings import fullscreen_client
        if self._advisor_alive(self._advisor_search):
            if not getattr(self._advisor_search,'_advisor_passive',False):
                show_window(self._advisor_search,self._advisor_entry)
            return
        top=self.prepare_advisor_search()
        self._advisor_query.set('')
        self._advisor_search=top
        self._advisor_typing_before=bool(getattr(self,'_basic_typing',False));self._basic_typing=True;self._advisor_pointer_override=True;self._advisor_input_owned=True
        self._advisor_ui_scope=self._advisor_context()
        status=getattr(self,'_latest_hud_status',None) or {}
        rect=getattr(self,'_hud_window_state',None)
        self._advisor_map_height=navigation_height(rect[3] if rect else 0,
            getattr(self.overlay,'minimap_mode','panorama'),getattr(self.overlay,'minimap_zoom',1.),
            len(status.get('views',()))>1)
        move_window(top,rect,self._advisor_map_height)
        self._advisor_update_search(status)
        hotspot=getattr(self,'_map_search_hotspot',None)
        user=hotspot.user if hotspot is not None else None
        if user is not None and fullscreen_client(user,rect):
            self._advisor_search_hwnd=show_passive(top,user)
        else:
            show_window(top,self._advisor_entry)
            self._advisor_search_hwnd=panel_hwnd(top,user) if user is not None else None
        self._advisor_wake()

    def _advisor_queue_search(self):
        if not self._advisor_alive(self._advisor_search):return
        pending=getattr(self,'_advisor_search_due',None)
        if pending:
            try:self.root.after_cancel(pending)
            except tk.TclError:pass
        def update():
            self._advisor_search_due=None
            if self._advisor_alive(self._advisor_search):self._advisor_update_search(getattr(self,'_latest_hud_status',None) or {})
        self._advisor_search_due=self.root.after(85,update)

    def _advisor_activate_result(self):
        pending=getattr(self,'_advisor_search_due',None)
        if pending is not None:
            self.root.after_cancel(pending)
            self._advisor_search_due=None
            self._advisor_update_search(getattr(self,'_latest_hud_status',None) or {})
        if self._advisor_focus():self._advisor_close_search()

    def _advisor_update_search(self,status):
        options=getattr(self,'_hud_options',{});nav=status.get('navigation')
        query=self._advisor_query.get()
        data=nav or {}
        explored=(data.get('_fog_ranges',data.get('explored_ranges')) if options.get('map_fog') else None)
        key=(data.get('_scope'),data.get('_targets'),explored,query,
             *(options.get(k) for k in ('map_master','minimap','map_fog','map_categories','map_zero_level','map_trees')))
        cache=getattr(self,'_advisor_search_roster',None)
        if cache is None or cache[0]!=key:
            matches=filtered_locations(nav,options,query)
            self._advisor_search_roster=(key,matches[:128],len(matches))
        _,places,count=self._advisor_search_roster
        origin=data.get('player_x')
        rows=tuple(dict(row,distance=row['x']-origin if finite(origin) else None) for row in places)
        signature=tuple((r['target'],r['scope'],tr(r['name']),direction_text(r['distance'])) for r in rows)
        if signature!=self._advisor_search_signature:
            old=self._advisor_selected_search();self._advisor_search_signature=signature
            self._advisor_search_rows=rows;box=self._advisor_results
            selected=next((i for i,row in enumerate(rows) if old and old['target']==row['target'] and old['scope']==row['scope']),0 if rows else None)
            if hasattr(box,'set_rows'):
                box.set_rows(tuple(dict(row,name=tr(row['name']),direction=tr(direction_text(row['distance']))) for row in rows),selected)
            else:
                box.delete(0,'end')
                for i,row in enumerate(rows):
                    box.insert('end',tr(row['name'])+'    '+tr(direction_text(row['distance'])))
                    if i==selected:box.selection_set(i)
        caption=f'本岛地点 {count}'+(' · 最近128处' if count>128 else '')
        caption=tr('地图已关闭' if not options.get('map_master',True) or not options.get('minimap',True) else caption)
        if self._advisor_search_status.cget('text')!=caption:self._advisor_search_status.configure(text=caption)

    def _advisor_selected_search(self):
        selected=self._advisor_results.curselection()
        return self._advisor_search_rows[selected[0]] if selected and selected[0]<len(self._advisor_search_rows) else None

    def _advisor_current_selection(self):
        row=self._advisor_selected_search()
        if not row:return None
        allowed=filtered_locations((getattr(self,'_latest_hud_status',None) or {}).get('navigation'),getattr(self,'_hud_options',{}))
        from map_focus_hud import site_identity
        identity=site_identity(row['target'])
        return next((r for r in allowed if r['scope']==row['scope'] and site_identity(r['target'])==identity),None)

    def _advisor_focus(self):
        row=self._advisor_current_selection()
        if not row:return False
        from map_focus_hud import LOCATOR_SECONDS
        now=time.monotonic()
        identity=(row['target'],row['scope'])
        previous=getattr(self.overlay,'advisor_focus',None)
        if previous and previous[:2]==identity and previous[2]-now>LOCATOR_SECONDS-.42:
            return True
        nav=(self._latest_hud_status or {}).get('navigation');zoom=self.minimap_zoom.get()
        if not self.overlay.map_pan.focus(nav,zoom,row['x'],now):
            return False
        self.overlay.map_popup=None
        self.overlay.advisor_focus=(*identity,now+LOCATOR_SECONDS)
        if getattr(self.overlay,'map_rest',None):self.overlay.map_rest.wake()
        self._hud_last_signature=None
        self._hud_content_due=self._hud_next_static_draw=0.
        self._map_locator_dirty=True
        from software_sound import play_ui
        play_ui(self,'map_located')
        return True

    def show_enemy_composition(self,kinds,scope):
        nav=(getattr(self,'_latest_hud_status',None) or {}).get('navigation')
        if not nav or nav.get('_scope')!=scope or not getattr(self.overlay,'advisor_enemy_types',False):return
        if not getattr(self.overlay,'map_master_enabled',True) or not getattr(self.overlay,'minimap_enabled',True):return
        from advisor_model import enemy_group_caption
        self.overlay.notify_workshop(enemy_group_caption(kinds),False)

    def _advisor_search_detail(self):
        row=self._advisor_current_selection()
        if not row:return
        self.open_advisor_details();self._advisor_request=(row['target'],int(self._advisor_player.get()[1]))
        self._advisor_epoch+=1;self._advisor_due=0;self._advisor_facts={};self._advisor_wake()
