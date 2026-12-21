#pragma once
#include <cstdint>

inline bool HudUserPointer(uintptr_t address) {
    return address >= 0x10000ULL && address <= 0x7FFFFFFEFFFFULL;
}

template<class Read>
bool HudReadTransformComponents(Read read, uintptr_t components, double* result) {
    auto pointer = [&](uintptr_t address) {
        uintptr_t value = 0;
        return read(address, &value, sizeof(value)) ? value : uintptr_t{0};
    };
    auto transform = components ? pointer(components + 8) : 0;
    struct TransformAccess { uintptr_t hierarchy; int index; } access{};
    uintptr_t buffers[2]{};
    if (!transform || !read(transform + 0x28, &access, sizeof(access)) ||
        !access.hierarchy || access.index < 0 || access.index >= 1000000 ||
        !read(access.hierarchy + 0x18, buffers, sizeof(buffers)) || !buffers[0] || !buffers[1]) return false;
    const auto matrices = buffers[0], parents = buffers[1];
    int index = access.index;
    float data[12];
    if (!read(matrices + uintptr_t(index)*48, data, sizeof(data))) return false;
    double x = data[0], y = data[1], z = data[2];
    int visited[65] = {index};
    int count = 1;
    for (int depth = 0; depth < 64; ++depth) {
        int parent;
        if (!read(parents + uintptr_t(index)*4, &parent, sizeof(parent))) return false;
        if (parent < 0) {
            result[0] = x;
            result[1] = y;
            result[2] = z;
            return true;
        }
        if (parent >= 1000000) return false;
        for (int i = 0; i < count; ++i) if (visited[i] == parent) return false;
        visited[count++] = index = parent;
        if (!read(matrices + uintptr_t(index)*48, data, sizeof(data))) return false;
        const double qx = data[4], qy = data[5], qz = data[6], qw = data[7];
        const double vx = x*data[8], vy = y*data[9], vz = z*data[10];
        const double tx = 2*(qy*vz - qz*vy), ty = 2*(qz*vx - qx*vz), tz = 2*(qx*vy - qy*vx);
        x = data[0] + vx + qw*tx + qy*tz - qz*ty;
        y = data[1] + vy + qw*ty + qz*tx - qx*tz;
        z = data[2] + vz + qw*tz + qx*ty - qy*tx;
    }
    return false;
}

// Both HUD readers use the same validated Unity Transform chain. The
// caller owns the read-only process access and validates camera identity.
template<class Read>
bool HudReadTransform(Read read, uintptr_t component, double* result) {
    uintptr_t native = 0, object = 0, components = 0;
    return read(component + 0x10, &native, sizeof(native)) && native &&
        read(native + 0x20, &object, sizeof(object)) && object &&
        read(object + 0x20, &components, sizeof(components)) &&
        HudReadTransformComponents(read, components, result);
}
