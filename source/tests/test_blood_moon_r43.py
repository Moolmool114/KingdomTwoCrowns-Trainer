"""Configured calendars, real state priority and bounded background read cost."""
from unittest.mock import patch
import pytest
from blood_moon import BloodMoonSnapshot,next_blood_day
from test_npc_sources_r42 import Memory


@pytest.mark.parametrize('years,day,expected',[
    ([[(3,1,2)]],1,3),([[(3,1,2)]],3,3),([[(3,1,2)]],4,9),
    ([[(3,1,2)],[(4,2,1)]],4,10),([[(3,1,2)],[(4,2,1)]],10,10),
    ([[(3,1,2)],[(4,2,1)]],12,17),([[(3,1,2)],[(4,2,1)]],20,24),
    ([[(5,0,2)]],30,None),([[(0,1,0)]],1,2),([],2,None),
    ([[(1,1,1)]],1,4),([[(1,2,1)]],2,2),
])
def test_calendar_follows_each_configured_cycle_and_repeats_only_the_final_year(years,day,expected):
    assert next_blood_day(years,day)==expected


def calendar_memory():
    g=Memory();g.kinds[g.managers]='Managers'
    g.schemas['Managers']={'director':0x30,'enemies':0x38}
    d=g.alloc('Director');enemy=g.alloc('EnemyManager');g.ptr(g.managers+0x30,d);g.ptr(g.managers+0x38,enemy)
    g.schemas['Director']={'_startDay':0xA0,'_islandDays':0xA8,'_networkDaysInReign':0xB4,
        '_currentLevelConfig':0xD0,'_usingAlternateLandData':0xD8,'forceDay':0x180}
    g.schemas['EnemyManager']={'<isRedMoon>k__BackingField':0x128,'isEndlessNight':0x11C}
    config=g.alloc('LevelConfig');g.ptr(d+0xD0,config)
    g.schemas['LevelConfig']={'landCycleData':0x70,'alternateLandCycleData':0x78}
    g.schemas['LandData']={'yearData':0x18};g.schemas['YearData']={'summerData':0x10}
    g.schemas['SeasonData']={'cycleData':0x20};g.schemas['CycleData']={'numRegularDays':0x18,'numBossDays':0x1C,'numRecoveryDays':0x20}
    def land(regular,boss,recovery):
        c=g.alloc('CycleData');g.integer(c+0x18,regular);g.integer(c+0x1C,boss);g.integer(c+0x20,recovery)
        s=g.alloc('SeasonData');g.ptr(s+0x20,g.listing([c]));y=g.alloc('YearData');g.ptr(y+0x10,s)
        l=g.alloc('LandData');g.ptr(l+0x18,g.listing([y]));return l,c
    normal,cycle=land(3,1,2);alternate,_=land(6,1,1)
    g.ptr(config+0x70,normal);g.ptr(config+0x78,alternate);g.integer(d+0xA0,1)
    return g,d,enemy,cycle


def test_actual_alternate_calendar_network_day_red_moon_and_endless_night_have_correct_priority():
    g,d,enemy,_=calendar_memory();s=BloodMoonSnapshot(g);r=g.runtime
    def read(t):
        with patch('blood_moon.time.monotonic',return_value=t):return s.read(r,g.managers,d,('scene',))
    assert read(1)['days']==2
    g.put(d+0xD8,b'\1');assert read(3)['days']==5
    g.integer(d+0xB4,6);assert read(5)['text']=='今夜血月'
    g.put(enemy+0x128,b'\1');assert read(7)=={'text':'血月中','urgent':True}
    g.put(enemy+0x128,b'\0');g.put(enemy+0x11C,b'\1');assert read(9)['text']=='永夜'
    g.put(enemy+0x11C,b'\0');g.integer(d+0x180,4);assert read(11) is None


def test_unknown_or_malformed_calendar_never_invents_a_blood_moon_date():
    g,d,enemy,cycle=calendar_memory();g.kinds[cycle]='UnknownDlcCycle'
    assert BloodMoonSnapshot(g).read(g.runtime,g.managers,d,('scene',)) is None
    g.put(enemy+0x128,b'\1')
    assert BloodMoonSnapshot(g).read(g.runtime,g.managers,d,('scene',))['text']=='血月中'


def test_calendar_is_not_rescanned_at_render_rate_and_scene_changes_invalidate_it():
    g,d,_,_=calendar_memory();s=BloodMoonSnapshot(g)
    with patch('blood_moon.time.monotonic',return_value=10):
        first=s.read(g.runtime,g.managers,d,('scene',));reads=g.reads
        for _ in range(180):assert s.read(g.runtime,g.managers,d,('scene',))==first
        assert g.reads==reads
    with patch('blood_moon.time.monotonic',return_value=11.1):
        s.read(g.runtime,g.managers,d,('scene',));assert g.reads-reads<40
        reads=g.reads;s.read(g.runtime,g.managers,d,('new_scene',));assert g.reads>reads
