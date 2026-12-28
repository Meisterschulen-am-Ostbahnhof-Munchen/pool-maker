"""Gemeinsame Daten fuer alle Ausgabesprachen: Namen, IDs, Masse, Skalierung.

Die Module je Sprache (header.py fuer C, gcf.py fuer 4diac) bekommen nur diese Daten.
Sie lesen keine Projektdateien und keine Ausgabe einer anderen Sprache.
"""
from __future__ import annotations

import math
import re
import tomllib
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .scroll import Scroll, find_scrolls

SIZES = ("ISO_DESIGNATOR_WIDTH", "ISO_DESIGNATOR_HEIGHT", "ISO_MASK_SIZE", "MASK_WIDTH", "MASK_HEIGHT")
VERSION_LABEL = "ISO_VERSION_LABEL"
WIDGETS = ("CInputNumber", "COutputNumber", "CInputList")


@dataclass
class Numeric:
    """Skalierung einer Zahl, Anzeige = (Rohwert + Offset) * Scale"""
    id: int
    scale: float
    offset: int
    decimals: int
    conflicts: list[str] = field(default_factory=list)
    bound: bool = False  # Feld mit Number Variable, der Wert gehoert dann an die Variable

    @property
    def scaling(self):
        return self.scale, self.offset, self.decimals


@dataclass
class Bar:
    length: float  # Pixel in Laufrichtung
    min: float
    max: float
    type: int      # 1 = nach oben, 2 = nach unten, 3 = nach rechts, 4 = nach links


@dataclass
class SplitBar:
    """Zwei Balken "..._links" und "..._rechts" mit gemeinsamem Bereich"""
    left: int
    right: int
    min: float
    max: float


@dataclass
class Marker:
    """Verschiebbares Objekt in einem Container mit der Endung _Sollwertmarker"""
    child: int
    parent: int
    max: float     # groesste Position, die kleinste ist 0
    center: float  # Position im Projekt


@dataclass
class Symbols:
    sizes: dict[str, int]
    objects: dict[str, int]       # Name -> ID, nach ID sortiert
    numerics: dict[str, Numeric]  # Name -> Skalierung, nach ID sortiert
    bars: dict[str, Bar]
    splits: dict[str, SplitBar]
    markers: dict[str, Marker]
    scrolls: dict[str, Scroll]
    warnings: list[str]


def _own_sizes(path: Path) -> dict[str, int]:
    keys = ("key_width", "key_height", "mask_width", "mask_height")
    display = tomllib.loads(path.read_text(encoding="utf-8")).get("display") if path.is_file() else None
    if display is None:
        raise ValueError("Die Masse von Maske und Softkeys fehlen. Sie stehen in der JVER.xml neben dem Projekt oder "
                         "in der poolmaker.toml unter [display]: " + ", ".join(keys))
    values = [display.get(key) if isinstance(display, dict) else None for key in keys]
    for key, value in zip(keys, values):
        if type(value) is not int or not 0 < value <= 65535:
            raise ValueError(f"poolmaker.toml, [display]: {key} fehlt oder ist keine Zahl von 1 bis 65535")
    return dict(zip(SIZES, (values[0], values[1], values[2], values[2], values[3])))


def project_sizes(project) -> dict[str, int]:
    """Masse aus der JVER.xml neben dem Projekt. Fehlt sie, gilt [display] in der poolmaker.toml."""
    path = project.folder / "JVER.xml"
    if not path.is_file():
        return _own_sizes(project.folder / "poolmaker.toml")
    settings = ET.parse(path).getroot().find("DisplaySettings")
    if settings is None:
        raise ValueError(f"{path.name} enthaelt keine DisplaySettings")
    out = {}
    for name, key in zip(SIZES, ("KeyWidth", "KeyHeight", "MaskWidth", "MaskWidth", "MaskHeight")):
        text = (settings.findtext(key) or "").strip()
        if not text.isdigit():
            raise ValueError(f"{path.name}: {key} fehlt oder ist keine Zahl")
        out[name] = int(text)
    return out


def _objects(project) -> dict[str, int]:
    names = {oid: source.name for oid, source in sorted(project.objects.items())}
    double = {name for name, count in Counter([*names.values(), *SIZES, VERSION_LABEL]).items() if count > 1}
    errors = [f"{name or '(ohne Namen)'} ({oid}): " + ("Name ist mehrfach vergeben" if name else "Name fehlt")
              for oid, name in names.items() if not name or name in double]
    if errors:
        raise ValueError("\n".join(errors))
    return {name: oid for oid, name in names.items()}


def _numerics(project) -> dict[str, Numeric]:
    """Zahlenfelder und ihre Number Variables. Die Variable selbst hat keine Skalierung,
    sie uebernimmt die des Feldes. Bei verschiedenen Feldern gilt die kleinste."""
    out, owner = {}, {}
    for source in project.objects.values():
        if source.cls not in WIDGETS:
            continue
        scaling = (float(source.props.get("Scale") or 1), int(source.props.get("Offset") or 0),
                   int(source.props.get("NoOfDecimals") or 0))
        out[source.name] = Numeric(source.id, *scaling)
        targets = (project.objects.get(ref) for ref in source.refs)
        variable = next((t for t in targets if t and t.cls == "CNumberVariable"), None)
        out[source.name].bound = variable is not None
        if variable is None or scaling[0] == 0:
            continue
        old = out.get(variable.name)
        if old is None:
            out[variable.name], owner[variable.name] = Numeric(variable.id, *scaling), source.name
            continue
        if old.scaling != scaling:
            old.conflicts.append("'{}' (scale={} offset={} decimals={}) vs. '{}' (scale={} offset={} decimals={})".format(
                owner[variable.name], *old.scaling, source.name, *scaling))
        if abs(scaling[0]) < abs(old.scale):
            out[variable.name], owner[variable.name] = Numeric(variable.id, *scaling, old.conflicts), source.name
    return dict(sorted(out.items(), key=lambda item: item[1].id))


def _bar(source) -> Bar:
    value = {key: float(source.props[f"Bargraph.{key}"]) for key in ("Min", "Max")}
    kind = int(source.props["Bargraph.Type"])
    if kind not in (1, 2, 3, 4):
        raise ValueError(f"Typ {kind} ist kein gerader Balken")
    length = float(source.props["Height" if kind < 3 else "Width"])
    if not all(map(math.isfinite, (length, *value.values()))):
        raise ValueError("Werte muessen endlich sein")
    if math.isclose(value["Min"], value["Max"]):
        raise ValueError("Min und Max sind gleich")
    if abs(length - round(length)) < 0.01:
        length = float(round(length))
    return Bar(length, value["Min"], value["Max"], kind)


def _bars(project, warnings) -> tuple[dict[str, Bar], dict[str, SplitBar]]:
    bars, halves = {}, {}
    for source in project.objects.values():
        if source.cls != "CRectangle" or "Bargraph.Type" not in source.props:
            continue
        try:
            bar = _bar(source)
        except (KeyError, ValueError) as err:
            warnings.append(f"{source.name} ({source.id}): keine Balken-Konstanten, "
                            + (f"{err} fehlt" if isinstance(err, KeyError) else str(err)))
            continue
        half = re.fullmatch(r"(.*)_(links|rechts)", source.name)
        if half:
            halves.setdefault(half[1], {})[half[2]] = source.id, bar
        else:
            bars[source.name] = bar
    splits = {}
    for name, sides in sorted(halves.items()):
        if len(sides) != 2:
            warnings.append(f"{name}_{next(iter(sides))}: geteilter Balken ohne zweite Haelfte")
            continue
        (left, a), (right, b) = sides["links"], sides["rechts"]
        if (a.min, a.max) != (b.min, b.max):
            warnings.append(f"{name}: linke und rechte Haelfte haben verschiedene Bereiche, "
                            f"{a.min} bis {a.max} und {b.min} bis {b.max}")
            continue
        splits[name] = SplitBar(left, right, a.min, a.max)
    return dict(sorted(bars.items())), splits


def _width(source) -> float | None:
    if source.props.get("Width"):
        return float(source.props["Width"])
    xs = [int(x) for x in re.findall(r"\((-?\d+),-?\d+\)", source.props.get("Points", ""))]
    return max(xs) - min(xs) if xs else None


def _markers(project, warnings) -> dict[str, Marker]:
    out = {}
    for source in sorted(project.objects.values(), key=lambda s: s.name):
        if not source.name.endswith("_Sollwertmarker"):
            continue
        child = project.objects.get(source.children[0].target) if source.children else None
        outer, inner = _width(source), _width(child) if child else None
        if outer is None or inner is None:
            warnings.append(f"{source.name} ({source.id}): kein Positionsmarker, "
                            + ("Kindobjekt fehlt" if child is None else "Breite fehlt"))
            continue
        out[source.name.removesuffix("_Sollwertmarker")] = Marker(child.id, source.id, outer - inner, source.children[0].x)
    return out


def build_symbols(project) -> Symbols:
    warnings = []
    numerics = _numerics(project)
    warnings += [f"{name} ({number.id}): Felder mit verschiedener Skalierung, {'; '.join(number.conflicts)}"
                 for name, number in numerics.items() if number.conflicts]
    return Symbols(project_sizes(project), _objects(project), numerics, *_bars(project, warnings),
                   _markers(project, warnings), find_scrolls(project, warnings), warnings)
