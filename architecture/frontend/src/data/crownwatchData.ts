export type TabId = "general" | "overlays" | "campaign" | "challenge" | "devtools"
export type RealmId =
  | "medieval"
  | "shogun"
  | "dead_lands"
  | "norse_lands"
  | "call_of_olympus"
  | "pharaoh_lands"
export type DensityMode = "single" | "balanced" | "compact"

export interface RealmTheme {
  id: RealmId
  name: string
  short: string
  accent: string
  glow: string
  skyTop: string
  skyMid: string
  plaqueBg: string
  plaqueBorder: string
  plaqueTitle: string
  dayText: string
  specialistId: "pike_durability" | "ninja_durability" | "berserker_durability"
}

export const APP_META = {
  name: "Crownwatch",
  version: "5.0.0 R174",
  buildId: "webview-game255-20261220-r174",
  productSubtitle: "王国：两位君主 · 多功能辅助工具",
  supportedGame: "Steam 2.5.5 (27502081) · 64 位 Unity IL2CPP",
  author: "如言陌雨",
  authorLine: "作者：如言陌雨 · B站 UID：310615592",
  authorHomeUrl: "https://space.bilibili.com/310615592",
  bilibiliVideoUrl: "https://www.bilibili.com/video/BV1owHx6pEW5/",
  githubUrl: "https://github.com/Moolmool114/KingdomTwoCrowns-Trainer",
  agreementVersion: "2026-11-21.1",
} as const

export const REALMS: Record<RealmId, RealmTheme> = {
  medieval: {
    id: "medieval",
    name: "欧洲经典",
    short: "欧洲经典",
    accent: "#f0b429",
    glow: "rgba(240, 180, 41, 0.16)",
    skyTop: "#151d36",
    skyMid: "#233052",
    plaqueBg: "#221c17",
    plaqueBorder: "#927752",
    plaqueTitle: "#f1d8ab",
    dayText: "欧洲经典 · 第 12 天",
    specialistId: "pike_durability",
  },
  shogun: {
    id: "shogun",
    name: "幕府时代",
    short: "幕府时代",
    accent: "#f68b83",
    glow: "rgba(246, 139, 131, 0.16)",
    skyTop: "#241522",
    skyMid: "#3c2233",
    plaqueBg: "#211f17",
    plaqueBorder: "#95824c",
    plaqueTitle: "#f0d996",
    dayText: "幕府时代 · 第 19 天",
    specialistId: "ninja_durability",
  },
  dead_lands: {
    id: "dead_lands",
    name: "死亡之地",
    short: "死亡之地",
    accent: "#c9a7fb",
    glow: "rgba(201, 167, 251, 0.16)",
    skyTop: "#1a142d",
    skyMid: "#2d2148",
    plaqueBg: "#221d28",
    plaqueBorder: "#806e92",
    plaqueTitle: "#e9c9b6",
    dayText: "死亡之地 · 第 27 天",
    specialistId: "pike_durability",
  },
  norse_lands: {
    id: "norse_lands",
    name: "北欧深处",
    short: "北欧深处",
    accent: "#7ad4f5",
    glow: "rgba(122, 212, 245, 0.16)",
    skyTop: "#0f2233",
    skyMid: "#1b3952",
    plaqueBg: "#1c2628",
    plaqueBorder: "#678d8b",
    plaqueTitle: "#e6d8b0",
    dayText: "北欧深处 · 第 34 天",
    specialistId: "berserker_durability",
  },
  call_of_olympus: {
    id: "call_of_olympus",
    name: "奥林匹斯",
    short: "奥林匹斯",
    accent: "#f0c477",
    glow: "rgba(240, 196, 119, 0.16)",
    skyTop: "#1b1d36",
    skyMid: "#303356",
    plaqueBg: "#222331",
    plaqueBorder: "#8a7eaa",
    plaqueTitle: "#f3d7a5",
    dayText: "奥林匹斯 · 第 41 天",
    specialistId: "pike_durability",
  },
  pharaoh_lands: {
    id: "pharaoh_lands",
    name: "法老之地",
    short: "法老之地",
    accent: "#ebc686",
    glow: "rgba(235, 198, 134, 0.17)",
    skyTop: "#271d14",
    skyMid: "#473422",
    plaqueBg: "#282118",
    plaqueBorder: "#a4864f",
    plaqueTitle: "#f5deaf",
    dayText: "法老之地 · 第 16 天",
    specialistId: "pike_durability",
  },
}

export const TABS: Array<{
  id: TabId
  label: string
  subtitle: string
  introSummary: string
  accent: string
  recommendLabel?: string
  guideModal?: "campaign_guide" | "challenge_guide"
  guideLabel?: string
  sharedHint?: string
}> = [
  {
    id: "general",
    label: "通用与基础辅助",
    subtitle: "核心生存 · 双平滑调速",
    introSummary: "日常操作 · 速度、生存与资源",
    accent: "#60a5fa",
    recommendLabel: "⚡ 通用推荐配置",
  },
  {
    id: "overlays",
    label: "HUD 专区",
    subtitle: "像素 HUD · 岛屿导航 · 轮盘",
    introSummary: "显示、地图与快捷轮盘",
    accent: "#ef6073",
  },
  {
    id: "campaign",
    label: "战役模式专区",
    subtitle: "战役进度 · 伙伴保护 · 航海与科技",
    introSummary: "猎犬与隐士保护 · 资源与防御共用通用功能",
    accent: "#22b07d",
    recommendLabel: "🌟 战役保全一键推荐",
    guideModal: "campaign_guide",
    guideLabel: "📜 战役保全科技指南…",
    sharedHint: "跨岛金币补给、骑士免伤 → 通用页；神像解锁与祝福 → 开发者工坊。",
  },
  {
    id: "challenge",
    label: "挑战岛极限专区",
    subtitle: "5大官方挑战岛 · 伴生物防盗 · 苛刻规则豁免",
    introSummary: "伙伴防盗 · 坐骑技能 · 骷髅岛沙漏",
    accent: "#e5566b",
    recommendLabel: "⚔️ 挑战岛全套一键推荐",
    guideModal: "challenge_guide",
    guideLabel: "🏆 官方5大挑战岛指南…",
    sharedHint: "资源扶持与子民免伤 → 通用页；迷雾开关 → 开发者工坊。小地图随实际岛屿更新。",
  },
  {
    id: "devtools",
    label: "开发者工坊",
    subtitle: "全图瞬移 · 时代神像解锁 · 昼夜导演 · 衰败管控",
    introSummary: "变速、瞬移、时代、神像与环境",
    accent: "#f0b429",
  },
]

export interface SectionSpec {
  id: string
  tab: TabId
  short: string
  title: string
  subtitle: string
  accent: string
  defaultOpen: boolean
  kind?:
    | "speed"
    | "supply"
    | "features"
    | "hud"
    | "intelligence"
    | "navigation"
    | "wheel"
    | "pharaoh"
    | "ws_timecam"
    | "ws_visuals"
    | "ws_arena"
    | "ws_buildings"
    | "ws_teleport"
    | "ws_unlocks"
    | "ws_director"
    | "ws_decay"
    | "ws_olympus"
}

export const SECTIONS: SectionSpec[] = [
  // Tab 1: 通用与基础辅助 (8 sections)
  { id: "speed", tab: "general", short: "速度", title: "移动速度", subtitle: "君主坐骑与友方 NPC", accent: "#38bdf8", defaultOpen: true, kind: "speed" },
  { id: "supply", tab: "general", short: "人口与补给", title: "人口与远程补给", subtitle: "难民 · 招募 · 购买", accent: "#2dd4bf", defaultOpen: true, kind: "supply" },
  { id: "ruler", tab: "general", short: "君主与坐骑", title: "君主与坐骑", subtitle: "生存与技能", accent: "#f0b429", defaultOpen: true, kind: "features" },
  { id: "resources", tab: "general", short: "金币与国库", title: "金币与国库", subtitle: "消费 · 金币 · 宝石", accent: "#f59e0b", defaultOpen: true, kind: "features" },
  { id: "defense", tab: "general", short: "防御与建设", title: "防御工程与极速建设", subtitle: "城墙 · 速建 · 武器", accent: "#22b07d", defaultOpen: true, kind: "features" },
  { id: "environment", tab: "general", short: "环境与战术", title: "环境战术与开发者控制台", subtitle: "昼夜 · 营地", accent: "#a78bfa", defaultOpen: false, kind: "features" },
  { id: "wallet", tab: "general", short: "钱袋与互通", title: "钱袋与国库互通", subtitle: "容量 · 补给", accent: "#f59e0b", defaultOpen: true, kind: "features" },
  { id: "interface", tab: "general", short: "界面与鼠标", title: "界面与鼠标", subtitle: "游戏内指针", accent: "#2dd4bf", defaultOpen: false, kind: "features" },

  // Tab 2: HUD 专区 (4 sections)
  { id: "hud", tab: "overlays", short: "HUD", title: "游戏内像素 HUD", subtitle: "战斗 · 资产 · 建筑信息卡", accent: "#ef6073", defaultOpen: true, kind: "hud" },
  { id: "intelligence", tab: "overlays", short: "岛屿情报", title: "岛屿情报", subtitle: "设施情报  Ctrl+I", accent: "#f59e0b", defaultOpen: true, kind: "intelligence" },
  { id: "navigation", tab: "overlays", short: "地图", title: "岛屿导航", subtitle: "样式 · 图层 · 分类 · 图标", accent: "#3b82f6", defaultOpen: true, kind: "navigation" },
  { id: "wheel", tab: "overlays", short: "轮盘", title: "自定义轮盘", subtitle: "快捷键 · 功能槽位", accent: "#a78bfa", defaultOpen: false, kind: "wheel" },

  // Tab 3: 战役模式专区 (3 sections)
  { id: "pharaoh", tab: "campaign", short: "法老之地", title: "法老之地 · 七岛进度", subtitle: "当前岛屿 · 任务阶段", accent: "#ebc686", defaultOpen: true, kind: "pharaoh" },
  { id: "companions", tab: "campaign", short: "伙伴与保全", title: "核心战役伙伴与贤者科技保全", subtitle: "猎犬 · 隐士", accent: "#2dd4bf", defaultOpen: true, kind: "features" },
  { id: "voyage", tab: "campaign", short: "航海与科技", title: "跨岛航海远征与王权神庙", subtitle: "航行 · 科技", accent: "#38bdf8", defaultOpen: false, kind: "features" },

  // Tab 4: 挑战岛极限专区 (2 sections)
  { id: "mounts", tab: "challenge", short: "伴生物与坐骑", title: "随行伴生物与坐骑保障", subtitle: "防盗 · 特技", accent: "#fb7185", defaultOpen: true, kind: "features" },
  { id: "rules", tab: "challenge", short: "规则豁免", title: "苛刻规则破除与特异机制豁免", subtitle: "骷髅岛", accent: "#f59e0b", defaultOpen: true, kind: "features" },

  // Tab 5: 开发者工坊 (9 sections)
  { id: "timecam", tab: "devtools", short: "变速与机位", title: "游戏变速与机位运镜", subtitle: "流速 · 镜头 · 广角", accent: "#38bdf8", defaultOpen: true, kind: "ws_timecam" },
  { id: "visuals", tab: "devtools", short: "照明与规则", title: "照明透视与规则总闸", subtitle: "视口 · 天数 · 帧率", accent: "#f59e0b", defaultOpen: true, kind: "ws_visuals" },
  { id: "arena", tab: "devtools", short: "斗蛐蛐", title: "斗蛐蛐", subtitle: "生成 · 编组 · 移除", accent: "#f0b429", defaultOpen: false, kind: "ws_arena" },
  { id: "buildings", tab: "devtools", short: "建筑编辑", title: "建筑编辑", subtitle: "等级、耐久与施工", accent: "#f0b429", defaultOpen: false, kind: "ws_buildings" },
  { id: "teleport", tab: "devtools", short: "全图瞬移", title: "全图定点瞬移", subtitle: "基地 · 地标 · DLC", accent: "#3b82f6", defaultOpen: true, kind: "ws_teleport" },
  { id: "unlocks", tab: "devtools", short: "时代与神像", title: "时代与全神像解锁", subtitle: "文明 · 祝福 · 英雄", accent: "#f0b429", defaultOpen: false, kind: "ws_unlocks" },
  { id: "director", tab: "devtools", short: "昼夜与环境", title: "昼夜与环境导演", subtitle: "推进 · 伐木 · 天象", accent: "#22b07d", defaultOpen: false, kind: "ws_director" },
  { id: "decay", tab: "devtools", short: "衰败与防线", title: "衰败与防线管控", subtitle: "建筑 · 驻军 · 衰败", accent: "#8b5cf6", defaultOpen: false, kind: "ws_decay" },
  { id: "olympus", tab: "devtools", short: "奥林匹斯", title: "奥林匹斯的召唤 DLC 专属", subtitle: "木马 · 九头蛇 · 圣山", accent: "#e5566b", defaultOpen: false, kind: "ws_olympus" },
]

export interface FeatureItem {
  id: string
  tab: TabId
  section: string
  name: string
  desc: string
  key?: string
  recommended?: boolean
  deprecated?: boolean
  actionAmount?: number
  actionCurrency?: "coin" | "gem"
  specialistOnly?: "pike_durability" | "ninja_durability" | "berserker_durability"
  linkedId?: string
}

export const SPEED_PRESETS = [1, 1.5, 2, 3, 5, 8, 10, 15, 20] as const
export const CAMP_SPEEDS = [2, 4, 8, 12, 24] as const

export const SUPPLY_TOGGLES: FeatureItem[] = [
  {
    id: "fast_beggars",
    tab: "general",
    section: "supply",
    name: "难民生成加速",
    key: "Ctrl+F5",
    desc: "只缩短营地和居民屋生成间隔；人数上限不变，当前周期可能先走完。",
  },
  {
    id: "archers_no_queue",
    tab: "general",
    section: "supply",
    name: "弓箭手不排队",
    key: "Ctrl+F6",
    desc: "弓箭手集中守墙，关闭恢复原有站位；射速、射程、箭塔及骑士编队不变。",
  },
  {
    id: "worker_courage",
    tab: "general",
    section: "supply",
    name: "工匠不怕怪物",
    key: "Shift+1",
    desc: "工匠遇敌继续作业；伤害与工作速度不变。",
  },
  {
    id: "fast_coins",
    tab: "general",
    section: "supply",
    name: "快速投币 · 4倍",
    key: "Shift+2",
    desc: "连续投币更快，费用与余额规则不变。",
  },
  {
    id: "coins_stay_dry",
    tab: "general",
    section: "supply",
    name: "金币不会掉进水里",
    key: "Shift+3",
    desc: "金币落在地面，避免落水。",
  },
]

export const REMOTE_SUPPLY_ACTIONS = [
  { id: "remote_recruit", label: "F5 招募 1 名", shortLabel: "招募 1 名", key: "F5", burst: "招募 +1" },
  { id: "remote_house", label: "Shift+F5 居民屋招募", shortLabel: "居民屋招募", key: "Shift+F5", burst: "居民屋 +1" },
  { id: "remote_bow", label: "F6 买弓 1 把", shortLabel: "买弓 1 把", key: "F6", burst: "弓 +1" },
  { id: "remote_hammer", label: "Shift+F6 买锤 1 把", shortLabel: "买锤 1 把", key: "Shift+F6", burst: "锤 +1" },
  { id: "remote_scythe", label: "Alt+F6 买农具 1 把", shortLabel: "买农具 1 把", key: "Alt+F6", burst: "农具 +1" },
  { id: "remote_bread", label: "Ctrl+Shift+F6 买面包 1 份", shortLabel: "买面包 1 份", key: "Ctrl+Shift+F6", burst: "面包 +1" },
] as const

export const FEATURES: FeatureItem[] = [
  ...SUPPLY_TOGGLES,
  // 君主与坐骑
  {
    id: "god_mode",
    tab: "general",
    section: "ruler",
    name: "君主绝对无敌 / 皇冠不落",
    key: "F1",
    desc: "免疫一切物理攻击与怪潮围殴，皇冠永不被击落或抢走",
    recommended: true,
  },
  {
    id: "infinite_stamina",
    tab: "general",
    section: "ruler",
    name: "坐骑无限体力 / 疾跑不疲劳",
    key: "F2",
    desc: "取消进食休息冷却，始终保持全速疾驰飞奔状态",
    recommended: true,
  },
  {
    id: "citizens_invulnerable",
    tab: "general",
    section: "ruler",
    name: "王国子民与出征部队免受伤害攻击",
    key: "F4",
    desc: "全岛平民、游侠弓箭手、出征骑士绝对无敌免伤！攻门受击不扣盾、不掉弓、不降级为难民，飞行怪无法掳走",
    recommended: true,
  },
  {
    id: "ruler_no_cooldown",
    tab: "general",
    section: "ruler",
    name: "神器与人物技能免冷却",
    key: "Shift+4",
    desc: "君主神器与人物技能无需等待冷却。",
  },

  // 金币与国库
  {
    id: "free_spend",
    tab: "general",
    section: "resources",
    name: "免费消费建造 / 金币永不减少",
    key: "F3",
    desc: "雇佣难民、升级建筑、工匠砍树、随身大撒币均不扣除金币与宝石",
    recommended: true,
  },
  {
    id: "full_coins",
    tab: "general",
    section: "resources",
    name: "增加金币",
    key: "Ctrl+F7",
    desc: "每次点击给本机君主增加5枚金币；不锁定余额、不持续补给，普通钱袋满时仍可能溢出。",
    actionAmount: 5,
    actionCurrency: "coin",
  },
  {
    id: "full_gems",
    tab: "general",
    section: "resources",
    name: "增加宝石",
    key: "Ctrl+F8",
    desc: "每次点击给本机君主增加1颗宝石；不锁定余额、不持续补给，普通钱袋满时仍可能溢出。",
    actionAmount: 1,
    actionCurrency: "gem",
  },

  // 防御工程与极速建设
  {
    id: "invulnerable_walls",
    tab: "general",
    section: "defense",
    name: "城墙坚不可摧 / 瞬间满血",
    key: "F7",
    desc: "全岛石墙与木墙受怪物攻击不掉血，始终坚挺守护，固若金汤",
    recommended: true,
  },
  {
    id: "super_build",
    tab: "general",
    section: "defense",
    name: "瞬间秒速建造 / 一击砍倒大树",
    key: "F8",
    desc: "建筑建造、升级与修复一锤瞬间满进度(100%秒建)，砍树一斧瞬间秒倒！",
    recommended: true,
  },
  {
    id: "pike_durability",
    tab: "general",
    section: "defense",
    name: "长矛次数不减",
    key: "Shift+8",
    desc: "长矛的剩余使用次数不再减少；不改变士兵血量。",
    specialistOnly: "pike_durability",
  },
  {
    id: "ninja_durability",
    tab: "general",
    section: "defense",
    name: "忍者耐久不减",
    key: "Shift+8",
    desc: "忍者受击时不消耗耐久。",
    specialistOnly: "ninja_durability",
  },
  {
    id: "berserker_durability",
    tab: "general",
    section: "defense",
    name: "狂战士耐久不减",
    key: "Shift+8",
    desc: "狂战士受击时不消耗耐久。",
    specialistOnly: "berserker_durability",
  },
  {
    id: "catapult_safe",
    tab: "general",
    section: "defense",
    name: "投石机友军免伤",
    key: "Shift+6",
    desc: "投石与火桶不伤害友方单位和建筑，仍可伤害怪物。",
  },

  // 环境战术与开发者控制台
  {
    id: "day_night_pause",
    tab: "general",
    section: "environment",
    name: "暂停昼夜交替",
    key: "F9",
    desc: "与开发者工坊的暂停昼夜交替共用同一个开关；保持当前昼夜时刻。",
  },
  {
    id: "preserve_camps",
    tab: "general",
    section: "environment",
    name: "砍树保留营地",
    key: "Shift+7",
    desc: "砍树后保留难民营与商人营地；开关独立保存。",
  },
  {
    id: "never_night",
    tab: "general",
    section: "environment",
    name: "永恒白昼 / 昼夜时间锁定不入夜",
    key: "已废弃",
    desc: "时间锁定为清晨白天，已由 F9「暂停昼夜交替」无损替代。",
    deprecated: true,
  },
  {
    id: "unlock_debug",
    tab: "general",
    section: "environment",
    name: "官方开发者控制台 (两段式解锁/呼出)",
    key: "已废弃",
    desc: "已整合至「开发者工坊」全部原生指令，无需修改磁盘文件。",
    deprecated: true,
  },
  {
    id: "debug_menu_localize",
    tab: "general",
    section: "environment",
    name: "官方菜单精炼汉化 (2~4字防溢出)",
    key: "已废弃",
    desc: "开发者菜单精简中文词条（已由开发者工坊原生界面替代）。",
    deprecated: true,
  },

  // 钱袋与国库互通
  {
    id: "treasury_link",
    tab: "general",
    section: "wallet",
    name: "居民自动存钱 / 钱袋国库互通",
    key: "F10",
    desc: "居民余币入库并留1枚应急；君主钱袋溢出的金币自动存回国库，主动撒币与宝石不动。钱袋不足10枚时分批补给，仅单人且需国库，与无限金币类互斥。",
  },
  {
    id: "wallet_capacity",
    tab: "general",
    section: "wallet",
    name: "钱袋容量无限（按实际余额消费）",
    key: "Ctrl+F10",
    desc: "只保存拾取或赚到的资源，消费正常扣款，以数字余额替代物理钱袋。与免费消费、领取资源、国库互通互斥。关闭时将超出容量的金币存入本岛国库，再恢复普通钱袋。",
  },

  // 界面与鼠标
  {
    id: "mouse_pointer",
    tab: "general",
    section: "interface",
    name: "游戏内鼠标指针",
    key: "Ctrl+M",
    desc: "显示金色像素指针，方便点击游戏内信息；关闭后恢复游戏原指针。无需开启HUD，按Ctrl+M切换。",
  },

  // Tab 3: 战役模式专区
  {
    id: "campaign_dog_protect",
    tab: "campaign",
    section: "companions",
    name: "战役宠物犬·绝对防盗免抓保护",
    key: "Shift+0",
    desc: "两个专区共用同一开关，阻止贪婪怪抓取猎犬和狼崽；关闭后恢复原生行为。",
    recommended: true,
    linkedId: "companion_anti_steal",
  },
  {
    id: "hermit_protect",
    tab: "campaign",
    section: "companions",
    name: "隐士免遭贪婪怪绑架",
    key: "Shift+9",
    desc: "仅阻止贪婪怪拾取本岛实际隐士；君主仍可正常接送隐士。",
    recommended: false,
  },

  // Tab 4: 挑战岛极限专区
  {
    id: "companion_anti_steal",
    tab: "challenge",
    section: "mounts",
    name: "猎犬与狼崽防盗（与战役页共用）",
    key: "Shift+0",
    desc: "两个专区共用同一开关，阻止贪婪怪抓取猎犬和狼崽；关闭后恢复原生行为。",
    recommended: true,
    linkedId: "campaign_dog_protect",
  },
  {
    id: "mount_skill_no_cd",
    tab: "challenge",
    section: "mounts",
    name: "坐骑特技免冷却（联动无限体力）",
    key: "Shift+5",
    desc: "开启时同时打开无限体力，取消技能后的额外冷却；保留攻击动作本身。恐怖岛狼原本冷却为零，仍需完成扑咬动作。",
    recommended: true,
  },
  {
    id: "skull_island_timer_freeze",
    tab: "challenge",
    section: "rules",
    name: "【骷髅岛】沙漏天数停止消耗",
    key: "骷髅岛",
    desc: "保留沙漏现有剩余天数，不再随日结扣减；不撤销已经触发的灾变，也不暂停整个昼夜。",
    recommended: true,
  },
]

// Pharaoh Lands — Verbatim 7 islands & quest stage tuples from `pharaoh_campaign.py`
export const PHARAOH_ISLANDS: Array<{
  index: number
  name: string
  stages: string[]
  defaultStep: number
  completed: boolean
  current?: boolean
}> = [
  { index: 1, name: "拉神", stages: ["尚未推进", "收集祭坛所需物品", "等待见证日出", "拉神已获救"], defaultStep: 3, completed: true },
  { index: 2, name: "巴塔", stages: ["尚未推进", "已修好一座石柱", "受到阿努比斯庇护", "触怒了阿努比斯"], defaultStep: 2, completed: true },
  { index: 3, name: "索贝克", stages: ["尚未推进", "已修好一座祭坛", "已修好两座祭坛", "祭坛已全部修好"], defaultStep: 2, completed: false, current: true },
  { index: 4, name: "斯芬克斯", stages: ["尚未推进", "已解开雕像谜题", "血月已经来临", "已挺过血月", "已见证雕像"], defaultStep: 0, completed: false },
  { index: 5, name: "奥西里斯与伊西斯", stages: ["尚未推进", "已找到伊西斯", "已攻下洞穴", "已攻下洞穴并找到伊西斯", "二神已团聚"], defaultStep: 0, completed: false },
  { index: 6, name: "阿努比斯与阿佩什", stages: ["尚未推进", "阿努比斯已被激怒", "已击败阿佩什", "已摧毁洞穴"], defaultStep: 0, completed: false },
  { index: 7, name: "赛特", stages: ["尚未推进", "已完成亡灵之书", "已解开冥界钥匙谜题", "已进入冥界", "已击败赛特", "已击败贪婪生物"], defaultStep: 0, completed: false },
]

// HUD Building Card Skins & Gallery Cases (`building_card_styles.py` & `building_preview.py`)
export const CARD_STYLE_FAMILIES = [
  { id: "classic", name: "王国旧绘", skins: [{ key: "classic", name: "王国旧绘" }] },
  { id: "native", name: "铜铭手作", skins: [{ key: "native_plaque", name: "旧铜边薄木铭牌" }] },
  {
    id: "hydrogen_one",
    name: "轻氢浮纹",
    skins: [
      { key: "h1_feathered", name: "无框羽化" },
      { key: "h1_carved", name: "残缺木石碑" },
      { key: "h1_minimal", name: "极简微标条" },
    ],
  },
  {
    id: "hydrogen_two",
    name: "双氢铆刻",
    skins: [
      { key: "h2_plaque", name: "铆钉木石铭牌" },
      { key: "h2_banner", name: "微光横梁" },
      { key: "h2_slim", name: "田埂超窄单行槽" },
    ],
  },
  { id: "agon", name: "竞技纹章", skins: [{ key: "agon_plaque", name: "徽章铆钉铭牌" }] },
  { id: "opus", name: "终章层木", skins: [{ key: "opus_planks", name: "田埂错层木牌" }] },
] as const

export const CARD_GALLERY_CASES = [
  { id: "ready", label: "可升级", title: "箭塔 · Lv.4", hp: null, work: null, next: "Lv.5", cost: "12 金币", stateColor: "#a6cb96", hermit: null },
  { id: "money", label: "金币不足", title: "箭塔 · Lv.4", hp: null, work: null, next: "Lv.5", cost: "缺 12 金币", stateColor: "#ee8e7b", hermit: null },
  { id: "gem", label: "宝石花费", title: "祭坛雕像", hp: null, work: null, next: "激活", cost: "3 宝石", stateColor: "#7dd3fc", hermit: null },
  { id: "tech", label: "技术未解锁", title: "木墙 · Lv.2", hp: "180/180 · 100%", work: null, next: "需石器时代", cost: "受限", stateColor: "#acbdd1", hermit: null },
  { id: "hermit", label: "隐士条件", title: "石塔 · Lv.4", hp: null, work: null, next: "弩炮塔", cost: "需弩炮隐士", stateColor: "#d9bbdd", hermit: "弩炮隐士" },
  { id: "time", label: "冷却中", title: "农场祭坛", hp: null, work: null, next: "冷却中", cost: "等待恢复", stateColor: "#e2bc78", hermit: null },
  { id: "region", label: "区域受限", title: "森林土堆", hp: null, work: null, next: "需先砍伐周围树木", cost: "树林遮挡", stateColor: "#c8bca4", hermit: null },
  { id: "locked", label: "条件未满足", title: "铁匠铺地基", hp: null, work: null, next: "需铁器主城", cost: "未满足", stateColor: "#c2b7a8", hermit: null },
  { id: "pending", label: "等待核对", title: "前沿哨塔", hp: null, work: null, next: "状态读取中…", cost: "—", stateColor: "#b3afa8", hermit: null },
  { id: "healthy", label: "耐久充足", title: "左侧防线 #3 · Lv.4", hp: "490/500 · 98%", work: null, next: "Lv.5", cost: "12 金币", stateColor: "#a6cb96", hermit: null },
  { id: "damaged", label: "耐久受损", title: "左侧防线 #3 · Lv.4", hp: "260/500 · 52%", work: null, next: "可修复", cost: "工匠前往中", stateColor: "#f2c67d", hermit: null },
  { id: "critical", label: "耐久告急", title: "左侧防线 #3 · Lv.4", hp: "80/500 · 16%", work: null, next: "即将破墙", cost: "紧急", stateColor: "#ed9580", hermit: null },
  { id: "work", label: "施工进度", title: "农庄 · Lv.1", hp: null, work: 67, next: "Lv.2 水车农庄", cost: "施工中 67%", stateColor: "#ffe2a0", hermit: null },
  { id: "combined", label: "合并信息", title: "左侧防线 #3 · Lv.4", hp: "390/500 · 78%", work: 67, next: "Lv.5", cost: "12 金币", stateColor: "#a6cb96", hermit: "号角隐士" },
  { id: "hermits", label: "多位隐士", title: "皇家巨塔 · Lv.5", hp: null, work: null, next: "可改造", cost: "6 金币", stateColor: "#d9bbdd", hermit: "弩炮 / 面包 / 骑士隐士" },
] as const

export const HUD_LAYOUT_CARDS = [
  { id: "stats", name: "王国概况", x: 2, y: 3, w: 34, h: 6 },
  { id: "clock", name: "时间与血月", x: 82, y: 5, w: 16, h: 6 },
  { id: "wallet", name: "钱袋余额", x: 82, y: 12, w: 16, h: 7 },
  { id: "stamina", name: "坐骑耐力", x: 43, y: 63, w: 14, h: 4 },
  { id: "shortcuts", name: "快捷看板", x: 15, y: 69, w: 70, h: 5 },
  { id: "boss", name: "首领血条", x: 35, y: 4, w: 30, h: 7 },
  { id: "radar_left", name: "左侧突袭雷达", x: 2, y: 39, w: 19, h: 8 },
  { id: "radar_right", name: "右侧突袭雷达", x: 79, y: 39, w: 19, h: 8 },
  { id: "breach", name: "破墙提示", x: 33, y: 12, w: 34, h: 7 },
  { id: "blessings", name: "祝福与沙漏", x: 79, y: 21, w: 19, h: 14 },
  { id: "battle", name: "夜间战报", x: 78, y: 49, w: 20, h: 18 },
  { id: "garrison", name: "城墙驻军", x: 40, y: 51, w: 20, h: 11 },
  { id: "front_left", name: "左侧前沿预警", x: 2, y: 17, w: 15, h: 9 },
  { id: "front_right", name: "右侧前沿预警", x: 83, y: 17, w: 15, h: 9 },
  { id: "construction_left", name: "左侧施工", x: 2, y: 28, w: 16, h: 10 },
  { id: "construction_right", name: "右侧施工", x: 82, y: 28, w: 16, h: 10 },
] as const

export const SHORTCUT_DECK_SECTIONS = [
  {
    title: "快捷键状态",
    items: [
      ["god_mode", "F1  无敌"],
      ["infinite_stamina", "F2  体力"],
      ["free_spend", "F3  免费"],
      ["citizens_invulnerable", "F4  子民免伤"],
      ["invulnerable_walls", "F7  城墙"],
      ["super_build", "F8  秒建"],
      ["day_night_pause", "F9  暂停昼夜"],
      ["treasury_link", "F10  国库互通"],
      ["worker_courage", "Shift+1  工匠不怕怪物"],
      ["fast_coins", "Shift+2  快速投币"],
      ["coins_stay_dry", "Shift+3  金币不会掉进水里"],
      ["ruler_no_cooldown", "Shift+4  神器与人物技能免冷却"],
      ["mount_skill_no_cd", "Shift+5  坐骑特技免冷却"],
      ["catapult_safe", "Shift+6  投石机友军免伤"],
      ["preserve_camps", "Shift+7  保留营地"],
      ["specialist_durability", "Shift+8  当前兵种耐久不减"],
      ["hermit_protect", "Shift+9  隐士保护"],
      ["campaign_dog_protect", "Shift+0  忠犬保护"],
      ["wallet_capacity", "Ctrl+F10  钱袋容量无限"],
      ["mouse_pointer", "Ctrl+M  游戏内鼠标指针"],
    ],
  },
  {
    title: "随身状态",
    items: [
      ["extra", "补充功能状态"],
      ["ruler_speed", "君主速度"],
      ["npc_speed", "NPC 速度"],
      ["hud", "HUD 总开关"],
      ["hide", "快捷看板快捷键"],
    ],
  },
  {
    title: "边境",
    note: "两侧可独立开启，敌情来自前沿预警。",
    items: [
      ["left", "左侧前沿"],
      ["right", "右侧前沿"],
      ["wall", "城墙耐久"],
      ["threat", "敌情阶段"],
      ["count", "敌群数量"],
      ["distance", "距城墙"],
    ],
  },
] as const

export const MAP_MODES = [
  { id: "panorama", label: "像素全景" },
  { id: "icons", label: "地点图鉴" },
  { id: "text", label: "文字地图" },
  { id: "real", label: "实景缩略图（已探索）" },
  { id: "atlas", label: "定位图谱" },
  { id: "classic_combo", label: "经典组合" },
] as const

export const MAP_CATEGORIES_LIST = [
  { name: "王国建筑", color: "#f0b429", icon: "🏰" },
  { name: "商店与经济", color: "#f59e0b", icon: "💰" },
  { name: "人口与伙伴", color: "#2dd4bf", icon: "👥" },
  { name: "坐骑", color: "#a78bfa", icon: "🐎" },
  { name: "神像与任务", color: "#3b82f6", icon: "✦" },
  { name: "航行设施", color: "#38bdf8", icon: "⚓" },
  { name: "传送设施", color: "#ec4899", icon: "🔮" },
  { name: "敌方据点", color: "#e5566b", icon: "💀" },
  { name: "未分类", color: "#93a0bb", icon: "❔" },
] as const

export const MAP_ICON_LAYOUTS = [
  { id: "classic", label: "原有排布" },
  { id: "framed", label: "方框 · 下方白字" },
  { id: "ground", label: "草地 · 上方白字与色线" },
] as const

export const MAP_ICON_PACKS = [
  { id: "builtin", short: "原有", full: "当前图标" },
  { id: "style_1", short: "单色", full: "经典单色" },
  { id: "style_2", short: "单框", full: "单色带框" },
  { id: "style_3", short: "分层", full: "细腻分层" },
  { id: "style_4", short: "层框", full: "分层带框" },
] as const

export const RADIAL_HOTKEYS = ["Alt+Q", "Alt+E", "Alt+R", "Alt+G", "Ctrl+Q", "Ctrl+E"] as const
export const RADIAL_CATALOG = [
  { id: "cheat:god_mode", label: "君主绝对无敌 [F1]", group: "君主与坐骑" },
  { id: "cheat:infinite_stamina", label: "坐骑无限体力 [F2]", group: "君主与坐骑" },
  { id: "cheat:citizens_invulnerable", label: "王国子民免伤 [F4]", group: "君主与坐骑" },
  { id: "cheat:ruler_no_cooldown", label: "技能免冷却 [Shift+4]", group: "君主与坐骑" },
  { id: "cheat:free_spend", label: "免费消费建造 [F3]", group: "金币与国库" },
  { id: "cheat:full_coins", label: "领取 5 枚金币 [Ctrl+F7]", group: "金币与国库" },
  { id: "cheat:full_gems", label: "领取 1 颗宝石 [Ctrl+F8]", group: "金币与国库" },
  { id: "cheat:invulnerable_walls", label: "城墙坚不可摧 [F7]", group: "防御与建设" },
  { id: "cheat:super_build", label: "极速建造与砍树 [F8]", group: "防御与建设" },
  { id: "cheat:catapult_safe", label: "投石机友军免伤 [Shift+6]", group: "防御与建设" },
  { id: "cheat:worker_courage", label: "工匠不怕怪物 [Shift+1]", group: "人口与补给" },
  { id: "cheat:fast_coins", label: "快速投币 · 4倍 [Shift+2]", group: "人口与补给" },
  { id: "cheat:coins_stay_dry", label: "金币不落水 [Shift+3]", group: "人口与补给" },
  { id: "cheat:fast_beggars", label: "难民生成加速 [Ctrl+F5]", group: "人口与补给" },
  { id: "cheat:archers_no_queue", label: "弓箭手不排队 [Ctrl+F6]", group: "人口与补给" },
  { id: "cheat:treasury_link", label: "钱袋国库互通 [F10]", group: "钱袋与互通" },
  { id: "cheat:wallet_capacity", label: "钱袋容量无限 [Ctrl+F10]", group: "钱袋与互通" },
  { id: "cheat:day_night_pause", label: "暂停昼夜交替 [F9]", group: "环境与战术" },
  { id: "cheat:preserve_camps", label: "砍树保留营地 [Shift+7]", group: "环境与战术" },
  { id: "cheat:campaign_dog_protect", label: "猎犬与狼崽防盗 [Shift+0]", group: "伙伴与挑战" },
  { id: "cheat:hermit_protect", label: "隐士防绑架 [Shift+9]", group: "伙伴与挑战" },
  { id: "cheat:mount_skill_no_cd", label: "坐骑特技免冷却 [Shift+5]", group: "伙伴与挑战" },
  { id: "hud:master", label: "像素 HUD 总开关 [F11]", group: "HUD 与地图" },
  { id: "hud:map", label: "岛屿小地图开关", group: "HUD 与地图" },
  { id: "hud:deck", label: "快捷看板 [Ctrl+F11]", group: "HUD 与地图" },
] as const

export const RADIAL_DEFAULT_SLOTS: Array<string | null> = [
  "cheat:infinite_stamina",
  "cheat:free_spend",
  "cheat:invulnerable_walls",
  "cheat:worker_courage",
  "cheat:fast_coins",
  "cheat:treasury_link",
  "hud:master",
  "hud:map",
]

export interface IslandWaypoint {
  id: string
  code: string
  label: string
  pos: number
}

export const ISLAND_WAYPOINTS: IslandWaypoint[] = [
  { id: "cliff", code: "LEFTMOST PORTAL", label: "西侧魔窟", pos: 6 },
  { id: "west_wall", code: "LEFT BORDER", label: "西侧前沿哨卡", pos: 20 },
  { id: "hermit", code: "HERMIT CABIN", label: "贤者隐士木屋", pos: 34 },
  { id: "keep", code: "CAMPFIRE", label: "主基地营火", pos: 50 },
  { id: "camp", code: "BEGGAR CAMP", label: "流民乞丐营地", pos: 65 },
  { id: "east_wall", code: "RIGHT BORDER", label: "东侧前沿哨卡", pos: 80 },
  { id: "dock", code: "LIGHTHOUSE", label: "海港皇家灯塔", pos: 94 },
]

// Complete Workshop Commands & Switches across all 7 sections (`KingdomTrainer.pyw` + `workshop_switches.py` + `workshop_author_ui.py`)
export interface WorkshopCommand {
  code: string
  label: string
  isSwitch?: boolean
  risk?: boolean
}

export const WORKSHOP_TELEPORT_GROUPS: Array<{ title: string; color: string; items: Array<[string, string]> }> = [
  {
    title: "🏰 基地与民生营地",
    color: "#38bdf8",
    items: [
      ["主基地营火", "CAMPFIRE"],
      ["流民乞丐营地", "BEGGAR CAMP"],
      ["贤者隐士木屋", "HERMIT CABIN"],
      ["忠犬受困点", "DOG SPAWN"],
      ["货运船骸零件", "PLAYER CARGO"],
    ],
  },
  {
    title: "🛡️ 边境哨卡与海防",
    color: "#2dd4bf",
    items: [
      ["西侧前沿哨卡", "LEFT BORDER"],
      ["东侧前沿哨卡", "RIGHT BORDER"],
      ["最左侧传送门", "LEFTMOST PORTAL"],
      ["最右侧传送门", "RIGHTMOST PORTAL"],
      ["西侧尽头海滩", "LEFT BEACH"],
      ["东侧尽头海滩", "RIGHT BEACH"],
    ],
  },
  {
    title: "⚒️ 科技矿产与工坊",
    color: "#f59e0b",
    items: [
      ["石器采石神殿", "QUARRY"],
      ["铁器冶炼神殿", "IRON MINE"],
      ["西侧长矛工坊", "PIKE SHOP LEFT"],
      ["东侧长矛工坊", "PIKE SHOP RIGHT"],
      ["东侧盾牌工坊", "SHIELD SHOP RIGHT"],
      ["西侧投石车厂", "WORKSHOP LEFT"],
      ["东侧投石车厂", "WORKSHOP RIGHT"],
      ["皇家铁匠锻造铺", "FORGE"],
    ],
  },
  {
    title: "⚡ 神迹圣坛与遗迹",
    color: "#a78bfa",
    items: [
      ["当面神像祭坛", "STATUE"],
      ["时间沙漏神像", "TIME STATUE"],
      ["君主圣坛祭拜", "RULER SHRINE"],
      ["野生坐骑刷新点", "STEED SPAWN"],
      ["海港皇家灯塔", "LIGHTHOUSE"],
      ["君主解谜机关", "RULER PUZZLE"],
      ["巨型野猪林营", "BOAR CAMP"],
      ["传送门入口（可切换）", "PORTALS"],
      ["DLC主线神庙 [DLC]", "QUEST"],
    ],
  },
]

export const AUDIO_CUES = [
  { id: "enable", label: "开关开启", desc: "功能已开启时播放。", priority: false },
  { id: "disable", label: "开关关闭", desc: "功能已关闭时播放。", priority: false },
  { id: "confirm", label: "操作确认", desc: "应用设置或确认重要操作时播放。", priority: false },
  { id: "error", label: "操作失败", desc: "重要操作失败时播放。", priority: false },
  { id: "connect", label: "游戏已连接", desc: "连接游戏成功时播放。", priority: false },
  { id: "coins_received", label: "领取金币", desc: "确认领取金币后播放。", priority: false },
  { id: "gems_received", label: "领取宝石", desc: "确认领取宝石后播放。", priority: false },
  { id: "downgraded", label: "建筑已降级", desc: "游戏确认降级后，短木击接低一些的落定声。", priority: false },
  { id: "hud_on", label: "HUD 开启", desc: "按 F11、在界面或轮盘开启像素 HUD 后播放。", priority: false },
  { id: "hud_off", label: "HUD 关闭", desc: "像素 HUD 收起后播放。", priority: false },
  { id: "window_restored", label: "唤醒 Crownwatch", desc: "点击游戏内唤醒按钮时播放。", priority: false },
  { id: "teleport", label: "瞬移已完成", desc: "游戏确认瞬移后播放。", priority: false },
  { id: "map_located", label: "地图定位", desc: "定位成功时播放短促的木质触音。", priority: false },
  { id: "backup_saved", label: "回档点已保存", desc: "手动回档点写入后播放。", priority: false },
  { id: "battle_ready", label: "战斗简报就绪", desc: "当晚战斗简报生成时播放。", priority: false },
  { id: "warning_spawn", label: "发现敌群 · 黄波", desc: "木门与短铜响从敌群来向响起。两侧同时出怪时，按左右各响一组。", priority: true },
  { id: "warning_arrival", label: "抵达前沿 · 橙波", desc: "两下锤砧实录，后一下更近，指向抵达的一侧。", priority: true },
  { id: "boss", label: "Boss 突袭", desc: "先响旧版双声道警报，第二声只在 Boss 来袭的一侧响。", priority: true },
  { id: "breach", label: "城墙失守 · 红波", desc: "木料断裂接低沉撞击，第二声指向失守一侧。", priority: true },
] as const

// ============================================================================
// VERBATIM USER AGREEMENT (`startup_agreement.py` v2026-11-21.1) & ADVISORY (`release_advisory.py`)
// ============================================================================
export const AGREEMENT_PHRASES = {
  zh: "已阅读且知晓软件免费并同意",
  en: "I have read, understand this software is free, and agree.",
} as const

export const AGREEMENT_SECTIONS: Array<{ title: string; alert?: boolean; paragraphs: string[] }> = [
  {
    title: "免费发布",
    paragraphs: [
      "本工具由作者独立维护，面向玩家永久免费分享。",
      "首次确认后打开作者主页。",
      "请勿在闲鱼、淘宝、拼多多或付费群购买本工具。",
      "如果你已经付费购买，可保留订单和付款凭据，向交易平台申请退款或投诉。",
    ],
  },
  {
    title: "用户协议",
    paragraphs: [
      "作者及发布者署名为“如言陌雨”，B站 UID：310615592。",
      "Crownwatch 是《Kingdom Two Crowns》的独立辅助工具，与游戏官方无隶属或授权关系。",
      "官方发行包解压即可运行。发行内容遵循无恶意代码、无第三方推广软件捆绑的发布规范，程序启动时校验可执行文件的发行完整性签名。",
      "请在你有权使用的游戏环境中使用，并遵守适用规则及其他玩家的意愿。",
      "是否使用以及开启哪些辅助功能，由你自愿决定。请适度使用，避免滥用。",
      "辅助功能可能改变游戏原有的剧情体验、美术呈现和游玩节奏。如果你更喜欢原版体验，可以直接退出，继续游玩原版。",
      "本版本自有新增贡献采用 PolyForm Noncommercial 1.0.0，许可原文和范围见随包 LICENSE 与 LICENSE-SCOPE.md。",
      "历史有效授权继续保留；游戏内容及第三方组件的权利归各自权利人。",
    ],
  },
  {
    title: "数据与隐私",
    paragraphs: [
      "设置、存档记忆、回档点和运行日志保存在本机。",
      "启动时会查询版本与公告。反馈正文、截图和日志仅在你选择提交时上传。",
      "确认记录保存在本机，包含本页协议全文、版本、确认文字、软件版本、匿名安装编号和本机时间，可在本页导出，不自动上传。",
    ],
  },
  {
    title: "用户体验改善计划",
    paragraphs: [
      "自动诊断已暂停。",
      "推荐参加此自愿计划。闪退或异常时，简明诊断能帮助作者优先修复影响较大的问题，让你少花时间复现故障、整理日志和来回沟通。此选项默认关闭。",
      "勾选后，软件会在后台自动发送版本、异常类别和软件内部的函数位置。完整日志、存档、截图、路径和账号信息由你自行保管。可在「关于更新 → 诊断与反馈」随时关闭，并清除待发摘要。",
    ],
  },
  {
    title: "免责声明与使用许可条款",
    paragraphs: [
      "使用前提示：请用户于下载、安装或使用本工具前仔细阅读本声明。用户下载、安装、复制或以其他方式使用本工具，即视为其已阅读、理解并同意接受本声明全部条款之约束。如用户不同意本声明任何内容，应立即退出、删除本工具并停止使用。",
      "本工具系由个人开发者出于技术学习、研究与交流之目的无偿制作并免费分享。开发者不收取任何费用，不具有任何商业目的，与任何游戏开发商、发行商、运营方或其他相关主体之间不存在关联、合作或授权关系。本工具不包含游戏本体及任何游戏资源，不提供游戏下载，不破解、不规避任何技术保护措施，仅供用户在本地单机、离线环境下个人使用。",
    ],
  },
  {
    title: "第一条 使用许可与范围",
    paragraphs: [
      "开发者授予用户一项有限的、非独占的、不可转让、不可再许可且可撤销的个人使用许可。用户仅可在本地单机、离线环境中，出于个人学习、研究及技术交流之目的使用本工具。",
      "未经开发者明确书面同意，用户不得将本工具用于任何商业目的，包括但不限于出售、出租、收费分发、付费整合、付费教程、网盘引流、捆绑销售，或以任何直接或间接方式换取经济利益。",
    ],
  },
  {
    title: "第二条 禁止行为",
    paragraphs: [
      "用户不得实施下列行为：",
      "1. 对本工具进行篡改、反向工程以外的非法修改、植入恶意代码，或将其与其他程序捆绑后冒名传播；",
      "2. 删除、遮蔽、篡改作者署名、版权标识或本声明；",
      "3. 未经开发者书面同意，将本工具或其衍生版本公开发布、转载、上传至应用商店、电商平台、公开论坛、社交媒体群组或其他公开渠道；",
      "4. 将本工具用于违法违规用途，或用于侵犯他人合法权益之用途。",
      "任何第三方未经授权修改、打包、倒卖、传播或滥用本工具所产生之全部后果，均由该第三方独立承担，与开发者无关。开发者保留依法追究其法律责任之权利。",
    ],
  },
  {
    title: "第三条 风险自担",
    alert: true,
    paragraphs: [
      "本工具按“现状”及“现有”基础提供。开发者不就本工具作出任何明示或默示之陈述或保证，包括但不限于对适销性、特定用途适用性、无病毒、不中断、无错误或不侵权的保证。",
      "用户使用本工具之全部风险，由用户自行承担。因使用或无法使用本工具所导致之任何直接或间接后果，包括但不限于游戏存档损坏、设备故障、数据丢失、游戏账号被运营方处罚或封禁等，开发者不承担赔偿责任；但开发者存在故意或重大过失者，不在此限。",
    ],
  },
  {
    title: "第四条 第三方责任独立",
    paragraphs: [
      "用户自任何第三方处获取本工具，或第三方以本工具名义实施任何行为，均与开发者无关。因第三方擅自传播、篡改、倒卖、滥用本工具而产生之投诉、索赔、处罚或法律责任，由该第三方独立承担。",
      "用户因违反本声明致使开发者遭受索赔、投诉、行政处罚或其他损失者，应在其过错范围内依法承担相应责任。",
    ],
  },
  {
    title: "第五条 无维护义务与许可终止",
    paragraphs: [
      "开发者不承诺本工具持续可用，亦不承诺本工具兼容任何特定游戏版本、系统版本或运行环境。开发者不承担提供更新、修复、技术支持或后续维护之义务。",
      "开发者有权随时、无需事先通知地停止分发、下架本工具或撤销本使用许可。",
    ],
  },
  {
    title: "第六条 通知与下架",
    paragraphs: [
      "任何游戏权利人、平台或监管机构如认为本工具侵犯其合法权益，可通过[联系方式]与开发者联系。开发者承诺于收到确有依据之通知后，及时核实并视情况停止分发、下架相关内容。",
      "本条不构成开发者对任何责任之承认。",
    ],
  },
  {
    title: "第七条 条款效力与更新",
    paragraphs: [
      "本声明任何条款被有管辖权之机关认定为无效或不可执行者，不影响其余条款之效力。其余条款仍应在法律允许之最大范围内继续有效。",
      "开发者保留更新本声明之权利。更新后的声明自发布之日起适用于新版本本工具。",
    ],
  },
  {
    title: "免费发布渠道",
    paragraphs: [
      "B站：作者发布视频的置顶评论区",
      "GitHub：项目发布页面",
      "Nexus Mods：模组下载页面",
    ],
  },
]

export type AdvisoryRole = "greeting" | "body" | "strong" | "risk"

export const PLAY_ADVISORY: Record<"zh" | "en", Array<{ role: AdvisoryRole; text: string; breakAfter?: boolean }>> = {
  zh: [
    { role: "greeting", text: "您好，玩家：", breakAfter: true },
    {
      role: "body",
      text: "由于软件中的一个功能可能对应几百个游戏规则，一个功能既可能受到软件其他功能的影响，软件功能和游戏规则之间又会相互交叉影响，因此整体测试量呈指数级增长。",
      breakAfter: true,
    },
    { role: "body", text: "测试工作极其庞大复杂，作者只是个人开发者，目前软件的体量已初见规模，个人能力、精力有限，" },
    { role: "strong", text: "软件5.0.0版本上线初期可能会存在因测试遗漏、忽视而产生的bug；" },
    { role: "body", text: "而bug的恶性程度又无法预料，可能对您的存档造成一定影响，", breakAfter: true },
    {
      role: "risk",
      text: "所以此处作者强烈建议您新开存档去使用心仪的功能，至少玩到换岛，在觉得不存在明显问题的情况下，再应用到老存档上。",
      breakAfter: true,
    },
    { role: "strong", text: "也因此，作者在这里呼吁大家积极上报使用过程中遇到的问题，" },
    { role: "body", text: "作者会尽快修复。感谢大家的支持(｡･ω･｡)つ🌷。" },
  ],
  en: [
    { role: "greeting", text: "Hello, player,", breakAfter: true },
    {
      role: "body",
      text: "A single feature can interact with hundreds of game rules. Features can also affect each other, and each of those combinations can interact with the game in different ways. That makes the number of cases to test grow very quickly.",
      breakAfter: true,
    },
    {
      role: "body",
      text: "This is a large and complex testing effort for one developer. Crownwatch has grown substantially, and my time and resources are limited. ",
    },
    { role: "strong", text: "Early releases of version 5.0.0 may still contain bugs that testing missed. " },
    { role: "body", text: "Some of those bugs could affect your save.", breakAfter: true },
    {
      role: "risk",
      text: "I strongly recommend trying the features you want in a new save. Play at least until you sail to another island. If everything looks right, try them in an existing save.",
      breakAfter: true,
    },
    { role: "strong", text: "Please report any problems you run into. " },
    { role: "body", text: "I will work to fix them as soon as possible. Thank you for your support (｡･ω･｡)つ🌷." },
  ],
}

export const CAMPAIGN_GUIDE_ITEMS = [
  {
    title: "🐕 猎犬与狼崽防盗",
    desc: "战役页与挑战页共用保护开关，阻止贪婪怪抓取 Dog 类型伙伴。已经被掳走的伙伴仍需正常救回。",
  },
  {
    title: "🧙 隐士免遭绑架",
    desc: "仅保护本岛实际隐士，阻止贪婪怪拾取；玩家仍可接送隐士。此功能不承诺隐士不会自行下马。",
  },
  {
    title: "💰 金币与出征部队",
    desc: "补满金币、国库互通与子民免伤请使用通用页的已有功能。没有无损实现的满编跨岛开关已撤下。",
  },
  {
    title: "🏛️ 神像",
    desc: "解锁与祝福统一使用开发者工坊，保留原有操作提示。",
  },
] as const

export const CHALLENGE_GUIDE_ITEMS = [
  {
    title: "🐺 恐怖岛",
    color: "#fb7185",
    desc: "猎犬与狼崽防盗开关与战役页同步；开启坐骑特技冷却时会联动开启无限体力，关闭技能冷却不会自动关闭体力保护。",
  },
  {
    title: "💀 骷髅岛",
    color: "#fbbf24",
    desc: "沙漏保护只停止剩余天数的日结扣减，保持正常昼夜；已经触发的灾变不会撤销。",
  },
  {
    title: "🧟 瘟疫岛",
    color: "#34d399",
    desc: "普通伤害保护统一使用通用页 F4。原来没有执行逻辑的独立感染开关已撤下，不能据此承诺免除所有感染机制。",
  },
  {
    title: "⛵ 贸易商路",
    color: "#60a5fa",
    desc: "金币辅助与国库互通使用通用页。未实现的极速满载渡船开关已撤下，航行仍按游戏原有规则。",
  },
  {
    title: "🗺️ 失落海岛",
    color: "#c084fc",
    desc: "小地图读取当前岛屿实际地点，载入其他岛屿后重新采集；资源补给使用通用页，迷雾开关使用开发者工坊。",
  },
] as const

export const RIGHTS_TEMPLATES = [
  {
    platform: "闲鱼平台",
    body: "【闲鱼平台维权申诉理由】\n本人购买的《王国：两位统治者》修改辅助工具，实为B站/GitHub作者免费发布的软件（本版本自有新增贡献采用非商业许可）。该卖家未经授权，擅自去除作者原版标识并二次售卖欺诈牟利。该行为严重违反《闲鱼社区公约》关于侵犯知识产权与虚假交易的规定，已侵害消费者合法知情权与原作者著作权。现依据平台规则申请【全额退款】，并请求平台对该侵权欺诈账号进行封禁扣分处罚！",
  },
  {
    platform: "淘宝 / 拼多多",
    body: "【电商平台假冒侵权全额退款申诉】\n订单商品为免费发布的软件，被该商家恶意包装为收费商品进行虚假宣传和二次销售，涉嫌严重虚假宣传与欺诈消费者。原作者已在全网公开免费发布并在游戏内植入正版验证。根据《消费者权益保护法》第五十五条，商家涉嫌虚假欺诈销售。申请立即全额退款，并请平台介入对涉事侵权店铺从严处罚。",
  },
  {
    platform: "通用简版",
    body: "卖家倒卖免费发布的软件牟利，涉嫌欺诈消费，原作者已在软件与游戏内植入侵权警告，现申请全额退款并举报商家侵权倒卖。",
  },
] as const

export const MANUAL_CHAPTERS = [
  {
    id: "connect",
    title: "连接与主界面",
    intro: "先在 Steam 启动《王国：两位君主》，进入能走路的岛屿，再打开 Crownwatch。首页显示「已连接游戏」后即可使用各项功能。",
    rows: [
      ["首次使用", "首次打开请用箭头逐页设置，读完协议并填入确认语。同意后阅读「开始游玩前」，倒计时结束再点箭头进入。"],
      ["游戏连接", "状态栏实时显示连接状态、游戏版本和构建验证结果。显示等待游戏时，先进存档再查看。"],
      ["文明 / DLC", "连接后自动点亮当前存档使用的文明（欧洲经典 / 幕府时代 / 死亡之地 / 北欧深处 / 奥林匹斯 / 法老之地），也可点击切换预览主题。"],
      ["外观切换", "顶栏随时一键切换「日间」「夜间」与「液态玻璃」三种材质，无界顶栏空白处可按住直接拖动窗口，八条边缘均可自由拉伸缩放。"],
      ["编辑布局", "点击「编辑布局」即可拖动区块手柄自由上下排序、隐藏不常用区块，或切换单列 / 双列 / 三列网格密度。"],
      ["搜索功能", "按 Ctrl+F 或 Ctrl+K 唤出搜索框，支持跨全部 5 大专区检索功能名称、说明与快捷键。"],
    ],
  },
  {
    id: "general",
    title: "速度、基础与补给",
    intro: "日常跑图推荐君主移速 1.5×～2×；分屏联机时分别核对 P1 和 P2。",
    rows: [
      ["君主速度 / 友方 NPC 速度", "点击倍率预设或拖动滑杆。Alt+1–9 调君主，Ctrl+1–9 调友方子民，怪物不受影响。"],
      ["君主绝对无敌 · F1 / 无限体力 · F2", "保护君主皇冠不落，坐骑持续全速奔跑。"],
      ["王国子民免伤 · F4", "保护弓箭手、工匠、骑士等友方单位，受击不掉工具、不被飞行怪抓走。"],
      ["免费消费 · F3 / 领金币 · Ctrl+F7 / 领宝石 · Ctrl+F8", "支持免费建造购买，或按次领取 5 枚金币 / 1 颗宝石。"],
      ["城墙坚不可摧 · F7 / 极速建造 · F8", "保护己方城墙耐久，一锤完成建造与砍树。"],
      ["兵种耐久 · Shift+8 / 投石机免伤 · Shift+6", "随文明自动切换长矛 / 忍者 / 狂战士耐久保护；避免己方投石车误伤友军。"],
      ["钱袋国库互通 · F10 / 钱袋容量无限 · Ctrl+F10", "国库互通支持余币入库与低额自动补给；容量无限支持大额携带并按实际余额扣款（二者与免费消费互斥）。"],
      ["难民加速 · Ctrl+F5 / 远程招募与买工具", "可选 2×～24× 生成倍率；支持选定 P1/P2 与营地后，用 F5 / Shift+F5 远程招募，F6 系列热键远程购买弓、锤、农具与面包。"],
    ],
  },
  {
    id: "hud",
    title: "HUD、建筑卡和音效",
    intro: "像素 HUD 通过分层透明叠加画在游戏画面上，单按 F11 随时开关。",
    rows: [
      ["HUD 总开关 · F11 / 刷新率", "支持 30～180Hz 或自动匹配显示器刷新率；点「模拟 HUD 预览」可在游戏内投射 5 秒演示。"],
      ["信息卡布局 / 快捷看板 · Ctrl+F11", "在「信息卡布局」中可自由拖动 16 张 HUD 信息卡位置与缩放比例；在「看板内容…」勾选随身显示的快捷键与边境敌情。"],
      ["建筑信息卡 · 更换样式 / 全部状态", "内置 6 大系列共 10 款像素铭牌卡型、0%～100% 底色透明度与 7 项字段开关，可在「全部状态」预览 15 种实机状态。"],
      ["音效设置", "支持总音量及 19 项界面与战况警报（黄波 / 橙波 / Boss 突袭 / 红波破墙）独立音色、左右声道方向试听与自定义 WAV 导入。"],
    ],
  },
  {
    id: "map",
    title: "岛屿情报与地图",
    intro: "在「岛屿情报」开启前沿预警与施工清单，在「岛屿导航」定制全景小地图。",
    rows: [
      ["Ctrl+I · 设施情报", "包含前沿预警、预警波动效、敌群分型、坐骑技能状态、左右施工清单、经营建议、农庄与马厩空位及夜间战报记录。"],
      ["小地图样式与缩放", "提供像素全景、地点图鉴、文字地图、实景缩略图、定位图谱、经典组合 6 种样式；支持缩放、防剧透遮罩、9 类地点筛选、3 种图标排布与 5 套图标画风。"],
      ["自定义轮盘", "默认按 Alt+Q 呼出 8 槽位环形快捷菜单，可在轮盘编辑器中自由搜索并将任意功能或 HUD 开关放入对应槽位。"],
    ],
  },
  {
    id: "workshop",
    title: "开发者工坊",
    intro: "调用游戏原生调试与场景方法。高风险操作会永久改变当前岛屿进度，使用前请确认两处风险提醒并在「档案」建立回档点。",
    rows: [
      ["变速与机位运镜", "全局暂停、快进/慢放、自由镜头漫游、广角视野、双人分屏合并，以及 5 槽位镜头书签与运镜终点平移。"],
      ["照明透视与规则总闸", "森林照明、驱散云雾、投币高亮、实时帧率，以及停止刷怪、自动撒币、税收开关、测试单位生成与接管控制。"],
      ["全图定点瞬移", "按当前岛屿真实存在的 28 类地标精确定位传送，支持「重置到营火（脱困）」恢复人物高度与镜头锁定。"],
      ["时代、神像、导演、衰败与奥林匹斯", "支持木/石/铁时代跨越、全神像点亮、北欧神器与死亡之地英雄解锁、1～365 天日历推进与无怪潮白天日历回拨、建筑逐级降级（Ctrl+Z）、保留树木建造，以及奥林匹斯木马/巨蛇/圣山/四神任务启动。"],
    ],
  },
  {
    id: "archive",
    title: "档案、记忆与排查",
    intro: "右上角工具栏集中管理存档备份、开关记忆、本机兼容性自检与游戏更新适配。",
    rows: [
      ["档案 · 王国档案", "回档箱支持 20 个自动轮换槽与 8 个固定槽，恢复前自动核对游戏构建一致性；同时提供跨岛历史记录、夜间战斗简报与神像沙漏祝福档案。"],
      ["记忆 · 功能记忆与切档保护", "切换存档时自动关闭修改项并提醒防串档；支持「全局」或「分存档」记忆开关与倍速，并可导入/导出 JSON 配置。"],
      ["故障排查 & 游戏适配", "一键检测连接权限、杀毒拦截、核心组件签名与游戏版本指纹；游戏更新后可在「关于更新 → 游戏适配」检查全部接口状态或使用 AI 辅助排查。"],
    ],
  },
] as const
