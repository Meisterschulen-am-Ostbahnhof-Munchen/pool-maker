"""Mehrsprachige Pools: Texte, Zeichensaetze und Bilder aus den Ressourcen (.jrc) des Projekts.

Der ganze Pool entsteht in der Standardsprache. Fuer jede weitere Sprache gibt es eine zweite, kleine .iop nur mit
den Objekten, die von der Sprache abhaengen. Das Steuergeraet laedt sie nach einem Sprachwechsel als Update (C.2.6).
Nicht verwechseln mit language.py, dort geht es um die Sprache von Pool Maker selbst.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from xml.parsers import expat

from .language import tr

CHARSETS = {"": None, "ISO_Latin1": 0, "ISO_Latin9": 1, "ISO_Latin2": 2, "ISO_Latin4": 4, "Cyrillic": 5, "Greek": 7}  # Tabelle K.1
CODECS = {0: "latin-1", 1: "iso8859-15", 2: "iso8859-2", 4: "iso8859-4", 5: "iso8859-5", 7: "iso8859-7"}


def escape(text: str) -> str:
    """Zeilenumbrueche in einer Zeile darstellen."""
    return text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def text_lines(text: str, room: int, wrap: bool, width) -> list[str]:
    """Zeilen, wie sie das Terminal zeigt. width misst einen Text in Pixeln, umbrochen wird am Leerzeichen, sonst im Wort."""
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        while wrap and width(line) > room and len(line) > 1:
            count = next((n for n in range(len(line), 0, -1) if width(line[:n]) <= room), 1)
            space = line.rfind(" ", 0, count + 1)
            cut = space if space > 0 else count
            lines.append(line[:cut])
            line = line[cut:].lstrip(" ") if space > 0 else line[cut:]
        lines.append(line)
    return lines


class EditError(ValueError):
    """Die Eingabe geht nicht. Hier zu Hause, weil fields.py dieses Modul ueber den Generator braucht."""


@dataclass
class Language:
    code: str
    name: str
    default: bool


@dataclass
class Resources:
    languages: list[Language] = field(default_factory=list)
    values: dict[str, dict[str, str]] = field(default_factory=dict)  # "Datei::ID" -> Sprache -> Wert
    kinds: dict[str, str] = field(default_factory=dict)              # "Datei::ID" -> TEXT, CHARACTERSET oder IMAGE
    paths: dict[str, Path] = field(default_factory=dict)             # "Datei" -> .jrc
    problems: list[str] = field(default_factory=list)

    @property
    def default(self) -> str:
        found = [x.code for x in self.languages if x.default] or [x.code for x in self.languages]
        return found[0] if found else ""

    def value(self, key: str, code: str) -> str | None:
        """None: In dieser Sprache steht nichts in der Ressource."""
        if key not in self.values:
            raise ValueError(tr("Ressource {key} fehlt", key=key))
        return self.values[key].get(code)


def load_resources(jvp: Path, root: ET.Element, files: dict[Path, bytes]) -> Resources:
    """Die Werte einer Ressource stehen in der Reihenfolge der Sprachen am Anfang ihrer Datei."""
    found = Resources()
    for group in root.iterfind("Item[@NodeName='Languages']"):
        found.languages += [Language(x.get("Code"), x.get("Name") or x.get("Code"), x.get("Default") == "True") for x in group.iter("Item") if x.get("Code")]
    for item in root.iterfind("Item[@NodeName='Resources']//Item"):
        if item.get("ResourceFileType") != "Standard Resource":
            continue
        path = jvp.parent.joinpath(*PureWindowsPath(item.get("Path")).parts)
        if path not in files and not path.is_file():
            found.problems.append(tr("Ressourcendatei fehlt: {path}", path=path))
            continue
        tree = ET.fromstring(files.get(path) or path.read_bytes())
        codes = [x.get("Code") for x in tree.iterfind("Languages/Language")]
        found.paths[item.get("ResourceNamespace")] = path
        for entry in tree.iterfind("Resources/Resource"):
            texts = [x.text or "" for x in entry.iterfind("Text")]
            key = f"{item.get('ResourceNamespace')}::{entry.get('ID')}"
            found.values[key], found.kinds[key] = dict(zip(codes, texts)), entry.get("Type")
    return found


def build_translations(project, pool: list) -> tuple[dict[str, list], list[tuple[str, int, str]], list[str]]:
    """Zu jeder weiteren Sprache die Objekte, die von ihr abhaengen, dazu Fehler (Sprache, Objekt, Text) und Warnungen.

    Zeichen, die es im Zeichensatz nicht gibt, stehen dort als "?", gemeldet ist es als Fehler."""
    from .generator import Generator
    resources, main = project.resources, {obj.id: obj for obj in pool}
    # Ein Output String mit Variable zeigt nie seinen eigenen Text
    wanted = [src for oid, src in sorted(project.objects.items()) if src.resource and oid in main
              and not (src.cls == "COutputText" and main[oid]["variable"] != 65535)]
    pools, errors, warnings = {}, [], []
    if not wanted:
        return pools, errors, warnings
    for language in resources.languages:
        code = language.code
        if code == resources.default:
            continue
        generator, objects = Generator(project, code), []
        generator.lost = []
        for src in wanted:
            values = resources.values.get(src.resource, {})
            if src.cls == "CImage" and values.get(code) == values.get(resources.default):
                objects.append(main[src.id])  # dasselbe Bild nicht noch einmal umrechnen
                continue
            try:
                objects.append(generator.convert(src))
            except (ValueError, KeyError) as err:
                errors.append((code, src.id, str(err)))
        errors += [(code, *item) for item in generator.lost]
        pools[code] = objects
        warnings += [f"[{code}] {text}" for text in generator.warnings]
    announced = {item[0].decode("ascii", "replace") for obj in pool if obj.type == 0 for item in obj["languages"]}
    for code in [x.code for x in resources.languages if len(x.code) == 2 and x.code not in announced]:
        warnings.append(tr("Sprache {code} fehlt in der Sprachliste des Working Set", code=code))
    return pools, errors, warnings


def check_translations(project, pool: list, vt: int, names: dict[int, str], terminal=None):
    """Baut alle weiteren Sprachen und prueft jede zusammen mit dem ganzen Pool.

    Zurueck kommen die Objekte je Sprache und (Sprache, Finding), was es im Hauptpool schon gibt, fehlt."""
    from .iop import serialize
    from .update import merge
    from .validate import Finding, validate
    pools, errors, warnings = build_translations(project, pool)
    found = [(code, Finding("error", oid, None, text)) for code, oid, text in errors]
    for text in warnings:
        number = re.search(r"\((\d+)\)", text)
        found.append(("", Finding("warning", int(number[1]) if number else None, None, text)))
    known = {(f.level, f.object_id, f.code, f.text) for f in validate(serialize(pool), vt, names, terminal)} if pools else set()
    for code, objects in pools.items():
        found += [(code, f) for f in validate(serialize(merge(pool, objects)), vt, names, terminal)
                  if (f.level, f.object_id, f.code, f.text) not in known]
    return pools, found


_TEXT = re.compile(rb"<Text\s*(?:/>|>(.*?)</Text\s*>)", re.S)


def change_value(data: bytes, entry: str, code: str, value: str) -> bytes:
    """Setzt den Wert einer Ressource in einer Sprache. Alles andere in der .jrc bleibt Byte fuer Byte gleich."""
    codes, spans, path = [], [], []
    parser = expat.ParserCreate()

    def start(tag, attrs):
        path.append((tag, attrs))
        tags = [name for name, _ in path]
        if tags == ["JetView-Resource", "Languages", "Language"]:
            codes.append(attrs.get("Code"))
        elif tags == ["JetView-Resource", "Resources", "Resource"] and attrs.get("ID") == entry:
            spans.clear()  # bei doppelter ID gilt die letzte, wie beim Lesen
        elif tags == ["JetView-Resource", "Resources", "Resource", "Text"] and path[2][1].get("ID") == entry:
            match = _TEXT.match(data, parser.CurrentByteIndex)
            if not match:
                raise EditError(tr("Unerwarteter Aufbau der Ressourcendatei"))
            spans.append(match.span())

    parser.StartElementHandler, parser.EndElementHandler = start, lambda _: path.pop()
    try:
        parser.Parse(data, True)
    except expat.ExpatError as err:
        raise EditError(tr("Ressourcendatei ist nicht lesbar: {err}", err=err)) from err
    if code not in codes:
        raise EditError(tr("Die Ressourcendatei kennt die Sprache {code} nicht", code=code))
    if not spans:
        raise EditError(tr("Ressource {key} fehlt", key=entry))
    if re.search("[\0-\x08\x0b\x0c\x0e-\x1f]", value):
        raise EditError(tr("Steuerzeichen sind im Text nicht erlaubt"))
    line = "\r\n" if b"\r\n" in data else "\n"
    text = re.sub("\r\n|\r|\n", line, value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    new, at = f"<Text>{text}</Text>".encode("utf-8"), codes.index(code)
    if at < len(spans):
        start_at, end_at = spans[at]
        return data[:start_at] + new + data[end_at:]
    # Am Ende fehlen Sprachen: leere Eintraege auffuellen, eingerueckt wie der letzte
    last = spans[-1]
    indent = re.search(rb"\s*$", data[:last[0]])[0]
    return data[:last[1]] + (indent + b"<Text></Text>") * (at - len(spans)) + indent + new + data[last[1]:]
