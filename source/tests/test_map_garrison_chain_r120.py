"""Exercise the real click poller with native Canvas hits from each map."""
import ast
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from garrison_hud import GarrisonUI, wall_target
from map_clock_hud import navigation_height
from payment_hud import overlaps
from test_split_hud import overlay, snapshot, m, tk_root, canvas_texts


WAR = {'archers':13,'near_archers':10,'pikemen':2,'near_pikemen':1,'leaders':3,'near_leaders':2}
WALLS = ((401,'城墙',-1.0,8001),(402,'号角城墙',.4,8002))


class MapOwner(GarrisonUI):
    show_map_group = m.TrainerGUIBase.show_map_group
    map_popup_pointer = m.TrainerGUIBase.map_popup_pointer
    change_map_detail_page = m.TrainerGUIBase.change_map_detail_page

    def __init__(self,overlay,data):
        self.overlay=overlay
        self.hooker=overlay.hooker
        self.hooker.scene_identity=lambda:data['navigation']['_scope']
        self._advisor_context=lambda:(overlay.hooker.pid,0,0,0)
        self._advisor_wake=Mock()
        self._advisor_alive=lambda _:False
        self._advisor_epoch=0
        self._advisor_facts={}
        self._latest_hud_status=data
        self._campaign_options={'garrison':True}
        self._hud_window_state=overlay.hooker.get_game_window_rect()
        self.map_teleport_action=Mock()
        self.queue_advisor_action=Mock()


def fixture(overlay,*,split=False, walls=WALLS):
    data=snapshot()
    if not split:
        data['views']=data['views'][:1]
    data['navigation']['_targets']=walls
    data['navigation']['markers']=tuple((label,x,'#A3BFC9') for _,label,x,_ in walls)
    data['navigation']['bounds']=(-125.,125.)
    data['navigation']['explored_ranges']=((-90.,90.),)
    overlay.garrison_detail_enabled=True
    overlay.garrison_card=None
    owner=MapOwner(overlay,data)
    overlay.update_overlay(data,{})
    return data,owner


def clicker(owner,monkeypatch):
    tree=ast.parse(Path(m.__file__).read_text(encoding='utf-8-sig'))
    loop=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='hotkey_listener_loop')
    branch=next(n for n in ast.walk(loop) if isinstance(n,ast.If) and
                ast.unparse(n.test)=='mouse_point is not None')
    parsed=ast.parse('def dispatch(self,last_map_click,mouse_point):\n    alt_down=False\n    ctrl_down=False\n')
    parsed.body[0].body.extend((branch,ast.Return(ast.Name('last_map_click',ast.Load()))))
    monkeypatch.setattr(m.user32,'GetForegroundWindow',lambda:owner._hud_window_state[0])
    monkeypatch.setattr(m.user32,'GetWindowThreadProcessId',lambda hwnd,ptr:setattr(ptr._obj,'value',owner.hooker.pid) or 1)
    namespace=dict(m.__dict__,post_game_ui=lambda owner,callback:callback())
    exec(compile(ast.fix_missing_locations(parsed),'map_click','exec'),namespace)

    def click(bounds,last=None):
        a,b,r,d=bounds[:4]
        return namespace['dispatch'](owner,last,(round((a+r)/2),round((b+d)/2)))
    return click


def load_result(owner,target):
    owner.sync_garrison_card({'detail':{'target':target,'garrison':WAR}},True)
    assert owner.overlay.garrison_card is not None


@pytest.mark.parametrize('split',(False,True))
def test_group_click_opens_shields_then_only_selected_wall_draws(overlay,monkeypatch,split):
    data,owner=fixture(overlay,split=split)
    click=clicker(owner,monkeypatch)
    group=next(region for region in overlay.canvas._map_details
               if tuple(region[4].payload['targets'])==WALLS)
    click(group)
    assert overlay.map_popup and overlay.garrison_card is None
    overlay.update_overlay(data,{})
    links=[row for row in overlay.canvas._map_hitboxes if len(row[4])==5 and row[4][4]=='garrison']
    assert {row[4][:4] for row in links}==set(WALLS)
    click(links[-1])
    assert overlay.map_popup is None and overlay.garrison_card['loading']
    selected=links[-1][4][:4]
    load_result(owner,selected)
    overlay.update_overlay(data,{})
    panes=list(overlay._split_canvases.values()) if split else [overlay.canvas]
    panel,=tuple(pane for pane in panes if pane._garrison_card_hit)
    assert {selected[1],'10 / 13','1 / 2','2 / 3','到位 / 分配'} <= set(canvas_texts(panel))
    assert not owner.map_teleport_action.called
    dx,dy,_,_=getattr(panel,'_viewport_geometry',(0,0,0,0))
    a,b,r,d=panel._garrison_card_hit['close']
    click((a+dx,b+dy,r+dx,d+dy))
    overlay.update_overlay(data,{})
    assert not any(pane._garrison_card_hit for pane in panes)


def test_single_wall_open_and_close_and_small_split_keeps_its_map_lane(overlay,monkeypatch):
    overlay.hooker.get_game_window_rect=lambda:(999,100,100,1280,721)
    data,owner=fixture(overlay,split=True,walls=WALLS[:1])
    target=WALLS[0]
    click=clicker(owner,monkeypatch)
    hit=next(row for row in overlay.canvas._map_hitboxes if row[4]==target)
    click(hit)
    load_result(owner,target)
    overlay.update_overlay(data,{})
    top,bottom=overlay._split_canvases[1],overlay._split_canvases[2]
    overlay.present()
    assert top._garrison_card_hit and not bottom._garrison_card_hit
    assert bottom.winfo_height()>navigation_height(1280,compact=True)
    assert set(('10 / 13','城墙驻军'))<=set(canvas_texts(top))
    click(hit)
    overlay.update_overlay(data,{})
    assert not top._garrison_card_hit and not owner.garrison_active()
    click(hit)
    assert owner.garrison_active()
    overlay.minimap_fog=True
    data['navigation']['explored_ranges']=((40.,100.),)
    owner.sync_garrison_card({},True)
    overlay.update_overlay(data,{})
    assert not owner.garrison_active() and not top._garrison_card_hit
    assert not any(row[4]==target for row in overlay.canvas._map_hitboxes)


def test_expanded_warning_wave_works_with_enemy_markers_off(overlay):
    data=snapshot()
    data['views']=data['views'][:1]
    overlay.minimap_enemies=False
    overlay.advisor_frontline_effect=True
    now=time.monotonic()
    overlay.advisor_wave_events={}
    overlay.update_overlay(data,{})
    overlay.advisor_wave_events={'右侧':dict(phase='breach',waves=(('black',1,now),))}
    overlay.update_overlay(data,{})
    c=overlay.canvas
    assert not c.find_withtag('map_enemy')
    assert c.find_withtag('__crownwatch_warning_wave')
    overlay.minimap_collapsed=True
    overlay.update_overlay(data,{})
    assert not c.find_withtag('__crownwatch_warning_wave')


def test_status_chip_stamina_and_open_wall_card_keep_original_hud_visible(overlay):
    data,owner=fixture(overlay,split=False,walls=WALLS[:1])
    scope=data['navigation']['_scope']
    overlay.update_overlay(data,{})
    canvas=overlay.canvas
    overlay.present()

    def box(caption):
        return canvas.bbox(next(i for i in canvas.find_all() if canvas.type(i)=='text'
                                and canvas.itemcget(i,'state')!='hidden' and caption in canvas.itemcget(i,'text')
                                and canvas.bbox(i) and canvas.bbox(i)[1]>=0))

    assert not overlaps(box('像素 HUD 运行中'),box('国库金币'))
    assert not overlaps(box('完好'),box('坐骑耐力'))
    assert owner.open_wall_garrison(WALLS[0],scope,640)
    load_result(owner,WALLS[0])
    overlay.update_overlay(data,{})
    overlay.present()
    card=canvas._garrison_card_hit['bounds']
    for caption in ('完好','王国大本营','坐骑耐力','[工匠]'):
        assert not overlaps(card,box(caption)),caption
