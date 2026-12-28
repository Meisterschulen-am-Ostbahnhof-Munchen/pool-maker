"""Ausgabe fuer C: die .iop.h mit Objektnamen, IDs und Massen als #define."""
import re

from .language import tr
from .symbols import SIZES, VERSION_LABEL, Symbols


def _define(name, value) -> str:
    # Feste Spalten, damit Skripte und Dateivergleiche damit umgehen koennen
    if isinstance(value, str):
        return f"#define {name:<30}{value}"
    return f"#define {name:<32}{value:>7}"


def build_header(symbols: Symbols) -> bytes:
    errors = [tr("{name} ({oid}): Name ist in C nicht erlaubt", name=name, oid=oid) for name, oid in symbols.objects.items()
              if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name)]
    if errors:
        raise ValueError("\n".join(errors))
    lines = ["// Pool Maker, ISO 11783", "// Do not change!",
             *(_define(name, symbols.sizes[name]) for name in SIZES[:3]),
             _define(VERSION_LABEL, '"       "'),
             *(_define(name, symbols.sizes[name]) for name in SIZES[3:]),
             *(_define(name, oid) for name, oid in symbols.objects.items())]
    return ("\r\n".join(lines) + "\r\n").encode("ascii")
