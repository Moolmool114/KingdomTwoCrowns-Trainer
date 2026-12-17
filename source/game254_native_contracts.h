#pragma once

// Steam 2.5.4 (Windows x64, build 27444405) uses the 2.5.1 object layout.
// Select this assembly independently before using its relocated entries.

static constexpr int kGame254AttachLayout = 6;
static constexpr DWORD kGame254ImageSize = 0xD9BA000;
static constexpr DWORD kGame254FunctionTableSize = 7384488;
static constexpr uint8_t kGame254FunctionTableDigest[32] = {0xA0, 0xA6, 0x85, 0x39, 0x5E, 0xBB, 0xDD, 0xEC, 0xD3, 0x96, 0x7B, 0xCD, 0xD7, 0x0B, 0xC5, 0x9D, 0x84, 0x18, 0x93, 0x53, 0xEC, 0x0B, 0x57, 0x7A, 0x5C, 0xBC, 0x83, 0x8A, 0xD1, 0x5C, 0x5E, 0xA9};
static constexpr uintptr_t kGame254ManagersMethodSlot = 0xCAA9E20;
static constexpr uintptr_t kGame254WallClassSlot = 0xCAF59F0;
static constexpr uint8_t kGame254WorldAuthPrefix[17] = {0x48, 0x89, 0x4C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x50, 0x0F, 0xB6, 0x05, 0x35, 0xD4, 0x06, 0x0B};

static constexpr uintptr_t Game254Rva(uintptr_t reference) {
    switch (reference) {
        case 0x1744330: return 0x17444B0; // il2cpp_init
        case 0x1A460A0: return 0x1A46060; // Droppable.Drop(2)
        case 0x1C8AA70: return 0x1C8B2E0; // MainCamera.LateUpdate
        case 0x1C8DBB0: return 0x1C8E650; // MainCamera.SetTarget(4)
        case 0x1D0E9C0: return 0x1D0E420; // NetworkBigBoss.get_HasWorldAuth
        case 0x1D162A0: return 0x1D159B0; // NetworkPostbox.RegisterObject(2)
        case 0x1DA76B0: return 0x1DA8D60; // PayableUpgrade.SetNextPrefab
        case 0x1DA80E0: return 0x1DA9790; // PayableUpgrade.UpgradeNow
        case 0x1DCA7E0: return 0x1DCBE90; // Player.CoinFellFromBag
        case 0x20A5110: return 0x20AB260; // DebugTeleportButton.TryGetTeleportLocationPosition
        case 0x2113F50: return 0x211A110; // Wallet.AddCurrency
        case 0x2114E08: return 0x211AFC8; // Wallet.DropCurrency CanDropCurrency call site
        case 0x2115680: return 0x211B840; // Wallet.FastSetCurrency
        case 0x2117360: return 0x211D520; // Wallet.Persistent.IBehaviour.ApplyData
        case 0x21189B0: return 0x211EB70; // Wallet.SetCurrency
        case 0x2118AC9: return 0x211EC89; // Wallet.SetCurrency TotalCapacity bound
        case 0x21199A0: return 0x211FB60; // Wallet.SuckCurrency
        case 0x211A8F0: return 0x2120AB0; // Wallet.TryToGrabCurrency
        case 0x2496C50: return 0x249E9E0; // ConstructionBuildingComponent.ForceComplete
        case 0x24BA990: return 0x24C2720; // CurrencyBag.AddCurrency
        case 0x24BAF10: return 0x24C2CA0; // CurrencyBag.CurrencyFell
        case 0x24BDD80: return 0x24C5B10; // CurrencyBag.RemoveCurrency
        case 0x24BE7B0: return 0x24C6540; // CurrencyBag.ShowCurrency
        case 0x24BEF20: return 0x24C6CB0; // CurrencyBag.SpawnCurrency
        case 0x24BFC30: return 0x24C79C0; // CurrencyBag.StartShow
        case 0x89933D0: return 0x899B1E0; // Component.get_gameObject
        case 0x89935D0: return 0x899B3E0; // Component.get_transform
        case 0x899F820: return 0x89A7630; // GameObject.SetActive
        case 0x89C3160: return 0x89CAF70; // Transform.get_position
        case 0x89C4480: return 0x89CC290; // Transform.set_position
        case 0xCA9E3A8: return 0xCAA8CE8; // CameraMarshaller.get_Inst slot
        case 0xCAA0D58: return 0xCAAB698; // DebugTools Awake method slot
        case 0xCAA8CE0: return 0xCAB3658; // BiomeData.GetAssetSwap<GameObject> slot
        case 0xCAB5498: return 0xCAC02C0; // Object.Instantiate<GameObject> slot
        case 0xCAD5AE8: return 0xCADFEC0; // IslandSaveData_TypeInfo slot
        case 0xCB03CB8: return 0xCB0E090; // NetworkPostbox_TypeInfo slot
        default: return reference;
    }
}
