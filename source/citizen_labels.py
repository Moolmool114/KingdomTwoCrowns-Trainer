"""Colour only payable coin digits; preserve the original label and layout."""
import re
from collections import OrderedDict


def draw_citizen_label(canvas,x,y,label,color,font,tax_due):
    if tax_due:
        from ui_language import tr
        label=tr(label)
    match=re.search(r'(\((?:持币|Coins):)(\d+)(\))$',label) if tax_due else None
    if not match:return canvas.create_text(x,y,text=label,fill=color,font=font)
    # Tk text bbox uses the same font as the original line. Keep its complete
    # centred box and cover only the digits; no second copy of the full label.
    import tkinter.font as tkfont
    # RetainedHUDCanvas renders in physical pixels (R78 reference size).
    # Measuring the original positive point size produces overlapping runs.
    from hud_support import RetainedHUDCanvas
    if isinstance(canvas,RetainedHUDCanvas):
        from hud_layout import pixel_font
        font=pixel_font(font)
    transform=getattr(canvas,'_hud_card_transform',None)
    scale=transform[0] if transform else 1.
    measured_font=font
    if isinstance(canvas,RetainedHUDCanvas) and scale!=1.:
        measured_font=pixel_font(font,scale)
    cache=getattr(canvas,'_citizen_font_metrics',None)
    if cache is None:cache=canvas._citizen_font_metrics={}
    key=tuple(measured_font)
    if key not in cache:cache[key]=tkfont.Font(root=canvas,font=measured_font)
    measure=cache[key].measure
    widths=getattr(canvas,'_citizen_label_widths',None)
    if widths is None:widths=canvas._citizen_label_widths=OrderedDict()
    prefix=label[:match.start(2)];digits=match.group(2);suffix=label[match.end(2):]
    size_key=(key,label,scale)
    if size_key not in widths:
        widths[size_key]=tuple(measure(part)/scale for part in (label,prefix,digits))
        if len(widths)>512:widths.popitem(last=False)
    total,prefix_width,digit_width=widths[size_key]
    widths.move_to_end(size_key)
    left=x-total/2
    a=canvas.create_text(left,y,text=prefix,fill=color,font=font,anchor='w')
    left+=prefix_width
    canvas.create_text(left,y,text=digits,fill='#FF5252',font=font,anchor='w')
    canvas.create_text(left+digit_width,y,text=suffix,fill=color,font=font,anchor='w')
    return a
