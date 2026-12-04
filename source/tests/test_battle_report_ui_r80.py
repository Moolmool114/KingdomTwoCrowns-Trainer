"""Settlement facts, expiry and native Tk retained geometry."""
from types import SimpleNamespace as NS
import tkinter as tk
import pytest

from battle_events import GROUPS
from battle_report import sections,figure
from campaign_hud import draw_campaign,battle_hit
from campaign_presentation import BattlePresentation,display_preferences
from hud_support import RetainedHUDCanvas


def report():
    return dict(island=3,day=48,seconds=143,result='敌群撤退',peak=64,
        counters=dict(enemy_kills=47,infected_kills=2,enemies_burned=19,coins_spent=31,
            bows_bought=2,hammers_bought=1,pikes_bought=3,shields_bought=2,
            citizens_recruited=1,beggars_upgraded=2,dogs_lost=0,crowns_lost=0,petrified=0),
        events=dict(harmed={'archer':5,'worker':2},demoted={'archer':3,'worker':1},
            dead={'worker':1},captured={'hermit':1},damage={'archer':7,'worker':3},
            equipment_dropped={'bow':3,'hammer':1},currency_dropped={'coin':4,'gem':1},
            projectiles={'oil':2,'stone':9,'fire_jar':3,'fire':8},looted={'bow':1,'coin':2}),
        roster=dict(start=dict(archer=42,worker=8,farmer=5,knight=4),
                    end=dict(archer=39,worker=6,farmer=5,knight=4),
                    change=dict(archer=-3,worker=-2,farmer=0,knight=0)),
        walls={'左侧 -82.5':23,'右侧 91.5':76},breaches=['左侧'],
        types={'小魔物':42,'巨兽':2})


def payload(expanded=True):
    return dict(row=report(),expanded=expanded,token=(1,1),scope=(1,2,3,4),pages={})


def test_true_units_keep_death_retirement_drops_purchases_and_consumption_apart():
    data={section['key']:section['rows'] for section in sections(report())}
    assert data.keys()=={'outcome','people','supplies','defence'}
    assert any(row.label=='受击退职 · 弓箭手' and row.value=='3次' for row in data['people'])
    assert any(row.label=='阵亡 · 工匠' and row.value=='1' for row in data['people'])
    assert any(row.label=='兵力 · 弓箭手' and row.value=='42 → 39  (-3)' for row in data['people'])
    assert any(row.label=='投射消耗 · 油桶' and row.value=='2' for row in data['supplies'])
    assert any(row.label=='投射消耗 · 石弹' and row.value=='9' for row in data['supplies'])
    assert any(row.label=='掉落装备 · 弓' and row.value=='3' for row in data['supplies'])
    assert any(row.label=='被夺物资 · 弓' and row.value=='1' for row in data['supplies'])
    assert any(row.label=='补购弓' and row.value=='2' for row in data['supplies'])
    assert not any('损失弓' in row.label for group in data.values() for row in group)


def test_unknown_is_dash_and_verified_empty_events_are_zero():
    unknown={s['key']:s['rows'] for s in sections({})}
    assert all(row.value=='—' for values in unknown.values() for row in values)
    known={s['key']:s['rows'] for s in sections(dict(events={group:{} for group in GROUPS}))}
    assert next(row.value for row in known['people'] if row.label=='阵亡')=='0'
    assert next(row.value for row in known['people'] if row.label=='受击退职')=='0次'
    assert next(row.value for row in known['supplies'] if row.label=='投射消耗')=='0'
    assert figure(True)=='—' and figure(float('nan'))=='—'


def test_page_keeps_expiry_scope_and_expanded_state():
    p=BattlePresentation();scope=(1,2,3,4)
    p.accept(dict(eligible=True,row=report(),serial=1),scope,display_preferences({'battle_mode':'panel','battle_duration':15}),now=10)
    token=p.token;deadline=p.until
    assert p.page('people',1,4,token,scope,now=11)
    assert p.value(scope,True,now=12)['pages']=={'people':1}
    assert p.expanded and p.until==deadline
    assert not p.page('people',1,4,(0,1),scope,now=12)
    assert not p.page('people',1,4,token,(2,),now=12)
    p.accept(dict(eligible=True,row=report(),serial=2),scope,display_preferences({'battle_mode':'panel'}),now=20)
    assert not p.pages


@pytest.mark.parametrize('language',['zh','en'])
@pytest.mark.parametrize('size,map_height',[(800,302),(1280,302),(1920,272)])
def test_all_native_tk_pages_fit_without_ellipsis_or_small_fonts(ui_root,language,size,map_height):
    import ui_language
    previous=ui_language.current_language();ui_language.set_language(ui_root,language)
    w=size;h=600 if size==800 else 720 if size==1280 else 1080
    c=RetainedHUDCanvas(ui_root,width=w,height=h);data=payload()
    try:
        visited=set();pending=[dict()]
        while pending:
            pages=pending.pop();marker=tuple(sorted(pages.items()))
            if marker in visited:continue
            visited.add(marker);data['pages']=pages
            c.begin_frame();draw_campaign(c,data,(),w,h,'Microsoft YaHei UI',map_height=map_height,top=92);c.end_frame()
            box=c._campaign_battle_hit['bounds']
            for item in c.find_withtag('campaign_hud'):
                if c.type(item)=='text' and c.itemcget(item,'state')!='hidden':
                    bounds=c.bbox(item);text=c.itemcget(item,'text')
                    assert '…' not in text and '...' not in text
                    assert bounds[0]>=box[0] and bounds[2]<=box[2],(text,bounds,box)
                    assert bounds[1]>=box[1] and bounds[3]<=box[3],(text,bounds,box)
            for page in c._campaign_battle_pages:
                if page['delta']==1:
                    for n in range(page['limit']):
                        candidate=dict(pages);candidate[page['section']]=n
                        if tuple(sorted(candidate.items())) not in visited:pending.append(candidate)
            # Check each section's pages separately; their geometry is independent.
            if len(visited)>1:pending=[p for p in pending if sum(bool(n) for n in p.values())<=1]
        assert all(abs(font.cget('size'))>=12 for font in c._campaign_fonts.values())
    finally:c.destroy();ui_language.set_language(ui_root,previous)


def test_page_hit_precedes_fold_and_split_coordinates(ui_root):
    c=RetainedHUDCanvas(ui_root);c._viewport_geometry=(0,540,1280,540)
    c.begin_frame();draw_campaign(c,payload(),(),1280,540,'Microsoft YaHei UI',map_height=180,top=48);c.end_frame()
    page=c._campaign_battle_pages[0];a,b,r,d=page['bounds']
    hit=battle_hit(NS(canvas=None,_split_canvases={1:c}),(a+r)/2,(b+d)/2+540)
    assert hit['action']=='page' and hit['section']==page['section']
    c.destroy()


def test_retained_report_has_zero_idle_mutations_and_keeps_original_npc(ui_root):
    c=RetainedHUDCanvas(ui_root);data=payload()
    for i in range(80):
        c.begin_frame();old=c.create_text(20,20,text='original NPC',tags='original_npc')
        draw_campaign(c,data,(),1920,1080,'Microsoft YaHei UI',map_height=272);c.end_frame()
        assert c.itemcget(old,'state')=='normal'
    assert c._campaign_painter.metrics['paints']==1
    assert len(c._campaign_painter.items)<110
    c.destroy()
