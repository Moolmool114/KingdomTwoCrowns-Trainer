"""Switch labels describe what ON means, including inverted native flags."""
from workshop_commands import DLC_COMMANDS

SWITCH_LABELS = {
    'DIR_ENDLESS_NIGHT': '永夜残酷防御',
    'TIME_TOGGLE_PAUSE': '暂停游戏',
    'DIR_TIMESCALE_ZERO': '冻结游戏时间',
    'DIR_DAY_NIGHT_TOGGLE': '暂停昼夜轮转',
    'VIS_BRIGHT_FOREST': '森林照明',
    'VIS_DISABLE_FOG': '驱散环境云雾',
    'VIS_HIGHLIGHTS': '投币目标高亮',
    'VIS_COINBAG_TOGGLE': '显示钱袋',
    'VIS_DAY_COUNTER_TOGGLE': '显示天数横幅',
    'RULE_SPAWNING_TOGGLE': '停止魔物刷新',
    'RULE_AUTO_DROP_COINS': '自动撒币',
    'RULE_TAXES_TOGGLE': '金币税收',
    'WALL_INVULNERABLE': '城墙无敌',
    'DECAY_TOGGLE_OFF': '关闭离岛衰败',
    'CAM_UNLOCK_FREE': '自由镜头',
    'CAM_MERGE_CAMS': '合并双人镜头',
    'SYS_SHOW_FPS': '实时游戏帧率',
    'BUILD_ALL_AUTO': '原生全部自动建造（无需工匠）',
    'BUILD_PRESERVE_FOREST': '保留树木建造',
}
# TypeInfo RVA, static byte offset, invert, expected class, expected field.
STATIC_SWITCHES = {
    'BUILD_ALL_AUTO': (0x3FF5720, 0, False, 'ConstructionBuildingComponent', '<AllAutoBuild>k__BackingField'),
    'VIS_DISABLE_FOG': (0x3FEF3E8, 0, False, 'CloudController', 'DebugDisableClouds'),
    'VIS_HIGHLIGHTS': (0x3F81A30, 0, True, 'Payable', '<DebugDisableHighlights>k__BackingField'),
    'VIS_COINBAG_TOGGLE': (0x4000548, 0, True, 'CurrencyBag', '<DebugHideCurrencyBag>k__BackingField'),
    'VIS_DAY_COUNTER_TOGGLE': (0x3FDDFD0, 0, True, 'InterfaceOverlay', 'DebugDisable'),
    'RULE_SPAWNING_TOGGLE': (0x3F8D950, 0x14, False, 'Portal', 'DebugDisableSpawns'),
    'RULE_TAXES_TOGGLE': (0x3FF6940, 1, True, 'Wallet', '<DebugDisableTaxes>k__BackingField'),
}
HIGH_RISK_COMMANDS = {
    'TECH_NONE', 'TECH_STONE', 'TECH_IRON', 'UNLOCK_ALL_STATUES',
    'STATUE_ARCHER', 'STATUE_WORKER', 'STATUE_KNIGHT', 'STATUE_FARMER', 'STATUE_PIKE',
    'UNLOCK_ALL_LANDS', 'RULER_MIRIAM', 'RULER_ZANGETSU', 'RULER_GEBEL', 'RULER_ALFRED',
    'DIR_SKIP_DAY', 'DIR_SKIP_HOUR', 'DIR_REWIND_DAY', 'DIR_CLEAR_ALL_TREES', 'DIR_CLEAR_TREES_RADIUS',
    'DIR_GET_ON_BOAT', 'DIR_DESTROY_CLOSEST_PORTAL', 'DIR_DESTROY_ALL_PORTALS',
    'DIR_GOTO_CAVE_AND_BOMB', 'DIR_COMPLETE_TUTORIAL', 'DIR_DESTROY_CAVE_NOW',
    'DIR_DESTROY_NON_CAVE_PORTALS', 'DECAY_APPLY', 'SETTLEMENT_AUTOBUILD', 'BUILD_PRESERVE_FOREST',
    *DLC_COMMANDS,
}
