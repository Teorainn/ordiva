"""Generate the Ordiva application icon using only the Python standard library."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path


SIZE = 256
SCALE = 3
SIZES = (256, 128, 64, 48, 32, 16)


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))  # type: ignore[return-value]


def _rounded_rect(x: float, y: float, radius: float) -> bool:
    left, top, right, bottom = 8, 8, SIZE - 8, SIZE - 8
    if not (left <= x <= right and top <= y <= bottom):
        return False
    nx = min(max(x, left + radius), right - radius)
    ny = min(max(y, top + radius), bottom - radius)
    return (x - nx) ** 2 + (y - ny) ** 2 <= radius**2


def _source_pixels() -> bytearray:
    """Draw a supersampled dark tile with a gold diamond hearth emblem."""

    w = SIZE * SCALE
    pixels = bytearray(w * w * 4)
    cx = cy = (SIZE - 1) / 2
    for py in range(w):
        y = (py + 0.5) / SCALE - 0.5
        for px in range(w):
            x = (px + 0.5) / SCALE - 0.5
            if not _rounded_rect(x, y, 56):
                continue
            edge = 16 - min(x, y, SIZE - 1 - x, SIZE - 1 - y)
            radial = min(1.0, math.hypot(x - cx, y - cy) / 154)
            bg = _mix((24, 50, 61), (7, 18, 27), radial**1.3)
            if edge < 4:
                bg = _mix((229, 188, 102), bg, max(0.0, edge / 4))
            dx, dy = abs(x - cx), abs(y - cy)
            diamond = dx + dy
            gold_radius = 95
            inner_radius = 51
            if diamond <= gold_radius:
                # Warm outer facets, lighter toward the upper point.
                tone = max(0.0, min(1.0, (y - (cy - gold_radius)) / (gold_radius * 2)))
                color = _mix((255, 222, 132), (166, 108, 32), tone**1.35)
                if diamond >= gold_radius - 7:
                    color = _mix((255, 233, 165), color, 0.34)
                if diamond <= inner_radius:
                    color = _mix((11, 29, 38), (26, 58, 66), max(0.0, (y - cy + 75) / 150))
                    if inner_radius - 6 <= diamond <= inner_radius:
                        color = _mix((246, 208, 121), color, 0.55)
                # A tiny bright point in the inner hearth.
                core = math.hypot(x - cx, y - cy)
                if core < 10:
                    color = _mix((255, 233, 166), (225, 165, 68), core / 10)
                bg = color
            else:
                # Restrained warm halo just outside the diamond.
                halo = max(0.0, 1.0 - (diamond - gold_radius) / 34)
                if halo:
                    bg = _mix(bg, (138, 101, 41), halo * 0.24)
            i = (py * w + px) * 4
            pixels[i : i + 4] = bytes((*bg, 255))
    return pixels


def _downsample(source: bytearray, size: int) -> bytes:
    w = SIZE * SCALE
    factor = w // size
    out = bytearray()
    for oy in range(size):
        out.append(0)  # PNG filter: None
        for ox in range(size):
            r = g = b = a = 0
            for sy in range(factor):
                row = (oy * factor + sy) * w
                for sx in range(factor):
                    i = (row + ox * factor + sx) * 4
                    r += source[i]
                    g += source[i + 1]
                    b += source[i + 2]
                    a += source[i + 3]
            count = factor * factor
            out.extend((round(r / count), round(g / count), round(b / count), round(a / count)))
    return bytes(out)


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


def _png(pixels: bytes, size: int) -> bytes:
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(pixels, 9)) + _chunk(b"IEND", b"")


def write_icon(path: Path) -> None:
    source = _source_pixels()
    images = [_png(_downsample(source, size), size) for size in SIZES]
    offset = 6 + 16 * len(images)
    entries = []
    for size, image in zip(SIZES, images, strict=True):
        dimension = 0 if size == 256 else size
        entries.append(struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(image), offset))
        offset += len(image)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<HHH", 0, 1, len(images)) + b"".join(entries) + b"".join(images))


if __name__ == "__main__":
    target = Path(__file__).resolve().parent.parent / "packaging" / "ordiva.ico"
    write_icon(target)
    print(f"Wrote {target} ({target.stat().st_size:,} bytes)")
