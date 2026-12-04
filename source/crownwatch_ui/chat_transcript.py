"""Native text layout for a conversation and the assistant's Markdown."""

from functools import lru_cache
import tkinter as tk
from tkinter import font as tkfont

from .dialogs import assets
from .layout import BLUE, GOLD, MUTED, rgb_mix
from .modal_shell import text
from ui_language import tr


@lru_cache(maxsize=1)
def _markdown():
    from markdown_it import MarkdownIt
    return MarkdownIt('commonmark', {'html': False}).enable(('table', 'strikethrough'))


def markdown_runs(source):
    """Yield native text runs. All content is text, including links and image descriptions."""
    inline_styles = {'strong': 'bold', 'em': 'italic', 's': 'strike', 'link': 'link'}
    blocks = []
    first_cell = True
    for token in _markdown().parse(source):
        kind = token.type
        if kind in ('heading_open', 'blockquote_open'):
            blocks.append('heading' if kind == 'heading_open' else 'quote')
        elif kind in ('heading_close', 'blockquote_close'):
            blocks.pop()
            if kind == 'heading_close':
                yield '\n', ()
        elif kind in ('fence', 'code_block'):
            styles = ('codeblock', 'code_cjk') if any(ord(c) >= 0x2e80 for c in token.content) else ('codeblock',)
            yield token.content.rstrip('\n') + '\n', styles
        elif kind == 'list_item_open':
            yield '•  ' if token.markup in ('-', '*', '+') else str(token.info or 1) + token.markup + '  ', ('bullet',)
        elif kind == 'paragraph_close':
            yield '\n', ()
        elif kind == 'tr_open':
            first_cell = True
            blocks.append('table')
        elif kind == 'tr_close':
            yield '\n', tuple(blocks)
            blocks.pop()
        elif kind in ('td_open', 'th_open'):
            if not first_cell:
                yield '\t│  ', ('table', 'separator')
            first_cell = False
            if kind == 'th_open':
                blocks.append('bold')
        elif kind == 'th_close':
            blocks.pop()
        elif kind == 'hr':
            yield '────────\n', ('separator',)
        elif kind == 'inline':
            runs = list(blocks)
            href = None
            for part in token.children or ():
                name = part.type.removesuffix('_open').removesuffix('_close')
                if name in inline_styles and part.nesting:
                    if part.nesting == 1:
                        runs.append(inline_styles[name])
                        if name == 'link':
                            href = part.attrGet('href')
                    else:
                        runs.pop()
                        if name == 'link' and href:
                            yield f' ({href})', ('link',)
                            href = None
                elif part.type in ('softbreak', 'hardbreak'):
                    yield ('\n' if part.type == 'hardbreak' else ' '), tuple(runs)
                elif part.type == 'code_inline':
                    styles = ('code', 'code_cjk') if any(ord(c) >= 0x2e80 for c in part.content) else ('code',)
                    yield part.content, (*runs, *styles)
                elif part.type in ('text', 'image'):
                    yield part.content, tuple(runs)


class ChatTranscript:
    def __init__(self, widget):
        self.widget = widget
        self.marks = []
        self.sequence = 0
        self.style_key = None
        self.table_width = None
        self.fonts = {}
        self.empty = True
        widget.bind('<Configure>', lambda _: self.styles(), add='+')
        self.styles()

    def styles(self):
        w = self.widget
        table_width = min(142, max(88, w.winfo_width() // 4))
        if table_width != self.table_width:
            w.tag_configure('table', tabs=tuple(table_width * i for i in range(1, 8)), spacing1=2, spacing3=3)
            self.table_width = table_width
        key = tuple(w.cget(name) for name in ('font', 'bg', 'fg'))
        if self.style_key == key:
            return
        self.style_key = key
        font, bg, fg = key
        base = tkfont.Font(root=w, font=font).actual()
        size = base['size']
        variations = {'label': {'weight': 'bold'}, 'bold': {'weight': 'bold'}, 'italic': {'slant': 'italic'},
                      'strike': {'overstrike': True}, 'heading': {'weight': 'bold', 'size': size + (2 if size > 0 else -2)},
                      'code': {'family': 'Consolas'}, 'codeblock': {'family': 'Consolas'}, 'code_cjk': {}}
        for name, changes in variations.items():
            spec = {**base, **changes}
            if name not in self.fonts:
                self.fonts[name] = tkfont.Font(root=w, **spec)
            else:
                self.fonts[name].configure(**spec)
            w.tag_configure(name, font=self.fonts[name])
        w.tag_configure('welcome', foreground=rgb_mix(fg, bg, .26), lmargin1=8, lmargin2=8, spacing1=6)
        w.tag_configure('you_title', justify='right', rmargin=8, spacing1=10, spacing3=4,
                        foreground=rgb_mix(fg, BLUE, .52), font=self.fonts['label'])
        w.tag_configure('you', lmargin1=48, lmargin2=48, rmargin=8, spacing1=3, spacing2=2, spacing3=6,
                        background=rgb_mix(bg, BLUE, .12))
        w.tag_configure('ai_title', lmargin1=7, spacing1=11, spacing3=5, foreground=rgb_mix(fg, GOLD, .54),
                        font=self.fonts['label'])
        w.tag_configure('ai', lmargin1=8, lmargin2=8, rmargin=12, spacing2=3, spacing3=4)
        w.tag_configure('lookup', foreground=rgb_mix(fg, bg, .34), spacing3=6)
        w.tag_configure('heading', spacing1=5, spacing3=5)
        w.tag_configure('quote', foreground=rgb_mix(fg, bg, .28), lmargin1=23, lmargin2=23)
        w.tag_configure('link', foreground=rgb_mix(fg, BLUE, .52))
        w.tag_configure('code', background=rgb_mix(bg, fg, .09))
        w.tag_configure('codeblock', background=rgb_mix(bg, fg, .06), lmargin1=20, lmargin2=20, spacing2=2, spacing3=3)
        w.tag_configure('separator', foreground=rgb_mix(fg, bg, .45))

    def reset(self, welcome=''):
        w = self.widget
        w.configure(state='normal')
        w.delete('1.0', 'end')
        w.mark_unset(*self.marks)
        self.marks.clear()
        if welcome:
            w.insert('end', welcome, 'welcome')
        w.configure(state='disabled')
        self.empty = True

    def user(self, question):
        w = self.widget
        w.configure(state='normal')
        if self.empty:
            w.delete('1.0', 'end')
            self.empty = False
        self.sequence += 1
        mark = f'user{self.sequence}'
        self.marks.append(mark)
        w.mark_set(mark, 'end-1c')
        w.mark_gravity(mark, tk.LEFT)
        w.insert('end', tr('你') + '\n', 'you_title')
        w.insert('end', question + '\n', 'you')
        w.configure(state='disabled')
        w.see('end')

    def reply(self, message, lookup, keep):
        w = self.widget
        w.configure(state='normal')
        reply_start = w.index('end-1c')
        start = self.marks[-1]
        chars, lines = w.count(start, reply_start, 'chars', 'lines')
        if chars > 420 or lines > 6:
            start = reply_start
        w.insert('end', tr('AI 助手') + '\n', 'ai_title')
        if lookup:
            w.insert('end', lookup + '\n', ('ai', 'lookup'))
        try:
            for value, style in markdown_runs(message):
                w.insert('end', value, ('ai', *style))
        except ImportError:
            w.insert('end', message, 'ai')
        w.insert('end', '\n')
        if len(self.marks) > keep:
            old = self.marks.pop(0)
            w.delete(old, self.marks[0])
            w.mark_unset(old)
        w.configure(state='disabled')
        w.yview(start)

    def cancel(self, welcome):
        if len(self.marks) <= 1:
            self.reset(welcome)
            return
        w = self.widget
        w.configure(state='normal')
        mark = self.marks.pop()
        w.delete(mark, 'end')
        w.mark_unset(mark)
        w.configure(state='disabled')
        w.see('end')


class ReplyWait:
    def __init__(self, parent):
        bg = parent.cget('bg')
        self.frame = tk.Frame(parent, bg=bg)
        self.canvas = tk.Canvas(self.frame, width=35, height=16, bg=bg, highlightthickness=0, takefocus=False)
        self.canvas.pack(side='left', padx=(5, 4))
        self.dots = [self.canvas.create_oval(i, 5, i + 6, 11, fill=MUTED, outline='') for i in (3, 14, 25)]
        text(self.frame, 'AI 正在回复', fg=MUTED, size=12).pack(side='left')
        self.motion = assets(parent)[1]
        self.active, self.job, self.step = False, None, 0
        self.frame.bind('<Map>', self.resume)
        self.frame.bind('<Unmap>', self.pause)
        self.frame.bind('<Destroy>', self.pause)
        self.frame.winfo_toplevel().bind('<FocusIn>', self.resume, add='+')

    def show(self):
        self.active = True
        self.frame.pack(fill='x', pady=(4, 0))
        self.resume()

    def hide(self):
        self.active = False
        self.pause()
        self.frame.pack_forget()

    def resume(self, _event=None):
        if self.active and self.job is None and self.frame.winfo_viewable():
            self.job = self.frame.after(115, self.tick)

    def pause(self, _event=None):
        if self.job is not None:
            self.frame.after_cancel(self.job)
            self.job = None

    def tick(self):
        self.job = None
        if not self.active or not self.frame.winfo_viewable():
            return
        running = self.motion.allowed
        shades = (1., .55, .24)
        for index, item in enumerate(self.dots):
            self.canvas.itemconfigure(item, fill=rgb_mix(MUTED, BLUE, shades[(index - self.step) % 3]) if running else MUTED)
        if running:
            self.step = (self.step + 1) % 3
            self.resume()
