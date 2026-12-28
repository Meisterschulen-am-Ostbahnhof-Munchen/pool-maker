"""Setzt den Zoom aller Objekte auf 100 %.

Nach dem Ziehen an einem Objekt koennen im Projekt die alte Groesse und ein gerundeter Faktor stehen, aus 203 * 2.2167487 werden 449.999989 statt 450. Hier wird die Groesse, die der Pool ohnehin hat, als
ganze Zahl eingetragen und der Faktor auf 1 gesetzt."""
from __future__ import annotations

import re

from . import structure
from .edit import locate, replace_values
from .generator import _int

NUMBER = r"\(\s*(-?[\d.]+(?:e[-+]?\d+)?)\s*\)"


def _matrix(text: str) -> list[float]:
    return [float(number) for number in re.findall(NUMBER, text, re.I)]


def _scaled(text: str) -> bool:
    found = _matrix(text)
    return len(found) == 6 and [found[i] for i in (0, 1, 3, 4)] != [1, 0, 0, 1]


def _whole(text: str) -> str:
    return str(_int(float(text)))


def _broken(text: str) -> bool:
    return bool(text) and float(text) != int(float(text))


def _own(values: dict[str, str]) -> dict[str, str]:
    """Neue Werte eines Objekts, leer wenn alles stimmt."""
    new = {key: _whole(values[key]) for key in ("Width", "Height") if _broken(values.get(key, ""))}
    points = values.get("Points", "")
    if _scaled(values.get("Transform", "")) or new and points or re.search(r"\.\d*[1-9]", points):
        flat = re.sub(r"-?\d+(?:\.\d+)?", lambda m: _whole(m[0]), points)
        new |= {"Points": flat, "OriginalPoints": flat, "Transform": structure._matrix(0, 0)}
    return {key: value for key, value in new.items() if values.get(key) and values[key] != value}


def _place(values: dict[str, str]) -> dict[str, str]:
    """Neue Werte einer Lage (Proxy oder Kind einer Maske)."""
    if not (_scaled(values.get("Transform", "")) or _broken(values["Left"]) or _broken(values["Top"])):
        return {}
    left, top = _whole(values["Left"]), _whole(values["Top"])
    return {"Left": left, "Top": top} | ({"Transform": structure._matrix(int(left), int(top))} if values.get("Transform") else {})


def reset(document) -> tuple[dict, list[int]]:
    """Dateien mit Zoom 100 % und die betroffenen Objekte."""
    files, touched = dict(document.files), []
    jop = document.path.with_suffix(".jop")

    def values_at(path, key, component=False):
        return {name: files[path][slice(*span[:2])].decode("ascii", "replace").strip()
                for name, span in locate(files[path], key, component).items() if not span[2]}

    for oid, src in document.sources.items():
        if "Model.Path" not in src.props and src.cls not in ("CLineStyle", "CFontStyle"):  # Strichbreite, keine Groesse
            new = _own(src.props)
            if new:
                files[jop] = replace_values(files[jop], oid, new)
                touched.append(oid)
        for placement in src.children:
            path, component = placement.file or jop, placement.file is not None
            key = placement.key if component else int(placement.key)
            values = {name: value for name, value in values_at(path, key, component).items() if name in ("Left", "Top", "Transform")}
            new = _place(values)
            if new:
                files[path] = replace_values(files[path], key, {f"Proxy.{name}": value for name, value in new.items()}, component)
                touched.append(placement.target)
    used = {int(placement.key) for src in document.sources.values() for placement in src.children if placement.file is None}
    for key, xml in structure.objects_xml(files[jop]).items():  # auch Proxys, die gerade niemand benutzt
        if key in used or 'Class="CProxy"' not in xml[:xml.index(">")]:
            continue
        new = _place({name: value for name, value in values_at(jop, key).items() if name in ("Left", "Top", "Transform")})
        if new:
            files[jop] = replace_values(files[jop], key, {f"Proxy.{name}": value for name, value in new.items()})
            touched += [int(target) for target in re.findall(r'<Object JVS-ID="(\d+)"\s*/>', xml) if int(target) in document.objects]
    return files, list(dict.fromkeys(touched))

