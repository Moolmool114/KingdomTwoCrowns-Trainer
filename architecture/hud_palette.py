"""Shared profession palette for health labels and kingdom counters."""
from math import ceil

ROLE_CONFIG = {
    'ninja': ('忍者','#9575CD','#D1C4E9'),
    'merchant': ('商人','#FFCA28','#FFF59D'),
    'greed_archer': ('贪婪弓手','#EF5350','#FFCDD2'),
    'greed_knight': ('变异骑士','#EF5350','#FFCDD2'),
    'warrior_ghost': ('幽灵战士','#80CBC4','#B2DFDB'),
    'warrior_ghost_leader': ('幽灵战士首领','#4DB6AC','#B2DFDB'),
    'anubis_warrior_ally': ('阿努比斯援军','#8DB8AD','#D4E8C0'),
    'shield_user': ('持盾子民','#90CAF9','#BBDEFB'),
    'archer': ('弓箭手','#4DD0E1','#80DEEA'),
    'worker': ('工匠','#FFB74D','#FFE082'),
    'farmer': ('农夫','#81C784','#C8E6C9'),
    'knight': ('骑士','#BA68C8','#F3E5F5'),
    'pikeman': ('长矛兵','#4FC3F7','#B3E5FC'),
    'javelin_thrower': ('投矛手','#DBAA58','#F6D690'),
    'berserker': ('狂战士','#E57373','#FFCDD2'),
    'stableKeeper': ('马夫','#FFD54F','#FFF9C4'),
    'banker': ('财务官','#F5B800','#FFF59D'),
    'hermit': ('隐士','#26A69A','#B2DFDB'),
    'beggar': ('难民','#A1887F','#D7CCC8'),
    'citizen': ('平民','#66BB6A','#C8E6C9'),
}


def stat_items(stats):
    rows=[('archer','archers'),('worker','workers'),('farmer','farmers'),('citizen','citizens'),('beggar','beggars')]
    rows += [(role,key) for role,key in (('ninja','ninjas'),('knight','knights'),
                                       ('pikeman','pikemen'),('javelin_thrower','javelin_throwers'),
                                       ('berserker','berserkers')) if stats.get(key,0)>0]
    items=[]
    for role,key in rows:
        value=stats.get(key)
        items.append((f'[{ROLE_CONFIG[role][0]}] {value if value is not None else "—"}',ROLE_CONFIG[role][2]))
    for key,label in (('banker_held','税官手上'),('bank_gold','国库金币')):
        count=stats.get(key)
        items.append((f'[{label}] {count if count is not None else "—"}',ROLE_CONFIG['banker'][2]))
    if stats.get('banker_present') is False:
        items.append(('[税官未生成]',ROLE_CONFIG['banker'][2]))
    return items


def draw_stats(canvas,stats,width,font):
    if not stats: return
    from cwmodel import Font
    if getattr(canvas,'_stats_font_name',None)!=font:
        canvas._stats_metrics=Font(root=canvas,font=(font,-18));canvas._stats_font_name=font
    metrics=canvas._stats_metrics
    from hud_layout import card, actual_box, pixel_font
    height=getattr(canvas,'_hud_view_height',1080)
    layout=getattr(canvas,'_hud_layout',None)
    scale=layout.auto_scale(width,height) if layout else 1.
    if layout:scale*=layout.profile['size']*layout.profile['cards'].get('stats',{}).get('size',1.)
    scale=max(1.,scale)
    available=max(100,(width-62)/scale)
    from ui_language import current_language, tr
    key=(str(metrics),font,-18,current_language(),scale,available)
    if getattr(canvas,'_stats_measure_key',None)!=key:
        canvas._stats_measure_key=key;canvas._stats_measure_widths={}
    widths=canvas._stats_measure_widths
    measure_canvas=getattr(canvas,'text_width',None)
    painted_font=pixel_font((font,-18),scale)
    lines=[[]];used=0
    for text,color in stat_items(stats):
        text=tr(text)
        if text not in widths:
            if len(widths)>=128:widths.pop(next(iter(widths)))
            advance=metrics.measure(text)+18
            # Tk can draw a fallback glyph wider than the font's measured advance.
            actual=ceil((measure_canvas(text,painted_font)+4)/scale) if measure_canvas else 0
            widths[text]=max(advance,actual)
        item_width=widths[text]
        if used and used+item_width+24>available:
            lines.append([]);used=0
        lines[-1].append((text,color,item_width));used+=item_width
    panel_width=min(available,max(sum(item[2] for item in line) for line in lines))+24
    panel_height=28*len(lines)
    with card(canvas,'stats',(15,11,17+panel_width,13+panel_height),width,height,getattr(canvas,'_hud_map_height',0)):
        bounds=actual_box(canvas,(15,11,17+panel_width,13+panel_height))
        canvas._stats_panel_bounds=bounds
        canvas._stats_panel_bottom=bounds[3]
        canvas.create_rectangle(15,11,17+panel_width,13+panel_height,fill='#1E1612',outline='#2D201A')
        canvas.create_rectangle(16,12,16+panel_width,12+panel_height,fill='#342824',outline='#9D6541')
        for row,line in enumerate(lines):
            x=30
            for text,color,item_width in line:
                canvas.create_text(x,26+row*28,text=text,fill=color,anchor='w',font=(font,-18));x+=item_width
