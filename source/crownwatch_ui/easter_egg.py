"""Nine version clicks, a quiz, and a persistent unlock for the royal library."""

from math import cos, pi, sin, tau
from random import Random
from time import monotonic
import tkinter as tk

from ui_language import current_language
from .layout import GOLD, INK, MUTED, GREEN, bind_wrap, face, rgb_mix, text
from .modal_shell import Shell, Panel, action
from .window_registry import child_page, show_page


UNLOCKED = 'royal_library_unlocked'
QUESTIONS = (
    (
        ('刚招来的领民需要什么工具，才会成为工匠？',
         'Which tool makes a newly recruited subject a builder?'),
        (('弓', 'Bow'), ('锤子', 'Hammer'), ('镰刀', 'Scythe')), 1,
        ('工匠用锤子砍树、施工和修葺防线。',
         'Builders use hammers to fell trees, build and repair defences.'),
    ),
    (
        ('在经典战役里，冬天田里的作物停产后，农夫还可以靠什么赚金币？',
         'When fields stop producing in a Classic winter, how can farmers still earn coins?'),
        (('采冬莓', 'Gather winter berries'), ('给铁矿投币', 'Pay the iron mine'),
         ('喂坐骑吃草', 'Let the mount graze')), 0,
        ('找到冬莓丛，投币后安排农夫前去采集。', 'Pay at a winter berry bush to send farmers to gather it.'),
    ),
    (
        ('天快黑了，前沿城墙刚好可以升级。动工前最值得先确认什么？',
         'Dusk is approaching and your outer wall can be upgraded. What should you check first?'),
        (('营火旁还有几把弓', 'How many bows are near the campfire'),
         ('宝石有没有满袋', 'Whether the gem pouch is full'),
         ('工匠能否在敌群到来前完工', 'Whether builders can finish before the wave arrives')), 2,
        ('施工会让前沿暂时变弱。拿不准时，可以留到天亮再升。',
         'Building can leave the front exposed. If timing is tight, wait for daylight.'),
    ),
)


class EasterEgg:
    def __init__(self, ui, preferences):
        self.ui = ui
        self.unlocked = preferences.get(UNLOCKED) is True
        self.library = None
        self.celebration = None
        self.header = None
        self.clicks = 0
        self.last_click = 0.
        self.click_panel = None

    def attach(self, tools, manual):
        self.header = tools, manual
        if self.unlocked:
            self.show_rewards()

    def show_rewards(self):
        if self.header is None:
            return
        from .kingdom_library import ACCENT
        if hasattr(self, 'reward_row'):
            return
        tools, manual = self.header
        row = self.reward_row = tk.Frame(tools, bg=tools.cget('bg'))
        row.pack(side='right', before=getattr(manual, '_rim', manual), padx=(5, 0))
        tk.Frame(row, background=ACCENT, width=2).pack(side='left', fill='y', pady=5)
        from .layout import action as header_action
        for caption, key, symbol in (('图鉴', 'codex', 'castle'), ('攻略', 'guide', 'flag')):
            button = header_action(row, caption, lambda view=key: self.open_library(view),
                                   accent=ACCENT, glyph=symbol, pad=7, height=4, selected=True)
            button.pack(side='left', padx=(4, 0))

    def warm_library(self):
        if self.unlocked:
            self.ui.warm_page('royal-library', lambda: self.open_library('codex'))

    def open_library(self, view):
        if not self.unlocked:
            return
        from .kingdom_library import KingdomLibrary
        old = self.library
        if old is not None and old.top.winfo_exists() and old.language != current_language():
            old.top.destroy()
        if old is None or not old.top.winfo_exists():
            self.library = KingdomLibrary(self.ui)
        self.library.select_view(view)
        return show_page(self.library.top)

    def bind_version(self, panel):
        from .dialogs import assets
        from .detail_widgets import show_art
        art,_=assets(panel.header)
        original=panel.header_art
        palette={}
        def set_crest(index):
            if index!=getattr(panel,'_version_crest',None):
                panel._version_crest=index
                if index not in palette:
                    palette[index]=art.icon('castle',19,rgb_mix(GOLD,'#FFF4CD',index/8))
                show_art(original,palette[index])
        panel._set_version_crest=set_crest
        panel._version_crest=0
        def bind(widget):
            if isinstance(widget, (tk.Frame, tk.Label, tk.Canvas)):
                widget.configure(cursor='hand2')
                widget.bind('<ButtonRelease-1>', lambda _: self.version_click(panel), add='+')
            for child in widget.winfo_children():
                bind(child)
        bind(panel)
        def clear_on_hide(event):
            if event.widget is not panel:
                return
            pending=getattr(panel,'_version_timeout',None)
            if pending is not None:
                panel.after_cancel(pending)
                panel._version_timeout=None
            if self.click_panel is panel:
                self.click_panel=None
                self.clicks=0
                if event.type!=tk.EventType.Destroy:
                    panel._set_version_crest(0)
        panel.bind('<Unmap>',clear_on_hide,add='+')
        panel.bind('<Destroy>',clear_on_hide,add='+')

    def glow_version_crest(self,panel):
        key=('version_crest',str(panel))
        prior=getattr(panel,'_version_timeout',None)
        if prior:
            panel.after_cancel(prior)
        def reset():
            panel._version_timeout=None
            panel._set_version_crest(0)
        panel._version_timeout=panel.after(4000,reset)
        if not self.ui.motion.can_start():
            panel._set_version_crest(self.clicks)
            return
        peak=min(8,4+self.clicks)
        rest=min(4,(self.clicks+1)//2)
        def paint(progress):
            if self.click_panel is panel and panel.winfo_viewable():
                panel._set_version_crest(round(peak+(rest-peak)*progress))
        self.ui.motion.animate(key,340,paint)

    def version_click(self, panel):
        now = monotonic()
        if self.click_panel is not panel or now-self.last_click > 4:
            self.clicks = 0
            self.click_panel = panel
        self.last_click = now
        self.clicks += 1
        if self.clicks == 9:
            self.clicks = 0
            self.click_panel = None
            if hasattr(panel,'_set_version_crest'):
                panel._set_version_crest(0)
            self.open_quiz()
        elif hasattr(panel,'_set_version_crest'):
            self.glow_version_crest(panel)

    def open_quiz(self):
        if self.celebration is not None:
            return
        key = 'royal-library-quiz'
        root = self.ui.window
        prior = child_page(root, key)
        if prior is not None:
            return prior
        top = child_page(root, key, create=True)
        Quiz(top, self.complete)
        return top

    def complete(self, quiz):
        if not self.unlocked:
            prefs = self.ui.owner._load_user_preferences()
            prefs[UNLOCKED] = True
            if self.ui.owner._save_user_preferences(prefs) is False:
                return False
            self.unlocked = True

        root = self.ui.window
        quiz.destroy()
        self.dismiss_pages(root)
        root.deiconify()
        root.lift()
        self.ui.waves.cancel()
        self.ui.motion.cancel('scroll', finish=True)
        self.celebration = Celebration(root, self.finish_celebration)
        return True

    def dismiss_pages(self, root):
        pages = set(getattr(self.ui.owner, '_software_pages', {}).values())
        def collect(widget):
            pages.update(getattr(widget, '_software_child_pages', {}).values())
            for child in widget.winfo_children():
                if isinstance(child, tk.Toplevel) and getattr(child, '_crownwatch_workspace', None) is not None:
                    pages.add(child)
                if isinstance(child, tk.Toplevel):
                    collect(child)
        collect(root)
        for top in sorted(pages, key=lambda widget: widget._w.count('.'), reverse=True):
            if top.winfo_exists() and top.state() in ('normal', 'zoomed'):
                # Use each page's normal cleanup or warm-window dismissal.
                callback = top.protocol('WM_DELETE_WINDOW')
                if callback:
                    top.tk.call('eval', callback)
                else:
                    top.destroy()

    def finish_celebration(self):
        self.celebration = None
        self.show_rewards()
        self.warm_library()


class Quiz:
    def __init__(self, top, complete):
        self.top, self.complete = top, complete
        self.lang = int(current_language() == 'en')
        self.step = 0
        self.answer = None
        self.resolved = False
        self.buttons = []
        self.question = None
        top.title('Crownwatch · '+self.copy('王国问答', 'Kingdom quiz'))
        top.geometry(f'{min(650,top.winfo_screenwidth()-52)}x{min(505,top.winfo_screenheight()-76)}')
        top.minsize(min(530,top.winfo_screenwidth()-52), min(440,top.winfo_screenheight()-76))
        shell = Shell(top, self.copy('王国问答', 'Kingdom quiz'), GOLD, 'crown')
        self.room = Panel(shell.body, self.copy('王国见闻', 'Kingdom lore'), GOLD, 'flag')
        self.room.pack(fill='both', expand=True)
        self.prompt = text(self.room.content, fg=INK, size=19, bold=True, justify='left')
        self.prompt.pack(fill='x', pady=(4, 12))
        bind_wrap(self.prompt, self.room.content, 8)
        for index in range(3):
            choice = action(self.room.content, '', lambda n=index: self.select(n))
            choice.configure(anchor='w', justify='left', compound='left')
            choice.pack(fill='x', pady=(0, 5))
            bind_wrap(choice, self.room.content, 16)
            self.buttons.append(choice)
        self.notice = text(shell.footer_notice, fg=MUTED, size=12, justify='left')
        self.notice.pack(fill='x')
        bind_wrap(self.notice, shell.footer_notice, 0)
        action(shell.actions, self.copy('稍后再答', 'Close'), top.destroy).pack(side='left')
        self.advance = action(shell.actions, '', self.submit, primary=True)
        self.advance.pack(side='right')
        top.bind('<Escape>', lambda _: top.destroy())
        self.render()

    def copy(self, chinese, english):
        return english if self.lang else chinese

    def render(self):
        question, choices, _, _ = QUESTIONS[self.step]
        self.prompt.configure(text=question[self.lang])
        for index, label in enumerate(choices):
            self.buttons[index].configure(text=f'{chr(65+index)}   {label[self.lang]}', state='normal')
        self.room.caption.configure(text=f'{self.step+1} / {len(QUESTIONS)}')
        self.notice.configure(text='', fg=MUTED)
        self.advance.configure(text=self.copy('确认答案', 'Check answer'), state='disabled')
        self.select(None)
        self.buttons[0].focus_set()

    def select(self, index):
        if self.resolved:
            return
        self.answer = index
        for position, button in enumerate(self.buttons):
            button.configure(relief='solid' if position == index else 'flat',
                             foreground=GOLD if position == index else INK)
        self.advance.configure(state='disabled' if index is None else 'normal')

    def submit(self):
        _, _, correct, explanation = QUESTIONS[self.step]
        if self.resolved and self.step+1 == len(QUESTIONS):
            if not self.complete(self.top):
                self.notice.configure(text=self.copy('解锁记录未保存。再次点击即可重试。', 'Could not save. Click again to retry.'))
            return
        if self.resolved:
            self.step += 1
            self.resolved = False
            self.render()
            return
        if self.answer != correct:
            self.notice.configure(text=self.copy('再想一想，可以重新选。', 'Try another answer.'))
            return
        self.resolved = True
        for button in self.buttons:
            button.configure(state='disabled')
        self.notice.configure(text=explanation[self.lang], fg=GREEN)
        self.advance.configure(text=self.copy('下一题', 'Next question') if self.step+1 < len(QUESTIONS)
                               else self.copy('揭晓彩蛋', 'Reveal'))


def _ease(t):
    t = max(0., min(1., t))
    return t*t*(3-2*t)


class Celebration:
    """One fixed-size set of Canvas items for the one-time reveal."""

    def __init__(self, root, finished):
        self.root, self.finished = root, finished
        self.canvas = canvas = tk.Canvas(root, background='#11121f', highlightthickness=0, bd=0, takefocus=True)
        canvas.place(x=0, y=0, relwidth=1, relheight=1)
        canvas.tk.call('raise', canvas._w)
        canvas.bind('<KeyPress>', lambda _: 'break')
        canvas.bind('<Escape>', lambda _: self.close())
        canvas.bind('<Destroy>', self.destroyed)
        canvas.focus_set()
        self.size = None
        self.job = None
        self.start = monotonic()
        self.draw()

    def setup(self, size):
        self.size = size
        width, height = size
        cvs = self.canvas
        cvs.delete('all')
        self.center = width*.5, height*.41
        x, y = self.center
        self.unit = min(width/960, height/590, 1.65)
        unit = self.unit
        for n in range(39):
            at = n/38
            fill = rgb_mix('#151524', '#321e37', sin(pi*at)**2*.80)
            cvs.create_rectangle(0, height*n/39, width, height*(n+1)/39+2, fill=fill, width=0)
        yland = height*.80
        for depth, color in enumerate(('#211a30', '#171629', '#131522')):
            ridge = []
            for n in range(40):
                xx = width*n/39
                yy = yland+depth*unit*17+unit*(sin(n*.52+depth)*12+cos(n*.93)*5)
                ridge.extend((xx, yy))
            cvs.create_polygon(*ridge, width, height, 0, height, fill=color, width=0)
        for side in (-1, 1):
            xx = x+side*min(width*.36, 350*unit)
            yy = y+47*unit
            cvs.create_polygon(xx-24*unit, -2, xx+24*unit, -2, xx+24*unit, yy,
                xx, yy+16*unit, xx-24*unit, yy, fill='#42283e', outline='#72504f')
            cvs.create_line(xx-18*unit, 0, xx-18*unit, yy-2*unit, fill='#97715b')
            cvs.create_line(xx+18*unit, 0, xx+18*unit, yy-2*unit, fill='#97715b')
            cvs.create_polygon(xx, yy-72*unit, xx+6*unit, yy-63*unit, xx, yy-54*unit,
                               xx-6*unit, yy-63*unit, fill='#ae8763', width=0)
        self.rings = [cvs.create_oval(0, 0, 0, 0, width=max(1, round(unit))) for _ in range(5)]
        self.medal = cvs.create_oval(0, 0, 0, 0, width=max(1, round(unit*2)))
        self.crown = [cvs.create_polygon(0, 0, 0, 0, 0, 0, width=0) for _ in range(4)]
        self.glints = [cvs.create_polygon(0, 0, 0, 0, 0, 0, width=0) for _ in range(52)]
        rng = Random(137)
        self.scatter = [(rng.uniform(0, tau), rng.uniform(.66, 1.57), rng.uniform(-.45, .45),
                         rng.uniform(1, 3.6), rng.randrange(4)) for _ in self.glints]
        lang = current_language()
        self.word = cvs.create_text(x, y+107*unit, text='恭喜你触发彩蛋' if lang != 'en' else 'You found the Easter egg!',
                                   font=face(round(35*unit), True))
        self.reward = cvs.create_text(x, y+155*unit,
            text='图鉴与攻略已解锁' if lang != 'en' else 'The Codex and Guides are unlocked',
            font=face(round(16*unit), True))
        self.rule = [cvs.create_line(0, 0, 0, 0, width=1) for _ in range(2)]

    def draw(self):
        cvs = self.canvas
        size = cvs.winfo_width(), cvs.winfo_height()
        if min(size) < 2:
            self.job = cvs.after(16, self.draw)
            return
        if size != self.size:
            self.setup(size)
        elapsed = monotonic()-self.start
        if elapsed >= 3.45:
            self.close()
            return
        enter = _ease(elapsed/.66)
        letters = _ease((elapsed-.30)/.55)
        reveal = _ease((elapsed-2.88)/.56)
        x, y = self.center
        unit = self.unit
        cvs.place_configure(rely=-reveal)
        for index, item in enumerate(self.rings):
            progress = _ease((elapsed-index*.09)/.93)
            radius = unit*(37+(31+index*23)*progress)
            cvs.coords(item, x-radius, y-radius, x+radius, y+radius)
            cvs.itemconfigure(item, outline=rgb_mix('#271c32', '#eeb771', progress*(.52-index*.07)))
        radius = unit*(36+21*enter)
        cvs.coords(self.medal,x-radius,y-radius,x+radius,y+radius)
        cvs.itemconfigure(self.medal, fill='#261e32', outline=rgb_mix('#3d2b42','#f7c77e',enter))
        paths = ((-34,-13,-22,-6,-9,-14,0,-28,9,-14,22,-6,34,-13,25,15,-25,15),
                 (-34,-13,-22,-6,-9,-14,0,-28,9,-14,22,-6,34,-13,21,1,-21,1),
                 (-29,16,29,16,25,23,-25,23),
                 (-7,-2,0,-10,7,-2,0,6))
        for item, points, tint in zip(self.crown, paths, ('#d59954','#ffdc99','#b97749','#fff4d7')):
            scale = unit*(.67+.33*enter)
            cvs.coords(item, *(coordinate*(scale)+(x if i%2==0 else y-8*unit*(1-enter))
                               for i, coordinate in enumerate(points)))
            cvs.itemconfigure(item, fill=rgb_mix('#382b40',tint,enter))
        for item,(angle, speed, drift, dot, color) in zip(self.glints,self.scatter):
            t = max(0., elapsed-.16)
            span = min(1.9, t)
            distance = (33+span*142*speed)*unit
            px = x+cos(angle)*distance+sin(span*2+angle)*drift*35*unit
            py = y+sin(angle)*distance*.68+span*span*16*unit
            r = dot*unit*(.45+.55*_ease(t/.34))
            glow = _ease(t/.25)*(1-_ease((t-1.7)/1.08))*(.65+.35*sin(t*7+angle)**2)
            tint = ('#ffd58a','#f29276','#fff5c7','#d0a0e0')[color]
            cvs.coords(item, px,py-r*2.2,px+r,py,px,py+r*2.2,px-r,py)
            cvs.itemconfigure(item, fill=rgb_mix('#221a30',tint,glow))
        cvs.coords(self.word,x,y+(120-13*letters)*unit)
        cvs.itemconfigure(self.word, fill=rgb_mix('#221a30','#fff0ca',letters))
        cvs.itemconfigure(self.reward, fill=rgb_mix('#221a30','#efbf79',letters))
        for side,item in zip((-1,1),self.rule):
            cvs.coords(item,x+side*130*unit,y+155*unit,x+side*(130+49*letters)*unit,y+155*unit)
            cvs.itemconfigure(item, fill=rgb_mix('#221a30','#a17752',letters))
        self.job = cvs.after(16, self.draw)

    def destroyed(self, _event):
        if self.job is not None:
            self.canvas.after_cancel(self.job)
            self.job = None

    def close(self):
        self.canvas.destroy()
        self.finished()
