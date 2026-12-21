#pragma once

// Steam 2.5.3 (Windows x64, build 27314101) uses the 2.5.1 object layout.
// Select this assembly independently before using its relocated entries.
static constexpr int kGame253AttachLayout = 5;
static constexpr DWORD kGame253ImageSize = 0xD9B6000;
static constexpr DWORD kGame253FunctionTableSize = 7383984;
static constexpr uint8_t kGame253FunctionTableDigest[32] = {0x47, 0x5A, 0x5D, 0xBF, 0x2C, 0x19, 0x23, 0x05, 0x1F, 0xC5, 0xDA, 0x09, 0xB8, 0x86, 0x41, 0xBD, 0xA7, 0x16, 0xA7, 0x51, 0x7A, 0x72, 0x8C, 0x4D, 0xB8, 0xB5, 0xF1, 0x71, 0x10, 0xD5, 0x60, 0x63};
static constexpr uintptr_t kGame253ManagersMethodSlot = 0xCAA57C8;
static constexpr uintptr_t kGame253WallClassSlot = 0xCAF1730;
static constexpr uint8_t kGame253WorldAuthPrefix[17] = {0x48, 0x89, 0x4C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x50, 0x0F, 0xB6, 0x05, 0xB4, 0x98, 0x06, 0x0B};

static constexpr uintptr_t Game253Rva(uintptr_t reference) {
    switch (reference) {
        case 0x1744330: return 0x1744410;
        case 0x1A460A0: return 0x1A46020;
        case 0x1C8AA70: return 0x1C8B220;
        case 0x1C8DBB0: return 0x1C8E360;
        case 0x1D0E9C0: return 0x1D0DD60;
        case 0x1D162A0: return 0x1D152F0;
        case 0x1DA76B0: return 0x1DA85F0;
        case 0x1DA80E0: return 0x1DA9020;
        case 0x1DCA7E0: return 0x1DCB720;
        case 0x20A5110: return 0x20A8410;
        case 0x2113F50: return 0x21172C0;
        case 0x2114E08: return 0x2118178;
        case 0x2115680: return 0x21189F0;
        case 0x2117360: return 0x211A6D0;
        case 0x21189B0: return 0x211BD20;
        case 0x2118AC9: return 0x211BE39;
        case 0x21199A0: return 0x211CD10;
        case 0x211A8F0: return 0x211DC60;
        case 0x2496C50: return 0x249B030;
        case 0x24BA990: return 0x24BED70;
        case 0x24BAF10: return 0x24BF2F0;
        case 0x24BDD80: return 0x24C2160;
        case 0x24BE7B0: return 0x24C2B90;
        case 0x24BEF20: return 0x24C3300;
        case 0x24BFC30: return 0x24C4010;
        case 0x89933D0: return 0x8997830;
        case 0x89935D0: return 0x8997A30;
        case 0x899F820: return 0x89A3C80;
        case 0x89C3160: return 0x89C75C0;
        case 0x89C4480: return 0x89C88E0;
        case 0xCA9E3A8: return 0xCAA4690;
        case 0xCAA0D58: return 0xCAA7040;
        case 0xCAA8CE0: return 0xCAAEFD8;
        case 0xCAB5498: return 0xCABBA60;
        case 0xCAD5AE8: return 0xCADBC00;
        case 0xCB03CB8: return 0xCB09DD0;
        default: return reference;
    }
}
