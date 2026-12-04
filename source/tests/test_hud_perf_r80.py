"""Same HUD output with bounded repeated text measurement."""
from pathlib import Path
import copy,importlib.machinery
from unittest.mock import patch
import tkinter as tk
import pytest
import hud_layout
import hud_support
from hud_support import RetainedHUDCanvas
from hud_palette import draw_stats,stat_items

ROOT=Path(__file__).resolve().parents[1]
OLD=ROOT.parents[1]/'scratch/session_r80/before'


def record(canvas):
    result=[]
    for node in canvas.find_all():
        if canvas.itemcget(node,'state')=='hidden':continue
        kind=canvas.type(node)
        keys=('text','fill','font','anchor','width') if kind=='text' else ('fill','outline','width')
        result.append((kind,canvas.coords(node),tuple(canvas.itemcget(node,k) for k in keys)))
    return result


def test_stats_measures_unchanged_text_once_and_updates_only_changed_values(ui_root):
    c=RetainedHUDCanvas(ui_root);c._hud_layout=hud_layout.Layout();stats=dict(archers=41,workers=6,farmers=10,citizens=3,beggars=4,bank_gold=22)
    def draw():c.begin_frame();draw_stats(c,stats,1920,'Arial');c.end_frame()
    try:
        draw();metrics=c._stats_metrics
        with patch.object(metrics,'measure',wraps=metrics.measure) as measure:
            for _ in range(30):draw()
            assert measure.call_count==0
            stats['archers']=42;draw();assert measure.call_count==1
            draw();assert measure.call_count==1
    finally:c.destroy()


def test_stats_cache_refreshes_for_language_layout_and_font(ui_root,monkeypatch):
    import ui_language
    c=RetainedHUDCanvas(ui_root);c._hud_layout=hud_layout.Layout();stats=dict(archers=41,workers=6,farmers=10,citizens=3,beggars=4)
    def draw(width=1920,font='Arial'):c.begin_frame();draw_stats(c,stats,width,font);c.end_frame()
    try:
        draw();metrics=c._stats_metrics
        with patch.object(metrics,'measure',wraps=metrics.measure) as measure:
            language=ui_language.current_language()
            monkeypatch.setattr(ui_language,'current_language',lambda:'en' if language=='zh' else 'zh')
            draw();assert measure.call_count==len(stat_items(stats))
            draw();assert measure.call_count==len(stat_items(stats))
            c._hud_layout.apply({'size':1.5});draw();assert measure.call_count==2*len(stat_items(stats))
            draw(width=1280);assert measure.call_count==3*len(stat_items(stats))
        previous=c._stats_metrics;draw(font='Courier New');assert c._stats_metrics is not previous
    finally:c.destroy()


def test_stats_cache_has_bound_and_each_canvas_owns_its_font(ui_root):
    a,b=RetainedHUDCanvas(ui_root),RetainedHUDCanvas(ui_root)
    try:
        for c in (a,b):c.begin_frame();draw_stats(c,{'archers':0},1280,'Arial');c.end_frame()
        assert a._stats_metrics is not b._stats_metrics
        assert a._stats_measure_widths is not b._stats_measure_widths
        for i in range(160):
            a.begin_frame();draw_stats(a,{'archers':i},1280,'Arial');a.end_frame()
        assert len(a._stats_measure_widths)<=128
    finally:a.destroy();b.destroy()


@pytest.mark.parametrize('size',(-12,-14,-16,8,9,10,12.5))
@pytest.mark.parametrize('scale',(1.,1.25,4/3,2.))
def test_font_fast_path_keeps_pixels_and_restores_r78_point_size(size,scale):
    before=importlib.machinery.SourceFileLoader('r79_layout_oracle',str(OLD/'hud_layout.py')).load_module()
    for face in (('Arial',size),('Zpix',size,'bold'),['Arial',size,'normal']):
        expected=before.pixel_font(face,scale) if size<0 else (face[0],-max(1,round(max(12,round(size*2))*scale)),*face[2:])
        assert hud_layout.pixel_font(face,scale)==expected


def test_negative_pixel_fonts_and_identity_cards_skip_conversion(ui_root):
    c=RetainedHUDCanvas(ui_root)
    try:
        with patch.object(hud_support,'pixel_font',side_effect=AssertionError('repeated pixel conversion')):
            c.begin_frame();c.create_text(20,30,text='Archer 41',font=('Arial',-12));c.end_frame()
        c._hud_card_transform=(1.,0.,0.)
        with patch.object(hud_support,'map_options',side_effect=AssertionError('identity conversion')):
            c.begin_frame();c.create_rectangle(10,20,100,40,fill='green');c.end_frame()
    finally:c.destroy()


@pytest.mark.parametrize('width,height,profile',[(1280,720,None),(2560,1440,None),(4096,2160,{'size':1.5}),
    (1920,1080,{'cards':{'stats':{'x':.2,'y':.4,'size':1.25}}})])
def test_cached_stats_equal_uncached_oracle_with_approved_r78_style(ui_root,width,height,profile):
    import types
    source=(OLD/'hud_palette.py').read_text(encoding='utf8')
    source=source.replace('(font,-12)','(font,-18)')
    source=source.replace("(min(2.,max(1.,height/1080)) if layout and layout.profile['auto'] else 1.)",'layout.auto_scale(width,height) if layout else 1.')
    source=source.replace('max(100,min(width-62,width*.62/max(1.,scale)-32))','max(100,(width-62)/max(1.,scale))')
    before=types.ModuleType('uncached_restored_stats');exec(compile(source,str(OLD/'hud_palette.py'),'exec'),before.__dict__)
    stats=dict(archers=127,workers=16,farmers=20,citizens=80,beggars=9,knights=18,banker_held=15,bank_gold=22)
    a,b=RetainedHUDCanvas(ui_root),RetainedHUDCanvas(ui_root)
    try:
        for c,draw in ((a,before.draw_stats),(b,draw_stats)):
            c._hud_layout=hud_layout.Layout(copy.deepcopy(profile));c._hud_view_height=height;c._hud_map_height=302
            c.begin_frame();draw(c,stats,width,'Arial');c.end_frame()
        assert record(a)==record(b)
        assert a._stats_panel_bottom==b._stats_panel_bottom
    finally:a.destroy();b.destroy()
