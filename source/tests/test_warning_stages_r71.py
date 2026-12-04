"""Two real-enemy sighting stages; cached inputs, original priorities and GUI."""
import copy
import tkinter as tk

import pytest

from advisor_model import AdvisorAlerts
import advisor_overlay as overlay
import ui_language


def status(enemies=((-200., False), (180., False)), hp=100., scope=(1, 2)):
    return dict(_projection_process=(7, 1), navigation=dict(_scope=scope,
        bounds=(-300., 300.), explored_ranges=((-40., 40.),), enemies=enemies),
        front_walls={'左侧': dict(x=-20., hp=hp, peak_max_hp=100., lvl=3),
                     '右侧': dict(x=20., hp=100., peak_max_hp=100., lvl=3)})


def stable(alerts, data, **options):
    values=dict(frontline=True, **options)
    alerts.update(data, {}, values, now=0.)
    alerts.update(data, {}, values, now=1.)
    return alerts.panels


def test_real_distant_enemies_show_compact_first_sighting_without_claiming_spawn_time():
    data=status(); original=copy.deepcopy(data); alerts=AdvisorAlerts()
    assert alerts.update(data, {}, {'frontline': True}, now=0.) == ()
    assert not alerts.panels
    assert len(alerts.update(data, {}, {'frontline': True}, now=1.)) == 2
    assert all(row['phase']=='early' and row['nearby_count']==0 for row in alerts.panels.values())
    assert alerts.panels['左侧']['distance']==180.
    assert alerts.panels['右侧']['distance']==160.
    assert all('发现敌群' in text and '生成' not in text for text in alerts.latest)
    assert data==original


def test_new_outer_enemy_after_empty_snapshot_appears_without_range_limit():
    alerts=AdvisorAlerts(); stable(alerts, status(enemies=()))
    assert not alerts.panels
    alerts.update(status(enemies=((-299., False),)), {}, {'frontline': True}, 2.)
    assert alerts.panels['左侧']['phase']=='early'
    assert alerts.panels['左侧']['distance']==279.


def test_approach_expand_release_margin_and_retreat_then_disappear():
    alerts=AdvisorAlerts(); stable(alerts, status(enemies=((-60., False),)))
    assert alerts.panels['左侧']['phase']=='early'
    def at(distance, now):
        alerts.update(status(enemies=((-20.-distance, False),)), {}, {'frontline':True}, now)
        return alerts.panels.get('左侧', {}).get('phase')
    assert at(18., 2.)=='urgent'
    assert at(20., 3.)=='urgent'
    assert at(21.1, 4.)=='early'
    assert at(19., 5.)=='early'
    assert at(0., 6.)=='urgent'
    # Creatures behind the wall no longer create an outer attack sighting.
    assert at(-1., 7.) is None
    alerts.update(status(enemies=()), {}, {'frontline':True}, 8.)
    assert not alerts.panels


def test_all_outer_enemies_counted_once_with_near_count_separate():
    alerts=AdvisorAlerts()
    rows=stable(alerts, status(enemies=((-40.,False),(-25.,True),(-20.,False),(0.,False),(50.,False))))
    assert rows['左侧']['enemies']==3 and rows['左侧']['nearby_count']==2
    assert rows['右侧']['enemies']==1 and rows['右侧']['nearby_count']==0
    assert rows['左侧']['phase']=='urgent' and rows['右侧']['phase']=='early'


@pytest.mark.parametrize('change', ('no_enemies', 'dead_wall', 'invalid_wall', 'unknown_identity', 'paused', 'off'))
def test_missing_non_threat_invalid_pause_and_disabled_are_silent(change):
    data=status(); alerts=AdvisorAlerts(); stable(alerts, data)
    options={'frontline':True}; paused=False
    if change=='no_enemies':data['navigation']['enemies']=()
    elif change=='dead_wall':
        for wall in data['front_walls'].values():wall['hp']=0.
    elif change=='invalid_wall':
        for wall in data['front_walls'].values():wall['x']=float('nan')
    elif change=='unknown_identity':data['_advisor_wall_identity']={'左侧':None,'右侧':None}
    elif change=='paused':paused=True
    elif change=='off':options['frontline']=False
    alerts.update(data, {}, options, 2., paused=paused)
    assert not alerts.panels


def test_low_wall_is_full_even_without_enemies_and_construction_keeps_priority():
    alerts=AdvisorAlerts(); data=status(enemies=(), hp=49.)
    assert stable(alerts,data)['左侧']['phase']=='urgent'
    facts={'facilities':({'x':-20.,'construction':{'percent':45}},)}
    alerts.update(data,facts,{'frontline':True},2.)
    assert not alerts.panels


def test_fog_limits_early_information_without_altering_cached_navigation():
    alerts=AdvisorAlerts(); data=status(enemies=((-35.,False),(-100.,False),(180.,False)))
    original=copy.deepcopy(data)
    rows=stable(alerts,data,map_fog=True)
    assert set(rows)=={'左侧'} and rows['左侧']['enemies']==1
    assert data==original
    alerts.update(data,{}, {'frontline':True,'map_fog':False},2.)
    assert rows['左侧']['enemies']==1 and alerts.panels['左侧']['enemies']==2
    assert alerts.panels['右侧']['phase']=='early'


def test_scene_reset_and_disable_require_current_stable_wall_identities():
    alerts=AdvisorAlerts(); stable(alerts,status())
    assert alerts.panels
    data=status(scope=(2,3))
    alerts.update(data,{}, {'frontline':True},2.)
    assert not alerts.panels
    alerts.update(data,{}, {'frontline':True},3.)
    assert alerts.panels
    alerts.update(data,{}, {'frontline':False},4.)
    assert not alerts.panels
    alerts.update(data,{}, {'frontline':True},5.)
    assert not alerts.panels
    alerts.update(data,{}, {'frontline':True},6.)
    assert alerts.panels


def test_visible_fallback_only_uses_already_published_actual_enemy_rows():
    data=status(enemies=()); data['on_screen_greeds']=({'x':-27.},{'x':float('nan')})
    rows=stable(AdvisorAlerts(),data)
    assert set(rows)=={'左侧'} and rows['左侧']['enemies']==1


def rows(phase='early'):
    return {'左侧':dict(hp=100,maximum=100,low=False,enemies=25,distance=180.,phase=phase),
            '右侧':dict(hp=100,maximum=100,low=False,enemies=3,distance=160.,phase=phase)}


def settle(canvas, values, width=1280, height=720):
    overlay.draw_frontline(canvas,values,width,height,'Microsoft YaHei UI')
    painter=canvas._advisor_frontline_painter
    painter.paint(max(painter.entered.values())+1.)
    return painter


@pytest.mark.parametrize('language',('zh','en'))
@pytest.mark.parametrize('width,height',((640,360),(1280,360),(1280,720),(2560,675),(2560,1351)))
def test_compact_geometry_readability_direction_and_shared_occupancy(ui_root,monkeypatch,language,width,height):
    monkeypatch.setattr(ui_language,'_locale',language)
    canvas=tk.Canvas(ui_root,width=width,height=height)
    try:
        painter=settle(canvas,rows(),width,height)
        assert len(canvas.find_all())==18
        occupied=canvas._advisor_frontline_bounds
        assert set(occupied)=={'左侧','右侧'}
        assert occupied['左侧'][2] < occupied['右侧'][0]
        for side in painter.SIDES:
            x0,y0,x1,y1=occupied[side]
            assert y1-y0==52 and 0<=x0<x1<=width and 0<=y0<y1<=height
            for key in ('hp','track','fill'):
                assert canvas.itemcget(painter.items[side,key],'state')=='hidden'
            for key in ('title','threat'):
                box=canvas.bbox(painter.items[side,key])
                assert x0<box[0]<=box[2]<x1 and y0<box[1]<=box[3]<y1
                assert '…' not in canvas.itemcget(painter.items[side,key],'text')
            # Direction is a font-independent triangle safely inside shield.
            shield=canvas.bbox(painter.items[side,'shield'])
            triangle=canvas.bbox(painter.items[side,'direction'])
            assert canvas.type(painter.items[side,'direction'])=='polygon'
            assert shield[0]<triangle[0]<triangle[2]<shield[2]
            assert shield[1]<triangle[1]<triangle[3]<shield[3]
    finally:canvas.destroy()


def test_stage_upgrades_reuse_items_and_only_upgrade_restarts_short_animation(ui_root,monkeypatch):
    canvas=tk.Canvas(ui_root,width=1280,height=720)
    monkeypatch.setattr(canvas,'winfo_ismapped',lambda:True)
    monkeypatch.setattr(overlay.time,'monotonic',lambda:10.)
    try:
        painter=settle(canvas,rows())
        identities=dict(painter.items); entered=dict(painter.entered)
        assert painter.timer is None
        monkeypatch.setattr(overlay.time,'monotonic',lambda:12.)
        values=rows('urgent'); values['左侧']['distance']=5.
        overlay.draw_frontline(canvas,values,1280,720,'Microsoft YaHei UI')
        assert painter.items==identities and all(value==12. for value in painter.entered.values())
        assert painter.timer is not None
        painter.paint(13.)
        monkeypatch.setattr(overlay.time,'monotonic',lambda:13.)
        assert painter.timer is None
        values['左侧']['enemies']=26
        overlay.draw_frontline(canvas,values,1280,720,'Microsoft YaHei UI')
        assert painter.entered!={**entered} and all(value==12. for value in painter.entered.values())
        assert painter.timer is None
        assert all(bounds[3]-bounds[1]==84 for bounds in canvas._advisor_frontline_bounds.values())
        overlay.draw_frontline(canvas,rows(),1280,720,'Microsoft YaHei UI')
        assert all(value==12. for value in painter.entered.values())
        assert painter.items==identities and len(canvas.find_all())==18
    finally:canvas.destroy()


def test_hiding_clears_occupancy_and_timer_and_compact_repeated_calls_are_idle(ui_root,monkeypatch):
    canvas=tk.Canvas(ui_root,width=1280,height=720)
    try:
        painter=settle(canvas,rows())
        calls=[]
        for name in ('coords','itemconfigure','tag_raise','_create'):
            original=getattr(tk.Canvas,name)
            def record(self,*args,_name=name,_original=original,**kwargs):
                if self is canvas:calls.append(_name)
                return _original(self,*args,**kwargs)
            monkeypatch.setattr(tk.Canvas,name,record)
        for _ in range(1000):
            overlay.draw_frontline(canvas,rows(),1280,720,'Microsoft YaHei UI')
        assert not calls and painter.timer is None
        overlay.draw_frontline(canvas,{},1280,720,'Microsoft YaHei UI')
        assert canvas._advisor_frontline_bounds=={} and painter.timer is None
        assert all(canvas.itemcget(item,'state')=='hidden' for item in painter.items.values())
    finally:canvas.destroy()


def test_compact_does_not_redraw_hidden_durability_changes(ui_root,monkeypatch):
    canvas=tk.Canvas(ui_root,width=1280,height=720)
    try:
        values=rows();painter=settle(canvas,values);calls=[]
        moment=max(painter.entered.values())+1.
        monkeypatch.setattr(overlay.time,'monotonic',lambda:moment)
        for name in ('coords','itemconfigure','tag_raise','_create'):
            original=getattr(tk.Canvas,name)
            def record(self,*args,_name=name,_original=original,**kwargs):
                if self is canvas:calls.append(_name)
                return _original(self,*args,**kwargs)
            monkeypatch.setattr(tk.Canvas,name,record)
        values['左侧']['hp']=90
        overlay.draw_frontline(canvas,values,1280,720,'Microsoft YaHei UI')
        assert not calls
    finally:canvas.destroy()


@pytest.mark.parametrize('split',(False,True))
@pytest.mark.parametrize('boss_side,expected_side,x',(
    ('left','右侧',-40.),('right','左侧',140.)))
def test_compact_keeps_actual_original_boss_map_and_npc_coverage(
        ui_root,monkeypatch,split,boss_side,expected_side,x):
    import test_warning_ui_r70 as original
    monkeypatch.setattr(original,'warning_rows',rows)
    original.test_actual_overlay_keeps_same_side_boss_without_duplicate_split_alerts(
        ui_root,split,boss_side,expected_side,x)


@pytest.mark.parametrize('split',(False,True))
def test_compact_hides_with_master_hud_while_other_notice_remains(ui_root,monkeypatch,split):
    import test_warning_ui_r70 as original
    monkeypatch.setattr(original,'warning_rows',rows)
    original.test_master_hud_off_hides_frontline_when_workshop_notice_keeps_overlay_open(ui_root,split)
