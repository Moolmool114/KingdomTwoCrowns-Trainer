"""One drawn identity/value for each catalogue family, with visibility checks."""
from dataclasses import replace
import re

import pytest

from advisor_model import LOCKS, construction_state
from battle_events import GROUP_LABELS
from battle_report import label as report_label
from building_card_hud import DEFAULT_CARD_OPTIONS
from campaign_hud import draw_campaign
from construction_overlay import draw_construction_lists
from context_hud import ContextCues, active_upgrade_cues
from hud_support import RetainedHUDCanvas
from map_clock_hud import draw_navigation
from map_site_catalog import DIRECT, PATTERNS, STEED, HERMIT, DEITY, resolve_site, site_category
from test_hud_catalogue_r112 import CATALOGUE
from test_hud_coverage_r108 import world_texts
from test_split_hud import overlay, snapshot, canvas_texts, tk_root
from test_upgrade_and_return_r94 import upgrade_case
from ui_language import set_language
from upgrade_hud import UpgradeEligibility


FONT = 'Microsoft YaHei UI'


def visible(canvas, tag):
    return tuple(item for item in canvas.find_withtag(tag)
                 if canvas.itemcget(item, 'state') != 'hidden' and canvas.bbox(item))


def map_case(raw, label):
    # Source, label and hit target passed through the same projection as a real site.
    target = (2010,label,10.25,3020)
    data = dict(bounds=(-80,80),player_x=-22,markers=((label,10.25,raw[2]),),
                _targets=(target,),_scope=(1,2,3,4,5),explored_ranges=((-40,0),))
    return data,target


def sample_name(nodes):
    """Produce a concrete prefab spelling for the catalogue's simple regexes."""
    parts = []
    for opcode,arg in nodes:
        opcode = str(opcode)
        if opcode=='LITERAL':
            parts.append(chr(arg))
        elif opcode=='BRANCH':
            parts.append(sample_name(arg[1][0]))
        elif opcode=='IN':
            kind,value = arg[0]
            parts.append(chr(value) if str(kind)=='LITERAL' else '2')
        elif opcode not in ('AT','MAX_REPEAT'):
            raise AssertionError((opcode,arg))
    return ''.join(parts)


SITE_CASES = [(f'site.native.{kind}',kind,'',None,'坐骑解锁点' if kind=='SteedSpawn' else row[0])
              for kind,row in DIRECT.items()]
SITE_CASES += [(f'site.prefab.{i}','',sample_name(re._parser.parse(pattern.pattern)),None,name)
               for i,(pattern,name,_,_) in enumerate(PATTERNS)]
SITE_CASES += [(f'map.mount.{key}','Steed','',{'steedType':key},name) for key,name in STEED.items()]
SITE_CASES += [(f'map.hermit.{key}','Cabin','',{'hermitType':key},name+'屋') for key,name in HERMIT.items()]
SITE_CASES += [(f'map.deity.{key}','Statue','',{'deity':key},name) for key,name in DEITY.items()]


@pytest.fixture(scope='module')
def map_canvas(ui_root):
    canvas=RetainedHUDCanvas(ui_root,width=980,height=660)
    yield canvas
    canvas.destroy()


@pytest.mark.parametrize('unit_id,kind,raw,fields,name',SITE_CASES,ids=[x[0] for x in SITE_CASES])
def test_map_site_draws_its_name_image_and_hit_target(map_canvas,unit_id,kind,raw,fields,name):
    result=resolve_site(kind,raw,fields)
    assert result and result[0]==name,(unit_id,kind,raw,result)
    c=map_canvas
    data,target=map_case(result,name)

    def paint(**kwargs):
        c.begin_frame()
        draw_navigation(c,data,980,660,FONT,True,False,mode='panorama',**kwargs)
        c.end_frame()

    paint(categories=(site_category(name),))
    labels=visible(c,'map_landmark_label')
    assert len(labels)==1 and c.itemcget(labels[0],'text')==name
    assert any(c.type(item)=='image' for item in visible(c,'map_landmark_icon'))
    assert 0<=c.bbox(labels[0])[0]<c.bbox(labels[0])[2]<=980
    assert any(hit[4]==target and hit[5]==data['_scope'] for hit in c._map_hitboxes)
    paint(fog=True)
    assert not visible(c,'map_landmark_label') and not c._map_hitboxes
    paint(categories=())
    assert not visible(c,'map_landmark_label') and not c._map_hitboxes


@pytest.mark.parametrize('language', ('zh','en'))
def test_all_report_rows_are_reachable_and_readable_in_the_native_panel(ui_root,language):
    counters, roles, supplies = {}, {}, {}
    expected = set()
    for i,unit in enumerate(CATALOGUE['units'],100):
        tokens=unit['id'].split('.')
        if len(tokens)!=3 or tokens[0]!='battle':
            continue
        _,group,key=tokens
        if group=='counter':
            counters[key]=i
            name=report_label(unit['name'],language)
        elif group=='role':
            roles[key]=i
            name=report_label('受击退职',language)+' · '+report_label(unit['name'],language)
        else:
            supplies.setdefault(group,{})[key]=i
            item=unit['name'].split(' · ',1)[1]
            name=report_label(GROUP_LABELS[group],language)+' · '+report_label(item,language)
        suffix=('次' if language=='zh' else ' times') if group=='role' else ''
        expected.add((name,str(i)+suffix))
    report=dict(row=dict(counters=counters,events=dict(supplies,demoted=roles),
                         result='敌群撤退', island=3,day=8,seconds=74),expanded=True,
                token=10,scope=(1,2,3),pages={})
    set_language(ui_root,language)
    c=RetainedHUDCanvas(ui_root,width=940,height=530)
    try:
        def paint(pages):
            c.begin_frame()
            draw_campaign(c,dict(report,pages=pages),(),940,530,FONT,map_height=144,top=66)
            c.end_frame()
            painter=c._campaign_painter
            panel=c._campaign_battle_hit['bounds']
            rows={}
            for key,item in painter.items.items():
                if not isinstance(key,tuple) or len(key)<5 or key[:1]!=('battle_section',) or key[2]!='row':
                    continue
                box=c.bbox(item)
                if c.itemcget(item,'state')=='hidden':
                    continue
                assert box and panel[0]<=box[0]<=box[2]<=panel[2] and panel[1]<=box[1]<=box[3]<=panel[3],(key,box,panel)
                rows.setdefault(key[1:4],[]).append((key[4:],c.itemcget(item,'text')))
            for row in rows.values():
                parts=''.join(text for key,text in sorted(row) if key[0]=='name')
                value=next(text for key,text in row if key==('value',))
                yield parts,value

        actual=set(paint({}))
        limits={hit['section']:hit['limit'] for hit in c._campaign_battle_pages}
        for key,limit in limits.items():
            for page in range(1,limit):
                actual.update(paint({key:page}))
        assert expected<=actual,expected-actual
        c.begin_frame()
        draw_campaign(c,dict(report,expanded=False),(),940,530,FONT,map_height=144,top=66)
        c.end_frame()
        assert c._campaign_battle_hit and not c._campaign_battle_pages
        assert not any(str(value) in canvas_texts(c) for value in counters.values())
    finally:
        c.destroy()
        set_language(ui_root,'zh')


@pytest.mark.parametrize('currency', range(8), ids=[f'payment.{i}' for i in range(8)])
def test_each_native_payment_draws_only_the_missing_slots_in_the_correct_view(overlay,currency):
    data=snapshot()
    slots=tuple((i,99.+i*.30,1.8,99.22+i*.30,2.02) for i in range(6))
    payment=dict(player=2,uid=82,price=6,paid=2,available=1,missing=3,
                 currency=currency,slots=slots,vertical=(0.,10.))
    data['payment_cues']=(payment,)
    overlay.update_overlay(data,{})
    p1,p2=overlay._split_canvases[1],overlay._split_canvases[2]
    assert not visible(p1,'payment_missing_slot')
    assert len(visible(p2,'payment_missing_slot'))==3
    labels=[p2.itemcget(item,'text') for item in visible(p2,'payment_shortfall')]
    assert labels==['×3']
    data['payment_cues']=()
    overlay.update_overlay(data,{})
    assert not visible(p2,'payment_missing_slot') and not visible(p2,'payment_shortfall')


@pytest.mark.parametrize('state,reason,expected', (
    ('ready',21,'12'),('money',2,'× 12'),('tech',7,LOCKS[7]),
    ('hermit',8,LOCKS[8]),('time',1,LOCKS[1]),('region',3,LOCKS[3]),
    ('locked',15,LOCKS[15]),('pending',None,'12'),
),ids=[f'upgrade.{key}' for key in ('ready','money','tech','hermit','time','region','locked','pending')])
def test_each_upgrade_state_draws_its_target_and_detail(overlay,state,reason,expected):
    data=snapshot()
    data['views']=data['views'][:1]
    data['views'][0]['_terrain_band']=(.55,.68)
    data['upgrade_cues']=(dict(uid=910,player=1,x=1.,label='Lv.8',state=state,reason=reason,
                               price=12,currency=1,_title='箭塔'),)
    overlay.update_overlay(data,{})
    c=overlay.canvas
    assert {'Lv.8',expected}<=set(world_texts(c))
    assert visible(c,'building_card_icon')
    overlay.building_card_options=replace(DEFAULT_CARD_OPTIONS,fields=frozenset(('title',)))
    overlay.update_overlay(data,{})
    assert '箭塔' in world_texts(c) and not visible(c,'building_upgrade')


def test_first_upgrade_snapshot_native_payable_and_replacement(overlay,monkeypatch):
    game, status, candidate=upgrade_case()
    monkeypatch.setattr('advisor_reader.locked_query', lambda *args:(False,21))
    eligibility=UpgradeEligibility()
    service=ContextCues()
    rows=eligibility.read(game,game.runtime,status,[(1,game.player,1)],10.)
    facts={'upgrade_cues':rows}
    data=snapshot()
    data['views']=data['views'][:1]
    data['_upgrade_candidates']=(candidate,)
    data['upgrade_cues']=active_upgrade_cues(data,facts,10.,True)
    overlay.update_overlay(data,{})
    assert 'Lv.4' in world_texts(overlay.canvas)
    game.ptr(game.player+0x278,candidate['uid'])
    assert 'building_occlusion' not in service.read(game,status,now=10.2,upgrade=True)
    sampled=service.read(game,status,now=10.2,upgrade=True,hide=True)
    data['building_occlusion']=sampled['building_occlusion']
    data['upgrade_cues']=active_upgrade_cues(data,facts,10.2,False)
    overlay.update_overlay(data,{})
    assert 'Lv.4' in world_texts(overlay.canvas)
    overlay.building_card_options=replace(DEFAULT_CARD_OPTIONS,hide_on_interact=True)
    overlay.update_overlay(data,{})
    assert not visible(overlay.canvas,'building_upgrade')
    game.ptr(game.player+0x278,0)
    data['building_occlusion']=service.read(game,status,now=10.4,upgrade=True,hide=True)['building_occlusion']
    data['upgrade_cues']=active_upgrade_cues(data,facts,10.4,True)
    overlay.update_overlay(data,{})
    assert 'Lv.4' in world_texts(overlay.canvas)
    replaced=dict(candidate,prefab_native=0x2804)
    assert active_upgrade_cues(dict(data,_upgrade_candidates=(replaced,)),facts,10.5,False)==()
    assert active_upgrade_cues(data,facts,14.01,False)==()


@pytest.mark.parametrize('language',('zh','en'))
def test_full_stats_writes_each_counter_inside_its_panel_at_coop_width(overlay,language):
    data=snapshot()
    data['stats']={'archers':100,'workers':103,'farmers':107,'citizens':110,'beggars':114,
                   'ninjas':117,'knights':121,'pikemen':127,'berserkers':131,
                   'banker_held':137,'bank_gold':139,'banker_present':False}
    overlay.hooker.get_game_window_rect=lambda:(999,100,100,960,541)
    set_language(overlay.root,language)
    try:
        overlay.update_overlay(data,{})
        top,bottom=overlay._split_canvases[1],overlay._split_canvases[2]
        panel=top._stats_panel_bottom
        values=[f' {i}' for i in data['stats'].values() if type(i) is int]
        found=set()
        for item in top.find_all():
            if top.type(item)!='text' or top.itemcget(item,'state')=='hidden':
                continue
            text=top.itemcget(item,'text')
            suffix=next((v for v in values if text.endswith(v) and text.startswith('[')),None)
            if suffix or '未生成' in text or 'not spawned' in text.casefold():
                found.add(suffix or 'no banker')
                l,t,r,b=top.bbox(item)
                assert 0<=l<r<=960 and 0<t<b<=panel
        assert found==set(values)|{'no banker'}
        assert not any(str(i) in canvas_texts(bottom) for i in values)
    finally:
        set_language(overlay.root,'zh')


@pytest.mark.parametrize('kind,hp,caption', (
    ('wall',390,'390/500 (78%)'),('base',500,'完好'),
    ('cave',315,'315/500 (63%)'),('portal',95,'95/500 (19%)'),
),ids=('structure.wall','structure.base','structure.cave','structure.portal'))
def test_each_durability_bar_uses_the_actual_value(overlay,kind,hp,caption):
    data=snapshot()
    data['views']=data['views'][:1]
    data['on_screen_structures']=[dict(x=0.,uid=800,name='独立耐久',type=kind,hp=hp,max_hp=500)]
    overlay.update_overlay(data,{})
    assert {'独立耐久',caption}<=set(world_texts(overlay.canvas))
    overlay.structure_bar_enabled=False
    overlay.update_overlay(data,{})
    assert not {'独立耐久',caption}&set(world_texts(overlay.canvas))


@pytest.mark.parametrize('paused,stalled,assigned,labels', (
    (False,False,2,('施工中','工匠 2','排定 1')),
    (True,False,2,('已暂停','工匠 2','排定 1')),
    (False,True,0,('待分配工匠',)),
    (False,True,2,('暂未推进','工匠 2','排定 1')),
    (False,True,None,('暂未推进','工匠未识别')),
),ids=('construction.state.working','construction.state.paused','construction.state.no_workers',
       'construction.state.stalled','construction.state.unknown'))
def test_construction_state_keeps_assignment_distance_and_progress_readable(ui_root,paused,stalled,assigned,labels):
    prior=construction_state(3,8,now=1.)
    progress=construction_state(3,8,prior,now=10. if stalled else 2.,paused=paused,workers=4)
    row=dict(uid=10,name='箭塔',x=-31,assigned=assigned,queued_workers=1,**progress)
    c=RetainedHUDCanvas(ui_root,width=920,height=420)
    try:
        draw_construction_lists(c,(row,),920,420,FONT,player_x=0)
        text=' '.join(canvas_texts(c))
        assert all(label in text for label in (*labels,'38%','31m','箭塔'))
        painter=c._construction_list_painter
        assert set(painter.bounds)=={'左侧'}
        for item in visible(c,painter.TAG):
            if c.type(item)=='text':
                left,top,right,bottom=c.bbox(item)
                rect=painter.bounds['左侧']
                assert rect[0]<=left<=right<=rect[2] and rect[1]<=top<=bottom<=rect[3]
        draw_construction_lists(c,(row,),920,420,FONT,player_x=0,visible_uids=(10,))
        assert not visible(c,painter.TAG)
    finally:
        c.destroy()


