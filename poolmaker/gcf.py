"""Ausgabe fuer 4diac (IEC 61499): globale Konstanten als .gcf.

Einstellungen stehen in der poolmaker.toml neben dem Projekt:

    [4diac]
    folder = "../4diac/const"                    # relativ zur poolmaker.toml
    name = "MeinPool"
    package = "const::pool"
    organization = "..."                         # optional
    variables_only = true                        # optional: Felder mit Number Variable weglassen,
                                                 # damit niemand versehentlich ihre ID beschreibt

Fuer mehrere Zielordner den Abschnitt wiederholen und [[4diac]] schreiben.
"""
import re
from xml.sax.saxutils import quoteattr

from .language import tr
from .symbols import SIZES, VERSION_LABEL, Symbols

# Fester Stand statt Tagesdatum, damit ein erneuter Build ohne Aenderung keine Unterschiede erzeugt.
# Bei einer Aenderung des Formats hochsetzen.
VERSION, DATE = "1.0", "2026-12-27"
ID_NULL = 65535
NUMERIC_TYPE = "logiBUS::utils::conversion::phys::NumericObjectPool_S"
SPLIT_TYPE = "isobus::utils::bargraph::BargraphSplit_S"
SCROLL_TYPE = "isobus::utils::scroll::ScrollFull_S"
MARKER_TYPE = "isobus::utils::childposition::PositionMarker_S"


def _tag(name, **attributes) -> str:
    return f"<{name} " + " ".join(f"{key}={quoteattr(str(value))}" for key, value in attributes.items())


def _real(value: float) -> str:
    """REAL ohne Exponent, zehn Nachkommastellen."""
    text = f"{value:.10f}".rstrip("0")
    if value and float(text) == 0:
        raise ValueError(tr("Wert {value} ist zu klein fuer zehn Nachkommastellen", value=value))
    return text + "0" if text.endswith(".") else text


def _file(name, comment, settings, lines, indent) -> bytes:
    head = ['<?xml version="1.0" encoding="UTF-8"?>',
            _tag("GlobalConstants", Name=name, Comment=comment) + ">",
            indent + _tag("Identification", Standard="61499-2", Description="Generiert von Pool Maker aus dem "
                          "Pool-Projekt. Nicht von Hand aendern, sondern das Projekt aendern und neu bauen.") + "/>",
            indent + _tag("VersionInfo", Organization=settings.get("organization", ""), Version=VERSION,
                          Author="Pool Maker", Date=DATE) + "/>",
            indent + _tag("CompilerInfo", packageName=settings["package"]) + "/>"]
    if lines:
        body = [f"{indent}<GlobalConstants>", *(indent * 2 + line for line in lines), f"{indent}</GlobalConstants>"]
    else:
        body = [f"{indent}<GlobalConstants/>"]
    return "\n".join([*head, *body, "</GlobalConstants>", ""]).encode("utf-8")


def _variable(name, kind, value) -> str:
    return _tag("VarDeclaration", Name=name, Type=kind, InitialValue=value) + "/>"


def _comment(text) -> str:
    return f"<!-- {re.sub('-(?=-)', '- ', text)} -->"


def _numeric(oid, scale, offset, decimals) -> str:
    return f"(u16ObjId := {oid}, r32Scale := {_real(scale)}, i32Offset := {offset}, u8Decimals := {decimals})"


def _scroll(scroll) -> str:
    key = lambda role: scroll.keys.get(role, (ID_NULL, ID_NULL))[0]  # noqa: E731
    pointer = lambda role: scroll.keys.get(role, (ID_NULL, ID_NULL))[1]  # noqa: E731
    geometry = (f"(u16ListParentId := {scroll.list_parent}, u16ListContentId := {scroll.list_content}, "
                f"i32RowHeight := {scroll.row_height}, u16BarParentId := {scroll.bar_parent}, "
                f"u16BarContentId := {scroll.bar_content}, i32BarBaseOffset := {scroll.bar_offset}, "
                f"i32BarTravel := {scroll.bar_travel}, i32PosMax := {scroll.pos_max}, i32Step := {scroll.step})")
    controls = ", ".join([
        *(f"u16Btn{role}Id := {key(role)}" for role in ("Top", "PageUp", "Up", "Down", "PageDown", "Bottom")),
        f"u16GotoInputId := {ID_NULL}",  # dafuer gibt es im Projekt noch kein Feld
        *(f"u16Btn{role}PtrId := {pointer(role)}" for role in ("PageUp", "Up", "Down", "PageDown"))])
    return f"(stGeometry := {geometry}, stControls := ({controls}))"


def _shapes(symbols: Symbols):
    """Balken, Marker und Scroll-Listen: (Endung, Kommentar, Konstanten)"""
    bars = []
    for name, bar in symbols.bars.items():
        bars += [_variable(f"{name}_ScalePx", "REAL", _real(bar.length / (bar.max - bar.min))),
                 _variable(f"{name}_LengthPx", "REAL", _real(bar.length)),
                 _variable(f"{name}_Min", "REAL", _real(bar.min)),
                 _variable(f"{name}_Max", "REAL", _real(bar.max)),
                 _variable(f"{name}_Type", "USINT", bar.type)]
    yield "_Bargraph", "Bargraph geometry and scale constants (Length, ScalePx, Min, Max, Type)", bars
    yield "_BargraphSplit", "Split-bargraph constants (left/right object IDs, shared magnitude bounds)", [
        _variable(f"{name}_BargraphSplit", SPLIT_TYPE, f"(stLeft := {_numeric(split.left, 1, 0, 0)}, "
                  f"stRight := {_numeric(split.right, 1, 0, 0)}, r32MinMagnitude := {_real(split.min)}, "
                  f"r32MaxMagnitude := {_real(split.max)})") for name, split in symbols.splits.items()]
    yield "_PositionMarker", "Position marker constants (child/parent object IDs, travel bounds, center offset)", [
        _variable(f"{name}_PositionMarker", MARKER_TYPE, f"(u16ChildId := {marker.child}, u16ParentId := {marker.parent}, "
                  f"r32MinPos := 0.0, r32MaxPos := {_real(marker.max)}, r32Center := {_real(marker.center)}, "
                  "s16YPosition := 0)") for name, marker in symbols.markers.items()]
    yield "_Scroll", "Scroll list configuration constants (geometry + controls)", [
        _variable(f"{name}_Scroll", SCROLL_TYPE, _scroll(scroll)) for name, scroll in symbols.scrolls.items()]


def build_gcf(symbols: Symbols, settings: dict) -> dict[str, bytes]:
    """Dateiname -> Inhalt"""
    name = settings["name"]
    ids = [_variable(key, "UINT", symbols.sizes[key]) for key in SIZES[:3]]
    ids += [_variable(VERSION_LABEL, "STRING", "")]
    ids += [_variable(key, "UINT", symbols.sizes[key]) for key in SIZES[3:]]
    ids += [_variable(key, "UINT", oid) for key, oid in symbols.objects.items()]
    numerics = []
    for key, number in symbols.numerics.items():
        if number.bound and settings.get("variables_only"):
            continue
        if number.conflicts:
            numerics.append(_comment(
                f"ACHTUNG: '{key}' wird von mehreren Widgets mit unterschiedlicher Skalierung gebunden - "
                + "; ".join(number.conflicts) + ". Es gilt die Skalierung mit dem kleinsten |Scale|, "
                "alle Widgets muessen dieselbe Skalierung haben."))
        # Endung _N, weil der Name ohne Endung schon die Konstante mit der ID ist (gleiches Paket)
        numerics.append(_variable(key + "_N", NUMERIC_TYPE, _numeric(number.id, *number.scaling)))
    files = {f"{name}.gcf": _file(name, "Global constants", settings, ids, "    "),
            f"{name}_Numeric.gcf": _file(f"{name}_Numeric", "Numeric object pool constants (ID, Scale, Offset, Decimals)",
                                         settings, numerics, "\t")}
    for suffix, comment, lines in _shapes(symbols):
        if lines:
            files[f"{name}{suffix}.gcf"] = _file(name + suffix, comment, settings, lines, "\t")
    return files


def check_settings(settings: dict) -> None:
    for key in ("folder", "name", "package"):
        if not isinstance(settings.get(key), str) or not settings[key]:
            raise ValueError(tr("poolmaker.toml, [4diac]: {key} fehlt", key=key))
    if not isinstance(settings.get("variables_only", False), bool):
        raise ValueError(tr("poolmaker.toml, [4diac]: variables_only muss true oder false sein"))
    if not re.fullmatch(r"\w+", settings["name"]):
        raise ValueError(tr("poolmaker.toml, [4diac]: name {name!r} ist kein gueltiger Name", name=settings['name']))
