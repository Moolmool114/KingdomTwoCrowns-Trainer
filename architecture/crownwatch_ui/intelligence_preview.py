"""Native, on-demand HUD previews with a fixed sample island."""
import time

from advisor_model import draw_skill_status
from advisor_overlay import draw_frontline
from campaign_hud import draw_campaign
from construction_overlay import draw_construction, draw_construction_lists
from hud_support import RetainedHUDCanvas
from map_clock_hud import draw_navigation, navigation_height
from ui_language import current_language, tr
from warning_wave import clear_warning_waves, draw_warning_waves

from .building_preview import FONT, draw_terrain
from .detail_widgets import watch
from .layout import AMBER, INSET, action


FRONT = {'右侧': dict(phase='urgent', low=True, hp=130, maximum=400, enemies=9, distance=18)}
CONSTRUCTION = (
    dict(uid=201,name='箭塔',x=-13.,percent=67,assigned=1,queued_workers=0),
    dict(uid=203,name='箭塔',x=-59.,percent=12,assigned=0,queued_workers=0),
    dict(uid=202,name='城墙',x=61.,percent=28,assigned=2,queued_workers=1),
)
FACILITIES = (dict(uid=301,x=24.,stable=False,count=4,capacity=6),
              dict(uid=302,x=-22.,stable=True,count=2,capacity=3))
WAVE_STAGES = (('yellow','early'),('red','urgent'),('black','breach'))
ISLAND = dict(
    bounds=(-90.,90.),player_x=0.,cam_x=0.,cam_w=66.,season=1,
    markers=(('流民营',-59.,'#ed6f76'),('马厩',-22.,'#b2bd92'),('王城',0.,'#edc872'),
             ('农庄',24.,'#9ccf83'),('传送门',73.,'#c288e4')),
    forests=((-88.,-64.),(43.,64.)), camp_counts=((-59.,2),),
    enemies=((52.,False),(54.,False),(59.,True)),enemy_types=((52.,False,0),(54.,False,4),(59.,True,7)),
    front_walls={'左侧':{'hp':350,'peak_max_hp':400},'右侧':{'hp':130,'peak_max_hp':400}},
)


class IntelligencePreview:
    def __init__(self, ui, parent):
        self.ui = ui
        self.owner = ui.owner
        self.vars = self.owner.advisor_vars
        self.campaign = self.owner._campaign_vars
        self.canvas = canvas = RetainedHUDCanvas(parent,bg=INSET,height=432,highlightthickness=0,bd=0)
        canvas._desktop_keep_art = canvas._static_advisor_preview = True
        canvas.pack(fill='x')
        self.wave = action(parent,'播放预警波',self.play_wave,accent=AMBER,pad=8,height=3)
        self.wave._feature_search_exclude = True
        self.wave.pack(anchor='e',pady=(5,0))
        self.signature = None
        self.awaiting_view = True
        self.serial = 0
        self.bounds = None
        self.facility_background = self.owner.facility_text_background
        for variable in (*self.vars.values(), *self.campaign.values(), self.owner._campaign_mode_var,self.facility_background):
            watch(variable,canvas,lambda *_:ui.queue_previews('intelligence'))
        for event in ('<Configure>','<Map>'):
            canvas.bind(event,lambda _:ui.queue_previews('intelligence'),add='+')
        canvas.bind('<Unmap>',lambda _:clear_warning_waves(canvas),add='+')

    def visible_in_view(self):
        canvas, viewport = self.canvas, self.ui.viewport
        if not canvas.winfo_viewable():
            return False
        y = canvas.winfo_rooty()-viewport.winfo_rooty()
        return y < viewport.winfo_height() and y+canvas.winfo_height() > 0

    def refresh(self,*,extent=None):
        c = self.canvas
        w,h = extent or (c.winfo_width(),c.winfo_height())
        if w < 200 or h < 160 or (extent is None and not self.visible_in_view()):
            self.awaiting_view = True
            return
        self.awaiting_view = False
        flags = {key:variable.get() for key,variable in self.vars.items()}
        campaign = {key:variable.get() for key,variable in self.campaign.items()}
        mode = self.owner._campaign_mode_var.get()
        map_height = navigation_height(w,'panorama',1.)
        landscape = 302 if flags['construction_list'] else 192
        report_area = (306 if mode=='panel' else 96) if campaign.get('battle') else 0
        if campaign.get('blessings'):
            report_area += 70 if not report_area else 30
        desired = map_height+landscape+report_area
        if h != desired:
            c.configure(height=desired)
            h=desired
        facility_background=bool(self.facility_background.get())
        signature = (w,h,self.ui.theme,current_language(),tuple(flags.items()),tuple(campaign.items()),mode,facility_background)
        if signature == self.signature:
            return
        self.signature = signature
        clear_warning_waves(c)
        c.begin_frame()
        try:
            camera_y = landscape-25
            draw_terrain(c,w,h,self.ui.theme,((w*.44,'箭塔'),(w*.68,'王城')),ground=camera_y-35)
            visible = draw_construction(c, (dict(CONSTRUCTION[0],sx=w*.44),), (0,),
                                        lambda _:camera_y,FONT) if flags['construction'] else ()
            blocked = []
            if flags['skills']:
                skills = {1:(dict(ready=True),dict(ready=False))}
                draw_skill_status(c,dict(advisor=dict(skills=skills)),w,42,FONT,x=18)
                blocked.append((16,29,min(w*.50,160),55))
            if flags['staff']:
                staff_y = 68 if flags['skills'] else 42
                staff_right = min(w*.52,245)
                c.create_rectangle(15,staff_y-12,staff_right,staff_y+12,fill='#201d20',outline='#715744')
                c.create_text(23,staff_y,text=tr('发现施工 · 暂无工匠'),anchor='w',fill='#e0c17d',font=(FONT,-12),tags='advisor_preview_staff')
                blocked.append((15,staff_y-12,staff_right,staff_y+12))
            draw_frontline(c, FRONT if flags['frontline'] else {},w,150,FONT,blocked=blocked)
            blocked.extend(getattr(c,'_advisor_frontline_bounds',{}).values())
            if report_area:
                c.create_rectangle(0,landscape,w,landscape+report_area,fill='#17212b',outline='')
            draw_navigation(c,ISLAND,w,h,FONT,True,False,theme=self.ui.theme,enemy_types=flags['enemy_types'],
                            facility_stock=FACILITIES if flags['facilities'] else (),
                            facility_text_background=facility_background)
            report = None
            if campaign.get('battle'):
                report = dict(token='preview',scope=('preview',),expanded=mode=='panel',
                              row=dict(island=1,day=18,result='夜间交战结束',seconds=74,peak=9,
                                       counters={'enemy_kills':9},events={'dead':{'archer':1}}))
            blessings = (dict(name='弓箭手祝福',status='已激活',days=2),) if campaign.get('blessings') else ()
            draw_campaign(c,report,blessings,w,h,FONT,top=landscape+8,
                          map_height=map_height,blessings_expanded=False)
            self.bounds = getattr(c,'_minimap_wave_bounds',None)
        finally:
            c.end_frame()
        blocked.append((0,landscape-55,w,h))
        draw_construction_lists(c,CONSTRUCTION if flags['construction_list'] else (),w,h,FONT,
                                player_x=0,top=148,blocked=blocked,visible_uids=visible)
        self.wave.configure(state='normal' if flags['frontline_effect'] and self.bounds else 'disabled')

    def play_wave(self):
        canvas = self.canvas
        if not self.visible_in_view() or not self.bounds or not self.vars['frontline_effect'].get():
            return
        self.serial += 1
        now = time.monotonic()
        draw_warning_waves(canvas,{},self.bounds,True,scope='preview',now=now)
        color,phase = WAVE_STAGES[(self.serial-1)%len(WAVE_STAGES)]
        draw_warning_waves(canvas,{'右侧':dict(phase=phase,waves=((color,self.serial,now),))},
                           self.bounds,True,scope='preview',now=now)
