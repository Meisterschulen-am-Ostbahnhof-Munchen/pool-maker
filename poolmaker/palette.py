"""VT-Standardpalette: 16 Grundfarben, danach der 6x6x6-Farbwuerfel."""
from functools import lru_cache

_BASE = ("000000 FFFFFF 009900 009999 990000 990099 999900 CCCCCC "
         "999999 0000FF 00FF00 00FFFF FF0000 FF00FF FFFF00 000099").split()
_STEPS = (0x00, 0x33, 0x66, 0x99, 0xCC, 0xFF)

PALETTE = [tuple(bytes.fromhex(c)) for c in _BASE]
PALETTE += [(r, g, b) for r in _STEPS for g in _STEPS for b in _STEPS]
# 232-255 legt laut Norm der VT-Hersteller fest. Hier steht dafuer
# eine Grautreppe. Terminals koennen hier andere Farben darstellen.
PALETTE += [(min(255 * i // 24, 254),) * 3 for i in range(1, 25)]  # letztes Feld ist 254


@lru_cache(maxsize=None)
def nearest(rgb: tuple[int, int, int], count: int = 256) -> int:
    """Kleinster quadratischer Abstand unter den ersten count Farben,
    bei Gleichstand der niedrigste Index."""
    return min(range(count), key=lambda i: sum((a - b) ** 2 for a, b in zip(PALETTE[i], rgb)))


def color_index(value: int, count: int = 256) -> int:
    """Projektfarbe (0xBBGGRR) als Palettenindex."""
    return nearest((value & 255, value >> 8 & 255, value >> 16 & 255), count)
