"""Actual theme fields, native unit ownership, footer geometry and old map actions."""
import copy
from types import SimpleNamespace as NS
import tkinter as tk
import pytest
import kingdom_info
from kingdom_info import KingdomInfoSnapshot,visible_roles
from kingdom_panel import panel_layout,draw_panel,context_caption,GLYPH_KEYS,glyph_image
from map_clock_hud import draw_navigation,MAP_MODE_LABELS
from hud_support import RetainedHUDCanvas,visual_signature
from test_npc_sources_r42 import Memory
from test_kingdom_information_r50 import actor,finish
from test_split_hud import m


def context(g,biome=0,challenge=0,players=0):
    game=g.alloc('Game');tracker=g.alloc('TimePlayedTracker')
    g.kinds[g.managers]='Managers'
    g.schemas['Managers']={'game':0x338}
    g.schemas['Game']={'_timePlayedTracker':0x140}
    g.schemas['TimePlayedTracker']={'_currentBiome':0x48,'_currentChallenge':0x50,'_activeGameplayMode':0x58}
    g.ptr(g.managers+0x338,game);g.ptr(game+0x140,tracker)
    g.integer(tracker+0x48,biome);g.integer(tracker+0x50,challenge);g.integer(tracker+0x58,players)
    return tracker


@pytest.fixture
def game(monkeypatch):
    g=Memory();g._npc_component_roles={}
    for name,_ in kingdom_info.UNIT_SOURCES:g.source(name,[])
    monkeypatch.setattr(kingdom_info,'native_site',lambda game,obj:game.identity(obj))
    return g


@pytest.mark.parametrize('biome',range(6))
@pytest.mark.parametrize('challenge',range(8))
@pytest.mark.parametrize('players',range(3))
def test_real_context_fields_separate_biome_challenge_and_coop(game,biome,challenge,players):
    g=game;context(g,biome,challenge,players)
    data=finish(KingdomInfoSnapshot(),g)
    assert data['context']==dict(biome=biome,challenge=challenge,players=players)
    assert 'ninja' not in visible_roles(data) and 'berserker' not in visible_roles(data)
    assert (challenge!=0)==(data['context']['challenge']!=0)


@pytest.mark.parametrize('biome',range(6))
def test_fields_are_resolved_for_each_actual_unit_not_shared_offsets(game,biome):
    g=game;context(g,biome)
    archer,_,_=actor(g,'Archer',100,-1)
    captain,_,_=actor(g,'Knight',-100,1,needs=False)
    a=0x120+biome*8;k=0x180+biome*8
    g.schemas['Archer']['_guardSide']=a;g.integer(archer+a,1);g.integer(archer+0x70,-1)
    g.schemas['Knight']['<side>k__BackingField']=k;g.integer(captain+k,-1);g.integer(captain+0x70,1)
    g.source('_archers',[archer]);g.source('_knights',[captain])
    data=finish(KingdomInfoSnapshot(),g)
    assert data['units'][1]['archer']==1 and data['units'][-1]['archer']==0
    assert data['units'][-1]['knight']==1 and data['units'][1]['knight']==0


def test_classic_has_no_invented_special_units_but_actual_mod_units_remain_visible(game):
    g=game;context(g,0)
    data=finish(KingdomInfoSnapshot(),g)
    assert 'ninja' not in visible_roles(data)
    ninja,ch,go=actor(g,'Ninja',0,1);g.primary([ch]);g._npc_component_roles[(ch,go)]=(0,'ninja')
    data=finish(KingdomInfoSnapshot(),g)
    assert data['units'][1]['ninja']==1 and 'ninja' in visible_roles(data)


def test_norse_berserkers_use_their_own_collection_and_side(game):
    g=game;context(g,3)
    berserker,_,_=actor(g,'Berserker',-80,1)
    g.source('_berserkers',[berserker]);data=finish(KingdomInfoSnapshot(),g)
    assert data['units'][1]['berserker']==1 and data['units'][-1]['berserker']==0
    assert 'berserker' in visible_roles(data) and 'ninja' not in visible_roles(data)


def test_unknown_native_type_is_not_read_as_a_knight(game):
    g=game;wrong,_,_=actor(g,'Archer',0,1)
    g.source('_knights',[wrong]);data=finish(KingdomInfoSnapshot(),g)
    assert all(data['units'][side]['knight'] is None for side in (-1,1))


def test_plague_allegiance_overrides_friendly_source(game):
    g=game;context(g,0,2)
    converted,ch,go=actor(g,'Archer',0,1)
    g._npc_component_roles[(ch,go)]=(0,'greed_archer');g.source('_archers',[converted])
    data=finish(KingdomInfoSnapshot(),g)
    assert data['units'][1]['archer']==0


def information():
    return {'units':{s:dict(archer=24,pikeman=6,ninja=0,squire=2,knight=3,berserker=0) for s in (-1,1)},
        'context':dict(biome=0,challenge=0,players=0),'farmers':dict(assigned=8,unassigned=2,unknown=0),
        'equipment':((-80,'pike',3,-1),(20,'armor',2,1)),
        'catapults':tuple(dict(side=s,state='装填',oil=3,incoming_oil=1,loaded_oil=1) for s in (-1,1))}


def navigation():
    return dict(bounds=(-100.,100.),player_x=0.,_scope=(1,2),
        markers=(('居民屋',0.,'#91C58A'),('流民营',5.,'#91C58A')),
        camp_counts=((0.,3),(5.,0)),shop_stocks=((-8,'bow',8),(-4,'hammer',4),(12,'scythe',3),(20,'bread',4)),
        _targets=((10,'居民屋',0.,110),(20,'流民营',5.,120)))


@pytest.mark.parametrize('mode',tuple(MAP_MODE_LABELS))
@pytest.mark.parametrize('zoom',(1.,1.5,3.,6.,8.))
def test_footer_keeps_original_height_axis_icons_and_every_target(ui_root,mode,zoom):
    c=tk.Canvas(ui_root);other=tk.Canvas(ui_root);nav=navigation();data=information()
    draw_navigation(other,nav,1280,900,'Microsoft YaHei UI',True,False,mode=mode,zoom=zoom,information=True)
    draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',True,False,mode=mode,zoom=zoom,
        information=True,management=data)
    assert {row[4][:4] for row in c._map_hitboxes}=={row[4][:4] for row in other._map_hitboxes}
    assert c._map_hitboxes==other._map_hitboxes
    def axis(canvas):
        return [canvas.coords(i) for i in canvas.find_all() if canvas.type(i)=='line' and canvas.itemcget(i,'fill')=='#8D9B86']
    assert axis(c)==axis(other)
    assert [c.coords(i) for i in c.find_withtag('map_landmark_icon')]==[other.coords(i) for i in other.find_withtag('map_landmark_icon')]
    assert c._information_panel_bounds and c.find_withtag('kingdom_information')
    text=[c.itemcget(i,'text') for i in c.find_withtag('map_stock_totals')]
    assert sum(s.startswith('可招募 ') for s in text)==1
    assert '可招募 3' in text and '弓 8' in text and '锤 4' in text
    assert '忍者 0' not in [c.itemcget(i,'text') for i in c.find_withtag('kingdom_information') if c.type(i)=='text']
    c.destroy();other.destroy()


@pytest.mark.parametrize('width,compact',[(640,False),(800,False),(1280,False),(2560,False),(640,True),(1280,True),(2560,True)])
def test_all_footer_text_is_readable_disjoint_and_inside_screen(ui_root,width,compact):
    c=tk.Canvas(ui_root,width=width,height=900);plan=panel_layout(c,information(),navigation(),width,compact)
    draw_panel(c,plan,900-plan['height'],width,True)
    ids=c.find_withtag('kingdom_information');boxes=[c.bbox(i) for i in ids]
    assert all(b and b[0]>=5 and b[2]<=width-5 and b[1]>=900-plan['height'] and b[3]<=900 for b in boxes)
    for i,a in enumerate(boxes):
        for b in boxes[i+1:]:assert max(a[0],b[0])>=min(a[2],b[2]) or max(a[1],b[1])>=min(a[3],b[3])
    assert plan['size']>=12
    c.destroy()


def test_background_has_independent_control_and_fog_still_filters_supplies(ui_root):
    nav=navigation();nav['explored_ranges']=((-2,2),)
    c=tk.Canvas(ui_root)
    draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',True,False,information=True,
        management=information(),background=False,information_background=False,fog=True)
    assert not c.find_withtag('kingdom_information_background')
    text=[c.itemcget(i,'text') for i in c.find_withtag('map_stock_totals')]
    assert '可招募 3' in text and '弓 0' in text
    assert c.find_withtag('kingdom_information')
    c.destroy()


def test_cached_footer_never_remeasures_unchanged_text(ui_root,monkeypatch):
    c=tk.Canvas(ui_root);data=information();nav=navigation()
    plan=panel_layout(c,data,nav,1280)
    from map_interaction import label_font
    monkeypatch.setattr(label_font(c,'Microsoft YaHei UI',13),'measure',lambda _:pytest.fail('uncached font measurement'))
    assert panel_layout(c,data,nav,1280) is plan
    c.destroy()


def test_footer_reuses_widths_after_a_unit_count_changes(ui_root, monkeypatch):
    from map_interaction import label_font

    canvas = tk.Canvas(ui_root)
    try:
        data, nav = information(), navigation()
        calls = []
        for size in (12, 13, 16):
            font = label_font(canvas, 'Microsoft YaHei UI', size)
            original = font.measure

            def measure(caption, size=size, original=original):
                calls.append((size, caption))
                return original(caption)

            monkeypatch.setattr(font, 'measure', measure)
        original = panel_layout(canvas, data, nav, 2560)
        assert len(calls) > 10 and len(calls) == len(set(calls))
        calls.clear()
        data['units'][-1]['archer'] = 313
        updated = panel_layout(canvas, data, nav, 2560)
        assert updated is not original
        assert ('313' in [row[2] for row in updated['texts']])
        assert len(calls) == 1 and calls[0][1] == '313'
    finally:
        canvas.destroy()


def test_static_panel_is_reused_hidden_and_restored_without_stale_items(ui_root,monkeypatch):
    c=RetainedHUDCanvas(ui_root);plan=panel_layout(c,information(),navigation(),1280)
    c.begin_frame();draw_panel(c,plan,846,1280);c.end_frame()
    original=c.find_withtag('kingdom_information_fragment')
    assert original
    with monkeypatch.context() as patch:
        patch.setattr(tk.Canvas,'_create',lambda *args,**kw:pytest.fail('unchanged panel repainted'))
        c.begin_frame();draw_panel(c,plan,846,1280);c.end_frame()
        assert c.find_withtag('kingdom_information_fragment')==original
    c.begin_frame();c.end_frame()
    assert all(c.itemcget(i,'state')=='hidden' for i in original)
    c.begin_frame();draw_panel(c,plan,846,1280);c.end_frame()
    assert all(c.itemcget(i,'state')=='normal' for i in original)
    data=information();data['units'][-1]['archer']=25
    changed=panel_layout(c,data,navigation(),1280)
    c.begin_frame();draw_panel(c,changed,846,1280);c.end_frame()
    assert not set(original)&set(c.find_withtag('kingdom_information_fragment'))
    assert '25' in [c.itemcget(i,'text') for i in c.find_withtag('kingdom_information') if c.type(i)=='text']
    c.delete('all');c.begin_frame();draw_panel(c,plan,846,1280);c.end_frame()
    assert len(c.find_withtag('kingdom_information_fragment'))==len(original)
    c.destroy()


def test_defenses_are_at_opposite_ends_and_use_matching_weapon_shapes(ui_root):
    c=tk.Canvas(ui_root);data=information()
    data['units'][-1].update(archer=300,squire=11,knight=2,pikeman=100)
    data['units'][1].update(archer=1,squire=2,knight=300,pikeman=1)
    plan=panel_layout(c,data,navigation(),2560)
    assert plan['sides'][0][0]==18 and plan['sides'][1][1]==2560-18
    assert any(key=='pikeman' and y==14 for key,x,y,size,color in plan['icons'])
    assert any(key=='pike' and y==39 for key,x,y,size,color in plan['icons'])
    assert plan['height']==54
    c.destroy()


def test_right_panel_title_and_both_rows_are_right_aligned(ui_root):
    c=tk.Canvas(ui_root);plan=panel_layout(c,information(),navigation(),1600)
    draw_panel(c,plan,900-plan['height'],1600)
    ids=[i for i in c.find_withtag('kingdom_information') if c.type(i)=='text']
    title=next(i for i in ids if c.itemcget(i,'text')=='右防线')
    assert c.itemcget(title,'anchor')=='e' and c.coords(title)[0]==1575
    for y in (860,885):
        boxes=[c.bbox(i) for i in ids if c.coords(i)[1]==y and c.bbox(i)[0]>800]
        assert max(b[2] for b in boxes)==pytest.approx(1575,abs=2)
    c.destroy()


def test_unassigned_equipment_and_offscreen_counts_are_retained(ui_root):
    data=information();data['equipment']+=( (40,'ninja',7,None), )
    nav=navigation();nav['_footer_remaining']=(9,12)
    c=tk.Canvas(ui_root);plan=panel_layout(c,data,nav,2560)
    text=' '.join(row[2] for row in plan['texts'])
    assert '其他装备' in text and '7' in text and '←9' not in text and '12→' not in text
    assert any(key=='ninja' and y==39 for key,x,y,size,color in plan['icons'])
    c.destroy()


def test_each_supplied_symbol_is_nonempty_and_every_stock_has_its_own_symbol(ui_root):
    fallback=glyph_image('__unknown__',18,'#D5DFD7').tobytes()
    for key in GLYPH_KEYS:
        image=glyph_image(key,18,'#D5DFD7')
        assert image.getbbox(),key
        assert image.tobytes()!=fallback,key
    c=tk.Canvas(ui_root);plan=panel_layout(c,information(),navigation(),1600)
    keys={key for key,x,y,size,color in plan['icons']}
    assert {'camp','bow','hammer','scythe','bread','farmer','catapult','barrel'}<=keys
    assert keys<=set(GLYPH_KEYS)
    c.destroy()


def test_information_disabled_keeps_original_map_canvas_commands(ui_root):
    from map_clock_hud import _draw_navigation
    a=tk.Canvas(ui_root);b=tk.Canvas(ui_root);nav=navigation()
    draw_navigation(a,nav,1280,900,'Microsoft YaHei UI',True,False,information=False,management=information())
    _draw_navigation(b,nav,1280,900,'Microsoft YaHei UI',True,False,information=False)
    def commands(c):
        return tuple((c.type(i),c.coords(i),tuple((key,c.itemcget(i,key))
             for key in ('fill','text','anchor','font') if key in c.itemconfigure(i))) for i in c.find_all())
    assert commands(a)==commands(b)
    a.destroy();b.destroy()


def test_map_disabled_keeps_information_but_folded_map_hides_expanded_footer(ui_root):
    c=tk.Canvas(ui_root);nav=navigation()
    draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',False,False,information=True,management=information())
    assert c.find_withtag('kingdom_information') and not c.find_withtag('minimap')
    c.delete('all')
    draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',True,False,information=True,management=information(),collapsed=True)
    assert not c.find_withtag('kingdom_information')
    c.destroy()


def test_full_old_bar_pipeline_is_kept_with_the_footer(ui_root):
    import json
    from pathlib import Path
    from hud_viewports import viewport_status
    source=json.loads((Path(__file__).resolve().parents[1]/'scratch/session_r42/live_verified.json').read_text(encoding='utf-8'))['status']
    o=m.BossOverlay(ui_root,NS(h_process=0));o.integrity_ok=True;o.information_enabled=True
    o.canvas=RetainedHUDCanvas(ui_root);covered=set()
    try:
        for center in sorted({round(row['x']/15)*15 for row in source['on_screen_citizens']}):
            view=dict(player=1,player_x=center,cam_x=center,cam_w=40.,cam_min_x=center-20.,cam_max_x=center+20.,rect=(0,0,1,1),steed=None)
            frame=viewport_status(source,view);frame['navigation']=navigation();frame['kingdom_information']=information()
            o._draw_hud_frame(frame,1280,900,{},1.,1.,False);covered.update(o.canvas._npc_covered_uids)
            assert visual_signature(frame)
        assert len(covered)==107
    finally:o.canvas.destroy();o.canvas=None;o.close()


@pytest.mark.parametrize('mode',tuple(MAP_MODE_LABELS))
def test_information_never_moves_existing_world_bars(ui_root,mode):
    import json
    from pathlib import Path
    from hud_viewports import viewport_status
    source=json.loads((Path(__file__).resolve().parents[1]/'scratch/session_r42/live_verified.json').read_text(encoding='utf-8'))['status']
    o=m.BossOverlay(ui_root,NS(h_process=0));o.integrity_ok=True;o.minimap_mode=mode
    o.canvas=RetainedHUDCanvas(ui_root)
    try:
        for center in sorted({round(row['x']/15)*15 for row in source['on_screen_citizens']}):
            view=dict(player=1,player_x=center,cam_x=center,cam_w=40.,cam_min_x=center-20.,cam_max_x=center+20.,rect=(0,0,1,1),steed=None)
            frame=viewport_status(source,view);frame['navigation']=navigation();frame['kingdom_information']=information()
            result=[]
            for enabled in (False,True):
                o.information_enabled=enabled;o._tier_preferences={}
                o._draw_hud_frame(copy.deepcopy(frame),1280,900,{},1.,1.,False)
                result.append(tuple((o.canvas.type(i),o.canvas.coords(i)) for i in o.canvas.find_withtag('__hud_world')
                    if o.canvas.itemcget(i,'state')!='hidden'))
            assert result[0]==result[1]
    finally:o.canvas.destroy();o.canvas=None;o.close()


@pytest.mark.parametrize('mode',('panorama','icons'))
@pytest.mark.parametrize('layout',('classic','framed','ground'))
@pytest.mark.parametrize('zoom',(1.,6.))
def test_dense_map_labels_stay_above_the_original_footer_slot(ui_root,mode,layout,zoom):
    nav=navigation();names=('箭塔','城墙','工匠工具铺','王城','流民营','居民屋')
    nav['markers']=tuple((names[i%6],-20.+i*.7,'#A3BFC9') for i in range(48))
    nav['_targets']=tuple((100+i,name,x,200+i) for i,(name,x,color) in enumerate(nav['markers']))
    nav['facility_levels']=tuple((name,x,3) for name,x,color in nav['markers'])
    c=tk.Canvas(ui_root)
    draw_navigation(c,nav,1280,900,m.PIXEL_FONT_FAMILY,True,False,mode=mode,icon_layout=layout,zoom=zoom,
        information=True,management=information())
    footer_top=c._information_panel_bounds[1]
    labels=[c.bbox(i) for i in c.find_withtag('map_landmark_label')]
    assert labels and max(b[3] for b in labels)<footer_top
    assert footer_top==846
    c.destroy()
