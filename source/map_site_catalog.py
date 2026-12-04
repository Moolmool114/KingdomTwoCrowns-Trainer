"""Map identities: native kind first, then specific prefab names; no proximity guesses.

Compared against Kingdom Advisor 0.6.7 Model/Plugin and current game metadata.
Unknown payables remain visible and auditable instead of becoming a false camp.
"""
import re

GOLD, BLUE, GREEN, PURPLE, RED = '#F5C86A','#A3BFC9','#91C58A','#D8A8EF','#DE8791'
DIRECT = {
 'Castle':('王城','王城',GOLD),'Wall':('城墙','城墙',BLUE),'Tower':('箭塔','箭塔',BLUE),
 'Farmhouse':('农庄','农庄',GREEN),'Ballista':('弩炮塔','箭塔',BLUE),'Baker':('面包房／酿造塔','箭塔',GOLD),
 'Cabin':('隐士屋','隐士屋',PURPLE),'Hermit':('隐士','隐士屋',PURPLE),
 'Statue':('神像','神像',PURPLE),'TimedStatue':('神像','神像',PURPLE),'TimeStatue':('沙漏','沙漏',GOLD),
 'DogSpawn':('伙伴招募点','伙伴招募点',GREEN),'BeggarCamp':('流民营','流民营',GREEN),
 'CitizenHousePayable':('居民屋','流民营',GREEN),'SteedSpawn':('坐骑','坐骑',GREEN),'Steed':('坐骑','坐骑',GREEN),
 'Portal':('传送门','传送门',RED),'Teleporter':('传送台','传送台',BLUE),'PayableTeleporter':('传送台','传送台',BLUE),
 'TeleporterRift':('裂隙','裂隙',BLUE),'Boat':('船','船',BLUE),'PayableBoat':('船','船',BLUE),
 'BoatSailPosition':('登船点','登船点',BLUE),'BoatSummoningBell':('召船钟','召船钟',BLUE),
 'Lighthouse':('灯塔','灯塔',GOLD),'Wharf':('码头','码头',BLUE),
 'PayableGemChest':('宝石箱','宝石箱',BLUE),'PayableGemGuard':('宝石保管员','宝石箱',BLUE),
 'PayableShield':('军队招募旗','兵器铺',GOLD),'PayableShieldWallActivator':('盾墙图腾','神像',BLUE),
 'PayableHorn':('号角城墙','城墙',GOLD),'PayableForge':('锻造铺','兵器铺',BLUE),
 'PayableWorkshop':('工坊','工坊',BLUE),'PayableWorkshopBarrel':('火焰桶','工坊',BLUE),
 'PayableBorder':('前沿','前沿',GOLD),'PayableBorderBanner':('出征旗','前沿',GOLD),
 'PayableBombPurchase':('炸弹出征旗','工坊',GOLD),'PayableBombLeft':('炸弹出征旗','工坊',GOLD),
 'PayableBombRight':('炸弹出征旗','工坊',GOLD),'Bomb':('炸弹','工坊',GOLD),
 'PayableBush':('浆果丛','农庄',GREEN),'PayableFishingRod':('钓鱼点','工具铺',BLUE),
 'PayableCrownStatue':('王冠雕像','神像',GOLD),'Merchant':('旅行商人','旅行商人',GOLD),
 'PayableShop':('工具铺','工具铺',BLUE),'PayableSidedShop':('兵器铺','兵器铺',BLUE),
 'Monument':('纪念碑','神像',PURPLE),
 'PayableAssembledBuildSpawner':('任务建造点','工坊',GOLD),
 'Chest':('宝箱','宝石箱',GOLD),'Campfire':('营火','王城',GOLD),
 'MasonShrine':('石材科技祭坛','神像',GOLD),'MonumentVolcano':('火山纪念碑','神像',RED),
 'SpringEdictMonument':('春季主题纪念碑','神像',PURPLE),'Oracle':('神谕设施','神像',GOLD),
 'ArtemisCage':('金鹿捕获笼','神像',GREEN),'PersephoneCage':('珀耳塞福涅囚笼','隐士屋',PURPLE),
 'ThorPuzzleController':('雷神谜题','神像',GOLD),'HelPuzzleController':('海拉献祭','神像',PURPLE),
 'LokiPuzzle':('洛基谜题','神像',PURPLE),'HeimdallPuzzleController':('海姆达尔谜题','神像',GOLD),
 'CerberusPuzzleController':('三头犬谜题','坐骑',GREEN),'ChariotPuzzleController':('战车谜题','坐骑',GREEN),
 'HeimdalPortal':('海姆达尔传送门','传送台',BLUE),'WorldEatingSerpentPortal':('巨蛇终局入口','传送门',RED),
 'UnreachableCavePortal':('洞穴入口','传送门',RED),'BombablePortal':('悬崖洞穴','传送门',RED),
 'FireTower':('火焰塔','箭塔',BLUE),
 'ThorPuzzleStatue':('雷神雕像','神像',GOLD),'ThorPuzzlePillar':('雷神符文柱','神像',GOLD),
 'ThorPuzzleHammer':('雷神之锤','神像',GOLD),'HelPuzzleItem':('海拉献祭点','神像',PURPLE),
 'HelPuzzlePillar':('海拉祭柱','神像',PURPLE),'LokiPuzzleStaff':('洛基法杖','神像',PURPLE),
 'HeimdallPuzzleHorn':('海姆达尔号角','神像',GOLD),'HeimdallPuzzlePillar':('海姆达尔符文柱','神像',GOLD),
 'ChangeItemOfPowerShop':('神器切换点','工具铺',GOLD),'ChangeRulerShop':('君主切换点','工具铺',GOLD),
 'UnlockNewRulerStatue':('君主解锁雕像','神像',GOLD),'Signpost':('路标','前沿',BLUE),
 'Snowman':('雪人','伙伴招募点',BLUE),'Persephone':('珀耳塞福涅','隐士屋',PURPLE),
 'AnubisStatue':('阿努比斯雕像','神像',GOLD),
 'DuatKeyPayable':('冥界钥匙机关','神像',PURPLE),
 'SphinxPlinth':('斯芬克斯底座','神像',GOLD),
}

# Visible, interactable story objects in CampaignData_Egyptian. Match exact
# serialized identities and confirm the component before naming a landmark.
PHARAOH_PREFABS = {
 'rasiteobject': ('RaSiteUpdateLandData', '拉神祭坛', '日轮祭坛'),
 'statueofraobject': ('PlayerCargo', '拉神祭像', '任务雕像'),
 'mirrorofraobject': ('PlayerCargo', '拉神之镜', '神器'),
 'batawallruined': ('BataUnbuiltPillar', '巴塔石柱遗迹', '石柱'),
 'bataanubiswallruined': ('BataUnbuiltPillar', '巴塔石柱遗迹', '石柱'),
 'batawallrestored': ('BataPillar', '巴塔石柱', '石柱'),
 'bataanubiswallrestored': ('BataPillar', '巴塔石柱', '石柱'),
 'sobekaltarunraised': ('PayableUpgrade', '索贝克祭坛遗迹', '日轮祭坛'),
 'sobekaltarunraisedv2': ('PayableUpgrade', '索贝克祭坛遗迹', '日轮祭坛'),
 'sobekaltarunraisedv3': ('PayableUpgrade', '索贝克祭坛遗迹', '日轮祭坛'),
 'sobekaltarraised': ('SobekAlter', '索贝克祭坛', '日轮祭坛'),
 'sobekaltarraisedv2': ('SobekAlter', '索贝克祭坛', '日轮祭坛'),
 'sobekaltarraisedv3': ('SobekAlter', '索贝克祭坛', '日轮祭坛'),
 'sphinxpuzzlesite': ('SphinxPuzzleController', '斯芬克斯谜题', '任务雕像'),
 'leftstatue': ('SphinxPlinth', '斯芬克斯左侧底座', '石柱'),
 'middlestatue': ('SphinxPlinth', '斯芬克斯中间底座', '石柱'),
 'rightstatue': ('SphinxPlinth', '斯芬克斯右侧底座', '石柱'),
 'sphinxstatueone': ('PlayerCargo', '斯芬克斯雕像', '任务雕像'),
 'sphinxstatuetwo': ('PlayerCargo', '斯芬克斯雕像', '任务雕像'),
 'sphinxstatuethree': ('PlayerCargo', '斯芬克斯雕像', '任务雕像'),
 'iisisstatue': ('PlayerCargo', '伊西斯雕像', '任务雕像'),
 'isisosirissite': ('OsirisIsisAltar', '奥西里斯与伊西斯祭坛', '日轮祭坛'),
 'cliffportal': ('CavePortalQuestReward', '奥西里斯洞穴', '传送门'),
 'cliffportalosirisegypt': ('CavePortalQuestReward', '奥西里斯洞穴', '传送门'),
 'anubisstatue': ('AnubisStatue', '阿努比斯雕像', '任务雕像'),
 'pillarofthedeathegypt': ('PillarOfTheDead', '亡灵石柱', '石柱'),
 'pageofthedead': ('PageOfTheDeadPickup', '亡灵之书残页', '神器'),
 'pageofthedeadlast': ('PageOfTheDeadPickup', '亡灵之书残页', '神器'),
 'duatpuzzlestatueegypt': ('DuatKeyPuzzleController', '冥界钥匙谜题', '冥界门'),
 'setcliffportal': ('CavePortalQuestReward', '赛特洞穴', '传送门'),
 'setcliffportalvariant': ('CavePortalQuestReward', '赛特洞穴', '传送门'),
 'setmask': ('SetMaskBreathSpawner', '赛特面具机关', '冥界门'),
 'setsarcophagus': ('Bomb', '赛特石棺', '石柱'),
 'windbreaker0': ('PayableUpgrade', '挡风墙地基', '石柱'),
 'windbreakeregypt': ('WorkableBuilding', '挡风墙', '石柱'),
 'windbreakerwreckegypt': ('PayableUpgrade', '挡风墙废墟', '石柱'),
 'questegyptrewardstaffofra': ('ItemOfPowerReward', '拉神之杖', '神器'),
 'questegyptrewardbookofthedead': ('ItemOfPowerReward', '亡灵之书', '神器'),
 'questegyptrewardflailofanubis': ('ItemOfPowerReward', '阿努比斯连枷', '神器'),
 'rewardroot': ('ItemOfPowerReward', '', '神器'),
}
PHARAOH_PREFABS.update({f'duatkey{i}': ('DuatKeyPayable', f'冥界钥匙机关 {i}', '冥界门')
                        for i in range(1, 5)})
PHARAOH_PREFABS.update({f'duatpuzzlestone{i}egypt': ('DuatStone', '冥界符文石', '石柱')
                        for i in range(4)})
PHARAOH_ITEMS = {9: '拉神之杖', 10: '亡灵之书', 11: '阿努比斯连枷', 12: '孔苏权杖'}


def pharaoh_prefab(name):
    clean = re.sub(r'\s*\((?:Clone|\d+)\)\s*', '', name)
    return PHARAOH_PREFABS.get(re.sub(r'\W|_', '', clean).lower())


def pharaoh_landmark(game, runtime, obj, identity):
    """Only name a story prop after confirming its live Unity component."""
    import struct

    spec = pharaoh_prefab(identity[2])
    if spec is None:
        return None
    kind, label, icon = spec
    if runtime.class_name(obj) != kind:
        for _, native in struct.iter_unpack('<I4xQ', identity[3]):
            candidate = game.read_ptr(game.read_ptr(native + 0x18))
            if not candidate or game.read_ptr(candidate + 0x10) != native:
                continue
            attached = runtime.class_name(candidate)
            if label == '赛特洞穴' and attached == 'SetCliffRightDuatGate':
                return candidate, ('冥界入口', '冥界门', PURPLE)
            if attached == kind:
                obj = candidate
                break
        else:
            return None
    if kind == 'ItemOfPowerReward':
        fields = runtime.fields(obj)
        if '_collected' in fields and game.read_mem(obj + fields['_collected'], 1) == b'\1':
            return None
        if '_rewardType' in fields:
            label = PHARAOH_ITEMS.get(game.read_int(obj + fields['_rewardType']), label)
    elif kind == 'SphinxPlinth':
        cargo = runtime.fields(obj).get('_placedCargoData')
        row = game.read_mem(obj + cargo, 8) if cargo is not None else None
        if row is not None and len(row) == 8:
            label += ' · ' + ('已放雕像' if any(row) else '空置')
    elif kind == 'CavePortalQuestReward':
        offset = runtime.fields(obj).get('_quest')
        expected_quest = 18 if label == '赛特洞穴' else 16
        if offset is None or game.read_int(obj + offset) != expected_quest:
            return None
    if not label:
        return None
    color = RED if icon == '传送门' else PURPLE if icon == '冥界门' else GOLD
    return obj, (label, icon, color)


EXCLUDED={'PayablePlayer','Player','CurrencyBagPayable','PayableTree','PayableXbox','PayableBlocker','PayableComponent'}
HERMIT={0:'马厩隐士',1:'号角隐士',2:'弩炮隐士',3:'面包／酿造隐士',4:'军队招募隐士',5:'珀耳塞福涅',6:'火焰隐士'}
HERMIT_SHORT={'马厩隐士':('马厩','Stables'),'号角隐士':('号角','Horn'),
    '弩炮隐士':('弩炮','Ballista'),'面包／酿造隐士':('面包／酿造','Bakery / Brewery'),
    '军队招募隐士':('招募','Recruiter'),'珀耳塞福涅':('珀耳塞福涅','Persephone'),
    '火焰隐士':('火焰','Fire'),'隐士':('隐士','Hermit')}


def hermit_name(game,runtime,obj):
    fields=runtime.fields(obj) if hasattr(runtime,'fields') else {}
    offset=fields.get('_hermitType',fields.get('hermitType'))
    return HERMIT.get(game.read_int(obj+offset),'隐士') if offset is not None else '隐士'
DEITY={0:'弓箭手神像',1:'工匠神像',2:'骑士神像',3:'农夫神像',4:'沙漏',5:'重装步兵神像',6:'投矛手神像'}
STEED={0:'熊',1:'狮鹫',2:'蜥蜴',3:'驯鹿',4:'亡灵马',5:'雄鹿',6:'独角兽',7:'战马',8:'马匹',9:'马匹',
 10:'耐力马',11:'疾驰马',12:'速度马',13:'巨狼',14:'甲虫',15:'魔像',16:'加米金',17:'巨狼',18:'狮鹫',
 19:'战马',20:'雄鹿',21:'黄金野猪',22:'八足神马',23:'驯鹿',24:'猫拉战车',25:'水马',26:'昼夜马',27:'水马',
 28:'驯鹿',29:'海马',30:'地狱三头犬',31:'阿拉克涅',32:'太阳战车',33:'月亮战车',34:'飞马',35:'驴',
 36:'阿尔戈斯',37:'奇美拉',38:'彩虹小马',39:'骆驼',40:'鳄鱼',41:'大黑猫',42:'圣甲虫',
 43:'巨蝎',44:'法老战车',45:'骷髅马'}
# Specific variants precede generic building prefixes; never use loose "camp" matching.
PATTERNS=[
 (r'^loggingtier1','初阶木材科技','神像',GOLD),(r'^loggingtier2','高阶木材科技','神像',GOLD),
 (r'^masonshrine','石材科技祭坛','神像',GOLD),
 (r'^athenafarmhouse','雅典娜任务农舍','农庄',GREEN),
 (r'^tholoshermes','赫尔墨斯神殿','神像',GOLD),(r'^tholosathena','雅典娜神殿','神像',GOLD),
 (r'^tholosartemis','阿耳忒弥斯神殿','神像',GOLD),(r'^tholoshephaestus','赫淮斯托斯神殿','神像',GOLD),
 (r'^tholosspringedict','春季主题神殿','神像',GOLD),
 (r'^fixedforge','任务锻造设施','工坊',GOLD),(r'^bodyparts','木马组装点','船',GOLD),
 (r'^blockedcaveentrance|^steedchimera.*blockedcave','奇美拉洞穴入口','坐骑',GREEN),
 (r'^steedbirthdayparty','周年坐骑解锁点','坐骑',GREEN),
 (r'^wall0(?:$|\()','城墙地基','城墙',BLUE),(r'^tower0','箭塔地基','箭塔',BLUE),
 (r'^farmhouse0','农舍建设点','农庄',GREEN),
 (r'^dog(?:house|spawn)','伙伴招募点','伙伴招募点',GREEN),
 (r'^beggarcamp.*rubble','流民营废墟','流民营',GREEN),(r'^beggarcamp','流民营','流民营',GREEN),
 (r'^citizenhouse','居民屋','流民营',GREEN),
 (r'^tower.*(?:baker|mead|bread)|^baker','面包房／酿造塔','箭塔',GOLD),
 (r'^tower.*ballista|^ballista','弩炮塔','箭塔',BLUE),(r'^tower.*knight','军队招募塔','箭塔',BLUE),
 (r'^tower.*fire','火焰塔','箭塔',BLUE),(r'^tower.*berserker','狂战士改造塔','箭塔',BLUE),
 (r'^wall.*horn','号角城墙','城墙',GOLD),(r'^stable|^farmhouse.*stable','马厩','农庄',GREEN),
 (r'^shop(?:npc)?shield|^shieldshop','盾牌商店','兵器铺',BLUE),
 (r'^shopberserker','狂战士铺','兵器铺',BLUE),(r'^shopbow','弓箭铺','工具铺',BLUE),
 (r'^shophammer','工匠工具铺','工具铺',BLUE),(r'^shopscythe','镰刀铺','工具铺',BLUE),
 (r'^shop.*pike','长矛铺','兵器铺',BLUE),(r'^shop.*ninja','忍者铺','兵器铺',BLUE),
 (r'^shopjavelin','投矛铺','兵器铺',BLUE),
 (r'^shop.*(?:sword|armor)|^forge','骑士装备铺','兵器铺',BLUE),
 (r'^shop.*catapult|^catapult','投石车工坊','工坊',BLUE),
 (r'^workshop|^shopworkshop','工坊','工坊',BLUE),
 (r'^bombableportal|^cliffportal|^cave','悬崖洞穴','传送门',RED),
 (r'^portal|^beachportal','传送门','传送门',RED),(r'^teleporterrift','裂隙','裂隙',BLUE),
 (r'^teleporter','传送台','传送台',BLUE),
 (r'^stonemine|^stonequarry|^quarry','中阶建设科技','神像',GOLD),
 (r'^ironmine|^mine','高阶建设科技','神像',GOLD),
 (r'^wood(?:tech|mine)|^lumber(?:tech|mill)','木材科技','神像',GOLD),
 (r'^hermithouse|^cabin','隐士屋','隐士屋',PURPLE),
 (r'^castle|^keep(?:\d|$)','王城','王城',GOLD),(r'^wall\d','城墙','城墙',BLUE),
 (r'^tower\d','箭塔','箭塔',BLUE),(r'^farmhouse|^farm','农庄','农庄',GREEN),
 (r'^boatsailposition','登船点','登船点',BLUE),(r'^summonbell|^boatsummoningbell','召船钟','召船钟',BLUE),
 (r'^lighthouse','灯塔','灯塔',GOLD),(r'^wharf','码头','码头',BLUE),
 (r'^shipyard','造船点','船',BLUE),(r'^wreck|^boat','船','船',BLUE),
 (r'^gembank','宝石储存','宝石箱',BLUE),(r'^gemguard','宝石保管员','宝石箱',BLUE),
 (r'^gemchest','宝石箱','宝石箱',GOLD),(r'^chest','宝箱','宝石箱',GOLD),
 (r'^merchantcamp','商人营地','商人营地',GOLD),(r'^merchant','旅行商人','旅行商人',GOLD),
 (r'^bank','银行','王城',GOLD),(r'^kinggrave|^grave','君主墓地','神像',PURPLE),
 (r'^border','前沿','前沿',GOLD),(r'^barrel','火焰桶','工坊',BLUE),
 (r'^trojan','木马设施','船',GOLD),(r'^serpent','巨蛇任务','传送门',RED),
 (r'^hephaestus','赫淮斯托斯任务','神像',GOLD),(r'^persephone','珀耳塞福涅任务','隐士屋',PURPLE),
 (r'^artemis','阿耳忒弥斯任务','神像',GREEN),(r'^thor','雷神谜题','神像',GOLD),
 (r'^hel(?:$|[^a-z])|^hels','海拉献祭','神像',PURPLE),
 (r'^monument|^shrine|^temple|^artifact|^riddle|^puzzle','特殊设施','神像',PURPLE),
]
PATTERNS=[(re.compile(p),name,icon,color) for p,name,icon,color in PATTERNS]
ICON_ALIASES={label:icon for label,icon,_ in DIRECT.values()}
ICON_ALIASES.update({label:icon for _,label,icon,_ in PATTERNS})
ICON_ALIASES.update({label:'坐骑' for label in STEED.values()})
ICON_ALIASES.update({label+'解锁点':'坐骑' for label in STEED.values()})
ICON_ALIASES.update({label:'隐士屋' for label in HERMIT.values()})
ICON_ALIASES.update({label+'屋':'隐士屋' for label in HERMIT.values()})
ICON_ALIASES.update({'重装步兵神像':'神像','投矛手神像':'神像','隐士':'隐士屋'})
ICON_ALIASES.update({label: icon for _, label, icon in PHARAOH_PREFABS.values() if label})
ICON_ALIASES.update({label: '神器' for label in PHARAOH_ITEMS.values()})
ICON_ALIASES['冥界入口'] = '冥界门'

def canonical_icon(label):
    label=label.split(' ·')[0]
    if label.startswith('未分类：'):return None
    if label.endswith('解锁点'):return '坐骑'
    return ICON_ALIASES.get(label,label)

MAP_CATEGORIES = ('王国建筑','商店与经济','人口与伙伴','坐骑','神像与任务','航行设施','传送设施','敌方据点','未分类')

def site_category(label):
    label=label.split(' ·')[0]
    if label.startswith('未分类：'):return '未分类'
    icon=canonical_icon(label)
    if icon in ('王城','城墙','箭塔','前沿','农庄'):return '王国建筑'
    if icon in ('工具铺','兵器铺','工坊','宝石箱','旅行商人','商人营地'):return '商店与经济'
    if icon in ('流民营','隐士屋','伙伴招募点','伙伴'):return '人口与伙伴'
    if icon=='坐骑':return '坐骑'
    if icon in ('神像','沙漏') or label.endswith('神像'):return '神像与任务'
    if icon in ('船','码头','灯塔','召船钟','登船点'):return '航行设施'
    if icon in ('传送台','裂隙'):return '传送设施'
    if icon=='传送门':return '敌方据点'
    return '神像与任务'

def normalized_categories(value):
    if not isinstance(value,(list,tuple,set,frozenset)):return tuple(MAP_CATEGORIES)
    return tuple(name for name in MAP_CATEGORIES if name in value)

def resolve_site(kind,raw='',values=None):
    if kind in EXCLUDED:return None
    values=values or {}
    name=re.sub(r'[ _\-]','',raw.replace('(Clone)','')).lower()
    if name.startswith('windbreaker'):
        spec=pharaoh_prefab(raw)
        if spec and kind in ('',spec[0]):
            return spec[1],spec[2],GOLD
    if kind in ('PayableShop','PayableSidedShop') and values.get('itemType')=='DroppableArmor':
        return '骑士装备铺','兵器铺',BLUE
    if name.startswith('monumentlonghouse'):return '科技长屋','神像',GOLD
    if kind=='PayableGemChest' and name.startswith('gembank'):return '宝石储存','宝石箱',BLUE
    if kind=='Portal':
        return ('悬崖洞穴' if 'cliff' in name or name.startswith('bombable') else '传送门'),'传送门',RED
    if kind in ('Cabin','Hermit') and values.get('hermitType') in HERMIT:
        label=HERMIT[values['hermitType']]+('屋' if kind=='Cabin' else '')
        return label,'隐士屋',PURPLE
    if kind in ('Statue','TimedStatue','TimeStatue') and values.get('deity') in DEITY:
        label=DEITY[values['deity']];return label,'沙漏' if label=='沙漏' else label,PURPLE
    if kind in ('Steed','SteedSpawn'):
        kinds=values.get('steeds',()) if kind=='SteedSpawn' else (values.get('steedType'),)
        labels=list(dict.fromkeys(STEED[v] for v in kinds if v in STEED))
        return ('／'.join(labels) or '坐骑')+('解锁点' if kind=='SteedSpawn' else ''),'坐骑',GREEN
    # Actual native camp/dog identity always wins, even if a mod renamed the object.
    if kind in ('DogSpawn','BeggarCamp','CitizenHousePayable'):return DIRECT[kind]
    if kind=='Farmhouse' and values.get('isStable'):return '马厩','农庄',GREEN
    if kind=='Wall' and values.get('isHornUpgrade'):return '号角城墙','城墙',GOLD
    match=next(((label,icon,color) for pattern,label,icon,color in PATTERNS if pattern.search(name)),None)
    # A generic upgrade gets its identity from the actual attached prefab, not nextPrefab.
    if kind in ('PayableUpgrade','PayableShop','PayableSidedShop','PayableAssembledBuildSpawner','Wall','Tower','Farmhouse','Portal') and match:
        return match
    if kind in DIRECT:return DIRECT[kind]
    if match:return match
    if kind.startswith('Payable') or values.get('is_payable'):
        clean=raw.replace('(Clone)','').strip() or kind
        return '未分类：'+clean[:48],None,BLUE
    return None

def native_site(game,obj,require_active=True):
    """Current verified Unity native layout, read only, bounded component/name reads.

    GO+47: activeInHierarchy cache (FF unresolved => defer this sample).
    Ordinary map/query callers require1 as before. The authoritative work-job
    reader can explicitly allow0: paid construction uses inactive original
    building objects while the construction renderer/work points remain live.
    Scene Transform type IDs 120/121, direct +88 or hierarchy root +88,
    then scene +8 handle:
    verified against Unity get_scene; no native calls in the HUD refresh path.
    """
    native=game.read_ptr(obj+0x10)
    go=game.read_ptr(native+0x20) if native else 0
    header=game.read_mem(go,0x58) if go else None
    if not header or len(header)!=0x58:return None
    import struct
    count=struct.unpack_from('<Q',header,0x30)[0]
    array=struct.unpack_from('<Q',header,0x20)[0]
    if header[0x47] not in ((1,) if require_active else (0,1)) or not array or not 0<count<=128:return None
    components=game.read_mem(array,count*16)
    if not components or len(components)!=count*16:return None
    transform=next((p for k,p in struct.iter_unpack('<I4xQ',components) if k in (120,121)),0)
    if not transform:return None
    root=game.read_ptr(transform+0x88)
    if not root:
        hierarchy=game.read_ptr(transform+0x28)
        if hierarchy:
            roots=game.read_ptr(hierarchy+0x30)
            ancestor=game.read_ptr(roots) if roots else 0
            root=game.read_ptr(ancestor+0x88) if ancestor else 0
        else:
            ancestor=transform
            visited=set()
            while ancestor and ancestor not in visited and len(visited)<64:
                visited.add(ancestor)
                parent=game.read_ptr(ancestor+0x68)
                if not parent:break
                ancestor=parent
            root=game.read_ptr(ancestor+0x88) if ancestor else 0
    if not root:return None
    scene=game.read_int(root+8)
    name_ptr=struct.unpack_from('<Q',header,0x50)[0]
    text=game.read_mem(name_ptr,192) if name_ptr else None
    raw=text.split(b'\0')[0].decode('utf8',errors='replace') if text else ''
    if not scene or any(ord(c)<32 for c in raw):return None
    return go,scene,raw,components
