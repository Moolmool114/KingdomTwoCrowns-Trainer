"""Keyboard navigation to Crownwatch's existing sections and tool panels."""
import tkinter as tk

from ui_language import tr
from .dialogs import assets
from .layout import AMBER, BG, GOLD, INK, MUTED, PANEL, bind_wrap, text
from .workshop_widgets import Catalogue, compact_action, field, set_enabled


COMMANDS = {
    'staff': ('营地与居民屋补员','人口与补给','general','supply','staff','camp',
              '招人 招募 流民 人口 补员 recruit camp citizens'),
    'wallet': ('钱袋模式与实体扩容','钱袋与互通','general','wallet','wallet','treasury',
               '金币 宝石 国库 余额 切换 wallet purse capacity treasury'),
    'build': ('造价与工匠','建筑编辑','devtools','buildings','build','hammer',
              '改造价 价格 改价 施工 工匠 城墙 price cost construction builder'),
    'buildings': ('建筑编辑','开发者工坊','devtools','buildings','','castle',
                   '找建筑 搜索 地图 耐久 升级 building buildings editor'),
    'squads': ('骑士小队','岛屿情报','overlays','intelligence','squads','guard',
               '调防 前沿 驻军 弓手 召回 squad knight dispatch garrison'),
    'arena': ('斗蛐蛐','开发者工坊','devtools','arena','','guard',
              '编组 对打 单位 生成 落点 arena battle roster spawn'),
    'mount': ('坐骑饱食与专属技能','君主与坐骑','general','ruler','mount','horse',
              '饱食 冷却 神器 坐骑 技能 mount feed ability cooldown'),
}


class CommandPalette:
    def __init__(self, ui):
        self.ui = ui
        self.origin = None
        top = self.window = tk.Toplevel(ui.window, bg=BG)
        top.withdraw()
        top.transient(ui.window)
        top.title(tr('跨页指令'))
        top._crownwatch_workspace = True
        top._crownwatch_accent = GOLD
        top.protocol('WM_DELETE_WINDOW', self.close)
        top.bind('<Escape>', lambda _: self.close() or 'break')
        top.bind('<Control-k>', lambda _: self.close() or 'break')
        assets(top)
        contents = tk.Frame(top,bg=PANEL)
        contents.pack(fill='both',expand=True,padx=11,pady=11)
        text(contents,'跨页指令',fg=INK,size=19,bold=True,glyph='search',art_color=GOLD).pack(fill='x',padx=11,pady=(8,5))
        self.query = tk.StringVar(top)
        self.entry = field(contents,self.query,width=30)
        self.entry.pack(fill='x',padx=11,pady=(0,7),ipady=4)
        self.results = Catalogue(contents,self.update_selection,rows=6,detail_width=136)
        self.results.pack(fill='x',padx=11)
        footer = tk.Frame(contents,bg=PANEL)
        footer.pack(fill='x',padx=11,pady=8)
        self.launch = compact_action(footer,'打开所选',self.run,accent=GOLD)
        self.launch.pack(side='right')
        hints = text(footer,'方向键选择 · Enter 打开 · Esc 关闭',fg=MUTED,size=12,justify='left')
        hints.pack(side='left',fill='x',expand=True,padx=(0,7))
        bind_wrap(hints,footer,130)
        self.entry.bind('<Down>',lambda _:self.move(1))
        self.entry.bind('<Up>',lambda _:self.move(-1))
        self.entry.bind('<Return>',self.run)
        self.results.tree.bind('<Return>',self.run)
        self.results.tree.bind('<Double-1>',self.run)
        self.results.tree.bind('<Control-k>',lambda _:self.close() or 'break')
        self.query.trace_add('write',self.filter)
        self.filter()

    def filter(self,*_):
        terms = self.query.get().casefold().split()
        rows = []
        for key,(label,area,_tab,_section,_panel,glyph,aliases) in COMMANDS.items():
            words = ' '.join((label,tr(label),area,tr(area),aliases)).casefold()
            if all(term in words for term in terms):
                rows.append((key,tr(label),tr(area),glyph,AMBER))
        self.matches = tuple(row[0] for row in rows)
        self.results.set_rows(rows,self.results.selected(),empty='没有匹配指令。试试补员、调防或造价。')
        self.update_selection()

    def update_selection(self):
        set_enabled(self.launch,bool(self.results.selected()))

    def move(self,direction):
        if self.matches:
            key = self.results.selected()
            index = self.matches.index(key) if key in self.matches else 0
            self.results.select(self.matches[max(0,min(len(self.matches)-1,index+direction))])
            self.update_selection()
        return 'break'

    def show(self):
        if self.window.state() != 'withdrawn':
            self.window.lift()
            self.entry.focus_set()
            return 'break'
        root = self.ui.window
        self.origin = root.focus_get()
        width = min(580,max(390,root.winfo_width()-36))
        height = 367 if self.ui.scaler.value>100 else 330
        x = max(0,root.winfo_rootx()+max(0,(root.winfo_width()-width)//2))
        y = max(0,root.winfo_rooty()+86)
        self.window.geometry(f'{width}x{height}+{x}+{y}')
        self.query.set('')
        self.window.title(tr('跨页指令'))
        self.window.deiconify()
        self.window.lift()
        self.ui.scaler.apply(self.window)
        self.entry.focus_set()
        return 'break'

    def close(self, *, restore=True):
        self.window.withdraw()
        if restore and self.origin is not None and self.origin.winfo_viewable():
            self.origin.focus_set()
        self.origin = None

    def run(self,event=None):
        key = self.results.selected()
        if event is not None and getattr(event,'num',None) == 1:
            key = self.results.tree.identify_row(event.y)
        if key not in self.matches:
            return 'break'
        _label,_area,tab,section,panel,_glyph,_aliases = COMMANDS[key]
        self.close(restore=False)
        ui = self.ui
        owner = ui.owner
        owner.switch_tab(tab)
        ui.goto(section)
        if panel == 'build':
            target = owner.selected_building()
            if target is not None and owner._building_tuning.winfo_viewable():
                owner.open_management('build',target)
            else:
                owner._building_list.tree.focus_set()
        elif panel:
            opened = owner.open_management(panel)
            opened.refresh_button.focus_set()
        elif section == 'arena':
            owner._arena_library.tree.focus_set()
        else:
            owner._building_list.tree.focus_set()
        return 'break'
