"""Pharaoh Lands stages and map landmarks keep their actual scene identity."""
import struct
from types import SimpleNamespace

import pytest

from campaign_reader import CampaignReader
from hud_support import RetainedHUDCanvas
from map_clock_hud import MAP_MODE_LABELS, MapClockSnapshot, draw_navigation
from map_site_catalog import PHARAOH_PREFABS, STEED, pharaoh_prefab, resolve_site, site_category
from pharaoh_campaign import CaveNames, ISLANDS, QUEST_MANAGER, Progress, read_progress
from pixel_map_art import PHARAOH_GLYPHS, landmark_sprite
from test_split_hud import tk_root


def test_javelin_statue_has_its_own_map_name_and_blessing_state(monkeypatch):
    statue,campaign,statuses=0x1000,0x2000,0x3000
    runtime=SimpleNamespace(class_name=lambda _:'CampaignSaveData',
        fields=lambda obj:{'deity':0x30} if obj==statue else {'deityStatuses':0x48})
    bytes_by_address={statue+0x30:struct.pack('<i',6),campaign+0x48:struct.pack('<Q',statuses),
                      statuses+0x20+6*4:struct.pack('<i',2)}
    game=SimpleNamespace(_save_identity_reader=SimpleNamespace(campaign=campaign),
        read_int=lambda _:7,read_mem=lambda address,size:bytes_by_address.get(address,b'')[:size])
    reader=CampaignReader()
    monkeypatch.setattr(reader,'contract',lambda _,name:name=='deity')

    named=resolve_site('Statue','Statue Javelin_Egypt',{'deity':6})
    assert named[0]=='投矛手神像' and site_category(named[0])=='神像与任务'
    assert reader.blessing(game,runtime,{'Statue':statue},named[0],9.)==dict(
        name='投矛手祝福',x=9.,status='已激活',days=None,timed=False)


def test_native_pharaoh_progress_reads_each_quest_and_leaves_unknowns_unknown():
    root, tracker, klass, static, name = 0x1000, 0x2000, 0x3000, 0x4000, 0x5000
    store, entries, quest = 0x6000, 0x7000, 0x8000
    scope = (0, 0, root, 0, 0, 0, 0)
    base = 0x180000000
    pointers = {root + 0xB8: tracker, base + QUEST_MANAGER: klass, klass + 0x10: name,
                klass + 0xB8: static, static + 8: store}
    numbers = {root + 0x78: 3, store + 0x2C: 3, entries + 0x18: 8}
    table = b''.join(struct.pack('<iii4xQ', i, -1, i, quest+i*256) for i in range(12, 19))
    data = {tracker + 0x40: struct.pack('<ii', 6, 0), name: b'QuestManager\0',
            store + 0x18: struct.pack('<Qiiii', entries, 7, -1, 0, 3), entries + 0x20: table}
    classes = {store: 'Dictionary`2'}
    for i in range(12, 19):
        obj = quest+i*256
        classes[obj] = 'QuestStatusData'
        data[obj + 0x10] = struct.pack('<i', 2 if i == 15 else 0)
        data[obj + 0x20] = b'\1' if i == 14 else b'\0'
    game = SimpleNamespace(module_base=base, pid=1,
        fingerprint_report={'compatibility': {'verified': True, 'rule_set': 'game247'}},
        scene_identity=lambda: scope, read_ptr=lambda a: pointers.get(a, 0),
        read_mem=lambda a,n: data.get(a,b'')[:n], read_int=lambda a: numbers.get(a,0),
        _get_workshop_runtime=lambda: SimpleNamespace(class_name=lambda a: classes.get(a,'')))
    result = read_progress(game, scope, now=0)
    assert result.island == 3
    assert result.label(3) == '血月已经来临'
    assert result.label(2) == '已完成'
    assert len(result.quests) == 7
    assert read_progress(game, scope, now=.5) is result
    data.pop(quest+15*256+0x10)
    assert read_progress(game, scope, now=1).label(3) == '进度未知'
    numbers[store+0x2C] = 4
    assert read_progress(game, scope, now=2) is None
    data[tracker+0x40] = struct.pack('<ii', 1, 0)
    assert read_progress(game, scope, now=3) is None


def test_pharaoh_marks_registered_items_and_occupied_plinths():
    obj, native, go = 0x2000, 0x3000, 0x4000
    game = SimpleNamespace(read_ptr=lambda address: native if address == obj+0x10 else 0,
        read_int=lambda address: 12, read_mem=lambda address,size: struct.pack('<Q', 0x5000)[:size])
    metadata = SimpleNamespace(class_name=lambda check: 'SphinxPlinth',
        fields=lambda check: {'_placedCargoData': 0x30})
    reader = MapClockSnapshot(game)
    assert reader.pharaoh_site(metadata,obj,(go,4,'MiddleStatue(Clone)',b''))[1][0] == '斯芬克斯中间底座 · 已放雕像'
    assert reader.pharaoh_site(metadata,obj,(go,4,'MiddleStatuePainted',b'')) is None
    metadata.class_name = lambda check: 'ItemOfPowerReward'
    metadata.fields = lambda check: {'_rewardType':0x20,'_collected':0x34}
    game.read_mem = lambda address,size: b'\x00'
    assert reader.pharaoh_site(metadata,obj,(go,4,'RewardRoot',b''))[1][0] == '孔苏权杖'
    game.read_mem = lambda address,size: b'\x01'
    assert reader.pharaoh_site(metadata,obj,(go,4,'RewardRoot',b'')) is None
    assert pharaoh_prefab('Sobek_Altar_Unraised_v3 (1)(Clone)')[:2] == ('PayableUpgrade','索贝克祭坛遗迹')
    assert site_category('斯芬克斯中间底座 · 已放雕像') == '神像与任务'
    assert site_category('赛特洞穴') == '敌方据点'


def test_pharaoh_map_translates_mount_unlocks_and_plinth_states_in_combined_labels(monkeypatch):
    from ui_language import CJK, tr

    monkeypatch.setattr('ui_language._locale', 'en')
    mounts = [STEED[code] + '解锁点' for code in range(39, 46)]
    assert all(not CJK.search(tr(name)) for name in mounts)
    assert tr('斯芬克斯中间底座 · 已放雕像') == 'Center Sphinx plinth · Idol placed'
    assert tr('斯芬克斯左侧底座 · 空置') == 'Left Sphinx plinth · Empty'
    assert tr('法老战车解锁点 / 鳄鱼解锁点') == "Pharaoh's chariot unlock / Crocodile unlock"


def test_osiris_cave_uses_reward_quest_when_the_live_portal_has_a_generic_name():
    portal, reward, native, go = 0x2000, 0x3000, 0x4000, 0x5000
    pointers = {native + 0x18: 0x6000, 0x6000: reward, reward + 0x10: native}
    game = SimpleNamespace(read_ptr=lambda address: pointers.get(address, 0),
                           read_int=lambda address: 16 if address == reward + 0x20 else 0)
    runtime = SimpleNamespace(class_name=lambda obj: 'CavePortalQuestReward' if obj == reward else 'Portal',
                              fields=lambda obj: {'_quest': 0x20})
    native_site = (go, 4, 'Cliff Portal(Clone)', struct.pack('<I4xQ', 114, native))
    reader = MapClockSnapshot(game)
    assert reader.pharaoh_site(runtime, portal, native_site) == (reward, ('奥西里斯洞穴', '传送门', '#DE8791'))
    game.read_int = lambda address: 15
    assert reader.pharaoh_site(runtime, portal, native_site) is None


def test_set_cave_and_duat_gate_use_distinct_symbols_for_same_normalized_prefab():
    portal, component, native, go = 0x2000, 0x3000, 0x4000, 0x5000
    pointers = {native + 0x18: 0x6000, 0x6000: component, component + 0x10: native}
    game = SimpleNamespace(read_ptr=lambda address: pointers.get(address, 0), read_int=lambda address: 18)
    names = {portal: 'Portal', component: 'CavePortalQuestReward'}
    runtime = SimpleNamespace(class_name=names.get, fields=lambda obj: {'_quest': 0x20})
    reader = MapClockSnapshot(game)
    parts = struct.pack('<I4xQ', 114, native)
    assert reader.pharaoh_site(runtime, portal, (go, 4, 'Set Cliff Portal(Clone)', parts))[1][0] == '赛特洞穴'
    names[component] = 'SetCliffRightDuatGate'
    assert reader.pharaoh_site(runtime, portal, (go, 4, 'Set_Cliff_portal(Clone)', parts)) == (
        component, ('冥界入口', '冥界门', '#D8A8EF'))
    assert site_category('冥界入口') == '神像与任务'


def test_world_cave_shares_the_verified_map_name_until_the_object_is_replaced(monkeypatch):
    import map_site_catalog

    portal, native, component = 0x2000, 0x3000, 0x4000
    pointers = {portal+0x10:native, native+0x18:0x5000, 0x5000:component, component+0x10:native}
    names = {portal:'Portal', component:'SetCliffRightDuatGate'}
    metadata = SimpleNamespace(class_name=names.get, fields=lambda _: {'_quest':0x20})
    game = SimpleNamespace(read_ptr=lambda p:pointers.get(p,0),read_int=lambda _:18,
                           _get_workshop_runtime=lambda:metadata)
    monkeypatch.setattr('pharaoh_campaign.active_island', lambda *_:6)
    observations=[]
    def site(*_):
        observations.append(portal)
        return 0x6000,4,'Set_Cliff_portal(Clone)',struct.pack('<I4xQ',114,native)
    monkeypatch.setattr(map_site_catalog,'native_site',site)
    cave=CaveNames()
    assert cave.name(game,1,portal)==cave.name(game,1,portal)=='冥界入口'
    assert observations==[portal]
    names[component]='CavePortalQuestReward'
    pointers[portal+0x10]=0x7000
    assert cave.name(game,1,portal)=='赛特洞穴'
    assert observations==[portal,portal]


@pytest.mark.parametrize('brand,kind,title', (
    ('Windbreaker0','PayableUpgrade','挡风墙地基'),
    ('Windbreaker_egypt(Clone)','WorkableBuilding','挡风墙'),
    ('Windbreaker_Wreck_egypt','PayableUpgrade','挡风墙废墟'),
))
def test_duat_windbreak_variants_are_named_in_the_map_and_construction_lookup(brand,kind,title,tk_root):
    reader=MapClockSnapshot(SimpleNamespace())
    runtime=SimpleNamespace(class_name=lambda _:kind)
    site=(2000,4,brand,b'')
    assert reader.pharaoh_site(runtime,1000,site)==(1000,(title,'石柱','#F5C86A'))
    assert resolve_site(kind,brand)==(title,'石柱','#F5C86A')
    assert site_category(title)=='神像与任务'
    canvas=RetainedHUDCanvas(tk_root)
    try:
        data={'bounds':(0.,200.),'player_x':50.,'markers':((title,100.,'#F5C86A'),)}
        canvas.begin_frame()
        draw_navigation(canvas,data,1000,800,'Arial',True,False,mode='text',categories=('神像与任务',))
        canvas.end_frame()
        assert any(title in canvas.itemcget(item,'text').replace('\n','') for item in canvas.find_all()
                   if canvas.type(item)=='text' and canvas.itemcget(item,'state')!='hidden')
    finally:
        canvas.destroy()


@pytest.mark.parametrize('name,component,eligible', (
    ('Windbreaker_egypt', 'WorkableBuilding', True),
    ('AnotherWorkableJob', 'WorkableBuilding', False),
    ('Windbreaker_egypt', 'Transform', False),
))
def test_windbreak_upgrade_display_requires_the_actual_construction_component(name, component, eligible):
    from upgrade_hud import building_upgrade

    target, prefab, native, array, native_part, mono, part = range(0x1000, 0x8000, 0x1000)
    pointers = {target+0x10:0x9000, prefab+0x10:native, native+0x20:array, native+0x50:0x8000,
                native_part+0x18:mono, mono:part, part+0x10:native_part}
    fields = {'price':0x20, '_currency':0x28, 'onlyInBuildableRegion':0x158}
    raw = {array:struct.pack('<I4xQ', 114, native_part), 0x8000:name.encode()+b'\0',
           target+0x20:struct.pack('<i',3), target+0x28:struct.pack('<i',0), target+0x158:b'\0'}
    game = SimpleNamespace(read_ptr=lambda address:pointers.get(address,0),
                           read_int=lambda address:int(address == native+0x30),
                           read_mem=lambda address, size:raw.get(address))
    runtime = SimpleNamespace(class_name={target:'PayableUpgrade',prefab:'GameObject',part:component}.get,
                              fields=lambda obj:fields if obj==target else {})
    row = building_upgrade(game,runtime,target,(0,7,'Windbreaker0(Clone)',b''),prefab,(5.,0.),8.)
    if eligible:
        assert row['label']=='挡风墙' and row['price']==3 and row['currency']==0
    else:
        assert row is None


@pytest.mark.parametrize('mode', tuple(MAP_MODE_LABELS))
@pytest.mark.parametrize('width', (760, 1360))
def test_minimap_stage_respects_categories_and_never_covers_the_heading(tk_root, mode, width):
    canvas = RetainedHUDCanvas(tk_root)
    data = {'bounds':(-100.,100.), 'player_x':30., 'pharaoh_progress':(4,(3,False)),
            'markers':(('奥西里斯与伊西斯祭坛',0.,'#F5C86A'),), '_scope':(1,)}
    for categories in (None, ('王国建筑',)):
        canvas.begin_frame()
        draw_navigation(canvas,data,width,900,'Microsoft YaHei UI',True,False,mode,categories=categories)
        canvas.end_frame()
        progress = [i for i in canvas.find_withtag('pharaoh_quest_progress') if canvas.itemcget(i,'state')!='hidden']
        assert bool(progress) == (categories is None)
        if progress:
            title = next(i for i in canvas.find_all() if canvas.type(i) == 'text' and
                canvas.itemcget(i,'text').startswith('岛屿导览'))
            assert canvas.bbox(title)[2] < canvas.bbox(progress[0])[0]
            assert canvas.bbox(progress[0])[2] <= width-49
    canvas.destroy()


def test_story_landmarks_have_named_icons_in_the_original_pack():
    assert len(ISLANDS) == 7 and len(PHARAOH_PREFABS) >= 40
    logos = {landmark_sprite(name, 'pharaoh_lands', (50, 52)).tobytes() for name in PHARAOH_GLYPHS}
    assert len(logos) == len(PHARAOH_GLYPHS)
    assert Progress(0, (None,)*7).label(0) == '进度未知'


def test_javelin_guard_count_uses_native_assignment_and_distinct_hud_symbols():
    from building_card_crew import values
    from campaign_hud import garrison_columns
    from campaign_reader import detail_relations
    from garrison_reader import assigned_target

    obj = 0x7000
    fields = {'_guardSide':0x1C8,'_guardDepth':0x1CC,'_currentFormation':0x1B0}
    data = {obj+0x1C8:struct.pack('<ii', -1, 0),obj+0x1B0:bytes(8)}
    game = SimpleNamespace(read_mem=lambda address,n: data.get(address,b'')[:n])
    runtime = SimpleNamespace(fields=lambda obj: fields, class_name=lambda obj:'JavelinThrower')
    assert assigned_target(game,runtime,obj,'javelin_throwers',{-1:40,1:50}) == 40
    data[obj+0x1C8] = struct.pack('<ii', 1, -1)
    assert assigned_target(game,runtime,obj,'javelin_throwers',{-1:40,1:50}) == 0
    data[obj+0x1C8] = struct.pack('<ii', 1, 0)
    data[obj+0x1B0] = struct.pack('<Q', 0x5000)
    assert assigned_target(game,runtime,obj,'javelin_throwers',{-1:40,1:50}) == 0
    del data[obj+0x1B0]
    assert assigned_target(game,runtime,obj,'javelin_throwers',{-1:40,1:50}) is None
    stats = {'javelin_throwers':3,'near_javelin_throwers':2}
    assert garrison_columns(stats)[1][:3] == ('javelin_throwers','javelin','投矛手')
    assert values(stats)[1] == ('crew_javelin','2/3')
    assert '投矛手  3' in detail_relations({'garrison':stats})[0][1]
    assert garrison_columns({'pikemen':3})[1][0] == 'pikemen'
