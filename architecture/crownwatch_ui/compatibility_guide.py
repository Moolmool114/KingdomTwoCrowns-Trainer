"""Offline help window shared by the main manual and the diagnostic guide."""
from dataclasses import dataclass
import cwmodel as tk
from cwmodel import messagebox, ttk

from ui_language import current_language, tr
from .dialogs import theme
from .help_content import ManualSection, docs_directory, guide_content, manual_content, search_key, step_figures
from .layout import BG, GOLD, GREEN, INK, INSET, LINE, MUTED, PANEL, RED, face, rgb_mix, text
from .modal_shell import Shell, Tabs, action
from .search_highlight import matching_pattern
from .window_registry import child_page


def open_guide(parent, section='compat-start', finding=None):
    return _open_help(parent, 'guide', section, finding)


def open_manual_reader(parent, section=None, *, window_key='compatibility_guide'):
    return _open_help(parent, 'manual', section, window_key=window_key)


def _open_help(parent, mode, section=None, finding=None, *, window_key='compatibility_guide'):
    top = child_page(parent._root(), window_key, True)
    if not hasattr(top, 'guide_reader'):
        top.guide_reader = GuideReader(top)
    if top.guide_reader.show(mode, section, finding):
        return top
    if top.guide_reader.mode is None:
        top.destroy()
    return None


@dataclass
class Illustration:
    name: str
    anchor: str
    image_id: str
    limit: int = 0
    photo: object = None


class GuideReader:
    def __init__(self, top):
        self.top = top
        self.mode = self.current = self.finding = None
        self.language = int(current_language() == 'en')
        self.last_section = {}
        self.choices = ()
        self.terms = ()
        self.pictures = []
        self.picture_job = self.style_job = self.search_job = None
        self.nav_job = None

        self.set_title()
        width, height = top.winfo_screenwidth() - 42, top.winfo_screenheight() - 76
        top.geometry(f'{min(1040, width)}x{min(760, height)}')
        top.minsize(min(630, width), min(490, height))
        try:
            top.iconbitmap(str(docs_directory().parent / 'assets' / 'crownwatch.ico'))
        except tk.TclError:
            pass

        shell = Shell(top, '使用帮助', GOLD, 'book', compact=True)
        action(shell.actions, '关闭', top.destroy).pack(side='right')
        self.actual_size = action(shell.actions, '放大截图', self.open_picture, symbol='panels')
        self.status = tk.Label(shell.actions, bg=shell.actions.cget('bg'), fg=MUTED, font=face(13), anchor='w')
        self.status.pack(side='left', padx=(3, 8))

        toolbar = tk.Frame(shell.body, bg=BG)
        toolbar.pack(fill='x', pady=(2, 10))
        self.tabs = Tabs(toolbar, (('manual', '使用说明书', 'book'), ('guide', '图文排查指引', 'radar')),
                         self.show, GOLD)
        self.tabs.pack(side='left', fill='x', expand=True)

        search = tk.Frame(toolbar, bg=INSET, highlightbackground=LINE, highlightthickness=1)
        search.pack(side='right', pady=1)
        text(search, '搜索', fg=MUTED, size=13).pack(side='left', padx=(9, 5))
        self.query = tk.StringVar(top)
        self.search_box = tk.Entry(search, textvariable=self.query, bg=INSET, fg=INK, insertbackground=INK,
                                   width=14, font=face(15), bd=0, highlightthickness=0)
        self.search_box.pack(side='left', ipady=5)
        self.search_box.bind('<FocusIn>', lambda _: search.configure(highlightbackground=GOLD))
        self.search_box.bind('<FocusOut>', lambda _: search.configure(highlightbackground=LINE))
        action(search, '清空', self.clear_search).pack(side='right', padx=3, pady=3)

        region = tk.Frame(shell.body, bg=BG)
        region.pack(fill='both', expand=True)
        region.columnconfigure(1, weight=1)
        region.rowconfigure(0, weight=1)
        navigation = tk.Frame(region, bg=INSET, highlightbackground=LINE, highlightthickness=1)
        navigation.grid(row=0, column=0, sticky='nsew', padx=(0, 10))
        self.nav_title = text(navigation, '', fg=GOLD, size=14, bold=True)
        self.nav_title.pack(fill='x', padx=13, pady=(12, 8))
        topic_scroll = ttk.Scrollbar(navigation, style='Crownwatch.Vertical.TScrollbar')
        self.contents = ttk.Treeview(navigation, show='tree', selectmode='browse', height=1)
        self.contents.column('#0', width=177, minwidth=160, stretch=True)
        self.contents.pack(fill='both', expand=True, padx=(6, 3), pady=(0, 8))

        def nav_scroll(first, last):
            topic_scroll.set(first, last)
            visible = float(first) > 0 or float(last) < 1
            if visible and not topic_scroll.winfo_manager():
                topic_scroll.pack(side='right', fill='y', padx=(0, 3), pady=(0, 7), before=self.contents)
            elif not visible and topic_scroll.winfo_manager():
                topic_scroll.pack_forget()

        topic_scroll.configure(command=self.contents.yview)
        self.contents.configure(yscrollcommand=nav_scroll)
        self.contents.bind('<<TreeviewSelect>>', self.choose)
        self.contents.bind('<Configure>', self.schedule_selection)

        paper = tk.Frame(region, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        paper.grid(row=0, column=1, sticky='nsew')
        scrollbar = ttk.Scrollbar(paper, style='Crownwatch.Vertical.TScrollbar')
        scrollbar.pack(side='right', fill='y', padx=(0, 4), pady=8)
        self.article = tk.Text(paper, bg=PANEL, fg=INK, relief='flat', bd=0, highlightthickness=0,
                               wrap='word', width=1, padx=22, pady=15, font=face(15),
                               spacing2=4, yscrollcommand=scrollbar.set, cursor='xterm')
        self.article.pack(fill='both', expand=True)
        scrollbar.configure(command=self.article.yview)
        self.article.bind('<Configure>', self.resize_article, add='+')
        self.article.tag_bind('figure_link', '<Button-1>', self.open_figure_at)
        self.article.tag_bind('figure_link', '<Enter>', lambda _: self.article.configure(cursor='hand2'))
        self.article.tag_bind('figure_link', '<Leave>', lambda _: self.article.configure(cursor='xterm'))

        self.query_trace = self.query.trace_add('write', self.schedule_search)
        self.search_box.bind('<Return>', self.open_search_result)
        top.bind('<Control-f>', self.focus_search)
        top.bind('<FocusIn>', self.check_language, add='+')
        for sequence in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            top.bind(sequence, self.wheel)
        top.bind('<Escape>', self.escape)
        top.bind('<Destroy>', self.dispose, add='+')
        self.appearance = getattr(getattr(top._root(), '_crownwatch_ui', None), 'appearance', None)
        self.theme_trace = (self.appearance.ordinary.trace_add('write', self.defer_style)
                            if self.appearance is not None else None)
        theme(top)
        self.style_index()
        self.style_article()

    def set_title(self):
        self.top.title('Crownwatch · ' + tr('使用帮助'))

    def style_index(self):
        style = ttk.Style(self.top)
        name = 'Crownwatch.Help.Treeview'
        style.configure(name, background=INSET, fieldbackground=INSET, foreground=INK, font=face(14),
                        rowheight=29, borderwidth=0, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE,
                        relief='flat')
        style.map(name, background=[('selected', rgb_mix(PANEL, GOLD, .26))],
                  foreground=[('selected', INK)])
        self.contents.configure(style=name)

    def style_article(self):
        self.style_job = None
        self.article_scale = getattr(self.top._root(), '_software_text_scale_factor', 1.)
        colours = self.appearance.colour if self.appearance is not None else lambda value, role: value
        article = self.article
        def font(size, bold=False):
            return face(round(size * self.article_scale), bold)

        article.tag_configure('title', font=font(26, True), spacing3=10)
        article.tag_configure('intro', font=font(16), foreground=colours(MUTED, 'ink'), spacing3=13)
        article.tag_configure('warning', font=font(15, True), foreground=colours(RED, 'ink'), spacing3=12)
        article.tag_configure('section', font=font(15, True), foreground=colours(GOLD, 'ink'),
                              spacing1=12, spacing3=6)
        article.tag_configure('verify', font=font(15, True), foreground=colours(GREEN, 'ink'),
                              spacing1=15, spacing3=5)
        article.tag_configure('step', font=font(16, True), spacing1=7, spacing3=4)
        article.tag_configure('number', foreground=colours(GOLD, 'ink'))
        article.tag_configure('body', spacing3=10)
        article.tag_configure('step_body', lmargin1=25, lmargin2=25, spacing3=11)
        article.tag_configure('result', background=colours(INSET, 'surface'),
                              foreground=colours(INK, 'ink'), lmargin1=10, lmargin2=10, rmargin=10,
                              spacing1=4, spacing3=6)
        article.tag_configure('caption', font=font(13), foreground=colours(MUTED, 'ink'),
                              lmargin1=11, lmargin2=11, spacing3=12)
        article.tag_configure('figure_link', font=font(13, True), foreground=colours(GOLD, 'ink'),
                              underline=True, lmargin1=11, spacing3=12)
        article.tag_configure('match', foreground=colours(INK, 'ink'),
                              background=colours(rgb_mix(PANEL, GOLD, .28), 'surface'))
        self.contents.tag_configure('category', foreground=colours(GOLD, 'ink'), font=font(14, True))

    def defer_style(self, *_):
        if self.style_job is None:
            self.style_job = self.top.after_idle(self.style_article)

    def label(self, value):
        return value[self.language]

    def show(self, mode, section=None, finding=None):
        language = int(current_language() == 'en')
        if mode == self.mode and self.language == language:
            if section is None:
                return True
            selected_finding = (section, finding) if finding else None
            if section == self.current and self.finding == selected_finding and not self.query.get():
                return True
        try:
            content = guide_content()
            if mode == 'manual':
                self.tutorial_groups = {
                    key: tuple(item['id'] for item in content.get(key, ()))
                    for key in ('quickstart', 'walkthroughs')
                }
                pages = {item['id']: item for key in self.tutorial_groups for item in content.get(key, ())}
                pages.update((item.key, item) for item in manual_content())
                self.tutorial_groups['reference'] = tuple(item for item, page in pages.items()
                                                          if isinstance(page, ManualSection))
            else:
                pages = {item['id']: item for item in content['topics']}
        except (OSError, ValueError):
            messagebox.showerror(tr('使用帮助'), tr('帮助文件打不开。请在软件目录的 docs 文件夹里打开「使用说明书.html」。'),
                                 parent=self.top)
            return False
        self.language, self.mode, self.pages = language, mode, pages
        self.figures = content['figures']
        self.set_title()
        self.finding = (section, finding) if section in pages and finding else None
        if self.tabs.selected != mode:
            self.tabs.select(mode)
        self.nav_title.configure(text='目录' if mode == 'manual' else '排查主题')
        selected = section if section in pages else self.last_section.get(mode)
        if self.query.get():
            self.query.set('')
        self.refresh(selected)
        return True

    def check_language(self, _event):
        if self.mode is not None and self.language != int(current_language() == 'en'):
            self.language = int(current_language() == 'en')
            self.set_title()
            self.refresh(self.current)

    def focus_search(self, _event=None):
        self.search_box.focus_set()
        self.search_box.selection_range(0, 'end')
        return 'break'

    def clear_search(self):
        self.query.set('')
        self.focus_search()

    def escape(self, _event=None):
        if self.top.focus_get() is self.search_box and self.query.get():
            self.clear_search()
        else:
            self.top.destroy()
        return 'break'

    def schedule_search(self, *_):
        if self.search_job is None:
            self.search_job = self.top.after_idle(self.run_search)

    def run_search(self):
        self.search_job = None
        self.refresh()

    def matches(self, *values):
        search = search_key(' '.join(values))
        return all(term in search for term in self.terms)

    def manual_entries(self, page):
        if self.matches(page.title, tr(page.title), page.introduction):
            return page.entries
        return tuple((title, body) for title, body in page.entries if self.matches(title, body))

    def refresh(self, preferred=None):
        if self.search_job is not None:
            self.top.after_cancel(self.search_job)
            self.search_job = None
        self.terms = tuple(search_key(self.query.get()).split())
        self.pattern = matching_pattern(' '.join(self.terms))
        found = {}
        count = 0
        for key, page in self.pages.items():
            if isinstance(page, ManualSection):
                entries = self.manual_entries(page)
                if entries:
                    found[key] = tr(page.title)
                    count += len(entries)
            else:
                steps = (self.label(value) for pair in page['steps'] for value in pair)
                followup = self.label(page['followup']) if 'followup' in page else ''
                if self.matches(self.label(page['title']), self.label(page['intro']),
                                self.label(page['verify']), followup, *steps):
                    found[key] = self.label(page['navigation'])
                    count += 1

        self.choices = tuple(found)
        self.contents.delete(*self.contents.get_children())
        if self.mode == 'manual':
            groups = (('quickstart', '新手图解'), ('walkthroughs', '常用功能图解'), ('reference', '功能说明'))
            for group, label in groups:
                rows = [key for key in self.tutorial_groups[group] if key in found]
                if rows:
                    self.contents.insert('', 'end', iid=group, text=tr(label), open=True, tags=('category',))
                    for key in rows:
                        self.contents.insert(group, 'end', iid=key, text=found[key])
        else:
            for key, label in found.items():
                self.contents.insert('', 'end', iid=key, text=label)

        if self.terms:
            self.status.configure(text=tr('找到 {0} 项').format(count))
        else:
            self.status.configure(text='Ctrl+F 搜索     ·     Esc 关闭')
        key = preferred or self.last_section.get(self.mode)
        if key not in found:
            key = next(iter(found), None)
        self.select(key)

    def select(self, key):
        if key is not None:
            self.contents.selection_set(key)
            self.contents.focus(key)
            self.contents.see(key)
            self.schedule_selection()
        self.render(key)

    def open_search_result(self, _event=None):
        if self.search_job is not None:
            self.refresh()
        if self.choices:
            self.article.focus_set()
        return 'break'

    def choose(self, _event=None):
        picked = self.contents.selection()
        if picked and picked[0] in self.pages and picked[0] != self.current:
            self.render(picked[0])

    def schedule_selection(self, _event=None):
        if self.nav_job is None:
            self.nav_job = self.top.after_idle(self.keep_selection_in_view)

    def keep_selection_in_view(self):
        self.nav_job = None
        selected = self.contents.selection()
        if selected:
            key = selected[0]
            parent = self.contents.parent(key)
            self.contents.see(key)
            if parent and not self.contents.prev(key):
                self.contents.see(parent)

    def line(self, value, tag):
        if not self.pattern:
            self.article.insert('end', value + '\n', tag)
            return
        spans = []
        position = 0
        for match in self.pattern.finditer(value):
            spans.extend((value[position:match.start()], (tag,), match[0], (tag, 'match')))
            position = match.end()
        spans.extend((value[position:] + '\n', (tag,)))
        self.article.insert('end', *spans)

    def render(self, key):
        self.current = key
        article = self.article
        if self.picture_job is not None:
            self.top.after_cancel(self.picture_job)
            self.picture_job = None
        article.configure(state='normal')
        article.delete('1.0', 'end')
        if self.pictures:
            article.mark_unset(*(figure.anchor for figure in self.pictures))
            self.pictures.clear()
        article.configure(cursor='xterm')
        if key is None:
            self.line(tr('没有找到相关内容'), 'title')
            self.line(tr('试试按钮名、快捷键或更短的词。'), 'intro')
        else:
            self.last_section[self.mode] = key
            page = self.pages[key]
            if isinstance(page, ManualSection):
                self.render_manual(page)
            else:
                self.render_guide(page)
        article.configure(state='disabled')
        article.yview_moveto(0)
        self.actual_size.pack_forget()
        if len(self.pictures) == 1:
            self.actual_size.pack(side='right', padx=(0, 8))
        if self.pictures:
            self.draw_picture()

    def render_manual(self, page):
        self.line(tr(page.title), 'title')
        if page.introduction:
            self.line(page.introduction, 'intro')
        for label, description in self.manual_entries(page):
            self.line(label, 'step')
            self.line(description, 'body')

    def render_guide(self, topic):
        self.line(self.label(topic['title']), 'title')
        self.line(self.label(topic['intro']), 'intro')
        if topic.get('warning'):
            self.line(self.label(topic['warning']), 'warning')
        if self.finding and self.finding[0] == self.current:
            self.line(tr('这台电脑的检测结果'), 'section')
            self.line(self.finding[1], 'result')
        figures = step_figures(topic)
        effect = topic.get('effect')
        links = len(figures) + bool(effect) > 1
        if 0 in figures:
            self.insert_picture(figures[0], links)
        if self.mode == 'manual' and 0 in figures:
            self.render_result(topic)
        self.line(tr('按顺序操作'), 'section')
        for index, (heading, instructions) in enumerate(topic['steps'], 1):
            self.article.insert('end', f'{index}.  ', ('step', 'number'))
            self.line(self.label(heading), 'step')
            self.line(self.label(instructions), 'step_body')
            if index in figures:
                self.insert_picture(figures[index], links)
        if self.mode == 'guide' or 0 not in figures:
            self.render_result(topic)
        if effect:
            self.line(tr('游戏里的样子'), 'section')
            self.insert_picture(effect, links)
        if 'followup' in topic:
            self.line(tr('还不行的话，记下这些'), 'section')
            self.line(self.label(topic['followup']), 'body')

    def render_result(self, topic):
        self.line(tr('点完会看到' if self.mode == 'manual' else '看到这些就好了'), 'verify')
        self.line(self.label(topic['verify']), 'body')

    def insert_picture(self, name, link):
        index = len(self.pictures)
        anchor = f'help_picture_{index}' if index else 'help_picture'
        self.pictures.append(Illustration(name, anchor, f'help_figure_{index}'))
        self.article.mark_set(anchor, 'end-1c')
        self.article.mark_gravity(anchor, 'left')
        self.line('\n' + self.label(self.figures[name]['caption']), 'caption')
        if link:
            self.article.insert('end', tr('放大这张截图'), ('figure_link', f'figure_ref_{index}'))
            self.article.insert('end', '\n', 'figure_link')

    @property
    def picture(self):
        return self.pictures[0].photo if self.pictures else None

    @property
    def picture_name(self):
        return self.pictures[0].name if self.pictures else None

    def open_figure_at(self, event):
        for tag in self.article.tag_names(f'@{event.x},{event.y}'):
            if tag.startswith('figure_ref_'):
                self.open_picture(int(tag.removeprefix('figure_ref_')))
                return 'break'

    def resize_article(self, _event):
        if self.article_scale != getattr(self.top._root(), '_software_text_scale_factor', 1.):
            self.defer_style()
        self.schedule_picture()

    def schedule_picture(self):
        if self.pictures and self.picture_job is None:
            self.picture_job = (self.top.after_idle(self.draw_picture) if self.picture is None
                                else self.top.after(85, self.draw_picture))

    def draw_picture(self):
        self.picture_job = None
        if not self.pictures:
            return
        padding = self.article.winfo_pixels(self.article.cget('padx'))
        available = self.article.winfo_width() - 2 * (padding + 11)
        if available < 144:
            return
        for slot in self.pictures:
            figure = self.figures[slot.name]
            width, height = figure['size']
            limit = min(704, available // 32 * 32, width, max(1, int(width * 330 / height)))
            if limit != slot.limit:
                self.paint_picture(slot, figure, limit)
                if len(self.pictures) > 1:
                    self.picture_job = self.top.after_idle(self.draw_picture)
                break

    def paint_picture(self, slot, figure, limit):
        import cwmodel as ImageTk
        from .help_figures import marked_picture
        slot.limit = limit
        try:
            pixels = marked_picture(slot.name, figure, (limit, 330))
            image = ImageTk.PhotoImage(pixels, master=self.top)
        except (OSError, ValueError, tk.TclError):
            return
        if slot.photo is None:
            self.article.configure(state='normal')
            self.article.image_create(slot.anchor, name=slot.image_id, image=image, padx=11, pady=4)
            self.article.configure(state='disabled')
        else:
            self.article.image_configure(slot.image_id, image=image)
        slot.photo = image

    def open_picture(self, index=0):
        if not 0 <= index < len(self.pictures):
            return
        name = self.pictures[index].name
        old = child_page(self.top, 'guide_picture')
        if old is not None:
            if old.picture_name == name:
                return
            old.destroy()
        top = child_page(self.top, 'guide_picture', True)
        top.picture_name = name
        top.title('Crownwatch · ' + tr('放大截图'))
        import cwmodel as ImageTk
        from .help_figures import marked_picture
        try:
            pixels = marked_picture(name, self.figures[name])
            photo = ImageTk.PhotoImage(pixels, master=top)
        except (OSError, ValueError, tk.TclError):
            top.destroy()
            return
        top.picture = photo
        shell = Shell(top, '放大截图', GOLD, 'panels', compact=True)
        action(shell.actions, '关闭', top.destroy).pack(side='right')
        reading = tk.Text(shell.body, bg=PANEL, width=1, wrap='none', bd=0, highlightthickness=0)
        vertical = ttk.Scrollbar(shell.body, command=reading.yview, style='Crownwatch.Vertical.TScrollbar')
        horizontal = ttk.Scrollbar(shell.body, orient='horizontal', command=reading.xview)
        vertical.pack(side='right', fill='y')
        horizontal.pack(side='bottom', fill='x')
        reading.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        reading.pack(fill='both', expand=True)
        reading.image_create('1.0', image=photo)
        reading.configure(state='disabled')
        top.geometry(f'{min(photo.width()+56, top.winfo_screenwidth()-42)}x{min(photo.height()+120, top.winfo_screenheight()-76)}')
        top.bind('<MouseWheel>', lambda event: self.wheel(event, reading))
        top.bind('<Escape>', lambda _: top.destroy())

    def wheel(self, event, target=None):
        target = target or (self.contents if event.widget is self.contents else self.article)
        delta = -1 if event.num == 4 else 1 if event.num == 5 else -int(event.delta / 120)
        if delta:
            target.yview_scroll(delta * 3, 'units')
        return 'break'

    def dispose(self, event):
        if event.widget is self.top:
            for job in (self.picture_job, self.style_job, self.search_job, self.nav_job):
                if job is not None:
                    self.top.after_cancel(job)
            self.query.trace_remove('write', self.query_trace)
            if self.theme_trace is not None:
                self.appearance.ordinary.trace_remove('write', self.theme_trace)
