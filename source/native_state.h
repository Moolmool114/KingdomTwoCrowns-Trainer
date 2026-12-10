#pragma once
#include <mutex>

// State-changing exports take this outer lock before Money/Capacity/Bridge.
// Nested exports on the same caller are intentional. HUD reads do not take it.
static std::recursive_mutex g_NativeStateMutex;
struct NativeStateGuard {
    std::lock_guard<std::recursive_mutex> guard;
    NativeStateGuard():guard(g_NativeStateMutex){}
};
