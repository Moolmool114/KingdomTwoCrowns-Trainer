"""Preview fixes cannot change the real-scene HUD or leave stale examples."""
import copy,time
from types import SimpleNamespace as NS
from unittest.mock import patch
import pytest
from hud_support import RetainedHUDCanvas
from test_split_hud import m,tk_root,snapshot,canvas_texts

@pytest.mark.parametrize('remaining',[5.,2.])
@pytest.mark.parametrize('scale',[1.33333,2.,2.66667])
def test_each_preview_phase_keeps_every_npc_and_avoids_header_collisions(tk_root,remaining,scale):
    original=float(tk_root.tk.call('tk','scaling'))
    tk_root.tk.call('tk','scaling',scale)
    o=m.BossOverlay(tk_root,NS(h_process=0));o.integrity_ok=True
    o.canvas=RetainedHUDCanvas(tk_root)
    o.test_mode_end_time=100.+remaining
    try:
        with patch.object(m.time,'time',return_value=100.):
            o._draw_hud_frame(None,2400,1300,{},1.,1.,True)
        texts=canvas_texts(o.canvas)
        for name in ('游侠','工匠','农夫','难民','外墙','悬崖母巢'):
            assert any(name in text for text in texts)
        assert any('首领袭来' in text for text in texts)==(remaining>2.5)
        assert any('国库金币' in text for text in texts)==(remaining<=2.5)
        labels=[(o.canvas.itemcget(i,'text'),o.canvas.bbox(i)) for i in o.canvas.find_all()
                if o.canvas.type(i)=='text' and o.canvas.itemcget(i,'state')!='hidden']
        overlaps=[]
        for index,(text,a) in enumerate(labels):
            for other,b in labels[index+1:]:
                if min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1]):
                    overlaps.append((text,a,other,b))
        assert not overlaps,(overlaps,getattr(o.canvas,'_stats_measure_widths',None))
        o._draw_hud_frame(snapshot(),2400,1300,{},1.,1.,False)
        assert not any('测试' in text for text in canvas_texts(o.canvas))
        assert any('工匠' in text for text in canvas_texts(o.canvas))
    finally:
        o.canvas.destroy();o.canvas=None;o.close()
        tk_root.tk.call('tk','scaling',original)

def test_preview_uses_full_available_tk_screen_space_and_still_expires(tk_root):
    hooker=NS(h_process=0,pid=None,get_game_window_rect=lambda:(None,0,0,0,0))
    o=m.BossOverlay(tk_root,hooker);o.integrity_ok=True;o.test_mode_end_time=105.
    o.ensure_window()
    o.top.withdraw()
    # Keep the native top-level hidden; exercise the real viewport and lifetime logic.
    o.is_visible=True
    try:
        with patch.object(m.time,'time',return_value=100.), \
             patch.object(m.user32,'SetWindowPos'),patch.object(o,'apply_click_through'), \
             patch.object(tk_root,'winfo_screenwidth',return_value=3840), \
             patch.object(tk_root,'winfo_screenheight',return_value=2160):
            o.update_overlay(None,{})
        assert o.last_rect==(32,48,3776,2064)
        with patch.object(m.time,'time',return_value=106.):o.update_overlay(None,{})
        assert not o.is_visible and not o.canvas.find_all()
    finally:o.close()
