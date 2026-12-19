"""Typed access to the game's existing developer tools and current-scene prerequisites."""
import ctypes as C
import math
import struct
import time
import logging
from game_native_contracts import SPAWN_PREFAB_RVA, WORLD_AUTH_RVA
from game_compatibility import (CORE_GAME_FILES, HUD_ONLY_ACTION, binding, binding_profile,
                                game_switch, invoke_game, known_function, layout_function, write_slot)
from remote_scratch import RemoteScratch, tracked_call
from win32_bindings import configure_memory_api
from workshop_commands import COMMAND_METHODS, DLC_COMMANDS
from workshop_switches import STATIC_SWITCHES, SWITCH_LABELS

# Generated money and physical purse display conflict with capacity accounting.
CAPACITY_BLOCKED_COMMANDS = {'OLY_MAX_CURRENCY', 'VIS_COINBAG_TOGGLE', 'RULE_AUTO_DROP_COINS'}


class WorkshopUnavailable(RuntimeError):
    pass


class WorkshopWriteUnconfirmed(WorkshopUnavailable):
    """A posted main-thread action may already have changed the game."""


class WorkshopSceneChanged(WorkshopUnavailable):
    """The action's map is no longer ready or no longer the same."""


SCENE_LOADING = '岛屿正在载入，进入岛屿后再试'
SCENE_CHANGED = '岛屿已切换，请在当前岛重新操作'


def bind_scene_task(game, operation):
    """Capture on user submission, verify once on execution; not a HUD poll."""
    pid = game.pid
    generation = getattr(game, '_process_generation', 0)
    feature_epoch = getattr(game, '_feature_epoch', 0)
    scope = game.scene_identity()
    def run():
        if (pid != game.pid or generation != getattr(game, '_process_generation', 0)
                or feature_epoch != getattr(game, '_feature_epoch', 0)):
            raise WorkshopUnavailable('游戏连接或设置已变化，请重新操作')
        current = game.scene_identity()
        if not current or current != scope:
            raise WorkshopSceneChanged(SCENE_CHANGED if current else SCENE_LOADING)
        return operation()
    return run


class WorkshopRuntime:
    def __init__(self, game):
        configure_memory_api()
        self.game = game
        self.pid = game.pid
        self._process_scope = getattr(game, '_process_generation', 0)
        self.core = game.core
        self.base = self.core.Core_GetModuleBase()
        self.debug = 0
        self._scene_scope = game.scene_identity()
        self._exports = None
        self._debug_type_index = None
        self._fields = {}
        self._methods = {}
        self._resume_scale = 1.0
        self._calendar_ready_at = 0.0
        self._endless_origin = None
        self._switch_fields = {}
        c = self.core
        c.Core_SetBridgeContext.argtypes = [C.POINTER(C.c_uint64), C.c_int]
        c.Core_SetBridgeContext.restype = None
        c.Core_IsValidPtr.argtypes = [C.c_uint64]
        c.Core_IsValidPtr.restype = C.c_int
        c.Core_BindDebugTools.argtypes = [C.c_uint64]
        c.Core_BindDebugTools.restype = C.c_int
        c.Core_CallMainThreadFloat.argtypes = [C.c_uint64, C.c_float, C.c_int]
        c.Core_CallMainThreadFloat.restype = C.c_int
        c.Core_CallMainThreadMethod3.argtypes = [C.c_uint64] * 4
        c.Core_CallMainThreadMethod3.restype = C.c_int
        c.Core_CallMainThreadResult.argtypes = [C.c_uint64, C.c_uint64, C.c_uint64, C.c_int, C.POINTER(C.c_uint64)]
        c.Core_CallMainThreadResult.restype = C.c_int
        c.Core_CallMainThreadGetFloat.argtypes = [C.c_uint64, C.c_uint64, C.POINTER(C.c_float)]
        c.Core_CallMainThreadGetFloat.restype = C.c_int
        c.Core_CallMainThreadMethod4.argtypes = [C.c_uint64] * 5 + [C.POINTER(C.c_uint64)]
        c.Core_CallMainThreadMethod4.restype = C.c_int

    def invalidate_scene(self, process=False):
        self.debug = 0
        self._scene_scope = None
        self._switch_fields.clear()
        if process:
            self._fields.clear()
            self._methods.clear()
            self._exports = None
            self._debug_type_index = None
        self._resume_scale = 1.0
        self._endless_origin = None

    def record_failure(self, operation, status):
        # Only failure paths enter here. No steady HUD work, file hashing or uploads.
        events = getattr(self.game, '_execution_diagnostics', None)
        if events is None: events = self.game._execution_diagnostics = []
        detail = self.game.get_core_status() if hasattr(self.game, 'get_core_status') else ''
        event = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'operation': operation,
            'status': status, 'scene_generation': getattr(self.game, '_scene_generation', 0), 'core_status': detail}
        expected=(operation,status) in (('scene_check',-3),('process_restarted',-5))
        event.update(expected_transition=expected,classification='expected_cancellation' if expected else 'execution_failure')
        key = (operation, status, detail)
        now = time.monotonic()
        if key == getattr(self, '_last_failure_key', None) and now-getattr(self, '_last_failure_time', 0)<5: return
        self._last_failure_key, self._last_failure_time = key, now
        events.append(event)
        del events[:-40]
        if now-getattr(self, '_last_failure_log_time', 0)<5: return
        self._last_failure_log_time = now
        logger=logging.getLogger('KingdomTrainer')
        logger.log(logging.INFO if expected else logging.WARNING,
            '[%s] operation=%s status=%s generation=%s core=%s',
            'EXECUTION_CANCELLED' if expected else 'EXECUTION_FAILED',operation,status,event['scene_generation'],detail)

    def check_process(self):
        if getattr(self.game, '_process_generation', 0) != getattr(self, '_process_scope', 0):
            self.invalidate_scene(process=True)
            self.record_failure('process_restarted', -5)
            raise WorkshopUnavailable('游戏进程已重启，旧指令已取消，请重新操作')

    def check_scene(self):
        self.check_process()
        current = self.game.scene_identity()
        if not current or current != self._scene_scope:
            self.invalidate_scene()
            self.record_failure('scene_check', -3)
            raise WorkshopSceneChanged(SCENE_CHANGED if current else SCENE_LOADING)
        context = (C.c_uint64 * 7)(*current)
        self.core.Core_SetBridgeContext(context, 7)

    def refresh_scene(self):
        self.check_process()
        current = self.game.scene_identity()
        if not current:
            raise WorkshopSceneChanged(SCENE_LOADING)
        if current != self._scene_scope:
            self.invalidate_scene()
            self._scene_scope = current
        return current

    def read(self, address, size):
        buf = C.create_string_buffer(size)
        return buf.raw if address and self.core.Core_ReadProcessMem(address, buf, size) else b''

    def ptr(self, address):
        return self.core.Core_ReadPtr(address) if address else 0

    def text(self, address):
        return self.read(address, 128).split(b'\0')[0].decode('utf-8', errors='replace')

    def class_name(self, obj):
        return self.text(self.ptr(self.ptr(obj) + 0x10)) if obj else ''

    def exports(self):
        if self._exports is not None:
            return self._exports
        dos = self.read(self.base, 64)
        if dos[:2] != b'MZ':
            raise WorkshopUnavailable('游戏运行时尚未准备好')
        nt = self.base + struct.unpack_from('<I', dos, 0x3C)[0]
        header = self.read(nt, 160)
        directory = self.read(self.base + struct.unpack_from('<I', header, 136)[0], 40)
        _, count, funcs, names, ordinals = struct.unpack_from('<5I', directory, 20)
        if not 0 < count < 10000:
            raise WorkshopUnavailable('当前游戏版本的运行时接口不受支持')
        result = {}
        for i in range(count):
            name = self.text(self.base + self.core.Core_ReadInt(self.base + names + i * 4))
            ordinal = struct.unpack('<H', self.read(self.base + ordinals + i * 2, 2))[0]
            result[name] = self.core.Core_ReadInt(self.base + funcs + ordinal * 4)
        self._exports = result
        return result

    def invoke(self, rva, *args):
        if not binding(self.game).classic_writes:
            raise WorkshopUnavailable(HUD_ONLY_ACTION)
        self.check_scene()
        if len(args) > 2:
            status = tracked_call(self.core.Core_CallMainThreadMethod3, rva, *[int(x) & 0xFFFFFFFFFFFFFFFF for x in args])
            result = 0
        else:
            value = C.c_uint64()
            values = list(args) + [0, 0]
            status = tracked_call(self.core.Core_CallMainThreadResult, 
                rva, int(values[0]) & 0xFFFFFFFFFFFFFFFF, int(values[1]) & 0xFFFFFFFFFFFFFFFF,
                2 if len(args) == 2 else 1, C.byref(value))
            result = value.value
        if status != 1:
            self.record_failure(f'invoke_rva_{rva:X}', status)
            raise WorkshopUnavailable('指令未确认完成（状态 %s）；超时可能仍在执行，请勿连续重试' % status)
        return result

    def api(self, name, *args):
        rva = self.exports().get(name)
        if rva is None:
            raise WorkshopUnavailable('当前游戏版本缺少所需运行时接口')
        return self.invoke(rva, *args)

    def method_info(self, obj, name, count):
        return self.class_method_info(self.ptr(obj), name, count)

    def class_method_info(self, klass, name, count):
        for _ in range(8):
            if not klass:
                break
            key = (klass, name, count)
            if key in self._methods:
                return self._methods[key]
            table = self.ptr(klass + 0x98)
            for i in range(1024):
                info = self.ptr(table + 8 * i)
                if not info or self.ptr(info + 0x20) != klass:
                    continue
                if self.core.Core_ReadByte(info + 0x52) == count and self.text(self.ptr(info + 0x18)) == name:
                    self._methods[key] = info
                    return info
            klass = self.ptr(klass + 0x58)
        raise WorkshopUnavailable(f'当前游戏版本未提供 {name} 接口')

    def method(self, obj, name, count):
        return self.ptr(self.method_info(obj, name, count)) - self.base

    def managed(self, obj, name, *arguments):
        """Invoke with IL2CPP's exception boundary, using typed argument storage."""
        info = self.method_info(obj, name, len(arguments))
        return self.managed_info(obj, info, *arguments)

    def managed_rva(self, obj, rva, *arguments):
        address = known_function(self.game, self.base, rva)
        klass = self.ptr(obj)
        for _ in range(8):
            if not klass:
                break
            table = self.ptr(klass + 0x98)
            for i in range(1024):
                info = self.ptr(table + i * 8)
                if info and self.ptr(info + 0x20) == klass and self.ptr(info) == address:
                    if self.core.Core_ReadByte(info + 0x52) == len(arguments):
                        return self.managed_info(obj, info, *arguments)
            klass = self.ptr(klass + 0x58)
        raise WorkshopUnavailable('当前游戏版本缺少此功能的原生接口')

    def managed_info(self, obj, info, *arguments):
        if not binding(self.game).classic_writes:
            raise WorkshopUnavailable(HUD_ONLY_ACTION)
        if len(arguments) > 7:
            raise WorkshopUnavailable('指令参数过多，已取消')
        self.check_scene()
        kernel = configure_memory_api()
        handle = self.core.Core_GetProcessHandle()
        # SpawnPrefab takes an empty Nullable<Vector3> by value. Give each
        # value independent aligned storage without changing reference passing.
        stride = 16 if any(isinstance(arg, bytes) for arg in arguments) else 8
        storage, exception_slot = 64, 64 + 7 * stride
        size = exception_slot + 8
        with RemoteScratch(self.game, size, '无法准备原生指令', kernel=kernel, handle=handle, error=WorkshopUnavailable) as buf:
            data = bytearray(size)
            parameters = self.ptr(info + 0x30)
            for i, value in enumerate(arguments):
                kind = self.ptr(parameters + i*8)
                if not kind:
                    raise WorkshopUnavailable('无法确认参数类型，指令已取消')
                code = self.core.Core_ReadByte(kind + 0xA)
                byref = bool(self.core.Core_ReadInt(kind + 8) & 0x40000000) if kind else False
                reference = code in (0x0E, 0x12, 0x14, 0x15, 0x1C, 0x1D) and not byref
                # il2cpp_runtime_invoke requires references directly; only
                # primitive/value parameters point at their value storage.
                if isinstance(value, bytes):
                    # Nullable<Vector3> is IL2CPP GENERICINST, but SpawnPrefab
                    # expects this particular argument as a value type.
                    present = (binding(self.game).native_layout == 3 and len(value) == 16
                               and value[:4] == b'\x01\0\0\0'
                               and all(math.isfinite(axis) for axis in struct.unpack_from('<3f', value, 4)))
                    spawn_vector = (self.ptr(info) == known_function(self.game, self.base, SPAWN_PREFAB_RVA)
                                    and i == 2 and (value == bytes(16) or present))
                    purse_vector = (binding(self.game).native_layout == 3 and i == 0 and code == 0x11
                                    and self.ptr(info) == layout_function(self.game, self.base, 0x89C41E0) and len(value) == 12
                                    and all(0 < axis <= 10 for axis in struct.unpack('<3f', value)))
                    if byref or not (spawn_vector or purse_vector):
                        raise WorkshopUnavailable('游戏值参数不符合原版定义，指令已取消')
                    reference = False
                if reference and value and not self.core.Core_IsValidPtr(int(value)):
                    raise WorkshopUnavailable('游戏对象参数无效，指令已取消')
                offset = storage + i * stride
                pointer = int(value) if reference else buf + offset
                struct.pack_into('<Q', data, i * 8, pointer)
                if isinstance(value, float):
                    struct.pack_into('<f', data, offset, value)
                elif not isinstance(value, bytes):
                    struct.pack_into('<q', data, offset, int(value))
                else:
                    data[offset:offset + len(value)] = value
            block = C.create_string_buffer(bytes(data))
            if not self.core.Core_WriteProcessMem(buf, block, size):
                raise WorkshopUnavailable('无法准备原生参数')
            result = C.c_uint64()
            status = tracked_call(self.core.Core_CallMainThreadMethod4, 
                self.exports()['il2cpp_runtime_invoke'], info, obj,
                buf if arguments else 0, buf + exception_slot, C.byref(result))
            if status != 1:
                self.record_failure('managed_invoke', status)
                error = WorkshopWriteUnconfirmed if status == 0 else WorkshopUnavailable
                raise error('指令未确认完成（状态 %s）；超时可能仍在执行，请勿连续重试' % status)
            if self.ptr(buf + exception_slot):
                raise WorkshopWriteUnconfirmed('当前场景缺少此功能所需对象，原生指令未完整完成，请勿连续重试')
            return result.value

    def fields(self, obj):
        klass = self.ptr(obj)
        if not klass:
            return {}
        if klass in self._fields:
            return self._fields[klass]
        owner = klass
        result = {}
        for _ in range(8):
            if not klass:
                break
            table = self.ptr(klass + 0x80)
            for i in range(256):
                field = table + i * 32
                if not table or self.ptr(field + 0x10) != klass:
                    break
                offset = struct.unpack('<i', self.read(field + 0x18, 4))[0]
                if offset >= 0:
                    result[self.text(self.ptr(field))] = offset
            klass = self.ptr(klass + 0x58)
        # A class can be visible before its field table has been initialized.
        if result:
            self._fields[owner] = result
        return result

    def field(self, obj, name):
        offset = self.fields(obj).get(name)
        if offset is None:
            raise WorkshopUnavailable('当前游戏版本的对象结构不受支持')
        return obj + offset

    def get_float(self, rva, obj=0):
        if not binding(self.game).classic_writes:
            raise WorkshopUnavailable(HUD_ONLY_ACTION)
        self.check_scene()
        value = C.c_float()
        address = binding(self.game).rva(rva)
        status = tracked_call(self.core.Core_CallMainThreadGetFloat, address, obj, C.byref(value))
        if status != 1 or not math.isfinite(value.value):
            self.record_failure(f'get_float_rva_{rva:X}', status if status != 1 else 'non_finite')
            raise WorkshopUnavailable('未能读取当前游戏状态')
        return value.value

    def float_call(self, rva, value, static=False):
        if not binding(self.game).classic_writes:
            raise WorkshopUnavailable(HUD_ONLY_ACTION)
        self.check_scene()
        address = binding(self.game).rva(rva)
        status = tracked_call(self.core.Core_CallMainThreadFloat, address, float(value), int(static))
        if status != 1:
            self.record_failure(f'float_call_rva_{rva:X}', status)
            raise WorkshopUnavailable('指令未确认完成，请勿连续重试（状态 %s）' % status)

    def array(self, obj):
        size = self.core.Core_ReadInt(obj + 0x18) if obj else 0
        if not 0 <= size <= 10000:
            raise WorkshopUnavailable('游戏对象列表未准备好')
        return [self.ptr(obj + 0x20 + i * 8) for i in range(size)]

    def _workshop_type(self, image):
        from game_adaptation_metadata import workshop_class_index
        from game_fingerprint import process_directory

        report = self.game.fingerprint_report or {}
        compatibility = report.get('compatibility') or {}
        digest = (report.get('files', {}).get(CORE_GAME_FILES[-1]) or {}).get('sha256')
        if not compatibility.get('verified') or not digest:
            raise WorkshopUnavailable('当前游戏版本的开发者控制台不受支持')
        cached = self._debug_type_index
        if cached and cached[0] == digest:
            index = cached[1]
        else:
            family = compatibility.get('binding_family')
            profile = binding_profile(family) if family else None
            # These two archived metadata tables both identify DebugTools at 607.
            if family in ('ktc-game247-original', 'ktc-game247-relocated') and profile and digest == profile['metadata_sha256']:
                index = 607
            else:
                try:
                    index = workshop_class_index(process_directory(self.pid), digest)
                except OSError:
                    index = None
            if index is None:
                raise WorkshopUnavailable('当前游戏版本的开发者控制台不受支持')
        self.check_scene()
        klass = self.api('il2cpp_image_get_class', image, index)
        if not klass or self.text(self.ptr(klass + 0x10)) != 'DebugTools':
            raise WorkshopUnavailable('当前游戏版本的开发者控制台不受支持')
        self._debug_type_index = digest, index
        return klass

    def ensure_debug(self):
        self.refresh_scene()
        if self.debug and self.core.Core_IsValidPtr(self.ptr(self.debug + 0x10)):
            if self.core.Core_BindDebugTools(self.debug) == 1:
                self._normalize_fps_panel(self.debug)
                self.refresh_camera()
                return self.debug
        kernel = configure_memory_api()
        handle = self.core.Core_GetProcessHandle()
        with RemoteScratch(self.game, 128, '无法准备控制台初始化', kernel=kernel, handle=handle, error=WorkshopUnavailable) as buffer:
            domain = self.api('il2cpp_domain_get')
            images = self.api('il2cpp_domain_get_assemblies', domain, buffer)
            count = self.ptr(buffer)
            if not 0 < count < 256:
                raise WorkshopUnavailable('游戏程序集尚未准备好')
            image = 0
            for i in range(count):
                candidate = self.api('il2cpp_assembly_get_image', self.ptr(images + i * 8))
                if self.text(self.api('il2cpp_image_get_name', candidate)) == 'Assembly-CSharp.dll':
                    image = candidate
                    break
            if not image:
                raise WorkshopUnavailable('未找到游戏控制台程序集')
            klass = self._workshop_type(image)
            parent = self.ptr(klass + 0x58)
            fields = self.ptr(parent + 0xB8)
            debug = self.ptr(fields)
            created = False
            if not debug or self.class_name(debug) != 'DebugTools' or not self.ptr(debug + 0x10):
                debug = 0
                managed_type = self.api('il2cpp_type_get_object', self.api('il2cpp_class_get_type', klass))
                objects = self.array(invoke_game(self, 0x2E1DC30, managed_type))
                for candidate in objects:
                    if self.class_name(candidate) != 'DebugTools' or not self.ptr(candidate + 0x10):
                        continue
                    go = invoke_game(self, 0x2E23850, candidate)
                    scene = self.invoke(self.method(go, 'get_scene', 0), go) & 0xFFFFFFFF
                    if 0 < scene < 1000000:
                        debug = candidate
                        break
                template = next((obj for obj in objects if self.class_name(obj) == 'DebugTools' and self.ptr(obj + 0x10)), 0)
                if not template:
                    raise WorkshopUnavailable('当前游戏未加载原生控制台模板')
                # Clone the game's serialized prefab; a bare AddComponent would lack
                # its UI references and cause null-reference exceptions in handlers.
                if not debug:
                    debug = invoke_game(self, 0x2E2EBE0, template)
                    created = True
            if not debug or self.class_name(debug) != 'DebugTools':
                raise WorkshopUnavailable('原生控制台创建失败')
            go = invoke_game(self, 0x2E23850, debug)
            # Keep MonoBehaviour Update disabled, but its GameObject active so
            # native boat/cave/build coroutines can run. Update requires the
            # console's input player and toggle list, absent in the release prefab.
            self.managed(debug, 'set_enabled', 0)
            controls = self.ptr(debug + 0x40)
            if controls:
                self.managed(controls, 'SetActive', 0)
            self.managed(go, 'SetActive', 1)
            # The first activation runs Awake, which deactivates this GameObject.
            self.managed(go, 'SetActive', 1)
            if created:
                self._remove_owned_debug_start_listener(debug)
            if self.core.Core_BindDebugTools(debug) != 1:
                raise WorkshopUnavailable('原生控制台单例尚未准备好')
            self.debug = debug
            # Awake activates serialized FPS children even though _showFPS is
            # false. Apply the requested visibility before publishing this object.
            self._apply_fps_visibility(debug, getattr(self, '_fps_desired', False))
            self._fps_visibility_scope=(debug,self._scene_scope)
            self.refresh_camera()
            return debug

    def _remove_owned_debug_start_listener(self, debug):
        # Awake adds a static Game.OnGameStart handler. The game's OnDestroy
        # removes its other listeners, but leaves this one pointing at dead UI.
        root = self.ptr(self.field(self.game.get_managers_inst(), 'game'))
        event_offset = self.fields(root).get('OnGameStart') if self.class_name(root) == 'Game' else None
        statics = self.ptr(self.ptr(root) + 0xB8) if event_offset == 8 else 0
        if not statics:
            raise WorkshopUnavailable('无法校验工坊组件的换岛回调')
        callback = self.base + self.method(debug, 'OnGameStartedHandler', 0)
        remover = self.method_info(root, 'remove_OnGameStart', 1)

        def owned_listeners():
            event = self.ptr(statics + event_offset)
            if not event:
                return []
            entries = self.managed(event, 'GetInvocationList')
            if self.class_name(entries) != 'Delegate[]':
                raise WorkshopUnavailable('无法读取工坊组件的换岛回调')
            return [entry for entry in self.array(entries) if entry
                    and self.ptr(self.field(entry, 'm_target')) == debug
                    and self.ptr(self.field(entry, 'method_ptr')) == callback]

        for listener in owned_listeners():
            self.managed_info(0, remover, listener)
        if owned_listeners():
            raise WorkshopUnavailable('工坊组件的换岛回调尚未解除')

    def scene_component(self, name):
        self.ensure_debug()
        domain = self.api('il2cpp_domain_get')
        # Reuse the validated Assembly-CSharp class image obtained from DebugTools.
        klass = self.ptr(self.debug)
        image = self.ptr(klass)
        banker_index = 181 if binding(self.game).native_attach_layout in (5, 6, 7) else 150
        for index in ([banker_index] if name == 'Banker' else []):
            candidate = self.api('il2cpp_image_get_class', image, index)
            if self.text(self.ptr(candidate + 0x10)) != name:
                continue
            managed_type = self.api('il2cpp_type_get_object', self.api('il2cpp_class_get_type', candidate))
            for obj in self.array(invoke_game(self, 0x2E1DC30, managed_type)):
                if not self.ptr(obj + 0x10):
                    continue
                go = invoke_game(self, 0x2E23850, obj)
                scene = self.invoke(self.method(go, 'get_scene', 0), go) & 0xFFFFFFFF
                if 0 < scene < 1000000:
                    return obj
            break
        return 0

    def save(self):
        obj = invoke_game(self, 0x7B5C40)
        # get_inst is declared on GlobalSaveData but campaigns return its subclass.
        fields = self.fields(obj) if obj else {}
        if fields.get('decayProps') != 0x25C or fields.get('deityStatuses') != 0x48:
            raise WorkshopUnavailable('请等待战役存档加载完成')
        # The getter lazily copies the configured defaults on its first access.
        # Initialize it before reading/writing, or the next getter would undo us.
        self.managed_rva(obj, 0x7B5880)
        return obj

    def camera(self):
        self.ensure_debug()
        obj = self.ptr(self.field(self.debug, '_camera'))
        if self.class_name(obj) != 'MainCamera' or not self.ptr(obj + 0x10):
            raise WorkshopUnavailable('镜头尚未准备好，请等待地图加载')
        return obj

    def camera_marshaller(self):
        self.ensure_debug()
        primary=self.ptr(self.ptr(self.game.get_managers_inst()+0x80)+0x98)
        cached=getattr(self,'_marshaller',0)
        if cached and self.ptr(cached+0x10) and self.ptr(self.ptr(cached+0x28)+0x20)==primary:return cached
        image=self.ptr(self.ptr(self.debug));kernel=configure_memory_api()
        handle=self.core.Core_GetProcessHandle();payload=b'\0CameraMarshaller\0'
        with RemoteScratch(self.game, len(payload), '无法解析相机管理器', kernel=kernel, handle=handle, error=WorkshopUnavailable) as buffer:
            raw=C.create_string_buffer(payload)
            if not self.core.Core_WriteProcessMem(buffer,raw,len(payload)):raise WorkshopUnavailable('无法读取相机管理器')
            self.check_scene();result=C.c_uint64()
            # The legacy three-argument helper discards RAX. Use the existing
            # result-bearing x64 call; the C API ignores the fourth zero register.
            status=tracked_call(self.core.Core_CallMainThreadMethod4, self.exports()['il2cpp_class_from_name'],image,buffer,buffer+1,0,C.byref(result))
            if status!=1:raise WorkshopUnavailable('相机管理器解析未确认，请稍候再试')
            klass=result.value
            for _ in range(8):
                if not klass:break
                static=self.ptr(klass+0xB8)
                for offset in (0,8,16,24):
                    obj=self.ptr(static+offset) if static else 0
                    if self.class_name(obj)=='CameraMarshaller' and self.ptr(obj+0x10) and self.ptr(self.ptr(obj+0x28)+0x20)==primary:
                        self._marshaller=obj;return obj
                klass=self.ptr(klass+0x58)
        raise WorkshopUnavailable('当前地图的相机管理器尚未准备好')

    def refresh_camera(self):
        managers = self.game.get_managers_inst()
        game = self.ptr(managers + 0x80)
        camera = self.ptr(game + 0x98)
        if self.class_name(camera) == 'MainCamera' and self.ptr(camera + 0x10):
            data = C.c_uint64(camera)
            self.core.Core_WriteProcessMem(self.field(self.debug, '_camera'), C.byref(data), 8)
            return
        slot = self.ptr(write_slot(self.game, 0x3FB9C78))
        fields = self.ptr(self.ptr(self.ptr(self.ptr(slot + 0x20) + 0xC0) + 0x10) + 0xB8)
        marshaller = self.ptr(fields)
        camera = self.ptr(self.ptr(marshaller + 0x28) + 0x20)
        if self.class_name(camera) == 'MainCamera':
            data = C.c_uint64(camera)
            self.core.Core_WriteProcessMem(self.field(self.debug, '_camera'), C.byref(data), 8)

    def position(self, obj):
        transform = invoke_game(self, 0x2E239D0, obj)
        boxed = self.managed(transform, 'get_position')
        if self.class_name(boxed) != 'Vector3':
            raise WorkshopUnavailable('未能读取当前位置')
        return struct.unpack('<3f', self.read(boxed + 0x10, 12))

    def set_time(self, value):
        previous = self.get_float(0x2E37C10)
        if value == 0 and previous > 0:
            self._resume_scale = previous
        elif value > 0:
            self._resume_scale = value
        manager = self.ptr(self.game.get_managers_inst() + 0x20)
        self.managed(manager, 'SetTimeScale', float(value), 0)
        scales = self.ptr(self.debug + 0x20)
        count = self.core.Core_ReadInt(scales + 0x18)
        if 0 < count < 100:
            values = [self.core.Core_ReadFloat(scales + 0x20 + i * 4) for i in range(count)]
            self.core.Core_WriteInt(self.field(self.debug, '_timeScaleIndex'),
                                    min(range(count), key=lambda i: abs(values[i]-value)))
        fields = self.ptr(self.ptr(self.debug) + 0xB8)
        self.core.Core_WriteFloat(fields, float(value))
        actual = self.get_float(0x2E37C10)
        if abs(actual - value) > 0.01:
            raise WorkshopUnavailable('当前菜单或剧情正在控制播放速度，请返回地图后重试')
        return f'当前游戏速度：{actual:g} 倍'

    def execute(self, code, mapping, *, day_count=1, day_vault=None, day_context=None,
                adjust_decay=False, rewind_point=False):
        play = getattr(self, '_play_controls', None)
        if play and code.startswith('CAM_'):
            play.require_ruler_control()
        if code in DLC_COMMANDS:
            from workshop_dlc import run
            return run(self, code, mapping[code][3])
        if code in ('DIR_SKIP_DAY', 'DIR_SKIP_HOUR', 'DIR_REWIND_DAY'):
            now = time.monotonic()
            if now < self._calendar_ready_at:
                raise WorkshopUnavailable(f'日结与挑战事件正在结算，请等 {math.ceil(self._calendar_ready_at-now)} 秒；连续点击不会累计跳日')
        if code == 'DIR_REWIND_DAY':
            from calendar_rewind import execute
            self.refresh_scene()
            return execute(self, day_count, adjust_decay, rewind_point, day_vault, day_context)
        if code in CAPACITY_BLOCKED_COMMANDS and self.core.Core_GetCheat(26):
            return False, '容量无限正在使用，请先关闭它，再使用补充资源、显示钱袋或自动撒币。'
        debug = self.ensure_debug()
        self.prerequisites(code)
        if code == 'DIR_SKIP_DAY':
            from workshop_calendar import campaign_play_days, capture_before_advance, parse_days
            try:
                days = parse_days(day_count)
            except ValueError as error:
                raise WorkshopUnavailable(str(error)) from error
            method, _ = COMMAND_METHODS[code]
            before = campaign_play_days(self)
            if before is None:
                raise WorkshopUnavailable('战役天数尚未读到，请等待地图载入。')
            capture_before_advance(self, day_vault, day_context, days)
            self.prerequisites(code)
            self._calendar_ready_at = time.monotonic() + 8.0
            try:
                self.managed(debug, method, days)
                after = campaign_play_days(self)
            except WorkshopUnavailable as error:
                raise WorkshopUnavailable(f'推进前回档点已保存，游戏结果待确认。{error}') from error
            if after is None or after - before < days - .001:
                return False, '推进前回档点已保存，游戏天数暂未确认。'
            return True, f'已推进 {days} 天，推进前回档点已保存到「档案 → 回档箱」。'
        if code == 'DIR_SKIP_HOUR':
            # Reserve only after scene prerequisites succeed, but before invoking:
            # a timeout may still have changed the calendar.
            self._calendar_ready_at = time.monotonic() + 2.0
        if code == 'DIR_DESTROY_CAVE_NOW':
            return True, self.destroy_closest_cave()
        if code == 'DIR_MELT_SNOW':
            if self.get_float(0x2E37C10) <= 0.001:
                raise WorkshopUnavailable('请先恢复游戏运行，再触发融雪动画')
            ambient=self.ptr(self.field(self.game.get_managers_inst(),'ambient'))
            snow=self.ptr(self.field(ambient,'<snowController>k__BackingField'))
            if self.class_name(snow)!='SnowController' or not self.ptr(snow+0x10):
                raise WorkshopUnavailable('当前地图没有可用的积雪控制器')
            self.managed(snow,'MeltAllSnow')
            return True, '已触发融雪动画；冬季仍继续'
        if code == 'SYS_SHOW_FPS':
            return True, f'当前游戏帧率：{self.fps():.1f} FPS'
        if code in ('TIME_RESET_NORMAL', 'DIR_TIMESCALE_ZERO'):
            return True, self.set_time(1.0 if code == 'TIME_RESET_NORMAL' else 0.0)
        if code == 'TIME_TOGGLE_PAUSE':
            return True, self.set_time(0.0 if self.get_float(0x2E37C10) > 0.001 else self._resume_scale)
        if code == 'OLY_MAX_CURRENCY':
            self.managed(debug, 'OnButtonGiveCoins')
            self.managed(debug, 'OnButtonGiveGems')
            return True, '已调用游戏原有的补充金币和宝石功能'
        if code == 'WALL_INVULNERABLE':
            if self.core.Core_SetCheat(6, 1) != 1:
                raise WorkshopUnavailable('城墙状态尚未准备好')
            return True, '城墙无敌已开启，再次点击仍保持开启'
        if code == 'DECAY_TOGGLE_OFF':
            save = self.save()
            decay = self.field(save, 'decayProps')
            self.core.Core_WriteByte(self.field(save, 'overrideDecayProps'), 1)
            if self.core.Core_ReadByte(decay):
                self.managed(debug, 'OnButtonDecayToggle')
            if self.core.Core_ReadByte(decay):
                raise WorkshopUnavailable('未能关闭衰败')
            return True, '离岛衰败已关闭，再次点击仍保持关闭'
        if code == 'DECAY_CLEAR_LOSS':
            save = self.save()
            penalty = self.field(save, 'decayProps') + 4
            self.core.Core_WriteByte(self.field(save, 'overrideDecayProps'), 1)
            # Native OnButtonDecayLossPenaltyAdjust adds a delta; zero does nothing.
            current = self.core.Core_ReadFloat(penalty)
            if not math.isfinite(current):
                raise WorkshopUnavailable('衰败设置尚未准备好')
            if not self.core.Core_WriteFloat(penalty, 0.0):
                raise WorkshopUnavailable('未能更新败战惩罚')
            return True, '败战惩罚已清零'
        if code == 'DECAY_RESET_ORIGINAL':
            save = self.save()
            self.core.Core_WriteByte(self.field(save, 'overrideDecayProps'), 0)
            self.core.Core_WriteByte(self.field(save, 'decayPropsLoaded'), 0)
            self.managed_rva(save, 0x7B5880)
            return True, '已重新加载游戏默认衰败规则'
        if code.startswith('STATUE_') or code == 'UNLOCK_ALL_STATUES':
            save = self.save()
            deities = range(6) if code == 'UNLOCK_ALL_STATUES' else [mapping[code][1]]
            kingdom = self.ptr(self.game.get_managers_inst() + 0x58)
            for deity in deities:
                # Force Blessed instead of cycling Locked -> Unlocked -> Blessed.
                self.managed_rva(save, 0x7B1380, deity, 2)
                self.managed_rva(kingdom, 0x5FC7F0, deity)
            return True, '神像祝福已激活，再次点击保持激活'
        if code.startswith('RULER_'):
            kingdom = self.ptr(self.game.get_managers_inst() + 0x58)
            player = self.ptr(kingdom + 0x80)
            model = self.core.Core_ReadInt(player + 0x284)
            if model not in (6, 7, 8, 9):
                return False, '这四位英雄属于免费的死亡之地战役，请在该战役使用'
            model = mapping[code][1]
            save = self.save()
            self.managed_rva(save, 0x7B1DB0, model, 2, 1)
            self.managed_rva(player, 0x710C10, model)
            return True, f'已解锁并切换至【{mapping[code][3]}】'
        if code in ('RULE_NEXT_RULER', 'RULE_ITEM_OF_POWER'):
            kingdom = self.ptr(self.game.get_managers_inst() + 0x58)
            player = self.ptr(kingdom + 0x80)
            model = self.core.Core_ReadInt(player + 0x284)
            if model not in (6, 7, 8, 9):
                return False, '当前本体战役没有对应的英雄或神器可切换'
        if code == 'CAM_WARP_PLAYER_HERE':
            cam = self.camera()
            # _targetX is the stable horizontal camera location; use campfire ground
            # height to prevent a camera's high Y coordinate moving the rider skyward.
            x = self.position(cam)[0]
            if self.core.Core_TeleportMonarch(x, 0.88) != 1:
                raise WorkshopUnavailable('镜头位置传送未完成')
            return True, '君主与坐骑已移到当前镜头的水平位置，可用营火重置脱困'
        name, count = COMMAND_METHODS[code]
        argument = mapping[code][1]
        # CameraMove itself releases the targets. Repeated UnlockCamera would
        # re-center before every movement and undo the previous button press.
        self.managed(debug, name, *([argument] if count else []))
        if play and code.startswith('CAM_'):
            play.cancel_pin_pan()
            play.camera_owned = False
        if code.startswith('DECAY_ADD_') or code.startswith('DECAY_SUB_'):
            days = self.core.Core_ReadInt(self.field(debug, 'decayQuickDays'))
            return True, f'待模拟衰败天数：{days} 天；点击“执行衰败模拟”后生效'
        if code in ('TIME_INCREMENT', 'TIME_DECREMENT'):
            return True, f'当前游戏速度：{self.get_float(0x2E37C10):g} 倍'
        if code == 'DIR_GET_ON_BOAT':
            return True, '已发出出航指令。航行画面出现后，按游戏的投币键打开选岛地图。'
        desc = mapping[code][3]
        return True, f'已执行【{desc}】'

    def fps(self):
        delta = self.get_float(0x2E37CA0)
        return 1.0 / delta if delta > 0 else 0.0

    def set_fps_panel(self, desired):
        # Update is intentionally disabled on the release console. Apply its UI
        # visibility explicitly, rather than only toggling the unused _showFPS flag.
        debug = self.ensure_debug()
        self._apply_fps_visibility(debug, desired)
        self._fps_desired = bool(desired)

    def _apply_fps_visibility(self, debug, desired):
        self.core.Core_WriteByte(self.field(debug, '_showFPS'), int(desired))
        group = self.ptr(debug + 0x48)
        if group:
            self.managed(group, 'set_alpha', float(bool(desired)))
            self.managed(invoke_game(self, 0x2E23850, group), 'SetActive', int(desired))
        for offset in (0x50, 0x58, 0x60, 0x68, 0x70, 0x78):
            text = self.ptr(debug + offset)
            if text:
                self.managed(invoke_game(self, 0x2E23850, text), 'SetActive', int(desired))

    def _normalize_fps_panel(self,debug):
        scope=(debug,self._scene_scope)
        if scope!=getattr(self,'_fps_visibility_scope',None):
            self._apply_fps_visibility(debug,getattr(self,'_fps_desired',False))
            self._fps_visibility_scope=scope

    def update_fps_text(self):
        value = self.fps()
        text = self.ptr(self.debug + 0x50)
        if text and self.switch_state('SYS_SHOW_FPS'):
            payload = f'FPS: {value:.0f}'.encode() + b'\0'
            kernel = configure_memory_api()
            handle = self.core.Core_GetProcessHandle()
            with RemoteScratch(self.game, len(payload), '无法刷新帧率文字', kernel=kernel, handle=handle, error=WorkshopUnavailable) as buffer:
                raw = C.create_string_buffer(payload)
                self.core.Core_WriteProcessMem(buffer, raw, len(payload))
                string = self.api('il2cpp_string_new', buffer)
                self.managed(text, 'set_text', string)
        return value

    def resolve_class_slot(self, slot, expected):
        klass = self.ptr(write_slot(self.game, slot))
        if klass and self.text(self.ptr(klass + 0x10)) == expected:
            if binding(self.game).native_layout == 3 and (not self.ptr(klass + 0x80) or not self.ptr(klass + 0xB8)):
                self.api('il2cpp_runtime_class_init', klass)
            return klass
        if binding(self.game).native_layout == 3:
            from rule_runtime import RuleBindings
            klass = RuleBindings(self.game).klass(expected)
            if klass and (not self.ptr(klass + 0x80) or not self.ptr(klass + 0xB8)):
                self.api('il2cpp_runtime_class_init', klass)
            if klass and self.text(self.ptr(klass + 0x10)) == expected:
                return klass
        return 0

    def static_switch_address(self, code):
        if code in self._switch_fields:
            return self._switch_fields[code]
        slot, offset, invert, expected, field_name = STATIC_SWITCHES[code]
        klass = self.resolve_class_slot(slot, expected)
        if not klass or self.text(self.ptr(klass + 0x10)) != expected:
            raise WorkshopUnavailable('当前版本无法检测此开关')
        fields = self.ptr(klass + 0x80)
        matched = False
        for i in range(512):
            info = fields + i * 32
            if self.ptr(info + 0x10) != klass:
                break
            if self.text(self.ptr(info)) == field_name and self.core.Core_ReadInt(info + 0x18) == offset:
                matched = True
                break
        if not matched:
            raise WorkshopUnavailable('当前版本的开关结构不匹配')
        static = self.ptr(klass + 0xB8)
        if not static:
            raise WorkshopUnavailable('开关状态尚未准备好')
        self._switch_fields[code] = static + offset
        return static + offset

    def discover_debug(self):
        method = self.ptr(write_slot(self.game, 0x3FAB6F0))
        klass = self.ptr(method + 0x20) if method else 0
        rgctx = self.ptr(klass + 0xC0) if klass else 0
        parent = self.ptr(rgctx + 0x10) if rgctx else 0
        static = self.ptr(parent + 0xB8) if parent else 0
        obj = self.ptr(static) if static else 0
        if obj and self.ptr(obj + 0x10) and self.class_name(obj) == 'DebugTools':
            self.debug = obj
        return self.debug

    def switch_state(self, code):
        """Read actual game memory; never infer state from the last click."""
        self.refresh_scene()
        if not binding(self.game).classic_writes:
            return game_switch(self.game, code)
        if code == 'BUILD_PRESERVE_FOREST':
            forest = getattr(self, '_forest_construction', None)
            return forest.enabled() if forest else False
        if code == 'SYS_SHOW_FPS':
            self.discover_debug()
            if not self.debug or not self.ptr(self.debug + 0x10):
                return False
            self._normalize_fps_panel(self.debug)
            return bool(self.core.Core_ReadByte(self.field(self.debug, '_showFPS')))
        if code in STATIC_SWITCHES:
            address = self.static_switch_address(code)
            raw=self.read(address,1)
            if raw not in (b'\0',b'\1'):raise WorkshopUnavailable('未能读取开关状态')
            value = raw==b'\1'
            return not value if STATIC_SWITCHES[code][2] else value
        managers = self.game.get_managers_inst()
        if code == 'DIR_ENDLESS_NIGHT':
            enemies = self.ptr(managers + 0x38)
            return bool(self.core.Core_ReadByte(self.field(enemies, 'isEndlessNight')))
        if code == 'VIS_BRIGHT_FOREST':
            obj = self.ptr(managers + 0x98)
            return bool(self.core.Core_ReadByte(self.field(obj, '_debugBrightForest')))
        if code == 'DIR_DAY_NIGHT_TOGGLE':
            obj = self.ptr(managers + 0x30)
            return not bool(self.core.Core_ReadByte(self.field(obj, '_playing')))
        if code == 'RULE_AUTO_DROP_COINS':
            kingdom = self.ptr(managers + 0x58)
            # The original DebugTools action selects P1 on the world authority.
            first = bool(invoke_game(self, WORLD_AUTH_RVA))
            player = self.ptr(kingdom + (0x80 if first else 0x88))
            return bool(self.core.Core_ReadByte(player + 0x2A8))
        if code in ('TIME_TOGGLE_PAUSE', 'DIR_TIMESCALE_ZERO'):
            if hasattr(self,'_status_speed_cache'):
                if self._status_speed_cache is None:raise WorkshopUnavailable('流速尚未读取')
                return self._status_speed_cache<=.001
            return self.get_float(0x2E37C10) <= 0.001
        if code == 'WALL_INVULNERABLE':
            from feature_status import native_wall_state
            actual=native_wall_state(self.game)
            if actual is None:
                raise WorkshopUnavailable('城墙状态尚未准备好')
            return bool(self.core.Core_GetCheat(6) or actual)
        if code == 'DECAY_TOGGLE_OFF':
            return not bool(self.core.Core_ReadByte(self.field(self.save(), 'decayProps')))
        if code == 'CAM_UNLOCK_FREE':
            # SetTarget(null) leaves a one-element array containing null.
            camera = self.camera()
            return not any(self.array(self.ptr(self.field(camera, '<cameraTargets>k__BackingField'))))
        if code == 'CAM_MERGE_CAMS':
            self.prerequisites(code)
            marshaller = self.camera_marshaller()
            camera = invoke_game(self, 0x95A310, marshaller, 1)
            enabled = self.managed(camera, 'get_enabled')
            return not bool(self.core.Core_ReadByte(enabled + 0x10))
        raise WorkshopUnavailable('此功能不属于游戏开关')

    def set_auto_build_flag(self, address, enabled):
        """Write the original auto-build flag only when its value needs changing."""
        self.check_scene()
        before = self.read(address, 1)
        if before not in (b'\0', b'\1'):
            raise WorkshopUnavailable('原生自动建造状态读取失败')
        desired = bytes([int(enabled)])
        if before == desired:
            return
        if not self.core.Core_WriteByte(address, int(enabled)):
            raise WorkshopUnavailable('原生自动建造写入失败')
        if self.read(address, 1) != desired:
            raise WorkshopUnavailable('原生自动建造状态未确认')
        self.check_scene()

    def enable_quick_build(self):
        """Keep F8 and the native no-worker mode mutually exclusive."""
        self.refresh_scene()
        address = self.static_switch_address('BUILD_ALL_AUTO')
        before = self.read(address, 1)
        if before not in (b'\0', b'\1'):
            raise WorkshopUnavailable('快速建造需要先确认原生自动建造状态')
        self.check_scene()
        if before == b'\1':
            try:
                self.set_auto_build_flag(address, False)
            except WorkshopUnavailable:
                try:
                    self.set_auto_build_flag(address, True)
                except WorkshopUnavailable as error:
                    raise WorkshopUnavailable('快速建造尚未开启，原生自动建造恢复待确认') from error
                raise
        if self.core.Core_SetCheat(7, 1) and self.core.Core_GetCheat(7):
            return
        from diagnostic_incidents import record_native_failure
        record_native_failure(self.game, 7, True)
        if self.core.Core_GetCheat(7):
            raise WorkshopUnavailable('快速建造未完整开启，先关闭此功能以恢复原版状态')
        if before == b'\1':
            try:
                self.set_auto_build_flag(address, True)
            except WorkshopUnavailable as error:
                raise WorkshopUnavailable('快速建造启用失败，原生自动建造恢复待确认') from error
        raise WorkshopUnavailable('快速建造 / 一击砍树启用失败，详见本次故障记录')

    def set_switch(self, code, desired):
        rules = binding(self.game)
        if not rules.classic_writes:
            if not rules.supports_write(code):
                raise WorkshopUnavailable(HUD_ONLY_ACTION)
            self.refresh_scene()
            self.check_scene()
            actual = game_switch(self.game, code, desired)
            if actual is not desired:
                raise WorkshopUnavailable('开关状态未确认。请在可操控君主的单人地图内重试。')
            self.check_scene()
            return actual, f'{SWITCH_LABELS[code]}已{"开启" if actual else "关闭"}'
        play = getattr(self, '_play_controls', None)
        if play and code.startswith('CAM_'):
            play.require_ruler_control()
        if desired and code in CAPACITY_BLOCKED_COMMANDS and self.core.Core_GetCheat(26):
            raise WorkshopUnavailable('容量无限正在使用，请先关闭它，再开启显示钱袋或自动撒币。')
        self.refresh_scene()
        if code == 'BUILD_PRESERVE_FOREST':
            from forest_construction import ForestConstruction
            forest = getattr(self, '_forest_construction', None)
            if forest is None:
                forest = self._forest_construction = ForestConstruction(self)
            actual, count = forest.apply(desired)
            return actual, f'保留树木建造已开启，本岛 {count} 处地基可投币。' if actual else '保留树木建造已关闭。'
        if code == 'BUILD_ALL_AUTO':
            address = self.static_switch_address(code)
            replacing_quick_build = desired and self.core.Core_GetCheat(7)
            if replacing_quick_build:
                self.check_scene()
                if self.core.Core_SetCheat(7, 0) != 1 or self.core.Core_GetCheat(7):
                    raise WorkshopUnavailable('工匠快速建造未能关闭')
            try:
                self.set_auto_build_flag(address, desired)
            except WorkshopUnavailable:
                if replacing_quick_build:
                    self.check_scene()
                    if self.read(address, 1) == b'\0' and (
                            not self.core.Core_SetCheat(7, 1) or not self.core.Core_GetCheat(7)):
                        raise WorkshopUnavailable('原生自动建造未开启，快速建造恢复待确认')
                raise
            return desired, f'原生全部自动建造已{"开启" if desired else "关闭"}，与工匠快速建造互斥'
        self.ensure_debug()
        current = self.switch_state(code)
        if code=='VIS_DISABLE_FOG':
            from workshop_state import CloudVisibility
            guard=getattr(self,'_cloud_visibility',None)
            if guard is None:guard=self._cloud_visibility=CloudVisibility(self)
            if desired and not guard.owned:guard.original=current
            try:guard.apply(desired)
            except Exception as error:
                guard.restore()
                raise WorkshopUnavailable('云雾对象切换未完成：'+str(error))
        if current != desired:
            if play and code.startswith('CAM_'):
                play.cancel_pin_pan()
            if code == 'DIR_ENDLESS_NIGHT':
                enemies = self.ptr(self.game.get_managers_inst() + 0x38)
                if desired:
                    dark = bool(self.core.Core_ReadByte(self.field(enemies, '<isDarkness>k__BackingField')))
                    self._endless_origin = (self._scene_scope, enemies, dark)
                    self.managed(enemies, 'StartEndlessNight')
                else:
                    self.managed(enemies, 'StopEndlessNight')
                    origin = self._endless_origin
                    if origin is None or (origin[:2] == (self._scene_scope, enemies) and not origin[2]):
                        self.managed(enemies, 'ClearDarkness')
                    self._endless_origin = None
            elif code == 'SYS_SHOW_FPS':
                self.set_fps_panel(desired)
            elif code in ('TIME_TOGGLE_PAUSE', 'DIR_TIMESCALE_ZERO'):
                self.set_time(0.0 if desired else self._resume_scale)
            elif code == 'WALL_INVULNERABLE':
                if self.core.Core_SetCheat(6, int(desired)) != 1:
                    raise WorkshopUnavailable('城墙切换未完成')
            elif code == 'DECAY_TOGGLE_OFF':
                save = self.save()
                self.core.Core_WriteByte(self.field(save, 'overrideDecayProps'), 1)
                self.managed(self.debug, 'OnButtonDecayToggle')
            elif code == 'CAM_UNLOCK_FREE':
                self.managed(self.debug, 'OnButtonUnlockCamera' if desired else 'OnButtonLockToPlayer')
            elif code == 'CAM_MERGE_CAMS':
                marshaller = self.camera_marshaller()
                self.managed(marshaller, 'StartMergeCameras') if desired else self.managed(marshaller, 'StartSplitCameras', 0)
            else:
                self.managed(self.debug, COMMAND_METHODS[code][0])
        actual = self.switch_state(code)
        deadline = time.monotonic() + 3.0
        while actual != desired and time.monotonic() < deadline:
            time.sleep(0.08)
            actual = self.switch_state(code)
        if actual != desired:
            raise WorkshopUnavailable('尚未检测到目标状态，请等待地图更新；当前状态未按点击次数推断')
        label = SWITCH_LABELS[code]
        if code == 'DIR_ENDLESS_NIGHT' and not actual:
            return actual, '永夜已关闭，恢复正常怪潮规则；已生成的魔物不会被撤回'
        if code == 'VIS_DISABLE_FOG':
            count=len(getattr(self,'_cloud_visibility').records)
            return actual, f'环境云雾已驱散（{count}组，开）' if actual else '环境云雾已恢复（关）'
        return actual, f'{label}已{"开启" if actual else "关闭"}'

    def collection_count(self, obj):
        if not obj:
            return 0
        name = self.class_name(obj)
        offset = 0x20 if name.startswith(('HashSet', 'Dictionary')) else 0x18
        size = self.core.Core_ReadInt(obj + offset)
        return size if 0 <= size <= 100000 else 0

    def cave_targets(self):
        """Use ICavePortal state, so unreachable challenge caves are included."""
        managers = self.game.get_managers_inst()
        helper = self.ptr(managers + 0x28)
        sided = self.ptr(self.field(helper, 'sidedCaveData'))
        result = []
        for offset in (0x10, 0x18):
            data = self.ptr(sided + offset) if sided else 0
            if not data:
                continue
            cave = self.ptr(self.field(data, 'cavePortal'))
            state = self.ptr(self.field(data, 'state'))
            if not cave or not state or self.class_name(state) != 'CliffPortalState':
                continue
            fields = self.fields(cave)
            # ICavePortal.get_PortalState is backed by different fields in these two classes.
            state_offset = fields.get('portalState', fields.get('_portalState'))
            if state_offset is None or self.ptr(cave + state_offset) != state:
                continue
            portal = self.ptr(self.field(state, '_portal'))
            if self.class_name(portal) != 'Portal':
                continue
            current = self.core.Core_ReadInt(self.field(portal, '<state>k__BackingField'))
            if current in (2, 5):
                continue
            x = self.position(cave)[0]
            if math.isfinite(x):
                result.append((cave, state, x))
        return result

    def destroy_closest_cave(self):
        candidates = self.cave_targets()
        if not candidates:
            raise WorkshopUnavailable('当前岛屿没有可摧毁的悬崖魔窟')
        kingdom = self.ptr(self.game.get_managers_inst() + 0x58)
        player = self.ptr(kingdom + 0x80)
        x = self.position(player)[0]
        cave, state, _ = min(candidates, key=lambda row: abs(row[2]-x))
        self.managed(state, 'DestroyCave')
        # DestroyCave begins Portal.Crumble; the final destroyed state follows its animation.
        portal = self.ptr(self.field(state, '_portal'))
        actual = self.core.Core_ReadInt(self.field(portal, '<state>k__BackingField'))
        if actual not in (2, 5):
            raise WorkshopUnavailable('魔窟摧毁尚未确认，请等待动画完成；不要连续重试')
        return '最近的悬崖魔窟已开始坍塌；这项操作会永久改变当前战役'

    def prerequisites(self, code):
        kingdom = self.ptr(self.game.get_managers_inst() + 0x58)
        if self.class_name(kingdom) != 'Kingdom':
            raise WorkshopUnavailable('请等待战役地图加载完成')
        if code == 'DIR_SKIP_DAY':
            enemies = self.ptr(self.game.get_managers_inst() + 0x38)
            if self.core.Core_ReadByte(self.field(enemies, 'isEndlessNight')):
                raise WorkshopUnavailable('请先关闭永夜残酷防御，再推进日历，避免连续触发永夜怪潮')
            if self.core.Core_ReadInt(self.field(enemies, '_retaliationsQueued')) > 0:
                raise WorkshopUnavailable('当前仍有反击怪潮待结算，请等怪潮结束后再推进日历')
            if self.core.Core_ReadByte(self.field(enemies, '_enemiesAttacking')):
                raise WorkshopUnavailable('当前怪潮正在进攻，请等战斗结束后再推进日历')
        if code == 'DIR_GET_ON_BOAT':
            boat = self.ptr(self.field(kingdom, 'boat'))
            if not boat or not self.ptr(boat + 0x10):
                raise WorkshopUnavailable('当前岛屿没有可用帆船，请先建造帆船')
        requirements = {
            'DIR_DESTROY_ALL_PORTALS': ('_portals', '当前岛屿没有传送门'),
            'DIR_DESTROY_CLOSEST_PORTAL': ('_portals', '当前岛屿没有传送门'),
            'DIR_DESTROY_NON_CAVE_PORTALS': ('_portals', '当前岛屿没有传送门'),
            'DIR_GOTO_CAVE_AND_BOMB': ('_portals', '当前岛屿没有可进入的魔窟或传送门'),
            'DIR_CLEAR_ALL_TREES': ('_payableTrees', '当前岛屿没有可处理的树木'),
            'DIR_CLEAR_TREES_RADIUS': ('_payableTrees', '当前岛屿没有可处理的树木'),
            'DISTRIBUTE_ARCHERS': ('_archers', '当前岛屿尚未招募弓手'),
            'REASSIGN_WORKERS': ('_workers', '当前岛屿尚未招募工匠'),
        }
        if code in requirements:
            field, message = requirements[code]
            if self.collection_count(self.ptr(self.field(kingdom, field))) == 0:
                raise WorkshopUnavailable(message)
        if code == 'CAM_MERGE_CAMS':
            if not invoke_game(self, 0x662880):
                raise WorkshopUnavailable('合并分屏只适用于当前已加入第二位玩家的双人模式')
            marshaller = self.camera_marshaller()
            if self.collection_count(self.ptr(marshaller + 0x28)) < 2:
                raise WorkshopUnavailable('合并分屏需要当前场景有两位玩家和两个镜头')
