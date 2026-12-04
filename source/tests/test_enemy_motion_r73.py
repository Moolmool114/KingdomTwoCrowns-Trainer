"""R73 actual coordinates, retreat evidence and event lifecycle."""
from types import SimpleNamespace as NS
import copy

import entity_hud as hud
from enemy_movement import EnemyMovement
from advisor_model import AdvisorAlerts
from test_warning_stages_r71 import status


def sample(at,xs,retreat=False,wave=1,scope=(7,1)):
    return dict(scope=scope,time=at,rows=tuple(dict(uid=i+1,native=100+i,x=x,
        retreat=retreat,kind=0,boss=False,wave=wave) for i,x in enumerate(xs)))


def test_actual_coordinate_wins_even_if_estimate_is_far_front(monkeypatch):
    row=dict(obj=1,native=2,estimate=-100.,boss=False,kind=0,damage=3)
    snapshot=dict(scope=(4,5),time=1.,records=[row])
    reader=NS(_get_workshop_runtime=lambda:None,get_transform_x=lambda _:241.)
    monkeypatch.setattr(hud,'enemy_snapshot',lambda *a:snapshot)
    monkeypatch.setattr(hud,'damage_info',lambda *a:True)
    types=[]
    assert hud.map_enemy_positions(reader,0,0,(-300,300),types)==((241.,False),)
    assert types==[(241.,False,0)]
    assert reader._map_enemy_motion['rows'][0]['x']==241.


def test_inactive_and_unresolved_pool_members_never_create_map_markers(monkeypatch):
    rows=[dict(obj=i,native=i+100,estimate=5.,boss=False,kind=0,damage=i+200) for i in (1,2,3)]
    reader=NS(h_process=1,_get_workshop_runtime=lambda:None,read_ptr=lambda p:({17:101,18:102,19:103}.get(p,p)),
        read_mem=lambda p,n: {101+0x20+0x47:b'\0',102+0x20+0x47:b'\xff'}.get(p,b'\x01'),
        get_transform_x=lambda i:float(i))
    monkeypatch.setattr(hud,'enemy_snapshot',lambda *a:dict(scope=(1,),time=1.,records=rows))
    monkeypatch.setattr(hud,'damage_info',lambda *a:True)
    assert hud.map_enemy_positions(reader,0,0,(-10,10))==((3.,False),)


def test_map_refreshes_actual_position_after_pool_reactivation_in_shared_world_row(monkeypatch):
    row=dict(obj=1,native=100,real_x=15.,estimate=15.,boss=False,kind=0,damage=3,fields={},wave=2)
    reader=NS(h_process=1,_get_workshop_runtime=lambda:None,
        read_ptr=lambda p:{17:100,132:200}.get(p,0),read_mem=lambda *a:b'\x01',
        get_transform_x=lambda _:250.)
    monkeypatch.setattr(hud,'enemy_snapshot',lambda *a:dict(scope=(1,),time=1.,records=[row]))
    monkeypatch.setattr(hud,'damage_info',lambda *a:True)
    assert hud.map_enemy_positions(reader,0,0,(-300,300))==((250.,False),)
    assert row['real_x']==15.  # don't move the world bars to the later map read


def test_wave_reused_during_transform_read_defers_one_sample_instead_of_old_front(monkeypatch):
    row=dict(obj=1,native=100,real_x=15.,estimate=15.,boss=False,kind=0,damage=3,
        fields={'<waveID>k__BackingField':0x64},wave=2)
    reader=NS(h_process=1,_get_workshop_runtime=lambda:None,
        read_ptr=lambda p:{17:100,132:200}.get(p,0),
        read_mem=lambda p,n:b'\x03\0\0\0' if n==4 else b'\x01',get_transform_x=lambda _:250.)
    monkeypatch.setattr(hud,'enemy_snapshot',lambda *a:dict(scope=(1,),time=1.,records=[row]))
    monkeypatch.setattr(hud,'damage_info',lambda *a:True)
    assert not hud.map_enemy_positions(reader,0,0,(-300,300))


def test_reused_pool_identity_new_wave_resets_speed_and_counts_as_emergence():
    m=EnemyMovement();m.update(sample(0,[25.],wave=2),0)
    m.update(sample(.5,[220.],wave=3),.5)
    assert m.births and m.rows[0]['speed'] is None


def test_first_numbered_wave_zero_is_not_silently_excluded():
    m=EnemyMovement();m.update(sample(0,[],wave=0),0)
    m.update(sample(.5,[220.],wave=0),.5)
    assert m.births


def test_low_wall_does_not_consume_the_later_arrival_event():
    a=AdvisorAlerts();s=status(enemies=((-100.,False),),hp=40.)
    for at in (0.,1.):a.update(s,{},dict(frontline=True),at)
    assert a.panels['左侧']['phase']=='urgent' and not a.panels['左侧']['near']
    s['navigation']['enemies']=((-30.,False),)
    a.update(s,{},dict(frontline=True),2.)
    assert a.panels['左侧']['waves'][-1][0]=='red'


def test_collective_outward_motion_both_sides_but_not_stationary_or_inward():
    for outward in (-1,1):
        m=EnemyMovement();m.update(sample(0,[outward*30,outward*35,outward*40]),0)
        m.update(sample(.5,[outward*31,outward*36,outward*41]),.5)
        assert m.side(0,outward)[1]
        m.update(sample(1,[outward*30,outward*35,outward*40]),1)
        assert not m.side(0,outward)[1]
        m.update(sample(1.5,[outward*30,outward*35,outward*40]),1.5)
        assert not m.side(0,outward)[1]


def test_native_retreat_suppresses_first_observed_group_and_preserves_low_wall():
    a=AdvisorAlerts();s=status(enemies=((-30.,False),))
    s['_advisor_enemy_motion']=sample(0,[-30.],True)
    a.update(s,{},dict(frontline=True),0.)
    s['_advisor_enemy_motion']=sample(1,[-31.],True)
    a.update(s,{},dict(frontline=True),1.)
    assert not a.panels
    s['front_walls']['左侧']['hp']=30
    a.update(s,{},dict(frontline=True),1.1)
    assert a.panels['左侧']['low'] and a.panels['左侧']['enemies']==0


def test_motion_scope_gap_teleport_and_stale_sample_do_not_fabricate_retreat():
    m=EnemyMovement();m.update(sample(0,[30]),0)
    m.update(sample(.5,[200]),.5)
    assert not m.side(0,1)[1]
    m.update(sample(1,[201],scope=(8,1)),1)
    assert not m.side(0,1)[1] and not m.births
    m.update(sample(1,[201]),4)
    assert not m.rows


def test_open_existing_wave_is_not_yellow_new_wave_is_and_arrival_red_once():
    a=AdvisorAlerts();s=status(enemies=((-100.,False),))
    for at in (0.,1.):
        s['_advisor_enemy_motion']=sample(at,[-100.]);a.update(s,{},dict(frontline=True),at)
    assert not a.panels['左侧']['waves']
    s['navigation']['enemies']=((-100.,False),(-120.,False))
    s['_advisor_enemy_motion']=sample(2,[-100.,-120.])
    a.update(s,{},dict(frontline=True),2)
    assert a.panels['左侧']['waves'][0][0]=='yellow'
    s['navigation']['enemies']=((-30.,False),)
    s['_advisor_enemy_motion']=sample(3,[-30.])
    a.update(s,{},dict(frontline=True),3)
    events=a.panels['左侧']['waves']
    assert events[-1][0]=='red'
    a.update(s,{},dict(frontline=True),3.1)
    assert a.panels['左侧']['waves']==events
