"""Offline, spoiler-filtered in-game reference and campaign guides."""

from collections import OrderedDict
from functools import lru_cache
import json
from pathlib import Path
import sys
import cwmodel as tk
from cwmodel import ttk
from unicodedata import normalize
import webbrowser

from ui_language import current_language
from .layout import BG, GOLD, INK, INSET, LINE, MUTED, PANEL, bind_wrap, face, text
from .modal_shell import Shell, Tabs, action
from .text_entry import clear_affordance
from .window_registry import hide_on_close, new_page, when_opened


ACCENT = '#efbd73'
CATEGORIES = {
    'people': ('人物', 'People'),
    'buildings': ('建筑', 'Buildings'),
    'combat': ('敌群与战斗', 'Enemies & combat'),
    'mounts': ('坐骑与能力', 'Mounts & abilities'),
    'relics': ('隐士、神像与神器', 'Hermits, statues & relics'),
    'world': ('资源与岛屿', 'Resources & islands'),
    'start': ('开荒与经营', 'Settlement & economy'),
    'voyage': ('防御与跨海', 'Defence & voyages'),
    'campaigns': ('战役路线', 'Campaign routes'),
    'challenges': ('挑战岛', 'Challenge Islands'),
}
SCOPES = {
    'classic': ('欧洲经典', 'Classic'),
    'shogun': ('幕府时代', 'Shogun'),
    'dead': ('死亡之地', 'Dead Lands'),
    'norse': ('北欧之地', 'Norse Lands'),
    'olympus': ('奥林匹斯', 'Call of Olympus'),
    'pharaoh': ('法老之地', 'Pharaoh Lands'),
    'challenge': ('挑战岛', 'Challenge Islands'),
}
TITLES = {'codex': ('图鉴', 'Codex'), 'guide': ('攻略', 'Guides')}


def _normalized(value):
    return normalize('NFKC', value).casefold()


def library_assets():
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))/'assets'


@lru_cache(maxsize=1)
def catalogue():
    data = json.loads((library_assets()/'kingdom_library.json').read_text(encoding='utf-8'))
    entries = {item['id']: item for item in data['entries']}
    index = {}
    for ident, item in entries.items():
        names = _normalized(' '.join([*item['title'], *item.get('terms', ())]))
        words = [names, *item['intro'], *item['notes'], *CATEGORIES[item['category']]]
        for scope in item.get('scopes', ()):
            words.extend(SCOPES[scope])
        for section in item.get('sections', ()):
            words.extend((*section['title'], *section['text']))
        index[ident] = names, _normalized(' '.join(words))
    return entries, data['sources'], index


def matching_entries(view, query='', category='', scope='', spoilers=False):
    entries, _, index = catalogue()
    phrase = _normalized(query).strip()
    words = phrase.split()
    rows = [item for item in entries.values() if item['view'] == view
            and (not category or item['category'] == category)
            and (not scope or not item.get('scopes') or scope in item['scopes'])
            and (spoilers or not item.get('spoiler'))
            and all(word in index[item['id']][1] for word in words)]
    if words:
        def relevance(item):
            titles = tuple(map(_normalized, item['title']))
            names = index[item['id']][0]
            return (phrase in titles, any(phrase in title for title in titles),
                    phrase in names, sum(word in names for word in words))
        rows.sort(key=relevance, reverse=True)
    return rows


class KingdomLibrary:
    def __init__(self, ui):
        self.ui = ui
        self.language = current_language()
        self.lang = int(self.language == 'en')
        self.entries, self.sources, _ = catalogue()
        self.view = ''
        self.rows = ()
        self.selected = {}
        self.links = {}
        self.figures = OrderedDict()
        self.figure_name = None
        self.figure_width = 0
        self.figure_photo = None
        self.search_job = None
        self.top = top = new_page(ui.window)
        top.title('Crownwatch · ' + self.copy('王国藏书', 'Royal library'))
        top.geometry(f'{min(1040, top.winfo_screenwidth()-48)}x{min(738, top.winfo_screenheight()-76)}')
        top.minsize(min(675, top.winfo_screenwidth()-48), min(480, top.winfo_screenheight()-76))
        shell = Shell(top, self.copy('王国藏书', 'Royal library'), ACCENT, 'castle')
        self.tabs = Tabs(shell.navigation, (('codex', self.label(TITLES['codex']), 'castle'),
                        ('guide', self.label(TITLES['guide']), 'flag')), self.select_view, ACCENT)
        self.tabs.pack(fill='x')
        self.spoilers = tk.BooleanVar(top, False)
        ui.chip(shell.actions, self.copy('显示剧透', 'Show spoilers'), self.spoilers,
                self.refresh, ACCENT, glyph='book').pack(side='left')
        action(shell.actions, self.copy('关闭', 'Close'), hide_on_close(top)).pack(side='right')
        self.build_filters(shell.body)
        self.build_reader(shell.body)
        self.top.bind('<Control-f>', lambda _: self.entry.focus_set())
        self.top.bind('<Destroy>', self.on_destroy, add='+')
        when_opened(top, lambda: self.entry.focus_set(), repeat=True)

    def copy(self, chinese, english):
        return english if self.lang else chinese

    def label(self, pair):
        return pair[self.lang]

    def build_filters(self, parent):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill='x', pady=(3, 9))
        search = tk.Frame(row, bg=INSET, highlightbackground=LINE, highlightthickness=1)
        search.pack(side='left', fill='x', expand=True, padx=(0, 8))
        text(search, self.copy('搜索', 'Search'), fg=MUTED, bg=INSET, size=12).pack(side='left', padx=(9, 6))
        self.query = tk.StringVar(self.top)
        self.entry = tk.Entry(search, textvariable=self.query, bg=INSET, fg=INK,
                              insertbackground=INK, highlightthickness=0, relief='flat', font=face(15), width=9)
        self.entry.pack(side='left', fill='x', expand=True, ipady=7, padx=(0, 5))
        clear_affordance(search, self.entry, self.query, background=INSET, foreground=INK, font=face(16, True))
        self.query.trace_add('write', self.on_query)
        self.categories = ttk.Combobox(row, state='readonly', width=14)
        self.scopes = ttk.Combobox(row, state='readonly', width=15,
            values=[self.copy('所有战役', 'All campaigns'), *map(self.label, SCOPES.values())])
        self.categories.pack(side='left', padx=(0, 6))
        self.scopes.pack(side='left')
        self.scopes.current(0)
        for box in (self.categories, self.scopes):
            box.bind('<<ComboboxSelected>>', lambda _: self.refresh())

    def build_reader(self, parent):
        region = tk.PanedWindow(parent, bg=LINE, bd=0, sashwidth=4, opaqueresize=False)
        region.pack(fill='both', expand=True)
        roster = tk.Frame(region, bg=INSET, highlightbackground=LINE, highlightthickness=1)
        region.add(roster, width=244, minsize=158, stretch='never')
        self.result_count = text(roster, fg=MUTED, bg=INSET, size=12)
        self.result_count.pack(anchor='w', padx=11, pady=(10, 6))
        scroll = ttk.Scrollbar(roster)
        scroll.pack(side='right', fill='y', padx=(0, 4), pady=(0, 4))
        self.list = tk.Listbox(roster, bg=INSET, fg=INK, selectbackground='#574123',
                               selectforeground='#fff3d5', borderwidth=0, highlightthickness=0,
                               activestyle='none', yscrollcommand=scroll.set, exportselection=False,
                               font=face(14), width=20)
        self.list.pack(side='left', fill='both', expand=True, padx=(5, 0), pady=(0, 5))
        scroll.configure(command=self.list.yview)
        self.list.bind('<<ListboxSelect>>', self.on_select)
        self.entry.bind('<Down>', lambda _: self.list.focus_set())
        self.entry.bind('<Return>', lambda _: self.refresh())

        paper = tk.Frame(region, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        region.add(paper, minsize=310, stretch='always')
        self.kicker = text(paper, fg=ACCENT, size=12, bold=True)
        self.kicker.pack(fill='x', padx=18, pady=(15, 2))
        self.heading = text(paper, fg=INK, size=23, bold=True, justify='left')
        self.heading.pack(fill='x', padx=18, pady=(0, 12))
        bind_wrap(self.kicker, paper, 30)
        bind_wrap(self.heading, paper, 30)
        tk.Frame(paper, bg=LINE, height=1).pack(fill='x', padx=18)
        frame = tk.Frame(paper, bg=PANEL)
        frame.pack(fill='both', expand=True, padx=(12, 5), pady=(8, 5))
        scroll = ttk.Scrollbar(frame)
        scroll.pack(side='right', fill='y')
        self.article = tk.Text(frame, bg=PANEL, fg=INK, relief='flat', borderwidth=0,
                               highlightthickness=0, wrap='word' if self.lang else 'char',
                               padx=7, pady=5, font=face(14),
                               spacing1=1, spacing3=8, yscrollcommand=scroll.set, cursor='arrow')
        self.article.pack(side='left', fill='both', expand=True)
        scroll.configure(command=self.article.yview)
        self.article.tag_bind('link', '<Button-1>', self.follow_link)
        self.article.tag_bind('link', '<Enter>', lambda _: self.article.configure(cursor='hand2'))
        self.article.tag_bind('link', '<Leave>', lambda _: self.article.configure(cursor='arrow'))
        self.article.bind('<Configure>', self.resize_figure, add='+')

    def select_view(self, view):
        if self.view == view:
            return
        self.view = view
        self.tabs.select(view)
        self.groups = tuple(dict.fromkeys(item['category'] for item in self.entries.values() if item['view'] == view))
        self.categories.configure(values=[self.copy('所有主题', 'All subjects'),
                                         *[self.label(CATEGORIES[key]) for key in self.groups]])
        self.categories.current(0)
        self.refresh()

    def on_query(self, *_):
        if self.search_job is not None:
            self.top.after_cancel(self.search_job)
        self.search_job = self.top.after(65, self.refresh)

    def refresh(self, select=None):
        if self.search_job is not None:
            self.top.after_cancel(self.search_job)
            self.search_job = None
        if not self.view:
            return
        category = ('', *self.groups)[max(0, self.categories.current())]
        scope = ('', *SCOPES)[max(0, self.scopes.current())]
        self.rows = matching_entries(self.view, self.query.get(), category, scope, self.spoilers.get())
        chosen = select or self.selected.get(self.view)
        pick = next((index for index, item in enumerate(self.rows) if item['id'] == chosen), 0)
        self.list.delete(0, 'end')
        if self.rows:
            self.list.insert('end', *('  '+self.label(item['title']) for item in self.rows))
            self.list.selection_set(pick)
            self.list.activate(pick)
            self.list.see(pick)
        self.result_count.configure(text=str(len(self.rows))+' '+self.copy('条目', 'entries'))
        self.show_item(self.rows[pick] if self.rows else None)

    def on_select(self, _event):
        selection = self.list.curselection()
        if selection and selection[0] < len(self.rows):
            self.show_item(self.rows[selection[0]])

    def show_item(self, item):
        article = self.article
        article.configure(state='normal')
        for tag in article.tag_names():
            if tag.startswith('link_'):
                article.tag_delete(tag)
        self.links.clear()
        article.mark_unset(*(name for name in article.mark_names() if name.startswith('section_')))
        article.delete('1.0', 'end')
        self.figure_name = self.figure_photo = None
        self.figure_width = 0
        artwork = self.ui.appearance
        mode = artwork.ordinary.get()
        from .appearance import tint
        accent = tint(mode, ACCENT, 'ink')
        article.tag_configure('intro', foreground=accent, font=face(15, True), spacing3=13)
        article.tag_configure('heading', foreground=accent, font=face(15, True), spacing1=11, spacing3=4)
        article.tag_configure('caption', foreground=tint(mode, MUTED, 'ink'), font=face(12), spacing3=12)
        if item is None:
            self.kicker.configure(text='')
            self.heading.configure(text=self.copy('没有找到条目', 'No matching entries'))
            article.insert('end', self.copy('换个名称或缩小筛选范围。', 'Try a different term or fewer filters.'))
            article.configure(state='disabled')
            return
        self.selected[self.view] = item['id']
        scope = ' / '.join(self.label(SCOPES[key]) for key in item.get('scopes', ()))
        caption = self.label(CATEGORIES[item['category']])
        self.kicker.configure(text='  ·  '.join(filter(None, (caption, scope))))
        self.heading.configure(text=self.label(item['title']))
        article.insert('end', self.label(item['intro'])+'\n', 'intro')
        sections = item.get('sections', ())
        if len(sections) > 2:
            for number, section in enumerate(sections):
                if number:
                    article.insert('end', '   /   ')
                mark = f'section_{number}'
                self.article_link(mark, self.label(section['title']), accent,
                                  lambda key=mark: article.yview(key), ending='')
            article.insert('end', '\n')
        if figure := item.get('illustration'):
            self.figure_name = figure['name']
            photo = self.figure_image(self.article.winfo_width())
            if photo is not None:
                self.figure_photo = photo
                article.image_create('end', name='article_figure', image=photo, pady=6)
                article.insert('end', '\n'+self.label(figure['caption'])+'\n', 'caption')
        for paragraph in item['notes'][self.lang].split('\n'):
            article.insert('end', paragraph+'\n')
        for number, section in enumerate(sections):
            mark = f'section_{number}'
            article.mark_set(mark, 'end-1c')
            article.mark_gravity(mark, tk.LEFT)
            article.insert('end', self.label(section['title'])+'\n', 'heading')
            article.insert('end', self.label(section['text'])+'\n')
        related = [self.entries[key] for key in item.get('related', ()) if self.spoilers.get() or not self.entries[key].get('spoiler')]
        if related:
            article.insert('end', self.copy('相关条目', 'Related reading')+'\n', 'heading')
        for row in related:
            self.article_link('entry_'+row['id'], self.label(row['title']), accent, lambda key=row['id']: self.open_entry(key))
        article.insert('end', self.copy('参考资料', 'Sources')+'\n', 'heading')
        for key in item['refs']:
            source = self.sources[key]
            self.article_link('source_'+key, self.label(source['title']), accent, lambda url=source['url']: webbrowser.open_new_tab(url))
        article.yview_moveto(0)
        article.configure(state='disabled')

    def figure_image(self, paper_width):
        # Three discrete sizes keep sash drags from resampling the artwork on each pixel.
        width = 408 if paper_width >= 434 else 320 if paper_width >= 345 else 242
        key = self.figure_name, width
        if key not in self.figures:
            from PIL import Image
            import cwmodel as ImageTk
            path = library_assets()/'kingdom_library_art'/(self.figure_name+'.png')
            try:
                with Image.open(path) as image:
                    scaled = image.resize((width, round(width*image.height/image.width)), Image.Resampling.LANCZOS)
                    self.figures[key] = ImageTk.PhotoImage(scaled, master=self.article)
            except (OSError, tk.TclError):
                return None
            if len(self.figures)>12:
                self.figures.popitem(last=False)
        self.figures.move_to_end(key)
        self.figure_width = width
        return self.figures[key]

    def resize_figure(self, event):
        if self.figure_photo is None:
            return
        previous_width = self.figure_width
        photo = self.figure_image(event.width)
        if photo is not None and self.figure_width != previous_width:
            self.article.image_configure('article_figure', image=photo)
            self.figure_photo = photo

    def article_link(self, key, title, accent, callback, ending='\n'):
        tag = 'link_'+key
        self.links[tag] = callback
        self.article.insert('end', title+ending, ('link',tag))
        self.article.tag_configure(tag, foreground=accent, underline=True)

    def follow_link(self, event):
        for tag in self.article.tag_names(f'@{event.x},{event.y}'):
            if tag in self.links:
                self.links[tag]()
                return 'break'

    def open_entry(self, key):
        self.select_view(self.entries[key]['view'])
        self.categories.current(0)
        self.scopes.current(0)
        self.query.set('')
        self.refresh(select=key)

    def on_destroy(self, event):
        if event.widget is self.top and self.search_job is not None:
            self.top.after_cancel(self.search_job)
            self.search_job = None
