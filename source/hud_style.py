"""R78 fixed-card proportions with a cached display scale."""
import ctypes
import os
import time

REFERENCE_DPI=144


def card_scale(width,height,dpi=REFERENCE_DPI):
    return min(4.,max(1.,dpi/REFERENCE_DPI,width/2560,height/1440))


def prepare_card_style(canvas,width,height):
    canvas._hud_style_reference_height=height
    now=time.monotonic();geometry=(width,height)
    if now>=getattr(canvas,'_hud_dpi_due',0) or geometry!=getattr(canvas,'_hud_dpi_geometry',None):
        dpi=REFERENCE_DPI
        if os.name=='nt':
            try:
                from ctypes import wintypes as W
                function=ctypes.windll.user32.GetDpiForWindow
                function.argtypes=[W.HWND];function.restype=W.UINT
                value=function(canvas.winfo_id())
                if 72<=value<=768:dpi=value
            except (AttributeError,OSError):pass
        canvas._hud_style_dpi=dpi;canvas._hud_dpi_due=now+5.;canvas._hud_dpi_geometry=geometry
    layout=getattr(canvas,'_hud_layout',None)
    if layout is not None:layout.dpi=canvas._hud_style_dpi


def legacy_card_font(family,points,*style):
    return (family,-max(12,points*2),*style)
