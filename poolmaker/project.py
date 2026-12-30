"""Liest ein Projekt (.jvp, .jop, .jvi) in einfache Strukturen."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

from .language import tr
from .translations import Resources, load_resources

PROXY_BASE = 4194304
PLATFORMS = {6: 2, 8: 3, 9: 4, 14: 5, 15: 6}  # PlatformID der .jvp -> VT-Version


@dataclass
class Placement:
    target: int
    x: float
    y: float
    file: Path | None = None  # .jvi, in der die Lage steht, sonst die .jop
    key: str = ""             # dort die ID der Component, in der .jop die des Proxy


@dataclass
class Source:
    id: int
    cls: str
    name: str
    props: dict
    children: list[Placement] = field(default_factory=list)  # positioniert
    refs: list[int] = field(default_factory=list)            # Font, Variable, ...
    events: list[tuple[int, int]] = field(default_factory=list)
    mask: dict = field(default_factory=dict)                 # Werte aus der .jvi
    commands: list[tuple[int, int, dict]] = field(default_factory=list)  # nur Makros: Kommando, Unterkommando, Werte
    labels: list[dict] = field(default_factory=list)         # nur Object Label Reference List
    planes: list[tuple[int, list]] = field(default_factory=list)  # nur Extended Input Attributes

    @property
    def resource(self) -> str:
        """"Datei::ID" der mehrsprachigen Ressource, aus der Text, Zeichensatz oder Bild kommt, sonst leer."""
        value = self.props.get("ResourceID", "")
        return value if "::" in value else ""

    def num(self, key: str) -> float:
        return float(self.props[key] or 0)

    def flag(self, key: str) -> bool:
        return self.num(key) != 0


def _sheets(el) -> dict:
    """Alle Eigenschaften; "Blatt.Name" bleibt bei gleichen Namen eindeutig."""
    out = {}
    for sheet in el.iterfind("PropertySheet"):
        for prop in sheet.iterfind("Property"):
            value = (prop.findtext("Value") or "").strip()
            if re.fullmatch(r"-?\d+,\d+", value):  # aeltere Projekte schreiben Zahlen mit Dezimalkomma
                value = value.replace(",", ".")
            out[f"{sheet.get('Name')}.{prop.get('Name')}"] = value
            out.setdefault(prop.get("Name"), value)
    return out


def _refs(el) -> list[int]:
    return [int(o.get("JVS-ID")) for o in el.iterfind("Objects/Object")]


def _events(el) -> list[tuple[int, int]]:
    out = []
    for event in el.iterfind("Events/Event"):
        p = {x.get("Name"): (x.findtext("Value") or "").strip() for x in event.iterfind("Property")}
        # mehrere Makros trennt "|", Pool Maker schrieb bis zum 28.12.2026 Kommas
        out += [(int(p["ID"]), int(m)) for m in re.findall(r"\d+", p.get("Macros", ""))]
    return out


def _commands(el) -> list[tuple[int, int, dict]]:
    return [(int(c.get("id")), int(c.get("subid") or 0), {p.get("Name"): (p.text or "").strip() for p in c.iterfind("Params/Param")})
            for c in el.iterfind("Commands/Command")]


def _labels(el) -> list[dict]:
    return [{p.get("Name"): (p.findtext("Value") or "").strip() for p in label.iterfind("Property")}
            for label in el.iterfind("PropertySheet/Labels/Label")]


def _planes(el) -> list[tuple[int, list]]:
    return [(int(p.get("No")), [(int(r.get("First"), 16), int(r.get("Last"), 16)) for r in p.iterfind("CharRange")])
            for p in el.iterfind("PropertySheet/Property/CodePlane")]


@dataclass
class Project:
    platform: int
    objects: dict[int, Source]
    folder: Path
    files: dict[Path, bytes] = field(default_factory=dict)  # noch nicht gespeicherte Dateien
    resources: Resources = field(default_factory=Resources)

    def path(self, value: str) -> Path:
        """Pfadangabe des Projekts (Windows-Schreibweise) relativ zum Projektordner."""
        return self.folder.joinpath(*PureWindowsPath(value).parts)


def mask_file(folder: Path, src: Source) -> Path:
    return folder.joinpath(*PureWindowsPath(src.props["Model.Path"]).parts)


def load(jvp: Path, files: dict[Path, bytes] | None = None) -> Project:
    """files: noch nicht gespeicherte Inhalte, sie gehen denen auf der Platte vor."""
    files = files or {}
    top = ET.fromstring(files.get(jvp) or jvp.read_bytes())
    jop = jvp.with_suffix(".jop")
    root = ET.fromstring(files.get(jop) or jop.read_bytes())
    proxies, sources = {}, {}
    for el in root.iterfind("Objects/Object"):
        oid, props = int(el.get("JVS-ID")), _sheets(el)
        if el.get("Class") == "CProxy":
            proxies[oid] = (props, _refs(el))
            continue
        if oid in sources:
            raise ValueError(tr("Objekt-ID {oid} ist doppelt vergeben", oid=oid))
        sources[oid] = Source(oid, el.get("Class"), el.get("ObjectName") or "", props,
                              refs=_refs(el), events=_events(el), commands=_commands(el),
                              labels=_labels(el), planes=_planes(el))
    for src in sources.values():
        plain = []
        for ref in src.refs:
            if ref < PROXY_BASE:
                plain.append(ref)
                continue
            if ref not in proxies:
                raise ValueError(tr("{name} ({id}): Proxy {ref} fehlt", name=src.name, id=src.id, ref=ref))
            p, targets = proxies[ref]
            src.children += [Placement(t, float(p["Left"]), float(p["Top"]), None, str(ref)) for t in targets]
        src.refs = plain
        if "Model.Path" in src.props:
            path = mask_file(jvp.parent, src)
            view = ET.fromstring(files.get(path) or path.read_bytes())
            src.mask = _sheets(view.find("PropertySheets"))
            # Manche Masken haben mehrere Components-Bloecke, daher iter statt fester Pfad.
            for comp in view.iter("Component"):
                p = _sheets(comp.find("PropertySheets"))
                src.children += [Placement(t, float(p["Proxy.Left"]), float(p["Proxy.Top"]), path, comp.get("ID"))
                                 for t in _refs(comp)]
    resources = load_resources(jvp, top, files)
    return Project(int(top.get("PlatformID")), sources, jvp.parent, files, resources)
