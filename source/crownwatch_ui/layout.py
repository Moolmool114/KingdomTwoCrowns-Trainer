"""Native layout, scrolling and samples from the approved v4 review."""
from dataclasses import dataclass, field
from time import monotonic
import tkinter as tk

from PIL import ImageTk
from building_card_hud import CARD_FIELDS, CardOptions
from map_clock_hud import MAP_MODE_LABELS, draw_navigation, navigation_height
from map_icon_assets import REGISTRY
from pixel_map_art import landmark_sprite, make_landscape
from ui_language import current_language

from .building_preview import FONT, draw_card, draw_gallery_case, draw_terrain
from .detail_widgets import (Flow, OutlinedButton, RoundedRow, caption_parts, caret,
                             color_transition, control_border, ease_in_out, hover_feedback, mix as rgb_mix, show_art)
from .icon_motion import attach_icon
from .search_highlight import SearchHighlight, matching_pattern, visible_caption
from .sprite_art import BARE_KEY, split_hotkey

BG, PANEL, LINE = '#0b0f19', '#10162a', '#27304a'
INSET, BUTTON = '#0a0f1c', '#1b2440'
INK, MUTED, LOW = '#e8ebf3', '#93a0bb', '#7d8aaa'
GOLD, GREEN, RED, BLUE = '#f0b429', '#2fbf8a', '#e5566b', '#60a5fa'
SKY, HUD, AMBER, MAP = '#38bdf8', '#ef6073', '#f59e0b', '#3b82f6'
TEAL, MINT, VIOLET = '#2dd4bf', '#22b07d', '#a78bfa'
TAB_COLORS = dict(general=BLUE, overlays=HUD, campaign=MINT, challenge=RED, devtools=GOLD)
TAB_LABELS = dict(general='通用与基础辅助', overlays='HUD 专区', campaign='战役模式专区', challenge='挑战岛极限专区', devtools='开发者工坊')
THEMES = {
    'medieval': ('欧洲经典','#f0b429'), 'shogun': ('幕府时代','#f68b83'),
    'dead_lands': ('死亡之地','#c9a7fb'), 'norse_lands': ('北欧深处','#7ad4f5'),
    'call_of_olympus': ('奥林匹斯','#f0c477'),
    'pharaoh_lands': ('法老之地','#ebc686'),
}
THEME_ICONS = dict(zip(THEMES,('🏰','⛩️','💀','🛡️','⚡','pyramid')))
GENERAL = (
    ('speed', '速度', '移动速度', '君主坐骑与友方 NPC', SKY, 'spark'),
    ('supply', '人口与补给', '人口与远程补给', '难民 · 招募 · 购买', TEAL, 'villagers'),
    ('ruler', '君主与坐骑', '君主与坐骑', '生存与技能', GOLD, '👑'),
    ('resources', '金币与国库', '金币与国库', '消费 · 金币 · 宝石', AMBER, 'coins'),
    ('defense', '防御与建设', '防御工程与极速建设', '城墙 · 速建 · 武器', MINT, 'shield'),
    ('environment', '环境与战术', '环境战术与开发者控制台', '昼夜 · 营地', VIOLET, 'sun'),
    ('wallet', '钱袋与互通', '钱袋与国库互通', '容量 · 补给', AMBER, 'treasury'),
    ('interface', '界面与鼠标', '界面与鼠标', '游戏内指针', TEAL, 'cursor'),
)
OVERLAYS = (
    ('hud', 'HUD', '游戏内像素 HUD', '战斗 · 资产 · 建筑信息卡', HUD, 'bars'),
    ('intelligence', '岛屿情报', '岛屿情报', '设施情报  Ctrl+I', AMBER, 'radar'),
    ('navigation', '地图', '岛屿导航', '样式 · 图层 · 分类 · 图标', MAP, 'map'),
    ('wheel', '轮盘', '自定义轮盘', '快捷键 · 功能槽位', VIOLET, 'cycle'),
)
CAMPAIGN = (
    ('pharaoh','法老之地','法老之地 · 七岛进度','当前岛屿 · 任务阶段','#ebc686','pyramid'),
    ('companions','伙伴与保全','核心战役伙伴与贤者科技保全','猎犬 · 隐士',TEAL,'hound'),
    ('voyage','航海与科技','跨岛航海远征与王权神庙','航行 · 科技',SKY,'dock'),
)
CHALLENGE = (
    ('mounts','伴生物与坐骑','随行伴生物与坐骑保障','防盗 · 特技','#fb7185','hound'),
    ('rules','规则豁免','苛刻规则破除与特异机制豁免','骷髅岛',AMBER,'clock'),
)
WORKSHOP = (
    ('timecam','变速与机位','游戏变速与机位运镜','流速 · 镜头 · 广角',SKY,'clock'),
    ('visuals','照明与规则','照明透视与规则总闸','视口 · 天数 · 帧率',AMBER,'radar'),
    ('arena','斗蛐蛐','斗蛐蛐','生成 · 编组 · 移除',GOLD,'villagers'),
    ('buildings','建筑编辑','建筑编辑','等级、耐久与施工',GOLD,'hammer'),
    ('teleport','全图瞬移','全图定点瞬移','基地 · 地标 · DLC',MAP,'waypoint'),
    ('unlocks','时代与神像','时代与全神像解锁','文明 · 祝福 · 英雄',GOLD,'altar'),
    ('director','昼夜与环境','昼夜与环境导演','推进 · 伐木 · 天象',MINT,'sun'),
    ('decay','衰败与防线','衰败与防线管控','建筑 · 驻军 · 衰败','#8b5cf6','shield'),
    ('olympus','奥林匹斯','奥林匹斯的召唤 DLC 专属','木马 · 九头蛇 · 圣山',RED,'harness'),
)
SECTIONS = dict(general=GENERAL,overlays=OVERLAYS,campaign=CAMPAIGN,challenge=CHALLENGE,devtools=WORKSHOP)
OPEN = {'speed','hud','navigation','ruler','companions','mounts','rules','timecam'}
HUD_GROUPS = (
    ('战斗预警', ('boss_bar_enabled','greed_bar_enabled','boss_radar_enabled','boss_sound_enabled')),
    ('王国与资产', ('citizen_bar_enabled','structure_bar_enabled','stats_hud_enabled','hotkey_deck_enabled')),
    ('君主与环境', ('stamina_bar_enabled','clock_enabled','minimap_enabled')),
    ('提示与范围', ('payment_hint','hermit_hint','upgrade_hint','upgrade_cleared_only')),
    ('显示行为', ('merge_bars_enabled','hud_hide_on_menu')),
)
CATEGORY_COLORS = dict(zip(
    ('王国建筑','商店与经济','人口与伙伴','坐骑','神像与任务','航行设施','传送设施','敌方据点','未分类'),
    (GOLD,AMBER,TEAL,VIOLET,MAP,SKY,'#ec4899',RED,MUTED)))
CATEGORY_ICONS = dict(zip(CATEGORY_COLORS,('🏰','💰','👥','🐎','✦','⚓','🔮','💀','❔')))
WORKSHOP_ICONS = {
    '暂停游戏':'⏸️','冻结游戏时间':'❄️','自由镜头':'🎥','合并双人镜头':'👥',
    '森林照明':'🌲','驱散环境云雾':'🌫️','投币目标高亮':'🪙','显示钱袋':'👛',
    '显示天数横幅':'📅','实时游戏帧率':'📊','停止魔物刷新':'👹',
    '自动撒币':'🪙','金币吸收':'💰','降低一级':'⬇️','刷新建筑':'🔄',
}
FEATURE_ICONS = {'ruler_no_cooldown':'staff','pike_durability':'guard','ninja_durability':'swords',
                 'berserker_durability':'shield','catapult_safe':'workshop','preserve_camps':'camp',
                 'treasury_link':'treasury','wallet_capacity':'coins','fast_beggars':'camp',
                 'archers_no_queue':'archer','worker_courage':'hammer','fast_coins':'coins','coins_stay_dry':'dock'}
CHIP_ICONS = {'boss_hud_enabled':'bars','boss_radar_enabled':'radar','boss_sound_enabled':'signal','hud_refresh_auto':'controls',
              'hud_hide_on_menu':'panels','payment_hint':'coins','hermit_hint':'hermit','upgrade_hint':'hammer',
              'upgrade_cleared_only':'flag','map_master_enabled':'map','minimap_enemies':'beast',
              'minimap_workers':'hammer','minimap_farmers':'scythe','minimap_trees':'forest',
              'minimap_wall_health':'wall','information_enabled':'bars','minimap_fog':'radar',
              'minimap_auto_fold':'panels','card_durability':'shield','card_work':'hammer',
              'card_cost':'coins','card_hermit':'hermit','ui_motion':'spark'}
FOLD_GUTTERS = 14


def face(size=14, bold=False):
    return FONT, -size, 'bold' if bold else 'normal'


def text(parent,value='',*, fg=INK, bg=None, size=14,bold=False,anchor='w',glyph='',art_color=None,**kwargs):
    mark,caption = caption_parts(value)
    caption,hotkey = split_hotkey(caption)
    label = tk.Label(parent,text=caption,fg=fg,bg=bg or parent.cget('bg'),font=face(size,bold),anchor=anchor,**kwargs)
    if mark or glyph or hotkey:
        extent = min(20,size+2)
        color = art_color or fg
        show_art(label,parent._root()._review_icons.icon(mark or glyph,extent,color,hotkey=hotkey))
        label._review_symbol = mark or glyph or 'badge',color,extent if mark or glyph else None
    label._review_key = hotkey
    return label


def action(parent,label,command=None,*,accent=None,pad=11,height=5,selected=False,disabled=False,wrap=0,size=13,glyph='',key_hint=''):
    mark,caption = caption_parts(label)
    caption,hotkey = split_hotkey(caption)
    hotkey = key_hint or hotkey
    fill = rgb_mix(PANEL,accent,.16) if accent else BUTTON
    if selected and accent:
        fill = rgb_mix(PANEL,accent,.25)
    within_row = isinstance(parent.master,RoundedRow)
    kind = tk.Button if within_row else OutlinedButton
    rim = accent if selected and accent else rgb_mix(PANEL,accent,.5) if accent else rgb_mix(LINE,MUTED,.22)
    button = kind(parent,text=caption,command=command,bg=fill,fg=accent or INK,
                     activebackground=rgb_mix(fill,accent or BLUE,.20),activeforeground=INK,
                     disabledforeground=LOW,highlightbackground=LINE if within_row else rim,
                     highlightcolor=accent or BLUE,highlightthickness=1,bd=0,relief='flat',
                     state='disabled' if disabled else 'normal',font=face(size,True),
                     cursor='arrow' if disabled else 'hand2',padx=pad,pady=height,wraplength=wrap)
    motif = mark or glyph
    if motif or hotkey:
        tone = accent or BLUE
        show_art(button,parent._root()._review_icons.icon(motif,color=tone,on=not disabled,hotkey=hotkey))
        icon = attach_icon(button,motif or 'badge',tone,17 if motif else None)
        if command is not None:
            def press():
                if icon.selection is None:
                    icon.tap()
                command()
            button.configure(command=press)
    button._workspace_caption = label
    button._review_key = hotkey
    if not disabled:
        hover_feedback(parent._root()._review_motion,button,accent or BLUE)
    return button


def bind_wrap(label, container, padding):
    last_width = None
    def update(event):
        nonlocal last_width
        size = max(90,event.width-padding)
        if size != last_width:
            last_width = size
            label.configure(wraplength=size)
    container.bind('<Configure>',update,add='+')


@dataclass
class Page:
    key: str
    body: tk.Frame
    strip: tk.Frame
    intro: tk.Frame
    links: tk.Frame
    sections: dict = field(default_factory=dict)
    section_links: dict = field(default_factory=dict)
    feature_buttons: dict = field(default_factory=dict)
    speed_buttons: dict = field(default_factory=dict)
    hud_widgets: dict = field(default_factory=dict)
    map_icons: dict = field(default_factory=dict)
    card_canvas: tk.Canvas | None = None
    map_canvas: tk.Canvas | None = None
    intelligence_preview: object = None
    no_results: tk.Label | None = None
    selected_section: str = ''
    specialist: str = ''
    scroll_y: float = 0.
    extent: int = 0
    visible_extent: int = 1
    intro_height: int = 1
    intro_screen_y: int | None = None
    strip_origin: int | None = None
    strip_height: int = 0
    strip_bias: int = 0
    discard_scroll_bits: bool = False
    scroll_repaint: bool = False
    scroll_paint_job: str | None = None
    painted_top: int = 0
    layout_dirty: bool = True
    stack_job: str | None = None
    batching: bool = False


class Layout:
    def section_row(self, parent, label, hint=None, color=MUTED, *, glyph=''):
        line = tk.Frame(parent,bg=parent.cget('bg'))
        line.pack(fill='x',pady=(5,4))
        text(line,label,fg=color,size=13,bold=True,glyph=glyph).pack(side='left')
        if hint:
            if BARE_KEY.fullmatch(hint):
                badge = text(line,fg=color,size=12)
                show_art(badge,self.art.icon('',color=color,hotkey=hint))
                badge.pack(side='right')
            else:
                text(line,hint,fg=LOW,size=12).pack(side='right')
        return line


    def update_search_hint(self):
        if self.search.get() or self.window.focus_get()==self.entry:
            self.search_hint.place_forget()
        else:
            self.search_hint.place(in_=self.entry,x=0,rely=.5,anchor='w')


    def scroll_bar(self,operation,value,unit=None):
        if operation=='scroll':
            distance = self.viewport_height*.85 if unit=='pages' else 54
            self.scroll_wheel(int(value)*distance)
            return
        self.motion.cancel('scroll')
        self.wheel_target = None
        self.scroll_velocity = 0.
        self.index_override = ''
        fraction = float(value)
        if self.dragging_thumb or self.thumb_job is not None:
            self.thumb_fraction = fraction
            self.update_thumb(fraction*self.scroll_extent)
            self.schedule_thumb()
        else:
            self.scroll_to(fraction*self.scroll_extent)
            self.queue_view()


    def begin_thumb_drag(self,event):
        element = self.bar.identify(event.x,event.y)
        self.dragging_thumb = element.endswith(('thumb','grip')) or (event.num==2 and element.endswith('trough'))
        if self.dragging_thumb:
            self.note_scroll_input()
            self.motion.cancel('scroll')
            self.wheel_target = None
            self.scroll_velocity = 0.
            motion = getattr(self, 'scroll_motion', None)
            if motion is not None and motion.texture is not None:
                motion.hold_for_drag()


    def finish_thumb_drag(self,_event=None):
        if not self.dragging_thumb and self.thumb_job is None:
            return
        self.dragging_thumb = False
        if self.thumb_job is not None:
            self.window.after_cancel(self.thumb_job)
            self.commit_thumb()
        if self.page is not None:
            self.page.scroll_repaint = True
            motion = getattr(self, 'scroll_motion', None)
            if motion is not None:
                motion.drag_finished(self.scroll_top)
            self.queue_view(interactive=True)


    def cancel_thumb_drag(self,event=None):
        if event is not None and event.widget!=self.window:
            return
        pending = self.thumb_fraction is not None
        self.dragging_thumb = False
        self.thumb_fraction = None
        if self.thumb_job is not None:
            self.window.after_cancel(self.thumb_job)
            self.thumb_job = None
        if pending and self.bar.winfo_exists():
            self.update_thumb(self.scroll_top)

    def schedule_thumb(self):
        if self.thumb_job is None:
            self.thumb_job = self.window.after(16,self.commit_thumb)


    def commit_thumb(self):
        self.thumb_job = None
        fraction,self.thumb_fraction = self.thumb_fraction,None
        if fraction is not None:
            self.note_scroll_input()
            self.scroll_to(fraction*self.scroll_extent)


    def clamp_scroll_top(self,pixels):
        limit = max(0,self.scroll_extent-self.viewport_height)
        return min(limit,max(0,round(pixels)))


    def update_thumb(self,pixels):
        top = self.clamp_scroll_top(pixels)
        extent = self.scroll_extent
        thumb = top/extent,min(1.,(top+self.viewport_height)/extent)
        if thumb!=self.thumb_range:
            self.bar.set(*thumb)
            self.thumb_range = thumb


    def scroll_to(self,pixels):
        top = self.clamp_scroll_top(pixels)
        if top==self.scroll_top:
            return
        if 'scroll' not in self.motion.tracks and not self.dragging_thumb:
            waves=getattr(self,'waves',None)
            if waves is not None:waves.cancel()
        self.scroll_top = top
        owner = getattr(self,'owner',None)
        if owner is not None:
            owner._hud_ui_quiet_until = monotonic() + .12
        motion = getattr(self, 'scroll_motion', None)
        if motion is not None and motion.texture_active:
            motion.present_texture(top)
        self.queue_view(interactive='scroll' not in self.motion.tracks)


    def note_scroll_input(self):
        work = getattr(self, 'idle_work', None)
        if work is not None:
            work.bump()
        waves = getattr(self, 'waves', None)
        if waves is not None:
            waves.cancel()


    def resize_viewport(self,event):
        width_changed = event.width != getattr(self, '_workspace_view_width', None)
        if not width_changed and event.height == self.viewport_height:
            return
        if width_changed:
            self._workspace_view_width = event.width
            if self.page is not None:
                self.queue_stack(self.page)
        if self.dragging_thumb or self.thumb_job is not None:
            self.cancel_thumb_drag()
        self.viewport_height = event.height
        self.update_scroll_region()


    def wheel(self,event):
        if event.widget.winfo_toplevel()!=self.window:
            return
        ancestor = event.widget
        while ancestor is not None and ancestor not in (self.page.body,self.viewport):
            ancestor = ancestor.master
        if ancestor is not None:
            self.scroll_wheel(-event.delta/120*92)
            return 'break'


    def scroll_page_key(self,event,direction):
        if isinstance(event.widget,(tk.Entry,tk.Text,tk.Menu)) or event.widget.winfo_toplevel()!=self.window:
            return
        self.scroll_wheel(direction*max(60,self.viewport_height*.80))
        return 'break'


    def scroll_wheel(self,distance):
        if not distance:
            return
        self.note_scroll_input()
        if self.dragging_thumb or self.thumb_job is not None:
            self.cancel_thumb_drag()
        self.index_override = ''
        now = self.scroll_top
        pending = self.wheel_target if 'scroll' in self.motion.tracks else None
        velocity = self.scroll_velocity if pending is not None else 0.
        if pending is None or (pending-now)*distance<0:
            pending = now
            velocity = 0.
        total = self.scroll_extent
        limit = max(0,total-self.viewport_height)
        pending = max(now-420,min(now+420,pending))
        target = min(limit,max(0,pending+distance))
        if abs(now-target)<.5:
            self.motion.cancel('scroll')
            self.wheel_target = None
            self.scroll_velocity = 0.
            self.queue_view()
            return
        self.wheel_target = target
        duration = round(min(340,max(236,220+.20*abs(now-target))))
        self.move_scroll(now,target,duration,velocity)


    def move_scroll(self,start,target,duration,velocity=0.):
        distance = target-start
        seconds = duration/1000
        motion = getattr(self, 'scroll_motion', None)
        presenting = bool(motion is not None and motion.texture is not None and
                          self.motion.can_start() and
                          motion.prepare_wheel(duration))
        if motion is not None and motion.cover is not None and not presenting:
            if motion.mode == 'wheel':
                motion.abort()
        # Hermite interpolation allows a new same-direction input to retain its speed.
        lead = max(0.,min(2.25,velocity*seconds/distance)) if distance else 0.

        def paint(t):
            remainder = 1-t
            fraction = ease_in_out(t)+lead*t*remainder*remainder
            self.scroll_velocity = distance*remainder*(6*t+lead*(1-3*t))/seconds
            self.scroll_to(start+distance*fraction)
        def finish():
            self.wheel_target = None
            self.scroll_velocity = 0.
            self.page.scroll_repaint = True
            if presenting:
                motion.wheel_finished(target)
            self.queue_view(interactive=True)
        # The cover shows the clean glide.  Native geometry only needs to
        # settle underneath it so its painted endpoint can be captured.
        self.motion.animate('scroll',16 if presenting else duration,paint,finish,
                            curve=lambda value:value)


    def update_scroll_region(self,page=None):
        if self.page is None or (page is not None and page is not self.page):
            return
        page = self.page
        end = page.intro_height+page.visible_extent
        if page.no_results is not None:
            end += page.no_results.winfo_reqheight()
        self.scroll_extent = max(1,end)
        self.scroll_to(self.scroll_top)
        self.queue_view()


    def queue_view(self, *, interactive=False):
        if self.page is None:
            return
        if self.view_job is not None:
            if not interactive or getattr(self, 'view_interactive', False):
                return
            self.window.after_cancel(self.view_job)
        self.view_interactive = interactive
        self.view_job = (self.window.after(0, self.place_view) if interactive else
                         self.window.after_idle(self.place_view))


    def place_view(self):
        self.view_job = None
        self.view_interactive = False
        page = self.page
        top = self.scroll_top
        bottom = top+self.viewport_height
        moving = self.dragging_thumb or self.thumb_fraction is not None or 'scroll' in self.motion.tracks
        motion = getattr(self, 'scroll_motion', None)
        if motion is None or not motion.controls_thumb():
            self.update_thumb(top if self.thumb_fraction is None else self.thumb_fraction*self.scroll_extent)
        bias = page.strip_bias
        if page.layout_dirty and not self.dragging_thumb and top<page.painted_top and page.strip_origin is not None:
            # A fold that pulls the lower limit upward keeps the native surface anchored.
            bias = page.strip_origin-top
        if bias>self.viewport_height:
            bias = 0
        origin = top+bias
        height = max(self.viewport_height,self.scroll_extent+bias)
        if any(isinstance(key,tuple) and key[0]=='fold' for key in self.motion.tracks):
            height = max(height,page.strip_height,page.intro_height+page.extent+bias)
        delta = origin-page.strip_origin if page.strip_origin is not None else 0
        # A full-viewport jump has no visible pixels worth copying forward.
        jump = abs(delta)>=self.viewport_height
        if moving and abs(delta)>max(32,self.viewport_height//8):
            from .idle_work import paint_waiting
            # A move can otherwise copy pixels from the preceding, still dirty move.
            jump = jump or paint_waiting()
        discard = height==page.strip_height and jump
        if discard!=page.discard_scroll_bits:
            from .native_scroll import set_copy_policy
            page.strip._scroll_clip_installed = set_copy_policy(page.strip, discard)
            page.discard_scroll_bits = discard
        if page.strip_origin is None or height!=page.strip_height:
            page.strip.place(x=0,y=-origin,relwidth=1,height=height)
        elif origin!=page.strip_origin:
            page.strip.place_configure(y=-origin)
        page.strip_origin,page.strip_height,page.strip_bias = origin,height,bias
        page.painted_top,page.layout_dirty = top,False
        if bias!=page.intro_screen_y:
            page.intro.place(x=0,y=bias,relwidth=1)
            page.intro_screen_y = bias
        # Keep the viewport and its neighbours mounted. Distant sections keep
        # their prebuilt widgets, but a tab switch or resize need not map them.
        overscan = max(112, self.viewport_height // 3)
        keep_all = getattr(self,'preparing_main',False) or bool(self.search.get())
        for key,row in page.sections.items():
            logical = row['geometry']
            screen = None
            in_view = False
            if logical is not None:
                y,height = logical
                y += page.intro_height
                in_view = y<bottom and y+height>top
                padding = overscan * (2 if row['screen'] is not None else 1)
                if keep_all or (moving and row['screen'] is not None) or (y<bottom+padding and y+height>top-padding):
                    screen = y+bias,height,row.get('workspace_x',0),row.get('workspace_width')
            if in_view and key in ('hud','navigation','intelligence'):
                if not row['in_view']:
                    row['preview_after_scroll'] = True
                if not moving and row.pop('preview_after_scroll',False):
                    self.queue_previews(key)
            row['in_view'] = in_view
            prior = row['screen']
            # The native viewport clips the active page. Scroll moves the
            # strip without repeatedly hiding and showing its section HWNDs.
            if screen==prior and not row.get('parked',False):
                continue
            row['screen'] = screen
            frame = row['frame']
            if screen is None:
                frame.place_forget()
            elif prior is not None and prior[1:]==screen[1:] and not row.get('parked',False):
                frame.place_configure(y=screen[0])
            else:
                if screen[3] is None:
                    frame.place(x=0,y=screen[0],relwidth=1,height=screen[1])
                else:
                    frame.place(x=screen[2],y=screen[0],width=screen[3],relwidth=0,height=screen[1])
            row['parked'] = False
        preview = page.intelligence_preview
        if (not moving and preview is not None and preview.awaiting_view and
                page.sections['intelligence']['in_view'] and page.sections['intelligence']['opened']):
            self.queue_previews('intelligence')
        if page.no_results is not None:
            y = page.intro_height+page.visible_extent+bias
            page.no_results.place(x=0,y=y,relwidth=1)
        self.update_index(top)
        if moving:
            page.scroll_repaint = True
        elif page.scroll_repaint:
            page.scroll_repaint = False
            if page.scroll_paint_job is None:
                # Tk applies place()/unmap on idle. Invalidating before they
                # land allows the last window move to copy stale pixels.
                page.scroll_paint_job = self.window.after_idle(lambda: self.finish_scroll_paint(page))


    def finish_scroll_paint(self,page):
        page.scroll_paint_job = None
        if self.page is not page:
            return
        if self.dragging_thumb or self.thumb_fraction is not None or self.view_job is not None or 'scroll' in self.motion.tracks:
            page.scroll_repaint = True
            return
        page.scroll_repaint = False
        repaint = getattr(self,'repaint_scroll_viewport',None)
        if repaint is not None:
            repaint(flush=True)
        motion = getattr(self, 'scroll_motion', None)
        if motion is not None:
            motion.native_painted()


    def update_index(self,top):
        if self.index_override:
            return
        selected = ''
        limit = top+20-self.page.intro_height
        rows = [(key, row['geometry'][0], row.get('workspace_x',0))
                for key,row in self.page.sections.items() if row['geometry'] is not None]
        rows.sort(key=lambda row:(row[1],row[2]))
        above = [row for row in rows if row[1] <= limit]
        if above:
            y = above[-1][1]
            tied = [row[0] for row in above if row[1] == y]
            selected = self.page.selected_section if self.page.selected_section in tied else tied[0]
        elif rows:
            selected = rows[0][0]
        self.mark_section(selected)


    def mark_section(self,key):
        previous = self.page.selected_section
        if previous==key:
            return
        self.page.selected_section = key
        for item,(link,color) in self.page.section_links.items():
            if item not in (key,previous):
                continue
            dest = rgb_mix(PANEL,color,.30 if item==key else .12)
            control_border(self.motion,link,color if item==key else rgb_mix(PANEL,color,.35))
            link.configure(fg=color)
            color_transition(self.motion,link,dest)


    def build_page(self,key):
        body = tk.Frame(self.viewport,bg=BG)
        strip = tk.Frame(body,bg=BG)
        page = Page(key,body,strip,tk.Frame(strip,bg=BG),Flow(self.index_mount,gap=2,refresh_on_text_change=True))
        self.make_intro(page)
        page.intro.bind('<Configure>',lambda _,p=page:self.queue_stack(p))
        page.batching = True
        for spec in SECTIONS[key]:
            self.make_section(page,spec)
        page.batching = False
        for section,caption,*_,color,_symbol in SECTIONS[key]:
            link = action(page.links,caption,lambda name=section:self.goto(name),accent=color,pad=3,height=4,size=12)
            page.links.add(link)
            page.section_links[section] = link,color
            link.configure(bg=rgb_mix(PANEL,color,.12))
            control_border(self.motion,link,rgb_mix(PANEL,color,.35))
        self.arrange_sections(page)
        return page


    def switch_tab(self,key):
        if key==self.active:
            return
        previous = self.page
        self.cancel_thumb_drag()
        self.motion.cancel('scroll')
        self.wheel_target = None
        self.scroll_velocity = 0.
        if self.view_job is not None:
            self.window.after_cancel(self.view_job)
            self.view_job=None
        if previous is not None:
            for section in previous.sections:
                self.motion.cancel(('fold',section),finish=True)
            if previous.scroll_paint_job is not None:
                self.window.after_cancel(previous.scroll_paint_job)
                previous.scroll_paint_job = None
            previous.scroll_y = self.scroll_top
            if self.search.get():
                self.search.set('')
                self.apply_search()
                previous.scroll_y = 0.
            previous.links.pack_forget()
            previous.body.place_forget()
        self.index_override = ''
        self.wheel_target = None
        page = self.page = self.pages[key]
        self.active = key
        page.body.place(x=0,y=0,relwidth=1,relheight=1)
        page.links.pack(fill='x')
        if page.stack_job is not None or page.strip_origin is None:
            self.arrange_sections(page)
        self.scroll_extent=max(1,page.intro_height+page.visible_extent)
        self.scroll_top=self.clamp_scroll_top(page.scroll_y)
        if not page.selected_section:
            self.mark_section(next(iter(page.sections)))
        if self.view_job is not None:
            self.window.after_cancel(self.view_job)
            self.view_job=None
        self.place_view()
        self.queue_previews()
        for tile,(border,label,subtitle) in self.tab_tiles.items():
            if previous is not None and tile not in (key,previous.key):
                continue
            color = TAB_COLORS[tile]
            surface = rgb_mix(PANEL,color,.14) if key==tile else PANEL
            border.configure(highlightbackground=color if key==tile else LINE)
            label.configure(fg=color if key==tile else INK)
            start = border.cget('bg')
            if start!=surface:
                def paint(progress,widgets=(border,label,subtitle),a=start,b=surface):
                    for node in widgets:
                        node.configure(bg=rgb_mix(a,b,progress))
                self.motion.animate(('tab',tile),172,paint)
        self.move_tab_bar(bool(previous))
        for item,(_,label,_) in self.tab_tiles.items():
            icon = getattr(label,'_review_icon',None)
            if icon is not None:
                icon.select(item==key,animate=previous is not None)


    def move_tab_bar(self,animate):
        if not self.active:
            return
        tile = self.tab_tiles[self.active][0]
        start = self.tab_rail.coords(self.tab_bar)
        target = tile.winfo_x(),tile.winfo_x()+tile.winfo_width()
        old_color = self.tab_rail.itemcget(self.tab_bar,'fill')
        accent = TAB_COLORS[self.active]

        def paint(progress):
            left = start[0]+(target[0]-start[0])*progress
            right = start[2]+(target[1]-start[2])*progress
            self.tab_rail.coords(self.tab_bar,left,0,right,3)
            self.tab_rail.itemconfigure(self.tab_bar,fill=rgb_mix(old_color,accent,progress))
        if animate:
            self.motion.animate('tab-rail',246,paint,curve=ease_in_out)
        else:
            self.motion.cancel('tab-rail')
            paint(1.)


    def make_section(self,page,spec):
        key, short, title, subtitle, accent, glyph = spec
        surface = rgb_mix(PANEL,accent,.025)
        head_bg = rgb_mix(PANEL,accent,.065)
        frame = tk.Frame(page.strip,bg=surface,highlightbackground=rgb_mix(PANEL,accent,.55),highlightthickness=1)
        head = tk.Frame(frame,bg=head_bg,cursor='hand2',takefocus=True)
        frame._section_wave_tone = accent
        head.pack(fill='x')
        head.bind('<Configure>',lambda _,p=page:self.queue_stack(p))
        strip = tk.Frame(head,width=3,bg=accent)
        strip.pack(side='left',fill='y')
        icon = text(head,glyph=glyph,fg=accent,size=18,padx=8)
        icon.pack(side='left',pady=5)
        head_icon = attach_icon(icon,*icon._review_symbol)
        arrow = tk.Canvas(head,bg=head_bg,width=27,height=26,highlightthickness=0,bd=0,cursor='hand2')
        arrow.pack(side='right',padx=(1,4))
        arrow_id = arrow.create_polygon(0,0,1,1,1,0,fill=accent,outline='')
        caret(arrow,arrow_id,0.)
        count = text(head,fg=MUTED,bg=rgb_mix(PANEL,accent,.10),size=12,padx=7,pady=2)
        count.pack(side='right',pady=5)
        from .workspace_header import adaptive_titles
        copy,label,sub = adaptive_titles(head,title,subtitle,accent)
        for target in (head,strip,icon,copy,label,sub,count,arrow):
            target.bind('<Button-1>',lambda _,name=key:self.toggle(name))
        head.bind('<Return>',lambda _,name=key:self.toggle(name))
        head.bind('<space>',lambda _,name=key:self.toggle(name))
        clip = tk.Canvas(frame,bg=surface,height=1,bd=0,highlightthickness=0)
        panel = tk.Frame(clip,bg=surface)
        panel_id = clip.create_window(0,0,window=panel,anchor='nw')
        row = page.sections[key] = dict(frame=frame,head=head,title=label,subtitle=sub,panel=panel,clip=clip,arrow=arrow,arrow_id=arrow_id,
                                       accent=accent,glyph=glyph,head_icon=head_icon,keywords=title+' '+subtitle+' '+short,
                                       progress=0.,opened=False,visible=True,reveal=0,content_height=1,
                                       geometry=None,screen=None,in_view=False,width=0)
        def resize_clip(event):
            if row['width']!=event.width:
                row['width'] = event.width
                clip.itemconfigure(panel_id,width=event.width)
        clip.bind('<Configure>',resize_clip)
        panel.bind('<Configure>',lambda _:self.fit_section(page,key),add='+')
        built = self.fill_section(page,key,panel,accent)
        if built:
            count.configure(text=f'{built} 项')
        self.set_fold(key,self.section_states[key],page=page)


    def fit_section(self,page,key):
        row = page.sections[key]
        self.measure_section(row)
        if row['opened'] and ('fold',key) not in self.motion.tracks:
            if self.reveal_height(row,row['content_height']+FOLD_GUTTERS):
                self.queue_stack(page)


    @staticmethod
    def measure_section(row):
        height = max(1,row['panel'].winfo_reqheight())
        if height!=row['content_height']:
            row['content_height'] = height
            # The fixed natural height keeps the nested controls at their laid-out size.
            row['clip'].configure(height=height)


    @staticmethod
    def reveal_height(row,height):
        if height==row['reveal']:
            return False
        row['reveal'] = height
        return True


    def queue_stack(self,page):
        if page.stack_job is None and not page.batching:
            page.stack_job = self.window.after_idle(lambda:self.arrange_sections(page))


    def section_top(self,key):
        geometry = self.page.sections[key]['geometry']
        return self.page.intro_height+(geometry[0] if geometry else 0)


    def arrange_sections(self,page):
        if page.stack_job is not None:
            self.window.after_cancel(page.stack_job)
            page.stack_job = None
        if page.batching:
            return
        page.intro_height = page.intro.winfo_reqheight()
        workspace = getattr(self, 'workspace', None)
        if workspace is not None:
            heights, final = {}, {}
            for key,row in page.sections.items():
                if not row['visible']:
                    row['geometry'] = None
                    continue
                heading = row['head'].winfo_reqheight()+2
                heights[key] = heading+row['reveal']
                final[key] = heading+(row['content_height']+FOLD_GUTTERS if row['opened'] else 0)
            positions, page.visible_extent = workspace.positions(page,heights)
            _, final_extent = workspace.positions(page,final)
            for key,(x,y,width,height) in positions.items():
                row = page.sections[key]
                row['geometry'] = y,height
                row['workspace_x'],row['workspace_width'] = x,width
            page.extent = max(page.visible_extent,final_extent)
            page.layout_dirty = True
            self.update_scroll_region(page)
            return
        y = final_height = 0
        for key,row in page.sections.items():
            if not row['visible']:
                row['geometry'] = None
                continue
            heading = row['head'].winfo_reqheight()+2
            height = heading+row['reveal']
            row['geometry'] = y,height
            open_height = row['content_height']+FOLD_GUTTERS if row['opened'] else 0
            final_height += heading+open_height+6
            y += height+6
        page.visible_extent = max(1,y)
        page.extent = max(1,y,final_height)
        page.layout_dirty = True
        self.update_scroll_region(page)


    def toggle(self,key):
        self.cancel_thumb_drag()
        self.motion.cancel('scroll')
        self.wheel_target = None
        self.scroll_velocity = 0.
        self.index_override = ''
        self.set_fold(key,not self.page.sections[key]['opened'],animate=True)
        self.queue_view()


    def set_fold(self,key,opened,remember=True,animate=False,page=None):
        page = self.page if page is None else page
        row = page.sections[key]
        if remember:
            self.section_states[key] = opened
        fold_key = ('fold',key)
        if opened==row['opened'] and (animate or fold_key not in self.motion.tracks):
            return
        clip = row['clip']
        prior = row['opened']
        row['opened'] = opened
        self.motion.cancel(fold_key)
        start = row['reveal']
        arrow_start = row['progress']
        target = float(opened)
        if opened:
            self.measure_section(row)
            if not clip.winfo_manager():
                clip.pack(fill='x',padx=11,pady=(5,9))

        def paint(progress):
            end = row['content_height']+FOLD_GUTTERS if opened else 0
            if self.reveal_height(row,round(start+(end-start)*progress)):
                self.queue_stack(page)
            angle = arrow_start+(target-arrow_start)*progress
            if angle!=row['progress']:
                row['progress'] = angle
                caret(row['arrow'],row['arrow_id'],angle)

        def finish():
            if opened:
                self.fit_section(page,key)
                if key in ('hud','navigation','intelligence'):
                    self.queue_previews(key)
            else:
                clip.pack_forget()
            self.queue_stack(page)

        if animate and prior!=opened and self.motion.enabled:
            end = row['content_height']+FOLD_GUTTERS if opened else 0
            duration = round(min(440,198+.24*abs(end-start)))
            row['head_icon'].select(opened,duration=duration)
            self.motion.animate(fold_key,duration,paint,finish,curve=ease_in_out)
            self.queue_stack(page)
        else:
            row['head_icon'].select(opened,animate=False)
            paint(1.)
            finish()


    def open_all(self,opened):
        self.cancel_thumb_drag()
        if self.search.get():
            self.search.set('')
            self.apply_search()
        page = self.page
        page.batching = True
        try:
            for key in page.sections:
                self.set_fold(key,opened)
        finally:
            page.batching = False
        self.arrange_sections(page)
        self.queue_previews()


    def goto(self,key):
        self.cancel_thumb_drag()
        if self.search.get():
            self.search.set('')
            self.apply_search()
        self.set_fold(key,True,animate=True)
        if self.page.stack_job is not None:
            self.arrange_sections(self.page)
        else:
            self.update_scroll_region()
        total = max(self.scroll_extent,self.page.intro_height+self.page.extent)
        start = self.scroll_top
        end = min(self.section_top(key),max(0,total-self.viewport_height))
        self.index_override = key
        self.mark_section(key)
        if abs(start-end)>1:
            self.wheel_target = None
            fold = self.motion.tracks.get(('fold',key))
            self.move_scroll(start,end,max(290,round(fold.seconds*1000)+32) if fold else 290)
        self.queue_previews()


    def on_search(self,*_):
        self.update_search_hint()
        icon = getattr(self, 'search_icon', None)
        if icon is not None and icon.key not in self.motion.tracks:icon.tap()
        if self.search_job is not None:
            self.window.after_cancel(self.search_job)
        self.search_job = self.window.after(55,self.apply_search)

    def search_rows(self,page):
        scope=current_language(),getattr(self.owner,'current_theme','')
        stored=getattr(page,'search_index',None)
        if stored is None or stored[0]!=scope:
            index={key:tuple((widget,caption,caption.casefold()) for widget,caption in self.widget_text(row['panel']))
                   for key,row in page.sections.items()}
            stored=page.search_index=scope,index
        return stored[1]


    def apply_search(self):
        self.cancel_thumb_drag()
        if self.search_job is not None:
            self.window.after_cancel(self.search_job)
            self.search_job = None
        page = self.page
        terms = self.search.get().casefold().split()
        self.clear_search_marker()
        self.search_matches = ()
        if terms:
            self.motion.cancel('scroll')
            self.index_override = ''
        matches = 0
        hits = []
        layout_changed = False
        visible_rows=self.search_rows(page) if terms else {}
        page.batching = True
        try:
            for key,row in page.sections.items():
                caption_rows = visible_rows.get(key,())
                entries = [(key,widget,caption) for widget,caption,folded in caption_rows
                           if all(term in folded for term in terms)]
                keywords = row['keywords']
                section_match = bool(terms) and all(term in keywords.casefold() for term in terms)
                visible = not terms or bool(entries) or section_match
                if row['visible'] != visible:
                    row['visible'] = visible
                    layout_changed = True
                if row['visible']:
                    matches += 1
                    opening=bool(terms) or self.section_states[key]
                    if opening!=row['opened']:
                        self.set_fold(key,opening,remember=False)
                        layout_changed = True
                    if terms:
                        section_prefix = '区块 · ' if current_language()=='zh' else 'Section · '
                        hits.extend(entries or [(key,row['head'],section_prefix+keywords)])
        finally:
            page.batching = False
        if not hits and self.search_results.winfo_manager():
            self.search_results.pack_forget()
        if matches and page.no_results is not None:
            page.no_results.destroy()
            page.no_results = None
            layout_changed = True
        if not matches and page.no_results is None:
            page.no_results = text(page.strip,'未找到对应的功能',fg=MUTED,size=15,pady=24,anchor='center')
            layout_changed = True
        if layout_changed:
            self.arrange_sections(page)
        if hits:
            self.search_matches = tuple(hits)
            if not self.search_results.winfo_manager():
                self.search_results.pack(fill='x', before=self.owner.lbl_detected_context, pady=(0,4))
            self.show_search_match(0)


    def widget_text(self,widget):
        if getattr(widget,'_feature_search_exclude',False):
            return
        feature = getattr(widget,'_search_feature',None)
        if feature:
            title,keycap = feature
            caption = title.tk.call(str(title),'cget','-text')
            yield title,f'{caption} [{keycap}]'
            return
        if isinstance(widget,(tk.Button,tk.Checkbutton,tk.Radiobutton,tk.Menubutton)):
            caption = str(widget.tk.call(str(widget), 'cget', '-text')).strip()
            if not caption and 'textvariable' in widget.keys():
                variable = widget.tk.call(str(widget), 'cget', '-textvariable')
                if variable:
                    caption = str(widget.getvar(variable)).strip()
            hotkey = getattr(widget,'_review_key','')
            if hotkey:
                caption = f'{caption} [{hotkey}]'.strip()
            if caption:
                yield widget,caption
        for child in widget.winfo_children():
            yield from self.widget_text(child)

    def clear_search_marker(self):
        highlight = getattr(self, 'search_highlight', None)
        if highlight:
            highlight.close()
            self.search_highlight = None
        if self.search_marker is not None:
            self.search_marker.destroy()
            self.search_marker = None

    def step_search_match(self, offset):
        if self.search_matches:
            self.show_search_match((self.search_match_index+offset)%len(self.search_matches))
        return 'break'

    def show_search_match(self, index):
        self.clear_search_marker()
        key, widget, caption = self.search_matches[index]
        self.search_match_index = index
        row = self.page.sections[key]
        target = getattr(widget, '_rim', widget)
        self.search_count.configure(text=f'{index+1} / {len(self.search_matches)}')
        excerpt = self.search_excerpt
        excerpt.configure(state='normal')
        excerpt.delete('1.0','end')
        excerpt.insert('1.0',caption.replace('\n',' '))
        pattern = matching_pattern(self.search.get())
        spans = tuple(pattern.finditer(caption.replace('\n',' '))) if pattern else ()
        for match in spans:
            excerpt.tag_add('match',f'1.0+{match.start()}c',f'1.0+{match.end()}c')
        excerpt.see(f'1.0+{spans[0].start()}c' if spans else '1.0')
        excerpt.configure(state='disabled')
        delta = 0
        anchor=target
        while anchor is not row['frame'] and anchor is not None:
            delta+=anchor.winfo_y()
            anchor=anchor.master
        marker = tk.Frame(target.master,bg='#f1c76a',borderwidth=0,highlightthickness=0)
        marker.place(in_=target, x=0, y=2, width=3, relheight=.82)
        self.search_marker = marker
        self.mark_section(key)
        self.scroll_to(self.section_top(key)+max(0,delta-24))
        if pattern:
            for label in ((row['title'], row['subtitle']) if widget is row['head'] else (widget,)):
                if pattern.search(visible_caption(label)):
                    self.search_highlight = SearchHighlight(label, pattern, self.motion.allowed)
                    break


    def paint_feature_surface(self,shell,accent,on,animate):
        previous = shell.itemcget(shell.surface,'fill'),shell.itemcget(shell.surface,'outline')
        base = shell.master.cget('bg')
        dest_fill = rgb_mix(base,accent,.25 if shell._hover else .21) if on else shell._rest_fill
        dest_edge = rgb_mix(LINE,accent,.85 if shell._hover else .68) if on else (
            rgb_mix(LINE,accent,.52) if shell._hover else shell._rest_edge)
        frame,body,title,desc,badge = shell._palette_nodes

        def paint(progress):
            if not shell.winfo_exists():
                return
            fill,edge = rgb_mix(previous[0],dest_fill,progress),rgb_mix(previous[1],dest_edge,progress)
            shell.itemconfigure(shell.surface,fill=fill,outline=edge)
            shell.itemconfigure(shell.indicator,fill=accent,state='normal' if on else 'hidden')
            for widget in (frame,body,title,desc,badge):
                widget.configure(bg=fill)
            badge.itemconfigure('cap',fill=rgb_mix(fill,accent,.28 if on else .15),
                                outline=rgb_mix(fill,accent,.70 if on else .40))
        if animate:
            self.motion.animate(('row',shell),175,paint)
        else:
            self.motion.cancel(('row',shell))
            paint(1.)


    def paired(self,parent,left_weight=5,right_weight=4,*,stack_at=0,large_stack_at=0):
        duo = tk.Frame(parent,bg=PANEL)
        duo.pack(fill='x')
        duo.columnconfigure(0,weight=left_weight,uniform='pair')
        duo.columnconfigure(1,weight=right_weight,uniform='pair')
        first = tk.Frame(duo,bg=PANEL)
        first.grid(row=0,column=0,sticky='nsew',padx=(0,9))
        second = tk.Frame(duo,bg=INSET,highlightbackground=LINE,highlightthickness=1)
        second.grid(row=0,column=1,sticky='nsew',padx=(0,0))
        content = tk.Frame(second,bg=INSET)
        content.pack(fill='both',expand=True,padx=10,pady=8)
        if stack_at or large_stack_at:
            stacked = None
            def rearrange(event=None):
                nonlocal stacked
                scale = getattr(duo._root(), '_software_text_scale_factor', 1.)
                threshold = max(stack_at, large_stack_at) if scale > 1.25 else stack_at
                width = event.width if event is not None else duo.winfo_width()
                narrow = width < threshold * scale
                if narrow == stacked:
                    return
                stacked = narrow
                first.grid_configure(columnspan=2 if narrow else 1,padx=(0,0) if narrow else (0,9))
                second.grid_configure(row=1 if narrow else 0,column=0 if narrow else 1,
                                      columnspan=2 if narrow else 1,pady=(8,0) if narrow else (0,0))
            duo.bind('<Configure>',rearrange,add='+')
            duo.request_text_layout = rearrange
        return first,content


    def simulate_card_interaction(self,card,active):
        card._preview_interaction = active
        if self.options().hide_on_interact:
            self.queue_previews()


    def paint_card_preview(self,c,*,extent=None):
        w,h = extent or (c.winfo_width(),c.winfo_height())
        options = self.options()
        occluded = options.hide_on_interact and getattr(c,'_preview_interaction',False)
        show = self.preview_vars['boss_hud_enabled'].get() and not occluded
        signature = w,h,self.theme,options,show
        if signature==getattr(c,'_review_signature',None):
            return
        c._review_signature = signature
        c.delete('all')
        if show and options.appearance.style != 'classic':
            draw_gallery_case(c,w,h,'healthy',self.theme,options)
            return
        draw_terrain(c,w,h,self.theme,((w//2,'城墙'),))
        if show:
            card_width = min(w-18,288)
            draw_card(c,(w-card_width)//2,75,card_width,self.samples[0],self.theme,options)


    def paint_map(self,c,*,visible=True,extent=None):
        w,h = extent or (c.winfo_width(),c.winfo_height())
        enabled = self.preview_vars['map_master_enabled'].get() and self.preview_vars['minimap_enabled'].get()
        setting = self.preview_vars['minimap_mode'].get()
        mode = next((key for key,label in MAP_MODE_LABELS.items() if label==setting),'panorama')
        view_height = navigation_height(w,mode,self.zoom)
        if enabled and h!=view_height:
            c.configure(height=view_height)
            h=view_height
        if not visible:
            return
        controls = tuple(value.get() for key,value in self.vars.items()
                         if key.startswith(('minimap_','information_')) or key=='management_text_background')
        signature = w,h,self.theme,self.zoom,self.pack,enabled,controls
        if signature==getattr(c,'_review_signature',None):
            return
        c._review_signature = signature
        c.delete('all')
        if not enabled:
            c.create_text(w//2,h//2,text='地图已关闭',font=face(14),fill=MUTED)
            return
        map_data = dict(
            bounds=(-92.,92.),player_x=8.,cam_x=8.,cam_w=70.,
            markers=(('流民营',-76.,'#ed6f76'),('城墙',-44.,'#aebdc0'),('王城',0.,'#edc872'),('箭塔地基',54.,'#8ca6b2'),
                     ('农庄',38.,'#9ccf83'),('传送门',76.,'#c288e4')),
            structures=((-44.,'城墙'),(0.,'王城'),(38.,'农庄')),
            front_walls={'左侧':{'hp':390,'peak_max_hp':450},'右侧':{'hp':450,'peak_max_hp':450}},
            facility_levels=(('城墙',-44.,4),('王城',0.,5),('农庄',38.,1),('箭塔地基',54.,0)),
            enemies=((61.,False),(64.,False),(69.,True)),camp_counts=((-76.,2),),
            forests=((-90.,-62.),(47.,82.)),season=1,explored_ranges=((-82.,58.),),
        )
        if mode=='real':
            key = self.theme,self.preview_vars['minimap_trees'].get()
            if key!=getattr(c,'_review_scene_key',None):
                source = map_data if key[1] else dict(map_data,forests=())
                c._review_scene = make_landscape(source,900,'panorama',self.theme,88)
                c._review_scene_key = key
            map_data['_scene_image'] = c._review_scene
            map_data['scene_revision'] = key
        if self.preview_vars['minimap_workers'].get() or self.preview_vars['minimap_farmers'].get():
            map_data['units'] = tuple(row for enabled,row in (
                (self.preview_vars['minimap_workers'].get(),(-23.,'worker',1)),
                (self.preview_vars['minimap_farmers'].get(),(41.,'farmer',2)),
            ) if enabled)
        selected = {key.split('.',1)[1] for key,var in self.vars.items() if key.startswith('minimap_categories.') and var.get()}
        draw_navigation(c,map_data,w,h,FONT,True,False,mode=mode,theme=self.theme,zoom=self.zoom,
                        icon_layout=self.preview_vars['minimap_icon_layout'].get(),icon_pack=self.pack,
                        background=bool(self.preview_vars['minimap_background'].get()),categories=selected,
                        show_enemies=bool(self.preview_vars['minimap_enemies'].get()),show_levels=bool(self.preview_vars['minimap_levels'].get()),
                        show_wall_health=bool(self.preview_vars['minimap_wall_health'].get()),fog=bool(self.preview_vars['minimap_fog'].get()),
                        show_zero_level=bool(self.preview_vars['minimap_zero_level'].get()),show_trees=bool(self.preview_vars['minimap_trees'].get()),
                        information=bool(self.preview_vars['information_enabled'].get()),management=None,
                        information_background=bool(self.preview_vars['information_background'].get()),
                        management_text_background=bool(self.preview_vars['management_text_background'].get()),
                        label_background=bool(self.preview_vars['minimap_label_background'].get()))
