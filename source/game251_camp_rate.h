#pragma once

static constexpr Game251Switch kGame251SpawnIntervals[] = {
    {0, "BeggarCamp", "spawnInterval", 0x24, false, 0x1E4E130, 2549,
        "9bc2ee33af2a2078118820764a40745e42ae74bd10d522b95b70e37262d2277a", Game251SwitchOwner::Static, true},
    {0, "CitizenHousePayable", "_cooldownOfSpawning", 0x140, false, 0x2469DD0, 616,
        "51d20a521563c63befd3841409b6c4248a5117ee4803c091ed68350501bcd0e0", Game251SwitchOwner::Static, true},
};
// Steam 2.5.3 (Windows x64, build 27314101): BeggarCamp.<SlowUpdate>d__13 and
// CitizenHousePayable.Update, same field offsets, new RVAs and bytes.
static constexpr Game251Switch kGame253SpawnIntervals[] = {
    {0, "BeggarCamp", "spawnInterval", 0x24, false, 0x1E4F180, 2549,
        "c204203f015b641bf84a837260664e0d0574eae0aa97112f927de7729ccc118c", Game251SwitchOwner::Static, true},
    {0, "CitizenHousePayable", "_cooldownOfSpawning", 0x140, false, 0x246E1B0, 616,
        "33afbdd8f1f4b09b809e8042eb644d4f50e64dead775398922152e189689ff0f", Game251SwitchOwner::Static, true},
};
// Steam 2.5.4 (Windows x64, build 27444405): same field offsets, new RVAs and bytes.
static constexpr Game251Switch kGame254SpawnIntervals[] = {
    {0, "BeggarCamp", "spawnInterval", 0x24, false, 0x1E4F950, 2549,
        "bd2e0e68e767a4f25771dcf44d7685cedb4733f8552832235174cd1239cfaa75", Game251SwitchOwner::Static, true},
    {0, "CitizenHousePayable", "_cooldownOfSpawning", 0x140, false, 0x2471B60, 616,
        "7a65190db6ab745cbde6e123eb94091b1741b305242731da291104191a10fe03", Game251SwitchOwner::Static, true},
};
// Steam 2.5.5 (Windows x64, build 27502081): same field offsets, new RVAs and bytes.
static constexpr Game251Switch kGame255SpawnIntervals[] = {
    {0x0, "BeggarCamp", "spawnInterval", 0x24, false, 0x1E4FA00, 2549,
        "1587970285ea4aaabeb664da26b8c95f9195591aa6baee9170e27cb86ad9fdaf", Game251SwitchOwner::Static, true},
    {0x0, "CitizenHousePayable", "_cooldownOfSpawning", 0x140, false, 0x2471F10, 616,
        "cccfaf5fa19f3889b45b99bdeb1c535f43fa0e845153237ed9f9f77e33f24570", Game251SwitchOwner::Static, true},
};
static const Game251Switch* ActiveSpawnIntervals() {
    if (g_GameBindingLayout != kGame251FullLayout) return kGame251SpawnIntervals;
    if (IsGame255()) return kGame255SpawnIntervals;
    if (IsGame254()) return kGame254SpawnIntervals;
    if (IsGame253Exact()) return kGame253SpawnIntervals;
    return kGame251SpawnIntervals;
}
struct Game251SpawnRecord {
    unsigned kind;
    Game251SwitchChange change;
};
struct Game251SpawnTarget {
    uintptr_t owner, slot;
    unsigned kind;
};
static std::map<uintptr_t, Game251SpawnRecord> g_Game251SpawnRecords;
static Game251ControlScene g_Game251CampScene = {};
static ULONGLONG g_Game251CampNextScan = 0;
static int g_Game251CampMultiplier = 0;
static bool g_Game251CampRestorePending = false;

static void ResetGame251CampRate() {
    g_Game251SpawnRecords.clear();
    g_Game251CampScene = {};
    g_Game251CampNextScan = 0;
    g_Game251CampMultiplier = 0;
    g_Game251CampRestorePending = false;
}

static bool RestoreGame251CampRate() {
    g_Game251CampMultiplier = 0;
    const Game251Switch* intervals = ActiveSpawnIntervals();
    for (auto it = g_Game251SpawnRecords.begin(); it != g_Game251SpawnRecords.end();) {
        auto& record = it->second;
        if (RestoreGame251Setting(intervals[record.kind], record.change))
            it = g_Game251SpawnRecords.erase(it);
        else ++it;
    }
    if (!g_Game251SpawnRecords.empty()) {
        g_Game251CampRestorePending = true;
        return false;
    }
    ResetGame251CampRate();
    return true;
}

static bool RefreshGame251CampRate(const Game251ControlScene& scene, int multiplier) {
    const Game251Switch* intervals = ActiveSpawnIntervals();
    // Unbuilt camps and occupied houses register in different game collections.
    const uintptr_t roster = Core_ReadPtr(scene.kingdom + 0x2C0);
    const uintptr_t payableManager = Core_ReadPtr(scene.managers + 0x90);
    if (!CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(roster) + 0x10), "HashSet`1") ||
        !CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(payableManager) + 0x10), "PayableManager")) return false;
    const uintptr_t slots = Core_ReadPtr(roster + 0x18), houses = Core_ReadPtr(payableManager + 0x20);
    int campLimit, houseLimit;
    if (!Core_ReadProcessMem(roster + 0x24, &campLimit, sizeof(campLimit)) || campLimit < 0 || campLimit > 512 ||
        (campLimit && (!slots || Core_ReadInt(slots + 0x18) < campLimit)) ||
        !CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(houses) + 0x10), "Payable[]") ||
        !Core_ReadProcessMem(houses + 0x18, &houseLimit, sizeof(houseLimit)) || houseLimit < 0 || houseLimit > 4096)
        return false;
    std::vector<Game251ManagedSetSlot> campItems(campLimit);
    std::vector<uintptr_t> houseItems(houseLimit);
    if ((campLimit && !Core_ReadProcessMem(slots + 0x20, campItems.data(), campLimit * sizeof(campItems[0]))) ||
        (houseLimit && !Core_ReadProcessMem(houses + 0x20, houseItems.data(), houseLimit * sizeof(houseItems[0]))))
        return false;

    std::map<uintptr_t, Game251SpawnTarget> targets;
    for (int i = 0; i < campLimit; ++i) {
        const uintptr_t obj = campItems[i].object;
        if (obj && campItems[i].hash >= 0)
            targets.emplace(obj, Game251SpawnTarget{roster, slots + 0x20 + i * sizeof(campItems[0]) +
                                                  offsetof(Game251ManagedSetSlot, object), 0});
    }
    std::map<uintptr_t, bool> houseClasses;
    for (int i = 0; i < houseLimit; ++i) {
        const uintptr_t obj = houseItems[i];
        if (!obj) continue;
        const uintptr_t klass = Core_ReadPtr(obj);
        if (!klass) continue;
        const auto candidate = houseClasses.emplace(klass, false);
        if (candidate.second)
            candidate.first->second = CapacityNameEquals(Core_ReadPtr(klass + 0x10), "CitizenHousePayable");
        if (candidate.first->second)
            targets.emplace(obj, Game251SpawnTarget{payableManager, houses + 0x20 + i * sizeof(uintptr_t), 1});
    }
    Game251ControlScene confirmed = {};
    if (!GetGame251ControlScene(confirmed) || memcmp(&scene, &confirmed, sizeof(scene)) ||
        Core_ReadPtr(scene.kingdom + 0x2C0) != roster ||
        Core_ReadPtr(scene.managers + 0x90) != payableManager ||
        Core_ReadPtr(roster + 0x18) != slots || Core_ReadPtr(payableManager + 0x20) != houses ||
        Core_ReadInt(roster + 0x24) != campLimit) return false;

    for (auto it = g_Game251SpawnRecords.begin(); it != g_Game251SpawnRecords.end();) {
        auto& record = it->second;
        if (targets.find(it->first) != targets.end() && Core_ReadPtr(it->first + 0x10) == record.change.field.native) {
            ++it;
        } else {
            if (!RestoreGame251Setting(intervals[record.kind], record.change)) return false;
            it = g_Game251SpawnRecords.erase(it);
        }
    }
    for (const auto& pair : targets) {
        const uintptr_t obj = pair.first;
        const auto& target = pair.second;
        const auto& control = intervals[target.kind];
        const uintptr_t klass = Core_ReadPtr(obj), native = Core_ReadPtr(obj + 0x10);
        if (!IsValidUserPtr(native) || !CapacityNameEquals(Core_ReadPtr(klass + 0x10), control.typeName)) continue;
        const auto entry = g_Game251SpawnRecords.find(obj);
        if (entry != g_Game251SpawnRecords.end() && multiplier == g_Game251CampMultiplier) continue;
        if (Core_ReadPtr(target.owner + (target.kind ? 0x20 : 0x18)) != (target.kind ? houses : slots) ||
            Core_ReadPtr(target.slot) != obj) return false;
        const uintptr_t address = Game251SwitchAddress(control, klass, obj);
        uint32_t before;
        if (!ReadGame251Setting(address, control, before)) return false;
        uint32_t original = before;
        if (entry != g_Game251SpawnRecords.end() && before == entry->second.change.applied)
            original = entry->second.change.original;
        const float seconds = Game251Float(original);
        if (!(seconds >= 0 && seconds <= 86400)) return false;
        const float desired = (std::max)(.2f, seconds / multiplier);
        uint32_t applied;
        memcpy(&applied, &desired, sizeof(applied));
        if (before == applied) continue;
        if (!WriteGame251Setting(address, control, before, applied)) return false;
        g_Game251SpawnRecords[obj] = {target.kind, {{address, klass, obj, native}, original, applied}};
        if (!ReadGame251Setting(address, control, before) || before != applied) return false;
    }
    return true;
}

EXPORT_API int __cdecl Core_Game251CampRate(int request) {
    NativeStateGuard guard;
    const bool native253 = IsGame253() && g_GameBindingLayout == kGame251FullLayout;
    if (!g_Attached || (g_GameBindingLayout != kGame251HudLayout && !native253)) return -1;
    if (request == -1) return g_Game251CampRestorePending ? -1 : g_Game251CampMultiplier;
    if (request == 0) return RestoreGame251CampRate() ? 0 : -1;
    if (request != 2 && request != 4 && request != 8 && request != 12 && request != 24) return -1;
    Game251ControlScene scene = {};
    if (!GetGame251ControlScene(scene)) return -1;
    const Game251Switch* intervals = ActiveSpawnIntervals();
    for (size_t i = 0; i < _countof(kGame251SpawnIntervals); ++i) {
        const auto& control = intervals[i];
        if (!VerifyGame251Function(control.evidenceRva, control.evidenceLength, control.evidenceSha256)) return -1;
    }
    if ((g_Game251CampRestorePending || memcmp(&scene, &g_Game251CampScene, sizeof(scene))) &&
        !RestoreGame251CampRate()) return -1;
    if (!RefreshGame251CampRate(scene, request)) {
        if (!RestoreGame251CampRate()) SetNativeMessage("Game251 camp spawn interval restore pending");
        return -1;
    }
    g_Game251CampScene = scene;
    g_Game251CampMultiplier = request;
    g_Game251CampNextScan = GetTickCount64() + 1000;
    return request;
}

static void MaintainGame251CampRate() {
    if (g_Game251CampRestorePending) {
        if (!RestoreGame251CampRate()) SetNativeMessage("Game251 camp spawn interval restore pending");
        return;
    }
    if (!g_Game251CampMultiplier) return;
    Game251ControlScene scene = {};
    if (!GetGame251ControlScene(scene) || memcmp(&scene, &g_Game251CampScene, sizeof(scene))) {
        if (!RestoreGame251CampRate()) SetNativeMessage("Game251 camp spawn interval restore pending");
        return;
    }
    const ULONGLONG now = GetTickCount64();
    if (now < g_Game251CampNextScan) return;
    g_Game251CampNextScan = now + 1000;
    if (!RefreshGame251CampRate(scene, g_Game251CampMultiplier) && !RestoreGame251CampRate())
        SetNativeMessage("Game251 camp spawn interval restore pending");
}
