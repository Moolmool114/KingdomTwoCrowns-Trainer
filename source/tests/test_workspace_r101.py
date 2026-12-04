"""Desktop layout data contracts; no windows, process attachment or real saves."""
from copy import deepcopy
import random

from crownwatch_ui.workspace_model import clean, History, MAX_HISTORY, move_block, move_item, plan


PAGES={'general':('speed','ruler','hud','defense'),'campaign':('companions','voyage')}
GROUPS={'general/ruler':('god_mode','infinite_stamina','citizens_invulnerable')}


def test_known_controls_survive_old_foreign_and_duplicate_configurations():
    raw={'schema':1,'pages':{'general':{'columns':True,'blocks':[
        dict(id='ruler',span=1,lane=1),dict(id='ruler'),dict(id='removed')]*100}},
         'groups':{'general/ruler':['infinite_stamina','removed','infinite_stamina']},'command':'ignored'}
    value=clean(raw,PAGES,GROUPS)
    assert value['pages']['general']['columns']==1
    assert [row['id'] for row in value['pages']['general']['blocks']]==['ruler','speed','hud','defense']
    assert value['groups']['general/ruler']==['infinite_stamina','god_mode','citizens_invulnerable']
    assert 'command' not in value
    assert clean(value,PAGES,GROUPS)==value


def test_reset_recreates_current_default_without_keeping_function_state():
    for raw in (None,False,[],{'schema':999},{'schema':1,'pages':[],'groups':True}):
        value=clean(raw,PAGES,GROUPS)
        assert [row['id'] for row in value['pages']['general']['blocks']]==list(PAGES['general'])
        assert set(value)=={'schema','pages','groups'}
        assert value['groups']['general/ruler']==list(GROUPS['general/ruler'])


def test_drop_on_self_keeps_order_and_lane_can_change():
    value=clean(None,PAGES,GROUPS)
    order=deepcopy(value['pages']['general']['blocks'])
    move_block(value,'general','ruler','ruler',1)
    assert [row['id'] for row in value['pages']['general']['blocks']]==[row['id'] for row in order]
    assert value['pages']['general']['blocks'][1]['lane']==1
    move_item(value,'general/ruler','god_mode','god_mode')
    assert value['groups']['general/ruler']==list(GROUPS['general/ruler'])


def test_full_width_block_follows_both_lanes_and_narrow_window_stacks():
    rows=[dict(id='left',lane=0,span=1),dict(id='right',lane=1,span=1),dict(id='full',lane=0,span=2)]
    positions,height,columns=plan(rows,1200,2,dict(left=180,right=500,full=200))
    assert columns==2 and positions['left'][1]==positions['right'][1]==0
    assert positions['full'][1]>=506 and positions['full'][2]==1200
    narrow,height,columns=plan(rows,700,2,dict(left=180,right=500,full=200))
    assert columns==1 and all(row[0]==0 and row[2]==700 for row in narrow.values())
    assert narrow['right'][1]>=narrow['left'][1]+180


def test_random_dimensions_never_overlap_or_omit_blocks():
    rng=random.Random(101)
    for _ in range(500):
        rows=[dict(id=str(i),lane=rng.randrange(2),span=rng.randrange(1,3)) for i in range(rng.randrange(1,23))]
        heights={row['id']:rng.randrange(1,4000) for row in rows}
        width=rng.randrange(300,2600)
        positions,extent,columns=plan(rows,width,rng.randrange(1,3),heights)
        assert set(positions)==set(heights) and extent>0
        rectangles=list(positions.values())
        for index,(x,y,w,h) in enumerate(rectangles):
            assert 0<=x<x+w<=width and y+h<=extent
            for a,b,c,d in rectangles[index+1:]:
                assert not(x<a+c and x+w>a and y<b+d and y+h>b)


def test_history_is_bounded_and_drafts_never_alias_the_live_layout():
    original=clean(None,PAGES,GROUPS)
    history=History(original)
    for i in range(100):
        value=deepcopy(history.value)
        value['pages']['general']['columns']=1+i%2
        history.push(value)
        value['pages']['general']['columns']=7
        assert history.value['pages']['general']['columns'] in (1,2)
    assert len(history.undo)<=MAX_HISTORY
    assert original==clean(None,PAGES,GROUPS)
    final=deepcopy(history.value)
    history.back();history.forward()
    assert history.value==final
