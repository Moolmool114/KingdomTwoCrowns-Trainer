"""Game EnemyType and attached profession components, shared across HUD scans."""
ENEMY_TYPES = {
    0: ('TrollWeak', '贪婪小怪'), 1: ('TrollMedium', '面具贪婪'),
    2: ('ToughTroll', '强壮小怪'), 3: ('Ogre', '投石食人魔'),
    4: ('Squid', '飞行幽魂'), 5: ('Boss', '贪婪巨兽'),
    6: ('KillerBoss', '杀手巨兽'), 7: ('Stealer', '偷冠狂徒'),
    8: ('BossWithStealer', '携盗巨兽'), 9: ('GauntletBoss', '试炼巨兽'),
    10: ('Crusher', '粉碎者'), 11: ('Knight', '变异骑士'),
    12: ('Archer', '变异弓手'), 13: ('Object', '贪婪造物'), 14: ('Lurker', '潜伏者'),
}
ENEMY_COMPONENT_NAMES = {
    'GreedArcher': '变异弓手', 'GreedKnight': '变异骑士',
    'GreedGolem': '贪婪魔像', 'GreedBunny': '贪婪兔',
    'GreedQueen': '贪婪女王', 'GreedTurret': '贪婪炮塔',
    'GreedWall': '贪婪城墙', 'Enemy': None,
    'Boar': '野猪', 'Crab': '巨蟹',
    'GreedGemTrader': '贪婪宝石商人', 'GreedBuybackTrader': '贪婪赎回商人',
    'Lurker': '潜伏者', 'AnubisWarriorEnemy': '阿努比斯战士',
}
# These are display keys for independent encounter actors, never EnemyType values.
MAP_STORY_TYPES = {
    'AnubisWarriorEnemy': (1001, '阿努比斯战士'),
    'BataBull': (1002, '巴塔公牛'),
    'Apesh': (1003, '阿佩什'),
}
MAP_STORY_LABELS = dict(MAP_STORY_TYPES.values())
MAP_COMPONENT_TYPES = {
    'Lurker': 14, 'GreedArcher': 12, 'GreedKnight': 11, 'Squid': 4, 'Crusher': 10,
    'CrownStealer': 7,
    'AnubisWarriorEnemy': MAP_STORY_TYPES['AnubisWarriorEnemy'][0],
    'BataBull': MAP_STORY_TYPES['BataBull'][0], 'Apesh': MAP_STORY_TYPES['Apesh'][0],
}
ROLE_COMPONENTS = {
    'Ninja': 'ninja', 'Archer': 'archer', 'Worker': 'worker', 'Farmer': 'farmer',
    'Knight': 'knight', 'Pikeman': 'pikeman', 'Berserker': 'berserker',
    'JavelinThrower': 'javelin_thrower',
    'Beggar': 'beggar', 'Hermit': 'hermit', 'StableKeeper': 'stableKeeper',
    'Banker': 'banker', 'Merchant': 'merchant',
    'GreedArcher': 'greed_archer', 'GreedKnight': 'greed_knight',
    'WarriorGhost': 'warrior_ghost', 'WarriorGhostLeader': 'warrior_ghost_leader',
    'NpcShieldUser': 'shield_user',
}


def component_role(names):
    # Hostile components take precedence during the conversion frame.
    for name in ('GreedKnight', 'GreedArcher', 'WarriorGhostLeader', 'WarriorGhost'):
        if name in names:
            return ROLE_COMPONENTS[name]
    regular=[n for n in names if n!='NpcShieldUser']
    return next((ROLE_COMPONENTS[n] for n in regular if n in ROLE_COMPONENTS),
                'shield_user' if 'NpcShieldUser' in names else 'citizen')


def enemy_name(enemy_type, component_names=()):
    for name in component_names:
        label = ENEMY_COMPONENT_NAMES.get(name)
        if label:
            return label
    # Unknown future types remain visible with a distinct diagnostic label.
    if enemy_type in MAP_STORY_LABELS:
        return MAP_STORY_LABELS[enemy_type]
    return ENEMY_TYPES.get(enemy_type, ('', f'未知魔物 #{enemy_type}'))[1]


def map_enemy_type(enemy_type, component_names):
    """Use the actor's concrete role when the serialized EnemyType is generic."""
    return next((MAP_COMPONENT_TYPES[name] for name in component_names
                 if name in MAP_COMPONENT_TYPES), enemy_type)
