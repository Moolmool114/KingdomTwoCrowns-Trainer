"""Readable speed controls with extra room for precise low-speed adjustment."""
import tkinter as tk

SPEED_PRESETS = (1.0, 1.5, 2.0, 3.0, 5.0, 8.0, 10.0, 15.0, 20.0)
SPEED_POINTS = (.5,) + SPEED_PRESETS


class SpeedSlider(tk.Canvas):
    def __init__(self, parent, variable, command, accent, **kwargs):
        super().__init__(parent, height=82, width=640, bg='#1A1C29',
                         highlightthickness=1, highlightbackground='#374151',
                         highlightcolor=accent, takefocus=True, cursor='hand2', **kwargs)
        self.variable, self.command, self.accent = variable, command, accent
        self._pending = self._draw_pending = None
        self._trace = variable.trace_add('write', lambda *_: self.queue_draw())
        self.bind('<Configure>', lambda _: self.queue_draw())
        self.bind('<Button-1>', self.press)
        self.bind('<B1-Motion>', self.drag)
        self.bind('<ButtonRelease-1>', self.release)
        self.bind('<Left>', lambda _: self.step(-.1))
        self.bind('<Right>', lambda _: self.step(.1))
        self.bind('<Home>', lambda _: self.select(.5, immediate=True))
        self.bind('<End>', lambda _: self.select(20, immediate=True))
        self.bind('<Destroy>', self.cleanup)
        self.queue_draw()

    @staticmethod
    def fraction(value):
        value = max(.5, min(20.0, float(value)))
        for index, (left, right) in enumerate(zip(SPEED_POINTS, SPEED_POINTS[1:])):
            if value <= right:
                return (index+(value-left)/(right-left))/(len(SPEED_POINTS)-1)
        return 1.0

    @staticmethod
    def value_at(fraction):
        position = max(0.0, min(1.0, fraction))*(len(SPEED_POINTS)-1)
        index = min(int(position), len(SPEED_POINTS)-2)
        return round(SPEED_POINTS[index]+(position-index)*(SPEED_POINTS[index+1]-SPEED_POINTS[index]), 1)

    def queue_draw(self):
        if self._draw_pending is None:
            self._draw_pending = self.after_idle(self.draw)

    def draw(self):
        self._draw_pending = None
        width = max(320, self.winfo_width())
        left, right, y = 30, width-30, 44
        value = float(self.variable.get())
        x = left+(right-left)*self.fraction(value)
        self.delete('all')
        self.create_rectangle(left, y-5, right, y+5, fill='#0F172A', outline='#64748B')
        self.create_rectangle(left, y-4, x, y+4, fill=self.accent, outline='')
        for index, point in enumerate(SPEED_POINTS):
            tick_x = left+(right-left)*index/(len(SPEED_POINTS)-1)
            self.create_line(tick_x, y+9, tick_x, y+14, fill='#94A3B8')
            self.create_text(tick_x, y+25, text=f'{point:g}×', fill='#CBD5E1', font=('Consolas', 9))
        self.create_oval(x-11, y-11, x+11, y+11, fill='#F8FAFC', outline=self.accent, width=3)
        self.create_line(x, y-6, x, y+6, fill='#0F172A', width=2)
        bubble_x = max(39, min(width-39, x))
        self.create_rectangle(bubble_x-33, 2, bubble_x+33, 25, fill='#0F172A', outline=self.accent, width=2)
        self.create_text(bubble_x, 14, text=f'{value:.1f}×', fill=self.accent, font=('Consolas', 12, 'bold'))

    def select(self, value, immediate=False):
        self.variable.set(round(max(.5, min(20.0, value)), 1))
        if immediate:
            self.flush()
        elif self._pending is None:
            self._pending = self.after(60, self.flush)

    def flush(self):
        if self._pending is not None:
            self.after_cancel(self._pending)
            self._pending = None
        self.command(str(self.variable.get()))

    def press(self, event):
        self.focus_set()
        self.grab_set()
        self.drag(event)

    def drag(self, event):
        width = max(320, self.winfo_width())
        self.select(self.value_at((event.x-30)/(width-60)))

    def release(self, event):
        self.drag(event)
        self.grab_release()
        self.flush()

    def step(self, amount):
        self.select(float(self.variable.get())+amount, immediate=True)
        return 'break'

    def cleanup(self, event):
        if event.widget != self:
            return
        self.variable.trace_remove('write', self._trace)
        for job in (self._pending, self._draw_pending):
            if job is not None:
                self.after_cancel(job)
