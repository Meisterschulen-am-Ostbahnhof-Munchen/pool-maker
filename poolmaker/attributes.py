"""Attribute fuer den Befehl "Attribut aendern" (175): Nummern je Objekttyp, erlaubte Werte und ihre Schreibweise.

Nummern: Objekttabellen in ISO 11783-6 Anhang B, abgeglichen mit den ISOBUS-VT-Objects-docs und AgIsoStack."""
from __future__ import annotations

import struct

from .iop import TYPES
from .validate import NULL, RANGES, REFS

# Objekttyp -> Felder in der Reihenfolge ihrer Nummern, ab 1. Nummer 0 ist immer der Typ und nie aenderbar
_NAMES = {kind: tuple(text.split()) for kind, text in {
    0: "background selectable active_mask",
    1: "background soft_key_mask",
    2: "background soft_key_mask priority acoustic",
    3: "width height hidden",
    4: "background",
    5: "background key_code",
    6: "width height background border key_code options",
    7: "background width foreground variable value enabled",
    8: "width height background font input_attributes options variable justification enabled",
    9: "width height background font options variable min max offset scale decimals format justification value options2",
    10: "width height variable value options",
    11: "width height background font options variable justification",
    12: "width height background font options variable offset scale decimals format justification value",
    13: "line width height direction",
    14: "line width height suppression fill",
    15: "line width height kind start end fill",
    16: "width height line fill kind",
    17: "width needle border arc options ticks start end min max variable value",
    18: "width height color target_color options ticks min max variable target_variable target_value value",
    19: "width height color target_color options start end bar_width min max variable target_variable target_value value",
    20: "width options transparency actual_width actual_height format",
    21: "value",
    23: "color size type style",
    24: "color width art",
    25: "type color pattern",
    26: "validation",
    27: "target",
    29: "background function",
    30: "background function input",
    31: "background function",
    32: "background function",
    33: "kind target",
    34: "background options name",
    35: "options name",
    36: "width height viewport_x viewport_y canvas_width canvas_height zoom cursor_x cursor_y foreground background font line fill "
        "format options transparency",
    37: "width height variable value",
    38: "validation",
    41: "options name_0 name_1",
    42: "options name_0 name_1",
    43: "default reference target",
    44: "width height interval value enabled first last default options",
    45: "options",
    46: "format",
    47: "n_bytes colour_map colour_palette",
    48: "width height scale options value",
}.items()}
# Nur lesbar, in den Tabellen in eckigen Klammern. Die Werte aendern dort eigene Befehle, z. B. "Zahlenwert aendern"
READ_ONLY: dict[int, set[str]] = {kind: set(text.split()) for kind, text in {
    0: "background selectable active_mask", 3: "width height hidden", 7: "value enabled", 8: "enabled", 9: "value options2",
    10: "value options", 12: "value", 17: "value", 18: "value", 19: "value", 20: "actual_width actual_height format", 21: "value",
    26: "validation", 27: "target", 33: "kind", 36: "canvas_width canvas_height", 37: "value", 38: "validation", 46: "format",
    47: "n_bytes colour_map colour_palette",
}.items()}
COLORS = {"background", "border", "color", "target_color", "needle", "arc", "transparency"}


def number_of(kind: int, key: str) -> int:
    return _NAMES[kind].index(key) + 1


def key_of(kind: int, number: int) -> str | None:
    """Feld zu einer Attributnummer, None wenn es sie nicht gibt."""
    names = _NAMES.get(kind, ())
    return names[number - 1] if 0 < number <= len(names) else None


def writable(kind: int, vt: int) -> list[tuple[int, str]]:
    return [(number, key) for number, key in enumerate(_NAMES.get(kind, ()), 1)
            if key not in READ_ONLY.get(kind, ()) and not (kind == 6 and key == "options" and vt < 4)]


def code_of(kind: int, key: str) -> str:
    """Zahlenformat im Pool, die beiden Haelften eines NAME haben kein eigenes Feld."""
    return dict(TYPES[kind][1]).get(key, "I").lstrip("~#")[:1]


def is_color(kind: int, key: str) -> bool:
    return key in COLORS or kind == 36 and key == "foreground"


def reference(kind: int, key: str | None) -> tuple | None:
    """(erlaubte Objekttypen oder None, leer erlaubt), wenn der Wert ein Objekt ist."""
    found = REFS.get(kind, {}).get(key)
    return found[:2] if found else None


def limits(kind: int, key: str, vt: int) -> tuple[float, float]:
    allowed = RANGES.get(kind, {}).get(key)
    if allowed:
        return allowed if not isinstance(allowed[0], tuple) else allowed[vt < 4]
    return {"B": (0, 255), "H": (0, 65535), "I": (0, 2**32 - 1), "h": (-32768, 32767), "i": (-2**31, 2**31 - 1),
            "f": (-3.4e38, 3.4e38)}[code_of(kind, key)]


def decode(kind: int, key: str, raw: int):
    """Wert aus den vier Bytes des Befehls."""
    code, data = code_of(kind, key), struct.pack("<I", raw & 0xFFFFFFFF)
    return struct.unpack("<f", data)[0] if code == "f" else struct.unpack_from(f"<{code}", data)[0] if code in "hi" else raw & 0xFFFFFFFF


def encode(kind: int, key: str, value) -> int:
    """Die vier Bytes als Zahl, so steht sie auch im Projekt. Unbenutzte Bytes sind 0."""
    return int.from_bytes(struct.pack(f"<{code_of(kind, key)}", value), "little")


def target(objects: dict, command: int, params: tuple[int, int, int]) -> int | None:
    """Objekt, das ein Befehl als Zahl einsetzt. params: Zielobjekt, Attributnummer (nur bei 175), neuer Wert.

    "Zahlenwert aendern" tut das an Object Pointer und Scaled Graphic, "Attribut aendern" bei jedem Verweis."""
    oid, number, value = params
    obj = objects.get(oid)
    if obj is None or not 0 <= value < NULL:
        return None
    if command == 168:
        key = {27: "target", 48: "value"}.get(obj.type)
    else:
        key = key_of(obj.type, number) if command == 175 else None
    return value if reference(obj.type, key) else None
