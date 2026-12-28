"""PNG-Dateien neu verpacken, mit den Einstellungen von libpng."""
from __future__ import annotations

import struct
import zlib
from io import BytesIO
from pathlib import Path

from PIL import Image

from .language import tr

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def _phys(raw: bytes) -> bytes:
    """Angabe zur Aufloesung unveraendert uebernehmen, falls vorhanden."""
    pos = 8
    while pos + 8 <= len(raw):
        size, = struct.unpack_from(">I", raw, pos)
        if raw[pos + 4:pos + 8] == b"pHYs":
            return raw[pos:pos + 12 + size]
        pos += 12 + size
    return b""


def _paeth(a: int, b: int, c: int) -> int:
    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def _filter(row: bytes, up: bytes, step: int) -> bytes:
    """Zeilenfilter mit der kleinsten Betragssumme, bei Gleichstand der erste."""
    left = bytes(step) + row[:-step]
    corner = bytes(step) + up[:-step]
    options = (
        row,
        bytes((x - a) & 255 for x, a in zip(row, left)),
        bytes((x - b) & 255 for x, b in zip(row, up)),
        bytes((x - (a + b) // 2) & 255 for x, a, b in zip(row, left, up)),
        bytes((x - _paeth(a, b, c)) & 255 for x, a, b, c in zip(row, left, up, corner)),
    )
    kind = min(range(5), key=lambda i: sum(v if v < 128 else 256 - v for v in options[i]))
    return bytes([kind]) + options[kind]


def repack(path: Path, raw: bytes | None = None) -> tuple[bytes, bool]:
    """PNG-Daten fuer den Pool und ob das Verfahren fuer diese Bildart belegt ist.
    raw: Inhalt, wenn die Datei noch nicht gespeichert ist."""
    raw = raw or path.read_bytes()
    if raw[:8] != SIGNATURE:
        raise ValueError(tr("Keine PNG-Datei: {path}", path=path))
    if raw[24:26] != b"\x08\x06":  # bisher nur 8 Bit RGBA untersucht
        return raw, False
    with Image.open(BytesIO(raw)) as image:
        width, height, pixels = image.width, image.height, image.convert("RGBA").tobytes()
    stride, up, rows = width * 4, bytes(width * 4), []
    for y in range(height):
        row = pixels[y * stride:(y + 1) * stride]
        rows.append(_filter(row, up, 4))
        up = row
    packer = zlib.compressobj(6, zlib.DEFLATED, 15, 8, zlib.Z_FILTERED)
    data = packer.compress(b"".join(rows)) + packer.flush()
    return (SIGNATURE + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + _chunk(b"bKGD", bytes.fromhex("00ff00ff00ff")) + _phys(raw)
            + b"".join(_chunk(b"IDAT", data[i:i + 8192]) for i in range(0, len(data), 8192))
            + _chunk(b"IEND", b"")), True
