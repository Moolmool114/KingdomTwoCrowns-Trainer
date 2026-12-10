"""Bounded, event-driven dialog layout with reachable actions at any UI scale."""
import tkinter as tk
from tkinter import ttk

BG='#181A26';FG='#E2E8F0';GOLD='#F5C86A'
GUIDE_REVISION=3001


def guide_required(prefs):
    return prefs.get('release_guide_revision')!=GUIDE_REVISION or not prefs.get('no_remind',False)


class ScrollDialog:
    def __init__(self, owner, title, bg=BG, *, compact=False):
        from crownwatch_ui.reading_pages import scroll_dialog
        scroll_dialog(self, owner, title, bg, compact=compact)

    def _units(self,units):
        if self.body.winfo_reqheight()>self.canvas.winfo_height():self.canvas.yview_scroll(units,'units')
        return 'break'

    def _wheel(self, event):
        self.area.wheel(event)
        return 'break'

    def _resize(self,event):
        width=max(1,event.width)
        if width==self.width:return
        self.width=width;self.canvas.itemconfigure(self.item,width=width)
        for label,padding in self.wraps:label.configure(wraplength=max(80,width-padding))

    def label(self, text, color=FG, size=10, bold=False, pady=(0,10), bullet=False):
        from crownwatch_ui.reading_pages import paragraph
        return paragraph(self, text, color, size, bold, pady, bullet)

    def section(self, title, color=GOLD, symbol='book'):
        from crownwatch_ui.reading_pages import section
        return section(self, title, color, symbol)

    def end_section(self):
        self._section_body = None

    def show(self,width=650,height=600,screen=None,modal=False,*,fit_content=True,visible=True):
        top=self.top;sw,sh=screen or (top.winfo_screenwidth(),top.winfo_screenheight())
        top.update_idletasks()
        available_w=max(240,sw-40);available_h=max(180,sh-80)
        width=min(available_w,max(width,self.footer.winfo_reqwidth()+40))
        top.geometry(f'{width}x{min(height,available_h)}')
        top.update_idletasks()
        # The footer has its measured font/DPI size; only the body may scroll.
        min_h=min(available_h,self.footer.winfo_reqheight()+self.shell.mast.winfo_reqheight()+140)
        needed=self.body.winfo_reqheight()+self.footer.winfo_reqheight()+self.shell.mast.winfo_reqheight()+80
        final_h=min(available_h,max(height,needed if fit_content else min_h))
        top.minsize(min(width,available_w),min_h)
        x=max(8,min(sw-width-8,self.owner.winfo_rootx()+(self.owner.winfo_width()-width)//2))
        y=max(8,min(sh-final_h-40,self.owner.winfo_rooty()+(self.owner.winfo_height()-final_h)//2))
        top.geometry(f'{width}x{final_h}+{x}+{y}')
        if visible:
            top.deiconify();top.update_idletasks()
            if modal:top.grab_set()
        return top
