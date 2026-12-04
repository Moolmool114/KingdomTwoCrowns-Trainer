import copy
import ast
import importlib.machinery
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import tkinter as tk
import pytest
from hud_viewports import read_views, pixel_viewport, viewport_status, visible_in_views

ROOT=Path(__file__).resolve().parents[1]
m=importlib.machinery.SourceFileLoader('split_hud_tests',str(ROOT/'KingdomTrainer.pyw')).load_module()


def view(player,center,width=20,stamina=.5):
    return {'player':player,'player_x':center,'rect':(0.,(player-1)*.5,1.,.5),
            'cam_x':center,'cam_w':width,'cam_min_x':center-width/2,'cam_max_x':center+width/2,
            'ground_fraction':.62,'steed':{'stamina':stamina,'well_fed':0,'tired':0}}


def snapshot():
    views=[view(1,0),view(2,100,40,.2)]
    return {'views':views,'cam_x':0,'cam_w':20,'cam_min_x':-10,'cam_max_x':10,
            'stats':{'archers':5,'workers':4,'farmers':2,'beggars':1,'banker_held':3,'bank_gold':17},
            'steed':views[0]['steed'],'bosses_left':[],'bosses_right':[],
            'on_screen_bosses':[], 'on_screen_greeds':[],
            'on_screen_structures':[{'uid':11,'x':0,'name':'王国大本营','hp':100,'max_hp':100,'type':'base'},
                                    {'uid':12,'x':100,'name':'LV4 右侧外墙','hp':50,'max_hp':100,'type':'wall'}],
            'on_screen_citizens':[{'uid':21,'x':3,'name':'工匠','role':'worker','hp':1,'max_hp':1,'coins':0},
                                  {'uid':22,'x':104,'name':'忍者','role':'ninja','hp':1,'max_hp':1,'coins':0}],
            'navigation':{'bounds':(-150,150),'player_x':0,'markers':[('王城',0,'#F5DCA7'),('流民营',100,'#A3BFC9')],
                'camp_counts':[(100,3)],'enemies':[(130,False)],'clock':{'day':12,'text':'昼','season_text':'春 9天后夏'},
                '_targets':[(1000,'王城',0,2000),(1001,'流民营',100,2001)],'_scope':(1,2,3,4,5,6,7)}}


def test_distinct_camera_projection_and_immutable_world_snapshot():
    source=snapshot();original=copy.deepcopy(source)
    a,b=[viewport_status(source,v) for v in source['views']]
    assert [i['uid'] for i in a['on_screen_citizens']]==[21]
    assert [i['uid'] for i in b['on_screen_citizens']]==[22]
    assert (a['steed']['stamina'],b['steed']['stamina'])==(.5,.2)
    a['on_screen_structures'][0]['sx']=42
    assert source==original
    assert visible_in_views(source['views'],0) and visible_in_views(source['views'],100)
    assert not visible_in_views(source['views'],50)  # The gap is never unnecessarily scanned for HP.


def test_boss_and_breach_direction_is_relative_to_each_camera():
    source=snapshot()
    source['on_screen_bosses']=[{'x':0,'uid':10,'hp':2,'max_hp':5,'name':'首领'}]
    source['bosses_right']=[{'x':110,'uid':20,'hp':2,'max_hp':5,'name':'首领'}]
    source['breach']={'x':-15,'dist':15}
    a,b=[viewport_status(source,v) for v in source['views']]
    assert a['on_screen_bosses'][0]['uid']==10
    assert b['on_screen_bosses'][0]['uid']==20
    assert a['bosses_right'][0]['dist']==110 and b['bosses_left'][0]['dist']==100
    assert b['breach']['dist']==115


def test_odd_screen_height_has_one_shared_split_edge():
    top=pixel_viewport((0,0,1,.5),2560,1351)
    bottom=pixel_viewport((0,.5,1,.5),2560,1351)
    assert top[1]+top[3]==bottom[1]
    assert top[3]+bottom[3]==1351


def fake_reader(coop=True,second_local=True):
    gf={'_mainCamera':0x98,'_mainCameraComponent':0xA0,'_secondCamera':0xA8,'_secondCameraComponent':0xB0}
    kf={'playerOne':0x80,'playerTwo':0x88}
    names={1000:'Managers',2000:'Kingdom',3000:'Game'}
    fields=Mock(side_effect=lambda p:{1000:{'COOP_ENABLED':0},2000:kf,3000:gf,6000:{'_currentState':0x104}}[p])
    pointers={1000:10000,2000:20000,3000:30000,10000+0xB8:11000,
        2000+0x80:4000,2000+0x88:5000,4016:4100,5016:5100,
        3000+0x98:6000,3000+0xA0:7000,3000+0xA8:8000,3000+0xB0:9000,
        7016:7100,9016:9100,4000+0x1B8:12000,5000+0x1B8:13000,12016:12100,13016:13100}
    floats={7100+0x450:7,7100+0x448:1.875,9100+0x450:7,9100+0x448:1.875,
            12000+0x44C:.9,13000+0x44C:.1}
    reader=NS(pid=1,module_base=100000,read_ptr=lambda p:pointers.get(p,0),
        read_byte=lambda p:{11000:int(coop),4000+0x220:1,5000+0x220:int(second_local)}.get(p,0),
        read_float=lambda p:floats.get(p,0),read_int=lambda p:1,
        get_transform_x=lambda p:{4000:0,5000:100}.get(p),
        camera_view=lambda game,main,cam:(0,20) if cam==7000 else (100,40),
        _get_workshop_runtime=lambda:NS(class_name=lambda p:names[p],fields=fields))
    return reader,fields


def test_solo_does_not_infer_split_from_second_player_object():
    reader,fields=fake_reader(coop=False)
    assert read_views(reader,1000,2000,3000)[0]['rect']==(0,0,1,1)
    assert len(read_views(reader,1000,2000,3000))==1
    assert fields.call_count==4  # Field introspection is cached, never repeated each scan.


def test_remote_second_player_does_not_enable_local_split():
    reader,_=fake_reader(second_local=False)
    assert len(read_views(reader,1000,2000,3000))==1


def test_shared_full_screen_camera_is_not_mistaken_for_split():
    reader,_=fake_reader();reader.read_int=lambda p:2
    assert len(read_views(reader,1000,2000,3000))==1


def test_local_split_samples_both_mounts_and_cameras_once():
    reader,_=fake_reader()
    views=read_views(reader,1000,2000,3000)
    assert len(views)==2
    assert (views[0]['cam_w'],views[1]['cam_w'])==(20,40)
    assert (views[0]['steed']['stamina'],views[1]['steed']['stamina'])==(.9,.1)


def test_rebuilding_second_camera_cannot_stretch_top_hud_to_full_screen():
    reader,_=fake_reader();read_pointer=reader.read_ptr
    reader.read_ptr=lambda p:0 if p==9016 else read_pointer(p)
    assert read_views(reader,1000,2000,3000)==()


@pytest.fixture(scope='module')
def tk_root(ui_root):
    return ui_root


@pytest.fixture
def overlay(tk_root):
    root=tk_root
    hooker=NS(h_process=1,pid=123,get_game_window_rect=lambda:(999,100,100,1280,901))
    o=m.BossOverlay(root,hooker);o.integrity_ok=True
    with patch.object(m.user32,'IsIconic',return_value=0),patch.object(m.user32,'GetForegroundWindow',return_value=0):
        yield o
    o.close()


def canvas_texts(canvas):
    return [canvas.itemcget(i,'text') for i in canvas.find_all() if canvas.type(i)=='text' and canvas.itemcget(i,'state')!='hidden']


def test_split_canvases_clip_rows_share_map_and_translate_clicks(overlay):
    data=snapshot();overlay.update_overlay(data,{'infinite_stamina':True})
    overlay.root.update_idletasks()
    a,b=overlay._split_canvases[1],overlay._split_canvases[2]
    assert (a.winfo_height(),b.winfo_height())==(450,451)
    top,bottom=canvas_texts(a),canvas_texts(b)
    assert any('工匠' in s for s in top) and not any('忍者' in s for s in top)
    assert any('忍者' in s for s in bottom) and not any('[工匠]' in s for s in bottom)
    assert any('P1 [*]' in s for s in top) and any('P2 [*]' in s for s in bottom)
    assert any('岛屿导览' in s for s in bottom) and not any('岛屿导览' in s for s in top)
    assert any('国库金币' in s for s in top) and not any('国库金币' in s for s in bottom)
    assert any(s=='P1' for s in bottom) and any(s=='P2' for s in bottom)
    assert not getattr(a,'_map_hitboxes',())
    assert overlay.canvas._map_hitboxes
    assert all(region[1]>=450 for region in overlay.canvas._map_hitboxes)
    # The bottom mount bar must clear both the map and its shortcut ribbon.
    mount=next(i for i in b.find_all() if b.type(i)=='text' and b.itemcget(i,'text').startswith('P2 [*]'))
    map_title=next(i for i in b.find_all() if b.type(i)=='text' and '岛屿导览' in b.itemcget(i,'text'))
    assert b.bbox(mount)[3]+30<b.bbox(map_title)[1]
    count=(len(a.find_all()),len(b.find_all()))
    overlay.update_overlay(data,{'infinite_stamina':True})
    assert count==(len(a.find_all()),len(b.find_all()))


def test_return_to_solo_restores_full_window_and_discards_split_hits(overlay):
    data=snapshot();overlay.update_overlay(data,{})
    solo=viewport_status(data,data['views'][0]);solo.pop('_split_hud');solo.pop('navigation')
    overlay.update_overlay(solo,{})
    overlay.root.update_idletasks()
    assert all(not child.winfo_manager() for child in overlay._split_canvases.values())
    assert overlay.canvas.winfo_manager()=='pack'
    assert not overlay.canvas._map_hitboxes


@pytest.mark.parametrize('map_enabled',(False,True))
def test_solo_draw_keeps_artwork_with_only_reserved_world_rows_and_status_changed(overlay,map_enabled):
    baseline=ROOT.parents[1]/'version_archives/2026-10-13_v3.0.0_R31_双架构版/source/KingdomTrainer.pyw'
    tree=ast.parse(baseline.read_text(encoding='utf-8'))
    klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='BossOverlay')
    context=dict(m.__dict__)
    # Draw the historical oracle with the reserved world rows and current
    # shortcut label. Compare the relocated status chip separately.
    from map_clock_hud import navigation_height
    def expected_world_row(tier):
        base=int(901*.562)
        height=navigation_height(1280,'panorama',1.,False) if map_enabled else 0
        stamina_top=901-54-(height+34 if height else 0)-2
        bottom=min(901-height-(100 if height else 68),stamina_top-18)
        anchor=min(base,bottom);down=max(0,(bottom-anchor)//34)
        return anchor+(tier if tier<=down else -(tier-down))*34
    old_row=ast.parse('BASE_HUD_Y + tier * TIER_SPACING',mode='eval').body
    class WorldRows(ast.NodeTransformer):
        label_updates=0
        def visit_Constant(self,node):
            if node.value=='[F12]收起':
                self.label_updates+=1
                return ast.copy_location(ast.Constant(value='[Ctrl+F11]收起'),node)
            return node
        def visit_BinOp(self,node):
            if ast.dump(node)==ast.dump(old_row):
                return ast.copy_location(ast.Call(func=ast.Name(id='expected_world_row',ctx=ast.Load()),
                    args=[ast.Name(id='tier',ctx=ast.Load())],keywords=[]),node)
            return self.generic_visit(node)
    changes=WorldRows();klass=ast.fix_missing_locations(changes.visit(klass))
    assert changes.label_updates==1
    context['expected_world_row']=expected_world_row
    exec(compile(ast.Module(body=[klass],type_ignores=[]),str(baseline),'exec'),context)
    before=context['BossOverlay'](overlay.root,overlay.hooker);before.integrity_ok=True
    before.hotkey_deck_enabled=overlay.hotkey_deck_enabled=False
    before.minimap_enabled=overlay.minimap_enabled=map_enabled
    status=snapshot();status.pop('views')
    def items(canvas):
        result=[]
        for item in canvas.find_all():
            if canvas.itemcget(item,'state')=='hidden':continue
            kind=canvas.type(item)
            if kind=='image':result.append((kind,canvas.coords(item)));continue
            options=('text','fill','font','anchor','width') if kind=='text' else ('fill','width','outline') if kind in ('polygon','rectangle') else ('fill','width','dash')
            result.append((kind,canvas.coords(item),[canvas.itemcget(item,key) for key in options]))
        return result
    try:
        before.update_overlay(copy.deepcopy(status),{'infinite_stamina':True})
        overlay.update_overlay(copy.deepcopy(status),{'infinite_stamina':True})
        old_chip,old_text,*old_art=items(before.canvas)
        current=items(overlay.canvas)
        index=next(i for i,item in enumerate(current) if item[0]=='text' and item[2][0]==old_text[2][0])
        chip,text=current[index-1:index+1]
        bounds=before.canvas._stats_panel_bounds
        half=max(120,overlay.canvas.text_width(old_text[2][0],(m.PIXEL_FONT_FAMILY,8))/2+8)
        top=bounds[3]+6
        assert chip==(old_chip[0],[640-half,top,640+half,top+20],old_chip[2])
        assert text==(old_text[0],[640,top+10],old_text[2])
        assert old_art==current[:index-1]+current[index+1:]
    finally:before.close()


@pytest.mark.parametrize('mode',['panorama','icons','text','real','atlas','classic_combo'])
def test_all_existing_map_modes_can_draw_in_split_and_switch_back(overlay,mode):
    overlay.minimap_mode=mode
    overlay.update_overlay(snapshot(),{'infinite_stamina':True})
    assert any('岛屿导览' in s for s in canvas_texts(overlay._split_canvases[2]))
    overlay.minimap_mode='text';overlay.update_overlay(snapshot(),{})
    assert any('文字地图' in s for s in canvas_texts(overlay._split_canvases[2]))
