"""Native panel interaction, layout and bounded-work tests; no game attachment."""
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
import tkinter as tk

from advisor_hud import SearchResults,DetailPanel,detail_layout,detail_sections,panel_geometry,wrapped_lines
from advisor_ui import AdvisorUI

def sample(**changes):
    value=dict(name='农庄',x=-12.,price=0,currency=0,farm=dict(count=0,capacity=6,stable=False),
        construction=dict(percent=62,state='施工中',assigned=2),next='农庄 · Lv.2',
        next_purpose='供农夫耕作',upgrades=((0,'马厩'),),locked=True,lock_reason=10)
    value.update(changes);return value

def mapped(top):
    top.deiconify();top.update()


@pytest.mark.parametrize('kind',('search','details'))
@pytest.mark.parametrize('size',((640,360),(1280,720),(1920,1080),(2560,1440)))
def test_new_native_geometry_never_leaves_game_area(size,kind):
    width,height=size;rect=(20,-1920,80,width,height)
    w,h,x,y=panel_geometry(rect,560 if kind=='search' else 460,590,302,kind)
    assert rect[1]<=x<x+w<=rect[1]+width
    assert rect[2]<=y<y+h<=rect[2]+height


def test_full_names_wrap_without_dots_and_distance_keeps_own_lane(ui_root):
    top=tk.Toplevel(ui_root);top.geometry('360x250');box=SearchResults(top);box.pack(fill='both',expand=True)
    name='雅典娜的阿尔忒弥斯珀耳塞福涅试验改造农庄'
    try:
        mapped(top);box.set_rows((dict(name=name,direction='← 120 m'),))
        assert box.size()==1 and name in box.get(0)
        text=box.itemcget(box._items[0],'text');assert text.replace('\n','')==name and '…' not in text
        name_bounds=box.bbox(box._items[0]);distance=box.bbox(box._distances[0])
        assert name_bounds[2]+8<distance[0]
        assert not box.winfo_children() and len(box.find_all())<=6
    finally:top.destroy()


def test_canvas_keyboard_click_selection_and_enter_action(ui_root):
    top=tk.Toplevel(ui_root);top.geometry('400x200');box=SearchResults(top);box.pack(fill='both',expand=True)
    try:
        mapped(top);box.set_rows(tuple(dict(name='农庄 '+str(i),direction='→ 2 m') for i in range(8)))
        assert box.curselection()==(0,)
        box._step(1);assert box.curselection()==(1,)
        box._click(NS(x=30,y=8));assert box.curselection()==(0,)
        box.selection_set(7);assert box.curselection()==(7,) and box.yview()[0]>0
        activated=[];box.bind('<Return>',lambda e:activated.append(box.curselection()))
        box.focus_force();top.update();box.event_generate('<Return>');top.update()
        assert activated==[(7,)]
    finally:top.destroy()


def test_distance_refresh_reuses_rows_and_bounded_items(ui_root):
    top=tk.Toplevel(ui_root);top.geometry('560x432');box=SearchResults(top);box.pack(fill='both',expand=True)
    rows=tuple(dict(name='农庄 '+str(i),direction='→ 2 m') for i in range(256))
    try:
        mapped(top);box.set_rows(rows);top.update_idletasks()
        count=box._render_count;items=box.find_all()
        started=time.perf_counter()
        for n in range(30):box.set_rows(tuple(dict(row,direction='→ '+str(n)+' m') for row in rows))
        elapsed=time.perf_counter()-started
        assert box.size()==128 and box._render_count==count and box.find_all()==items
        assert len(items)<=128*3+2 and not box.winfo_children()
        assert elapsed<1.0,elapsed  # 30 complete 128-row updates, not a single-frame estimate.
    finally:top.destroy()


def test_detail_uses_real_zero_unknown_and_structured_relation(ui_root):
    top=tk.Toplevel(ui_root);top.geometry('460x510');panel=DetailPanel(top);panel.pack(fill='both',expand=True)
    try:
        mapped(top);row=sample();data=detail_layout(row,{'navigation':{'player_x':0.}})
        assert data['metrics'][0]==('标价','0','金币')
        assert data['metrics'][1][1]=='0 / 6' and data['progress']['assigned']==2
        assert data['state'][2] and ('马厩隐士','马厩') in data['relations']
        sections=detail_sections(row,{})
        assert panel.render(data,sections)
        count=panel._render_count;items=panel.find_all()
        for _ in range(100):assert panel.render(data,sections) is False
        assert panel._render_count==count and panel.find_all()==items
        assert '62%' in panel.get('1.0','end') and '0 / 6' in panel.get('1.0','end')
        unknown=detail_layout(sample(farm=dict(stable=True,count=None,capacity=3)),{})
        assert unknown['metrics'][1]==('马厩坐骑','— / 3','')
        assert not panel.winfo_children() and len(items)<60
    finally:top.destroy()


def test_detail_no_field_overlap_at_three_resolutions(ui_root):
    # Values, wrapped full names and labels must fit their own vertical bands.
    for width in (360,460,560):
        top=tk.Toplevel(ui_root);top.geometry(f'{width}x590');panel=DetailPanel(top);panel.pack(fill='both',expand=True)
        try:
            mapped(top);row=sample(name='雅典娜的阿尔忒弥斯珀耳塞福涅试验改造农庄')
            panel.render(detail_layout(row,{}),detail_sections(row,{}));top.update_idletasks()
            texts=[panel.bbox(i) for i in panel.find_all() if panel.type(i)=='text']
            assert all(0<=box[0]<box[2]<=width for box in texts)
            for i,a in enumerate(texts):
                for b in texts[i+1:]:assert a[2]<=b[0] or b[2]<=a[0] or a[3]<=b[1] or b[3]<=a[1],(width,a,b)
        finally:top.destroy()


def test_facility_collection_stops_when_map_disabled():
    from test_advisor_lifecycle_r71 import Owner
    owner=Owner();owner._advisor_window=None;owner._advisor_options={'facilities':True}
    owner.overlay.map_master_enabled=False;owner._advisor_pulse()
    assert not owner._workshop_executor.submit.called


def test_new_search_panel_cannot_attach_or_schedule_game_work(ui_root):
    from art_review.r73_panels.preview import Preview
    owner=Preview(ui_root,1280,720)
    try:
        owner.open_advisor_search();owner._advisor_query.set('nz')
        owner._advisor_update_search(owner._latest_hud_status)
        owner._advisor_search.update()
        def children(widget):
            for child in widget.winfo_children():yield child;yield from children(child)
        locate=next(child for child in children(owner._advisor_search) if isinstance(child,tk.Button) and '↵' in child.cget('text'))
        assert locate.winfo_ismapped() and locate.winfo_rooty()+locate.winfo_height()<=owner._advisor_search.winfo_rooty()+owner._advisor_search.winfo_height()
        assert not owner.hooker.h_process and owner._advisor_search.transient()==''
        assert owner._advisor_search._advisor_interactive
        owner._advisor_close_search(restore_focus=False)
        assert not owner._advisor_pointer_override and not owner._basic_typing
    finally:
        if owner._advisor_alive(owner._advisor_search):owner._advisor_close_search(False)
        for child in ui_root.winfo_children():child.destroy()
