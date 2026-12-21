"""Inspect registered island buildings and dispatch typed, scene-bound edits."""
from dataclasses import dataclass
import math
import re

from advisor_reader import job_collection, number, pointer
from building_demolition import BuildingDemolition, scope
from converted_towers import BRANCHES, persistent_registry, string
from entity_hud import attached_components
from game_compatibility import binding, invoke_game, layout_function, matches_contract
from game_native_contracts import WORLD_AUTH_RVA, world_authority_matches
from map_site_catalog import native_site, resolve_site
from rule_runtime import RuleBindings
from workshop_dlc import value
from workshop_runtime import WorkshopUnavailable


STRUCTURES = ('Wall', 'Tower', 'Castle', 'Farmhouse', 'Lighthouse', 'Wharf',
              'Boat', 'Portal', 'Cabin', 'Baker', 'Ballista', 'FireTower', 'TowerKnight')
TIER_FAMILIES = frozenset(('Wall', 'Tower', 'Castle', 'Farmhouse', 'Lighthouse'))
MAX_BUILDINGS = 2048
# Persistent also registers currency, foliage and characters. Only visit
# building-shaped paths in that registry; payables and kingdom lists are separate.
BUILDING_PATH = re.compile(
    r'wall|tower|castle|farm|stabl|lighthouse|wharf|dock|bridge|mill|cabin|hut|'
    r'portal|camp|house|shop|forge|wreck|boat|statue|windbreaker|obelisk|sphinx|shrine|monument',
    re.IGNORECASE,
)
METHODS = {
    # Actual method sizes for Steam 27203942 (pdata or the next aligned leaf).
    'health': ('Damageable', 'set_hitPoints', (('code', 8),), ('code', 1),
               'set_health', 'send_health'),
    'invulnerable': ('Damageable', 'set_invulnerable', ('System.Boolean',), ('code', 1),
                     'set_invulnerable', 'send_invulnerable'),
    'progress': ('ConstructionBuildingComponent', 'IncrementBuild', (('code', 8),), ('code', 1),
                 'add_build', 'update_build', 'need_build', 'complete_build'),
    'upgrade': ('PayableUpgrade', 'UpgradeNow', (), ('code', 1),
                'upgrade', 'fake_pay', 'upgrade_pay', 'upgrade_prefab'),
    'has_upgrade': ('PayableUpgrade', 'HasUpgrade', (), 'System.Boolean', 'has_upgrade'),
    'wall_max': ('Wall', 'GetTotalMaxHitPoints', (), ('code', 8), 'wall_max'),
}
GAME251_METHODS = {
    # Signed release embeds these address/size/body contracts. Resolved method
    # metadata must agree before an edit is issued.
    'set_health': (0x19d9370, 61, 'e93994686b829c8a50c884e7631c8f0e66d3afa1155c3285b525b0d6246e6233'),
    'send_health': (0x19d7a30, 309, 'e469bc1da1d5a5037464441e02d16784ad4c3711222ad8633a2e54e107706286'),
    'set_invulnerable': (0x19d93b0, 63, '6d0c21666b5c4046896492f2bf56a0b99b870bf9203ad7346a856cdc920aec1d'),
    'send_invulnerable': (0x19d7e40, 276, '2182cf9010d0eb195aca528eedffb721d385bb7f3c3284aed4cece73dae143ed'),
    'add_build': (0x2496d70, 86, 'dfff014c7275afbc416f63ea72efce3bcec5de1f5d928ce8595b2261272e0278'),
    'update_build': (0x2498520, 366, '8bab5477069ffe81e8ac47b31692a11b500b38c78d31485d8f02592d81b81073'),
    'need_build': (0x24989f0, 83, '3b1b7797b5c6b5d5fa40c0ad6c3fe7abe95d7b26512c513a30250044f04d048e'),
    'complete_build': (0x2496520, 682, 'b0b7c69f25d4d12799c2b7d31f16fee783548af340c5de5f7d57ae661ce12f05'),
    'upgrade': (0x1da80e0, 34, '950eabc7c8d75d4558ff42c926c661be3f6853fe4c473a91fb5743a42b0448a5'),
    'fake_pay': (0x1d73fc0, 448, 'b952ab5e3d99e63ab2d72ccf7da6719e5f63c3989c18d431b8a5a46c55eb0fb4'),
    'upgrade_pay': (0x1da5ce0, 6075, '4b7ff53ca199f5925b8a1641aaa7a236e954b554b2dc6950e314fb451047feef'),
    'upgrade_prefab': (0x1da3bf0, 726, '1da7c0382d8f804d750a196eae7e79d3ea4d8c40fc51b1525ca7d0cddd929984'),
    'has_upgrade': (0x1da3ed0, 104, 'ca44b16cd398d2e33eded23e5ed969c19fea59cb247a2ed7707c21007fbe98c6'),
    'wall_max': (0x2111630, 250, 'b29651746910d66d44fd3c0de90db9fcc5083fa9a19d4ba7dfe64fa486a3990a'),
}
OTHER_PAYABLES = {'Payable', 'PayableUpgrade', 'PayableShop', 'PayableSidedShop',
                  'PayableGemChest', 'PayableAssembledBuildSpawner', 'PayableHorn',
                  'CitizenHousePayable', 'BeggarCamp'}
TIERS = re.compile(r'^(Wall|Tower|Castle|Farmhouse|Lighthouse)([0-9]+)(?:_[A-Za-z0-9]+)*$', re.I)


@dataclass(frozen=True)
class Building:
    obj: int
    native: int
    go: int
    scene: int
    prefab: str
    label: str
    kind: str
    x: float
    level: int | None
    hp: int | None
    nominal_hp: int | None
    invulnerable: bool | None
    work: tuple[float, int] | None
    damage: int
    construction: int
    payable: int
    next_name: str
    actions: tuple[str, ...]

    @property
    def identity(self):
        return self.obj, self.native, self.go, self.scene, self.prefab


def next_template(game, runtime, payable):
    obj = pointer(game, runtime, payable, 'nextPrefab')
    go = game.read_ptr(obj + 0x10) if obj else 0
    at = game.read_ptr(go + 0x50) if go else 0
    raw = game.read_mem(at, 160) if at else None
    if runtime.class_name(obj) != 'GameObject' or not raw or b'\0' not in raw:
        return ''
    return raw.split(b'\0', 1)[0].decode('utf-8', errors='replace')


def tier_link(label, other):
    a = TIERS.fullmatch(label.removesuffix('(Clone)'))
    b = TIERS.fullmatch(other)
    return bool(a and b and a[1].casefold() == b[1].casefold() and int(a[2])+1 == int(b[2]))


def upgraded_site(target, row):
    if row.go == target.go or row.kind != target.kind or abs(row.x-target.x) >= .05:
        return False
    name = row.prefab.removesuffix('(Clone)')
    if name == target.next_name:
        return True
    # The game can resolve a plain template to the current campaign variant
    # (Tower3 -> Tower3_bamboo). Require the same suffix as the old building.
    old_name = target.prefab.removesuffix('(Clone)')
    old = TIERS.fullmatch(old_name)
    if not old or not tier_link(old_name, target.next_name):
        return False
    suffix = old_name[old.end(2):]
    return bool(suffix and '_' not in target.next_name and
                name.casefold() == (target.next_name+suffix).casefold())


def building_health(game, runtime, damage):
    if not damage:
        return None, None, None
    usable = number(game, runtime, damage, 'useHitPoints', '<B')
    dead = number(game, runtime, damage, '<isDead>k__BackingField', '<B')
    current = number(game, runtime, damage, '_hitPoints')
    nominal = number(game, runtime, damage, 'initialHitPoints')
    invulnerable = number(game, runtime, damage, '_isInvulnerable', '<B')
    if usable != 1 or dead != 0 or not current or not nominal or not (
            1 <= current <= 1_000_000 and 1 <= nominal <= 1_000_000):
        return None, None, None
    return current, nominal, bool(invulnerable) if invulnerable in (0,1) else None


def construction_points(game, runtime, obj):
    points = number(game, runtime, obj, '_currentBuildPoints', '<f')
    total = number(game, runtime, obj, '_buildPoints')
    if points is None or total is None or not 0 < total <= 1_000_000:
        return None
    return (points,total) if math.isfinite(points) and 0 <= points <= total else None


class BuildingEditor:
    def __init__(self, game, downgrade):
        self.game = game
        self.downgrade = downgrade
        self.demolition = BuildingDemolition(game)
        self.blocked = set()
        self.edit_scope = None

    def environment(self):
        game = self.game
        stamp = scope(game)
        if not stamp[-1] or not game.is_gameplay_ready():
            raise WorkshopUnavailable('请进入可操控的岛屿。')
        runtime = game._get_workshop_runtime()
        managers, kingdom, _, player, _, _, _ = runtime.refresh_scene()
        origin = native_site(game, player)
        if not origin or runtime.class_name(kingdom) != 'Kingdom':
            raise WorkshopUnavailable('岛屿建筑尚未就绪。')
        return runtime, managers, kingdom, origin[1], stamp

    def roster(self, runtime, managers, kingdom):
        game = self.game
        objects = {}
        for field in ('_walls', '_towers', '_farmHouses', '_portals'):
            registry = pointer(game, runtime, kingdom, field)
            for obj in job_collection(game, runtime, registry, 4096) or ():
                objects[obj] = False
        for field in ('<castle>k__BackingField', 'lighthouse', 'wreckPlaceholder'):
            obj = pointer(game, runtime, kingdom, field)
            if obj:
                objects[obj] = False
        pm = game.read_ptr(managers+0x90)
        if runtime.class_name(pm) == 'PayableManager':
            registry = pointer(game, runtime, pm, 'AllPayables') or game.read_ptr(pm+0x20)
            for obj in job_collection(game, runtime, registry, 4096) or ():
                objects.setdefault(obj, True)
        try:
            _, entries = persistent_registry(game, runtime)
        except (RuntimeError, WorkshopUnavailable):
            entries = ()
        for obj in entries:
            path = pointer(game, runtime, obj, 'path')
            if path and BUILDING_PATH.search(string(game, path)):
                objects.setdefault(obj, False)
        return objects

    def describe(self, runtime, obj, scene, from_payables=False):
        game = self.game
        identity = native_site(game, obj, False)
        if not identity or identity[1] != scene:
            return None
        go, _, prefab = identity[:3]
        components = attached_components(game, runtime, obj)
        if not components:
            return None
        converted = self.converted_target(runtime, components, scene)
        kind = converted['converted'] if converted else next(
            (k for k in STRUCTURES if k in components), runtime.class_name(obj))
        native = game.read_ptr(obj+0x10)
        x = game.get_transform_x(obj)
        if not native or x is None or not math.isfinite(x):
            return None
        construct = components.get('ConstructionBuildingComponent', 0)
        payable = components.get('PayableUpgrade', 0)
        if not (construct or kind in STRUCTURES or BUILDING_PATH.search(prefab)):
            if from_payables or kind not in OTHER_PAYABLES:
                return None
        level = number(game, runtime, components.get(kind, 0), 'level')
        if level is not None and not 0 <= level <= 30:
            level = None
        damage = components.get('Damageable', 0)
        hp, maximum, invulnerable = building_health(game, runtime, damage)
        work = construction_points(game, runtime, construct)
        next_name = next_template(game, runtime, payable) if payable else ''
        actions = []
        rules = binding(game)
        if rules.native_layout == 3 and native_site(game, obj):
            if hp is not None and (kind in STRUCTURES or construct):
                actions.extend(('health', 'restore'))
                if invulnerable is not None:
                    actions.append('invulnerable')
            if (kind in TIER_FAMILIES and level is not None and next_name
                    and tier_link(prefab, next_name) and (work is None or work[0] >= work[1])):
                actions.append('upgrade')
        if rules.native_layout == 3 and work and work[0] < work[1] and (
                number(game, runtime, construct, '_hasStarted', '<B') == 1
                and pointer(game, runtime, construct, '_scaffolding')):
            actions.extend(('progress', 'finish'))
            if kind in ('Wall', 'Tower') and self.downgrade._inspect(
                    runtime, components[kind], kind, scene, construction_pending=True):
                actions.append('cancel_construction')
        # Expose existing verified transitions on the same per-object selector.
        if rules.classic_writes:
            if converted:
                actions.append('downgrade')
            elif kind in ('Wall','Tower') and self.downgrade._inspect(runtime, components[kind], kind, scene):
                actions.extend(('downgrade','demolish'))
        result = resolve_site(kind,prefab)
        label = converted['name'] if converted else result[0] if result else prefab.removesuffix('(Clone)') or kind
        if native_site(game, obj, False) != identity or game.read_ptr(obj+0x10) != native:
            return None
        return Building(obj,native,go,scene,prefab,label,kind,x,level,
                        hp,maximum,invulnerable,work,damage,construct,payable,next_name,tuple(actions))

    def converted_target(self, runtime, components, scene):
        persistent = components.get('Persistent')
        if persistent and BRANCHES.keys() & components.keys():
            return self.downgrade.converted_towers.inspect(runtime, persistent, scene)
        return None

    def snapshot(self):
        runtime, managers, kingdom, scene, stamp = self.environment()
        buildings = {}
        for obj, from_payables in self.roster(runtime, managers, kingdom).items():
            row = self.describe(runtime, obj, scene, from_payables)
            if row is not None and (row.go not in buildings or len(row.actions)>len(buildings[row.go].actions)):
                buildings[row.go] = row
            if len(buildings) >= MAX_BUILDINGS:
                break
        if scope(self.game) != stamp:
            raise WorkshopUnavailable('岛屿已变化，请重新读取建筑。')
        return stamp, tuple(sorted(buildings.values(), key=lambda row: row.x))

    def authority(self, runtime, kingdom):
        from workshop_play import has_local_second_player
        if (not world_authority_matches(self.game) or not invoke_game(runtime,WORLD_AUTH_RVA)
                or invoke_game(runtime,0x6A03D0) & 0xFF or has_local_second_player(runtime,kingdom)):
            raise WorkshopUnavailable('建筑编辑需要本地单人世界权限。')

    def method(self, bindings, obj, key):
        owner, method, args, result, expected, *also = METHODS[key]
        game = self.game
        for item in (expected,*also):
            rva, size, digest = GAME251_METHODS[item]
            body = game.read_mem(layout_function(game, game.module_base, rva), size)
            if not matches_contract(game, body, digest):
                raise WorkshopUnavailable('建筑操作入口在当前构建未匹配。')
        info = bindings.method_info(game.read_ptr(obj),method,len(args),
                                    parameters=args,owner=('',owner),returns=result)
        if bindings.runtime.ptr(info) != layout_function(game, game.module_base, GAME251_METHODS[expected][0]):
            raise WorkshopUnavailable('建筑操作方法与核对的入口不一致。')
        return info

    def apply(self, target, stamp, action, requested=None):
        game = self.game
        if scope(game) != stamp:
            raise WorkshopUnavailable('岛屿已变化，请重新选择建筑。')
        runtime, _, kingdom, scene, current = self.environment()
        self.authority(runtime, kingdom)
        fresh = self.describe(runtime,target.obj,scene)
        if current != stamp or fresh is None or fresh.identity != target.identity:
            raise WorkshopUnavailable('建筑已被替换或回收，请重新读取。')
        if action not in fresh.actions:
            raise WorkshopUnavailable('建筑状态已变化，这项操作当前不可用。')
        if fresh.level != target.level or fresh.next_name != target.next_name:
            raise WorkshopUnavailable('建筑等级或下级模板已变化，请重新读取。')
        if self.edit_scope != stamp:
            self.edit_scope = stamp
            self.blocked.clear()
        if fresh.identity in self.blocked:
            raise WorkshopUnavailable('这座建筑的上次操作尚未确认，请先核对游戏。')
        components = attached_components(game,runtime,fresh.obj)
        if action == 'cancel_construction':
            actual = self.downgrade._inspect(runtime, components[fresh.kind], fresh.kind, scene,
                                             construction_pending=True)
            if actual is None:
                raise WorkshopUnavailable('建筑已完工或原模板不再适用。')
            ok, message = self.downgrade._downgrade(actual, stamp, construction_pending=True)
            return ok, message + (' · 工匠任务已释放。原付款未记录，仅撤单。' if ok else '')
        if action in ('downgrade','demolish'):
            service = self.downgrade if action == 'downgrade' else self.demolition
            if fresh.kind in BRANCHES:
                actual = self.converted_target(runtime, components, scene)
            else:
                component = components.get(fresh.kind)
                actual = service._inspect(runtime, component, fresh.kind, scene) if component else None
            if actual is None:
                raise WorkshopUnavailable('建筑不能执行该等级或拆除操作。')
            return (service.downgrade if action == 'downgrade' else service.demolish)(actual,stamp)

        bindings = RuleBindings(game)
        if action == 'upgrade':
            return self.upgrade(runtime,bindings,fresh,stamp)
        if action in ('progress','finish'):
            previous,total = fresh.work
            amount = math.ceil(total-previous) if action=='finish' else requested
            if type(amount) is not int or not 1 <= amount <= total:
                raise WorkshopUnavailable(f'请输入 1–{total} 点施工量。')
            info = self.method(bindings,fresh.construction,'progress')
            runtime.managed_info(fresh.construction,info,amount)
            if scope(game) != stamp:
                raise WorkshopUnavailable('施工已提交，场景已变更，请核对游戏。')
            points = construction_points(game,runtime,fresh.construction)
            if points is not None and points[0] >= min(total,previous+amount)-.001:
                return True, f'{fresh.label} · 施工 {points[0]:g}/{total}'
            if action == 'finish' and native_site(game, fresh.obj):
                updated = self.describe(runtime,fresh.obj,scene)
                if updated and updated.work and updated.work[0]>=updated.work[1]:
                    return True, f'{fresh.label} · 已完工'
            return False, '施工已提交，结果尚未读回。'

        if fresh.kind=='Wall' and game.core.Core_GetCheat(6):
            raise WorkshopUnavailable('请先关闭城墙坚不可摧，再单独编辑这座城墙。')
        if action == 'invulnerable':
            if type(requested) is not bool:
                raise WorkshopUnavailable('请选择是否免受伤害。')
            info = self.method(bindings,fresh.damage,'invulnerable')
            runtime.managed_info(fresh.damage,info,requested)
            if scope(game)==stamp and number(game,runtime,fresh.damage,'_isInvulnerable','<B')==int(requested):
                return True, '该建筑已设为免伤。' if requested else '该建筑已恢复受伤。'
            return False, '免伤设置已提交，结果尚未读回。'
        maximum = fresh.nominal_hp
        if fresh.kind=='Wall':
            wall=components['Wall']
            self.method(bindings,wall,'wall_max')
            maximum=value(runtime,wall,'GetTotalMaxHitPoints')
        amount = maximum if action == 'restore' else requested
        if type(amount) is not int or not 1 <= amount <= maximum <= 1_000_000:
            raise WorkshopUnavailable(f'当前耐久范围为 1–{maximum}。')
        info = self.method(bindings,fresh.damage,'health')
        runtime.managed_info(fresh.damage,info,amount)
        if scope(game)==stamp and number(game,runtime,fresh.damage,'_hitPoints')==amount:
            return True, f'{fresh.label} · 耐久 {amount}/{maximum}'
        return False, '耐久修改已提交，结果尚未读回。'

    def upgrade(self,runtime,bindings,target,stamp):
        game=self.game
        # Native upgrade performs prefab replacement and registrations. Only
        # offer a verified forward link within this building's own family.
        self.method(bindings,target.payable,'has_upgrade')
        if not value(runtime,target.payable,'HasUpgrade',fmt='<?'):
            raise WorkshopUnavailable('这个建筑没有可用的下一级。')
        if (number(game,runtime,target.payable,'forceBlockPayment','<B') != 0
                or number(game,runtime,target.payable,'blockPaymentUpgrade','<B') != 0):
            raise WorkshopUnavailable('该建筑的原版升级目前被锁定。')
        info = self.method(bindings,target.payable,'upgrade')
        if (scope(game)!=stamp or native_site(game,target.obj) is None
                or game.read_ptr(target.obj+0x10)!=target.native
                or next_template(game,runtime,target.payable)!=target.next_name):
            raise WorkshopUnavailable('建筑或下一级模板已变化。')
        if len(self.blocked)>=MAX_BUILDINGS:
            raise WorkshopUnavailable('本岛有较多建筑操作待确认，请重新进入地图。')
        self.blocked.add(target.identity)
        runtime.managed_info(target.payable,info)
        if scope(game)!=stamp:
            return False,'升级已提交，场景已变化。'
        # A successor can be present as construction before a Wall or Tower
        # enters its completed registry. Read the replacement at this site.
        current,rows=self.snapshot()
        if current!=stamp:
            return False,'升级已提交，场景已变化。'
        candidates=[row for row in rows if upgraded_site(target,row)]
        if len(candidates)==1:
            self.blocked.discard(target.identity)
            return True,f'{target.label} · 已生成下一级建筑。'
        return False,'升级已提交，等待游戏生成下一级。请核对本岛建筑。'
