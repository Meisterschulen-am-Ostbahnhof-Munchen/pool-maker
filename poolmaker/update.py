"""Prueft einen Pool zusammen mit einem Update zur Laufzeit (Stufe 4).

Das Terminal ersetzt Objekte mit gleicher ID und nimmt neue dazu. Geprueft wird
zuerst der aktive Pool allein, dann das Ergebnis. Das Update selbst muss nicht
vollstaendig sein (C.2.6). Ist es fehlerhaft, loescht das Terminal den ganzen Pool.
"""
from __future__ import annotations

from .iop import TYPES, VTObject, parse, serialize
from .language import tr
from .terminal import Terminal
from .validate import Finding, validate


AUX = {31: "Aux-Funktion geaendert. Ist sie zugeordnet, soll das Steuergeraet die Zuordnung erneut senden (J.7.7)",
       32: "Aux-Eingang geaendert. Ist er zugeordnet, gilt der Ablauf aus J.7.10"}


def merge(pool: list[VTObject], update: list[VTObject]) -> list[VTObject]:
    """Ersetzt gleiche IDs an ihrer Stelle, neue Objekte kommen ans Ende. Bei doppelten gilt das letzte."""
    new = {obj.id: obj for obj in update}
    known = {obj.id for obj in pool}
    return [new.get(obj.id, obj) for obj in pool] + [obj for oid, obj in new.items() if oid not in known]


def validate_update(data: bytes, update: bytes, vt: int = 6, names: dict[int, str] | None = None,
                    terminal: Terminal | None = None) -> tuple[list[Finding], list[Finding], bytes]:
    """Zurueck kommen die Meldungen zum aktiven Pool, die neuen durch das Update und der
    zusammengefuehrte Pool. Wirft PoolError, wenn eine der Dateien nicht lesbar ist."""
    pool, changes = parse(data), parse(update)
    before = validate(data, vt, names, terminal)
    found: list[Finding] = []
    old, seen = {obj.id: obj for obj in pool}, set()
    if not changes:
        found.append(Finding("warning", None, None, tr("Das Update enthaelt keine Objekte")))
    for obj in changes:
        if obj.id in seen:
            found.append(Finding("warning", obj.id, None, tr("Die Objekt-ID kommt im Update mehrfach vor. Die Norm regelt das nicht, "
                                                             "vermutlich gilt das letzte Objekt")))
        elif obj.id in old and old[obj.id].type != obj.type:
            found.append(Finding("error", obj.id, 21, tr("Das Update macht aus {value} ein {value2}, der Objekttyp darf sich nicht aendern",
                                                         value=TYPES[old[obj.id].type][0], value2=TYPES[obj.type][0])))
        elif obj.id in old and obj.type in AUX and obj.values != old[obj.id].values:
            found.append(Finding("hint", obj.id, None, tr(AUX[obj.type])))
        seen.add(obj.id)
    merged = serialize(merge(pool, changes))
    known = {(f.level, f.object_id, f.code, f.text) for f in before}
    found += [f for f in validate(merged, vt, names, terminal) if (f.level, f.object_id, f.code, f.text) not in known]
    return before, found, merged
