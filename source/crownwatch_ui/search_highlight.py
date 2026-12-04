"""Mark the matching glyphs in the original control without changing its layout."""
import re
import tkinter as tk
from tkinter import font as tkfont


def matching_pattern(query):
    terms = sorted(set(query.split()), key=len, reverse=True)
    return re.compile('|'.join(map(re.escape, terms)), re.IGNORECASE) if terms else None


def visible_caption(widget):
    keys = widget.keys()
    if 'text' not in keys:
        return ''
    if 'textvariable' in keys:
        name = widget.cget('textvariable')
        if name:
            return str(widget.getvar(name))
    return str(widget.cget('text'))


def caption_lines(value, font, wrap):
    """Wrap a caption at word boundaries where possible."""
    result = []
    for paragraph in value.split('\n'):
        start = 0
        while wrap and font.measure(paragraph[start:]) > wrap:
            end = start+1
            while end < len(paragraph) and font.measure(paragraph[start:end+1]) <= wrap:
                end += 1
            gap = paragraph.rfind(' ', start, end+1)
            if gap > start:
                end = gap
            result.append(paragraph[start:end])
            start = end
            while start < len(paragraph) and paragraph[start] == ' ':
                start += 1
        result.append(paragraph[start:])
    return result


class SearchHighlight:
    def __init__(self, widget, pattern, animate):
        self.widget, self.pattern = widget, pattern
        self.labels = []
        self.job = self.layout_job = None
        self.shown, self.blinks = True, 0
        self.binding = widget.bind('<Configure>', self.relayout, add='+')
        self.draw()
        if self.labels and animate:
            self.job = widget.after(200, self.blink)

    def relayout(self, _event):
        if self.layout_job is None:
            self.layout_job = self.widget.after_idle(self.draw)

    def draw(self):
        self.layout_job = None
        for label, _, _ in self.labels:
            label.destroy()
        self.labels.clear()
        w = self.widget
        value = visible_caption(w)
        if not value or not self.pattern or not self.pattern.search(value):
            return
        keys = w.keys()
        def pixels(key):
            return w.winfo_pixels(w.cget(key)) if key in keys else 0
        font = tkfont.Font(root=w, font=w.cget('font'))
        lines = caption_lines(value, font, pixels('wraplength'))
        line_height = font.metrics('linespace')
        width, height = max(font.measure(line) for line in lines), line_height*len(lines)
        dx = dy = 0
        block_width, block_height = width, height
        padx, pady = pixels('padx'), pixels('pady')
        anchor = str(w.cget('anchor')) if 'anchor' in keys else 'center'
        justify = str(w.cget('justify')) if 'justify' in keys else 'center'
        image = w.cget('image') if 'image' in keys else ''
        compound = str(w.cget('compound')) if image else ''
        if image:
            iw = int(w.tk.call('image','width',image))
            ih = int(w.tk.call('image','height',image))
            if compound in ('left', 'right'):
                block_width, block_height = width+iw+padx, max(height, ih)
                dx = iw+padx if compound=='left' else 0
                dy = (block_height-height)//2
            elif compound in ('top', 'bottom'):
                block_width, block_height = max(width, iw), height+ih+pady
                dx, dy = (block_width-width)//2, ih+pady if compound=='top' else 0
            elif compound == 'center':
                block_width, block_height = max(width, iw), max(height, ih)
                dx, dy = (block_width-width)//2, (block_height-height)//2
            else:
                return
        rim = pixels('borderwidth')+pixels('highlightthickness')
        left = rim+padx if 'w' in anchor else (w.winfo_width()-rim-padx-block_width
                   if 'e' in anchor and anchor!='center' else (w.winfo_width()-block_width)//2)
        top = rim+pady if 'n' in anchor and anchor!='center' else (w.winfo_height()-rim-pady-block_height
                   if 's' in anchor else (w.winfo_height()-block_height)//2)
        # Parent-relative overlays leave the original control and its label intact.
        for row, line in enumerate(lines):
            gap = width-font.measure(line)
            x = left+dx+({'left':0,'right':gap}.get(justify,gap//2))
            y = top+dy+row*line_height
            for match in self.pattern.finditer(line):
                begin = x+font.measure(line[:match.start()])
                label = tk.Label(w, text=match.group(), font=w.cget('font'), padx=1, pady=0,
                    borderwidth=0, highlightthickness=0, fg='#251907', bg='#eac371', cursor=w.cget('cursor'))
                label._feature_search_exclude = True
                for sequence in ('<ButtonPress-1>', '<ButtonRelease-1>'):
                    def pass_click(event, name=sequence, lx=begin-1, ly=y):
                        w.event_generate(name,x=lx+event.x,y=ly+event.y)
                        return 'break'
                    label.bind(sequence,pass_click)
                self.labels.append((label, begin-1, y))
        self.paint()

    def paint(self):
        for label, x, y in self.labels:
            if self.shown:
                label.place(x=x, y=y, bordermode='ignore')
                label.lift()
            else:
                label.place_forget()

    def blink(self):
        self.job = None
        self.blinks += 1
        self.shown = not self.shown
        self.paint()
        if self.blinks < 4:
            self.job = self.widget.after(120 if not self.shown else 155, self.blink)

    def close(self):
        if self.widget.winfo_exists():
            for job in (self.job, self.layout_job):
                if job is not None:
                    self.widget.after_cancel(job)
            self.widget.unbind('<Configure>', self.binding)
            for label, _, _ in self.labels:
                label.destroy()
        self.labels.clear()
