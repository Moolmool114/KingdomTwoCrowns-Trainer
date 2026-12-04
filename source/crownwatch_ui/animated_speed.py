"""Reuse the original speed scale and keep the moving thumb separate from its ticks."""
from .detail_widgets import corners, ease_in_out
from speed_controls import SPEED_POINTS, SpeedSlider


class AnimatedSpeed(SpeedSlider):

    def __init__(self,parent,variable,command,accent,motion):
        self.motion = motion
        self.visual = None
        self.art_width = 0
        super().__init__(parent,variable,command,accent)

    def draw(self):
        self._draw_pending = None
        width = max(320,self.winfo_width())
        if self.art_width!=width:
            self.art_width = width
            self.delete('all')
            self.create_polygon(corners(30,39,width-30,49,3),fill='#10162a',outline='#27304a')
            self.gauge = self.create_rectangle(30,41,30,47,fill=self.accent,outline='')
            for index,speed in enumerate(SPEED_POINTS):
                x = 30+(width-60)*index/(len(SPEED_POINTS)-1)
                self.create_line(x,54,x,59,fill='#93a0bb')
                self.create_text(x,69,text=f'{speed:g}×',fill='#93a0bb',font=('Consolas',-12))
            self.thumb = self.create_oval(0,0,0,0,fill='#e8ebf3',outline=self.accent,width=2)
            self.notch = self.create_line(0,0,0,0,fill='#0b0f19',width=2)
            self.readout = self.create_polygon(0,0,1,1,1,0,fill='#10162a',outline=self.accent)
            self.number = self.create_text(0,0,text='',fill=self.accent,font=('Consolas',-16,'bold'))
        fraction = self.visual
        value = float(self.variable.get())
        self.paint_thumb(self.fraction(value) if fraction is None else fraction,
                         value if fraction is None else self.value_at(fraction))

    def paint_thumb(self,fraction,value):
        if not self.art_width:
            return
        width = self.art_width
        x = 30+(width-60)*fraction
        bubble = max(37,min(width-37,x))
        self.coords(self.gauge,30,41,x,47)
        self.coords(self.thumb,x-10,34,x+10,54)
        self.coords(self.notch,x,38,x,50)
        self.coords(self.readout,*corners(round(bubble)-30,5,round(bubble)+30,27,3))
        self.coords(self.number,bubble,16)
        self.itemconfigure(self.number,text=f'{value:.1f}×')

    def preset(self,value):
        start = self.visual if self.visual is not None else self.fraction(self.variable.get())
        SpeedSlider.select(self,value,immediate=True)
        self.animate_value(start,self.variable.get())

    def invoke_preset(self,value,setter):
        start = self.visual if self.visual is not None else self.fraction(self.variable.get())
        setter(value)
        self.animate_value(start,self.variable.get())

    def animate_value(self,start,value):
        target = self.fraction(value)

        def paint(progress):
            if self.winfo_exists():
                self.visual = start+(target-start)*progress
                self.paint_thumb(self.visual,self.value_at(self.visual))
        def finish():
            self.visual = None
            if self.winfo_exists():
                self.queue_draw()
        self.motion.animate(('slider',self),228,paint,finish,curve=ease_in_out)

    def select(self,value,immediate=False):
        self.motion.cancel(('slider',self))
        self.visual = None
        super().select(value,immediate)

    def cleanup(self,event):
        if event.widget==self:
            self.motion.cancel(('slider',self))
        super().cleanup(event)
