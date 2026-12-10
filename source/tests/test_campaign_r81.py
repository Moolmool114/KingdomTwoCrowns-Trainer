import tkinter as tk
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from campaign_presentation import BattlePresentation,display_preferences
from campaign_hud import draw_campaign,blessing_hit
from hud_support import RetainedHUDCanvas
from hud_layout import Layout
from campaign_tools_ui import CampaignToolsUI

def accepted(mode):
 p=BattlePresentation();scope=(1,2,3,4)
 p.accept(dict(eligible=True,row={'day':1},serial=1),scope,display_preferences({'battle_mode':mode,'battle_duration':15}),now=1)
 return p,scope

def test_unclicked_button_survives_arbitrary_elapsed_time():
 p,s=accepted('button');assert p.value(s,True,now=999999) and not p.expanded

def test_untouched_automatic_panel_keeps_duration():
 p,s=accepted('panel');assert p.value(s,True,now=15)
 assert p.value(s,True,now=16) is None

@pytest.mark.parametrize('interaction',('toggle','page'))
def test_clicked_panel_or_page_stays_and_new_panel_resets_policy(interaction):
 p,s=accepted('panel');token=p.token
 assert p.toggle(token,s,now=2) if interaction=='toggle' else p.page('people',1,3,token,s,now=2)
 assert p.value(s,True,now=999999)
 p.accept(dict(eligible=True,row={'day':2},serial=2),s,display_preferences({'battle_mode':'panel','battle_duration':15}),now=1000000)
 assert not p.pinned and p.value(s,True,now=1000015) is None

@pytest.mark.parametrize('reason',('disable','scene'))
def test_pinned_report_clears_on_explicit_disable_or_scope_change(reason):
 p,s=accepted('button')
 assert p.value(s if reason=='disable' else (9,9),reason!='disable',now=999999) is None

def test_blessing_click_toggles_existing_panel_and_rejects_stale_scope():
 ui=CampaignToolsUI();s=(1,2,3,4);ui._advisor_context=lambda:s
 canvas=NS(_campaign_blessings_hit=(20,90,380,116))
 ui.overlay=NS(hud_enabled=True,canvas=canvas,campaign_blessings=({'name':'工匠祝福'},))
 ui._campaign_sync_hud=Mock();ui._campaign_blessing_expanded=False
 assert not ui.campaign_hud_click(30,100,(9,9))
 assert ui.campaign_hud_click(30,100,s) and ui._campaign_blessing_expanded
 assert ui.campaign_hud_click(30,100,s) and not ui._campaign_blessing_expanded
 ui.overlay.campaign_blessings=()
 assert not ui.campaign_hud_click(30,100,s)
 assert ui._campaign_sync_hud.call_count==2

@pytest.mark.parametrize('width,height,map_height',[(800,600,302),(1280,720,302),(2560,1440,302)])
@pytest.mark.parametrize('language',['zh','en'])
def test_compact_blessings_are_retained_clickable_and_above_map(ui_root,width,height,map_height,language):
 import ui_language
 original=ui_language.current_language();ui_language.set_language(ui_root,language)
 c=RetainedHUDCanvas(ui_root,width=width,height=height);c._hud_layout=Layout()
 rows=tuple(dict(name=n,status='已激活',days=2 if i%2 else None) for i,n in enumerate(('工匠祝福','弓手祝福','骑士祝福','农夫祝福','长矛祝福','沙漏')))
 def draw(expanded):
  c.begin_frame();result=draw_campaign(c,None,rows,width,height,'Microsoft YaHei UI',map_height=map_height,top=92,blessings_expanded=expanded);c.end_frame();return result
 try:
  bounds=draw(False);assert len(bounds)==1
  a,b,r,d=bounds[0];assert d<=height-map_height and d-b<=78
  assert blessing_hit(NS(canvas=c),(a+r)/2,(b+d)/2)
  assert not any(c.itemcget(i,'text')=='祝福与沙漏' for i in c.find_all() if c.type(i)=='text' and c.itemcget(i,'state')!='hidden')
  ids=c.find_all();paints=c._campaign_painter.metrics['paints']
  for _ in range(60):draw(False)
  assert c.find_all()==ids and c._campaign_painter.metrics['paints']==paints
  for i in ids:
   if c.type(i)=='text' and c.itemcget(i,'state')!='hidden':
    box=c.bbox(i);assert a<=box[0] and box[2]<=r and b<=box[1] and box[3]<=d,(c.itemcget(i,'text'),box,bounds)
  full=draw(True);assert full[0][3]-full[0][1]>d-b
  assert blessing_hit(NS(canvas=c),full[0][0]+10,full[0][1]+10)
  c.begin_frame();draw_campaign(c,None,(),width,height,'Microsoft YaHei UI');c.end_frame()
  assert c._campaign_blessings_hit is None
 finally:c.destroy();ui_language.set_language(ui_root,original)
