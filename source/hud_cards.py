"""Fixed HUD card drawing. Whole-token wrapping, physical-pixel fonts."""
from hud_layout import card


def draw_shortcuts(canvas,measured,width,height,map_height,font):
    layout=getattr(canvas,'_hud_layout',None)
    scale=1.
    if layout:
        scale=layout.auto_scale(width,height)*layout.profile['size']*layout.profile['cards'].get('shortcuts',{}).get('size',1.)
    available=max(180,(width-48)/max(1.,scale)-24)
    lines=[[]];used=0
    for text,color,w in measured:
        if used and used+w+10>available:lines.append([]);used=0
        lines[-1].append((text,color,w));used+=w+10
    w=max(sum(v[2]+10 for v in row)-10 for row in lines)+24
    single=len(lines)==1
    h=20 if single else 24*len(lines)
    x=(width-w)//2;y=height-(map_height+26 if map_height else 26) if single else max(8,height-map_height-h-6)
    with card(canvas,'shortcuts',(x-1,y-1,x+w+1,y+h+1),width,height,map_height):
        canvas.create_rectangle(x-1,y-1,x+w+1,y+h+1,fill='#18120E',outline='#382418',width=1)
        canvas.create_rectangle(x,y,x+w,y+h,fill='#281E18',outline='#784B2E',width=1)
        for i,row in enumerate(lines):
            xx=x+12
            for text,color,ww in row:
                canvas.create_text(xx,y+(10 if single else 12+24*i),text=text,fill=color,anchor='w',font=(font,-16));xx+=ww+10
