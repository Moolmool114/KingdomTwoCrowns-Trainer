"""Exercise the real original HUD coordinator, not a replacement renderer."""
import copy
from types import SimpleNamespace as NS
from unittest.mock import patch
import tkinter as tk

from test_split_hud import m,snapshot
from hud_viewports import viewport_status
from advisor_ui import AdvisorUI


def test_split_coordinator_waits_for_both_real_world_passes_before_deduplicating(ui_root):
    data=snapshot();data['advisor']={}
    rows=tuple(dict(uid=uid,x=x,name='城墙',percent=47,assigned=2)
        for uid,x in ((10,0.),(11,100.),(12,50.)))
    data['advisor'].update(construction=rows,construction_list=rows)
    overlay=m.BossOverlay(ui_root,NS(h_process=1,pid=123,module_base=0,
        get_game_window_rect=lambda:(999,-30000,-30000,1280,901)))
    overlay.integrity_ok=True;overlay.stats_hud_enabled=False
    try:
        with patch.object(m.user32,'IsIconic',return_value=0),patch.object(m.user32,'GetForegroundWindow',return_value=0):
            overlay.update_overlay(copy.deepcopy(data),{})
            top,bottom=(overlay._split_canvases[p] for p in (1,2))
            assert top._construction_visible_uids=={10}
            assert bottom._construction_visible_uids=={11}
            painter=top._construction_list_painter
            shown={r['uid'] for values in painter.rows.values() for r in values}
            assert shown=={12}
            assert {21,22}==set(top._npc_covered_uids)|set(bottom._npc_covered_uids)
            # World-meter off leaves all jobs available in the independent list.
            data['advisor'].pop('construction')
            overlay.update_overlay(copy.deepcopy(data),{})
            assert not top._construction_visible_uids and not bottom._construction_visible_uids
            assert {r['uid'] for values in top._construction_list_painter.rows.values() for r in values}=={10,11,12}
    finally:overlay.close()


def test_new_warning_switch_has_explicit_parent_relationship_and_no_false_standalone_state(ui_root):
    class Owner(AdvisorUI):
        def _load_user_preferences(self):return {}
        def _save_user_preferences(self,prefs):self.prefs=prefs
        def _advisor_wake(self):pass
    owner=Owner();owner.root=ui_root;owner.overlay=NS();owner.init_advisor({})
    owner.advisor_vars['frontline_effect'].set(True);owner.advisor_options_changed('frontline_effect')
    assert owner._advisor_options['frontline'] and owner._advisor_options['frontline_effect']
    owner.advisor_vars['frontline'].set(False);owner.advisor_options_changed('frontline')
    assert not owner._advisor_options['frontline_effect'] and not owner.overlay.advisor_frontline_effect
    assert all(not value for value in owner._advisor_options.values())


def test_actual_hud_facility_option_is_independent_of_old_management_switch(ui_root):
    data=snapshot();data.pop('views');data['advisor']=dict(facility_stock=(
        dict(uid=10,native=20,name='农庄',x=0.,stable=False,count=4,capacity=6),))
    overlay=m.BossOverlay(ui_root,NS(h_process=0));overlay.canvas=m.RetainedHUDCanvas(ui_root)
    overlay.integrity_ok=True;overlay.advisor_facilities=True;overlay.information_enabled=False
    try:
        overlay._draw_hud_frame(copy.deepcopy(data),1280,901,{},1.,1.,False)
        assert overlay.canvas.find_withtag('kingdom_facility_count')
        assert any(t[2]=='4' for t in overlay.canvas._kingdom_footer_layout['texts'])
        assert set(overlay.canvas._npc_covered_uids)=={21}
        overlay.advisor_facilities=False
        overlay._draw_hud_frame(copy.deepcopy(data),1280,901,{},1.,1.,False)
        assert not any(overlay.canvas.itemcget(i,'state')!='hidden'
            for i in overlay.canvas.find_withtag('kingdom_facility_count'))
    finally:overlay.canvas.destroy();overlay.canvas=None;overlay.close()
