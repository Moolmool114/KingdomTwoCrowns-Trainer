"""Check actual Tk picture/text bounds, not just a successful draw call."""
import ast
import copy
import importlib.machinery
import json
from pathlib import Path
import re
import tkinter as tk
import pytest

from map_clock_hud import draw_navigation, navigation_height, MAP_MODE_LABELS
from map_layout import single_row_landmarks, ZOOM_LEVELS
from map_icon_assets import ICON_LAYOUTS, ICON_PACKS

ROOT=Path(__file__).resolve().parents[1]
DATA=json.loads((ROOT/'tests/fixtures/map_layout_r35.json').read_text(encoding='utf-8'))


def intersects(a,b):
    return min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1])


def union(boxes):
    return min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)


def map_data(compact=False):
    data=copy.deepcopy(DATA)
    data['_compact']=compact
    data['_scope']=(1,2,3,4,5,6,7)
    data['_targets']=[(1000+i,name,x,2000+i) for i,(name,x,_) in enumerate(data['markers'])]
    return data


@pytest.mark.parametrize('mode',('panorama','icons'))
@pytest.mark.parametrize('zoom',ZOOM_LEVELS)
def test_every_zoom_layout_pack_and_split_has_readable_nonoverlapping_actual_bounds(ui_root,mode,zoom):
    # Importing the module registers its bundled private font, without creating
    # a TrainerGUI, attaching to the game, or loading preferences/cheats.
    main=importlib.machinery.SourceFileLoader('geometry_font_r35',str(ROOT/'KingdomTrainer.pyw')).load_module()
    c=tk.Canvas(ui_root)
    try:
        for width in (960,1920,2560):
            for compact in (False,True):
                data=map_data(compact)
                height=440
                for layout in ICON_LAYOUTS:
                    for pack in ICON_PACKS:
                        context=mode,zoom,width,compact,layout,pack
                        c.delete('all')
                        draw_navigation(c,data,width,height,main.PIXEL_FONT_FAMILY,True,False,
                            mode=mode,zoom=zoom,icon_layout=layout,icon_pack=pack,background=False)
                        cards=c._landmark_layout
                        labels=[];pictures=[]
                        for index,card in enumerate(cards):
                            tag=f'map_card_{index}'
                            items=c.find_withtag(tag)
                            label_items=[i for i in items if 'map_landmark_label' in c.gettags(i)]
                            label_items.sort(key=lambda i:(c.coords(i)[1],c.coords(i)[0]))
                            text=''.join(c.itemcget(i,'text') for i in label_items)
                            assert '…' not in text and '...' not in text,context
                            assert re.sub(r'\s+','',text)==re.sub(r'\s+','',card['caption']),context
                            if card['collapsed']:
                                assert any(d[4]==card['full_label'] for d in c._map_details),context
                            label_box=union([c.bbox(i) for i in label_items])
                            assert abs((label_box[0]+label_box[2])/2-card['center'])<=2,context
                            assert 12<=card['text_size']<=14,context
                            assert card['text_fits'],(context,card['label'])
                            labels.append(label_box)
                            picture_items=[i for i in items if 'map_landmark_icon' in c.gettags(i)]
                            image_items=[i for i in picture_items if c.type(i)=='image']
                            assert image_items,context
                            for image in image_items:
                                box=c.bbox(image)
                                assert box[2]-box[0]>=32 and box[3]-box[1]>=32,(context,box)
                            pictures.append(union([c.bbox(i) for i in picture_items]))
                            xs=[entry[1] for entry in card['entries']]
                            assert xs==sorted(xs),context
                            assert card['target']==(xs[0]+xs[-1])/2,context
                        for boxes in (labels,pictures):
                            for i,a in enumerate(boxes):
                                assert 0<=a[0]<a[2]<=width, (context,a)
                                for b in boxes[i+1:]:
                                    assert not intersects(a,b),(context,a,b)
                        for label in labels:
                            for picture in pictures:
                                assert not intersects(label,picture),(context,label,picture)
                            assert label[3]<=height-30,(context,label)
                            assert label[1]>=height-navigation_height(width,mode,zoom,compact)+86,(context,label)
                        # Every full group and every original location dot must
                        # still have a target; text wrapping never drops a site.
                        for card in cards:
                            representative=card['representative']
                            choices=[box for box in c._map_hitboxes if box[4][1]==representative[0].split(' ·')[0]]
                            assert choices,(context,representative)
    finally:c.destroy()


def test_minimum_pictures_shrink_before_merging_and_complete_text_is_centered():
    args=([('王城',100,'#AAAAAA'),('城墙',150,'#AAAAAA'),('前沿',205,'#AAAAAA')],
          lambda x:x,0,400,lambda text:len(text)*14,72)
    cards=single_row_landmarks(*args)
    assert len(cards)==3
    assert all(32<=c['icon_limit']<72 for c in cards)
    assert all(c['label_center']==c['center'] for c in cards)
    assert len(single_row_landmarks([('王城',100,'#AAA'),('城墙',115,'#AAA')],*args[1:]))==1


def test_pre_repair_layout_reproduces_asymmetric_label_offsets():
    old=importlib.machinery.SourceFileLoader('old_layout_geometry',str(ROOT/'version_archives/2026-10-13_v3.0.0_R34_核查修复/source/map_layout.py')).load_module()
    cards=old.single_row_landmarks([('城墙',100,'#AAA'),('工坊',200,'#AAA'),('前沿',600,'#AAA')],
                                  lambda x:x,0,1000,lambda text:len(text)*14,40)
    assert any(abs(c['label_center']-c['center'])>50 for c in cards)


def test_archived_classic_layout_rules_remain_unchanged():
    current=ast.parse((ROOT/'map_layout.py').read_text(encoding='utf-8-sig'))
    archived=ast.parse((ROOT/'version_archives/2026-10-13_v3.0.0_R34_核查修复/source/map_layout.py').read_text(encoding='utf-8-sig'))
    class ChineseBranch(ast.NodeTransformer):
        def visit_BoolOp(self,node):
            node=self.generic_visit(node)
            guard=ast.parse("current_language()!='en'",mode='eval').body
            if isinstance(node.op,ast.And) and ast.dump(node.values[0])==ast.dump(guard):
                return ast.BoolOp(op=ast.And(),values=node.values[1:]) if len(node.values)>2 else node.values[1]
            return node
    for name in ('overview_landmarks','classic_combination_landmarks','anchored_landmarks','map_view'):
        a=next(n for n in current.body if isinstance(n,ast.FunctionDef) and n.name==name)
        b=next(n for n in archived.body if isinstance(n,ast.FunctionDef) and n.name==name)
        # English skips Chinese character truncation. The original Chinese
        # algorithm, priority, grouping and geographic placement stay exact.
        assert ast.dump(ChineseBranch().visit(a))==ast.dump(b),name


def test_pack_changes_recalculate_frame_bounds_and_all_modes_still_switch_back(ui_root):
    c=tk.Canvas(ui_root)
    try:
        for mode in MAP_MODE_LABELS:
            draw_navigation(c,map_data(),1280,720,'Microsoft YaHei UI',True,False,mode=mode,
                            icon_layout='framed',icon_pack='builtin',background=False)
            first=c._landmark_layout
            c.delete('all')
            draw_navigation(c,map_data(),1280,720,'Microsoft YaHei UI',True,False,mode=mode,
                            icon_layout='framed',icon_pack='style_2',background=False)
            assert c._landmark_layout is not first
            c.delete('all')
            draw_navigation(c,map_data(),1280,720,'Microsoft YaHei UI',True,False,mode='text',background=False)
            assert any('文字地图' in c.itemcget(i,'text') for i in c.find_all() if c.type(i)=='text')
            c.delete('all')
    finally:c.destroy()


def test_single_click_reveals_complete_group_without_dispatching_teleport():
    from types import SimpleNamespace as NS
    import ctypes
    from ctypes import wintypes
    source=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
    cls=next(n for n in source.body if isinstance(n,ast.ClassDef) and n.name=='TrainerGUI')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='hotkey_listener_loop')
    messages=[];scope=(1,2);target=(99,'王城',0,101)
    app=NS(running=True,hooker=NS(pid=73,h_process=None),
        root=NS(after=lambda delay,fn:fn()),_hud_window_state=(999,0,0,1280,720),
        overlay=NS(hud_enabled=True,minimap_enabled=True,is_visible=True,
            canvas=NS(_map_hitboxes=[(0,0,100,100,target,scope)],
                      _map_details=[(0,0,100,100,'王城 / 流民营 / 伙伴招募点',scope)]),
            notify_workshop=lambda text,on:messages.append(text)),
        map_teleport_action=lambda *args:pytest.fail('One click must never teleport'))
    def foreground(hwnd,ptr):ptr._obj.value=73
    def position(ptr):ptr._obj.x=20;ptr._obj.y=20;return 1
    ns=dict(memory_allowed=lambda _:True,CHEATS=[],SPEED_PRESETS=(1,),ctypes=ctypes,wintypes=wintypes,
        user32=NS(GetAsyncKeyState=lambda key:0x8000 if key==1 else 0,
                  GetWindowThreadProcessId=foreground,GetForegroundWindow=lambda:999,
                  GetCursorPos=position,GetDoubleClickTime=lambda:500),
        time=NS(monotonic=lambda:100,sleep=lambda _:setattr(app,'running',False)))
    exec(compile(ast.Module(body=[method],type_ignores=[]),'click-regression','exec'),ns)
    ns['hotkey_listener_loop'](app)
    assert messages==['地点组合：王城 / 流民营 / 伙伴招募点']


def test_a_second_notice_redraws_immediately_while_first_notice_is_still_active():
    from types import SimpleNamespace as NS
    source=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
    cls=next(n for n in source.body if isinstance(n,ast.ClassDef) and n.name=='TrainerGUI')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_render_overlay_frame')
    renders=[]
    overlay=NS(hotkey_deck_enabled=False,merge_bars_enabled=True,integrity_ok=True,test_mode_end_time=0,
        workshop_notice=('第一组地点',False,104),workshop_notice_active=lambda:True)
    overlay.update_overlay=lambda *args,**kwargs:renders.append(overlay.workshop_notice[0])
    app=NS(running=True,overlay=overlay,cheat_states={},applied_monarch_speed=1,applied_npc_speed=1,
        hooker=NS(pid=73),_hud_window_check_due=10000,_hud_perf_due=10000)
    for name in ('boss_hud_enabled','boss_bar_enabled','boss_radar_enabled','greed_bar_enabled',
                 'citizen_bar_enabled','structure_bar_enabled','stats_hud_enabled','stamina_bar_enabled',
                 'minimap_enabled','clock_enabled'):
        setattr(app,name,NS(get=lambda:True))
    app.hud_refresh_rate=NS(get=lambda:60)
    ns=dict(memory_allowed=lambda _:True,visual_signature=lambda _:None,MAP_CATEGORIES=(),
        time=NS(monotonic=lambda:100,perf_counter=lambda:1,time=lambda:100))
    exec(compile(ast.Module(body=[method],type_ignores=[]),'notice-regression','exec'),ns)
    ns['_render_overlay_frame'](app)
    overlay.workshop_notice=('第二组地点',False,104)
    ns['_render_overlay_frame'](app)
    assert renders==['第一组地点','第二组地点']
