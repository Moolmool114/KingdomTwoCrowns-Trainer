"""R171: native multi-band HUD copy must equal one contiguous raster."""
import random
import tkinter as tk
from pathlib import Path

from hud_compositor import FrameTiles, load_native


ART = Path(__file__).resolve().parents[1]


def _crop(block, width, region):
    left, top, right, bottom = region
    raw = block.raw
    return b''.join(raw[(row * width + left) * 4:(row * width + right) * 4]
                    for row in range(top, bottom))


def _regions():
    cases = []
    # Tall gaps and narrow, vertically disjoint controls favor band packing.
    cases.append([(8, 0, 632, 28), (0, 44, 70, 112), (104, 44, 188, 112),
                  (420, 44, 520, 70), (560, 90, 640, 138),
                  (24, 330, 48, 350), (296, 444, 352, 468),
                  (590, 520, 638, 542), (0, 650, 640, 720)])
    # Wide gaps alone are not enough if a marker bridges them.
    cases.append([(0, 0, 640, 50), (60, 70, 120, 130), (400, 120, 470, 190),
                  (300, 230, 320, 260), (0, 620, 640, 720)])
    # Many overlapping extents, ties on top, and boxes touching every edge.
    rng = random.Random(171)
    many = []
    for i in range(96):
        x = rng.randrange(0, 632)
        y = rng.randrange(0, 712)
        w = rng.choice((1, 2, 7, 24, 63))
        h = rng.choice((1, 2, 9, 31, 83))
        r = (x, y, min(640, x + w), min(720, y + h))
        if r not in many and r[2] > r[0] and r[3] > r[1]:
            many.append(r)
    cases.append(many)
    cases.append([(0, 0, 1, 1), (639, 719, 640, 720),
                  (0, 719, 640, 720), (639, 0, 640, 719),
                  (0, 0, 640, 1), (210, 200, 430, 420),
                  (220, 210, 440, 430), (16, 320, 48, 352)])
    return cases


def test_native_band_capture_matches_contiguous_raster(ui_root):
    width, height = 640, 720
    native = load_native(ART / 'hud_compositor.dll')
    tiles = FrameTiles(native)
    root = tk.Toplevel(ui_root)
    root.overrideredirect(True)
    root.attributes('-alpha', 0.)
    root.geometry(f'{width}x{height}-5000-5000')
    canvas = tk.Canvas(root, width=width, height=height, bg='#010101', highlightthickness=0)
    canvas.pack(fill='both', expand=True)
    rng = random.Random(253171)
    for i in range(180):
        x, y = rng.randrange(width), rng.randrange(height)
        w, h = rng.randrange(3, 130), rng.randrange(3, 100)
        color = '#%06x' % rng.randrange(0x101010, 0xf0f0f0)
        canvas.create_rectangle(x, y, min(width, x + w), min(height, y + h), fill=color, outline='')
    canvas.create_rectangle(0, 0, width, 1, fill='#ffffff', outline='')
    canvas.create_rectangle(639, 0, 640, height, fill='#fedcba', outline='')
    root.update()
    try:
        hwnd = canvas.winfo_id()
        whole = (0, 0, width, height)
        reference = tiles._capture_batch(hwnd, [whole])[whole]
        assert any(reference.raw)
        for regions in _regions():
            result = tiles._capture_batch(hwnd, regions)
            assert result.keys() == set(regions)
            for region in regions:
                assert result[region].raw == _crop(reference, width, region), region
    finally:
        root.destroy()
