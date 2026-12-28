"""Generate the Universal Converter icon assets (pure stdlib, reproducible).

Writes:
    src/uc/assets/uc.ppm  — 128x128 PPM for the Tk window icon (iconphoto)
    src/uc/assets/uc.ico  — PNG-compressed ICO for PyInstaller --icon

Design: dark grey rounded square with an orange circular-arrow "convert"
motif, matching the GUI theme (#2b2b2b background, #ff8c1a accent).

Run:  python scripts/make_icon.py
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

SIZE = 128
BG = (43, 43, 43)  # #2b2b2b dark grey
ORANGE = (255, 140, 26)  # #ff8c1a
CORNER_RADIUS = 26
OUTER_RADIUS = 44
INNER_RADIUS = 31
CENTER = SIZE / 2
GAP_HALF_DEG = 34  # half-width of the ring's gap, centered on the right
ARROW_LEN = 16
ARROW_HALF_WIDTH = 12

ASSETS = Path(__file__).resolve().parent.parent / "src" / "uc" / "assets"


def _in_rounded_square(x: float, y: float) -> bool:
    r = CORNER_RADIUS
    if r <= x < SIZE - r or r <= y < SIZE - r:
        return True
    # corner regions
    cx = r if x < r else SIZE - r
    cy = r if y < r else SIZE - r
    if (
        (x < r and y < r)
        or (x >= SIZE - r and y < r)
        or (x < r and y >= SIZE - r)
        or (x >= SIZE - r and y >= SIZE - r)
    ):
        return math.hypot(x - cx, y - cy) <= r
    return False


def _angle_deg(x: float, y: float) -> float:
    """Angle in degrees, y-down screen convention (0=right, 90=down)."""
    return math.degrees(math.atan2(y - CENTER, x - CENTER))


def _in_ring(x: float, y: float) -> bool:
    dist = math.hypot(x - CENTER, y - CENTER)
    if not INNER_RADIUS <= dist <= OUTER_RADIUS:
        return False
    angle = _angle_deg(x, y)
    return abs(angle) >= GAP_HALF_DEG  # gap centered on 0 deg (right side)


def _arrow_triangle():
    """Arrowhead at the arc's leading end (top edge of the gap), pointing along travel."""
    theta = math.radians(-GAP_HALF_DEG)
    mid_radius = (INNER_RADIUS + OUTER_RADIUS) / 2
    tip_base = (
        CENTER + mid_radius * math.cos(theta),
        CENTER + mid_radius * math.sin(theta),
    )
    # direction of increasing angle at theta (screen coords, y down)
    tangent = (-math.sin(theta), math.cos(theta))
    perp = (-tangent[1], tangent[0])
    apex = (tip_base[0] + tangent[0] * ARROW_LEN, tip_base[1] + tangent[1] * ARROW_LEN)
    base_a = (tip_base[0] + perp[0] * ARROW_HALF_WIDTH, tip_base[1] + perp[1] * ARROW_HALF_WIDTH)
    base_b = (tip_base[0] - perp[0] * ARROW_HALF_WIDTH, tip_base[1] - perp[1] * ARROW_HALF_WIDTH)
    return apex, base_a, base_b


def _in_triangle(x: float, y: float, tri) -> bool:
    apex, base_a, base_b = tri
    signs = []
    for p, q in ((apex, base_a), (base_a, base_b), (base_b, apex)):
        cross = (q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0])
        signs.append(cross)
    return all(s >= 0 for s in signs) or all(s <= 0 for s in signs)


def render_pixels():
    tri = _arrow_triangle()
    rows = []
    for py in range(SIZE):
        row = []
        for px in range(SIZE):
            x, y = px + 0.5, py + 0.5
            if not _in_rounded_square(x, y):
                row.append((0, 0, 0))  # transparent-ish black corner (PPM has no alpha)
                continue
            if _in_ring(x, y) or _in_triangle(x, y, tri):
                row.append(ORANGE)
            else:
                row.append(BG)
        rows.append(row)
    return rows


def write_ppm(rows, path: Path) -> None:
    header = f"P6\n{SIZE} {SIZE}\n255\n".encode("ascii")
    body = bytes(value for row in rows for pixel in row for value in pixel)
    path.write_bytes(header + body)


def png_bytes(rows) -> bytes:
    raw = b"".join(b"\x00" + bytes(value for pixel in row for value in pixel) for row in rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def write_ico(rows, path: Path) -> None:
    png = png_bytes(rows)
    header = struct.pack("<HHH", 0, 1, 1)  # reserved, type=icon, count=1
    entry = struct.pack("<BBBBHHII", SIZE % 256, SIZE % 256, 0, 0, 1, 32, len(png), 6 + 16)
    path.write_bytes(header + entry + png)


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    rows = render_pixels()
    write_ppm(rows, ASSETS / "uc.ppm")
    write_ico(rows, ASSETS / "uc.ico")
    print(f"wrote {ASSETS / 'uc.ppm'} and {ASSETS / 'uc.ico'}")


if __name__ == "__main__":
    main()
