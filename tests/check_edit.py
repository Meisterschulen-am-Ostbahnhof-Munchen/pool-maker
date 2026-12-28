"""Prueft das Aendern von Eigenschaften an Kopien der Projekte.

    python tests/check_edit.py [--kopien Ordner]

Jede aenderbare Eigenschaft wird je Projekt und Klasse einmal geaendert. Es darf sich nur dieser
Wert im Pool und im Projekt aendern. Mit --kopien werden die Projekte mit allen Aenderungen auf
einmal gespeichert, um sie danach mit einem anderen Werkzeug zu bauen.
"""
import argparse
import difflib
import os
import re
import shutil
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from poolmaker import attributes, copying, macros, masks, objects, pictures, transfer  # noqa: E402
from poolmaker.document import Document, links, macros as macros_of  # noqa: E402
from poolmaker.edit import EditError  # noqa: E402
from poolmaker.fields import FIELDS, PLACED, current, options  # noqa: E402
from poolmaker.generator import FONT_SIZES, Generator, Unsupported  # noqa: E402
from poolmaker.iop import SINCE, TYPES, VTObject  # noqa: E402
from poolmaker.objects import DRAWN, KINDS, NAME, accepts, references  # noqa: E402
from poolmaker.palette import PALETTE, color_index  # noqa: E402
from poolmaker.project import load  # noqa: E402
from poolmaker.relations import EVENTS, split_commands  # noqa: E402
from poolmaker.validate import REFS, WINDOW_REFS  # noqa: E402
from tests.example import build, empty  # noqa: E402
from tests.paths import PROJECTS  # noqa: E402

# Projekte, in denen nach Anlegen und Loeschen eine Datei anders aussehen darf, z. B. wegen unbenutzter Proxys
LOOSE = os.environ.get("POOL_LOOSE", "").split()

failed, tried = [], Counter()


def check(name, good):
    if not good:
        failed.append(name)
        print("FEHLER", name)


def other(field, now, kind):
    """Ein anderer gueltiger Wert, dazu der im Pool erwartete (None: nur ein Bit oder ein Teil aendert sich)."""
    if field.kind == "bool":
        return not now, None
    if field.prop == "Style":  # ein eigenes Muster aus lauter Einsen ist im Pool dasselbe wie "durchgezogen"
        return ("gestrichelt" if now != "gestrichelt" else "gepunktet"), None
    if field.kind in ("choice", "font"):
        choices = options(field)
        value = choices[(choices.index(now) + 1) % len(choices)]
        return value, FONT_SIZES.index(tuple(map(int, value.split("x")))) if field.kind == "font" else None
    if field.kind == "color":
        index = 100 if now != "100" else 9
        return str(index), index
    if field.kind == "text":
        return "Prüfung <&> 5\\r\\nZeile" if field.limits[1] >= 30 else "ab", "Prüfung <&> 5\r\nZeile".encode("latin-1")
    if field.kind == "float":
        return ("0.25" if now != "0.25" else "0.5"), (0.25 if now != "0.25" else 0.5)
    if field.kind == "angle":
        return ("90", 45) if now != "90" else ("120", 60)
    if field.kind == "bits":
        value = "1100110011110000" if now != "1100110011110000" else "1010101010101010"
        return value, int(value, 2)
    if field.kind == "points":
        return "(3,5)(31,9)(17,40)(2,20)", [(3, 5), (31, 9), (17, 40), (2, 20)]
    low, high = field.range(kind)
    number = int(now) + 1 if int(now) < high else int(now) - 1
    return str(number), number


def one_project(jvp: Path):
    document, seen = Document(jvp), set()
    name = jvp.parts[-3]
    for oid, src in document.sources.items():  # "Eingerastet" gibt es nur bei rastenden Tasten
        latch = next((f for f in document.fields(oid) if f.prop == "Latchable"), None)
        if latch and not src.flag("Latchable"):
            document.change(oid, latch, True)
            document.loaded, document.undo_steps = dict(document.files), []
            break
    for oid, src in list(document.sources.items()):
        if oid not in document.objects:
            continue
        for field in document.fields(oid):
            key = (src.cls, "Bargraph.Type" in src.props, "Points" in src.props, field.prop, field.key)
            if key in seen:
                continue
            seen.add(key)
            tried[key[0], key[3]] += 1
            where = f"{name}: {document.name(oid)}, {field.label}"
            before = {i: (o.type, dict(o.values)) for i, o in document.objects.items()}
            files = dict(document.files)
            value, expected = other(field, current(field, document.sources[oid], document.objects[oid]), document.objects[oid].type)
            try:
                check(f"{where}: geaendert", document.change(oid, field, value))
            except EditError as err:
                check(f"{where}: {err}", False)
                continue
            now = {i: (o.type, dict(o.values)) for i, o in document.objects.items()}
            different = [i for i in now if now[i] != before.get(i)]
            if src.cls == "CLineStyle" and field.key == "width":  # die Linienstaerke zaehlt zur Groesse der Polygone
                different = [i for i in different if now[i][0] != 16]
            check(f"{where}: genau ein Objekt anders, nicht {different[:5]}", different == [oid] and now.keys() == before.keys())
            keys = [k for k in now[oid][1] if now[oid][1][k] != before[oid][1][k]]
            if src.cls == "CImage" and field.prop in ("BitPerPixel", "Encoding"):  # die Bilddaten aendern sich mit
                keys.remove("data")
            if field.prop == "WindowType":  # davon haengt ab, wie viele Verweise dazugehoeren
                keys = [k for k in keys if k not in ("refs", "columns")]
            if field.prop == "CellFormat":
                keys = [k for k in keys if k != "rows"]
            if field.prop == "Proportional":  # die Groesse wird dann als Hoehe angegeben
                keys.remove("size")
            if field.kind == "points":  # die Groesse folgt aus den Punkten
                keys = [k for k in keys if k not in ("width", "height")]
            check(f"{where}: genau ein Feld anders, nicht {keys}", keys == [field.key])
            got = document.objects[oid][field.key]
            if expected is not None:
                check(f"{where}: {got!r} statt {expected!r}", got == expected)
            elif field.key in ("options", "options2", "style"):
                check(f"{where}: genau ein Bit", bin(got ^ before[oid][1][field.key]).count("1") == 1)
            check(f"{where}: angezeigter Wert", current(field, document.sources[oid], document.objects[oid]) == value)
            touched = [p for p in files if files[p] != document.files[p]]
            check(f"{where}: eine Datei", len(touched) == 1)
            old, new = files[touched[0]].splitlines(), document.files[touched[0]].splitlines()
            lines = sum(tag != "equal" for tag, *_ in difflib.SequenceMatcher(None, old, new, False).get_opcodes()) if len(old) < 3000 else \
                sum(a != b for a, b in zip(old, new))
            check(f"{where}: {lines} Zeilen anders", len(old) == len(new) and 1 <= lines <= 5)
            document.undo()
            check(f"{where}: rueckgaengig", document.files == files and not document.dirty)
            document.redo()
            document.undo()


def moves(document):
    """Je Elternklasse ein Kind, das sich verschieben laesst: (Eltern, Platz)."""
    seen = set()
    for oid, src in document.sources.items():
        if oid in document.objects and document.objects[oid].type in PLACED and src.children and src.cls not in seen:
            seen.add(src.cls)
            yield oid, len(src.children) - 1


def move_project(jvp: Path):
    document = Document(jvp)
    for parent, slot in moves(document):
        src = document.sources[parent]
        where = f"{jvp.parts[-3]}: {document.name(parent)}, Kind {slot}"
        tried[src.cls, "Lage"] += 1
        before = {i: dict(o.values) for i, o in document.objects.items()}
        files, (child, x, y) = document.files, before[parent]["children"][slot]
        check(f"{where}: verschoben", document.move([(parent, slot, x + 7, y - 3)]))
        now = {i: dict(o.values) for i, o in document.objects.items()}
        check(f"{where}: genau ein Objekt anders", [i for i in now if now[i] != before[i]] == [parent])
        want = list(before[parent]["children"])
        want[slot] = child, x + 7, y - 3
        check(f"{where}: genau dieses Kind", now[parent]["children"] == want)
        lines = [sum(a != b for a, b in zip(files[p].splitlines(), document.files[p].splitlines())) for p in files if files[p] != document.files[p]]
        check(f"{where}: Zeilen anders {lines}", len(lines) == 1 and 1 <= lines[0] <= 3)
        document.move([(parent, slot, x + 8, y - 3)], merge=True)
        document.move([(parent, slot, x + 9, y - 3)], merge=True)
        check(f"{where}: Pfeiltasten zusammengefasst, Maus getrennt", len(document.undo_steps) == 2)
        document.undo()
        document.undo()
        check(f"{where}: rueckgaengig", document.files == files and not document.undo_steps)
        for bad in ((40000, 0), (0, -40000)):
            try:
                document.move([(parent, slot, *bad)])
                check(f"{where}: {bad} haette abgelehnt werden muessen", False)
            except (EditError, ValueError):
                check(f"{where}: abgelehnt, unveraendert", document.files == files)


def snapshot(document):
    return {i: (o.type, dict(o.values)) for i, o in document.objects.items()}


def copies(jvp: Path, part: int):
    """Kopieren und nochmal verwenden: Bestehendes bleibt gleich, die Kopie gleicht dem Original bis auf ihre Verweise."""
    document, name, count = Document(jvp), jvp.parts[-3], Counter()
    files, before, loose = document.files, snapshot(document), dangling(document)
    serious = {f.text for f in document.findings if f.level == "error"}
    todo = []
    for parent, obj in document.objects.items():
        if obj.type in PLACED | {4}:
            for slot, (oid, *spot) in enumerate(obj["children"]):
                kind = document.sources[oid].cls if oid in document.sources else None
                many = len(copying.plan(document, [(oid, 0, 0)]).new) > 5 if kind and kind not in objects.MASKS else False
                if kind and kind not in objects.MASKS and count[kind, obj.type, many] < 1:
                    count[kind, obj.type, many] += 1
                    todo.append((parent, [(oid, *(spot or (0, 0)))]))
            group = [(c[0], *(c[1:] or (0, 0))) for c in dict((c[0], c) for c in obj["children"]).values()
                     if c[0] in document.sources and document.sources[c[0]].cls not in objects.MASKS][:6]
            if len(group) > 1 and not count["Gruppe", obj.type]:
                count["Gruppe", obj.type] += 1
                todo.append((parent, group))
    for parent, roots in todo[part::PARTS]:
        where = f"{name}: {[document.name(r[0]) for r in roots][:3]} in {document.name(parent)}"
        tried["Kopieren", document.sources[roots[0][0]].cls] += 1
        plan = copying.plan(document, roots)
        ids = document.paste(plan, parent, 11, 13)
        now = snapshot(document)
        check(f"{where}: sonst nur das Elternobjekt anders", {i for i in before if now[i] != before[i]} == {parent})
        check(f"{where}: keine vorgemerkte ID", new_ids(document, files, document.reserved))
        check(f"{where}: genau die geplanten Objekte neu", set(now) - set(before) == set(ids.values()) and set(ids) == set(plan.new))
        check(f"{where}: Namen eindeutig", len({n.lower() for n in document.names.values()}) >= len({n.lower() for n in Document(jvp).names.values()}) + len(ids)
              if len(roots) > 3 else all(document.name(i) not in {document.names[o] for o in before} for i in ids.values()))



        for old, new in ids.items():
            a, b = before[old][1], now[new][1]
            for key in a:
                if key == "key_code" or key == "data" and before[old][0] == 28:
                    continue
                if key in ("children", "items"):
                    good = [(ids.get(c[0], c[0]), *c[1:]) for c in a[key]] == list(b[key])
                elif key == "macros":
                    good = [(e, ids.get(m, m)) for e, m in a[key]] == list(b[key])
                elif key in REFS.get(before[old][0], ()):
                    good = b[key] == ids.get(a[key], a[key])
                else:
                    good = a[key] == b[key]
                check(f"{where}: {document.name(new)}.{key}", good)
            if before[old][0] == 28:
                want = {ids.get(t, t) for t, _ in links(VTObject(old, 28, a), {i: VTObject(i, *v) for i, v in before.items()})}
                check(f"{where}: Makro {document.name(new)} zeigt auf die Kopien", {t for t, _ in links(document.objects[new], document.objects)} == want)
        kids = now[parent][1]["children"]
        left, top = min(r[1] for r in roots), min(r[2] for r in roots)
        want = [(ids[r[0]],) if before[parent][0] == 4 else (ids[r[0]], 11 + r[1] - left, 13 + r[2] - top) for r in roots]
        check(f"{where}: Anordnung", kids == [*before[parent][1]["children"], *want])
        codes = [v["key_code"] for t, v in now.values() if t in (5, 6)]
        mine = [now[i][1]["key_code"] for i in ids.values() if now[i][0] in (5, 6)]
        check(f"{where}: Tastencodes frei {mine[:4]}", all(codes.count(c) == 1 for c in mine) or len(set(codes)) >= 250 or 1 in mine)
        check(f"{where}: keine Reste", dangling(document) <= loose)
        fresh = [f.text for f in document.findings if f.level == "error" and f.text not in serious]
        check(f"{where}: normgerecht {fresh[:2]}", not fresh or all("Reihenfolge" in f for f in fresh))
        document.undo()
        document.reuse(roots, parent, 11, 13)
        again = snapshot(document)
        check(f"{where}: nochmal verwendet, nichts neu", set(again) == set(before) and {i for i in before if again[i] != before[i]} == {parent}
              and [c[0] for c in again[parent][1]["children"]][-len(roots):] == [r[0] for r in roots])
        document.undo()
        check(f"{where}: rueckgaengig", document.files == files)
        seen = copying.preview(document, plan, 3, True)
        made = document.series(plan, parent, 3, 5, -2, True)
        now = snapshot(document)
        check(f"{where}: Reihe, nur Neues", {i for i in before if now[i] != before[i]} == {parent}
              and len(now) == len(before) + 3 * len(plan.new) and len(document.undo_steps) == 1)
        want = [(ids[r[0]],) if before[parent][0] == 4 else (ids[r[0]], r[1] + 5 * n, r[2] - 2 * n) for n, ids in enumerate(made, 1) for r in roots]
        check(f"{where}: Reihe, Lage", now[parent][1]["children"] == [*before[parent][1]["children"], *want])
        check(f"{where}: Reihe, Vorschau stimmt", [row.split(" mit ")[0] for row in seen] == [document.name(ids[roots[0][0]]) for ids in made])
        fixed = [i for i in document.names.values()]
        check(f"{where}: Reihe, Namen eindeutig", sum(fixed.count(document.name(i)) for ids in made for i in ids.values()) == 3 * len(plan.new))
        check(f"{where}: Reihe, keine Reste", dangling(document) <= loose)
        document.undo()
        check(f"{where}: Reihe rueckgaengig", document.files == files)


def groups(jvp: Path, part: int):
    """Gruppieren und Aufloesen: Auf der Maske bleibt alles an seiner Stelle, zurueck kommt der alte Pool."""
    document, name = Document(jvp), jvp.parts[-3]
    files, before, loose, count = document.files, snapshot(document), dangling(document), Counter()
    pictures = {}

    def picture(oid):
        renderer = document.renderer(True)
        return renderer.draw(oid, renderer.size(document.objects[oid])).tobytes()

    chosen = []
    for parent, obj in list(document.objects.items()):
        kids = obj.values.get("children") or []
        if obj.type not in PLACED or not kids or not accepts(document, parent, KINDS["CGroup"]) or count[obj.type] >= 3:
            continue
        count[obj.type] += 1
        if obj.type != 44:
            chosen.append((parent, kids))
            continue
        try:
            document.group([(parent, 0)])
            check(f"{name}: Animation gruppiert", False)
        except EditError:
            check(f"{name}: unveraendert", document.files == files)
    for parent, kids in chosen[part::2 * PARTS]:
        spans = {(0, 1), (len(kids) - 1, len(kids)), (0, len(kids)), (len(kids) // 3, len(kids) // 3 + 3)}
        for first, last in sorted(spans):
            slots = range(first, min(last, len(kids)))
            where = f"{name}: {document.name(parent)} {list(slots)}"
            pictures.setdefault(parent, picture(parent))
            try:
                box = document.group([(parent, slot) for slot in slots])
            except EditError as err:
                check(f"{where}: {err}", "keine Größe" in str(err) or "nicht erlaubt" in str(err))
                continue
            tried["Gruppieren", document.sources[parent].cls] += 1
            now = snapshot(document)
            check(f"{where}: nur Elternobjekt und Container", {i for i in now if now[i] != before.get(i)} == {parent, box})
            _, x, y = now[parent][1]["children"][first]
            check(f"{where}: Container an der Stelle", now[parent][1]["children"] == [*kids[:first], (box, x, y), *kids[slots[-1] + 1:]])
            check(f"{where}: Lage bleibt", [(c, a + x, b + y) for c, a, b in now[box][1]["children"]] == [kids[s] for s in slots])
            check(f"{where}: Bild bleibt", picture(parent) == pictures[parent])
            check(f"{where}: keine Reste", dangling(document) <= loose)
            check(f"{where}: normgerecht", not [f for f in document.findings if f.level == "error" and f.object_id == box])
            document.ungroup(parent, first)
            check(f"{where}: aufgeloest wie vorher", snapshot(document) == before and picture(parent) == pictures[parent])
            check(f"{where}: keine Reste nach dem Aufloesen", dangling(document) <= loose)
            document.undo()
            document.undo()
            check(f"{where}: rueckgaengig", document.files == files)
        if len(kids) > 3:  # nicht nebeneinander: der Container kommt an die Stelle des vordersten
            box = None
            try:
                box = document.group([(parent, 0), (parent, 2)])
            except EditError:
                pass
            if box is not None:
                check(f"{name}: {document.name(parent)} 0 und 2", [c[0] for c in document.objects[parent]["children"]]
                      == [kids[1][0], box, *(c[0] for c in kids[3:])])
                document.undo()
    if part:
        return
    for oid, obj in document.objects.items():  # Bestehende Container
        for slot, (child, *_) in enumerate(obj.values.get("children", ()) if obj.type in PLACED else ()):
            if before.get(child, (0,))[0] != 3 or count["auf", child]:
                continue
            count["auf", child] += 1
            users = document.users[child]
            must = document.objects[child]["hidden"] or len(users) != 1 or not document.objects[child]["children"] or document.sources[child].events
            try:
                document.ungroup(oid, slot)
                check(f"{name}: {document.name(oid)}/{child} haette abgelehnt werden muessen", not must)
                check(f"{name}: {child} ist weg", child not in document.objects and dangling(document) <= loose)
                document.undo()
            except EditError as err:
                check(f"{name}: {child} zu Unrecht abgelehnt: {err}", must)
            check(f"{name}: unveraendert", document.files == files)


def new_ids(document, before: dict, known: set[int]) -> bool:
    """Keine neue ID darf in den Ordnern des Objektbaums stehen."""
    pool = document.files[document.path.with_suffix(".jop")]
    ids = {int(m[1]) for m in re.finditer(rb'<Object (?=[^>]*Class=)[^>]*JVS-ID="(\d+)"', pool)}
    old = {int(m[1]) for m in re.finditer(rb'<Object (?=[^>]*Class=)[^>]*JVS-ID="(\d+)"', before[document.path.with_suffix(".jop")])}
    return not (ids - old) & known


def dangling(document):
    """Verweise in .jop und .jvi auf Objekte, die es nicht gibt. Das darf nie entstehen."""
    pool = document.files[document.path.with_suffix(".jop")]
    known = {m[1] for m in re.finditer(rb'<Object (?=[^>]*Class=)[^>]*JVS-ID="(\d+)"', pool)}
    return {m[1] for data in document.files.values() for m in re.finditer(rb'<Object JVS-ID="(\d+)"\s*/>', data)} - known


def parents_for(document, kind):
    """Je Objekttyp ein Elternobjekt, das so ein Kind haben darf."""
    seen = {}
    for oid, obj in document.objects.items():
        if (obj.type in PLACED or obj.type == 4) and obj.type not in seen and accepts(document, oid, kind):
            seen[obj.type] = oid
    return list(seen.values())


PARTS = 4  # auf mehrere Prozesse verteilt, sonst dauern die grossen Projekte zu lange


def objects_project(jvp: Path, part: int):
    """Anlegen, Verweise setzen, umbenennen, loeschen: Es aendert sich nur, was soll."""
    document, name = Document(jvp), jvp.parts[-3]
    files, before, loose = document.files, snapshot(document), dangling(document)
    serious = {f.text for f in document.findings if f.level == "error"}
    for key, kind in list(KINDS.items())[part::PARTS]:
        if SINCE.get(kind.type, 2) > document.vt:
            try:
                document.insert(key)
                check(f"{name}: {key} gibt es bei VT{document.vt} nicht", False)
            except EditError:
                check(f"{name}: unveraendert", document.files == files)
            continue
        for parent in (parents_for(document, kind) if key in DRAWN or key == "CSoftKey" else [None]):
            where = f"{name}: {key} in {document.name(parent) if parent is not None else '-'}"
            tried[key, "anlegen"] += 1
            oid = document.insert(key, parent, 12, 7)
            now = snapshot(document)
            check(f"{where}: Typ und ID", now[oid][0] == kind.type and oid not in before)
            check(f"{where}: sonst nur das Elternobjekt anders", {i for i in before if now[i] != before[i]} == ({parent} - {None}))
            if parent is not None:
                old, new = before[parent][1]["children"], now[parent][1]["children"]
                check(f"{where}: als letztes Kind", new == [*old, (oid, 12, 7) if document.objects[parent].type != 4 else (oid,)])
            fresh = [f.text for f in document.findings if f.level == "error" and f.text not in serious]
            # ein Text im Working Set darf je nach Projekt zu viel sein, ein Objekt selbst nie falsch
            check(f"{where}: normgerecht {fresh[:2]}", not fresh)
            for field in references(document, oid):
                other = [title for raw, title in field.choices if title != document.reference(oid, field)]
                for title in (other[-1:] + other[:1]):
                    state = snapshot(document)
                    document.change(oid, field, title)
                    after = snapshot(document)
                    check(f"{where}: {field.label} = {title}", document.reference(oid, field) == title
                          and {i for i in after if after[i] != state[i]} == {oid})
                    document.undo()
            document.change(oid, NAME, "Neuer_Name_1")
            check(f"{where}: umbenannt", document.name(oid) == "Neuer_Name_1" and snapshot(document) == now)
            document.undo()
            added = [i for i in now if i not in before]
            if parent is not None:
                dead = document.remove([(parent, len(document.sources[parent].children) - 1)])
            else:
                dead = document.remove(oid=oid)
            check(f"{where}: geloescht", dead == [oid])
            for extra in added:  # Schrift oder Linienart, die es im Projekt noch nicht gab
                if extra != oid:
                    document.remove(oid=extra)
            same = [p.name for p in files if files[p] != document.files[p]]
            check(f"{where}: Dateien wieder wie vorher {same}", snapshot(document) == before and (not same or name in LOOSE or len(added) > 1
                  or before.get(parent, (0, {}))[1].get("children") == [] or kind.type == 5))
            while document.undo_steps:
                document.undo()
    check(f"{name}: alles rueckgaengig", document.files == files)
    if part:
        return
    for oid in list(document.objects):  # Bestehendes loeschen, eins je Klasse und Zahl der Verwendungen
        src = document.sources[oid]
        if not src.children or document.objects[oid].type not in PLACED | {4} or src.cls == "CWorkingSet":
            continue
        slot = len(src.children) // 2
        child = document.objects[oid]["children"][slot][0]
        tried["Loeschen", document.sources[child].cls] += 1
        if tried["Loeschen", document.sources[child].cls] > 4:
            continue
        where = f"{name}: {document.name(child)} aus {document.name(oid)}"
        dead = document.remove([(oid, slot)])
        now = snapshot(document)
        check(f"{where}: fehlt genau", set(before) - set(now) == set(dead))
        left = [i for i in now if now[i] != before[i]]
        check(f"{where}: nur das Elternobjekt anders", left == [oid])
        check(f"{where}: Rest in alter Reihenfolge", now[oid][1]["children"] == [c for i, c in enumerate(before[oid][1]["children"]) if i != slot])
        check(f"{where}: keine Reste im Projekt", dangling(document) <= loose)
        missing = [f.text for f in document.findings if "fehlt" in f.text and f.text not in serious]
        check(f"{where}: kein Verweis ins Leere {missing[:2]}", not missing)
        document.undo()
    root = next(i for i, o in document.objects.items() if o.type == 0)
    if document.vt >= 4:  # ein Container hebt die Regeln des Working Sets nicht auf
        box = document.insert("CGroup", root)
        check(f"{name}: keine Taste im Container des Working Sets", not accepts(document, box, KINDS["CButton"])
              and accepts(document, box, KINDS["COutputText"]))
        document.undo()
        pointer, box = document.insert("CPointer", root), document.insert("CGroup")
        document.change(pointer, references(document, pointer)[0], document.name(box))
        check(f"{name}: auch nicht ueber einen Zeiger", not accepts(document, box, KINDS["CButton"])
              and accepts(document, box, KINDS["COutputText"]))
        while document.undo_steps:
            document.undo()
    for oid, src in document.sources.items():
        if document.users.get(oid) and src.cls in ("CFontStyle", "CNumberVariable", "CImage"):
            try:
                document.remove(oid=oid)
                check(f"{name}: {src.name} wird verwendet und haette bleiben muessen", False)
            except EditError:
                check(f"{name}: unveraendert", document.files == files)
            break


def macro_rows(document, oid, what):
    return [row for row in document.rows(oid) if row.field and row.field.part and row.field.part[0] == what]


def other_value(row):
    """Ein anderer erlaubter Wert, None wenn es keinen gibt."""
    kind, field = row.field.kind, row.field
    if kind == "bool":
        return not row.value
    if kind in ("ref", "choice"):
        return next((text for _, text in reversed(field.choices) if text not in (row.value, "keine")), None)
    if kind == "color":
        return "12" if row.value != "12" else "13"
    if field.prop == "Points":
        return "(3,-4)(5,6)(7,8)"
    if kind == "text":
        return 'a<b>&"ä" 1'
    if kind == "float":
        return "2.5"
    if kind == "angle":
        return "90"
    return str(field.limits[1])


def fill_macro(document, oid, title):
    """Haengt einen Befehl an und gibt jedem Wert einen anderen. Liefert den letzten Befehl als Bytes."""
    document.change(oid, macro_rows(document, oid, "command")[-1].field, title)
    index = len(document.sources[oid].commands) - 1
    count = sum(row.field.part[1] == index for row in macro_rows(document, oid, "param"))
    for number in range(count):  # neu lesen, die Auswahl haengt von den Werten davor ab
        row = [row for row in macro_rows(document, oid, "param") if row.field.part[1] == index][number]
        value = other_value(row)
        if value is not None:
            document.change(oid, row.field, value)
            now = [r for r in macro_rows(document, oid, "param") if r.field.part[1] == index][number].value
            check(f"{title}/{row.name}: {value!r} kommt zurueck, da ist {now!r}", now == value)
            tried["CMacro", f"{title}.{row.field.prop}"] += 1
    return [data for data, _ in split_commands(document.objects[oid]["data"])][index]


def attributes_project(jvp: Path, part: int):
    """"Attribut aendern": jedes Attribut jeder Klasse mit dem jetzigen und einem anderen Wert, immer ohne Fehler."""
    document, name, seen = Document(jvp), jvp.parts[-3], set()
    files, errors = document.files, {f.text for f in document.findings if f.level == "error"}
    macro = document.insert("CMacro")
    document.change(macro, macro_rows(document, macro, "command")[-1].field, "Attribut ändern")

    def row(prop):
        return next(r for r in macro_rows(document, macro, "param") if r.field.prop == prop)

    kinds = sorted({document.objects[int(raw)].type for raw, _ in row("Object ID").field.choices})[part::PARTS]
    for raw, title in row("Object ID").field.choices:
        if document.objects[int(raw)].type not in kinds:
            continue
        document.change(macro, row("Object ID").field, title)
        oid = int.from_bytes(document.objects[macro]["data"][1:3], "little")
        kind = document.objects[oid].type
        if kind in seen:
            continue
        seen.add(kind)
        offered = row("Attribute ID").field.choices
        check(f"{name}: {title}, alle Attribute", [int(raw) for raw, _ in offered] == [n for n, _ in attributes.writable(kind, document.vt)] and offered)
        check(f"{name}: {title}, Namen eindeutig {offered}", len({text for _, text in offered}) == len(offered) and all(re.search("[A-ZÄÖÜ]", t) for _, t in offered))
        for raw, text in offered:
            where, key = f"{name}: {title}, {text}", attributes.key_of(kind, int(raw))
            if row("Attribute ID").value != text:
                document.change(macro, row("Attribute ID").field, text)
            tried[document.sources[oid].cls, f"Attribut {key}"] += 1
            data = document.objects[macro]["data"]
            now = attributes.decode(kind, key, int.from_bytes(data[4:8], "little"))
            if not key.startswith("name_"):
                check(f"{where}: beginnt mit dem jetzigen Wert, {now}", data[:4] == bytes([175, *oid.to_bytes(2, "little"), int(raw)]) and abs(now - document.objects[oid][key]) < 1e-6)
            field, value = row("New Value").field, row("New Value").value
            if field.kind == "ref" and value != "keine" and now != 65535:
                check(f"{where}: Verwendung", any(user == macro for user, _ in document.users[now]))
            other = {"bool": not value, "color": "100", "angle": "90", "float": "0.25", "int": str(int(field.limits[1]))}.get(field.kind)
            if field.kind in ("ref", "choice"):
                other = next((text for _, text in reversed(field.choices) if text != value), None)
            if other is not None and other != value:
                document.change(macro, field, other)
                check(f"{where}: {other!r} kommt zurueck, da ist {row('New Value').value!r}", row("New Value").value == other)
            fresh = {f.text for f in document.findings if f.level == "error"} - errors
            # Objekte, die sich mit dem neuen Wert gegenseitig enthielten, sieht der Validator im Pool nicht
            check(f"{where}: ohne Fehler {list(fresh)[:2]}", not fresh)
        for bad in ("abc", "-1", "4294967296", ""):
            before = document.files
            if row("New Value").field.kind == "int":
                try:
                    document.change(macro, row("New Value").field, bad)
                    check(f"{name}: {title}: {bad!r} haette abgelehnt werden muessen", False)
                except EditError:
                    check(f"{name}: {title}: abgelehnt, unveraendert", document.files == before)
    while document.undo_steps:
        document.undo()
    check(f"{name}: rueckgaengig", document.files == files)


def macros_project(jvp: Path, part: int):
    document, name = Document(jvp), jvp.parts[-3]
    files, before = document.files, snapshot(document)
    errors = {f.text for f in document.findings if f.level == "error"}
    macro = document.insert("CMacro")
    check(f"{name}: nur das Makro neu", {i for i, v in snapshot(document).items() if v != before.get(i)} == {macro} and macro <= 255)
    done = []
    for title, (command, sub) in macros.available(document).items() if part == 0 else ():
        if command == 190 and not any(o.type == 28 and i != macro for i, o in document.objects.items()):
            try:
                fill_macro(document, macro, title)
                check(f"{name}: {title} ohne anderes Makro", False)
            except EditError:
                pass
            continue
        done.append(fill_macro(document, macro, title))
        check(f"{name}: {title}", done[-1][0] == command and (command != 184 or done[-1][3] == sub))
    check(f"{name}: alle Befehle in Reihe", document.objects[macro]["data"] == b"".join(done))
    for value, order in () if part else ((macros.UP, lambda c: [*c[:1], c[2], c[1], *c[3:]]), (macros.DOWN, lambda c: [*c[:2], c[3], c[2], *c[4:]]),
                         (macros.REMOVE, lambda c: [*c[:2], *c[3:]])):
        document.change(macro, macro_rows(document, macro, "command")[2].field, value)
        done = order(done)
        check(f"{name}: {value}", document.objects[macro]["data"] == b"".join(done))
    if done:
        first = macro_rows(document, macro, "command")[0]
        check(f"{name}: erster Befehl kann nicht hoeher", macros.UP not in [text for _, text in first.field.choices])
    for _ in range(len(done)):
        document.change(macro, macro_rows(document, macro, "command")[0].field, macros.REMOVE)
    check(f"{name}: wieder leer", not document.objects[macro]["data"])
    chosen = {}
    for oid, obj in document.objects.items():
        if EVENTS.get(obj.type):
            chosen.setdefault(obj.type, (oid, obj))
    for oid, obj in list(chosen.values())[part::PARTS]:
        start, had = document.files, snapshot(document)
        for event in (e for e in EVENTS[obj.type] if e not in macros.NOT_OFFERED):
            def rows():
                return [row for row in macro_rows(document, oid, "event") if row.field.part[1] == event]

            old = macros_of(document.objects[oid])
            document.change(oid, rows()[-1].field, document.name(macro))
            check(f"{name}: {obj.type_name} Ereignis {event}", Counter(macros_of(document.objects[oid])) == Counter([*old, (event, macro)]))
            document.change(oid, rows()[-1].field, macros.NEW_MACRO)
            made = document.made
            check(f"{name}: {obj.type_name} Ereignis {event} zweites", [m for e, m in macros_of(document.objects[oid]) if e == event][-2:] == [macro, made])
            document.change(oid, rows()[-3].field, macros.NO_MACRO)
            check(f"{name}: {obj.type_name} Ereignis {event} eins weg", Counter(macros_of(document.objects[oid])) == Counter([*old, (event, made)]))
            check(f"{name}: nur dieses Objekt", {i for i, v in snapshot(document).items() if v != had.get(i)} <= {oid, made})
            tried[document.sources[oid].cls, f"Ereignis {event}"] += 1
            document.change(oid, rows()[-2].field, document.name(macro))  # bleibt, damit am Ende alle Ereignisse belegt sind
            document.remove(oid=made)
        fresh = {f.text for f in document.findings if f.level == "error"} - errors
        check(f"{name}: {obj.type_name} ohne neue Fehler {list(fresh)[:2]}", not fresh)
        for row in reversed(macro_rows(document, oid, "event")):
            if row.value != macros.NO_MACRO:
                document.change(oid, row.field, macros.NO_MACRO)
        check(f"{name}: {obj.type_name} ohne Makros", not document.objects[oid]["macros"])
        while document.files != start:
            document.undo()
    while document.undo_steps:
        document.undo()
    check(f"{name}: rueckgaengig", document.files == files and snapshot(document) == before)


def every_attribute(document):
    """Ein Makro, das jedes Attribut jeder Klasse auf einen anderen Wert setzt."""
    macro, index, seen = document.insert("CMacro"), 0, set()

    def row(prop):
        return next(r for r in macro_rows(document, macro, "param") if r.field.part[1] == index and r.field.prop == prop)

    for oid in list(document.objects):
        kind = document.objects[oid].type
        if kind in seen or kind not in macros.COMMAND_TABLE[175, -1].params[0].objects:
            continue
        seen.add(kind)
        for number, key in attributes.writable(kind, document.vt):
            document.change(macro, macro_rows(document, macro, "command")[-1].field, "Attribut ändern")
            title = next(text for raw, text in row("Object ID").field.choices if raw == str(oid))
            document.change(macro, row("Object ID").field, title)
            document.change(macro, row("Attribute ID").field, dict(row("Attribute ID").field.choices)[str(number)])
            value = "-7" if attributes.code_of(kind, key) in "hi" else other_value(row("New Value"))
            if value is not None:
                document.change(macro, row("New Value").field, value)
            index += 1
    check(f"alle {index} Attribute im Pool", len(list(split_commands(document.objects[macro]["data"]))) == index > 20)


def save_macros(jvp: Path, target: Path) -> Path:
    """Kopie mit einem Makro je Befehl und Makros an jedem Ereignis jeder Klasse."""
    copy = target / f"{jvp.parts[-3]}_Makros" / jvp.parts[-2]
    shutil.copytree(jvp.parent, copy, ignore=shutil.ignore_patterns("Output"))
    document = Document(copy / jvp.name)
    many, sound, second = document.insert("CMacro"), document.insert("CMacro"), document.insert("CMacro")
    fill_macro(document, sound, "Signalton ausgeben")
    fill_macro(document, second, "Signalton ausgeben")
    for title, key in macros.available(document).items():
        params = {p.name: "-1" for p in macros.COMMAND_TABLE[key].params}
        if any(p.kind == "ref" and not p.empty and not callable(p.objects) and not macros._targets(document, p, params, 0)
               for p in macros.COMMAND_TABLE[key].params) or title == "Listeneintrag ändern" and not any(o.type in (10, 37, 41) for o in document.pool):
            continue  # ohne passendes Objekt laesst er sich nicht vollstaendig fuellen
        macro = document.insert("CMacro")
        fill_macro(document, macro, title)
        if title == "Endpunkt einer Linie ändern":
            check("Richtung 1 im Pool", document.objects[macro]["data"][7] == 1)
        fill_macro(document, many, title)
    every_attribute(document)
    seen = set()
    for oid, obj in list(document.objects.items()):
        if obj.type not in seen and not document.sources[oid].events:
            seen.add(obj.type)
            for event in (e for e in EVENTS.get(obj.type, ()) if e not in macros.NOT_OFFERED):
                for macro in (sound, second):
                    field = [row.field for row in macro_rows(document, oid, "event") if row.field.part[1] == event][-1]
                    document.change(oid, field, document.name(macro))
                check(f"zwei Makros an Ereignis {event}", [m for e, m in document.sources[oid].events if e == event] == [sound, second])
    print("   unser Validator:", [f.text for f in document.findings if f.level == "error"] or "keine Fehler", failed or "")
    document.save()
    return document.path


def masks_project(jvp: Path):
    """Masken anlegen, kopieren, zuordnen, umbenennen, loeschen, dazu Speichern mit neuen und wegfallenden Dateien."""
    folder = Path(tempfile.mkdtemp()) / jvp.parent.name
    shutil.copytree(jvp.parent, folder, ignore=shutil.ignore_patterns("Output", "obj"))
    document, name = Document(folder / jvp.name), jvp.parts[-3]
    files, before, loose = document.files, snapshot(document), dangling(document)
    errors = {f.text for f in document.findings if f.level == "error"}
    start = next(o["active_mask"] for o in document.pool if o.type == 0)
    root = next(i for i, o in document.objects.items() if o.type == 0)
    made = {}
    for key, (title, kind, _) in masks.KINDS.items():
        if SINCE.get(kind, 2) > document.vt:
            continue
        had = snapshot(document)
        made[key] = oid = document.insert(key)
        now = snapshot(document)
        own = {i for i in now if i not in had} if key in ("CWindowMask", "CKeyGroup") else set()  # ein Text als Name, eine Taste
        check(f"{name}: {title} neu", {i for i in now if now[i] != had.get(i)} == {oid, *own} and now[oid][0] == kind
              and len(now[oid][1]["children"]) == (key == "CKeyGroup"))
        check(f"{name}: {title} normgerecht", not {f.text for f in document.findings if f.level == "error" and f.object_id == oid} - errors)
        tried[key, "anlegen"] += 1
    for key in ("CDataMask", "CAlarmMask"):
        document.change(made[key], references(document, made[key])[0], document.name(made["CSoftKeyMask"]))
        check(f"{name}: Soft Key Mask zugeordnet", document.objects[made[key]]["soft_key_mask"] == made["CSoftKeyMask"])
    document.change(root, references(document, root)[0], document.name(made["CDataMask"]))
    page = document.sources[made["CDataMask"]].props["Model.Path"].encode()
    check(f"{name}: Startmaske an beiden Stellen", document.objects[root]["active_mask"] == made["CDataMask"] and b'StartPage="' + page + b'"' in document.files[document.path])
    document.change(made["CDataMask"], NAME, "Andere_Maske")
    check(f"{name}: umbenannt", document.name(made["CDataMask"]) == "Andere_Maske")
    for oid in (made["CDataMask"], made["CSoftKeyMask"], root):
        state = document.files
        try:
            document.remove(oid=oid)
            check(f"{name}: {document.name(oid)} haette bleiben muessen", False)
        except EditError:
            check(f"{name}: unveraendert", document.files == state)
    document.save()
    again = Document(document.path)
    check(f"{name}: gespeichert und neu geladen", again.pool == document.pool and not document.dirty and set(again.files) == set(document.files))
    while document.undo_steps:
        document.undo()
    check(f"{name}: rueckgaengig nach dem Speichern", document.files == files and document.dirty)
    document.save()
    check(f"{name}: wieder der alte Stand", snapshot(Document(document.path)) == before and all(p.read_bytes() == d for p, d in files.items()))
    seen = set()
    for oid, src in list(document.sources.items()):
        if src.cls not in masks.KINDS or src.cls in seen and oid != start:
            continue
        seen.add(src.cls)
        plan = copying.plan(document, [(oid, 0, 0)])
        ids = document.paste(plan)
        now, twin = snapshot(document), ids[oid]
        check(f"{name}: Kopie von {src.name}, sonst nichts anders", {i for i in now if now[i] != before.get(i)} == set(ids.values()))
        old, new = before[oid][1], now[twin][1]
        check(f"{name}: Kopie von {src.name}, Inhalt", [(ids.get(c[0], c[0]), *c[1:]) for c in old["children"]] == new["children"]
              and {k: v for k, v in old.items() if k not in ("children", "macros")} == {k: v for k, v in new.items() if k not in ("children", "macros")})
        renderer = document.renderer(True)
        both = {c[0] for c in new["children"]} & {c[0] for c in old["children"]}
        check(f"{name}: Kopie von {src.name}, nichts gemeinsam ausser Geteiltem", all(document.objects[i].type in copying.SHARED for i in both))
        if document.objects[oid].type in (1, 2):
            check(f"{name}: Kopie von {src.name}, Zeichenflaeche", renderer.draw(oid).size == renderer.draw(twin).size)
        check(f"{name}: Kopie von {src.name}, keine Reste", dangling(document) <= loose)
        tried[src.cls, "kopieren"] += 1
        users = {i: list(document.users.get(i, ())) for i in ids.values()}
        dead = document.remove(oid=twin)
        rest = set(ids.values()) - set(dead)
        now = snapshot(document)

        def allowed(i):  # kein Inhalt: Variablen, Makros, Geteiltes, Ziele von Makros und Zeigern samt deren Inhalt
            return (document.objects[i].type in {21, 22, 28} | set(copying.SHARED)
                    or any(word != "Kind" or user in rest for user, word in users[i]))

        check(f"{name}: Kopie von {src.name} geloescht", all(allowed(i) for i in rest)
              and {i for i in now if now[i] != before.get(i)} == rest and dangling(document) <= loose)
        check(f"{name}: Maskendatei draussen", len([p for p in document.files if p.suffix == ".jvi"]) == len([p for p in files if p.suffix == ".jvi"]))
        while document.undo_steps:
            document.undo()
        check(f"{name}: rueckgaengig", document.files == files)
    spare = folder / "DataMask_neu.jvi"
    spare.write_bytes(b"fremd")
    check(f"{name}: fremde Datei bleibt", masks.new_file(document, dict(files), "DataMask_neu", b"x") == "DataMask_neu_2.jvi" and spare.read_bytes() == b"fremd")
    shutil.rmtree(folder.parent)


def zoom_project(jvp: Path):
    """Zoom auf 100 %: vorhandener und selbst hineingesetzter, der Pool bleibt gleich."""
    document, name = Document(jvp), jvp.parts[-3]
    files, pool, jop = dict(document.files), document.pool, jvp.with_suffix(".jop")
    wrong = re.compile(rb'"Transform">\s*<Value>\s*\((?!1\.0+\)\(0\.0+\)\([^)]*\)\(0\.0+\)\(1\.0+\))')
    had = len(wrong.findall(files[jop]))
    count = len(document.reset_zoom())
    check(f"{name}: {had} mit Zoom, {count} geaendert", count >= had and document.pool == pool and not wrong.findall(document.files[jop]))
    check(f"{name}: danach nichts mehr zu tun", not document.reset_zoom())
    if count:
        document.undo()
    check(f"{name}: rueckgaengig", document.files == files)
    one = b'<Value>(1.0000000000000000)(0.0000000000000000)'
    for path in files:  # wie nach dem Ziehen mit der Maus: jede Lage mit Faktor, Groessen knapp daneben
        data = re.sub(rb'(<Property Name="Transform">\s*)' + re.escape(one) + rb'(\([^)]*\)\(0\.0+\))\(1\.0+\)',
                      rb"\1<Value>(1.3370000123977661)(0.0000000000000000)\2(0.7500000000000000)", files[path])
        # Linien- und Schriftarten haben eine Strichbreite, daran zieht niemand
        document.files[path] = re.sub(rb'<Object Class="C(?:Line|Font)Style".*?</Object>|(<Property Name="(?:Width|Height)">\s*<Value>)(\d+)(</Value>)',
                                      lambda m: m[1] + b"%d.999991" % (int(m[2]) - 1) + m[3] if path == jop and m[2] and int(m[2]) else m[0], data, flags=re.S)
    document._rebuild()
    check(f"{name}: Pool trotz Zoom gleich", document.pool == pool)
    count = len(document.reset_zoom())
    left = [p.name for p, d in document.files.items() if wrong.findall(d) or b".999991" in d]
    check(f"{name}: {count} bereinigt, Rest {left}", count and not left and document.pool == pool)
    tried["alle", "Zoom"] += count


def save_zoom(jvp: Path, target: Path) -> Path:
    copy = target / f"{jvp.parts[-3]}_Zoom" / jvp.parts[-2]
    shutil.copytree(jvp.parent, copy, ignore=shutil.ignore_patterns("Output"))
    document = Document(copy / jvp.name)
    print("   auf 100 %:", ", ".join(document.name(i) for i in document.reset_zoom()))
    document.save()
    return document.path


def sample_images() -> dict:
    """Farbverlauf, Zeichen mit durchsichtigem Rand, Schwarzweiss, einzelner Pixel."""
    from PIL import Image, ImageDraw
    photo = Image.merge("RGB", (Image.linear_gradient("L"), Image.radial_gradient("L"), Image.linear_gradient("L").rotate(90))).convert("RGBA")
    sign = Image.new("RGBA", (90, 61))
    draw = ImageDraw.Draw(sign)
    draw.ellipse((5, 5, 84, 55), fill=(255, 0, 255, 255), outline=(0, 90, 20, 255), width=6)
    draw.rectangle((30, 20, 60, 40), fill=(250, 240, 20, 255))
    lines = Image.new("RGBA", (33, 17), "white")
    ImageDraw.Draw(lines).line((0, 0, 32, 16), fill="black", width=3)
    return {"Verlauf": photo, "Zeichen": sign, "Linie": lines, "Punkt": Image.new("RGBA", (1, 1), (200, 10, 10, 255))}


def pictures_project(jvp: Path):
    """Bilder einfuegen, ersetzen, loeschen und speichern."""
    folder = Path(tempfile.mkdtemp()) / jvp.parent.name
    shutil.copytree(jvp.parent, folder, ignore=shutil.ignore_patterns("Output", "obj"))
    document, name = Document(folder / jvp.name), jvp.parts[-3]
    files, before = document.files, snapshot(document)
    known = {p for p in folder.rglob("*") if p.is_file()}
    for title, image in sample_images().items():
        for bits, code in ((8, 2), (4, 1), (1, 0)):
            for parent in parents_for(document, pictures.KIND)[:3]:
                where = f"{name}: {title}, {bits} Bit in {document.name(parent)}"
                picture = pictures.prepare(image, "Mein Bild ä", min(image.width, 60), bits, pictures.has_holes(image))
                had = {f.text for f in document.findings if f.level == "error"}
                oid = document.insert_picture(picture, parent, 12, 7)
                obj, now = document.objects[oid], snapshot(document)
                check(f"{where}: Bild", obj.type == 20 and (obj["actual_width"], obj["actual_height"], obj["width"], obj["format"])
                      == (*picture.pixels, picture.width, code) and len(obj["data"]) == picture.size)
                check(f"{where}: sonst nur das Elternobjekt", {i for i in now if now[i] != before.get(i)} == {oid, parent})
                fresh = {f.text for f in document.findings if f.level == "error"} - had
                check(f"{where}: normgerecht {list(fresh)[:2]}", not fresh)
                check(f"{where}: durchsichtig", bool(obj["options"] & 1) == picture.transparent == (title == "Zeichen" and bits > 1))
                check(f"{where}: keine Farbwarnung", not [f.text for f in document.building if document.name(oid) in f.text])
                other = pictures.prepare(image, "Anderes", 9, 8, False)
                document.replace_picture(oid, other)
                check(f"{where}: ersetzt", document.objects[oid]["width"] == 9 and len(document.files) == len(files) + 1)
                document.remove([(parent, len(document.sources[parent].children) - 1)])
                check(f"{where}: geloescht", snapshot(document) == before and set(document.files) == set(files))
                while document.undo_steps:
                    document.undo()
                tried["CImage", "einfuegen"] += 1
    check(f"{name}: alles rueckgaengig, nichts geschrieben", document.files == files and {p for p in folder.rglob("*") if p.is_file()} == known)
    picture = pictures.prepare(sample_images()["Zeichen"], "Logos_icon", 40, 8, True)
    parent = parents_for(document, pictures.KIND)[0]
    one, two = document.insert_picture(picture, parent), document.insert_picture(picture, parent)
    document.save()
    again = Document(document.path)
    paths = {again.sources[i].props["Path"] for i in (one, two)}
    check(f"{name}: gespeichert, eigene Dateien", again.pool == document.pool and len(paths) == 2 and not document.dirty
          and len({p for p in folder.rglob("*.bmp")} - known) == 2 and all(p.is_file() for p in known))
    shutil.rmtree(folder.parent)


def transfers(jvp: Path):
    """Woraus kopiert wird: je Klasse ein kleines und ein grosses Objekt, dazu alle Masken bis 6."""
    origin, seen, count = Document(jvp), set(), Counter()
    for parent, obj in origin.objects.items():
        if obj.type in PLACED | {4}:
            for oid, *spot in obj["children"]:
                cls = origin.sources[oid].cls
                key = cls, len(copying.plan(origin, [(oid, 0, 0)]).new) > 5 if cls not in objects.MASKS else None
                if cls not in objects.MASKS and key not in seen:
                    seen.add(key)
                    yield origin, [(oid, *(spot or (0, 0)))]
    for oid, src in origin.sources.items():
        if src.cls in ("CDataMask", "CAlarmMask", "CSoftKeyMask") and count[src.cls] < 6:
            count[src.cls] += 1
            yield origin, [(oid, 0, 0)]


def transfer_project(jvp: Path, goal: Path):
    """In ein anderes Projekt kopieren: Dort aendert sich nichts Bestehendes, die Kopie gleicht dem Original und sieht so aus."""
    document, where_to = Document(goal), f"{jvp.parts[-3]} -> {goal.parts[-3]}"
    files, before, loose = document.files, snapshot(document), dangling(document)
    start = next(o["active_mask"] for o in document.pool if o.type == 0)
    here = Document(jvp)
    for oid, src in here.sources.items():
        if src.cls in ("CWindowMask", "CKeyGroup"):
            try:
                transfer.plan(here, document, [(oid, 0, 0)])
                check(f"{where_to}: {src.name} abgelehnt", False)
            except EditError:
                tried["Uebertragen: abgelehnt", src.cls] += 1
    for origin, roots in transfers(jvp):
        oid = roots[0][0]
        where, cls, source = f"{where_to}: {origin.name(oid)}", origin.sources[oid].cls, origin.files
        kind, parent = origin.objects[oid].type, None
        if cls not in masks.KINDS:
            parent = next((i for i, o in document.objects.items() if (o.type in PLACED or o.type == 4) and i not in (oid,)
                           and copying.fits(document, i, roots, origin)), None)
            if parent is None:
                tried["Uebertragen: kein Platz", cls] += 1
                continue
        plan = transfer.plan(origin, document, roots)
        try:
            ids = document.transfer(origin, plan, parent, 11, 13)
        except EditError as err:
            check(f"{where}: abgelehnt, obwohl das Ziel nicht aelter ist: {err}", document.vt < origin.vt)
            check(f"{where}: nach Ablehnung unveraendert", document.files == files and not document.undo_steps)
            tried["Uebertragen: abgelehnt", cls] += 1
            continue
        tried["Uebertragen", cls] += 1
        now, theirs = snapshot(document), snapshot(origin)
        made = {ids[i] for i in plan.new}
        check(f"{where}: sonst nur das Elternobjekt anders", {i for i in before if now[i] != before[i]} == ({parent} if parent is not None else set()))
        check(f"{where}: genau das Geplante neu", set(now) - set(before) == made and len(made) == len(plan.new))
        names = Counter(name.lower() for name in document.names.values())
        check(f"{where}: keine vorgemerkte ID", new_ids(document, files, document.reserved))
        check(f"{where}: Namen eindeutig", all(names[document.name(i).lower()] == 1 for i in made))
        check(f"{where}: keine Reste", dangling(document) <= loose)
        for old, new in ids.items():
            if theirs[old][0] == 0:
                continue
            a, b = theirs[old][1], now[new][1]
            for key in a:
                if old in plan.known and theirs[old][0] not in transfer.COMMON or key == "key_code":
                    continue
                if key == "data" and theirs[old][0] == 28:
                    want = Counter(ids.get(t) for t, _ in links(VTObject(old, 28, a), origin.objects) if t in ids)
                    check(f"{where}: Makro {document.name(new)}", Counter(t for t, _ in links(document.objects[new], document.objects)) == want
                          and len(a[key]) == len(b[key]))
                    continue
                if key in ("children", "items"):
                    good = [(ids.get(c[0], c[0]), *c[1:]) for c in a[key]] == list(b[key])
                elif key == "macros":
                    good = [(e, ids.get(m)) for e, m in macros_of(origin.objects[old])] == macros_of(document.objects[new])
                elif key in REFS.get(theirs[old][0], ()):
                    good = b[key] == ids.get(a[key], a[key])
                elif key in ("options", "options2", "style", "size", "justification") and min(origin.vt, document.vt) < 4 <= max(origin.vt, document.vt):
                    continue  # Bits, die es erst ab VT4 gibt
                else:
                    good = a[key] == b[key]
                check(f"{where}: {document.name(new)}.{key}: {a[key]!r:.40} wurde {b[key]!r:.40}", good)
        if kind != 4 and (min(origin.vt, document.vt) >= 4 or max(origin.vt, document.vt) < 4) and (kind not in (1, 2, 5) or origin.sizes == document.sizes) and not any("Farbtabellen" in note for note in plan.notes):
            one, two = origin.renderer(True).draw(oid), document.renderer(True).draw(ids[oid])
            check(f"{where}: sieht gleich aus", one.size == two.size and one.tobytes() == two.tobytes())
            tried["Uebertragen: Bild verglichen", cls] += 1
        if cls in masks.KINDS:
            size = document.sources[start].mask
            mine = document.sources[ids[oid]].mask
            check(f"{where}: Maskengroesse", cls == "CSoftKeyMask" or (origin.sizes == document.sizes or (mine["Width"], mine["Height"]) == tuple(map(str, document.sizes["mask"]))) or not size)
        again = transfer.plan(origin, document, roots)
        check(f"{where}: beim zweiten Mal nichts Gemeinsames neu", not [i for i in again.new if origin.objects[i].type in transfer.COMMON and i != oid])
        document.undo()
        document.redo_steps.clear()
        check(f"{where}: rueckgaengig", document.files == files and origin.files == source)
        if again.options:  # alles umgeschaltet
            document.redo_steps.clear()
            plan = transfer.plan(origin, document, roots)
            other_way = transfer.plan(origin, document, roots, {i: i not in plan.new for i in plan.options})
            try:
                document.transfer(origin, other_way, parent, 11, 13)
                check(f"{where}: umgeschaltet, keine Reste", dangling(document) <= loose)
                document.undo()
            except EditError as err:
                check(f"{where}: umgeschaltet abgelehnt: {err}", document.vt < origin.vt)
            check(f"{where}: umgeschaltet rueckgaengig", document.files == files)


def save_transfer(jvp: Path, target: Path, sources=()) -> Path:
    """Kopie, in die aus mehreren anderen Projekten Objekte und Masken kommen."""
    copy = target / f"{jvp.parts[-3]}_Fremd" / jvp.parts[-2]
    shutil.copytree(jvp.parent, copy, ignore=shutil.ignore_patterns("Output"))
    document, count = Document(copy / jvp.name), Counter()
    for name in sources or ("Workspace", "Workspace_VT6", "Workspace_VT5"):
        for source in sorted((PROJECTS / name).glob("*/*.jvp")) if name != jvp.parts[-3] else ():
            for origin, roots in transfers(source):
                parent = None
                if origin.sources[roots[0][0]].cls not in masks.KINDS:
                    parent = next((i for i, o in document.objects.items() if (o.type in PLACED or o.type == 4) and copying.fits(document, i, roots, origin)), None)
                    if parent is None:
                        continue
                try:
                    document.transfer(origin, transfer.plan(origin, document, roots), parent, 5, 5)
                    count["eingefuegt"] += 1
                except EditError as err:
                    count[str(err)[:110]] += 1
    print("  ", dict(count))
    while True:  # Befehle, deren Ziel nicht mitkam, muss der Benutzer ergaenzen oder entfernen
        gap = next(((oid, row[0]) for oid, obj in document.objects.items() if obj.type == 28
                    for at, row in enumerate(macros.command_rows(document, oid)) if row[2] == "fehlt noch"), None)
        if gap is None:
            break
        rows = macros.command_rows(document, gap[0])
        document.change(gap[0], next(row[0] for row in rows if row[0].part == ("command", gap[1].part[1])), macros.REMOVE)
    print("   unser Validator:", [f.text for f in document.findings if f.level == "error"] or "keine Fehler")
    document.save()
    check("gespeichert und neu geladen", Document(document.path).pool == document.pool)
    return document.path


def save_pictures(jvp: Path, target: Path) -> Path:
    """Kopie mit neuen und ersetzten Bildern in allen Farbtiefen."""
    copy = target / f"{jvp.parts[-3]}_Bilder" / jvp.parts[-2]
    shutil.copytree(jvp.parent, copy, ignore=shutil.ignore_patterns("Output"))
    document = Document(copy / jvp.name)
    for title, image in sample_images().items():
        for bits in (8, 4, 1):
            for parent in parents_for(document, pictures.KIND)[:2]:
                for width in (image.width, max(1, image.width // 3), image.width * 2):
                    made = document.insert_picture(pictures.prepare(image, title, width, bits, pictures.has_holes(image)), parent, 5, 5)
    document.replace_picture(made, pictures.prepare(sample_images()["Verlauf"], "Ersatz", 100))
    print("   unser Validator:", [f.text for f in document.findings if f.level == "error"] or "keine Fehler")
    document.save()
    return document.path


def save_masks(jvp: Path, target: Path) -> Path:
    """Kopie mit neuen, kopierten, umbenannten und geloeschten Masken."""
    copy = target / f"{jvp.parts[-3]}_Masken" / jvp.parts[-2]
    shutil.copytree(jvp.parent, copy, ignore=shutil.ignore_patterns("Output"))
    document = Document(copy / jvp.name)
    made = {key: document.insert(key) for key, kind in masks.KINDS.items() if SINCE.get(kind[1], 2) <= document.vt}
    document.insert("CSoftKey", made["CSoftKeyMask"])
    for key in ("CDataMask", "CAlarmMask"):
        document.insert("COutputText", made[key], 20, 30)
        document.change(made[key], references(document, made[key])[0], document.name(made["CSoftKeyMask"]))
    for oid, src in list(document.sources.items()):
        if src.cls in masks.KINDS:
            document.paste(copying.plan(document, [(oid, 0, 0)]))
    document.series(copying.plan(document, [(made["CDataMask"], 0, 0)]), None, 3)
    document.change(made["CDataMask"], NAME, "Umbenannte_Maske")
    root = next(i for i, o in document.objects.items() if o.type == 0)
    old = document.objects[root]["active_mask"]
    document.change(root, references(document, root)[0], "Umbenannte_Maske")
    if not document.users.get(old):
        document.remove(oid=old)
    print("   unser Validator:", [f.text for f in document.findings if f.level == "error"] or "keine Fehler")
    document.save()
    return document.path


def save_objects(jvp: Path, target: Path) -> Path:
    """Kopie mit neuen, umbenannten und geloeschten Objekten."""
    copy = target / f"{jvp.parts[-3]}_Objekte" / jvp.parts[-2]
    shutil.copytree(jvp.parent, copy, ignore=shutil.ignore_patterns("Output"))
    document = Document(copy / jvp.name)
    for oid in [i for i, o in document.objects.items() if o.type in (1, 3, 4)][:6]:  # erst loeschen, dann anlegen
        if oid in document.objects and len(document.sources[oid].children) > 2:
            document.remove([(oid, 1)])
    made = {}
    for key, kind in KINDS.items():
        if SINCE.get(kind.type, 2) > document.vt:
            continue
        for parent in (parents_for(document, kind) if key in DRAWN or key == "CSoftKey" else [None]):
            made[key] = document.insert(key, parent, 12, 7)
    for key, field in (("COutputNumber", "variable"), ("COutputText", "variable"), ("CRectangle", "fill"), ("Bargraph", "variable"),
                       ("Bargraph", "target_variable"), ("CArc", "target_variable"), ("CMeter", "variable"), ("CPolygon", "fill"),
                       ("CInputNumber", "variable"), ("COutputText", "font"), ("CPointer", "target")):
        found = next(f for f in references(document, made[key]) if f.key == field)
        want = {"target": "COutputText", "font": "CFontStyle", "fill": "CFillStyle"}.get(
            field, "CStringVariable" if "Text" in key else "CNumberVariable")
        document.change(made[key], found, dict(found.choices)[str(made[want])])
    document.change(made["CRectangle"], NAME, "Neues_Rechteck")
    todo = {}  # je Klasse und Eltern ein Kind kopieren, dazu ganze Gruppen
    for parent, obj in document.objects.items():
        for child in obj["children"] if obj.type in PLACED | {4} else ():
            if child[0] in document.sources and document.sources[child[0]].cls not in objects.MASKS:
                todo.setdefault((document.sources[child[0]].cls, obj.type), (parent, [(child[0], *(child[1:] or (0, 0)))]))
    for parent, roots in todo.values():
        document.paste(copying.plan(document, roots), parent, 5, 5)
        document.reuse(roots, parent, 9, 9)
        document.series(copying.plan(document, roots), parent, 2, 3, 3, True)
    for parent in parents_for(document, KINDS["CGroup"]):
        if document.objects[parent].type != 44 and len(document.objects[parent]["children"]) > 4:
            document.group([(parent, 1), (parent, 2), (parent, 3)])  # bleibt gruppiert
            document.group([(parent, 0), (parent, 1)])
            document.ungroup(parent, 0)
    print("   unser Validator:", [f.text for f in document.findings if f.level == "error"] or "keine Fehler")
    document.save()
    return document.path


def save_copy(jvp: Path, target: Path):
    """Alle Aenderungen auf einmal, gespeichert und wieder geladen."""
    folder = target / jvp.parts[-3] / jvp.parent.name
    shutil.copytree(jvp.parent, folder, ignore=shutil.ignore_patterns("Output", "obj"))
    (folder / "Output").mkdir()
    document, seen = Document(folder / jvp.name), set()
    for oid in list(document.objects):
        for field in document.fields(oid):
            key = (document.sources[oid].cls, "Bargraph.Type" in document.sources[oid].props, field.prop, field.key)
            if key not in seen:
                seen.add(key)
                value, _ = other(field, current(field, document.sources[oid], document.objects[oid]), document.objects[oid].type)
                document.change(oid, field, value)
    pointer = next((i for i, s in document.sources.items() if s.cls == "CAuxPointer" and s.children), None)
    if pointer is not None:  # der erste bekommt ein anderes Ziel, der letzte keines
        target = references(document, pointer)[0]
        document.change(pointer, target, next(text for raw, text in reversed(target.choices) if text != document.reference(pointer, target)))
        last = [i for i, s in document.sources.items() if s.cls == "CAuxPointer"][-1]
        document.change(last, references(document, last)[0], objects.NONE)
    for parent, slot in list(moves(document)):
        _, x, y = document.objects[parent]["children"][slot]
        document.move([(parent, slot, x + 7, y - 3)])
    check(f"{jvp.parts[-3]}: ungespeichert", document.dirty)
    document.save()
    again = Document(folder / jvp.name)
    check(f"{jvp.parts[-3]}: gespeichert und neu geladen", again.pool == document.pool and not document.dirty)
    check(f"{jvp.parts[-3]}: keine Reste", not list(folder.glob("*poolmaker-neu")))
    return folder / jvp.name


def refused():
    """Falsche Eingaben, fremde Aenderung auf der Platte, Rueckgaengig nach dem Speichern."""
    temp = Path(tempfile.mkdtemp())
    jvp = save_copy(PROJECTS / "Workspace" / "DefaultPool" / "DefaultPool.jvp", temp)
    document = Document(jvp)

    def field(oid, prop):
        return next(f for f in document.fields(oid) if f.prop == prop)

    button = next(i for i, s in document.sources.items() if s.cls == "CButton")
    text = next(i for i, s in document.sources.items() if s.cls == "COutputText" and any(f.kind == "text" for f in document.fields(i)))
    number = next(i for i, s in document.sources.items() if s.cls == "COutputNumber")
    start = dict(document.files)
    for oid, prop, value in ((button, "Width", "65536"), (button, "Width", "-1"), (button, "Width", "abc"), (button, "Width", ""),
                             (button, "KeyCode", "256"), (button, "BackColor", "256"), (text, "Text", "Preis 5 €"), (text, "Text", "falsch \\x"),
                             (text, "Text", "a" * 65536), (number, "Scale", "nan"), (number, "Scale", "1e99"), (number, "NoOfDecimals", "8"),
                             (number, "AlignH", "oben"), (number, "Offset", "2147483648")):
        try:
            document.change(oid, field(oid, prop), value)
            check(f"{prop} = {value[:20]!r} haette abgelehnt werden muessen", False)
        except EditError:
            check(f"{prop} = {value[:20]!r}: Projekt unveraendert", document.files == start and not document.undo_steps)
    check("Gleicher Wert ist keine Aenderung", not document.change(button, field(button, "Width"), str(document.objects[button]["width"])))

    mask = next(i for i, s in document.sources.items() if s.cls == "CDataMask")
    document.change(button, field(button, "Width"), "123")
    document.change(mask, field(mask, "BackColor"), "50")
    document.save()
    document.undo()
    document.undo()
    check("Rueckgaengig nach dem Speichern", document.files == start and document.dirty)
    document.save()
    check("wieder der erste Stand auf der Platte", all(path.read_bytes() == data for path, data in start.items()))

    document.change(button, field(button, "Width"), "99")
    jop = jvp.with_suffix(".jop")
    jop.write_bytes(jop.read_bytes() + b"\n")
    foreign = jop.read_bytes()
    try:
        document.save()
        check("fremde Aenderung haette auffallen muessen", False)
    except EditError:
        check("fremde Aenderung bleibt erhalten", jop.read_bytes() == foreign and document.dirty)
    shutil.rmtree(temp)


def own_sizes():
    """Ohne JVER.xml kommen die Masse aus der poolmaker.toml."""
    folder = Path(tempfile.mkdtemp())
    jvp = empty(folder / "Projekt")
    (jvp.parent / "JVER.xml").unlink()
    toml = jvp.parent / "poolmaker.toml"
    good = "[display]\nmask_width = 600\nmask_height = 400\nkey_width = 90\nkey_height = 70\n"

    def says(text):
        return any(text in f.text for f in Document(jvp).findings if f.level == "warning")

    check("Masse fehlen: Warnung nennt [display]", says("[display]"))
    for bad in (good.replace("600", "0"), good.replace("600", '"600"'), good.replace("key_height = 70\n", ""), "display = 5\n"):
        toml.write_text(bad, encoding="utf-8")
        check(f"Masse falsch: {bad[:40]!r}", says("fehlt oder ist keine Zahl"))
    toml.write_text(good, encoding="utf-8")
    document = Document(jvp)
    check("Masse aus der poolmaker.toml", document.sizes == {"mask": (600, 400), "key": (90, 70)} and not says("[display]"))
    document.use_settings(document.settings, save=True)
    check("[display] bleibt beim Speichern der Einstellungen", good.strip() in toml.read_text(encoding="utf-8").replace("\r\n", "\n"))
    shutil.rmtree(folder)


def line_styles():
    """Jede Linienart ergibt ihr Muster, unbekannte werden gemeldet."""
    folder = Path(tempfile.mkdtemp())
    jvp = build(folder / "Projekt", 4)
    jop = jvp.with_suffix(".jop")
    data, wanted = jop.read_bytes(), {0: 0xFFFF, 1: 0x3333, 2: 0x5555, 3: 0x2727, 4: 0x5757, 5: 0, 6: 0, 7: 0xA001}
    start = data.index(b'<Object Class="CLineStyle"')
    end = data.index(b"</Object>", start)
    for style in (*wanted, 8):
        new = data[start:end]
        for key, value in ((b"Style", b"%d" % style), (b"LineArtBits", b"1010000000000001")):
            new = re.sub(rb'(<Property Name="%s">\s*<Value>)[^<]*' % key, rb"\g<1>" + value, new)
        jop.write_bytes(data[:start] + new + data[end:])
        document = Document(jvp)
        if style == 8:
            check("Linienart 8 wird gemeldet", any("Linienart 8" in f.text for f in document.findings))
        else:
            art = [obj["art"] for obj in document.pool if obj.type == 24]
            check(f"Linienart {style}: {art}", wanted[style] in art and not any(f.level == "error" for f in document.findings))
    shutil.rmtree(folder)


def kinds():
    """Fenstertypen, Zellen, Balken und Aux-Objekte beider Arten."""
    folder = Path(tempfile.mkdtemp())
    jvp = build(folder / "Projekt", 4)
    generator = Generator(load(jvp))
    sources = generator.objects.values()

    mask = dict(BackColor="16777215", Available="1", Transparent="0", Width="240", Height="80",
                **{f"Window{key}": "-1" for key in ("NameObjectID", "TitleObjectID", "IconObjectID")}, WindowRefObjectID1="1000", WindowRefObjectID2="1001")
    for kind, cells, wanted in [(0, n, (2 - n % 2, (n + 1) // 2, 0)) for n in range(1, 13)] + [
            (n, 1, (1 if n < 10 else 2, 1, WINDOW_REFS[n])) for n in range(1, 19)]:
        window = SimpleNamespace(mask={**mask, "WindowType": str(kind), "CellFormat": str(cells)}, children=[], props={}, id=1)
        values = generator.CWindowMask(window)[1]
        check(f"Fenstertyp {kind}, Zellen {cells}", (values["columns"], values["rows"], len(values["refs"])) == wanted)

    for cls, convert in (("CRectangle", generator.CRectangle), ("CArc", generator.CArc)):
        bar = next(src for src in sources if src.cls == cls and "Bargraph.Type" in src.props)
        for fill, bit in (("0", 0), ("1", 8), ("2", 8)):
            bar.props["Bargraph.FillType"] = fill
            check(f"{cls} Fuellart {fill}", convert(bar)[1]["options"] & 8 == bit)
        for kind in range(12):
            bar.props["Bargraph.Type"] = str(kind)
            wanted = 16 * (kind == 7) if cls == "CArc" else 16 * (kind in (3, 4)) + 32 * (kind in (1, 3))
            check(f"{cls} Typ {kind}", convert(bar)[1]["options"] & 48 == wanted)

    aux = {"BackColor": "0", "FunctionType2": "2", "CriticalControl": "0", "SingleAssignment": "1"}
    old = {"FunctionType": "1", "InputID": "7"}
    for version, wanted in (("ISO_2009", 31), ("ISO_2010", 31), ("ISO_2001", 29), ("ISO_2004", 29), ("ISO_2030", None)):
        props = {**aux, **old, "ISO-Version": version}
        src = SimpleNamespace(props=props, children=[], id=1, num=lambda key: float(props[key]), flag=lambda key: props[key] == "1")
        try:
            (kind, one), (twin, two) = generator.CAuxFunction(src), generator.CAuxInput(src)
            check(f"Aux-Objekt {version}", (kind, twin) == (wanted, wanted + 1) and (kind == 31 or (one["function"], two["function"], two["input"]) == (1, 1, 7)))
        except Unsupported:
            check(f"Aux-Objekt {version}", wanted is None)
    shutil.rmtree(folder)


def lists_and_windows():
    """Eintraege einer Liste, Bilder einer Animation und Fenster mit festem Typ."""
    folder = Path(tempfile.mkdtemp())
    document = Document(build(folder / "Projekt", 5))
    by_name = {name: oid for oid, name in document.names.items()}
    entries = by_name["InputList_L1"]
    items = lambda: [document.name(oid) for (oid,) in document.objects[entries]["items"]]  # noqa: E731

    def entry(slot, title):
        document.change(entries, next(f for f in references(document, entries) if f.slot == slot), title)

    check("Liste: zwei Eintraege", items() == ["OutputString_L1", "OutputString_L2"])
    entry(2, "OutputNumber_N1")
    entry(0, "OutputString_S2")
    check("Liste: angehaengt und ersetzt", items() == ["OutputString_S2", "OutputString_L2", "OutputNumber_N1"])
    entry(1, objects.NONE)
    check("Liste: herausgenommen", items() == ["OutputString_S2", "OutputNumber_N1"] and not dangling(document))
    check("Liste: nicht sich selbst", not any(document.name(entries) == text for f in references(document, entries) for _, text in f.choices))

    film = by_name["Animation_B1"]
    span = lambda: tuple(document.objects[film][key] for key in ("first", "last", "default"))  # noqa: E731
    check("Animation: beide Bilder", span() == (0, 1, 0))
    document.insert("CRectangle", film)
    check("Animation: neues Bild laeuft mit", span() == (0, 2, 0))
    document.remove([(film, 0), (film, 1)])
    check("Animation: letztes Bild rueckt nach", span() == (0, 0, 0))

    window = document.insert("CWindowMask")
    field = lambda prop: next((f for f in document.fields(window) if f.prop == prop), None)  # noqa: E731
    document.change(window, field("CellFormat"), "2 x 3")
    obj = document.objects[window]
    check("Fenster: 2 x 3 Zellen", (obj["columns"], obj["rows"]) == (2, 3) and document.sources[window].mask["Width"] == "480"
          and document.sources[window].mask["Height"] == "240")
    document.change(window, field("WindowType"), "Zahl mit Einheit, 2 x 1")
    check("Fenster: Typ legt die Groesse fest", field("CellFormat") is None and document.objects[window]["rows"] == 1)
    check("Fenster: fehlender Inhalt gemeldet", any(f.object_id == window and f.level == "error" for f in document.findings))
    for key, slot, name in (("refs", 0, "OutputNumber_N1"), ("refs", 1, "OutputString_S2"), ("title", -1, "OutputString_S2"), ("icon", -1, "Tropfen")):
        document.change(window, next(f for f in references(document, window) if (f.key, f.slot) == (key, slot)), name)
    wrong = [f.text for f in document.findings if f.object_id == window and f.level == "error"]
    check(f"Fenster: vollstaendig {wrong}", not wrong)
    document.save()
    check("Listen und Fenster gespeichert", Document(document.path).pool == document.pool)
    shutil.rmtree(folder)


def several_macros():
    """Mehrere Makros an einem Ereignis: "|" dazwischen, auch nach dem Kopieren. Kommas aus aelteren Fassungen gelten weiter."""
    folder = Path(tempfile.mkdtemp())
    document = Document(build(folder / "Projekt", 4))
    button = next(oid for oid, src in document.sources.items() if src.name == "Button_L1")
    made = [document.insert("CMacro") for _ in range(3)]
    for macro in made:
        fill_macro(document, macro, "Signalton ausgeben")
        document.change(button, [row.field for row in macro_rows(document, button, "event") if row.field.part[1] == 25][-1], document.name(macro))
    wanted = [(25, macro) for macro in made]
    document.save()
    jop = document.path.with_suffix(".jop")
    listed = "|".join(map(str, made)).encode()
    check("Trenner in der Datei", listed in jop.read_bytes())
    check("Makros im Pool", document.objects[button]["macros"] == wanted)
    jop.write_bytes(jop.read_bytes().replace(listed, listed.replace(b"|", b",")))
    old = Document(document.path)
    check("Kommas werden gelesen", old.objects[button]["macros"] == wanted)
    first = [row.field for row in macro_rows(old, button, "event") if row.field.part[1] == 25][-1]
    old.change(button, first, old.name(made[0]))
    check("Kommas werden beim Aendern ersetzt", listed + b"|" in old.files[jop.name] if jop.name in old.files else listed + b"|" in b"".join(old.files.values()))
    # Linienrichtung: steht mit Text im Projekt, die nackte Zahl gilt auch
    document = Document(document.path)
    macro = document.insert("CMacro")
    fill_macro(document, macro, "Endpunkt einer Linie ändern")
    document.save()
    data = jop.read_bytes()
    check("Richtung ausgeschrieben", b"1:bottom left -&gt; top right" in data)
    for text, wanted in ((b"1", 1), (b"0", 0), (b"0:top left-&gt;bottom right", 0), (b"1:bottom left -&gt; top right", 1)):
        jop.write_bytes(data.replace(b"1:bottom left -&gt; top right", text))
        again = Document(document.path)
        shown = next(row for row in macro_rows(again, macro, "param") if row.field.prop == "Line Direction")
        check(f"Richtung {text}", again.objects[macro]["data"][7] == wanted and shown.value == dict(shown.field.choices)[str(wanted)])
    shutil.rmtree(folder)


def run(job):
    failed.clear()
    tried.clear()
    start = time.time()
    job[0](*job[1:])
    if time.time() - start > 40:
        print(f"   {job[0].__name__} {job[1].parts[-3]}: {time.time() - start:.0f} s")
    return list(failed), Counter(tried)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kopien", type=Path)
    parser.add_argument("--nur", nargs="*", help="nur diese Pruefungen, z. B. macros_project")
    parser.add_argument("--ohne", nargs="*", default=[], help="alle ausser diesen")
    args = parser.parse_args()
    for index, (red, green, blue) in enumerate(PALETTE):
        back = color_index(red | green << 8 | blue << 16)
        check(f"Farbe {index} kommt als {back} zurueck", back == index or PALETTE[back] == PALETTE[index])
    for name, fields in FIELDS.items():
        if name != "Bargraph":
            check(f"{name}: Feld ohne Namen", all(field.label and field.prop for field in fields))
    projects = sorted(PROJECTS.glob("*/*/*.jvp"))
    before = {path: path.read_bytes() for jvp in projects for path in jvp.parent.glob("*.j*")}
    jobs = [(one_project, jvp) for jvp in projects] + [(move_project, jvp) for jvp in projects] + [(objects_project, jvp, part) for jvp in projects for part in range(PARTS)]
    jobs += [(groups, jvp, part) for jvp in projects for part in range(2 * PARTS)]
    jobs += [(macros_project, jvp, part) for jvp in projects for part in range(PARTS)]
    jobs += [(masks_project, jvp) for jvp in projects] + [(zoom_project, jvp) for jvp in projects]
    jobs += [(pictures_project, jvp) for jvp in projects] + [(attributes_project, jvp, part) for jvp in projects for part in range(PARTS)]
    goals = [jvp for jvp in projects if jvp.parts[-3] in ("Workspace", "Workspace_Empty", "Workspace_VT4", "Workspace_VT5", "Workspace_VT6")]
    jobs += [(transfer_project, jvp, goal) for jvp in projects for goal in goals if goal != jvp]
    jobs += [(copies, jvp, part) for jvp in projects for part in range(PARTS)] + [(refused,), (own_sizes,), (line_styles,), (kinds,), (lists_and_windows,), (several_macros,)]
    jobs += [(save_copy, jvp, args.kopien) for jvp in projects if args.kopien]
    jobs = [job for job in jobs if job[0].__name__ not in args.ohne and (args.nur is None or job[0].__name__ in args.nur)]
    jobs.sort(key=lambda job: -job[1].with_suffix(".jop").stat().st_size if len(job) > 1 else 0)  # die langen zuerst
    with ProcessPoolExecutor(max(2, (os.cpu_count() or 2) * 2 // 3)) as pool:
        for messages, counts in pool.map(run, jobs):
            failed.extend(messages)
            tried.update(counts)
    check("Originale unveraendert", all(path.read_bytes() == data for path, data in before.items()))
    print(f"{sum(tried.values())} Aenderungen, {len(tried)} verschiedene Eigenschaften in {len({c for c, _ in tried})} Klassen")
    never = [f"{name}.{f.prop}" for name, fields in FIELDS.items() for f in fields if (("CRectangle" if name == "Bargraph" else name), f.prop) not in tried]
    print("In keinem Projekt vorhanden, daher ungeprueft:", ", ".join(never) or "nichts")
    print(f"{len(failed)} Fehler" if failed else "alles in Ordnung")
    sys.exit(1 if failed else 0)
