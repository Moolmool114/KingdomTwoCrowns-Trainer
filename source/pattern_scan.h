#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>

// Count overlaps, stop after two matches (ambiguity), and never read past end.
static int FindPatternMatches(const uint8_t* data, size_t size,
        const uint8_t* pattern, size_t length, size_t* first, size_t anchor = 0) {
    if (!data || !pattern || !first || !length || length > size || anchor >= length) return 0;
    int count = 0;
    const uint8_t* cursor = data + anchor;
    const uint8_t* end = data + size - length + 1 + anchor;
    while (cursor < end) {
        cursor = (const uint8_t*)memchr(cursor, pattern[anchor], (size_t)(end - cursor));
        if (!cursor) break;
        if (memcmp(cursor-anchor, pattern, length) == 0) {
            if (!count) *first = (size_t)(cursor-anchor - data);
            if (++count == 2) break;
        }
        ++cursor;
    }
    return count;
}
