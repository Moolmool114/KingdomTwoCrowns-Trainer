#pragma once

// Steam 2.5.5 (Windows x64, build 27502081) uses the 2.5.1 object layout.
// Select this assembly independently before using its relocated entries.

static constexpr int kGame255AttachLayout = 7;
static constexpr DWORD kGame255ImageSize = 0xD9BA000;
static constexpr DWORD kGame255FunctionTableSize = 7384536;
static constexpr uint8_t kGame255FunctionTableDigest[32] = {0xA7, 0x71, 0xFA, 0xDD, 0xCA, 0xE3, 0x35, 0xA1, 0x1D, 0xDE, 0x47, 0x7A, 0x4D, 0x7E, 0xB0, 0x7F, 0x55, 0xA9, 0xAC, 0xBC, 0x7A, 0xFA, 0x66, 0xC1, 0xBB, 0xA8, 0x44, 0x02, 0x83, 0x18, 0x6A, 0xB0};
static constexpr uintptr_t kGame255ManagersMethodSlot = 0xCAA9E80;
static constexpr uintptr_t kGame255WallClassSlot = 0xCAF5A50;
static constexpr uint8_t kGame255WorldAuthPrefix[17] = {0x48, 0x89, 0x4C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x50, 0x0F, 0xB6, 0x05, 0x05, 0xD4, 0x06, 0x0B};

static constexpr uintptr_t Game255Rva(uintptr_t reference) {
    switch (reference) {
        case 0x1744330: return 0x17444B0; // il2cpp_init
        case 0x1A460A0: return 0x1A46060; // Droppable.Drop(2)
        case 0x1C8AA70: return 0x1C8B310; // MainCamera.LateUpdate
        case 0x1C8DBB0: return 0x1C8E680; // MainCamera.SetTarget(4)
        case 0x1D0E9C0: return 0x1D0E4D0; // NetworkBigBoss.get_HasWorldAuth
        case 0x1D162A0: return 0x1D15A60; // NetworkPostbox.RegisterObject(2)
        case 0x1DA76B0: return 0x1DA8E10; // PayableUpgrade.SetNextPrefab
        case 0x1DA80E0: return 0x1DA9840; // PayableUpgrade.UpgradeNow
        case 0x1DCA7E0: return 0x1DCBF40; // Player.CoinFellFromBag
        case 0x20A5110: return 0x20AB5A0; // DebugTeleportButton.TryGetTeleportLocationPosition
        case 0x2113F50: return 0x211A420; // Wallet.AddCurrency
        case 0x2114E08: return 0x211B2D8; // Wallet.DropCurrency CanDropCurrency call site
        case 0x2115680: return 0x211BB50; // Wallet.FastSetCurrency
        case 0x2117360: return 0x211D830; // Wallet.Persistent.IBehaviour.ApplyData
        case 0x21189B0: return 0x211EE80; // Wallet.SetCurrency
        case 0x2118AC9: return 0x211EF99; // Wallet.SetCurrency TotalCapacity bound
        case 0x21199A0: return 0x211FE70; // Wallet.SuckCurrency
        case 0x211A8F0: return 0x2120DC0; // Wallet.TryToGrabCurrency
        case 0x2496C50: return 0x249ED90; // ConstructionBuildingComponent.ForceComplete
        case 0x24BA990: return 0x24C2AD0; // CurrencyBag.AddCurrency
        case 0x24BAF10: return 0x24C3050; // CurrencyBag.CurrencyFell
        case 0x24BDD80: return 0x24C5EC0; // CurrencyBag.RemoveCurrency
        case 0x24BE7B0: return 0x24C68F0; // CurrencyBag.ShowCurrency
        case 0x24BEF20: return 0x24C7060; // CurrencyBag.SpawnCurrency
        case 0x24BFC30: return 0x24C7D70; // CurrencyBag.StartShow
        case 0x89933D0: return 0x899B590; // Component.get_gameObject
        case 0x89935D0: return 0x899B790; // Component.get_transform
        case 0x899F820: return 0x89A79E0; // GameObject.SetActive
        case 0x89C3160: return 0x89CB320; // Transform.get_position
        case 0x89C4480: return 0x89CC640; // Transform.set_position
        case 0xCA9E3A8: return 0xCAA8D48; // CameraMarshaller.get_Inst slot
        case 0xCAA0D58: return 0xCAAB6F8; // DebugTools Awake method slot
        case 0xCAA8CE0: return 0xCAB37A8; // BiomeData.GetAssetSwap<GameObject> slot
        case 0xCAB5498: return 0xCAC0410; // Object.Instantiate<GameObject> slot
        case 0xCAD5AE8: return 0xCADFF20; // IslandSaveData_TypeInfo slot
        case 0xCB03CB8: return 0xCB0E0F0; // NetworkPostbox_TypeInfo slot
        default: return reference;
    }
}
