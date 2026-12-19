#pragma once

// Retail 2.5.1, Steam 27203942. Only flags used by the original game's
// controls are listed here. The HUD handle keeps its read-only access.
enum class Game251SwitchOwner { Static, Director, Ruler, CoinConfig };

struct Game251Switch {
    uintptr_t typeSlot;
    const char* typeName;
    const char* fieldName;
    uint32_t fieldOffset;
    bool inverted;
    uintptr_t evidenceRva;
    unsigned evidenceLength;
    const char* evidenceSha256;
    Game251SwitchOwner owner = Game251SwitchOwner::Static;
    bool floatingPoint = false;
};

static constexpr Game251Switch kGame251Switches[] = {
    {0xCA7D690, "Player", "DebugInfiniteStamina", 0, false, 0x19ED370, 128,
        "7328c330c802c1d218fb7804d4ead926a548fb1e6e946b4af6600ebe13365e7b"},
    {0xCAEA3A8, "ConstructionBuildingComponent", "<AllAutoBuild>k__BackingField", 0, false, 0x2498D00, 78,
        "2b82a15da58943d31e8bc7a420613fa394a2f2f8d5dc83dc7efb39c113fb80ba"},
    {0xCA75E90, "Payable", "<DebugDisableHighlights>k__BackingField", 0, true, 0x1D7C720, 78,
        "d3fa46b345be19efb3d236a7df713b31bfc2590af29517c8260d3a2eb1ca546b"},
    {0xCAF54D8, "CurrencyBag", "<DebugHideCurrencyBag>k__BackingField", 0, true, 0x24C0690, 78,
        "c9482b3e7a358ac9c80ed1910655fa0c2bc30ac2205a9c9f82363036650c5819"},
    {0xCAD2668, "InterfaceOverlay", "DebugDisable", 0, true, 0x19EB0C0, 128,
        "7fd0d6e589471b9b234939f4d2b7926b19cc193809da5a25ed3e98ef3a703e98"},
    {0xCA81DD0, "Portal", "DebugDisableSpawns", 0x14, false, 0x1E6A6C0, 945,
        "4b8c6afe9ff8df92d508a214c3b4f725881c5c4de40a9f60bbbd742393b952a2"},
    {0xCAEB708, "Wallet", "<DebugDisableTaxes>k__BackingField", 1, true, 0x211BF20, 79,
        "3175af39d632de6f9c7ad4e26fa0257abb5cac01ae5d3941f90394c17e6d24b4"},
    // The Director setter changes only its playing flag. The simulation
    // reads the flag before advancing its clock and scheduled events.
    {0, "Director", "_playing", 0x150, true, 0x1A27A00, 48,
        "fdd563b68c3320127f54edf7f310065c27a77922784347a713477d5b2d66ee6c", Game251SwitchOwner::Director},
    {0, "Player", "autoDropCoins", 0x2A8, false, 0x19EF5C0, 588,
        "3823883ded4181d7a3e6664c99194e9f3cf037c6c32030d3b378b47056699804", Game251SwitchOwner::Ruler},
    {0, "CurrencyConfig", "CanDropInWater", 0x50, true, 0x19D0A70, 288,
        "31c75c7bc330778ce33ede3a206a15601a4adf4f3ebef0ea6112ec294113e1b1", Game251SwitchOwner::CoinConfig},
    {0, "Player", "timeBetweenCoins", 0x40, false, 0x1DDE080, 5712,
        "8de30e3b68eb4ab2e8714c4224501b1a8a80e6426a88880327fd82879551abd7", Game251SwitchOwner::Ruler, true},
    {0xCAFF1B8, "Mover", "DebugDisableMovement", 0, false, 0x19EB1C0, 128,
        "6b7778ccc81e7c1d891873518e251f19b18be75f458dc49c9d523eded0aa7b69"},
    {0xCA7D690, "Player", "DebugReplaceSteed", 1, false, 0x19EF0A0, 144,
        "cd48ac3b4c9ce74692540d1b590457195bfa1334a60d887ff934cb37d3543efa"},
};

// Steam 2.5.3 (Windows x64, build 27314101). Same reviewed switch fields;
// type slots, offsets and code pins are from the 2.5.3 dump and live image.
static constexpr Game251Switch kGame253Switches[] = {
    {0xCA83740, "Player", "DebugInfiniteStamina", 0, false, 0x19ED370, 128,
        "38fc3d0ad07470ad0a95deef7bd7e58b7a8a895ab196e0de2f6d270fc093aecd"},
    {0xCAF04C0, "ConstructionBuildingComponent", "<AllAutoBuild>k__BackingField", 0, false, 0x249D0E0, 78,
        "c12db4643b82dff2bc61e74df41a92d6dc5838ca590cae29853f1d4204182f47"},
    {0xCA7BF40, "Payable", "<DebugDisableHighlights>k__BackingField", 0, true, 0x1D7B660, 78,
        "3a6c511d2cc2c739ceb5659338f09f931d332b2d81e6db6b2563d72134485fd3"},
    {0xCAFB5F0, "CurrencyBag", "<DebugHideCurrencyBag>k__BackingField", 0, true, 0x24C4A70, 78,
        "30e2af7eaf0aeb28dc7b893ae8b71171c5bd7b4d1463292702d6223893231862"},
    {0xCAD8780, "InterfaceOverlay", "DebugDisable", 0, true, 0x19EB0C0, 128,
        "7075a1f04cb86a616a5d5485726d58110b7f98be4a519ddd833994290af3735b"},
    {0xCA87E80, "Portal", "DebugDisableSpawns", 0x14, false, 0x19F07D0, 130,
        "2ebc27dc4f220fcc745adc179414a948aeca9723657fd74151058d36af2daa52"},
    {0xCAF1820, "Wallet", "<DebugDisableTaxes>k__BackingField", 1, true, 0x211F290, 79,
        "9b9a5c124899569b00d7ee6e94cceea5e4e71087f387b19a5a34316d78ba973b"},
    {0, "Director", "_playing", 0x150, true, 0x1A27980, 48,
        "fdd563b68c3320127f54edf7f310065c27a77922784347a713477d5b2d66ee6c", Game251SwitchOwner::Director},
    {0, "Player", "autoDropCoins", 0x2A8, false, 0x19EF5C0, 588,
        "3a21ed3d8250f5a9e0a727ffc5c8cc448eccd324103897b62bbb31783bfd0831", Game251SwitchOwner::Ruler},
    {0, "CurrencyConfig", "CanDropInWater", 0x50, true, 0x19D0A70, 275,
        "a1e1b0d718599a795879c3410e37ec40cd05dddab21e8d51d84e2a95f57ac076", Game251SwitchOwner::CoinConfig},
    {0, "Player", "timeBetweenCoins", 0x40, false, 0x1DDCA00, 7714,
        "636ebf3b9d8ba979c833c395308897ef11c828b20debe4e9ae284b82ade5d91c", Game251SwitchOwner::Ruler, true},
    {0xCB052D0, "Mover", "DebugDisableMovement", 0, false, 0x19EB1C0, 128,
        "48a72b08a2c2173fad60946067093b8345854bad70f4b26df5eef3c114987b2f"},
    {0xCA83740, "Player", "DebugReplaceSteed", 1, false, 0x19EF0A0, 130,
        "a9a1f8288005982534bcbb0eb0ec0a0c947fd68478657b48ab26646ba8830270"},
};
// Steam 2.5.4 (Windows x64, build 27444405). Same reviewed switch fields;
// type slots, code pins and lengths are from the 2.5.4 dump and image.
static constexpr Game251Switch kGame254Switches[] = {
    {0xCA879A0, "Player", "DebugInfiniteStamina", 0, false, 0x19ED370, 128,
        "91da59e10e06e582488aae279495cfbb3f92c9bcc1cf8044dc1d0afcf3598004"},
    {0xCAF4780, "ConstructionBuildingComponent", "<AllAutoBuild>k__BackingField", 0, false, 0x24A0A90, 78,
        "c53be42abbc1011d22e817f3a66c52c28ce0ff8b1ac234e4d7af74a0a37ef9b1"},
    {0xCA801A0, "Payable", "<DebugDisableHighlights>k__BackingField", 0, true, 0x1D7BDD0, 78,
        "84821011b5a16cd8edf00445090871f5431b37d973f7687892cedfe7fbdccc50"},
    {0xCAFF8B0, "CurrencyBag", "<DebugHideCurrencyBag>k__BackingField", 0, true, 0x24C8420, 78,
        "589728d383d29a4b8d99cb9769544d60c7bd0340f0e60bc8058d1293510d64bc"},
    {0xCADCA40, "InterfaceOverlay", "DebugDisable", 0, true, 0x19EB0C0, 128,
        "2e6d22bc4fa73b630547de3b6941d37a18bfa829c45a5a3c8986bea584a298cc"},
    {0xCA8C0E0, "Portal", "DebugDisableSpawns", 0x14, false, 0x19F07D0, 130,
        "9202a32b8d938eb1c4482e69cc04d4bc7fa5ab6bfa8e7f5535a08a0d73df6956"},
    {0xCAF5AE0, "Wallet", "<DebugDisableTaxes>k__BackingField", 1, true, 0x21220E0, 79,
        "b48ad1e2d56d5293aa60548cf44467ea0ca593f20eef3b3b4fb95b5941747bac"},
    {0, "Director", "_playing", 0x150, true, 0x1A279C0, 48,
        "fdd563b68c3320127f54edf7f310065c27a77922784347a713477d5b2d66ee6c", Game251SwitchOwner::Director},
    {0, "Player", "autoDropCoins", 0x2A8, false, 0x19EF5C0, 588,
        "d52f98fc74d028d7ded5cec30902ba275a1a1152f48a18a3f52540ebf5f08e6f", Game251SwitchOwner::Ruler},
    {0, "CurrencyConfig", "CanDropInWater", 0x50, true, 0x19D0A70, 275,
        "4f7f6558036b526e61263474d1108a8e33ec79817fc0964f0dd3ea9d331c958a", Game251SwitchOwner::CoinConfig},
    {0, "Player", "timeBetweenCoins", 0x40, false, 0x1DDD1D0, 7714,
        "1c710c0dffa1e00c9fc5d79b7007298720944b9dd18157bd48143704722157a4", Game251SwitchOwner::Ruler, true},
    {0xCB09590, "Mover", "DebugDisableMovement", 0, false, 0x19EB1C0, 128,
        "2432a17370f8524468c718dfbb8c3a4b2a203dc96ae486e2d15570f36f3243fa"},
    {0xCA879A0, "Player", "DebugReplaceSteed", 1, false, 0x19EF0A0, 130,
        "d230d03175c2641041b5e7ca577525f61453f2e27b84027d3d2f8488579be51d"},
};
// Steam 2.5.5 (Windows x64, build 27502081). Same reviewed switch fields;
// type slots, code pins and lengths are from the 2.5.5 dump and image.
static constexpr Game251Switch kGame255Switches[] = {
    {0xCA879E0, "Player", "DebugInfiniteStamina", 0, false, 0x19ED370, 128,
        "d886569540008b96d423e46309d7ce45be280af16e8e38a56a392160fa8d4e53"},
    {0xCAF47E0, "ConstructionBuildingComponent", "<AllAutoBuild>k__BackingField", 0, false, 0x24A0E40, 78,
        "47df5fddf257a54911f1ad1ea0ab59aeaca9f469b7b539facb1d8da4aa481392"},
    {0xCA801E0, "Payable", "<DebugDisableHighlights>k__BackingField", 0, true, 0x1D7BE80, 78,
        "36b1669a81670877ccdc73e4e1b5c8f318a57297c2569c6e2204585f02371912"},
    {0xCAFF910, "CurrencyBag", "<DebugHideCurrencyBag>k__BackingField", 0, true, 0x24C87D0, 78,
        "84c7d434974f2117153e61c82e9446e61052a221e506ca212a743a4bb1ebf326"},
    {0xCADCAA0, "InterfaceOverlay", "DebugDisable", 0, true, 0x19EB0C0, 128,
        "15b5de6306bb68e8ea3e24a6ee8f4d826e23d194631cdd9fb6a055a63a44f881"},
    {0xCA8C120, "Portal", "DebugDisableSpawns", 0x14, false, 0x19F07D0, 130,
        "c0332e80b0fa0fe4fea5e37571a107924ba52dc239f42c7f451f849743d1b698"},
    {0xCAF5B40, "Wallet", "<DebugDisableTaxes>k__BackingField", 1, true, 0x21223F0, 79,
        "a675fd4e2fe1b0dfbb4cc50e5ec069ac414f7dfec380e1feafcd7f320034103a"},
    {0x0, "Director", "_playing", 0x150, true, 0x1A279C0, 48,
        "fdd563b68c3320127f54edf7f310065c27a77922784347a713477d5b2d66ee6c", Game251SwitchOwner::Director},
    {0x0, "Player", "autoDropCoins", 0x2A8, false, 0x19EF5C0, 588,
        "a23029161ca415ab905cadb030e84164f1932c1f835582e68114574c4fbf69a5", Game251SwitchOwner::Ruler},
    {0x0, "CurrencyConfig", "CanDropInWater", 0x50, true, 0x19D0A70, 275,
        "a205e8812b565881326b984539b970061513286fdd73f15cbb1ea104fbd2f3f7", Game251SwitchOwner::CoinConfig},
    {0x0, "Player", "timeBetweenCoins", 0x40, false, 0x1DDD280, 7714,
        "8eea33e32fe653911a711008d089b435eeeec354506935364ac4aebaa9925615", Game251SwitchOwner::Ruler, true},
    {0xCB095F0, "Mover", "DebugDisableMovement", 0, false, 0x19EB1C0, 128,
        "72e8b6488e439887434d54c3db221e1aebc983161dad4f1ba9571db31b3b0642"},
    {0xCA879E0, "Player", "DebugReplaceSteed", 1, false, 0x19EF0A0, 130,
        "e10c277497fd6d0f2258c8d42b3af394c68c26462c6268b43e63768338c00870"},
};
static constexpr size_t kGame251SwitchCount = _countof(kGame251Switches);
static_assert(_countof(kGame253Switches) == kGame251SwitchCount, "2.5.3 switch count mismatch");
static_assert(_countof(kGame254Switches) == kGame251SwitchCount, "2.5.4 switch count mismatch");
static_assert(_countof(kGame255Switches) == kGame251SwitchCount, "2.5.5 switch count mismatch");
static const Game251Switch* ActiveGameSwitches() {
    if (g_GameBindingLayout != kGame251FullLayout) return kGame251Switches;
    if (IsGame255()) return kGame255Switches;
    if (IsGame254()) return kGame254Switches;
    if (IsGame253Exact()) return kGame253Switches;
    return kGame251Switches;
}

struct Game251SwitchLocation {
    uintptr_t address;
    uintptr_t klass;
    uintptr_t instance;
    uintptr_t native;
    uintptr_t memberClass = 0;
};

struct Game251SwitchChange {
    Game251SwitchLocation field;
    uint32_t original, applied;
};
static Game251SwitchChange g_Game251SwitchChanges[kGame251SwitchCount] = {};

// AdjustTime with a positive multiplier only assigns the Director setting.
static constexpr Game251Switch kGame251ClockRate = {
    0, "Director", "<ClockSpeedModifier>k__BackingField", 0x154, false, 0x1A27660, 56,
    "0e2b2516a39207f70ff1fc0befc2652c9fae10c68a6fe22d6075df8cb5158459", Game251SwitchOwner::Director, true,
};
static constexpr Game251Switch kGame253ClockRate = {
    0, "Director", "<ClockSpeedModifier>k__BackingField", 0x154, false, 0x1A275E0, 56,
    "0e2b2516a39207f70ff1fc0befc2652c9fae10c68a6fe22d6075df8cb5158459", Game251SwitchOwner::Director, true,
};
static constexpr Game251Switch kGame254ClockRate = {
    0, "Director", "<ClockSpeedModifier>k__BackingField", 0x154, false, 0x1A27620, 56,
    "0e2b2516a39207f70ff1fc0befc2652c9fae10c68a6fe22d6075df8cb5158459", Game251SwitchOwner::Director, true,
};
static constexpr Game251Switch kGame255ClockRate = {0x0, "Director", "<ClockSpeedModifier>k__BackingField", 0x154, false, 0x1A27620, 56,
        "0e2b2516a39207f70ff1fc0befc2652c9fae10c68a6fe22d6075df8cb5158459", Game251SwitchOwner::Director, true};
static const Game251Switch& ActiveGameClockRate() {
    if (g_GameBindingLayout != kGame251FullLayout) return kGame251ClockRate;
    if (IsGame255()) return kGame255ClockRate;
    if (IsGame254()) return kGame254ClockRate;
    if (IsGame253Exact()) return kGame253ClockRate;
    return kGame251ClockRate;
}
static Game251SwitchChange g_Game251ClockChange = {};

static bool VerifyGame251Function(uintptr_t rva,unsigned length,const char* expected) {
    uint8_t body[8192];
    if (length > sizeof(body) || !Core_ReadProcessMem(g_GameAssemblyBase + rva, body, length)) return false;
    SHA256_CTX hash;
    uint8_t digest[32];
    sha256_init(&hash);
    sha256_update(&hash, body, length);
    sha256_final(&hash, digest);
    constexpr char hex[] = "0123456789abcdef";
    for (unsigned i = 0; i < sizeof(digest); ++i) {
        if (expected[i * 2] != hex[digest[i] >> 4] ||
            expected[i * 2 + 1] != hex[digest[i] & 15]) return false;
    }
    return true;
}

static uintptr_t Game251SwitchClass(const Game251Switch& control) {
    const uintptr_t klass = Core_ReadPtr(g_GameAssemblyBase + control.typeSlot);
    if (CapacityNameEquals(Core_ReadPtr(klass + 0x10), control.typeName)) return klass;
    if (control.typeSlot != 0xCA75E90 && control.typeSlot != 0xCA7BF40 && control.typeSlot != 0xCA801A0) return 0;
    // The Payable TypeInfo slot can remain lazy in retail gameplay. Its
    // element class is already initialized for the live Payable[].
    const uintptr_t managers = GetManagersInst();
    const uintptr_t payables = managers ? Core_ReadPtr(managers + 0x90) : 0;
    const uintptr_t managerClass = Core_ReadPtr(payables);
    if (!CapacityNameEquals(Core_ReadPtr(managerClass + 0x10), "PayableManager")) return 0;
    const uintptr_t array = Core_ReadPtr(payables + 0x20);
    const uintptr_t arrayClass = Core_ReadPtr(array);
    if (!CapacityNameEquals(Core_ReadPtr(arrayClass + 0x10), "Payable[]")) return 0;
    return Core_ReadPtr(arrayClass + 0x40);
}

static uintptr_t Game251SwitchAddress(const Game251Switch& control, uintptr_t klass, uintptr_t instance) {
    if (!klass || !CapacityNameEquals(Core_ReadPtr(klass + 0x10), control.typeName) ||
        !CapacityNameEquals(Core_ReadPtr(klass + 0x18), "")) return 0;
    const uintptr_t table = Core_ReadPtr(klass + 0x80);
    const uintptr_t fields = instance ? instance : Core_ReadPtr(klass + 0xB8);
    uint16_t count = 0;
    if (!table || !fields || !Core_ReadProcessMem(klass + 0x124, &count, sizeof(count)) ||
        count == 0 || count > 512) return 0;
    for (unsigned i = 0; i < count; ++i) {
        const uintptr_t field = table + i * 32;
        if (!CapacityNameEquals(Core_ReadPtr(field), control.fieldName)) continue;
        uint32_t type = 0;
        if (Core_ReadPtr(field + 0x10) != klass ||
            Core_ReadInt(field + 0x18) != static_cast<int>(control.fieldOffset) ||
            !Core_ReadProcessMem(Core_ReadPtr(field + 8) + 8, &type, sizeof(type)) ||
            bool(type & 0x10) != (instance == 0) || ((type >> 16) & 255) != (control.floatingPoint ? 0x0C : 2)) return 0;
        return fields + control.fieldOffset;
    }
    return 0;
}

struct Game251ControlScene {
    uintptr_t managers, kingdom, game, player, playerNative, camera, cameraNative;
};
static Game251ControlScene g_Game251ClockScene = {};

static bool GetGame251ControlScene(Game251ControlScene& scene) {
    scene.managers = GetManagersInst();
    if (!scene.managers) return false;
    const uintptr_t coop = CapacityCoopFlag(scene.managers);
    uint8_t enabled = 0xFF;
    if (!coop || !Core_ReadProcessMem(coop, &enabled, 1) || enabled != 0) return false;
    scene.kingdom = Core_ReadPtr(scene.managers + 0x58);
    scene.game = Core_ReadPtr(scene.managers + 0x80);
    if (!scene.kingdom || !scene.game) return false;
    scene.player = Core_ReadPtr(scene.kingdom + 0x80);
    scene.camera = Core_ReadPtr(scene.game + 0x98);
    // The engine can keep a live P2 object in a single-player map.
    // Managers.COOP_ENABLED above reflects the active gameplay mode.
    if (!scene.player || !scene.camera) return false;
    scene.playerNative = Core_ReadPtr(scene.player + 0x10);
    scene.cameraNative = Core_ReadPtr(scene.camera + 0x10);
    uint8_t authority = 0;
    return IsValidUserPtr(scene.playerNative) && IsValidUserPtr(scene.cameraNative) &&
        Core_ReadPtr(scene.player) == Core_ReadPtr(g_GameAssemblyBase + ActiveGameSwitches()[0].typeSlot) &&
        Core_ReadProcessMem(scene.player + 0x220, &authority, 1) && authority == 1;
}

static uintptr_t Game251SwitchInstance(const Game251Switch& control, const Game251ControlScene& scene) {
    if (control.owner == Game251SwitchOwner::Director) return Core_ReadPtr(scene.managers + 0x30);
    if (control.owner == Game251SwitchOwner::Ruler) return scene.player;
    if (control.owner == Game251SwitchOwner::CoinConfig) {
        // Use the game's registry just as the original coin-only setting does.
        const uintptr_t manager = Core_ReadPtr(scene.managers + 0x50);
        if (!CapacityNameEquals(Core_ReadPtr(Core_ReadPtr(manager) + 0x10), "CurrencyManager")) return 0;
        const uintptr_t list = Core_ReadPtr(manager + 0x20);
        const uintptr_t array = Core_ReadPtr(list + 0x10);
        const int count = Core_ReadInt(list + 0x18);
        if (!array || count <= 0 || count > 32 || Core_ReadInt(array + 0x18) < count) return 0;
        struct Mapping { int32_t currency; uintptr_t config; } entries[32];
        if (!Core_ReadProcessMem(array + 0x20, entries, count * sizeof(Mapping))) return 0;
        if (Core_ReadPtr(list + 0x10) != array || Core_ReadInt(list + 0x18) != count) return 0;
        uintptr_t coins = 0;
        for (int i = 0; i < count; ++i) {
            if (entries[i].currency != 0) continue;
            const uintptr_t config = entries[i].config;
            int32_t currency = -1;
            if (coins || !config || !Core_ReadProcessMem(config + 0x18, &currency, sizeof(currency)) || currency != 0)
                return 0;
            coins = config;
        }
        return coins;
    }
    return 0;
}

static Game251SwitchLocation FindGame251Switch(const Game251Switch& control, const Game251ControlScene& scene) {
    const bool isStatic = control.owner == Game251SwitchOwner::Static;
    const uintptr_t instance = isStatic ? 0 : Game251SwitchInstance(control, scene);
    const uintptr_t klass = isStatic ? Game251SwitchClass(control) : Core_ReadPtr(instance);
    const uintptr_t native = instance ? Core_ReadPtr(instance + 0x10) : 0;
    if (!isStatic && !IsValidUserPtr(native)) return {};
    return {Game251SwitchAddress(control, klass, instance), klass, instance, native};
}

static float Game251Float(uint32_t value) {
    float result;
    memcpy(&result, &value, sizeof(result));
    return result;
}

static bool ReadGame251Setting(uintptr_t address, const Game251Switch& control, uint32_t& value) {
    value = 0;
    if (!address || !Core_ReadProcessMem(address, &value, control.floatingPoint ? sizeof(value) : 1)) return false;
    return control.floatingPoint || value <= 1;
}

// Only the typed switch and mount setters call this with their checked field.
// The short-lived handle never changes page protections.
static HANDLE OpenGame251DataHandle(DWORD extraAccess) {
    HANDLE handle = OpenProcess(PROCESS_QUERY_INFORMATION | extraAccess, FALSE, g_TargetPid);
    if (!handle) return nullptr;
    FILETIME attachedStart, writeStart, exited, kernel, user;
    if (GetProcessTimes(g_hProcess, &attachedStart, &exited, &kernel, &user) &&
        GetProcessTimes(handle, &writeStart, &exited, &kernel, &user) &&
        CompareFileTime(&attachedStart, &writeStart) == 0) return handle;
    CloseHandle(handle);
    return nullptr;
}

template<typename T>
static bool WriteGame251Field(uintptr_t address, T expected, T value) {
    const HANDLE writeHandle = OpenGame251DataHandle(PROCESS_VM_WRITE | PROCESS_VM_OPERATION);
    if (!writeHandle) return false;
    MEMORY_BASIC_INFORMATION region = {};
    SIZE_T written = 0;
    T before;
    const bool changed = VirtualQueryEx(writeHandle, reinterpret_cast<const void*>(address), &region, sizeof(region)) &&
        region.State == MEM_COMMIT && region.Protect == PAGE_READWRITE &&
        region.RegionSize >= sizeof(T) &&
        (address - reinterpret_cast<uintptr_t>(region.BaseAddress)) <= region.RegionSize - sizeof(T) &&
        Core_ReadProcessMem(address, &before, sizeof(T)) && before == expected &&
        WriteProcessMemory(writeHandle, reinterpret_cast<void*>(address), &value, sizeof(T), &written) &&
        written == sizeof(T);
    CloseHandle(writeHandle);
    return changed;
}

static bool WriteGame251Setting(uintptr_t address, const Game251Switch& control, uint32_t before, uint32_t desired) {
    if (control.floatingPoint) return WriteGame251Field(address, before, desired);
    return WriteGame251Field(address, static_cast<uint8_t>(before), static_cast<uint8_t>(desired));
}

static bool SteedPageReleased(uintptr_t address) {
    const bool separateHandle = g_GameBindingLayout == kGame251HudLayout;
    const HANDLE handle = separateHandle ? OpenGame251DataHandle(0) : g_hProcess;
    if (!handle) return false;
    MEMORY_BASIC_INFORMATION page = {};
    const bool released = VirtualQueryEx(handle, reinterpret_cast<const void*>(address), &page, sizeof(page)) &&
        page.State != MEM_COMMIT;
    if (separateHandle) CloseHandle(handle);
    return released;
}

static bool RestoreGame251Setting(const Game251Switch& control, Game251SwitchChange& change) {
    const auto& field = change.field;
    if (!field.address) return true;
    if (field.instance) {
        uintptr_t identity[3] = {};
        if (!Core_ReadProcessMem(field.instance, identity, sizeof(identity))) {
            if (!SteedPageReleased(field.instance)) return false;
            change = {};
            return true;
        }
        if (identity[0] != field.klass || identity[2] != field.native) {
            change = {};
            return true;
        }
    }
    const uintptr_t address = Game251SwitchAddress(control, field.memberClass ? field.memberClass : field.klass, field.instance);
    if (address != field.address) return false;
    uint32_t seen;
    if (!ReadGame251Setting(address, control, seen) ||
        (seen == change.applied &&
         (!WriteGame251Setting(address, control, change.applied, change.original) ||
          !ReadGame251Setting(address, control, seen) || seen != change.original))) return false;
    change = {};
    return true;
}

static bool RestoreGame251Switch(unsigned id) {
    return RestoreGame251Setting(ActiveGameSwitches()[id], g_Game251SwitchChanges[id]);
}

EXPORT_API int __cdecl Core_Game251Switch(int id, int request) {
    NativeStateGuard guard;
    if (!g_Attached || (g_GameBindingLayout != kGame251HudLayout && !(IsGame253() && g_GameBindingLayout == kGame251FullLayout)) ||
        id < 0 || id >= static_cast<int>(kGame251SwitchCount) || request < -1 || request > 1) return -1;
    const auto& control = ActiveGameSwitches()[id];
    if (!VerifyGame251Function(control.evidenceRva, control.evidenceLength, control.evidenceSha256)) return -1;
    // These settings temporarily override the game's existing values.
    if (request == 0 && (control.owner == Game251SwitchOwner::CoinConfig || control.floatingPoint))
        return RestoreGame251Switch(id) ? 0 : -1;
    Game251ControlScene scene = {}, confirmed = {};
    if ((request != -1 || control.owner != Game251SwitchOwner::Static) && !GetGame251ControlScene(scene)) return -1;
    const auto field = FindGame251Switch(control, scene);
    const uintptr_t address = field.address;
    auto& previous = g_Game251SwitchChanges[id];
    uint32_t before;
    if (!ReadGame251Setting(address, control, before)) return -1;
    if (request == -1) {
        if (control.floatingPoint)
            return previous.field.address == address && previous.field.native == field.native && before == previous.applied;
        return control.inverted ? 1 - before : before;
    }

    if (previous.field.address &&
        (previous.field.address != address || previous.field.native != field.native) &&
        !RestoreGame251Switch(id)) return -1;
    if (!GetGame251ControlScene(confirmed) || memcmp(&scene, &confirmed, sizeof(scene))) return -1;
    if (field.instance && (Game251SwitchInstance(control, confirmed) != field.instance ||
                          Core_ReadPtr(field.instance + 0x10) != field.native)) return -1;
    uint32_t desired = control.inverted ? 1 - request : request;
    if (control.floatingPoint) {
        if (previous.field.address) return before == previous.applied ? 1 : -1;
        const float original = Game251Float(before);
        if (!(original >= .03f && original <= 4.f)) return -1;
        const float interval = (std::max)(.025f, original / 4.f);
        memcpy(&desired, &interval, sizeof(desired));
    }
    if (before == desired) return request;
    const uint32_t original = previous.field.address && before == previous.applied ? previous.original : before;
    if (!WriteGame251Setting(address, control, before, desired)) return -1;
    // Keep ownership across a scene change or a failed readback.
    previous = {field, original, desired};
    uint32_t seen;
    if (!ReadGame251Setting(address, control, seen) || seen != desired) return -1;
    if (original == desired) previous = {};
    if (!GetGame251ControlScene(confirmed) || memcmp(&scene, &confirmed, sizeof(scene))) return -1;
    return request;
}

static int CheckGame251ClockEvent(uintptr_t director) {
    float redMoonPause[2], hour;
    if (!Core_ReadProcessMem(director + 0x30, redMoonPause, sizeof(redMoonPause)) ||
        !Core_ReadProcessMem(director + 0xB8, &hour, sizeof(hour)) ||
        !(redMoonPause[0] >= 0 && redMoonPause[1] <= 24 && redMoonPause[0] <= redMoonPause[1]) ||
        !(hour >= 0 && hour <= 24)) return 0;
    return hour >= redMoonPause[0] && hour <= redMoonPause[1] ? -2 : 1;
}

// -1 reads the current rate. Options 0..3 select a preset; 4 doubles the rate.
EXPORT_API int __cdecl Core_Game251ClockRate(int option, float* observed) {
    NativeStateGuard guard;
    const bool native253 = IsGame253() && g_GameBindingLayout == kGame251FullLayout;
    const bool is255 = native253 && IsGame255();
    const bool is254 = native253 && IsGame254();
    if (!g_Attached || (g_GameBindingLayout != kGame251HudLayout && !native253) || !observed ||
        option < -1 || option > 4) return 0;
    const auto& control = ActiveGameClockRate();
    const uintptr_t redMoonRva = is255 ? 0x1A268A0 : is254 ? 0x1A268A0 : native253 ? 0x1A26860 : 0x1A268E0;
    const char* redMoonHash = is255
        ? "d2973733086ab7adb970579e919b89be8daec7b60dd721fb21ca4a0fd1e4ce23"
        : is254
        ? "52cb100851b830bc0efc5bb43a33397472b86347c97d92675cbc4b66d26498e2"
        : native253
            ? "60b0be7cabcb4bf2e9bf990a12841adc319a3c1578d905434a443a4fef0b4ce8"
            : "f9df87c93a213b9575db6c012e3f090f11842a7ad8a05faeae359114a39f109c";
    const uintptr_t betweenRva = is255 ? 0x1AB89A0 : is254 ? 0x1AB89A0 : native253 ? 0x1AB88E0 : 0x1AB8960;
    if (!VerifyGame251Function(control.evidenceRva, control.evidenceLength, control.evidenceSha256) ||
        !VerifyGame251Function(redMoonRva, 188, redMoonHash) ||
        !VerifyGame251Function(betweenRva, 162, "f18da0e835d301e4bebcae65a219b01be500f60262279f47470d76c612eb9c8c")) return 0;

    Game251ControlScene scene = {}, confirmed = {};
    if (!GetGame251ControlScene(scene)) return 0;
    const auto field = FindGame251Switch(control, scene);
    auto& change = g_Game251ClockChange;
    if (option >= 0 && change.field.address &&
        (memcmp(&scene, &g_Game251ClockScene, sizeof(scene)) ||
         change.field.address != field.address || change.field.native != field.native) &&
        !RestoreGame251Setting(control, change)) return 0;
    uint32_t before;
    if (!ReadGame251Setting(field.address, control, before)) return 0;
    const float current = Game251Float(before);
    if (!(current > 0 && current <= 8) && (current != 0 || option > 0)) return -3;
    if (option == -1) { *observed = current; return 1; }
    if (!GetGame251ControlScene(confirmed) || memcmp(&scene, &confirmed, sizeof(scene)) ||
        Game251SwitchInstance(control, confirmed) != field.instance ||
        Core_ReadPtr(field.instance + 0x10) != field.native) return 0;
    const int event = CheckGame251ClockEvent(field.instance);
    if (event != 1) return event;
    const float presets[] = {1.f, 2.f, 4.f, 8.f};
    const float desired = option == 4 ? (std::min)(8.f, (std::max)(1.f, current * 2.f)) : presets[option];
    uint32_t applied;
    memcpy(&applied, &desired, sizeof(applied));
    if (before != applied) {
        const uint32_t original = change.field.address && before == change.applied ? change.original : before;
        if (!WriteGame251Setting(field.address, control, before, applied)) return 0;
        change = {field, original, applied};
        g_Game251ClockScene = scene;
    }
    uint32_t seen;
    if (!ReadGame251Setting(field.address, control, seen) || seen != applied) return 0;
    if (change.field.address && change.original == applied) change = {};
    if (!GetGame251ControlScene(confirmed) || memcmp(&scene, &confirmed, sizeof(scene)) ||
        Game251SwitchInstance(control, confirmed) != field.instance ||
        Core_ReadPtr(field.instance + 0x10) != field.native) return 0;
    *observed = desired;
    return 1;
}

struct Game251ManagedSetSlot {
    int32_t hash, next;
    uintptr_t object;
};

#include "game251_mount_cooldown.h"
#include "game251_archer_spacing.h"
#include "game251_camp_rate.h"

static void ResetGame251Switches() {
    for (auto& change : g_Game251SwitchChanges) change = {};
    g_Game251ClockChange = {};
    g_Game251ClockScene = {};
    ResetGame251MountCooldown();
    ResetGame251ArcherSpacing();
    ResetGame251CampRate();
}

static bool RestoreGame251Switches() {
    bool restored = RestoreGame251MountCooldown();
    if (!RestoreGame251ArcherSpacing()) restored = false;
    if (!RestoreGame251CampRate()) restored = false;
    if (!RestoreGame251Setting(ActiveGameClockRate(), g_Game251ClockChange)) restored = false;
    for (unsigned i = 0; i < kGame251SwitchCount; ++i)
        if (!RestoreGame251Switch(i)) restored = false;
    return restored;
}

static void MaintainGame251Switches() {
    if (!g_Game251ClockChange.field.address &&
        !std::any_of(std::begin(g_Game251SwitchChanges), std::end(g_Game251SwitchChanges),
                     [](const Game251SwitchChange& change) { return change.field.address != 0; })) return;
    Game251ControlScene scene = {};
    if (!GetGame251ControlScene(scene)) {
        if (!RestoreGame251Switches()) SetNativeMessage("Game251 switch restore pending");
        return;
    }
    const auto& clock = g_Game251ClockChange.field;
    const auto& clockControl = ActiveGameClockRate();
    if (clock.instance && (memcmp(&scene, &g_Game251ClockScene, sizeof(scene)) ||
                           Game251SwitchInstance(clockControl, scene) != clock.instance ||
                           Core_ReadPtr(clock.instance + 0x10) != clock.native) &&
        !RestoreGame251Setting(clockControl, g_Game251ClockChange))
        SetNativeMessage("Game251 clock restore pending");
    const Game251Switch* switches = ActiveGameSwitches();
    for (unsigned i = 0; i < kGame251SwitchCount; ++i) {
        const auto& field = g_Game251SwitchChanges[i].field;
        if (field.instance && (Game251SwitchInstance(switches[i], scene) != field.instance ||
                              Core_ReadPtr(field.instance + 0x10) != field.native) &&
            !RestoreGame251Switch(i)) SetNativeMessage("Game251 switch restore pending");
    }
}

static bool Game251SteedLayout(uintptr_t mount) {
    uintptr_t klass = Core_ReadPtr(mount);
    for (int depth = 0; klass && depth < 8; ++depth, klass = Core_ReadPtr(klass + 0x58)) {
        if (!CapacityNameEquals(Core_ReadPtr(klass + 0x10), "Steed")) continue;
        const uintptr_t table = Core_ReadPtr(klass + 0x80);
        uint16_t count = 0;
        if (!table || !CapacityNameEquals(Core_ReadPtr(klass + 0x18), "") ||
            !Core_ReadProcessMem(klass + 0x124, &count, sizeof(count)) || count > 512) return false;
        unsigned found = 0;
        for (unsigned i = 0; i < count; ++i) {
            const uintptr_t field = table + i * 32;
            const int offset = Core_ReadInt(field + 0x18);
            if (offset != 0x170 && offset != 0x174) continue;
            uint32_t type = 0;
            if (Core_ReadPtr(field + 0x10) == klass &&
                Core_ReadProcessMem(Core_ReadPtr(field + 8) + 8, &type, sizeof(type)) &&
                !(type & 0x10) && ((type >> 16) & 255) == 0x0C &&
                CapacityNameEquals(Core_ReadPtr(field), offset == 0x170 ? "walkSpeed" : "runSpeed"))
                found |= offset == 0x170 ? 1 : 2;
        }
        return found == 3;
    }
    return false;
}

static bool WriteSteedSpeedField(const SteedSpeedEntry& entry,int index,float previous,float desired) {
    const uintptr_t address = entry.mount + 0x170 + index * sizeof(float);
    if (g_GameBindingLayout != kGame251HudLayout && !IsGame253()) return Core_WriteFloat(address, desired) != 0;
    return index >= 0 && index < 2 && isfinite(desired) && desired > 0.f && desired <= 400.f &&
        Core_ReadPtr(entry.mount + 0x10) == entry.native && Game251SteedLayout(entry.mount) &&
        WriteGame251Field(address, previous, desired);
}

static bool Game251MoveControlsReady(Game251ControlScene& scene) {
    const bool native253 = IsGame253() && g_GameBindingLayout == kGame251FullLayout;
    return GetGame251ControlScene(scene) &&
        (IsGame255()
            ? VerifyGame251Function(0x1DD8680, 1800,
                  "0906bd9f28122136805fd3785d181c59878c34d741caadbf1bd42553c1e7b394")
            : IsGame254()
            ? VerifyGame251Function(0x1DD85D0, 1800,
                  "973710eb5d9c083cbf33000c65bc6aea268b1c0a5f9818f56e234f349839203d")
            : native253
                ? VerifyGame251Function(0x1DD7E00, 1800,
                      "9d22a91af4d0bdae52b9484b2214376a430e9f797b950f19f2d6b6595e7d157a")
                : VerifyGame251Function(0x1DD6EC0, 1800,
                      "fb5e78e5adcd2c25ecd3838987d55075354e6468ff699a85cb6138fbae66c2bc"));
}
