from types import SimpleNamespace
import struct

import pytest

import entity_hud
from advisor_model import enemy_group_caption
from entity_catalog import component_role, enemy_name
from hud_palette import stat_items
from kingdom_info import equipment_role, visible_roles
from map_site_catalog import resolve_site
from wall_status import read_wall_fields,read_wall_hp,wall_maximum


def test_pharaoh_javelin_uses_its_own_role_and_shop():
    assert component_role(('Character', 'JavelinThrower')) == 'javelin_thrower'
    assert component_role(('Pikeman',)) == 'pikeman'
    assert any('[投矛手] 2' == label for label, _ in stat_items({'javelin_throwers': 2}))
    assert 'javelin_thrower' not in visible_roles({})
    stocks = [(4.0, equipment_role('ShopJavelin_egypt(Clone)'), 1, 1)]
    assert 'javelin_thrower' in visible_roles({'equipment': stocks})
    assert 'pikeman' not in visible_roles({'equipment': stocks})
    assert resolve_site('PayableShop', 'ShopJavelin_egypt(Clone)')[:2] == ('投矛铺', '兵器铺')


def test_pharaoh_lurker_uses_its_actual_role_in_map_labels(monkeypatch):
    # The live 2.4.7 Pharaoh preset can publish EnemyType zero for both classes.
    records = [dict(obj=index,native=index+10,kind=0,name=name,boss=False,damage=index)
               for index,name in enumerate(('Troll','Lurker'),1)]
    reader = SimpleNamespace(_get_workshop_runtime=lambda:None,get_transform_x=lambda obj:float(obj))
    monkeypatch.setattr(entity_hud,'enemy_snapshot',lambda *_:dict(scope=(),time=1.,records=records))
    monkeypatch.setattr(entity_hud,'damage_info',lambda *_:True)
    typed=[]

    assert entity_hud.map_enemy_positions(reader,0,0,(-5,5),type_rows=typed)==((1.,False),(2.,False))
    assert typed==[(1.,False,0),(2.,False,14)]
    assert enemy_name(typed[1][2])==enemy_name(0,('Lurker',))=='潜伏者'
    assert enemy_group_caption([row[2] for row in typed])=='潜伏者 1 / 贪婪小怪 1'


@pytest.mark.parametrize('damage_offset,flag_offset',((0x78,0xA0),(0x80,0xA8)))
def test_wall_durability_and_destruction_follow_the_current_wall_type(damage_offset,flag_offset):
    wall,klass,damage=0x15000,0x25000,0x35000
    fields={'bonusHitPointsMultiplier':0x48,'level':0x50,
            '_damageable':damage_offset,'destructionHandled':flag_offset}
    payload=bytearray(flag_offset+1)
    struct.pack_into('<f',payload,0x48,1.5)
    struct.pack_into('<i',payload,0x50,2)
    struct.pack_into('<Q',payload,damage_offset,damage)
    if damage_offset==0x80:struct.pack_into('<Q',payload,0x78,0x45000)
    health=bytearray(0x108)
    struct.pack_into('<B',health,0x58,1)
    struct.pack_into('<i',health,0x5c,50)
    struct.pack_into('<i',health,0x104,46)

    def read(address,length):
        if wall<=address<wall+len(payload):return bytes(payload[address-wall:address-wall+length])
        if damage<=address<damage+len(health):return bytes(health[address-damage:address-damage+length])
        return None

    reader=SimpleNamespace(_wall_hud_layouts={},read_mem=read,
        _get_workshop_runtime=lambda:SimpleNamespace(fields=lambda _:fields))
    assert read_wall_fields(reader,wall,klass)==(1.5,2,damage,False)
    assert read_wall_hp(reader,damage)==(46,50)
    assert wall_maximum(46,50,1.5,True,50)==75
    struct.pack_into('<i',health,0x104,25)
    assert read_wall_hp(reader,damage)==(25,50)
    payload[flag_offset]=1
    assert read_wall_fields(reader,wall,klass)==(1.5,2,damage,True)


def test_story_boss_roster_requires_matching_scene_and_combat_phase(monkeypatch):
    managers, kingdom, game, tracker, player = 1000, 2000, 3000, 4000, 5000
    klass, name, statics, registry = 6000, 7000, 8000, 9000
    persistent, persistent_native, actor, actor_native, go, fsm = 11000, 12000, 13000, 14000, 15000, 16000
    module = 0x180000000
    pointers = {
        managers + 0x80: game, kingdom + 0x80: player, game + 0xB8: tracker,
        module + 0x3FE1440: klass, klass + 0x10: name, klass + 0xB8: statics,
        statics + 0x48: registry, persistent + 0x10: persistent_native,
        persistent_native + 0x20: go, actor + 0x10: actor_native, actor_native + 0x20: go,
        go + 0x50: 17000, actor + 0x118: fsm, fsm + 0x18: actor,
    }
    integers = {tracker + 0x40: 6, tracker + 0x44: 0, game + 0x78: 1, fsm + 0x10: 0}
    memory = {name: b'IslandSaveData\0', 17000: b'BataBull', go + 0x47: b'\x01'}
    scenes = {actor: 77, player: 77}
    reader = SimpleNamespace(module_base=module, read_ptr=lambda address: pointers.get(address, 0),
                             read_int=lambda address: integers.get(address, 0),
                             read_mem=lambda address, size: memory.get(address, b'')[:size])
    runtime = SimpleNamespace(class_name=lambda obj: 'BataBull', fields=lambda obj: {'_fsm': 0x118})
    monkeypatch.setattr(entity_hud, 'hashset_items', lambda read, address: (persistent,) if address == registry else ())
    monkeypatch.setattr(entity_hud, 'native_site', lambda read, obj: (go, scenes[obj], '', b''))
    monkeypatch.setattr(entity_hud, 'attached_components', lambda read, rt, obj: {'BataBull': actor})
    roster = entity_hud.StoryBossRoster()

    assert roster.read(reader, runtime, ('scene1',), managers, kingdom, 1.0) == ()
    integers[fsm + 0x10] = 1
    assert roster.read(reader, runtime, ('scene1',), managers, kingdom, 1.05) == (actor,)
    integers[fsm + 0x10] = 2
    assert roster.read(reader, runtime, ('scene1',), managers, kingdom, 1.1) == (actor,)
    integers[fsm + 0x10] = 3
    assert roster.read(reader, runtime, ('scene1',), managers, kingdom, 1.15) == ()
    integers[fsm + 0x10] = 2
    memory[go + 0x47] = b'\x00'
    assert roster.read(reader, runtime, ('scene1',), managers, kingdom, 1.2) == ()
    memory[go + 0x47] = b'\x01'
    scenes[actor] = 78
    assert roster.read(reader, runtime, ('scene2',), managers, kingdom, 1.3) == ()
