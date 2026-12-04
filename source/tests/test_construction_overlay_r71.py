"""Actual Tk display geometry, switch lifecycle and retained-node cost."""
import time
import tkinter as tk
from unittest.mock import patch

import pytest

import construction_overlay as overlay
import ui_language
from hud_support import RetainedHUDCanvas


@pytest.fixture
def canvas(ui_root):
    value=RetainedHUDCanvas(ui_root,width=2560,height=1351)
    yield value
    value.destroy()


def rows(count=2):
    return tuple(dict(uid=i,name=('城墙' if i%2==0 else '农庄'),x=(-1 if i%2==0 else 1)*(15+i*7),
        percent=42+i%50,assigned=(0 if i%3==0 else 2),current_workers=1,queued_workers=1) for i in range(count))


def test_original_style_progress_meter_is_eight_pixels_high(canvas):
    overlay.draw_construction(canvas,[dict(name='城墙',sx=200,percent=42)],[0],lambda _:140,'Microsoft YaHei UI')
    rects=[item for item in canvas.find_withtag('advisor_construction') if canvas.type(item)=='rectangle']
    assert len(rects)==2
    track=rects[0];x1,y1,x2,y2=canvas.coords(track)
    assert x2-x1==104 and y2-y1==8
    assert canvas.itemcget(rects[-1],'fill')=='#E1BD72'


@pytest.mark.parametrize('language',('zh','en'))
@pytest.mark.parametrize('width,height',((640,360),(1280,360),(1280,720),(1920,540),(2560,675),(2560,1351)))
def test_small_lists_have_readable_complete_names_and_two_distinct_sides(canvas,monkeypatch,language,width,height):
    monkeypatch.setattr(ui_language,'_locale',language)
    overlay.draw_construction_lists(canvas,rows(),width,height,'Microsoft YaHei UI',player_x=0,top=92)
    painter=canvas._construction_list_painter
    assert set(painter.bounds)=={'左侧','右侧'}
    assert painter.bounds['左侧'][2]<painter.bounds['右侧'][0]
    for side,bounds in painter.bounds.items():
        assert 0<=bounds[0]<bounds[2]<=width and 0<=bounds[1]<bounds[3]<=height
        for identity,item in painter.items.items():
            if identity[0]!=side or canvas.itemcget(item,'state')=='hidden':continue
            if canvas.type(item)=='text':
                assert '…' not in canvas.itemcget(item,'text')
                assert int(canvas.tk.splitlist(canvas.itemcget(item,'font'))[1])<=-12
                box=canvas.bbox(item)
                assert bounds[0]<box[0]<=box[2]<bounds[2],(language,width,identity,bounds,box)


def test_assignment_unknown_and_zero_have_different_truthful_labels(monkeypatch):
    monkeypatch.setattr(ui_language,'_locale','zh')
    assert overlay.assignment_caption({})[0]=='工匠未识别'
    assert overlay.assignment_caption(dict(assigned=0))[0]=='待分配工匠'
    assert overlay.assignment_caption(dict(assigned=3,queued_workers=1))[0]=='工匠 3 · 排定 1'


def test_no_rows_never_creates_a_painter_or_timer(canvas):
    before=tuple(canvas.tk.call('after','info'))
    overlay.draw_construction_lists(canvas,(),1280,720,'Microsoft YaHei UI')
    assert not hasattr(canvas,'_construction_list_painter')
    assert tuple(canvas.tk.call('after','info'))==before


def test_list_disabled_and_finished_work_hide_all_items(canvas):
    overlay.draw_construction_lists(canvas,rows(),1280,720,'Microsoft YaHei UI')
    overlay.draw_construction_lists(canvas,(),1280,720,'Microsoft YaHei UI')
    assert all(canvas.itemcget(item,'state')=='hidden' for item in canvas.find_withtag(overlay.ConstructionListPainter.TAG))
    assert not canvas._construction_list_hits
    overlay.draw_construction_lists(canvas,[dict(rows()[0],percent=100)],1280,720,'Microsoft YaHei UI')
    assert not canvas._construction_list_painter.bounds


def test_unchanged_lists_make_zero_canvas_mutations_and_no_timer(canvas,monkeypatch):
    data=rows(8);overlay.draw_construction_lists(canvas,data,1280,720,'Microsoft YaHei UI')
    timers=tuple(canvas.tk.call('after','info'))
    changes=[]
    for name in ('coords','itemconfigure','tag_raise','_create'):
        old=getattr(tk.Canvas,name)
        def recorded(self,*args,_old=old,_name=name,**kwargs):
            if self is canvas:changes.append(_name)
            return _old(self,*args,**kwargs)
        monkeypatch.setattr(tk.Canvas,name,recorded)
    for _ in range(40):overlay.draw_construction_lists(canvas,data,1280,720,'Microsoft YaHei UI')
    assert changes==[] and tuple(canvas.tk.call('after','info'))==timers


def test_pages_reach_all_works_without_unreadable_text_or_unbounded_nodes(canvas):
    data=rows(40);overlay.draw_construction_lists(canvas,data,1280,400,'Microsoft YaHei UI',top=100)
    painter=canvas._construction_list_painter
    before=len(canvas.find_all());names_seen=[]
    for _ in range(30):
        for identity,item in painter.items.items():
            if isinstance(identity[1],tuple) and identity[1][1]=='percent' and canvas.itemcget(item,'state')!='hidden':
                names_seen.append(canvas.itemcget(item,'text'))
        hits=[h for h in painter.hits if h[-1]==1]
        if not hits:break
        for hit in hits:assert overlay.construction_list_click(canvas,(hit[0]+hit[2])/2,(hit[1]+hit[3])/2)
    assert len(set(names_seen))==40
    assert len(canvas.find_all())==before
    assert not overlay.construction_list_click(canvas,640,380)


def test_same_side_warning_is_not_covered_by_construction_list(canvas):
    blocked=((16,112,288,196),(976,112,1264,196))
    overlay.draw_construction_lists(canvas,rows(8),1280,540,'Microsoft YaHei UI',top=100,blocked=blocked)
    for side,bounds in canvas._construction_list_painter.bounds.items():
        for rect in blocked:
            assert bounds[2]<=rect[0] or bounds[0]>=rect[2] or bounds[3]<=rect[1] or bounds[1]>=rect[3]


def test_canvas_clear_and_reopen_recreates_retained_panel_correctly(canvas):
    data=rows();overlay.draw_construction_lists(canvas,data,1280,720,'Microsoft YaHei UI')
    canvas.delete('all')
    overlay.draw_construction_lists(canvas,data,1280,720,'Microsoft YaHei UI')
    assert len(canvas.find_withtag(overlay.ConstructionListPainter.TAG))==18


def test_full_height_edge_warnings_move_lists_inward_within_their_own_half(canvas):
    blocked=((0,100,300,720),(980,100,1280,720))
    overlay.draw_construction_lists(canvas,rows(),1280,720,'Microsoft YaHei UI',top=100,blocked=blocked)
    bounds=canvas._construction_list_painter.bounds
    assert bounds['左侧'][0]>300 and bounds['左侧'][2]<640
    assert bounds['右侧'][0]>640 and bounds['右侧'][2]<980
    assert not canvas._construction_list_unplaced


def test_totally_occupied_viewport_does_not_overwrite_existing_ui(canvas):
    overlay.draw_construction_lists(canvas,rows(),1280,720,'Microsoft YaHei UI',top=100,
        blocked=((0,0,1280,720),))
    painter=canvas._construction_list_painter
    assert not painter.bounds and not painter.hits and not canvas.find_withtag(painter.TAG)
    assert canvas._construction_list_unplaced==('左侧','右侧')


def test_long_name_pages_preserve_every_row_and_stay_inside_free_region(canvas):
    data=[dict(uid=i,name=('火焰弩炮防线与工匠驻守建筑' if i%3==1 else '城墙')+str(i),x=-i-1,
        percent=i+1,assigned=1,queued_workers=0) for i in range(15)]
    blocked=((0,0,1280,180),)
    overlay.draw_construction_lists(canvas,data,1280,360,'Microsoft YaHei UI',top=180,blocked=blocked)
    painter=canvas._construction_list_painter;seen=set()
    for _ in range(20):
        bounds=painter.bounds['左侧'];assert bounds[1]>=190 and bounds[3]<=348
        for identity,item in painter.items.items():
            if not isinstance(identity[1],tuple) or canvas.itemcget(item,'state')=='hidden':continue
            if identity[1][1]=='percent':seen.add(canvas.itemcget(item,'text'))
            if identity[1][1]=='name':
                box=canvas.bbox(item)
                assert bounds[0]<box[0]<=box[2]<bounds[2] and bounds[1]<box[1]<=box[3]<bounds[3]
        hit=next(h for h in painter.hits if h[-1]==1)
        overlay.construction_list_click(canvas,(hit[0]+hit[2])/2,(hit[1]+hit[3])/2)
    assert len(seen)==15


def test_nonvisual_reader_timestamp_changes_do_not_repaint_list(canvas):
    data=rows();overlay.draw_construction_lists(canvas,data,1280,720,'Microsoft YaHei UI')
    painter=canvas._construction_list_painter;paints=painter.metrics['paints']
    value=[dict(row,assignment_observed=75.,observed=90.,current_workers=3) for row in data]
    overlay.draw_construction_lists(canvas,value,1280,720,'Microsoft YaHei UI')
    assert painter.metrics['paints']==paints


def test_page_click_immediately_after_new_snapshot_does_not_use_stale_rows(canvas):
    data=rows(40);overlay.draw_construction_lists(canvas,data,1280,360,'Microsoft YaHei UI')
    painter=canvas._construction_list_painter;hit=next(h for h in painter.hits if h[-1]==1)
    assert overlay.construction_list_click(canvas,(hit[0]+hit[2])/2,(hit[1]+hit[3])/2)
    newer=[dict(row,percent=97) for row in data]
    overlay.draw_construction_lists(canvas,newer,1280,360,'Microsoft YaHei UI')
    hit=next(h for h in painter.hits if h[-1]==-1)
    assert overlay.construction_list_click(canvas,(hit[0]+hit[2])/2,(hit[1]+hit[3])/2)
    values=[canvas.itemcget(item,'text') for identity,item in painter.items.items()
        if isinstance(identity[1],tuple) and identity[1][1]=='percent' and canvas.itemcget(item,'state')!='hidden']
    assert values and set(values)=={'97%'}
