import ctypes as C
from types import SimpleNamespace

import pytest

from crownwatch_ui.scroll_presenter import ScrollPresenter
from crownwatch_ui.scroll_texture import PageTexture, TextureCache
from crownwatch_ui.scroll_texture_win import capture_widget_band


def bgra(row, width, extra=0):
    """One unique opaque pixel per (row, column), RGBA order in bytes."""
    result = bytearray()
    for column in range(width):
        result.extend((row + extra, column, 77, 255))
    return bytes(result)


def filled_texture(width, height):
    texture = PageTexture(width, height)
    texture.put_frame(0, 0, width, height, b'\0' * (width * height * 4))
    return texture


class OwnedSurface(ScrollPresenter):
    def __init__(self, width, height):
        self.size = SimpleNamespace(cx=width, cy=height)
        self.storage = C.create_string_buffer(width * height * 4)
        self.pixels = C.addressof(self.storage)
        self.published = 0
        self.destination = lambda: object()
        self.publish = lambda _: setattr(self, 'published', self.published + 1) or True


def test_texture_places_frames_and_serves_direct_viewport_bands():
    texture = PageTexture(3, 5)
    texture.put_frame(1, 1, 2, 2, bgra(10, 2) + bgra(11, 2))
    texture.put_frame(0, 3, 3, 2, bgra(20, 3) + bgra(21, 3))

    # Unpainted cells stay zero; the frame lands at the requested x/y.
    assert texture.viewport(1, 1) == b'\0' * 4 + bgra(10, 2)
    band = texture.viewport(3, 2)
    assert band == bgra(20, 3) + bgra(21, 3)
    # A directly composited band can be sent without either snapshot tween.
    surface = OwnedSurface(3, 2)
    assert surface.show_frame(band)
    assert surface.published == 1
    assert surface.frame_bytes() == band


def test_tiled_rows_fill_only_visible_runs_and_viewport_is_clamped():
    texture = PageTexture(2, 4)
    tile = bgra(0, 2) + bgra(1, 2) + bgra(2, 2)
    texture.put_rows(0, 1, 2, 3, tile, source_row=1, row_count=2)
    assert texture.viewport(0, 2) == b'\0' * 8 + bgra(1, 2)
    assert texture.viewport(-9, 2)[:8] == b'\0' * 8
    # Beyond-bottom requests clamp to the last complete owned band.
    assert texture.viewport(99, 2) == texture.viewport(2, 2)
    assert texture.viewport(99, 2) == bgra(2, 2) + b'\0' * 8


@pytest.mark.parametrize('width,height', [(0, 2), (2, 0), (-1, 4), (3000, 3000)])
def test_texture_rejects_invalid_or_oversized_allocation(width, height):
    with pytest.raises(ValueError):
        PageTexture(width, height)


def test_bad_frame_or_tile_cannot_partially_corrupt_texture():
    texture = PageTexture(3, 3)
    before = bytes(texture.pixels)
    with pytest.raises(ValueError):
        texture.put_frame(2, 0, 2, 1, bgra(1, 2))  # crosses right edge
    with pytest.raises(ValueError):
        texture.put_frame(0, 0, 2, 1, b'bad')
    with pytest.raises(ValueError):
        texture.put_rows(0, 0, 2, 2, bgra(0, 2), source_row=1, row_count=2)
    with pytest.raises(ValueError):
        texture.put_rows(0, 2, 2, 2, bgra(0, 2) + bgra(1, 2), source_row=0, row_count=2)
    assert bytes(texture.pixels) == before
    assert not texture.ready


def test_show_frame_rejects_wrong_size_without_publishing():
    surface = OwnedSurface(3, 2)
    assert not surface.show_frame(b'too short')
    assert surface.published == 0


def test_texture_is_ready_only_after_complete_rows_are_captured_in_order():
    texture = PageTexture(4, 4)
    assert not texture.ready
    assert texture.missing_rows(0, 4) == (0, 1, 2, 3)
    # Out-of-order rows are allowed for an asynchronous tiled capture.
    texture.put_rows(0, 2, 4, 2, bgra(2, 4) + bgra(3, 4),
                     source_row=0, row_count=2)
    assert texture.missing_rows(0, 4) == (0, 1)
    assert texture.missing_rows(2, 2) == ()
    # Partial-width pieces must actually meet without leaving a gap.
    texture.put_frame(0, 0, 2, 2, bgra(0, 2) + bgra(1, 2))
    assert texture.missing_rows(0, 2) == (0, 1)
    texture.put_frame(2, 0, 2, 2, bgra(10, 2) + bgra(11, 2))
    assert texture.ready
    assert texture.missing_rows(0, 4) == ()
    # A viewport whose rows are all captured has no missing rows even while
    # some other page rows are still pending.
    partial = PageTexture(3, 5)
    partial.put_frame(0, 1, 3, 2, bgra(1, 3) + bgra(2, 3))
    assert not partial.ready
    assert partial.missing_rows(1, 2) == ()
    assert partial.missing_rows(0, 2) == (0,)


def test_cache_rejects_capture_invalidated_while_asynchronous():
    cache = TextureCache()
    generation = cache.begin('general')
    old_texture = filled_texture(2, 2)
    cache.invalidate('general')
    assert not cache.publish('general', generation, ('1001x1191', 'light'),
                             old_texture)
    assert cache.lookup('general', ('1001x1191', 'light')) is None

    generation = cache.begin('general')
    texture = filled_texture(2, 2)
    assert cache.publish('general', generation, ('1001x1191', 'light'),
                         texture)
    assert cache.lookup('general', ('1001x1191', 'light')) is texture
    # Same generation does not mean same geometry/theme: mismatch is a miss.
    assert cache.lookup('general', ('1001x1300', 'light')) is None
    assert cache.lookup('general', ('1001x1191', 'dark')) is None


def test_cache_clear_and_invalidation_are_scoped_and_discard_pending_work():
    cache = TextureCache()
    pending = {key: cache.begin(key) for key in ('general', 'intelligence')}
    general = filled_texture(2, 2)
    intel = filled_texture(2, 2)
    assert cache.publish('general', pending['general'], 'g1', general)
    assert cache.publish('intelligence', pending['intelligence'], 'i1', intel)

    cache.invalidate('general')
    assert cache.lookup('general', 'g1') is None
    assert cache.lookup('intelligence', 'i1') is intel
    pending['general'] = cache.begin('general')
    rebuilt = filled_texture(2, 2)
    assert cache.publish('general', pending['general'], 'g2', rebuilt)
    assert cache.lookup('general', 'g2') is rebuilt

    cache.clear()
    assert cache.lookup('general', 'g2') is None
    assert cache.lookup('intelligence', 'i1') is None
    assert not cache.publish('general', pending['general'], 'g2', rebuilt)
    assert not cache.publish('intelligence', pending['intelligence'], 'i1', intel)
    with pytest.raises(TypeError):
        cache.publish('general', cache.begin('general'), 'bad', object())


def test_cache_never_publishes_a_partially_captured_page():
    cache = TextureCache()
    generation = cache.begin('wallet')
    texture = PageTexture(4, 4)
    texture.put_frame(0, 0, 4, 3, bytes(4 * 3 * 4))
    assert not texture.ready
    assert not cache.publish('wallet', generation, 'w1', texture)
    assert cache.lookup('wallet', 'w1') is None
    generation = cache.begin('wallet')
    texture.put_frame(0, 3, 4, 1, bytes(4 * 4))
    assert texture.ready
    assert cache.publish('wallet', generation, 'w1', texture)
    assert cache.lookup('wallet', 'w1') is texture


def test_solid_page_padding_completes_footer_without_hiding_missing_content():
    texture = PageTexture(3, 5)
    texture.put_frame(0, 0, 3, 4, bytes(3 * 4 * 4))
    assert texture.missing_rows(0, 5) == (4,)
    texture.fill_rect(0, 4, 3, 1, (7, 8, 9, 255))
    assert texture.ready
    assert texture.missing_rows(0, 5) == ()
    assert texture.viewport(4, 1) == bytes((7, 8, 9, 255)) * 3
    # A partial-width fill is still not a complete page row.
    partial = PageTexture(3, 2)
    partial.fill_rect(0, 0, 2, 2, (7, 8, 9, 255))
    assert partial.missing_rows(0, 2) == (0, 1)
    with pytest.raises(ValueError):
        partial.fill_rect(0, 0, 3, 1, (1, 2, 3))
    with pytest.raises(ValueError):
        partial.fill_rect(2, 0, 2, 1, (1, 2, 3, 4))


def test_tall_widget_capture_commits_only_visible_rows_from_each_tile():
    texture = PageTexture(3, 5)
    widget, root = SimpleNamespace(offset=0), SimpleNamespace(updates=0)
    root.update = lambda: setattr(root, 'updates', root.updates + 1)

    class FakeCapturer:
        def __init__(self, width, height):
            self.width, self.height = width, height
            self.closed = False

        def capture(self, target):
            # Windows returned a full-height frame; only the visible run is
            # valid at its original local row address.
            return b''.join(bgra(row, self.width)
                            for row in range(self.height)), 7.5

        def close(self):
            self.closed = True

    def place(offset):
        widget.offset = offset

    timings = capture_widget_band(
        texture, root, widget, x=0, y=0, width=3, height=5,
        clip_height=3, place_at=place, capturer_factory=FakeCapturer)
    assert timings == [(0, 3, 7.5), (3, 2, 7.5)]
    assert [widget.offset, root.updates] == [3, 2]
    assert texture.ready
    assert texture.viewport(0, 5) == b''.join(bgra(row, 3) for row in range(5))


def test_failed_tile_does_not_cover_missing_rows_with_stale_data():
    texture = PageTexture(2, 4)
    widget, root = SimpleNamespace(offset=0), SimpleNamespace(update=lambda: None)

    class ShortCapturer:
        calls = 0

        def __init__(self, width, height):
            pass

        def capture(self, target):
            type(self).calls += 1
            if type(self).calls > 1:
                return b'short', 1.0
            return b''.join(bgra(row, 2) for row in range(4)), 1.0

        def close(self):
            pass

    with pytest.raises(ValueError):
        capture_widget_band(
            texture, root, widget, x=0, y=0, width=2, height=4,
            clip_height=2, place_at=lambda offset: setattr(widget, 'offset', offset),
            capturer_factory=ShortCapturer)
    assert texture.missing_rows(0, 4) == (2, 3)
    assert not texture.ready


def test_uncovered_runs_distinguish_background_gaps_from_partial_rows():
    texture = PageTexture(4, 8)
    texture.fill_rect(0, 0, 4, 2, (1, 2, 3, 4))
    texture.fill_rect(2, 2, 2, 2, (1, 2, 3, 4))
    texture.fill_rect(0, 5, 1, 1, (1, 2, 3, 4))
    assert texture.uncovered_runs() == [(4, 1), (6, 2)]
    for start, count in texture.uncovered_runs():
        texture.fill_rect(0, start, 4, count, (9, 8, 7, 6))
    # Rows 2-3 and 5 were only partly painted and must remain missing.
    assert texture.missing_rows(0, 8) == (2, 3, 5)
