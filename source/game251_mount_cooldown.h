#pragma once

static constexpr Game251Switch kGame251AbilityCooldown = {
    0, "SteedAbility", "_cooldown", 0x2C, false, 0x2014270, 619,
    "b9d37a3cfce5cf6c41aafbed7488af4211f8b23b7c0ddde2528f24d9f9c557b1", Game251SwitchOwner::Ruler, true,
};
static constexpr Game251Switch kGame251AbilityDeadline = {
    0, "SteedAbility", "_nextActivationTime", 0x54, false, 0x20153C0, 191,
    "cea299e5d42619c58cff3abdf11ce068486ab7779e0a5e66e6c44753e3953890", Game251SwitchOwner::Ruler, true,
};
// Steam 2.5.3 (Windows x64, build 27314101): SteedAbility.Activate and
// SteedAbility.get_IsAbilityReady, same field offsets, new RVAs and bytes.
static constexpr Game251Switch kGame253AbilityCooldown = {
    0, "SteedAbility", "_cooldown", 0x2C, false, 0x20171A0, 619,
    "899640d2e1f1716635ded775c19c17ef8d968f60c65c673a8b37a1e3c2de3aab", Game251SwitchOwner::Ruler, true,
};
static constexpr Game251Switch kGame253AbilityDeadline = {
    0, "SteedAbility", "_nextActivationTime", 0x54, false, 0x20182F0, 191,
    "8f46c6bf53648f0168ccfaa5cf9314629a65e977b01fcd5dccfc4dbe3f4aa901", Game251SwitchOwner::Ruler, true,
};
// Steam 2.5.4 (Windows x64, build 27444405): same field offsets, new RVAs and bytes.
static constexpr Game251Switch kGame254AbilityCooldown = {
    0, "SteedAbility", "_cooldown", 0x2C, false, 0x2019FF0, 619,
    "ad097912dc403e8a8234b5d58b87e23c02bd204b451cea44ffd28d6ba4f21d6a", Game251SwitchOwner::Ruler, true,
};
static constexpr Game251Switch kGame254AbilityDeadline = {
    0, "SteedAbility", "_nextActivationTime", 0x54, false, 0x201B140, 191,
    "112806fce144b4ae5926b1ccb42eb15119e31242c639ed8449bfd567c8f51fa5", Game251SwitchOwner::Ruler, true,
};
// Steam 2.5.5 (Windows x64, build 27502081): same field offsets, new RVAs and bytes.
static constexpr Game251Switch kGame255AbilityCooldown = {0x0, "SteedAbility", "_cooldown", 0x2C, false, 0x201A330, 619,
        "11e06f9a1586258f0147cd06a306a421f0aa78dba820e41e5936356313bb4ed3", Game251SwitchOwner::Ruler, true};
static constexpr Game251Switch kGame255AbilityDeadline = {0x0, "SteedAbility", "_nextActivationTime", 0x54, false, 0x201B480, 191,
        "81a5411a2dcf5a879fb9c8b8d94900867faa965d128dbcab34aa5671be6a8ce6", Game251SwitchOwner::Ruler, true};
static const Game251Switch& ActiveAbilityCooldown() {
    if (g_GameBindingLayout != kGame251FullLayout) return kGame251AbilityCooldown;
    if (IsGame255()) return kGame255AbilityCooldown;
    if (IsGame254()) return kGame254AbilityCooldown;
    if (IsGame253Exact()) return kGame253AbilityCooldown;
    return kGame251AbilityCooldown;
}
static const Game251Switch& ActiveAbilityDeadline() {
    if (g_GameBindingLayout != kGame251FullLayout) return kGame251AbilityDeadline;
    if (IsGame255()) return kGame255AbilityDeadline;
    if (IsGame254()) return kGame254AbilityDeadline;
    if (IsGame253Exact()) return kGame253AbilityDeadline;
    return kGame251AbilityDeadline;
}
static constexpr unsigned kGame251MaxMountAbilities = 16;

struct Game251AbilityTarget {
    Game251SwitchLocation cooldown, deadline;
};
struct Game251AbilityChanges {
    Game251AbilityTarget target;
    Game251SwitchChange cooldown, deadline;
    bool checkedDeadline = false;
};
static Game251AbilityChanges g_Game251Abilities[kGame251MaxMountAbilities] = {};
static Game251ControlScene g_Game251MountScene = {};
static uintptr_t g_Game251CurrentMount = 0;
static bool g_Game251MountEnabled = false, g_Game251MountReady = false;
static bool g_Game251MountRestorePending = false;

static uintptr_t Game251AbilityBase(uintptr_t klass, const char* name) {
    for (unsigned depth = 0; klass && depth < 8; ++depth, klass = Core_ReadPtr(klass + 0x58))
        if (CapacityNameEquals(Core_ReadPtr(klass + 0x10), name) &&
            CapacityNameEquals(Core_ReadPtr(klass + 0x18), "")) return klass;
    return 0;
}

static int Game251MountAbilities(const Game251ControlScene& scene, uintptr_t& mount,
                                Game251AbilityTarget (&targets)[kGame251MaxMountAbilities]) {
    if (!Core_ReadProcessMem(scene.player + 0x1B8, &mount, sizeof(mount))) return -1;
    if (!mount) return 0;
    if (!Core_ReadPtr(mount + 0x10) || !Game251AbilityBase(Core_ReadPtr(mount), "Steed")) return -1;
    uintptr_t array;
    if (!Core_ReadProcessMem(mount + 0x400, &array, sizeof(array))) return -1;
    if (!array) return 0;
    const uintptr_t arrayClass = Core_ReadPtr(array);
    if (!CapacityNameEquals(Core_ReadPtr(arrayClass + 0x10), "SteedAbility[]")) return -1;
    const uintptr_t base = Core_ReadPtr(arrayClass + 0x40);
    int size;
    if (!base || !Core_ReadProcessMem(array + 0x18, &size, sizeof(size)) ||
        size < 0 || size > static_cast<int>(kGame251MaxMountAbilities)) return -1;
    uintptr_t abilities[kGame251MaxMountAbilities] = {};
    if (size && !Core_ReadProcessMem(array + 0x20, abilities, size * sizeof(uintptr_t))) return -1;
    int count = 0;
    for (int i = 0; i < size; ++i) {
        const uintptr_t instance = abilities[i];
        if (!instance || std::find(abilities, abilities + i, instance) != abilities + i) continue;
        const uintptr_t klass = Core_ReadPtr(instance), native = Core_ReadPtr(instance + 0x10);
        if (!IsValidUserPtr(native) || Game251AbilityBase(klass, "SteedAbility") != base ||
            Core_ReadPtr(instance + 0x38) != mount || Core_ReadPtr(instance + 0x40) != scene.player) return -1;
        const uintptr_t cooldown = Game251SwitchAddress(ActiveAbilityCooldown(), base, instance);
        const uintptr_t deadline = Game251SwitchAddress(ActiveAbilityDeadline(), base, instance);
        if (!cooldown || !deadline) return -1;
        targets[count++] = {{cooldown, klass, instance, native, base}, {deadline, klass, instance, native, base}};
    }
    return Core_ReadPtr(scene.player + 0x1B8) == mount && Core_ReadPtr(mount + 0x400) == array ? count : -1;
}

static bool RestoreGame251AbilityChanges() {
    bool restored = true;
    for (auto& entry : g_Game251Abilities) {
        const bool durationRestored = RestoreGame251Setting(ActiveAbilityCooldown(), entry.cooldown);
        const bool deadlineRestored = RestoreGame251Setting(ActiveAbilityDeadline(), entry.deadline);
        if (durationRestored && deadlineRestored) entry = {};
        else restored = false;
    }
    return restored;
}

static void ResetGame251MountCooldown() {
    for (auto& entry : g_Game251Abilities) entry = {};
    g_Game251MountScene = {};
    g_Game251CurrentMount = 0;
    g_Game251MountEnabled = g_Game251MountReady = false;
    g_Game251MountRestorePending = false;
}

static bool RestoreGame251MountCooldown() {
    g_Game251MountEnabled = g_Game251MountReady = false;
    if (!RestoreGame251AbilityChanges()) {
        g_Game251MountRestorePending = true;
        return false;
    }
    ResetGame251MountCooldown();
    return true;
}

static bool RefreshGame251MountCooldown(const Game251ControlScene& scene) {
    Game251AbilityTarget targets[kGame251MaxMountAbilities] = {};
    uintptr_t mount = 0;
    const int count = Game251MountAbilities(scene, mount, targets);
    if (count < 0) return false;
    bool changed = mount != g_Game251CurrentMount;
    for (unsigned i = 0; i < kGame251MaxMountAbilities && !changed; ++i) {
        const auto& previous = g_Game251Abilities[i].target.cooldown;
        const auto& current = targets[i].cooldown;
        changed = previous.address != current.address || previous.native != current.native;
    }
    if (changed && !RestoreGame251AbilityChanges()) return false;
    Game251ControlScene confirmed = {};
    if (!GetGame251ControlScene(confirmed) || memcmp(&scene, &confirmed, sizeof(scene)) ||
        Core_ReadPtr(scene.player + 0x1B8) != mount) return false;

    g_Game251CurrentMount = mount;
    for (int i = 0; i < count; ++i) {
        auto& entry = g_Game251Abilities[i];
        const auto& target = targets[i];
        if (Core_ReadPtr(target.cooldown.instance + 0x10) != target.cooldown.native ||
            Core_ReadPtr(target.cooldown.instance + 0x38) != mount ||
            Core_ReadPtr(target.cooldown.instance + 0x40) != scene.player) return false;
        if (!entry.target.cooldown.address) {
            uint32_t value;
            if (!ReadGame251Setting(target.cooldown.address, ActiveAbilityCooldown(), value)) return false;
            const float duration = Game251Float(value);
            if (!(duration >= 0 && duration <= 86400)) return false;
            if (value != 0) {
                if (!WriteGame251Setting(target.cooldown.address, ActiveAbilityCooldown(), value, 0)) return false;
                entry.cooldown = {target.cooldown, value, 0};
                if (!ReadGame251Setting(target.cooldown.address, ActiveAbilityCooldown(), value) || value) return false;
            }
            entry.target = target;
        }
        if (entry.checkedDeadline) continue;
        uint8_t active;
        if (!Core_ReadProcessMem(target.deadline.instance + 0x50, &active, 1) || active > 1) return false;
        if (active) continue; // The game owns an attack, summon or animation until it finishes.
        uint32_t value;
        if (!ReadGame251Setting(target.deadline.address, ActiveAbilityDeadline(), value)) return false;
        const float deadline = Game251Float(value);
        if (!(deadline >= -1e8f && deadline <= 1e8f)) return false;
        if (deadline > 0) {
            uint8_t stillActive;
            if (!Core_ReadProcessMem(target.deadline.instance + 0x50, &stillActive, 1) || stillActive > 1) return false;
            if (stillActive) continue;
            if (!WriteGame251Setting(target.deadline.address, ActiveAbilityDeadline(), value, 0)) return false;
            entry.deadline = {target.deadline, value, 0};
            if (!ReadGame251Setting(target.deadline.address, ActiveAbilityDeadline(), value) || value) return false;
        }
        entry.checkedDeadline = true;
    }
    return true;
}

EXPORT_API int __cdecl Core_Game251MountCooldown(int request) {
    NativeStateGuard guard;
    const bool native253 = IsGame253() && g_GameBindingLayout == kGame251FullLayout;
    if (!g_Attached || (g_GameBindingLayout != kGame251HudLayout && !native253) || request < -1 || request > 1) return -1;
    if (request < 0) {
        if (g_Game251MountRestorePending) return -1;
        return g_Game251MountEnabled ? (g_Game251MountReady ? 1 : -1) : 0;
    }
    if (request == 0) return RestoreGame251MountCooldown() ? 0 : -1;
    if (g_Game251MountRestorePending && !RestoreGame251MountCooldown()) return -1;
    Game251ControlScene scene = {};
    if (!GetGame251ControlScene(scene) || Core_Game251Switch(0, -1) != 1 ||
        !VerifyGame251Function(ActiveAbilityCooldown().evidenceRva, ActiveAbilityCooldown().evidenceLength,
                               ActiveAbilityCooldown().evidenceSha256) ||
        !VerifyGame251Function(ActiveAbilityDeadline().evidenceRva, ActiveAbilityDeadline().evidenceLength,
                               ActiveAbilityDeadline().evidenceSha256) ||
        !VerifyGame251Function(IsGame255() ? 0x2037B30 : IsGame254() ? 0x20377F0 : native253 ? 0x20349A0 : 0x2031A70, 1132,
                               IsGame255()
                                   ? "892bd49ea454414616bf687fb9d53f7c61630caf325afed79118a9afda4ab39d"
                                   : IsGame254()
                                   ? "3ae6f490ecf3b8838bfc9445c991028937e9928d4736a317861316c3a9a6dd05"
                                   : native253
                                       ? "bc30c2068bd991b3ab485927490754dcc47682d0ecc7cc45245d16b81f98f585"
                                       : "92f7b91421435e1bf73680d84248174be8e4f1dab6991948ae2e77821a17e5ee")) return -1;
    if (g_Game251MountEnabled && memcmp(&scene, &g_Game251MountScene, sizeof(scene)) &&
        !RestoreGame251MountCooldown()) return -1;
    if (!RefreshGame251MountCooldown(scene)) {
        if (!RestoreGame251MountCooldown()) SetNativeMessage("Game251 mount cooldown restore pending");
        return -1;
    }
    g_Game251MountScene = scene;
    g_Game251MountEnabled = g_Game251MountReady = true;
    return 1;
}

static void MaintainGame251MountCooldown() {
    if (g_Game251MountRestorePending) {
        if (!RestoreGame251MountCooldown()) SetNativeMessage("Game251 mount cooldown restore pending");
        return;
    }
    if (!g_Game251MountEnabled) return;
    Game251ControlScene scene = {};
    if (!GetGame251ControlScene(scene) || memcmp(&scene, &g_Game251MountScene, sizeof(scene)) ||
        Core_Game251Switch(0, -1) != 1) {
        if (!RestoreGame251MountCooldown()) SetNativeMessage("Game251 mount cooldown restore pending");
        return;
    }
    g_Game251MountReady = RefreshGame251MountCooldown(scene);
    if (!g_Game251MountReady && !RestoreGame251AbilityChanges()) {
        g_Game251MountRestorePending = true;
        SetNativeMessage("Game251 mount cooldown restore pending");
    }
}
