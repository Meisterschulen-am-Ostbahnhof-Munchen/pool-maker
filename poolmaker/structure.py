"""Fuegt Elemente in .jop und .jvi ein oder nimmt sie heraus. Alles andere bleibt Byte fuer Byte gleich.

Manche Projektdateien sind eingerueckt, manche stehen in einer Zeile. Beides kommt vor und beides
ist erlaubt, Eingefuegtes ist immer eingerueckt."""
from __future__ import annotations

import re
from dataclasses import dataclass
from xml.parsers import expat

from .fields import EditError
from .language import tr
from .project import PROXY_BASE

ONE, ZERO = "(1.0000000000000000)", "(0.0000000000000000)"


@dataclass
class Node:
    tag: str
    attrs: dict
    parent: "Node | None"
    start: int
    inner: int = 0   # hinter dem oeffnenden Tag
    close: int = 0   # vor dem schliessenden Tag
    end: int = 0

    @property
    def empty(self) -> bool:  # <Objects/>
        return self.inner == self.end


def _nodes(data: bytes, depth: int) -> list[Node]:
    """Elemente bis zu dieser Tiefe in Dateireihenfolge."""
    found, path = [], []
    parser = expat.ParserCreate()

    def start(tag, attrs):
        node = Node(tag, attrs, path[-1] if path else None, parser.CurrentByteIndex)
        path.append(node)
        if len(path) <= depth:
            node.inner = re.compile(rb"<(?:[^>\"']|\"[^\"]*\"|'[^']*')*>").match(data, node.start).end()
            found.append(node)

    def end(_):
        node = path.pop()
        if len(path) < depth:
            if data[node.inner - 2:node.inner] == b"/>":
                node.close = node.end = node.inner
            else:
                node.close = parser.CurrentByteIndex
                node.end = data.index(b">", node.close) + 1

    parser.StartElementHandler, parser.EndElementHandler = start, end
    try:
        parser.Parse(data, True)
    except expat.ExpatError as err:
        raise EditError(tr("Projektdatei ist nicht lesbar: {err}", err=err)) from err
    return found


def _lines(data: bytes, text: str) -> bytes:
    """Zeilenenden wie in der Datei."""
    return text.replace("\n", "\r\n" if b"\r\n" in data else "\n").encode("utf-8")


def _cut(data: bytes, node: Node) -> bytes:
    """Nimmt ein Element samt der Einrueckung davor heraus."""
    start = node.start
    while start and data[start - 1:start] in (b" ", b"\t", b"\r", b"\n"):
        start -= 1
    return data[:start] + data[node.end:]


def _append(data: bytes, node: Node, text: str, tabs: int) -> bytes:
    """Haengt text als letztes Kind an. text beginnt ohne Einrueckung, tabs ist die des Elternelements."""
    if node.empty:
        head = data[node.start:node.end - 2].rstrip() + b">"
        new = head + _lines(data, f"\n{text}\n" + "\t" * tabs) + b"</" + node.tag.encode() + b">"
        return data[:node.start] + new + data[node.end:]
    at = node.close
    while data[at - 1:at] in (b" ", b"\t", b"\r", b"\n"):
        at -= 1
    return data[:at] + _lines(data, f"\n{text}") + data[at:]


def _insert_after(data: bytes, node: Node, text: str) -> bytes:
    return data[:node.end] + _lines(data, f"\n{text}") + data[node.end:]


def _object(nodes: list[Node], oid: int) -> Node:
    for node in nodes:
        if node.tag == "Object" and node.attrs.get("JVS-ID") == str(oid) and node.parent.parent and node.parent.parent.parent is None:
            return node
    raise EditError(tr("Objekt {oid} fehlt in der Projektdatei", oid=oid))


# --- .jop ---------------------------------------------------------------
def add_object(data: bytes, xml: str) -> bytes:
    pool = next(node for node in _nodes(data, 2) if node.tag == "Objects")
    return _append(data, pool, xml, 1)


def remove_object(data: bytes, oid: int) -> bytes:
    return _cut(data, _object(_nodes(data, 3), oid))


def drop_stray_proxies(data: bytes, gone: list[int]) -> bytes:
    """Manche Projekte enthalten Proxys, die niemand verwendet. Zeigt so einer auf ein geloeschtes
    Objekt, waere das Projekt nicht mehr in Ordnung."""
    dead = {str(oid) for oid in gone}
    for node in reversed([n for n in _nodes(data, 5) if n.tag == "Object" and n.attrs.get("JVS-ID") in dead]):
        owner = node.parent.parent
        if node.parent.tag == "Objects" and owner.attrs.get("Class") == "CProxy":
            data = _cut(data, owner)
    return data


def rename(data: bytes, oid: int, name: str) -> bytes:
    node = _object(_nodes(data, 3), oid)
    tag = data[node.start:node.inner]
    new, count = re.subn(rb'(\sObjectName=")[^"]*(")', rb"\g<1>" + name.encode("ascii") + rb"\2", tag)
    if count != 1:
        raise EditError(tr("Objekt {oid} hat in der Projektdatei keinen Namen", oid=oid))
    return data[:node.start] + new + data[node.inner:]


def add_ref(data: bytes, oid: int, ref: int, after: int | None = None) -> bytes:
    """after: gleich hinter diesem Verweis, sonst am Ende."""
    nodes = _nodes(data, 4)
    owner = _object(nodes, oid)
    line = f'\t\t\t\t<Object JVS-ID="{ref}"/>'
    group = next((node for node in nodes if node.parent is owner and node.tag == "Objects"), None)
    if after is not None:
        return _insert_after(data, next(n for n in _nodes(data, 5) if n.parent and group and n.parent.start == group.start
                                        and n.attrs.get("JVS-ID") == str(after)), line)
    if group:
        return _append(data, group, line, 3)
    return _append(data, owner, f"\t\t\t<Objects>\n{line}\n\t\t\t</Objects>", 2)


def replace_ref(data: bytes, oid: int, old: int, new: int | None) -> bytes:
    """new None: den Verweis entfernen, die leere Liste gleich mit."""
    nodes = _nodes(data, 5)
    owner = _object(nodes, oid)
    refs = [node for node in nodes if node.tag == "Object" and node.parent.tag == "Objects" and node.parent.parent is owner]
    found = [node for node in refs if node.attrs.get("JVS-ID") == str(old)]
    if not found:
        raise EditError(tr("Verweis von {oid} auf {old} fehlt in der Projektdatei", oid=oid, old=old))
    if new is None:
        return _cut(data, found[0].parent if len(refs) == 1 else found[0])
    tag = data[found[0].start:found[0].end]
    return data[:found[0].start] + tag.replace(b'"%d"' % old, b'"%d"' % new) + data[found[0].end:]


def commands(data: bytes, oid: int) -> list[str]:
    """Die Befehle eines Makros als Text."""
    nodes = _nodes(data, 5)
    owner = _object(nodes, oid)
    return [data[node.start:node.end].decode("utf-8").replace("\r\n", "\n") for node in nodes
            if node.tag == "Command" and node.parent.parent is owner]


def set_commands(data: bytes, oid: int, new: list[str]) -> bytes:
    nodes = _nodes(data, 4)
    owner = _object(nodes, oid)
    group = next(node for node in nodes if node.tag == "Commands" and node.parent is owner)
    text = "<Commands>\n" + "\n".join("\t\t\t\t" + xml.lstrip() for xml in new) + "\n\t\t\t</Commands>" if new else "<Commands/>"
    return data[:group.start] + _lines(data, text) + data[group.end:]


def set_event(data: bytes, oid: int, event: int, name: str, macros: list[int]) -> bytes:
    """Setzt die Makros eines Ereignisses. Ohne Makros faellt es weg. Auch die von Masken stehen in der .jop."""
    nodes = _nodes(data, 7)
    owner, pad = _object(nodes, oid), "\t" * 3
    events = [node for node in nodes if node.tag == "Event" and node.parent.parent is owner]

    def value_of(node, prop):
        inside = next(n for n in nodes if n.tag == "Property" and n.parent is node and n.attrs.get("Name") == prop)
        return next(n for n in nodes if n.tag == "Value" and n.parent is inside)

    def number(node):
        return int(re.search(rb"\d+", data[value_of(node, "ID").inner:value_of(node, "ID").close])[0])

    mine = [node for node in events if number(node) == event]
    cdata = lambda value: f"<Value>\n{pad}\t\t\t\t<![CDATA[{value}]]>\n{pad}\t\t\t</Value>"  # noqa: E731
    listed = ",".join(map(str, macros))
    if mine:  # von hinten nach vorn, damit die Stellen davor gueltig bleiben
        if not macros and len(mine) == len(events):
            return _cut(data, events[0].parent)
        for node in reversed(mine[1:] if macros else mine):
            data = _cut(data, node)
        if macros:
            spot = value_of(mine[0], "Macros")
            data = data[:spot.start] + _lines(data, cdata(listed)) + data[spot.end:]
        return data
    if not macros:
        return data
    properties = "".join(f'{pad}\t\t<Property Name="{key}">\n{pad}\t\t\t{cdata(value)}\n{pad}\t\t</Property>\n' for key, value in (
        ("ID", event), ("Name", name), ("Param", ""), ("Macros", listed), ("Conditions", ""), ("KeyCode", 0)))
    xml = f"{pad}\t<Event>\n{properties}{pad}\t</Event>"
    if events:
        return _insert_after(data, events[-1], xml)
    group = next((node for node in nodes if node.tag == "Events" and node.parent is owner), None)
    if group:
        return _append(data, group, xml, len(pad))
    last = [node for node in nodes if node.parent is owner and node.tag == "PropertySheet"][-1]
    return _insert_after(data, last, f"{pad}<Events>\n{xml}\n{pad}</Events>")


def new_proxy(data: bytes, label: str, target: int, left: int, top: int, reserved=()) -> tuple[bytes, int]:
    """Legt einen Proxy an, noch ohne Verweis darauf. Liefert auch seine ID. reserved: siehe Document.reserved."""
    number = max([PROXY_BASE - 1, *reserved, *(int(i) for i in re.findall(rb'JVS-ID="(\d+)"', data))]) + 1
    return add_object(data, proxy(number, f"{label}_1", target, left, top)), number


def _matrix(left: int, top: int) -> str:
    return f"{ONE}{ZERO}({left}.0000000000000000){ZERO}{ONE}({top}.0000000000000000)"


def proxy(proxy_id: int, name: str, target: int, left: int, top: int) -> str:
    """Kind eines Objekts in der .jop."""
    values = (("Top", top), ("Left", left), ("Name", name), ("TabIndex", -1), ("Transform", _matrix(left, top)))
    return (f'\t\t<Object Class="CProxy" Name="{name}" ObjectName="" Pinned="FALSE" JVS-ID="{proxy_id}">\n'
            '\t\t\t<PropertySheet Name="Proxy">\n' + _properties(values, 4) + "\t\t\t</PropertySheet>\n"
            f'\t\t\t<Objects>\n\t\t\t\t<Object JVS-ID="{target}"/>\n\t\t\t</Objects>\n\t\t</Object>')


def _properties(values, tabs: int) -> str:
    pad = "\t" * tabs
    return "".join(f'{pad}<Property Name="{name}">\n{pad}\t<Value>{value}</Value>\n{pad}</Property>\n' for name, value in values)


def objects_xml(data: bytes) -> dict[int, str]:
    """Alle Objekte und Proxys der .jop als Text, Zeilenenden als \\n."""
    pool = next(node for node in _nodes(data, 2) if node.tag == "Objects")
    return {int(node.attrs["JVS-ID"]): data[node.start:node.end].decode("utf-8").replace("\r\n", "\n")
            for node in _nodes(data, 3) if node.parent and node.parent.start == pool.start}


# --- .jvi ---------------------------------------------------------------
def component(key: str, cls: str, name: str, target: int, left: int, top: int, order: int, designator: int | None) -> str:
    """Kind einer Maske in deren .jvi."""
    values = [("Top", top), ("Left", left), ("Transform", _matrix(left, top)), ("ReferencedObjectForMask", -1)]
    if designator is not None:
        values.append(("SoftkeymaskDesignatorNo", designator))
    return (f'\t\t<Component ID="{key}" Class="{cls}" Name="{name}">\n\t\t\t<PropertySheets>\n'
            '\t\t\t\t<PropertySheet Name="General">\n' + _properties([("ZOrder", order)], 5) + "\t\t\t\t</PropertySheet>\n"
            '\t\t\t\t<PropertySheet Name="Proxy">\n' + _properties(values, 5) + "\t\t\t\t</PropertySheet>\n"
            f'\t\t\t</PropertySheets>\n\t\t\t<Objects>\n\t\t\t\t<Object JVS-ID="{target}"/>\n\t\t\t</Objects>\n\t\t</Component>')


def component_ids(data: bytes) -> list[str]:
    return [node.attrs["ID"] for node in _nodes(data, 3) if node.tag == "Component"]


def free_component_id(data: bytes) -> str:
    return str(max([1000, *(int(i) for i in component_ids(data) if int(i) < 2**30)]) + 1)


def retarget_component(data: bytes, key: str, cls: str, name: str, target: int) -> bytes:
    """Ein Platz in der Maske bekommt ein anderes Objekt."""
    nodes = _nodes(data, 5)
    owner = next(node for node in nodes if node.tag == "Component" and node.attrs.get("ID") == key)
    ref = next(node for node in nodes if node.tag == "Object" and node.parent.parent is owner)
    tag = data[owner.start:owner.inner]
    tag = re.sub(rb'(\sClass=")[^"]*', rb"\g<1>" + cls.encode(), tag)
    tag = re.sub(rb'(\sName=")[^"]*', rb"\g<1>" + name.encode(), tag)
    new = re.sub(rb'(JVS-ID=")\d+', rb"\g<1>%d" % target, data[ref.start:ref.end])
    return data[:owner.start] + tag + data[owner.inner:ref.start] + new + data[ref.end:]


def add_component(data: bytes, xml: str, after: str | None = None) -> bytes:
    if after is not None:
        return _insert_after(data, next(n for n in _nodes(data, 3) if n.tag == "Component" and n.attrs.get("ID") == after), xml)
    nodes = _nodes(data, 2)
    groups = [node for node in nodes if node.tag == "Components"]
    if groups:  # manche Masken haben mehrere Bloecke, der letzte liegt vorn
        return _append(data, groups[-1], xml, 1)
    return _append(data, nodes[0], f"\t<Components>\n{xml}\n\t</Components>", 0)


def clear_components(data: bytes) -> bytes:
    """Eine Maskendatei ohne ihren Inhalt."""
    for node in reversed([node for node in _nodes(data, 2) if node.tag == "Components"]):
        data = _cut(data, node)
    return data


def remove_component(data: bytes, key: str) -> bytes:
    for node in _nodes(data, 3):
        if node.tag == "Component" and node.attrs.get("ID") == key:
            return _cut(data, node)
    raise EditError(tr("Kind {key} fehlt in der Maskendatei", key=key))
