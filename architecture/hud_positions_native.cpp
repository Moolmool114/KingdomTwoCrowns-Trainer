// Optional read-only batching using the original trainer core reader.
#include "hud_transform_reader.h"
#include <cstddef>

using ReadMemory = int (__cdecl *)(uintptr_t, void*, size_t);

extern "C" __declspec(dllexport) unsigned __cdecl HUD_PositionReaderVersion() { return 0x01000001U; }

extern "C" __declspec(dllexport) int __cdecl HUD_ReadTransformPosition(
        ReadMemory reader, uintptr_t component, double* result) {
    if (!reader || !result || !HudUserPointer(component)) return 0;
    auto read = [reader](uintptr_t address, void* data, size_t length) {
        return HudUserPointer(address) && length <= 128 && reader(address, data, length) != 0;
    };
    return HudReadTransform(read, component, result) ? 1 : 0;
}
