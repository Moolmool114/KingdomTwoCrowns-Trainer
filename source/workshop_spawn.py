"""Resolve a fixed set of native objects from the game's own spawn catalogs."""
from game_compatibility import invoke_game
import ctypes as C

from remote_scratch import RemoteScratch
from win32_bindings import configure_memory_api
from workshop_play import list_objects, read_number
from workshop_runtime import WorkshopUnavailable


RESOURCE = 'Prefabs/DebugTools/DebugSpawnablePrefabs'


def text(runtime, obj):
    if not obj:
        return ''
    count = read_number(runtime, obj + 0x10, '<i')
    if not 0 < count <= 120:
        return ''
    return runtime.read(obj + 0x14, count * 2).decode('utf-16-le', errors='replace')


def load_resource(runtime, name):
    data = name.encode('ascii') + b'\0'
    kernel = configure_memory_api()
    with RemoteScratch(runtime.game, len(data), '无法读取游戏自带的物件库。', kernel=kernel,
                       handle=runtime.core.Core_GetProcessHandle(), error=WorkshopUnavailable) as buffer:
        if not runtime.core.Core_WriteProcessMem(buffer, C.create_string_buffer(data), len(data)):
            raise WorkshopUnavailable('无法读取游戏自带的物件库。')
        key = runtime.api('il2cpp_string_new', buffer)
        return invoke_game(runtime, 0x2E1E130, key) if key else 0


def native_catalog(runtime):
    cache = getattr(runtime, '_workshop_spawn_catalog', None)
    if cache and cache[0] == runtime._scene_scope:
        return cache[1]
    results = {}
    for suffix in ('', 'Alt', 'Alt2'):
        catalog = load_resource(runtime, RESOURCE + suffix)
        if runtime.class_name(catalog) != 'DebugToolsSpawnPrefabs' or not runtime.ptr(catalog + 0x10):
            continue
        for obj in list_objects(runtime, runtime.ptr(runtime.field(catalog, 'spawnPrefabs')), 512):
            if runtime.class_name(obj) != 'GameObject' or not runtime.ptr(obj + 0x10):
                continue
            name = text(runtime, runtime.managed(obj, 'get_name'))
            if name:
                results.setdefault(name.casefold(), obj)
    runtime._workshop_spawn_catalog = runtime._scene_scope, results
    return results


def prefab(runtime, aliases):
    catalog = native_catalog(runtime)
    for name in aliases:
        obj = catalog.get(name.casefold(), 0)
        if obj and runtime.ptr(obj + 0x10):
            return obj
    # Names with a biome suffix can exist in the generic editor asset even
    # on a different map. Require exact neutral variants above.
    raise WorkshopUnavailable('这个单位不在当前游戏的通用生成清单里。')
