"""Wandelt Bilddateien in die Rohdaten eines Picture Graphic."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image

from .palette import nearest

# Je Farbtiefe die waehlbaren Palettenfarben. 232-255 sind herstellerabhaengig.
COLORS = {1: 2, 4: 16, 8: 232}


def pack(indices: bytes, width: int, bits: int) -> bytes:
    """Zeilenweise packen: linkes Pixel in den hohen Bits, Zeilen auf Bytegrenze."""
    if bits == 8:
        return indices
    out, per = bytearray(), 8 // bits
    for start in range(0, len(indices), width):
        row = indices[start:start + width]
        for i in range(0, width, per):
            byte = 0
            for k, value in enumerate(row[i:i + per]):
                byte |= value << (8 - bits - k * bits)
            out.append(byte)
    return bytes(out)


def rle(data: bytes) -> bytes:
    """Paare (Anzahl, Wert), durchlaufend ueber Zeilenenden."""
    out, i = bytearray(), 0
    while i < len(data):
        n = 1
        while n < 255 and i + n < len(data) and data[i + n] == data[i]:
            n += 1
        out += bytes((n, data[i]))
        i += n
    return bytes(out)


def encode(path: Path, bits: int, packed: bool) -> tuple[int, int, bytes, int]:
    """Breite, Hoehe, Daten und Zahl der Farben in der Bilddatei."""
    return _encode(path, path.stat().st_mtime_ns, bits, packed)


@lru_cache(maxsize=256)
def _encode(path: Path, _changed: int, bits: int, packed: bool) -> tuple[int, int, bytes, int]:
    return encode_bytes(path.read_bytes(), bits, packed)


@lru_cache(maxsize=64)
def encode_bytes(content: bytes, bits: int, packed: bool) -> tuple[int, int, bytes, int]:
    """Wie encode, fuer eine Bilddatei im Speicher."""
    with Image.open(BytesIO(content)) as image:
        rgb = image.convert("RGB")
    raw = rgb.tobytes()
    indices = bytes(nearest(px, COLORS[bits]) for px in zip(raw[0::3], raw[1::3], raw[2::3]))
    data = pack(indices, rgb.width, bits)
    colors = len(rgb.getcolors(rgb.width * rgb.height))
    return rgb.width, rgb.height, rle(data) if packed else data, colors
