"""Aendert einzelne Werte in .jop und .jvi. Alles andere bleibt Byte fuer Byte gleich."""
from __future__ import annotations

import os
import re
from pathlib import Path
from xml.parsers import expat

from .fields import EditError
from .language import tr

OBJECT = ["JetView-ObjectPool", "Objects", "Object", "PropertySheet", "Property", "Value"]
MASK = ["JetView-Document", "PropertySheets", "PropertySheet", "Property", "Value"]
COMPONENT = ["JetView-Document", "Components", "Component", "PropertySheets", "PropertySheet", "Property", "Value"]
_VALUE = re.compile(rb"<Value\s*(?:/>|>(?:\s*<!\[CDATA\[(.*?)\]\]>\s*|([^<]*))</Value\s*>)", re.S)


def locate(data: bytes, oid: int | str | None, component=False) -> dict[str, tuple[int, int, bool]]:
    """Wo die Werte eines Objekts stehen (oid None: die der Maske in einer .jvi).
    component: oid ist die ID einer Component in einer .jvi.

    Schluessel wie in project._sheets: "Blatt.Name" und Name."""
    found, path, names = {}, [], []
    want = COMPONENT if component else MASK if oid is None else OBJECT
    attribute = "ID" if component else "JVS-ID"
    parser = expat.ParserCreate()
    blocks = 0

    def start(tag, attrs):
        nonlocal blocks
        path.append(tag)
        names.append(attrs)
        if tag == "PropertySheets" and len(path) == 2:
            blocks += 1
        if path != want or (oid is None and blocks > 1) or (oid is not None and names[2].get(attribute) != str(oid)):
            return
        at = parser.CurrentByteIndex
        match = _VALUE.match(data, at)
        if not match:
            raise EditError(tr("Unerwarteter Aufbau der Projektdatei"))
        group = 1 if match[1] is not None else 2 if match[2] is not None else 0
        sheet, name = names[-3].get("Name"), names[-2].get("Name")
        span = (*match.span(group), group == 0)  # <Value/> wird als Ganzes ersetzt
        found[f"{sheet}.{name}"] = span
        found.setdefault(name, span)

    def end(_):
        path.pop()
        names.pop()

    parser.StartElementHandler, parser.EndElementHandler = start, end
    try:
        parser.Parse(data, True)
    except expat.ExpatError as err:
        raise EditError(tr("Projektdatei ist nicht lesbar: {err}", err=err)) from err
    return found


def replace_values(data: bytes, oid: int | str | None, new: dict[str, str], component=False) -> bytes:
    """new enthaelt nur Zahlen, Punkte und Base64, Maskierung ist daher nie noetig."""
    spans = locate(data, oid, component)
    missing = [name for name in new if name not in spans]
    if missing:
        raise EditError(tr("Eigenschaft {missing} fehlt in der Projektdatei", missing=missing[0]))
    if any(re.search(r"[<>&\]]", value) for value in new.values()):
        raise EditError(tr("Unerlaubtes Zeichen im Projektwert"))
    for (start, end, empty), value in sorted(((spans[name], value) for name, value in new.items()), reverse=True):
        old, text = data[start:end], value.encode("ascii")
        if empty:
            text = b"<Value>" + text + b"</Value>"
        elif old.strip():  # Leerraum um den Wert bleibt
            text = old[:len(old) - len(old.lstrip())] + text + old[len(old.rstrip()):]
        data = data[:start] + text + data[end:]
    return data


def write_files(files: dict[Path, bytes], before: dict[Path, bytes]) -> None:
    """Schreibt alle Dateien oder keine. before: Stand beim Laden, weicht die Platte ab, wird abgebrochen.
    Was darin fehlt, ist eine neue Datei und darf es noch nicht geben."""
    for path in files:
        if (path.read_bytes() if path.is_file() else None) != before.get(path):
            raise EditError(tr("{name} wurde inzwischen von einem anderen Programm geändert. Es wurde nichts gespeichert. Mit \"Neu laden\" "
                               "kommt der neue Stand, die eigenen Änderungen gehen dabei verloren.", name=path.name))
    temps = {}
    try:
        for path, data in files.items():
            path.parent.mkdir(exist_ok=True)  # Images gibt es vielleicht noch nicht
            temps[path] = path.with_name(path.name + ".poolmaker-neu")
            temps[path].write_bytes(data)
        done = []
        try:
            for path, temp in temps.items():
                os.replace(temp, path)
                done.append(path)
        except OSError:
            for path in done:  # halb gespeichert waere schlimmer als gar nicht
                if path in before:
                    path.write_bytes(before[path])
                else:
                    path.unlink()
            raise
    finally:
        for temp in temps.values():
            temp.unlink(missing_ok=True)
