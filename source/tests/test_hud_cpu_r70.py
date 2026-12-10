"""Read-only CPU refinements retain exact snapshot invalidation and item styling."""
import copy
from types import SimpleNamespace
from unittest.mock import Mock
import tkinter as tk

import pytest

from hud_support import RetainedHUDCanvas, snapshot_signature, visual_signature
from map_clock_hud import draw_navigation


@pytest.fixture
def canvas(ui_root):
    value=RetainedHUDCanvas(ui_root,width=1280,height=900)
    yield value
    value.destroy()


def test_snapshot_key_ignores_object_sharing_but_retains_types_and_nested_values():
    text=''.join(('农','庄'));row=[text,1.25]
    original=dict(rows=[row,row],settings=(True,None,...),tags={'a','b'})
    separate=dict(rows=[[text,1.25],[''.join(('农','庄')),1.25]],settings=(True,None,...),tags={'b','a'})
    assert snapshot_signature(original)==snapshot_signature(separate)
    before=snapshot_signature(original)
    original['rows'][0][1]=1.5
    assert snapshot_signature(original)!=before
    assert snapshot_signature([1])!=snapshot_signature([1.])
    assert snapshot_signature([1])!=snapshot_signature([True])
    assert snapshot_signature([1])!=snapshot_signature((1,))


def test_uncommon_snapshot_values_keep_original_repr_fallback():
    value=SimpleNamespace(percent=35)
    assert snapshot_signature(value)==repr(value)


def test_signature_pruning_keeps_original_recursive_semantics_for_scalar_leaves(monkeypatch):
    import hud_support as hud
    captured=[]
    monkeypatch.setattr(hud,'snapshot_signature',lambda value:captured.append(value) or value)
    value=dict(views=({'player_x':2.,'cam_x':3.,'rect':(0.,0.,1.,1.),'steed':{'stamina':.5}},),
        enemies=((2.,False,3),(4.,True,5)),counts={'bow':2,'_cached':123},
        extras=[{'hp':1,'sx':3,'_obj':456},None,True,'居民',b'bytes',2**70])
    visual_signature(value)
    assert captured==[dict(views=[{'rect':[0.,0.,1.,1.],'steed':{'stamina':.5}}],
        enemies=[[2.,False,3],[4.,True,5]],counts={'bow':2},
        extras=[{'hp':1},None,True,'居民',b'bytes',2**70])]


def test_visual_signature_detects_all_original_world_mutations_without_camera_invalidation():
    data=dict(views=[dict(player_x=2,cam_x=2,cam_min_x=-10,cam_max_x=10)],
              on_screen_citizens=[dict(uid=22,hp=1,x=4.,sx=100,role='citizen')],
              navigation=dict(player_x=2,markers=[['农庄',4.,'green']],_scope=(2,3)))
    before=visual_signature(data)
    camera=copy.deepcopy(data);camera['views'][0].update(player_x=3,cam_x=3,cam_min_x=-9,cam_max_x=11)
    camera['on_screen_citizens'][0]['sx']=90
    assert visual_signature(camera)==before
    for field,value in (('hp',0),('x',5.),('role','archer'),('uid',23)):
        changed=copy.deepcopy(data);changed['on_screen_citizens'][0][field]=value
        assert visual_signature(changed)!=before
    changed=copy.deepcopy(data);changed['navigation']['markers'][0][0]='王城'
    assert visual_signature(changed)!=before


@pytest.mark.parametrize('mutation',('nested_marker','enemies','stocks','fog','split_players','camera_real'))
def test_binary_map_change_key_preserves_mutations_hitboxes_and_camera_rules(canvas,monkeypatch,mutation):
    import map_clock_hud as maps
    original=maps._draw_navigation_frame;calls=[]
    monkeypatch.setattr(maps,'_draw_navigation_frame',lambda *a,**kw:(calls.append(1),original(*a,**kw))[1])
    nav=dict(bounds=(-100,100),player_x=0.,markers=[['农庄',10.,'#D9C18A']],
             _targets=((1,'农庄',10.,101),),_scope=(1,2),shop_stocks=[(10.,'hammer',0)],
             players=((1,0.),),cam_x=0.,explored_ranges=((-100.,100.),))
    options=dict(mode='real' if mutation=='camera_real' else 'panorama',fog=mutation=='fog')
    for _ in range(2):
        canvas.begin_frame();draw_navigation(canvas,nav,1280,900,'Arial',True,False,**options);canvas.end_frame()
    assert len(calls)==1 and canvas._map_hitboxes
    if mutation=='nested_marker':nav['markers'][0][0]='隐士屋'
    elif mutation=='enemies':nav['enemies']=((14.,False),)
    elif mutation=='stocks':nav['shop_stocks'][0]=(10.,'hammer',4)
    elif mutation=='fog':nav['explored_ranges']=((-100.,0.),)
    elif mutation=='split_players':nav['players']=((1,0.),(2,15.))
    else:nav['cam_x']=1.
    canvas.begin_frame();draw_navigation(canvas,nav,1280,900,'Arial',True,False,**options);canvas.end_frame()
    assert len(calls)==2


def test_focus_expiration_removes_only_the_ring_on_a_stationary_map(canvas,monkeypatch):
    import map_clock_hud as maps
    original=maps._draw_navigation_frame;calls=[];clock=[10.]
    monkeypatch.setattr(maps,'_draw_navigation_frame',lambda *a,**kw:(calls.append(1),original(*a,**kw))[1])
    monkeypatch.setattr(maps.time,'monotonic',lambda:clock[0])
    nav=dict(bounds=(-100,100),player_x=0.,markers=(('农庄',10.,'#D9C18A'),),
             _targets=((1,'农庄',10.,101),),_scope=(1,2))
    focus=((1,'农庄',10.,101),(1,2),15.)
    for now in (10.,11.,16.):
        clock[0]=now
        canvas.begin_frame();draw_navigation(canvas,nav,1280,900,'Arial',True,False,focus=focus);canvas.end_frame()
        shown=any(canvas.itemcget(item,'state')!='hidden' for item in canvas.find_withtag('advisor_focus_anchor'))
        assert shown == (now<15.)
    assert len(calls)==1 and canvas._map_hitboxes


def test_unchanged_styles_avoid_tcl_config_and_removed_styles_reset_defaults(canvas,monkeypatch):
    original=tk.Canvas.itemconfigure;writes=[]
    monkeypatch.setattr(tk.Canvas,'itemconfigure',lambda self,*a,**kw:(writes.append((a,kw)),original(self,*a,**kw))[1])
    canvas.begin_frame();item=canvas.create_text(20,30,text='居民',fill='red',font=('Arial',-12));canvas.end_frame()
    writes.clear()
    for n in range(10):
        canvas.begin_frame();canvas.create_text(20+n,30,text='居民',fill='red',font=('Arial',-12));canvas.end_frame()
    assert not writes
    canvas.begin_frame();canvas.create_text(30,30,text='居民',font=('Arial',-12));canvas.end_frame()
    assert writes and canvas.itemcget(item,'fill')==canvas._pool[('text',0)][3]['fill']


def test_item_owner_index_tracks_tagged_external_footer_and_resets_with_canvas(canvas):
    canvas.begin_frame();top=canvas.create_text(30,30,text='提示');panel=canvas.create_rectangle(0,0,50,50)
    canvas.tag_lower(panel,top);canvas.end_frame()
    assert canvas.find_all()[:2]==(panel,top)
    group='external_footer'
    fragment=tk.Canvas._create(canvas,'text',(80,80),dict(text='物资',tags=group))
    canvas._pool[('footer',0)]=[group,(),dict(state='normal'),{}]
    canvas._used.add(('footer',0));canvas._order.append(('footer',0))
    canvas.tag_lower(group,top)
    assert canvas._item_keys[group]==('footer',0) and canvas.find_all().index(fragment)<canvas.find_all().index(top)
    canvas.delete('all')
    assert not canvas._item_keys and not canvas._pool
