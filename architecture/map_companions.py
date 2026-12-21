"""Lay out living hermits in the minimap's existing companion band."""
from map_interaction import GroupLabel
from ui_language import tr

PURPLE='#D8A8EF'
INK='#241D33'


def nearest_slot(px,width,left,right,blocked):
    """Find the closest centered label box in the space between existing labels."""
    best=None
    start=left
    for a,b in (*sorted(blocked),(right,right)):
        end=min(right,a)
        if end-start>=width:
            x=max(start,min(px-width/2,end-width))
            distance=abs(x+width/2-px)
            if best is None or distance<best[0]:
                best=distance,x
        start=max(start,b)
    return None if best is None else best[1]


def hermit_labels(targets,screen,left,right,measure,blocked=()):
    occupied=list(blocked)
    drawn=[]
    remaining=[]
    ordered=sorted(targets,key=lambda row:(screen(row[2]),row[1],row[0]))
    for target in ordered:
        x=screen(target[2])
        label=tr(target[1])
        width=measure(label)+10
        a=nearest_slot(x,width,left,right,occupied)
        if a is None:
            remaining.append(target)
            continue
        occupied.append((a,a+width))
        drawn.append((x,a,a+width,label,(target,)))
    if remaining:
        # A narrow band can show a group without dropping its members from interaction.
        while True:
            label=tr('隐士')+f' ×{len(remaining)}'
            x=screen(remaining[0][2])
            width=measure(label)+10
            a=nearest_slot(x,width,left,right,occupied)
            if a is not None:
                drawn.append((x,a,a+width,label,tuple(remaining)))
                break
            if not drawn:
                break
            _,a,b,_,members=drawn.pop()
            occupied.remove((a,b))
            remaining[:0]=members
    return drawn


def draw_hermits(canvas,targets,screen,left,right,y,font,measure,scope,blocked=()):
    if not targets or right-left<64:
        return
    tag='map_live_hermit'
    rows=hermit_labels(targets,screen,left,right,measure,blocked)
    anchor_y=y+15
    for x,a,b,label,members in rows:
        center=round((a+b)/2)
        canvas.create_line(center,y+7,center,anchor_y,x,anchor_y,fill='#A986B9',tags=tag)
        canvas.create_text(center,y,text=label,font=(font,-13),fill=PURPLE,tags=tag)
        region=(a+2,y-7,b-2,y+7)
        if len(members)==1:
            canvas._map_hitboxes.insert(0,(*region,members[0],scope))
        else:
            detail=GroupLabel(label,members,(center,y-7))
            canvas._map_details.insert(0,(*region,detail,scope))
    # Draw each true coordinate once, even if several labels share it.
    for x in sorted({screen(t[2]) for _,_,_,_,members in rows for t in members}):
        canvas.create_polygon(x-5,anchor_y,x,anchor_y-5,x+5,anchor_y,x,anchor_y+5,
                              fill=PURPLE,outline=INK,width=1,tags=tag)
        canvas.create_rectangle(x-1,anchor_y-2,x+1,anchor_y,fill='#F2D7FB',outline='',tags=tag)
