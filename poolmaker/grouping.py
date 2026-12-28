"""Gruppieren und Auflösen: einen Container um Objekte legen oder ihn wieder entfernen.

Die Objekte bleiben dabei auf der Maske an ihrer Stelle und in ihrer Reihenfolge von hinten nach vorn."""
from __future__ import annotations

from . import structure
from .edit import locate, replace_values
from .fields import EditError, place_values
from .language import shown, tr
from .objects import KINDS, add_proxy, check_parent, drop, label_of, new_object

CONTAINER = 3


def extent(document, renderer, oid: int) -> tuple[int, int]:
    """Platzbedarf eines Kindes. Bei Linien kommt die Strichstärke dazu, ein Container schnitte sie sonst ab."""
    obj = document.objects[oid]
    width, height = renderer.size(obj)
    if obj.type == 13 and obj["line"] in document.objects:
        pen = max(document.objects[obj["line"]]["width"] - 1, 0)
        width, height = width + pen, height + pen
    return width, height


def _retarget(document, files: dict, parent: int, slot: int, oid: int, cls: str, x: int, y: int):
    """Setzt an diesen Platz ein anderes Objekt. Platz und Reihenfolge bleiben."""
    src = document.sources[parent]
    placement, values = src.children[slot], place_values(src, x, y, "Proxy")
    if placement.file is None:
        jop, key = document.path.with_suffix(".jop"), int(placement.key)
        data = structure.replace_ref(files[jop], key, placement.target, oid)
        files[jop] = replace_values(data, key, values)
    else:
        data = structure.retarget_component(files[placement.file], placement.key, cls, label_of(cls), oid)
        files[placement.file] = replace_values(data, placement.key, values, component=True)


def _take_out(document, files: dict, parent: int, slot: int):
    placement = document.sources[parent].children[slot]
    if placement.file is None:
        jop, key = document.path.with_suffix(".jop"), int(placement.key)
        files[jop] = structure.remove_object(structure.replace_ref(files[jop], parent, key, None), key)
    else:
        files[placement.file] = structure.remove_component(files[placement.file], placement.key)


def group(document, places: list[tuple[int, int]]) -> tuple[dict, int]:
    """Legt einen Container um Geschwister (Elternobjekt, Platz). Er kommt dorthin, wo das vorderste lag."""
    places = sorted(set(places))
    if not places or len({parent for parent, _ in places}) != 1:
        raise EditError(tr("Gruppieren lassen sich nur Objekte mit demselben Elternobjekt"))
    parent, files, renderer = places[0][0], dict(document.files), document.renderer(True)
    _no_animation(document, parent)
    check_parent(document, parent, [CONTAINER])
    children = [document.objects[parent]["children"][slot] for _, slot in places]
    boxes = [(x, y, *extent(document, renderer, oid)) for oid, x, y in children]
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    size = max(x + w for x, _, w, _ in boxes) - left, max(y + h for _, y, _, h in boxes) - top
    if not all(size):
        raise EditError(tr("Die Auswahl hat keine Größe, darum lässt sich kein Container legen"))
    if max(size) > 65535:
        raise EditError(tr("Der Container wäre {size}x{size2} groß, erlaubt ist 65535", size=size[0], size2=size[1]))
    box = new_object(document, files, KINDS["CGroup"], [])
    jop = document.path.with_suffix(".jop")
    data = replace_values(files[jop], box, {"Width": str(size[0]), "Height": str(size[1])})
    for oid, x, y in children:
        place_values(document.sources[parent], x - left, y - top, "Proxy")  # prueft die Grenzen
        data = add_proxy(document, data, box, label_of(document.sources[oid].cls), oid, x - left, y - top)
    files[jop] = data
    _retarget(document, files, *places[-1], box, "CGroup", left, top)
    for place in reversed(places[:-1]):
        _take_out(document, files, *place)
    return files, box


def _no_animation(document, parent: int):
    if document.objects[parent].type == 44:
        raise EditError(tr("{name} ist eine Animation, jedes Kind ist dort ein eigenes Bild", name=document.name(parent)))


def _check_ungroup(document, box: int):
    name, obj = document.name(box), document.objects[box]
    if obj.type != CONTAINER:
        raise EditError(tr("{name} ist kein Container", name=name))
    if obj["hidden"]:
        raise EditError(tr("{name} ist versteckt. Aufgelöst wäre sein Inhalt immer zu sehen", name=name))
    if not obj["children"]:
        raise EditError(tr("{name} ist leer. Entf löscht ihn", name=name))
    users = document.users.get(box, [])
    others = list(dict.fromkeys(f"{document.name(user)} ({shown(word)})" for user, word in users if word != "Kind"))
    if others:
        raise EditError(tr("{name} wird noch angesprochen von: {join}", name=name, join=', '.join(others[:5])))
    if len(users) > 1:
        raise EditError(tr("{name} kommt {count}-mal vor, der Inhalt müsste an jeder Stelle eigens liegen", name=name, count=len(users)))
    if document.sources[box].events:
        raise EditError(tr("An {name} hängen Makros, sie gingen verloren", name=name))


def ungroup(document, parent: int, slot: int) -> dict:
    """Setzt den Inhalt an die Stelle des Containers und entfernt ihn."""
    box, left, top = document.objects[parent]["children"][slot]
    _no_animation(document, parent)
    _check_ungroup(document, box)
    files, src = dict(document.files), document.sources[parent]
    children = [(oid, left + x, top + y) for oid, x, y in document.objects[box]["children"]]
    check_parent(document, parent, {document.objects[oid].type for oid, *_ in children})
    placement, jop = src.children[slot], document.path.with_suffix(".jop")
    first, *rest = children
    _retarget(document, files, parent, slot, first[0], document.sources[first[0]].cls, *first[1:])
    if placement.file is None:
        after = int(placement.key)
        for oid, x, y in rest:
            spot = place_values(src, x, y, "Proxy")
            data, number = structure.new_proxy(files[jop], label_of(document.sources[oid].cls), oid,
                                               int(spot["Proxy.Left"]), int(spot["Proxy.Top"]), document.reserved)
            files[jop] = structure.add_ref(data, parent, number, after)
            after = number
    elif rest:
        data = files[placement.file]
        ids = structure.component_ids(data)
        orders = {key: int(data[slice(*locate(data, key, True)["ZOrder"][:2])]) for key in ids}
        order = orders[placement.key]
        for key in ids:  # was davor lag, bleibt davor
            if orders[key] > order:
                data = replace_values(data, key, {"ZOrder": str(orders[key] + len(rest))}, component=True)
        after = placement.key
        for index, (oid, x, y) in enumerate(rest, 1):
            spot, cls = place_values(src, x, y, "Proxy"), document.sources[oid].cls
            key = structure.free_component_id(data)
            data = structure.add_component(data, structure.component(key, cls, label_of(cls), oid, int(spot["Proxy.Left"]),
                                                                     int(spot["Proxy.Top"]), order + index, None), after)
            after = key
        files[placement.file] = data
    drop(document, files, [box])
    return files
