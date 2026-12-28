"""Beziehungen im Object Pool: Kinder, Ereignisse und Makrobefehle.

Kinder: ISO 11783-6 Tabelle A.2. Ereignisse: Objekttabellen in Anhang B.
Makrobefehle: Tabelle A.5. Siehe docs/validator.md.
"""
from __future__ import annotations

CONTAINER, POINTER, MACRO = 3, 27, 28


def _table(text: str) -> dict[int, int]:
    """"4: 3 17-19" bedeutet: die Typen 3, 17, 18 und 19 ab VT-Version 4."""
    result = {}
    for part in text.split(";"):
        version, types = part.split(":")
        for item in types.split():
            first, _, last = item.partition("-")
            result.update(dict.fromkeys(range(int(first), int(last or first) + 1), int(version)))
    return result


_MASK = "2: 11-20 27; 3: 0 31-33; 4: 36 37; 5: 43 44; 6: 48"
_KEY = "2: 3 11-16 20 27; 4: 0 17-19 36 37; 5: 43 44; 6: 48"
_AUX1 = "2: 11-16 20"
_AUX2 = "3: 3 11-20 27; 4: 36 37; 6: 48"

# Parent -> {erlaubtes Kind: ab VT-Version}
CHILDREN: dict[int, dict[int, int]] = {
    0: _table("2: 11-16 20; 4: 3 17-19 27 36 37; 6: 48"),
    1: _table(_MASK + "; 2: 3 6-10"),
    2: _table(_MASK + "; 2: 3"),
    3: _table(_MASK + "; 2: 3 6-10"),
    4: _table("2: 5 27; 5: 43"),
    5: _table(_KEY),
    6: _table(_KEY),
    10: _table("2: 11 12 20; 4: 0 3 13-19 27 36 37; 5: 43; 6: 48"),
    29: _table(_AUX1),
    30: _table(_AUX1),
    31: _table(_AUX2),
    32: _table(_AUX2),
    34: _table("4: 0 3 6-20 27 33 36 37; 5: 43 44; 6: 31 32 48"),
    35: _table("4: 5 27; 5: 43"),
    37: _table("4: 0 3 6-20 27 33 36 37; 5: 43 44; 6: 31 32 48"),
    44: _table("5: 3 11-20 27 36 37; 6: 48"),
}
# Beschriftbare Objekte der Object Label Reference List, dann Grafiken dort und Symbole von Window Mask und Key Group
LABELLED = _table("5: 21-30 33 38-43; 6: 45-48; 4: 0-20 31 32 34-37; 5: 44")
LABEL_GRAPHIC = _table("4: 3 11-20 27 36 37; 6: 48")

# Ereignisse
_ALWAYS = (9,)
EVENTS: dict[int, tuple[int, ...]] = {
    0: (1, 2, 7, 10, 14, 26),
    1: (3, 4, 8, 9, 10, 14, 26, 27, 28),
    2: (3, 4, 8, 9, 10, 14, 17, 26, 27, 28),
    3: (3, 4, 14, 15, 26),
    4: (3, 4, 9, 10),
    5: (9, 10, 14, 19, 20, 24, 25, 26),
    6: (5, 6, 9, 10, 14, 15, 19, 20, 24, 25, 26),
    **dict.fromkeys((7, 8, 9), (5, 6, 9, 10, 15, 16, 19, 20, 21, 22, 23)),
    10: (5, 6, 9, 15, 16, 19, 20, 21, 22, 23),
    **dict.fromkeys((11, 12), (9, 10, 15, 16)),
    13: (9, 15, 18),
    **dict.fromkeys((14, 15, 16), (9, 15)),
    **dict.fromkeys((17, 18, 19, 37), (9, 15, 16)),
    20: _ALWAYS,
    23: (9, 11),
    24: (9, 12),
    25: (9, 13),
    26: (16,),
    34: (3, 4, 9, 10, 14, 26, 27, 28),
    35: _ALWAYS,
    44: (5, 6, 9, 15, 16),
    48: (9, 16),
}

# Makrobefehle: ab welcher VT-Version, und wo Objekt-IDs stehen.
# Verweis: (Position, NULL erlaubt). Position 0 ist das Befehlsbyte.
_OBJ = ((1, False),)
COMMANDS: dict[int, tuple[int, tuple[tuple[int, bool], ...]]] = {
    144: (6, ()),
    **{c: (2, _OBJ) for c in (160, 161, 166, 167, 168, 169, 170, 171, 175, 176, 179)},
    162: (2, ((1, True),)),  # ohne Ziel: Auswahl aufheben
    163: (2, ()),
    164: (2, ()),
    165: (2, ((1, False), (3, False))),
    172: (2, ((1, False), (5, True))),
    173: (2, ((1, False), (3, False))),
    174: (2, ((2, False), (4, True))),
    177: (2, ((1, False), (4, True))),
    180: (2, ((1, False), (3, False))),
    181: (4, ((1, False), (3, True), (6, True))),
    182: (4, _OBJ),
    183: (4, _OBJ),
    184: (4, _OBJ),
    186: (4, ((1, True),)),
    188: (5, _OBJ),
    189: (4, ((2, False),)),
    190: (4, ()),
}
# Unterbefehle von 184, die auf ein weiteres Objekt zeigen
GRAPHICS_REFS = {4: True, 5: True, 6: True, 18: False, 19: False, 20: False}

# Befehl -> Ereignis, das er am Zielobjekt ausloest (fuer Makroschleifen)
TRIGGERS = {162: 19, 165: 14, 166: 15, 167: 10, 168: 16, 169: 18, 170: 11, 171: 12, 172: 13, 173: 7, 174: 8,
            175: 9, 176: 17, 179: 16, 180: 26}


def command_length(data: bytes) -> int | None:
    """Laenge des Befehls am Anfang von data. Kurze Befehle sind auf 8 Bytes aufgefuellt."""
    kind = data[0]
    try:
        if kind == 179:
            return max(8, 5 + int.from_bytes(data[3:5], "little"))
        if kind in (144, 180):
            return 9
        if kind == 184:
            return max(8, {12: lambda: 5 + 4 * data[4], 13: lambda: 6 + data[5], 16: lambda: 12}.get(data[3], lambda: 8)())
    except IndexError:
        return None
    return 8


def split_commands(data: bytes):
    """Zerlegt ein Makro. Liefert (Befehl, vollstaendig)."""
    pos = 0
    while pos < len(data):
        size = command_length(data[pos:])
        if size is None or pos + size > len(data):
            yield data[pos:], False
            return
        yield data[pos:pos + size], True
        pos += size
