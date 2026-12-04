"""Actionable staffing hints wait for a quiet, settled moment; no game access."""
import copy
import pytest
from advisor_model import AdvisorAlerts,enemy_group_caption

def status():
    return dict(_projection_process=(1,2),stats=dict(citizens=1),
        navigation=dict(_scope=(1,2),bounds=(-100,100),player_x=0.,camp_counts=((20,2),),
                        shop_stocks=((1,'bow',0),(2,'hammer',0))))

@pytest.mark.parametrize('threat',('ordinary_on_screen','ordinary_nearby','boss_left','boss_right','breach'))
def test_missing_tools_never_interrupt_battle_and_wait_again_after_danger(threat):
    alerts=AdvisorAlerts();frame=status()
    if threat=='ordinary_on_screen':frame['on_screen_greeds']=[{'x':80.,'name':'贪婪小怪'}]
    elif threat=='ordinary_nearby':frame['navigation']['enemies']=((20.,False),)
    elif threat=='boss_left':frame['bosses_left']=[{'dist':100.,'name':'粉碎者'}]
    elif threat=='boss_right':frame['bosses_right']=[{'dist':100.,'name':'粉碎者'}]
    else:frame['breach']={'side':'左侧'}
    for now in (0,5,8,20):assert not alerts.update(frame,{'daytime':True},{'staff':True},now)
    quiet=status()
    assert not alerts.update(quiet,{'daytime':True},{'staff':True},21)
    assert not alerts.update(quiet,{'daytime':True},{'staff':True},23)
    result=alerts.update(quiet,{'daytime':True},{'staff':True},25)
    assert len(result)==2 and all('库存为空' in text for text in result)

def test_distant_offscreen_ordinary_enemy_does_not_block_daytime_advice():
    alerts=AdvisorAlerts();frame=status();frame['navigation']['enemies']=((80.,False),)
    alerts.update(frame,{'daytime':True},{'staff':True},0)
    assert len(alerts.update(frame,{'daytime':True},{'staff':True},8))==2

@pytest.mark.parametrize('stocks', ((),((1,'bow',None),(2,'hammer',None)),((1,'bow',3),(2,'hammer',2))))
def test_unknown_absent_or_sufficient_shop_stock_does_not_become_empty(stocks):
    alerts=AdvisorAlerts();frame=status();frame['navigation']['shop_stocks']=stocks
    for now in (0,8,20):assert not alerts.update(frame,{'daytime':True},{'staff':True},now)

def test_no_idle_citizen_or_recent_recruit_means_no_tool_popup_even_at_camp():
    alerts=AdvisorAlerts();frame=status();frame['stats']['citizens']=0
    for now in (0,8,20):assert not alerts.update(frame,{'daytime':True},{'staff':True},now)

def test_unknown_future_enemy_keeps_numeric_identity_in_composition_text():
    caption=enemy_group_caption((4,4,7,19,19))
    assert '飞行幽魂 2' in caption and '偷冠狂徒 1' in caption and '未知魔物 #19 2' in caption
