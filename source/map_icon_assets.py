"""Five artwork slots, independent of the map's label/icon presentation."""
from pathlib import Path
import sys
from PIL import Image

ICON_LAYOUTS = {'classic':'原有排布', 'framed':'方框 · 下方白字', 'ground':'草地 · 上方白字与色线'}
ICON_PACKS = {'builtin':'当前图标', 'style_1':'经典单色', 'style_2':'单色带框',
              'style_3':'细腻分层', 'style_4':'分层带框'}
PREFRAMED_PACKS = frozenset(('style_2', 'style_4'))
ICON_KEYS = {
    '王城':'castle', '城墙':'wall', '箭塔':'tower', '前沿':'border', '农庄':'farm',
    '工坊':'workshop', '工具铺':'tool_shop', '兵器铺':'weapon_shop', '隐士屋':'cabin',
    '神像':'statue', '沙漏':'hourglass', '坐骑':'steed_spawn',
    '伙伴':'companion_spawn', '伙伴招募点':'companion_spawn',
    '传送门':'portal', '传送台':'teleporter', '裂隙':'rift', '宝石箱':'gem_chest',
    '船':'boat', '码头':'wharf', '灯塔':'lighthouse', '召船钟':'boat_bell', '登船点':'boarding_point',
}
REQUIRED_ICONS = tuple(dict.fromkeys(ICON_KEYS.values()))
ICON_KEYS.update({
    '日轮祭坛':'pharaoh_sun_altar','任务雕像':'pharaoh_quest_statue','石柱':'pharaoh_pillar',
    '冥界门':'pharaoh_duat_gate','神器':'pharaoh_relic','投矛铺':'pharaoh_javelin_shop',
    '流民营':'camp',
    '弓箭手神像':'statue_archer','工匠神像':'statue_builder','农夫神像':'statue_farmer','骑士神像':'statue_knight',
    '旅行商人':'travel_merchant','商人营地':'merchant_camp','弓箭手神殿':'shrine_archer','骑士神殿':'shrine_knight',
})
# Supplied add-pack manifest names, not list order, define identity.
ICON_KEYS.update({'军队招募塔': 'add_001', '农舍建设点': 'add_002', '号角城墙': 'add_003', '城墙地基': 'add_004', '弩炮塔': 'add_005', '火焰塔': 'add_006', '狂战士改造塔': 'add_007', '箭塔地基': 'add_008', '营火': 'add_009', '酿造塔': 'add_010', '面包房': 'add_011', '马厩': 'add_012', '任务建造点': 'add_013', '军队招募旗': 'add_014', '商人营地': 'add_015', '宝石保管员': 'add_016', '宝石储存': 'add_017', '宝箱': 'add_018', '工匠工具铺': 'add_019', '弓箭铺': 'add_020', '忍者铺': 'add_021', '投石车工坊': 'add_022', '旅行商人': 'add_023', '浆果丛': 'add_024', '火焰桶': 'add_025', '炸弹': 'add_026', '炸弹出征旗': 'add_027', '狂战士铺': 'add_028', '盾牌商店': 'add_029', '钓鱼点': 'add_030', '银行': 'add_031', '锻造铺': 'add_032', '镰刀铺': 'add_033', '长矛铺': 'add_034', '骑士装备铺': 'add_035', '居民屋': 'add_036', '流民营废墟': 'add_037', '雪人': 'add_038', '中阶建设科技': 'add_039', '农夫神像': 'add_040', '初阶木材科技': 'add_041', '君主墓地': 'add_042', '工匠神像': 'add_043', '弓箭手神像': 'add_044', '春季主题神殿': 'add_045', '木材科技': 'add_046', '特殊设施': 'add_047', '王冠雕像': 'add_048', '石材科技祭坛': 'add_049', '重装步兵神像': 'add_050', '骑士神像': 'add_051', '高阶建设科技': 'add_052', '高阶木材科技': 'add_053', '君主切换点': 'add_054', '君主解锁雕像': 'add_055', '巨蛇任务': 'add_056', '巨蛇终局入口': 'add_057', '洛基法杖': 'add_058', '洛基谜题': 'add_059', '海姆达尔传送门': 'add_060', '海姆达尔号角': 'add_061', '海姆达尔符文柱': 'add_062', '海姆达尔谜题': 'add_063', '海拉献祭': 'add_064', '海拉献祭点': 'add_065', '海拉祭柱': 'add_066', '盾墙图腾': 'add_067', '神器切换点': 'add_068', '科技长屋': 'add_069', '雷神之锤': 'add_070', '雷神符文柱': 'add_071', '雷神谜题': 'add_072', '雷神雕像': 'add_073', '三头犬谜题': 'add_074', '任务锻造设施': 'add_075', '奇美拉洞穴入口': 'add_076', '战车谜题': 'add_077', '木马组装点': 'add_078', '木马设施': 'add_079', '珀耳塞福涅任务': 'add_080', '珀耳塞福涅囚笼': 'add_081', '神谕设施': 'add_082', '赫尔墨斯神殿': 'add_083', '赫淮斯托斯任务': 'add_084', '赫淮斯托斯神殿': 'add_085', '金鹿捕获笼': 'add_086', '阿耳忒弥斯任务': 'add_087', '阿耳忒弥斯神殿': 'add_088', '雅典娜任务农舍': 'add_089', '雅典娜神殿': 'add_090', '出征旗': 'add_091', '悬崖洞穴': 'add_092', '洞穴入口': 'add_093', '路标': 'add_094', '造船点': 'add_095', '周年坐骑解锁点': 'add_096', '熊解锁点': 'add_097', '狮鹫解锁点': 'add_098', '蜥蜴解锁点': 'add_099', '驯鹿解锁点': 'add_100', '亡灵马解锁点': 'add_101', '雄鹿解锁点': 'add_102', '独角兽解锁点': 'add_103', '战马解锁点': 'add_104', '马匹解锁点': 'add_105', '耐力马解锁点': 'add_106', '疾驰马解锁点': 'add_107', '速度马解锁点': 'add_108', '巨狼解锁点': 'add_109', '甲虫解锁点': 'add_110', '魔像解锁点': 'add_111', '加米金解锁点': 'add_112', '黄金野猪解锁点': 'add_113', '八足神马解锁点': 'add_114', '猫拉战车解锁点': 'add_115', '水马解锁点': 'add_116', '昼夜马解锁点': 'add_117', '海马解锁点': 'add_118', '地狱三头犬解锁点': 'add_119', '阿拉克涅解锁点': 'add_120', '太阳战车解锁点': 'add_121', '月亮战车解锁点': 'add_122', '飞马解锁点': 'add_123', '驴解锁点': 'add_124', '阿尔戈斯解锁点': 'add_125', '奇美拉解锁点': 'add_126', '彩虹小马解锁点': 'add_127', '马厩隐士': 'add_128', '马厩隐士屋': 'add_129', '号角隐士': 'add_130', '号角隐士屋': 'add_131', '弩炮隐士': 'add_132', '弩炮隐士屋': 'add_133', '面包／酿造隐士': 'add_134', '面包／酿造隐士屋': 'add_135', '军队招募隐士': 'add_136', '军队招募隐士屋': 'add_137', '珀耳塞福涅': 'add_138', '珀耳塞福涅任务屋': 'add_139', '火焰隐士': 'add_140', '火焰隐士屋': 'add_141', '周年坐骑': 'add_096', '熊': 'add_097', '狮鹫': 'add_098', '蜥蜴': 'add_099', '驯鹿': 'add_100', '亡灵马': 'add_101', '雄鹿': 'add_102', '独角兽': 'add_103', '战马': 'add_104', '马匹': 'add_105', '耐力马': 'add_106', '疾驰马': 'add_107', '速度马': 'add_108', '巨狼': 'add_109', '甲虫': 'add_110', '魔像': 'add_111', '加米金': 'add_112', '黄金野猪': 'add_113', '八足神马': 'add_114', '猫拉战车': 'add_115', '水马': 'add_116', '昼夜马': 'add_117', '海马': 'add_118', '地狱三头犬': 'add_119', '阿拉克涅': 'add_120', '太阳战车': 'add_121', '月亮战车': 'add_122', '飞马': 'add_123', '驴': 'add_124', '阿尔戈斯': 'add_125', '奇美拉': 'add_126', '彩虹小马': 'add_127', '面包房／酿造塔': 'add_011', '珀耳塞福涅屋': 'add_139'})

REFERENCE_COLORS = {
    '王城':'#F4CF52','宝石箱':'#F4CF52','隐士屋':'#DCA05A',
    '流民营':'#BCAC7E','神像':'#99CC61','农庄':'#8DC24B','沙漏':'#F4CF52',
    '坐骑':'#99CC61','伙伴':'#99CC61','伙伴招募点':'#99CC61',
    '传送门':'#AD50D0','传送台':'#59C9D4','裂隙':'#59C9D4',
    '城墙':'#AFB3C3','箭塔':'#AFB3C3','前沿':'#AFB3C3',
    '工坊':'#E68889','工具铺':'#81C4D2','兵器铺':'#E68889',
    '船':'#81C4D2','码头':'#81C4D2','灯塔':'#F4CF52','召船钟':'#81C4D2','登船点':'#81C4D2',
}


def normalized_layout(value):
    return value if isinstance(value,str) and value in ICON_LAYOUTS else 'classic'


class IconPackRegistry:
    """Read image files only; absent/incomplete packs remain unavailable."""
    def __init__(self, root=None):
        base=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent
        self.root=Path(root) if root is not None else base/'assets'/'map_icons'
        bundle=Path(getattr(sys,'_MEIPASS',base))/'assets'/'map_icons'
        self.roots=[self.root] if root is not None else list(dict.fromkeys((self.root,bundle)))
        self._status={}
        self._images={}
        self._folders={}

    def status(self, pack):
        if pack=='builtin': return True,ICON_PACKS[pack]
        if not isinstance(pack,str) or pack not in ICON_PACKS: return False,'未知画风'
        if pack in self._status: return self._status[pack]
        ready=False
        for root in self.roots:
            folder=root/pack
            try:
                files=[folder/(key+'.png') for key in REQUIRED_ICONS]
                if all(path.is_file() and path.stat().st_size<=3*1024*1024 for path in files):
                    for path in files:
                        with Image.open(path) as image:
                            if image.format!='PNG' or not (1<=image.width<=256 and 1<=image.height<=256):
                                raise ValueError('Unsupported icon image')
                            image.verify()
                    self._folders[pack]=folder
                    ready=True
                    break
            except (OSError,ValueError,Image.DecompressionBombError):
                continue
        result=ready,ICON_PACKS[pack]+('' if ready else ' · 待导入')
        self._status[pack]=result
        return result

    def resolve(self, pack):
        return pack if self.status(pack)[0] else 'builtin'

    def image(self, pack, label):
        from map_site_catalog import canonical_icon
        label=label.split(' ·')[0]
        label=label if label in ICON_KEYS else canonical_icon(label)
        pack=self.resolve(pack)
        if pack=='builtin': return None
        key=ICON_KEYS.get(label)
        if key is None: return None
        cache_key=pack,key
        if cache_key not in self._images:
            try:
                path=self._folders[pack]/(key+'.png')
                if path.stat().st_size>3*1024*1024: raise ValueError('Unsupported icon size')
                with Image.open(path) as image:
                    if image.format!='PNG' or not (1<=image.width<=256 and 1<=image.height<=256):
                        raise ValueError('Unsupported icon image')
                    self._images[cache_key]=image.convert('RGBA')
            except (OSError,ValueError,Image.DecompressionBombError):
                if key not in REQUIRED_ICONS: return None
                self._status[pack]=False,ICON_PACKS[pack]+' · 待导入'
                return None
        return self._images[cache_key]


REGISTRY=IconPackRegistry()


def normalized_pack(value):
    return REGISTRY.resolve(value)


def marker_color(name, original, layout):
    return original if layout=='classic' else REFERENCE_COLORS.get(name,original)
