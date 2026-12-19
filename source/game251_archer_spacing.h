#pragma once
#include <map>

// Both values are read by Archer.GetWallTargetPos. Setting only the spacing
// would leave the random offsets that spread archers along the wall.
static constexpr uintptr_t kGame251ArcherWallTarget = 0x19AF610;
static constexpr char kGame251ArcherWallTargetHash[] =
    "b429023924d8ddde109d8c4231d7c2b39c4e73f03e3c3e09642dbeead96a77e9";
// Steam 2.5.3 (Windows x64, build 27314101): same RVA and length, new bytes.
static constexpr uintptr_t kGame253ArcherWallTarget = 0x19AF610;
static constexpr char kGame253ArcherWallTargetHash[] =
    "9f9bdc126b46687f5105ab3e5b0e7abb56f498ea03a9f0dc851bbf6b991616ad";
// Steam 2.5.4 (Windows x64, build 27444405): RVA unchanged, new bytes.
static constexpr uintptr_t kGame254ArcherWallTarget = 0x19AF610;
static constexpr char kGame254ArcherWallTargetHash[] =
    "3bd2cdbf800d7d555673ff935ef320d14a619d97c0c29848fa4566dd6ca7b20f";
// Steam 2.5.5 (Windows x64, build 27502081): new bytes at the same method start.
static constexpr uintptr_t kGame255ArcherWallTarget = 0x19AF610;
static constexpr char kGame255ArcherWallTargetHash[] =
    "f48482dc9a8a1cf71e2239f677961c329a20a0ec1fadf6a38c25aaf57169c194";
static constexpr Game251Switch kGame251ArcherSpacingFields[] = {
    {0, "Archer", "_unitSpacingAtWall", 0xE4, false, kGame251ArcherWallTarget, 538,
        kGame251ArcherWallTargetHash, Game251SwitchOwner::Static, true},
    {0, "Archer", "_guardRandomOffset", 0xE8, false, kGame251ArcherWallTarget, 538,
        kGame251ArcherWallTargetHash, Game251SwitchOwner::Static, true},
};
struct Game251ArcherRecord {
    uintptr_t native = 0;
    Game251SwitchChange changes[_countof(kGame251ArcherSpacingFields)] = {};
};
static std::map<uintptr_t, Game251ArcherRecord> g_Game251ArcherRecords;
static Game251ControlScene g_Game251ArcherScene = {};
static ULONGLONG g_Game251ArcherNextScan = 0;
static bool g_Game251ArcherEnabled = false, g_Game251ArcherRestorePending = false;

static bool RestoreGame251ArcherRecord(Game251ArcherRecord& record) {
    bool restored = true;
    for (unsigned i = 0; i < _countof(kGame251ArcherSpacingFields); ++i)
        if (!RestoreGame251Setting(kGame251ArcherSpacingFields[i], record.changes[i])) restored = false;
    return restored;
}

static void ResetGame251ArcherSpacing() {
    g_Game251ArcherRecords.clear();
    g_Game251ArcherScene = {};
    g_Game251ArcherNextScan = 0;
    g_Game251ArcherEnabled = g_Game251ArcherRestorePending = false;
}

static bool RestoreGame251ArcherSpacing() {
    g_Game251ArcherEnabled = false;
    for (auto it = g_Game251ArcherRecords.begin(); it != g_Game251ArcherRecords.end();) {
        if (RestoreGame251ArcherRecord(it->second)) it = g_Game251ArcherRecords.erase(it);
        else ++it;
    }
    if (!g_Game251ArcherRecords.empty()) {
        g_Game251ArcherRestorePending = true;
        return false;
    }
    ResetGame251ArcherSpacing();
    return true;
}

static bool RefreshGame251ArcherSpacing(const Game251ControlScene& scene) {
    if (!CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(scene.kingdom) + 0x10), "Kingdom")) return false;
    const uintptr_t roster = Core_ReadPtr(scene.kingdom + 0x200);
    if (!CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(roster) + 0x10), "HashSet`1")) return false;
    const uintptr_t slots = Core_ReadPtr(roster + 0x18);
    int limit;
    if (!Core_ReadProcessMem(roster + 0x24, &limit, sizeof(limit)) || limit < 0 || limit > 4096 ||
        (limit && (!slots || Core_ReadInt(slots + 0x18) < limit))) return false;
    std::vector<Game251ManagedSetSlot> items(limit);
    if (limit && !Core_ReadProcessMem(slots + 0x20, items.data(), limit * sizeof(items[0]))) return false;
    Game251ControlScene confirmed = {};
    if (!GetGame251ControlScene(confirmed) || memcmp(&scene, &confirmed, sizeof(scene)) ||
        Core_ReadPtr(scene.kingdom + 0x200) != roster || Core_ReadPtr(roster + 0x18) != slots ||
        Core_ReadInt(roster + 0x24) != limit) return false;

    std::map<uintptr_t, unsigned> current;
    for (unsigned i = 0; i < items.size(); ++i)
        if (items[i].hash >= 0 && items[i].object) current.emplace(items[i].object, i);
    for (auto it = g_Game251ArcherRecords.begin(); it != g_Game251ArcherRecords.end();) {
        if (current.find(it->first) != current.end() && Core_ReadPtr(it->first + 0x10) == it->second.native) {
            ++it;
        } else {
            if (!RestoreGame251ArcherRecord(it->second)) return false;
            it = g_Game251ArcherRecords.erase(it);
        }
    }

    for (const auto& pair : current) {
        const uintptr_t obj = pair.first;
        if (g_Game251ArcherRecords.find(obj) != g_Game251ArcherRecords.end()) continue;
        const uintptr_t klass = Core_ReadPtr(obj), native = Core_ReadPtr(obj + 0x10);
        if (!IsValidUserPtr(native) || !CapacityNameEquals(Core_ReadPtr(klass + 0x10), "Archer")) continue;
        const uintptr_t slot = slots + 0x20 + pair.second * sizeof(Game251ManagedSetSlot);
        if (Core_ReadPtr(roster + 0x18) != slots ||
            Core_ReadPtr(slot + offsetof(Game251ManagedSetSlot, object)) != obj) return false;
        auto& record = g_Game251ArcherRecords[obj];
        record.native = native;
        for (unsigned i = 0; i < _countof(kGame251ArcherSpacingFields); ++i) {
            const auto& control = kGame251ArcherSpacingFields[i];
            const uintptr_t address = Game251SwitchAddress(control, klass, obj);
            uint32_t value;
            if (!ReadGame251Setting(address, control, value)) return false;
            const float original = Game251Float(value);
            if (!(original >= (i == 0 ? 0.f : -86400.f) && original <= 86400)) return false;
            if (value == 0) continue;
            if (!WriteGame251Setting(address, control, value, 0)) return false;
            record.changes[i] = {{address, klass, obj, native}, value, 0};
            if (!ReadGame251Setting(address, control, value) || value) return false;
        }
    }
    return true;
}

EXPORT_API int __cdecl Core_Game251ArcherSpacing(int request) {
    NativeStateGuard guard;
    const bool native253 = IsGame253() && g_GameBindingLayout == kGame251FullLayout;
    if (!g_Attached || (g_GameBindingLayout != kGame251HudLayout && !native253) || request < -1 || request > 1) return -1;
    if (request == -1) return g_Game251ArcherRestorePending ? -1 : static_cast<int>(g_Game251ArcherEnabled);
    if (request == 0) return RestoreGame251ArcherSpacing() ? 0 : -1;
    Game251ControlScene scene = {};
    if (!GetGame251ControlScene(scene) ||
        !VerifyGame251Function(IsGame255() ? kGame255ArcherWallTarget : IsGame254() ? kGame254ArcherWallTarget : native253 ? kGame253ArcherWallTarget : kGame251ArcherWallTarget, 538,
                               IsGame255() ? kGame255ArcherWallTargetHash : IsGame254() ? kGame254ArcherWallTargetHash : native253 ? kGame253ArcherWallTargetHash : kGame251ArcherWallTargetHash)) return -1;
    if ((g_Game251ArcherRestorePending || memcmp(&scene, &g_Game251ArcherScene, sizeof(scene))) &&
        !RestoreGame251ArcherSpacing()) return -1;
    if (!RefreshGame251ArcherSpacing(scene)) {
        if (!RestoreGame251ArcherSpacing()) SetNativeMessage("Game251 archer spacing restore pending");
        return -1;
    }
    g_Game251ArcherScene = scene;
    g_Game251ArcherEnabled = true;
    g_Game251ArcherNextScan = GetTickCount64() + 1000;
    return 1;
}

static void MaintainGame251ArcherSpacing() {
    if (g_Game251ArcherRestorePending) {
        if (!RestoreGame251ArcherSpacing()) SetNativeMessage("Game251 archer spacing restore pending");
        return;
    }
    if (!g_Game251ArcherEnabled) return;
    Game251ControlScene scene = {};
    if (!GetGame251ControlScene(scene) || memcmp(&scene, &g_Game251ArcherScene, sizeof(scene))) {
        if (!RestoreGame251ArcherSpacing()) SetNativeMessage("Game251 archer spacing restore pending");
        return;
    }
    const ULONGLONG now = GetTickCount64();
    if (now < g_Game251ArcherNextScan) return;
    g_Game251ArcherNextScan = now + 1000;
    if (!RefreshGame251ArcherSpacing(scene) && !RestoreGame251ArcherSpacing())
        SetNativeMessage("Game251 archer spacing restore pending");
}
