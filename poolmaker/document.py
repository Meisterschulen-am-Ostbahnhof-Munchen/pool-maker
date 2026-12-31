"""Ein geoeffnetes Projekt oder eine .iop, aufbereitet fuer die Oberflaeche.

Projekte lassen sich aendern: Jede Aenderung steht zuerst nur im Speicher, danach wird der ganze Pool neu gebaut."""
from __future__ import annotations

import re
import struct
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from . import attributes, copying, grouping, macros as macro_edit, masks, objects, pictures, transfer, zoom
from .edit import EditError, replace_values, write_files
from .fields import PLACE, PLACED, Field, changes, current, escape, fields_of, place_values, unescape
from .generator import Generator
from .iop import TYPES, VTObject, parse, serialize
from .language import Word, tr
from .project import PLATFORMS, load, mask_file
from .render import Renderer, decode
from .settings import Settings, SettingsError, load_settings, save_settings
from .relations import COMMANDS, GRAPHICS_REFS, split_commands
from .symbols import project_sizes
from .terminal import FONTS, STYLES, TerminalError
from .translations import CODECS, Resources, change_value, check_translations
from .update import merge
from .validate import LABELS, LEVELS, NULL, REFS, Finding, names_from_header, validate

FIELDS = {**LABELS, "width": "Breite", "height": "Höhe", "background": "Hintergrundfarbe", "border": "Rahmenfarbe",
          "color": "Farbe", "target_color": "Farbe des Zielwerts", "needle": "Zeigerfarbe", "arc": "Farbe der Skala",
          "transparency": "Transparenzfarbe", "text": "Text", "min": "Minimum", "max": "Maximum", "offset": "Offset",
          "scale": "Faktor", "format": "Format", "hidden": "Versteckt", "selectable": "Auswählbar", "size": "Größe",
          "priority": "Priorität", "acoustic": "Signalton", "ticks": "Skalenstriche", "bar_width": "Balkenbreite",
          "target_value": "Zielwert", "art": "Linienmuster", "direction": "Richtung", "suppression": "Seiten ohne Linie",
          "actual_width": "Bildbreite", "actual_height": "Bildhöhe", "data": "Daten", "foreground": "Vordergrund",
          "macros": "Makros", "items": "Einträge", "languages": "Sprachen", "function": "Funktion", "columns": "Spalten", "rows": "Zeilen", "window_type": "Fenstertyp", "labels": "Beschriftungen"}
TRANSLATION = Field("translation", "Text", "", "text")  # Text aus einer Ressource, in der gezeigten Sprache
COLOR_KEYS = {"background", "border", "color", "target_color", "needle", "arc", "transparency"}


class DocumentError(ValueError):
    pass


@dataclass
class Row:
    """Eine Zeile der Eigenschaften. target: Objekt, zu dem man springen kann."""
    name: str
    text: str
    color: int | None = None
    target: int | None = None
    field: Field | None = None  # gesetzt, wenn die Zeile aenderbar ist
    value: object = None
    place: tuple[int, int] | None = None  # Lage: Elternobjekt und Platz in dessen Kinderliste


def links(obj: VTObject, objects: dict) -> list[tuple[int, str]]:
    """Alle Objekte, auf die obj verweist, mit der Art des Verweises. objects: der ganze Pool.

    Die Art ist immer deutsch, das Programm erkennt daran z. B. Kinder. Zum Anzeigen: language.shown."""
    found = [(obj[key], FIELDS.get(key, key)) for key in REFS.get(obj.type, ()) if obj[key] != NULL]
    for key, word in (("children", "Kind"), ("items", "Eintrag"), ("refs", "Fensterinhalt")):
        found += [(item[0], word) for item in obj.values.get(key, ()) if item[0] != NULL]
    for oid, text, _, graphic in obj.values.get("labels", ()):
        found += [(i, word) for i, word in ((oid, "beschriftet"), (text, "Text der Beschriftung"), (graphic, "Grafik")) if i != NULL]
    found += [(macro, _event_word(event)) for event, macro in macros(obj)]
    if obj.type == 28:
        for data, complete in split_commands(obj["data"]):
            if not complete:
                break
            if data[0] == 190:
                found.append((data[1], Word("Makrobefehl {number}", number=190)))
                continue
            refs = COMMANDS.get(data[0], (0, ()))[1]
            if data[0] == 184 and data[3] in GRAPHICS_REFS:
                refs = (*refs, (4, True))
            for at, _ in refs:
                oid = struct.unpack_from("<H", data, at)[0]
                if oid != NULL:
                    found.append((oid, Word("Makrobefehl {number}", number=data[0])))
            if data[0] in (168, 175):  # der neue Wert kann selbst ein Objekt sein
                oid, number, value = struct.unpack_from("<HBI", data, 1)
                target = attributes.target(objects, data[0], (oid, number, value))
                if target is not None:
                    found.append((target, Word("neuer Wert im Makrobefehl {number}", number=data[0])))
    return found


def _event_word(event: int) -> Word:
    if event in macro_edit.EVENT_NAMES:
        return Word("Makro bei: {event}", event=macro_edit.EVENT_NAMES[event][1])
    return Word("Makro bei: Ereignis {number}", number=event)


def macros(obj: VTObject) -> list[tuple[int, int]]:
    """Ereignis und Makro, auch in der erweiterten Form ab VT5 (4.6.22.3)."""
    raw, found = obj.values.get("macros") or [], []
    i = 0
    while i < len(raw):
        if raw[i][0] == 255 and i + 1 < len(raw):
            found.append((raw[i + 1][0], raw[i][1] | raw[i + 1][1] << 8))
            i += 2
        else:
            found.append(raw[i])
            i += 1
    return found


class Document:
    def __init__(self, path: Path):
        self.path = path
        self.sizes = {"mask": (480, 480), "key": (80, 80)}
        self.findings: list[Finding] = []
        self.settings, self.terminal, self.setting_errors = Settings(), None, []
        self.is_project = path.suffix.lower() == ".jvp"
        self.files: dict[Path, bytes] = {}   # .jvp, .jop und .jvi, aktueller Stand
        self.loaded: dict[Path, bytes] = {}  # dieselben beim Laden oder letzten Speichern
        self.undo_steps: list[tuple[str, dict]] = []
        self.redo_steps: list[tuple[str, dict]] = []
        self.made: int | None = None  # Makro, das bei der letzten Aenderung entstand
        self.reserved: frozenset[int] = frozenset()  # IDs, die nicht neu vergeben werden duerfen
        self.resources = Resources()
        self.view = ""  # Sprache, in der Texte gezeigt werden. Bearbeitet wird immer der Pool in der Standardsprache
        self.translated: dict[str, list[VTObject]] = {}  # je weiterer Sprache die abhaengigen Objekte
        self.language_findings: list[tuple[str, Finding]] = []
        self.main_findings: list[Finding] = []  # nur der Hauptpool, ohne die weiteren Sprachen
        self.checked = None  # Stand, zu dem die beiden gehoeren
        self.last_move = None  # dasselbe Kind mehrmals mit den Pfeiltasten: ein Schritt
        if path.suffix.lower() == ".jvp":
            self._project()
        elif path.suffix.lower() == ".iop":
            self._iop()
        else:
            raise DocumentError(tr("{name}: Geoeffnet werden koennen .jvp und .iop", name=path.name))
        self._index()
        self._load_settings()

    def _load_settings(self):
        if self.is_project:
            try:
                self.use_settings(load_settings(self.path.parent))
                return
            except (SettingsError, TerminalError, OSError, UnicodeDecodeError) as err:
                self.setting_errors = [Finding("warning", None, None, tr("Einstellungen nicht uebernommen: {err}", err=err))]
        self.recheck()

    def _index(self):
        self.objects = {obj.id: obj for obj in self.pool}
        self.users: dict[int, list[tuple[int, str]]] = defaultdict(list)
        for obj in self.pool:
            for target, word in links(obj, self.objects):
                self.users[target].append((obj.id, word))

    # --- Aendern ----------------------------------------------------------
    @property
    def dirty(self) -> bool:
        return any(self.loaded.get(path) != data for path, data in self.files.items())

    def fields(self, oid: int) -> list[Field]:
        return fields_of(self.sources[oid], self.sources, self.vt) if self.is_project and oid in self.sources else []

    def change(self, oid: int, field: Field, value) -> bool:
        """Aendert eine Eigenschaft. Wirft EditError, dann bleibt alles beim Alten. False: nichts zu tun."""
        self.made = None
        if field is TRANSLATION:
            return self.change_translation(self.sources[oid].resource, self.view, unescape(value))
        if field.part:
            files, made = macro_edit.change(self, oid, field, value)
            if files == self.files:
                return False
            self._apply(files, tr("{label} von {name}", label=field.label, name=self.name(oid)))
            self.made = made
            return True
        if field.kind in ("name", "ref"):
            now = self.name(oid) if field.kind == "name" else self.reference(oid, field)
            if value == now:
                return False
            files = objects.rename(self, oid, value) if field.kind == "name" else objects.set_reference(self, oid, field, value)
            self._apply(files, tr("{label} von {name}", label=field.label, name=self.name(oid)))
            return True
        src, obj = self.sources[oid], self.objects[oid]
        if value == current(field, src, obj):
            return False
        path = mask_file(self.path.parent, src) if field.mask else self.path.with_suffix(".jop")
        new = replace_values(self.files[path], None if field.mask else oid, changes(field, src, obj.type, value))
        self._apply({**self.files, path: new}, tr("{label} von {name}", label=field.label, name=self.name(oid)))
        return True

    def change_translation(self, key: str, code: str, value: str) -> bool:
        """Neuer Wert einer Ressource ("Datei::ID") in einer Sprache. False: nichts zu tun."""
        value = re.sub("\r\n|\r", "\n", value)
        if self.resources.values[key].get(code) == value:
            return False
        name, entry = key.split("::", 1)
        path = self.resources.paths[name]
        self._apply({**self.files, path: change_value(self.files[path], entry, code, value)}, tr("Übersetzung {key} [{code}]", key=entry, code=code))
        return True

    def reference(self, oid: int, field: Field) -> str:
        """Der Verweis, wie er in der Auswahl steht."""
        raw = self.objects[oid][field.key]
        if field.slot >= 0:
            raw = raw[field.slot][0] if field.slot < len(raw) else NULL
        return dict(field.choices).get("-1" if raw == NULL else str(raw), self.name(raw) if raw != NULL else tr(objects.NONE))

    def insert(self, key: str, parent: int | None = None, x=0, y=0) -> int:
        """Legt ein Objekt an (Schluessel aus objects.KINDS). Liefert die neue ID."""
        if key in masks.KINDS:
            files, oid = masks.insert(self, key)
            self._apply(files, tr("{value} anlegen", value=tr(masks.KINDS[key][0])))
            return oid
        files, oid = objects.insert(self, key, parent, x, y)
        self._apply(files, tr("{title} anlegen", title=objects.KINDS[key].title))
        return oid

    def insert_picture(self, picture: pictures.Picture, parent: int | None = None, x=0, y=0) -> int:
        """Fuegt ein mit pictures.prepare umgerechnetes Bild ein. Liefert die neue ID."""
        files, oid = pictures.insert(self, picture, parent, x, y)
        self._apply(files, tr("Bild einfügen"))
        return oid

    def replace_picture(self, oid: int, picture: pictures.Picture):
        self._apply(pictures.replace(self, oid, picture), tr("{name} ersetzen", name=self.name(oid)))

    def paste(self, plan: copying.Plan, parent: int | None = None, x=0, y=0) -> dict[int, int]:
        """Fuegt Kopien ein. Liefert alte ID -> neue ID."""
        files, made = copying.paste(self, plan, parent, [(x, y)])
        self._apply(files, tr("{what} kopieren", what=self._what(plan.roots)))
        return made[0]

    def transfer(self, origin: Document, plan: transfer.Plan, parent: int | None = None, x=0, y=0) -> dict[int, int]:
        """Fuegt Kopien aus einem anderen Projekt ein. Liefert alte ID -> ID hier."""
        before = validate(serialize(self.pool), self.vt, self.names)
        files, ids = transfer.paste(origin, self, plan, parent, x, y)
        what = origin.name(plan.roots[0][0]) if len(plan.roots) == 1 else tr("{count} Objekte", count=len(plan.roots))
        self._apply(files, tr("{what} aus {name}", what=what, name=origin.path.parent.parent.name))
        wrong = transfer.problems(origin, self, plan, ids, before)
        if wrong:
            self.undo()
            self.redo_steps.clear()
            raise EditError(tr("In diesem Projekt wäre das nicht erlaubt. {wrong}", wrong=wrong[0]) + (tr(" (und {value} weitere)", value=len(wrong) - 1) if len(wrong) > 1 else ""))
        return ids

    def series(self, plan: copying.Plan, parent: int | None, count: int, dx=0, dy=0, count_texts=False) -> list[dict[int, int]]:
        """Reihe anlegen: count Kopien, jede um dx, dy weiter als die davor. Liefert je Kopie alte ID -> neue ID."""
        x, y = min(root[1] for root in plan.roots), min(root[2] for root in plan.roots)
        files, made = copying.paste(self, plan, parent, [(x + dx * i, y + dy * i) for i in range(1, count + 1)], count_texts)
        self._apply(files, tr("Reihe aus {what}", what=self._what(plan.roots)))
        return made

    def reuse(self, roots: list[copying.Root], parent: int, x=0, y=0):
        """Setzt dieselben Objekte an einer weiteren Stelle ein."""
        self._apply(copying.reuse(self, roots, parent, x, y), tr("{what} nochmal verwenden", what=self._what(roots)))

    def group(self, places: list[tuple[int, int]]) -> int:
        """Legt einen Container um Geschwister (Elternobjekt, Platz). Liefert seine ID."""
        files, box = grouping.group(self, places)
        self._apply(files, tr("Gruppieren"))
        return box

    def ungroup(self, parent: int, slot: int):
        """Loest den Container an dieser Stelle auf."""
        name = self.name(self.objects[parent]["children"][slot][0])
        self._apply(grouping.ungroup(self, parent, slot), tr("{name} auflösen", name=name))

    def reset_zoom(self) -> list[int]:
        """Setzt den Zoom aller Objekte auf 100 %, der Pool bleibt gleich. Liefert die betroffenen Objekte."""
        files, touched = zoom.reset(self)
        if files != self.files:
            before = self.pool
            self._apply(files, tr("Zoom auf 100 %"))
            if self.pool != before:
                self.undo()
                self.redo_steps.clear()
                raise EditError(tr("Dabei hätte sich der Pool geändert, darum bleibt alles, wie es war"))
        return touched

    def _what(self, roots) -> str:
        return self.name(roots[0][0]) if len(roots) == 1 else tr("{count} Objekte", count=len(roots))

    def remove(self, places: list[tuple[int, int]] | None = None, oid: int | None = None) -> list[int]:
        """Nimmt Kinder (Elternobjekt, Platz) heraus oder loescht ein unbenutztes Objekt. Liefert die geloeschten IDs."""
        if places:
            files, dead = objects.remove_places(self, places)
            children = self.sources[places[0][0]].children
            what = self.name(children[places[0][1]].target) if len(places) == 1 else tr("{count} Objekte", count=len(places))
        else:
            files, dead = objects.remove_object(self, oid)
            what = self.name(oid)
        self._apply(files, tr("{what} löschen", what=what))
        return dead

    def places(self, oid: int) -> list[tuple[int, int, int, int]]:
        """Wo das Objekt liegt: (Elternobjekt, Platz in der Kinderliste, x, y)."""
        parents = sorted({user for user, word in self.users.get(oid, ()) if word == "Kind"})
        return [(parent, slot, x, y) for parent in parents if self.objects[parent].type in PLACED
                for slot, (child, x, y) in enumerate(self.objects[parent]["children"]) if child == oid]

    def move(self, places: list[tuple[int, int, int, int]], merge=False) -> bool:
        """Verschiebt Kinder in einem Schritt: (Elternobjekt, Platz, x, y).

        x und y wie im Pool, ab der Innenkante des Elternobjekts."""
        files, names = dict(self.files), []
        for parent, slot, x, y in places:
            child, *now = self.objects[parent]["children"][slot]
            if [x, y] == now:
                continue
            src = self.sources[parent]
            place = src.children[slot]
            path = place.file or self.path.with_suffix(".jop")
            files[path] = replace_values(files[path], place.key, place_values(src, x, y, "Proxy"), component=place.file is not None)
            names.append(self.name(child))
        if not names:
            return False
        who = [(parent, slot) for parent, slot, *_ in places]
        self._apply(files, tr("Lage von {names}", names=names[0]) if len(names) == 1 else tr("Lage von {count} Objekten", count=len(names)),
                    merge and self.last_move == who and bool(self.undo_steps))
        self.last_move = who if merge else None  # Ziehen mit der Maus ist immer ein eigener Schritt
        return True

    def change_place(self, parent: int, slot: int, text: str) -> bool:
        found = re.fullmatch(r"\s*(-?\d+)\s*[,; ]\s*(-?\d+)\s*", text)
        if not found:
            raise EditError(tr("Lage: \"{text}\" ist nicht x, y", text=text))
        return self.move([(parent, slot, int(found[1]), int(found[2]))])

    def _apply(self, files: dict[Path, bytes], label: str, merge=False):
        """Baut den Pool mit den geaenderten Dateien neu. Geht das nicht, bleibt alles beim Alten."""
        before, errors = self.files, {f.text for f in self.building if f.level == "error"}
        self.files = files
        try:
            self._rebuild()
            fresh = [f.text for f in self.building if f.level == "error" and f.text not in errors]
            if fresh:
                raise EditError(fresh[0])
        except (EditError, DocumentError, struct.error) as err:
            self.files = before
            self._rebuild()
            raise EditError(str(err)) from err
        if not merge:
            self.undo_steps.append((label, before))
        self.redo_steps.clear()
        self.last_move = None

    def _step(self, source, target):
        label, files = source.pop()
        target.append((label, self.files))
        self.files = files
        self.last_move = None
        self._rebuild()

    def undo(self):
        self._step(self.undo_steps, self.redo_steps)

    def redo(self):
        self._step(self.redo_steps, self.undo_steps)

    def save(self):
        changed = {path: data for path, data in self.files.items() if data != self.loaded.get(path)}
        write_files(changed, self.loaded)
        self.loaded |= self.files  # Dateien geloeschter Masken liegen noch auf der Platte und bleiben bekannt
        self.last_move = None

    def _rebuild(self):
        self._project()
        self._index()
        self.recheck()

    def translate(self):
        """Nach dem Wechsel der Sprache: alle Meldungen neu erzeugen. Der Stand und Rueckgaengig bleiben."""
        self.checked = None
        if self.is_project:
            self._project()
        else:
            self._iop()
        self._index()
        if self.setting_errors:
            self._load_settings()
        else:
            self.recheck()

    def use_settings(self, settings: Settings, save=False):
        """Uebernimmt Einstellungen und prueft neu. Wirft bei Fehlern, dann bleibt alles beim Alten."""
        terminal = settings.load_terminal(self.path.parent)
        if save and self.is_project:
            save_settings(self.path.parent, settings)
        self.settings, self.terminal, self.setting_errors = settings.with_terminal(terminal), terminal, []
        self.recheck()

    def _project(self):
        try:
            project = load(self.path, self.files)
            generator = Generator(project)
            self.pool, errors = generator.build()
        except Exception as err:  # beschaedigte Projektdateien sollen melden, nicht abstuerzen
            raise DocumentError(tr("{name} ist nicht lesbar: {err}", name=self.path.name, err=err)) from err
        self.vt = PLATFORMS.get(project.platform, 6)
        self.sources, self.project, self.resources = project.objects, project, project.resources
        if self.view not in {x.code for x in self.resources.languages}:
            self.view = self.resources.default
        if not self.files:
            views = {mask_file(self.path.parent, s) for s in project.objects.values() if "Model.Path" in s.props}
            self.files = {path: path.read_bytes() for path in (self.path, self.path.with_suffix(".jop"), *views, *self.resources.paths.values())}
            self.loaded = dict(self.files)
            # Ordner im Objektbaum des Projekts, auch mit laengst geloeschten Objekten. Ihre IDs gelten als vergeben
            tree = self.path.with_suffix(".jops")
            self.reserved = frozenset(map(int, re.findall(rb'<Object JVS-ID="(\d+)"', tree.read_bytes()))) if tree.is_file() else frozenset()
        self.names = {oid: source.name for oid, source in project.objects.items()}
        self.building = [Finding("error", self._object_in(text), None, text) for text in errors]
        self.building += [Finding("warning", self._object_in(text), None, text) for text in generator.warnings]
        try:
            sizes = list(project_sizes(project).values())
            self.sizes = {"mask": (sizes[3], sizes[4]), "key": (sizes[0], sizes[1])}
        except (OSError, ValueError) as err:
            self.building.append(Finding("warning", None, None, tr("{err}. Angenommen sind 480x480 und 80x80", err=err)))

    def _iop(self):
        try:
            self.pool = parse(self.path.read_bytes())
        except (OSError, ValueError) as err:
            raise DocumentError(tr("{name} ist nicht lesbar: {err}", name=self.path.name, err=err)) from err
        self.vt, self.building = 6, []
        header = self.path.with_name(self.path.name + ".h")
        self.names = names_from_header(header)
        if header.is_file():
            text = header.read_text(encoding="utf-8", errors="replace")
            found = {key: int(value) for key, value in re.findall(r"^#define\s+(\w+)\s+(\d+)\s*$", text, re.M)}
            values = [found.get(key) for key in ("MASK_WIDTH", "MASK_HEIGHT", "ISO_DESIGNATOR_WIDTH", "ISO_DESIGNATOR_HEIGHT")]
            if all(values[:2]):
                self.sizes["mask"] = tuple(values[:2])
            if all(values[2:]):
                self.sizes["key"] = tuple(values[2:])

    def _object_in(self, text: str) -> int | None:
        found = re.search(r"\((\d+)\)", text)
        return int(found[1]) if found and int(found[1]) in self.names else None

    def recheck(self):
        """Prueft den Pool, mit einer Terminaldatei auch gegen dessen Faehigkeiten."""
        data = self.path.read_bytes() if self.path.suffix.lower() == ".iop" else serialize(self.pool)
        self.main_findings = validate(data, self.vt, self.names, self.terminal)
        self.findings = self.building + self.setting_errors + self.main_findings
        self._check_languages()
        self.findings += [Finding(f.level, f.object_id, f.code, f"[{code}] {f.text}" if code else f.text) for code, f in self.language_findings]
        self.findings.sort(key=lambda f: (list(LEVELS).index(f.level), f.object_id if f.object_id is not None else -1))

    def _check_languages(self):
        """Alle Sprachen neu pruefen, aber nur, wenn sich etwas geaendert hat, wovon sie abhaengen. Das dauert sonst zu lange."""
        if not self.is_project or not self.multilingual:
            self.translated, self.language_findings, self.checked = {}, [], None
            return
        kinds = ("CFontStyle", "COutputText", "CInputText", "CStringVariable", "CImage")
        now = (self.resources.values, [(x.code, x.default) for x in self.resources.languages], self.vt, self.terminal, dict(self.names),
               {oid: (src.props, src.refs) for oid, src in self.sources.items() if src.cls in kinds},
               [obj.values for obj in self.pool if obj.type == 0])
        if now != self.checked:
            self.translated, self.language_findings = check_translations(self.project, self.pool, self.vt, self.names, self.terminal)
            self.checked = now

    @property
    def multilingual(self) -> bool:
        """Gibt es mehrere Sprachen und Objekte, die davon abhaengen?"""
        return self.is_project and len(self.resources.languages) > 1 and any(src.resource for src in self.sources.values())

    def seen(self, oid: int) -> VTObject:
        """Das Objekt in der gezeigten Sprache."""
        return next((obj for obj in self.translated.get(self.view, ()) if obj.id == oid), self.objects[oid])

    def renderer(self, show_hidden=False) -> Renderer:
        return Renderer(merge(self.pool, self.translated.get(self.view, [])), self.sizes["mask"], self.sizes["key"], show_hidden)

    def name(self, oid: int) -> str:
        if oid in self.names:
            return self.names[oid]
        return f"{TYPES[self.objects[oid].type][0]}_{oid}" if oid in self.objects else tr("fehlt ({oid})", oid=oid)

    def children(self, oid: int) -> list[int]:
        obj = self.objects[oid]
        found = [obj["soft_key_mask"]] if obj.type in (1, 2) else []
        if obj.type == 27:
            found.append(obj["target"])
        for key in ("children", "items"):
            found += [item[0] for item in obj.values.get(key, ())]
        return [i for i in found if i in self.objects]

    def masks_with(self, oid: int) -> list[int]:
        """Masken, in denen das Objekt direkt oder indirekt vorkommt."""
        seen, todo, found = {oid}, [oid], []
        while todo:
            for user, word in self.users.get(todo.pop(), ()):
                # Name, Titel und Inhalt nach Fenstertyp zeichnet erst das Terminal
                if user not in seen and not word.startswith("Makro") and (self.objects[user].type != 34 or word == "Kind"):
                    seen.add(user)
                    todo.append(user)
                    if self.objects[user].type in (1, 2, 34):
                        found.append(user)
        return sorted(found)

    def rows(self, oid: int) -> list[Row]:
        obj = self.objects[oid]
        rename = objects.NAME if self.is_project else None
        rows = [Row(tr("Name"), self.name(oid), field=rename, value=self.name(oid)), Row("ID", str(oid)), Row(tr("Typ"), f"{obj.type_name} ({obj.type})")]
        if self.is_project:
            for parent, slot, x, y in self.places(oid):
                rows.append(Row(tr("Lage in {name}", name=self.name(parent)), f"{x}, {y}", field=PLACE, value=f"{x}, {y}", place=(parent, slot)))
        fields = self.fields(oid)
        every = objects.references(self, oid) if self.is_project else []
        refs = {field.key: field for field in every if field.slot < 0}
        slots = [field for field in every if field.slot >= 0]
        for key, value in obj.values.items():
            label = tr(FIELDS.get(key, key))
            mine = [field for field in fields if field.key == key]
            for field in mine:
                now = current(field, self.sources[oid], obj)
                rows.append(Row(field.label, (tr("ja") if now else tr("nein")) if field.kind == "bool" else now,
                                color=int(now) if field.kind == "color" else None, field=field, value=now))
            if mine or key == "rows" and any(field.prop == "CellFormat" for field in fields):  # steht schon bei den Spalten
                continue
            if key in refs:
                now = self.reference(oid, refs[key])
                rows.append(Row(refs[key].label, now, target=None if value == NULL else value, field=refs[key], value=now))
            elif key in REFS.get(obj.type, ()):
                rows.append(Row(label, tr("keine") if value == NULL else self.name(value), target=None if value == NULL else value))
            elif key in COLOR_KEYS:
                rows.append(Row(label, str(value), color=value))
            elif key == "macros" and self.is_project:
                rows += [Row(title, text, color, target, field, now) for field, title, text, now, target, color in macro_edit.event_rows(self, oid)]
            elif key == "macros":
                rows += [Row(macro_edit.event_title(event), self.name(macro), target=macro) for event, macro in macros(obj)]
            elif slots and key == slots[0].key:
                for field in slots:
                    now, target = self.reference(oid, field), value[field.slot][0] if field.slot < len(value) else NULL
                    rows.append(Row(field.label, now, target=None if target == NULL else target, field=field, value=now))
            elif key in ("children", "items", "refs"):
                for item in value:
                    place = tr("  an {item}, {item2}", item=item[1], item2=item[2]) if len(item) > 2 else ""
                    rows.append(Row(tr("Kind") if key == "children" else tr("Eintrag"),
                                    tr("leer") if item[0] == NULL else self.name(item[0]) + place,
                                    target=None if item[0] == NULL else item[0]))
            elif key == "labels":
                rows += [Row(tr("Beschriftung"), self.name(item[0]), target=item[0]) for item in value]
            elif key == "text" and self.is_project and self.sources[oid].resource:
                now = escape(self.resources.values[self.sources[oid].resource].get(self.view) or "")
                rows += [Row(f"{label} [{self.view}]", now, field=TRANSLATION, value=now), Row(tr("Ressource"), self.sources[oid].resource)]
            elif key == "text":
                font = self.objects.get(obj.values.get("font"))
                rows.append(Row(label, decode(value, font["type"] if font else 0).split("\0")[0]))
            elif key == "type" and obj.type == 23 and self.is_project and self.sources[oid].resource:
                kind = self.seen(oid)["type"]
                rows += [Row(f"{label} [{self.view}]", f"{kind} ({CODECS.get(kind, '?')})"), Row(tr("Ressource"), self.sources[oid].resource)]
            elif key == "data" and obj.type == 28 and self.is_project:
                rows += [Row(title, text, color, target, field, now) for field, title, text, now, target, color in macro_edit.command_rows(self, oid)]
            elif key == "data" and obj.type == 28:
                rows += [Row(tr("Befehl {data}", data=data[0]), data.hex(" ")) for data, _ in split_commands(value)]
            elif isinstance(value, bytes):
                rows.append(Row(label, tr("{count} Bytes", count=len(value))))
            elif isinstance(value, list):
                rows.append(Row(label, ", ".join(str(item[0].decode("latin-1") if isinstance(item[0], bytes) else item)
                                                 for item in value[:12]) + (" ..." if len(value) > 12 else "")))
            elif key == "size" and not obj["style"] & 128 and value < len(FONTS):
                rows.append(Row(label, FONTS[value]))
            elif key == "style":
                rows.append(Row(label, ", ".join(tr(name) for bit, name in enumerate(STYLES) if value >> bit & 1) or tr("normal")))
            elif isinstance(value, float):
                rows.append(Row(label, f"{value:g}"))
            else:
                rows.append(Row(label, str(value)))
        return rows


