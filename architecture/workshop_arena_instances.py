"""Track and retire only the arena spawns that can still be identified."""
from dataclasses import dataclass
import struct

from game_compatibility import layout_function
from workshop_dlc import value
from workshop_runtime import WorkshopUnavailable


POOL_CLASS = 1737                 # Assembly-CSharp.dll, Steam 2.5.1 build 27203942
POSTBOX_CLASS = 1381
DYNAMIC_RPC = 1
MAX_TRACKED_SPAWNS = 4096


@dataclass(frozen=True)
class ArenaInstance:
    key: str
    obj: int
    native: int
    pool: int
    identity: tuple


class ArenaInstances:
    def __init__(self, runtime):
        self.runtime = runtime
        self.instances = {}
        self.methods = {}
        self.pending = None
        self.last_removed = None

    def _type(self, debug, index, name):
        runtime = self.runtime
        image = runtime.ptr(runtime.ptr(debug))
        klass = runtime.api('il2cpp_image_get_class', image, index)
        if not klass or runtime.text(runtime.ptr(klass + 0x10)) != name or runtime.ptr(klass) != image:
            raise WorkshopUnavailable('游戏回收接口尚未验证。')
        return klass

    def _pool_methods(self, debug):
        if not self.methods:
            runtime = self.runtime
            pool = self._type(debug, POOL_CLASS, 'Pool')
            postbox = self._type(debug, POSTBOX_CLASS, 'NetworkPostbox')
            methods = {}
            for key, native_class, name, count, rva in (
                ('pool', pool, 'GetPoolByInstance', 1, 0x1E5AAB0),
                ('destroy', pool, 'DespawnOrDestroyImmediate', 1, 0x1E56580),
                ('header', postbox, 'GetHeaderFromDynamicObject', 2, 0x1D10EB0),
                ('lookup', postbox, 'GetHeaderFromID', 2, 0x1D112B0),
            ):
                info = runtime.class_method_info(native_class, name, count)
                if runtime.ptr(info) != layout_function(runtime.game, runtime.base, rva):
                    raise WorkshopUnavailable('游戏回收接口尚未验证。')
                methods[key] = info
            methods['postbox'] = postbox
            self.methods = methods
        return self.methods

    def _postbox(self, methods):
        runtime = self.runtime
        static = runtime.ptr(methods['postbox'] + 0xB8)
        obj = runtime.ptr(static) if static else 0
        if obj and runtime.ptr(obj) == methods['postbox']:
            return obj
        raise WorkshopUnavailable('对象登记尚未准备好。')

    def _rpc_id(self, header, obj):
        runtime = self.runtime
        if (header and runtime.class_name(header) == 'CRPCHeader' and runtime.ptr(header + 0x18) == obj
                and runtime.read(header + 0x30, 4) == struct.pack('<i', DYNAMIC_RPC)):
            raw = runtime.read(header + 0x10, 4)
            if len(raw) == 4:
                key, = struct.unpack('<i', raw)
                if 0 <= key <= 0x7FFF:
                    return key
        return None

    def remember(self, debug, key, obj, native, *, previous=None):
        runtime = self.runtime
        methods = self._pool_methods(debug)
        pool = runtime.managed_info(0, methods['pool'], obj)
        if pool:
            postbox = self._postbox(methods)
            header = runtime.managed_info(postbox, methods['header'], obj, 1)
            sync_id = self._rpc_id(header, obj)
            if sync_id is None:
                return False
            identity = (header, sync_id)
        else:
            instance_id = value(runtime, obj, 'GetInstanceID')
            if not instance_id:
                return False
            identity = (instance_id,)
        if runtime.ptr(obj + 0x10) != native:
            return False
        if previous is not None:
            if (previous is not self.last_removed or previous.key != key or previous.pool != pool
                    or (previous.obj, previous.native) != (obj, native) or obj in self.instances):
                return False
            # 2.5.4 pools may retain the RPC identity across a recycle. Only a
            # direct inactive -> active receipt with live registration qualifies.
            if previous.identity == identity and (not pool or not self.active(methods, previous)):
                return False
            self.last_removed = None
        self.instances.pop(obj, None)
        if len(self.instances) >= MAX_TRACKED_SPAWNS:
            self.instances.pop(next(iter(self.instances)))
        self.instances[obj] = ArenaInstance(key, obj, native, pool, identity)
        return True

    def forget(self, unit):
        if self.instances.get(unit.obj) is unit:
            del self.instances[unit.obj]

    def active(self, methods, unit):
        runtime = self.runtime
        runtime.check_scene()
        if runtime.ptr(unit.obj + 0x10) != unit.native or runtime.class_name(unit.obj) != 'GameObject':
            return False
        if not value(runtime, unit.obj, 'get_activeInHierarchy', fmt='<?'):
            return False
        if unit.pool:
            header, sync_id = unit.identity
            current = runtime.managed_info(self._postbox(methods), methods['lookup'], sync_id, DYNAMIC_RPC)
            return current == header and self._rpc_id(current, unit.obj) == sync_id
        return (runtime.managed_info(0, methods['pool'], unit.obj) == 0 and
                value(runtime, unit.obj, 'GetInstanceID') == unit.identity[0])

    def despawn(self, methods, unit):
        runtime = self.runtime
        if unit.pool:
            manager = runtime.ptr(runtime.game.get_managers_inst() + 0x108)
            if runtime.class_name(manager) != 'PoolManager' or not runtime.ptr(manager + 0x10):
                raise WorkshopUnavailable('游戏回收接口尚未验证。')
            info = runtime.method_info(manager, 'DespawnObjectFromNetwork', 1)
            if runtime.ptr(info) != layout_function(runtime.game, runtime.base, 0x1E52700):
                raise WorkshopUnavailable('游戏回收接口尚未验证。')
            runtime.managed_info(manager, info, unit.identity[1])
        else:
            runtime.managed_info(0, methods['destroy'], unit.obj)
