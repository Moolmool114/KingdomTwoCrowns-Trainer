#pragma once

// Steam 2.5.2 (Windows x64, build 27257709) uses the 2.5.1 object layout.
// Select this assembly independently before using its relocated entries.
static constexpr int kGame252AttachLayout = 4;
static constexpr DWORD kGame252ImageSize = 0xD9B5000;
static constexpr DWORD kGame252FunctionTableSize = 7383936;
static constexpr uint8_t kGame252FunctionTableDigest[32] = {0xAD, 0x9D, 0x38, 0x1E, 0x53, 0xC0, 0xA2, 0xBC, 0x09, 0x3B, 0x6A, 0xC1, 0x20, 0x2A, 0x03, 0x50, 0x5F, 0xB9, 0x1F, 0xBA, 0x47, 0xD7, 0xDC, 0xFE, 0xCD, 0xCC, 0x30, 0xB7, 0x6D, 0xC0, 0x8B, 0xAD};
static constexpr uintptr_t kGame252ManagersMethodSlot = 0xCAA4798;
static constexpr uintptr_t kGame252WallClassSlot = 0xCAF0700;
static constexpr uint8_t kGame252WorldAuthPrefix[17] = {0x48, 0x89, 0x4C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x50, 0x0F, 0xB6, 0x05, 0x13, 0x75, 0x06, 0x0B};

static constexpr uintptr_t Game252Rva(uintptr_t reference) {
    switch (reference) {
        case 0x1744330: return 0x1744400;
        case 0x1A460A0: return 0x1A46020;
        case 0x1C8AA70: return 0x1C8A9F0;
        case 0x1C8DBB0: return 0x1C8DB30;
        case 0x1D0E9C0: return 0x1D0F100;
        case 0x1D162A0: return 0x1D169E0;
        case 0x1DA76B0: return 0x1DA7DF0;
        case 0x1DA80E0: return 0x1DA8820;
        case 0x1DCA7E0: return 0x1DCAF20;
        case 0x20A5110: return 0x20A7870;
        case 0x2113F50: return 0x21166B0;
        case 0x2114E08: return 0x2117568;
        case 0x2115680: return 0x2117DE0;
        case 0x2117360: return 0x2119AC0;
        case 0x21189B0: return 0x211B110;
        case 0x2118AC9: return 0x211B229;
        case 0x21199A0: return 0x211C100;
        case 0x211A8F0: return 0x211D050;
        case 0x2496C50: return 0x249A420;
        case 0x24BA990: return 0x24BE160;
        case 0x24BAF10: return 0x24BE6E0;
        case 0x24BDD80: return 0x24C1550;
        case 0x24BE7B0: return 0x24C1F80;
        case 0x24BEF20: return 0x24C26F0;
        case 0x24BFC30: return 0x24C3400;
        case 0x89933D0: return 0x8996C20;
        case 0x89935D0: return 0x8996E20;
        case 0x899F820: return 0x89A3070;
        case 0x89C3160: return 0x89C69B0;
        case 0x89C4480: return 0x89C7CD0;
        case 0xCA9E3A8: return 0xCAA3660;
        case 0xCAA0D58: return 0xCAA6010;
        case 0xCAA8CE0: return 0xCAADFA8;
        case 0xCAB5498: return 0xCABAA30;
        case 0xCAD5AE8: return 0xCADABD0;
        case 0xCB03CB8: return 0xCB08DA0;
        default: return reference;
    }
}
