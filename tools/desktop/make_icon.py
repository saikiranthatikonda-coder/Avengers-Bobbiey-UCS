"""Render the BUCS app icon (the orb, SIDEKICK's face, on a dark rounded square) without any
image library, at every size the installers need.

    python tools/desktop/make_icon.py OUT_DIR
      -> OUT_DIR/bucs.ico            (Windows: 16-256 px PNG entries)
         OUT_DIR/BUCS.iconset/*.png  (macOS: `iconutil -c icns` turns it into BUCS.icns)
         OUT_DIR/bucs-1024.png
"""

import math
import struct
import sys
import zlib
from pathlib import Path

BG_TOP, BG_BOT = (10, 18, 34), (4, 8, 16)
CYAN, WHITE = (64, 220, 255), (225, 250, 255)


def _smooth(edge0: float, edge1: float, x: float) -> float:
    t = min(1.0, max(0.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3 - 2 * t)


def render(size: int) -> bytes:
    """RGBA rows (with PNG filter byte) for a size x size icon."""
    s = float(size)
    aa = 1.2 / s                          # anti-aliasing width in unit coordinates
    rows = bytearray()
    radius = 0.2                          # macOS-style rounded square
    for y in range(size):
        rows.append(0)
        v = (y + 0.5) / s
        for x in range(size):
            u = (x + 0.5) / s
            # rounded square mask (inset 4 %)
            qx, qy = abs(u - 0.5) - (0.46 - radius), abs(v - 0.5) - (0.46 - radius)
            d = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - radius
            a = 1 - _smooth(-aa, aa, d)
            if a <= 0:
                rows += b"\0\0\0\0"
                continue
            col = [BG_TOP[i] + (BG_BOT[i] - BG_TOP[i]) * v for i in range(3)]
            dx, dy = u - 0.5, v - 0.5
            r = math.hypot(dx, dy)
            ang = math.atan2(dy, dx)
            light = math.exp(-((max(r - 0.27, 0) / 0.09) ** 2)) * 0.45 if r > 0.27 else 0.0
            # comet ring: brightest at its head, fading round the circle
            tail = 0.25 + 0.95 * (((ang + 2.2) / (2 * math.pi)) % 1.0)
            light += tail * (1 - _smooth(0.021 - aa, 0.021 + aa, abs(r - 0.35)))
            if r < 0.285:                                                  # the glass ball
                light = 0.42 * math.exp(-(((dy - 0.20) / 0.13) ** 2) - (dx / 0.2) ** 2)
                light += 0.30 * math.exp(-(((dy + 0.20) / 0.035) ** 2) - ((dx + 0.03) / 0.10) ** 2)
                for ex in (-0.10, 0.10):                                   # two round-ended eyes
                    d = math.hypot(dx - ex, max(abs(dy) - 0.050, 0))
                    light += 1.7 * (1 - _smooth(0.046 - aa, 0.046 + aa, d)) + 0.35 * math.exp(-((d / 0.075) ** 2))
            light = min(light, 1.6)
            tint = [CYAN[i] + (WHITE[i] - CYAN[i]) * max(0.0, light - 1.0) / 0.6 for i in range(3)]
            mix = min(light, 1.0)
            px = [int(max(0, min(255, col[i] * (1 - mix) + tint[i] * mix))) for i in range(3)]
            rows += bytes(px) + bytes([int(255 * a)])
    return bytes(rows)


def png(size: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        c = kind + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(render(size), 9))
            + chunk(b"IEND", b""))


def ico(images: dict) -> bytes:
    sizes = sorted(images)
    head = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries, blobs = b"", b""
    for sz in sizes:
        data = images[sz]
        entries += struct.pack("<BBBBHHII", sz % 256, sz % 256, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    return head + entries + blobs


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "build/icon")
    out.mkdir(parents=True, exist_ok=True)
    cache: dict = {}

    def get(sz: int) -> bytes:
        if sz not in cache:
            cache[sz] = png(sz)
        return cache[sz]

    (out / "bucs.ico").write_bytes(ico({sz: get(sz) for sz in (16, 24, 32, 48, 64, 128, 256)}))
    iconset = out / "BUCS.iconset"
    iconset.mkdir(exist_ok=True)
    for base in (16, 32, 128, 256, 512):
        (iconset / f"icon_{base}x{base}.png").write_bytes(get(base))
        (iconset / f"icon_{base}x{base}@2x.png").write_bytes(get(base * 2))
    (out / "bucs-1024.png").write_bytes(get(1024))
    print(f"icons written to {out}")


if __name__ == "__main__":
    main()
