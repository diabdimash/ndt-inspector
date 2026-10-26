"""A minimal PNG writer for palette images (no image library needed)."""

import struct
import zlib
from collections.abc import Sequence


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def palette_png(width: int, height: int, pixels: bytes | bytearray,
                palette: Sequence[tuple[int, int, int]]) -> bytes:
    """An 8-bit palette PNG. ``pixels`` holds one palette index per pixel,
    row by row (``width * height`` bytes)."""
    if len(pixels) != width * height:
        raise ValueError("pixel count does not match the image size")
    if not 1 <= len(palette) <= 256:
        raise ValueError("a palette has 1 to 256 colours")
    raw = bytearray()
    for y in range(height):
        raw.append(0)   # filter: none
        raw += pixels[y * width:(y + 1) * width]
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
            + _chunk(b"PLTE", b"".join(bytes(c) for c in palette))
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + _chunk(b"IEND", b""))
