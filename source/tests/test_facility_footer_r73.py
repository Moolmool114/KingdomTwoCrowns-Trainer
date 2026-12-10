"""Actual farm/stable footer integration, original stocks/army and 54px height."""
import copy
import tkinter as tk

import pytest

import ui_language as lang
from kingdom_panel import panel_layout,draw_panel
from map_clock_hud import draw_navigation,navigation_height
from test_kingdom_footer_r54 import information,navigation


@pytest.fixture(params=('zh','en'))
def language(ui_root,request):
    lang.set_language(ui_root,request.param)
    yield request.param
    lang.set_language(ui_root,'zh')


def facilities():
    return (dict(uid=101,native=501,name='农庄',x=-20.,stable=False,count=4,capacity=6,capacity_kind='base'),
            dict(uid=102,native=502,name='马厩',x=20.,stable=True,count=0,capacity=3,capacity_kind='current'))


def overlaps(a,b):return min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1])


@pytest.mark.parametrize('width',(1280,1920,2560))
@pytest.mark.parametrize('compact',(False,True))
def test_actual_footer_text_icons_have_disjoint_readable_bounds_in_original_height(ui_root,language,width,compact):
    c=tk.Canvas(ui_root,width=width,height=675)
    try:
        plan=panel_layout(c,information(),navigation(),width,compact,facilities=facilities())
        draw_panel(c,plan,675-54,width)
        assert plan['height']==54 and plan['compact']==compact
        ids=c.find_withtag('kingdom_information');boxes=[c.bbox(i) for i in ids]
        assert all(b and b[0]>=5 and b[2]<=width-5 and b[1]>=621 and b[3]<=675 for b in boxes)
        conflicts=[(c.itemcget(ids[i],'text') if c.type(ids[i])=='text' else 'icon',
            c.itemcget(ids[j],'text') if c.type(ids[j])=='text' else 'icon',a,b)
            for i,a in enumerate(boxes) for j,b in enumerate(boxes) if i<j and overlaps(a,b)]
        assert not conflicts,conflicts
        assert {'farm','stable','camp','bow','hammer','scythe','bread','farmer'}<=set(k for k,*_ in plan['icons'])
        assert all(int(c.tk.splitlist(c.itemcget(i,'font'))[1])<=-12 for i in ids if c.type(i)=='text')
        assert c.find_withtag('kingdom_facility_count') and c.find_withtag('kingdom_facility_capacity')
        assert {c.itemcget(i,'fill') for i in c.find_withtag('kingdom_facility_count')}!={c.itemcget(i,'fill') for i in c.find_withtag('kingdom_facility_capacity')}
    finally:c.destroy()


@pytest.mark.parametrize('width',(1280,1920,2560))
def test_management_disabled_keeps_supplies_and_facilities_without_fake_empty_army(ui_root,language,width):
    c=tk.Canvas(ui_root)
    try:
        draw_navigation(c,navigation(),width,675,'Microsoft YaHei UI',True,False,
            information=False,management=information(),facility_stock=facilities())
        plan=c._kingdom_footer_layout
        assert plan['height']==54
        keys={key for key,*_ in plan['icons']}
        assert keys=={'farm','stable','camp','bow','hammer','scythe','bread'}
        labels=[c.itemcget(i,'text') for i in c.find_withtag('kingdom_information') if c.type(i)=='text']
        assert lang.tr('左防线') not in labels and lang.tr('右防线') not in labels
        assert lang.tr('弓 8') in labels and lang.tr('锤 4') in labels
        assert c.find_withtag('kingdom_facility_label')
    finally:c.destroy()


def test_fog_uses_same_exploration_ranges_and_never_leaks_unexplored_stable(ui_root,language):
    c=tk.Canvas(ui_root);nav=navigation();nav['explored_ranges']=((-30.,0.),)
    try:
        draw_navigation(c,nav,1280,675,'Microsoft YaHei UI',True,False,
            information=True,management=information(),facility_stock=facilities(),fog=True)
        plan=c._kingdom_footer_layout
        assert 'farm' in {k for k,*_ in plan['icons']} and 'stable' not in {k for k,*_ in plan['icons']}
        labels=[c.itemcget(i,'text') for i in c.find_withtag('map_stock_totals')]
        assert lang.tr('弓 8') in labels and lang.tr('锤 4') in labels
        assert lang.tr('面包 0') in labels
    finally:c.destroy()


def test_counts_retain_true_zero_and_unknown_without_changing_capacity(ui_root,language):
    c=tk.Canvas(ui_root)
    try:
        data=list(facilities());data[0]=dict(data[0],count=None)
        plan=panel_layout(c,information(),navigation(),1280,facilities=data);draw_panel(c,plan,621,1280)
        counts=[c.itemcget(i,'text') for i in c.find_withtag('kingdom_facility_count')]
        capacities=[c.itemcget(i,'text') for i in c.find_withtag('kingdom_facility_capacity')]
        assert counts==['?','0'] and capacities==['/6','/3']
    finally:c.destroy()


@pytest.mark.parametrize('compact',(False,True))
def test_stock_left_right_army_reserves_and_target_geometry_are_retained(ui_root,language,compact):
    a=tk.Canvas(ui_root);b=tk.Canvas(ui_root);nav=navigation();nav['_compact']=compact;before=copy.deepcopy(nav)
    try:
        kwargs=dict(information=True,management=information(),mode='panorama',zoom=3.)
        draw_navigation(a,nav,1920,675,'Microsoft YaHei UI',True,False,**kwargs)
        draw_navigation(b,nav,1920,675,'Microsoft YaHei UI',True,False,facility_stock=facilities(),**kwargs)
        assert nav==before and a._map_hitboxes==b._map_hitboxes
        assert navigation_height(1920,'panorama',3.,compact)==(272 if compact else 302)
        assert [a.itemcget(i,'text') for i in a.find_withtag('map_stock_totals')]==[b.itemcget(i,'text') for i in b.find_withtag('map_stock_totals')]
        keys={key for key,*_ in b._kingdom_footer_layout['icons']}
        assert {'archer','pikeman','squire','knight','pike','armor','catapult'}<=keys
        assert b._kingdom_footer_layout['sides'][0][0]==18
        assert b._kingdom_footer_layout['sides'][1][1]==1902
    finally:a.destroy();b.destroy()


def test_off_does_not_allocate_new_facility_nodes_or_change_original_footer(ui_root):
    a=tk.Canvas(ui_root);b=tk.Canvas(ui_root)
    try:
        plan_a=panel_layout(a,information(),navigation(),1280)
        plan_b=panel_layout(b,information(),navigation(),1280,facilities=())
        assert plan_a==plan_b
        draw_panel(a,plan_a,621,1280);draw_panel(b,plan_b,621,1280)
        assert len(a.find_all())==len(b.find_all())
        assert not b.find_withtag('kingdom_facility_count')
        assert not any(key[0] in ('farm','stable') for key in b._kingdom_footer_photos)
    finally:a.destroy();b.destroy()
