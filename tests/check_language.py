"""Prueft die englische Fassung: Jeder sichtbare Text ist uebersetzt, die Ausgaben sind in beiden Sprachen gleich,
und im Fenster laesst sich die Sprache mitten in der Arbeit umschalten.

    python tests/check_language.py [--bilder <Ordner>] [--fehlend]
"""
import argparse
import ast
import re
import string
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from poolmaker import fields, language, macros, masks, objects, pictures, render, terminal, update, validate  # noqa: E402
from poolmaker import document as documents  # noqa: E402
from poolmaker.document import Document  # noqa: E402
from poolmaker.english import TEXTS  # noqa: E402
from poolmaker.language import tr  # noqa: E402
from tests.example import build  # noqa: E402

failed = []


def check(name: str, good: bool):
    if not good:
        failed.append(name)
        print("FEHLER", name)


# --- Welche Texte gibt es? ----------------------------------------------
def spoken(text) -> bool:
    """Woerter, keine Zahlen, Groessen wie 6x8 oder Namen einzelner Achsen."""
    return isinstance(text, str) and bool(re.search(r"[^\W\d_]{2,}", re.sub(r"\{[^}]*\}", "", text)))


def in_code() -> tuple[dict[str, str], list[str]]:
    """Alle Texte in tr("...") und Word("..."), dazu deutsche Texte in Funktionen, die nicht uebersetzt werden."""
    found, loose = {}, []
    german = re.compile(r"[äöüÄÖÜß]|\b(ist|sind|nicht|kein|keine|der|die|das|ein|eine|fehlt|gibt|und|oder|nur|mit|von|auf|wird|erlaubt)\b")
    for path in sorted((ROOT / "poolmaker").glob("*.py")):
        if path.name in ("english.py", "language.py"):
            continue
        tree, seen = ast.parse(path.read_text(encoding="utf-8")), set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "Word") and node.args:
                seen |= {id(part) for part in ast.walk(node)}
                if isinstance(node.args[0], ast.Constant):
                    found[node.args[0].value] = f"{path.name}:{node.lineno}"
        for owner in ast.walk(tree):
            if not isinstance(owner, ast.FunctionDef):
                continue
            about = owner.body[0].value if isinstance(owner.body[0], ast.Expr) else None
            loose += [f"{path.name}:{node.lineno}: {node.value!r}" for node in ast.walk(owner)
                      if isinstance(node, ast.Constant) and isinstance(node.value, str) and node is not about
                      and id(node) not in seen and german.search(node.value) and node.value not in KNOWN | in_tables() and spoken(node.value)]
    return found, loose


# Bleiben deutsch: Kommentare in der .gcf, denn die Ausgabe haengt nicht von der Sprache ab, und Werte der poolmaker.toml
KNOWN = {"Generiert von Pool Maker aus dem Pool-Projekt. Nicht von Hand aendern, sondern das Projekt aendern und neu bauen.",
         "' wird von mehreren Widgets mit unterschiedlicher Skalierung gebunden - ", *render.PLACES,
         ". Es gilt die Skalierung mit dem kleinsten |Scale|, alle Widgets muessen dieselbe Skalierung haben."}


def in_tables() -> set[str]:
    """Texte auf Modulebene, die erst beim Anzeigen uebersetzt werden."""
    found = {*validate.LEVELS.values(), *validate.LABELS.values(), *documents.FIELDS.values(), *terminal.COLOR_LABELS.values(), *terminal.STYLES,
             *render.PLACES, *update.AUX.values(), pictures.KIND.name, pictures.FILTER, objects.NONE, objects.NAME.title, fields.PLACE.title,
             macros.NO_MACRO, macros.NEW_MACRO, macros.NONE, macros.REMOVE, macros.UP, macros.DOWN, macros.ADD,
             "Kind", "Eintrag", "Fensterinhalt", "beschriftet", "Text der Beschriftung", "Grafik"}  # Arten in document.links
    found |= {title for title, *_ in masks.KINDS.values()} | {kind.name for kind in objects.KINDS.values()}
    found |= {entry[1] for entries in objects.REFERENCES.values() for entry in entries} | {title for _, title in macros.EVENT_NAMES.values()}
    for group in fields.FIELDS.values():
        for field in group:
            found |= {field.title, *((text for _, text in field.choices) if field.kind == "choice" else ())}
    for command in macros.COMMAND_TABLE.values():
        found.add(command.name)
        for param in command.params:
            found |= {param.title, *(text for _, text in param.choices)} if param.kind != "hidden" else set()
    return {text for text in found if spoken(text)}


def places_in(text: str) -> list:
    return sorted((name, spec, kind) for _, name, spec, kind in string.Formatter().parse(text) if name is not None)


def table(show_missing: bool):
    code, loose = in_code()
    every = {text: where for text, where in code.items() if spoken(text)} | {text: "Tabelle" for text in in_tables()}
    missing = {text: where for text, where in every.items() if text not in TEXTS}
    if show_missing:
        print("\n".join(f"{where}\t{text!r}" for text, where in missing.items()))
    check(f"{len(missing)} Texte ohne Uebersetzung: {list(missing.items())[:5]}", not missing)
    check(f"ueberfluessig: {sorted(TEXTS.keys() - every.keys())[:10]}", not TEXTS.keys() - every.keys())
    check(f"nicht uebersetzte Stellen: {loose}", not loose)
    for text, english in TEXTS.items():
        plain = "{" in text and not re.search(r"\{\w+[!:}]", text)
        check(f"Platzhalter: {text!r}", plain or places_in(text) == places_in(english))
        check(f"Rand: {text!r}", text[:1].isspace() == english[:1].isspace() and text[-1:].isspace() == english[-1:].isspace())
        check(f"noch deutsch: {english!r}", not re.search(r"[äöüÄÖÜß]", english))
        check(f"doppelt uebersetzt: {text!r}", TEXTS.get(english, english) == english)
    language.use("en")
    groups = [[command.title for command in macros.COMMAND_TABLE.values()] + [tr(x) for x in (macros.REMOVE, macros.UP, macros.DOWN, macros.ADD)]]
    groups += [fields.options(field) for group in fields.FIELDS.values() for field in group if field.kind == "choice"]
    groups += [[tr(text) for _, text in param.choices] for command in macros.COMMAND_TABLE.values() for param in command.params]
    for group in groups:  # die Auswahl wird am Text erkannt
        check(f"Auswahl nicht eindeutig: {group}", len(set(group)) == len(group))
    language.use("de")
    print(f"{len(every)} Texte")


# --- Ausgaben -----------------------------------------------------------
def edited(folder: Path, code: str) -> dict:
    """Jede Auswahl und jedes Ja/Nein einmal aendern, dazu ein Makro anlegen. Zurueck kommen die Dateien."""
    jvp = build(folder / "Projekt", 4)  # mit deutschen Befehlsnamen
    language.use(code)
    document = Document(jvp)
    for oid in sorted(document.objects):
        for index, field in enumerate(document.fields(oid)):
            if field.kind == "choice":
                document.change(oid, field, fields.options(field)[-1])
            elif field.kind == "bool" and index % 2:
                document.change(oid, field, True)
    button = next(oid for oid, obj in sorted(document.objects.items()) if obj.type == 6)
    row = next(row for row in document.rows(button) if row.field and row.field.part and row.value == tr(macros.NO_MACRO))
    document.change(button, row.field, tr(macros.NEW_MACRO))
    made = document.made
    for name in ("Zahlenwert ändern", "Attribut ändern", "Hintergrundfarbe ändern"):
        last = [row for row in document.rows(made) if row.field and row.field.part and row.field.part[0] == "command"][-1]
        document.change(made, last.field, tr(name))
    first = next(row for row in document.rows(made) if row.field and row.field.part == ("command", 0))
    document.change(made, first.field, tr(macros.DOWN))
    language.use("de")
    # die GUID einer neuen Maske ist jedes Mal eine andere
    return {path.name: re.sub(rb'guid="[^"]*"', b"", data) for path, data in document.files.items()}


def outputs(temp: Path):
    check("Aendern in beiden Sprachen gleich", edited(temp / "a", "de") == edited(temp / "a2", "en"))
    jvp = build(temp / "b", 4)
    (temp / "gcf").mkdir()
    (jvp.parent / "poolmaker.toml").write_text(f'[4diac]\nfolder = "{(temp / "gcf").as_posix()}"\nname = "Pool"\npackage = "a::b"\n', encoding="utf-8")
    files, said = {}, {}
    for code in ("de", "en"):
        run = subprocess.run([sys.executable, "-m", "poolmaker", jvp, "-o", temp / "Pool.iop", "--lang", code], cwd=ROOT, capture_output=True, text=True)
        files[code] = {path.name: path.read_bytes() for path in (*temp.glob("Pool.*"), *(temp / "gcf").iterdir())}
        said[code] = run.stdout
        check(f"Build {code}: {run.stderr}", run.returncode == 0)
    check(f"Ausgaben in beiden Sprachen gleich {sorted(files['de'])}", files["de"] == files["en"] and len(files["de"]) > 3)
    check(f"Kommandozeile: {said}", "Objekte" in said["de"] and "objects" in said["en"])
    run = subprocess.run([sys.executable, "-m", "poolmaker.validate", "--help", "--lang=en"], cwd=ROOT, capture_output=True, text=True)
    check("Hilfe englisch", "Checks a VT object pool" in run.stdout)


# --- Fenster ------------------------------------------------------------
def window(temp: Path, pictures_to: Path | None):
    from PySide6.QtCore import QEvent, QSettings, Qt
    from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton

    from poolmaker import gui
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(temp))
    app = QApplication.instance() or QApplication([])
    gui.qt_texts(app)
    main = gui.Window()
    main.settings = QSettings(str(temp / "fenster.ini"), QSettings.Format.IniFormat)
    main.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)  # nicht offscreen, dort fehlen die Schriften
    main.show()
    main.open(build(temp / "c", 4))
    document = main.document
    button = next(oid for oid, obj in document.objects.items() if obj.type == 6)
    main.select(button)
    main.copy_chosen()
    field = next(field for field in document.fields(button) if field.key == "width")
    document.change(button, field, "77")
    main.changed()
    main.search.setText("Button")
    main.tabs.setCurrentIndex(2)

    def words() -> list[str]:
        app.processEvents()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # die alten Teile des Fensters, sonst macht das die Ereignisschleife
        found = [main.menuBar().actions()[0].text(), main.tabs.tabText(0), main.message_dock.windowTitle(), main.windowTitle(),
                 *(main.tabs.tabText(i) for i in range(3)), *(main.details.item(i, 0).text() for i in range(main.details.rowCount())),
                 *(main.messages.item(i, c).text() for i in range(main.messages.rowCount()) for c in (0, 2)),
                 *(main.uses.item(i, 1).text() for i in range(main.uses.rowCount()))]
        for menu in main.menuBar().actions():
            found += [item.text() for item in menu.menu().actions()]
        for kind in (QLabel, QPushButton, QCheckBox):
            found += [item.text() for item in main.findChildren(kind)]
        return found

    def picture(name):
        if pictures_to:
            pictures_to.mkdir(parents=True, exist_ok=True)
            app.processEvents()
            main.grab().save(str(pictures_to / f"{name}.png"))

    before, files = words(), dict(document.files)

    def sizes():
        return [main.tabs.size(), *(main.findChild(gui.QDockWidget, name).size() for name in ("objects", "details", "uses", "messages"))]

    size = sizes()
    picture("de_2")
    for code in ("en", "de", "en"):
        main.set_language(code)
        app.processEvents()
        now = words()
        check(f"Umschalten {code}: Projekt, Aenderung und Auswahl bleiben", main.document is document and document.files == files and document.dirty
              and main.selected == button and main.clip is not None and len(document.undo_steps) == 1 and main.undo.isEnabled())
        check(f"Umschalten {code}: Reiter und Suche bleiben", main.tabs.currentIndex() == 2 and main.search.text() == "Button")
        check(f"Umschalten {code}: vier Bereiche", len([d for d in main.findChildren(gui.QDockWidget) if d.isVisible()]) == 4)
        check(f"Umschalten {code}: Aufteilung {sizes()} statt {size}", sizes() == size)
        if code == "de":
            check("zurueck auf Deutsch ist alles wie vorher", now == before)
        else:
            left = [text for text in now if re.search(r"[äöüÄÖÜß]|\b(ist|sind|nicht|kein|keine|der|die|das|Objekte|Datei|Maske)\b", text)]
            check(f"noch deutsch im Fenster: {left}", not left and "&File" in now and "&Datei" not in now)
    check("Sprache gemerkt", main.settings.value("language") == "en")
    for tab in range(3):
        main.tabs.setCurrentIndex(tab)
        picture(f"en_{tab}")
    macro = next((oid for oid, obj in document.objects.items() if obj.type == 28), None)
    if macro is not None:
        main.select(macro)
        picture("en_makro")
    plan = gui.copying.plan(document, main.clip[0], {})
    for name, dialog in (("einstellungen", lambda: gui.SettingsDialog(main, document)), ("reihe", lambda: gui.SeriesDialog(main, document, plan, (50, 20))),
                         ("farben", lambda: gui.ColorDialog(main, "Colour", document.renderer().colors, 5, 256, None))):
        shown = dialog()
        shown.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        shown.show()
        app.processEvents()
        left = [item.text() for item in shown.findChildren(QLabel) if re.search(r"[äöüÄÖÜß]|\b(ist|nicht|der|die|das)\b", item.text())]
        check(f"Dialog {name} noch deutsch: {left}", not left)
        if pictures_to:
            shown.grab().save(str(pictures_to / f"en_{name}.png"))
        shown.close()
    main.undo.trigger()
    check("Rueckgaengig nach dem Umschalten", not document.dirty and main.document.objects[button]["width"] != 77)
    main.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bilder", type=Path)
    parser.add_argument("--fehlend", action="store_true", help="fehlende Texte auflisten")
    args = parser.parse_args()
    table(args.fehlend)
    if not args.fehlend:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
            outputs(Path(name))
            window(Path(name), args.bilder)
    print(f"{len(failed)} Fehler" if failed else "alles in Ordnung")
    sys.exit(bool(failed))
