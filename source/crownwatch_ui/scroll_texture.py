"""Owned, top-down BGRA page material for direct scroll presentation.

The scroll surface must not depend on Tk having painted the exact destination
yet.  A PageTexture is filled from complete rows painted into owned DIBs and
can then provide every viewport band synchronously while the pointer moves.
This module deliberately contains no Tk or Win32 capture code, so its slicing
and row-composition rules are portable and covered by unit tests.
"""


class PageTexture:
    def __init__(self, width, height):
        if width <= 0 or height <= 0:
            raise ValueError('texture dimensions must be positive')
        if width * height > 8_300_000:
            raise ValueError('texture is larger than the owned presentation limit')
        self.width = int(width)
        self.height = int(height)
        self.stride = self.width * 4
        self.pixels = bytearray(self.stride * self.height)
        self._covered = [[] for _ in range(self.height)]

    @property
    def length(self):
        return len(self.pixels)

    @property
    def max_top(self):
        return self.height

    @property
    def ready(self):
        """True only when every page row has a complete, owned band."""
        return all(row == [(0, self.width)] for row in self._covered)

    def _cover_rows(self, x, y, width, row_count):
        left, right = x, x + width
        for row in range(y, y + row_count):
            intervals = self._covered[row]
            merged = []
            for start, end in sorted([*intervals, (left, right)]):
                if merged and start <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], end))
                else:
                    merged.append((start, end))
            self._covered[row] = merged

    def missing_rows(self, top, height):
        """Return page row indexes whose pixels are not ready to present."""
        if height <= 0 or height > self.height:
            raise ValueError('viewport height does not fit the texture')
        top = max(0, min(int(round(top)), self.height - height))
        return tuple(row for row in range(top, top + height)
                     if self._covered[row] != [(0, self.width)])

    def uncovered_runs(self):
        """Return contiguous page strips with no captured pixel at all.

        Inter-section gutters and the padding below the last section are
        intentionally owned background, not missing child windows.  A row
        with even one captured pixel is never reported here, so background
        fill can never hide a partially painted section.
        """
        runs = []
        start = None
        for row, intervals in enumerate(self._covered):
            if not intervals and start is None:
                start = row
            elif intervals and start is not None:
                runs.append((start, row - start))
                start = None
        if start is not None:
            runs.append((start, self.height - start))
        return runs

    def put_frame(self, x, y, width, height, frame):
        """Copy a complete top-down 32-bit frame at its page position.

        Frames crossing a page edge are rejected rather than silently clipped:
        a geometry mismatch is a cache invalidation bug, not valid content.
        """
        if width <= 0 or height <= 0:
            raise ValueError('frame dimensions must be positive')
        if (x < 0 or y < 0 or x + width > self.width or
                y + height > self.height):
            raise ValueError('frame lies outside the page texture')
        source_stride = width * 4
        if len(frame) != source_stride * height:
            raise ValueError('frame length does not match its dimensions')
        for row in range(height):
            source = row * source_stride
            destination = (y + row) * self.stride + x * 4
            self.pixels[destination:destination + source_stride] = \
                frame[source:source + source_stride]
        self._cover_rows(x, y, width, height)

    def put_rows(self, x, y, width, frame_height, frame, *, source_row,
                 row_count):
        """Paste a contiguous run of rows from a tiled frame capture."""
        if width <= 0 or frame_height <= 0 or row_count <= 0:
            raise ValueError('tile dimensions must be positive')
        if (source_row < 0 or row_count < 1 or
                source_row + row_count > frame_height):
            raise ValueError('tile row range lies outside the source frame')
        if x < 0 or x + width > self.width or y < 0 or y + row_count > self.height:
            raise ValueError('tile rows lie outside the page texture')
        source_stride = width * 4
        if len(frame) != source_stride * frame_height:
            raise ValueError('tile length does not match its dimensions')
        for row in range(row_count):
            source = (source_row + row) * source_stride
            destination = (y + row) * self.stride + x * 4
            self.pixels[destination:destination + source_stride] = \
                frame[source:source + source_stride]
        self._cover_rows(x, y, width, row_count)

    def fill_rect(self, x, y, width, height, pixel):
        """Fill owned material with a known solid background pixel.

        Small padding bands below the last section belong to the page
        background, not to a child window that can be captured.  ``pixel``
        is one four-byte BGRA value in the same order as captured DIBs.
        """
        if width <= 0 or height <= 0:
            raise ValueError('fill dimensions must be positive')
        if len(pixel) != 4 or any(not isinstance(part, int) or
                                  not 0 <= part <= 255 for part in pixel):
            raise ValueError('fill pixel must be four BGRA bytes')
        if (x < 0 or y < 0 or x + width > self.width or
                y + height > self.height):
            raise ValueError('fill rectangle lies outside the page texture')
        row = bytes(pixel) * width
        start, size = x * 4, width * 4
        for offset in range(y, y + height):
            destination = offset * self.stride + start
            self.pixels[destination:destination + size] = row
        self._cover_rows(x, y, width, height)

    def viewport(self, top, height):
        """Return one complete viewport band as immutable BGRA bytes.

        The top is clamped to the available material.  Callers that need
        overscroll beyond the page bottom must make the texture tall enough
        to include that band instead of asking for extrapolated pixels.
        """
        if height <= 0 or height > self.height:
            raise ValueError('viewport height does not fit the texture')
        top = max(0, min(int(round(top)), self.height - height))
        start = top * self.stride
        return bytes(self.pixels[start:start + height * self.stride])


class TextureCache:
    """Generation-checked ownership for cached page textures.

    Capture is asynchronous: input, layout or a theme change can invalidate
    the page while a texture is still being filled.  Such a capture must be
    discarded rather than installed for a newer layout.  Lookups also carry
    the layout fingerprint so a stale entry can never silently be reused.
    This class only owns the lifecycle; Win32 capture and Tk scheduling stay
    outside it.
    """

    def __init__(self):
        self._generation = {}
        self._entries = {}

    def begin(self, key):
        """Return the generation a capture for ``key`` must preserve."""
        return self._generation.setdefault(key, 0)

    def invalidate(self, key):
        """Invalidate old pixels and reject captures already in progress."""
        self._generation[key] = self._generation.get(key, 0) + 1
        self._entries.pop(key, None)

    def publish(self, key, generation, fingerprint, texture):
        """Install a completed capture only if its layout is still current."""
        if not isinstance(texture, PageTexture):
            raise TypeError('cache entries must be owned PageTexture objects')
        if generation != self._generation.get(key, 0):
            return False
        self._generation.setdefault(key, generation)
        if not texture.ready:
            self._entries.pop(key, None)
            return False
        self._entries[key] = (fingerprint, texture)
        return True

    def lookup(self, key, fingerprint):
        entry = self._entries.get(key)
        if entry is None or entry[0] != fingerprint:
            return None
        return entry[1]

    def clear(self):
        """Drop all pages and prevent older in-flight captures landing."""
        for key in tuple(self._generation):
            self.invalidate(key)
        self._entries.clear()
