"""Prueft mehrsprachige Projekte: eine kleine .iop je weiterer Sprache, Zeichensaetze und Meldungen.

    python tests/check_translations.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from poolmaker import language  # noqa: E402
from poolmaker.document import Document  # noqa: E402
from poolmaker.edit import replace_values  # noqa: E402
from poolmaker.fields import EditError  # noqa: E402
from poolmaker.iop import parse  # noqa: E402
from poolmaker.pictures import replace  # noqa: E402
from poolmaker.translations import change_value  # noqa: E402
from poolmaker.update import validate_update  # noqa: E402
from tests.example import build  # noqa: E402

LANGUAGES = [("de", "German"), ("en", "English"), ("ru", "Russian")]
failed = 0


def check(name, good, more=""):
    global failed
    failed += not good
    print(f"{'ok    ' if good else 'FEHLER'} {name}" + ("" if good else f" {more}"))


def resources(entries: dict) -> str:
    """Sprachen in der Datei absichtlich in anderer Reihenfolge als im Projekt."""
    order = ["ru", "de", "en"]
    lines = [f'<Language Name="{code}" Code="{code}" Default="False" LocaleId="0" />' for code in order]
    rows = [f'<Resource ID="{key}" Type="TEXT" MaxLength="">' + "".join(f"<Text>{texts[code]}</Text>" for code in order) + "</Resource>"
            for key, texts in entries.items()]
    return ('<?xml version="1.0" encoding="utf-8"?>\n<JetView-Resource ResourceFileType="Standard Resource"><Languages>' + "".join(lines)
            + "</Languages><Resources>" + "".join(rows) + "</Resources></JetView-Resource>")


def project(folder: Path, vt: int, **changed) -> tuple[Path, dict]:
    """Beispielprojekt, in dem ein Text, seine Schrift, eine Variable und ein Bild aus einer Ressource kommen."""
    path = build(folder, vt)
    document = Document(path)
    ids = {src.name: oid for oid, src in document.sources.items()}
    text = ids["OutputString_Name"]
    font = document.objects[text]["font"]
    picture = next(oid for oid, src in document.sources.items() if src.cls == "CImage")
    linked = ids["OutputString_S2"]  # zeigt eine Variable
    entries = {"NAME": {"de": "Größe", "en": "Size\nin mm", "ru": "Размер"}, "FONT": {"de": "ISO_Latin1", "en": "ISO_Latin1", "ru": "Cyrillic"},
               "VAR": {"de": "Text", "en": "Text", "ru": "Text"}, "LINKED": {"de": "a", "en": "b", "ru": "c"},
               "PICTURE": dict.fromkeys(("de", "en", "ru"), document.sources[picture].props["Path"])} | changed
    jop = path.with_suffix(".jop")
    data = jop.read_bytes()
    for oid, key in ((text, "NAME"), (font, "FONT"), (ids["StringVariable_Text"], "VAR"), (linked, "LINKED"), (picture, "PICTURE")):
        data = replace_values(data, oid, {"ResourceID": f"Texte::{key}"})
    jop.write_bytes(data)
    (folder / "Texte.jrc").write_text(resources(entries), encoding="utf-8")
    top = path.read_text(encoding="utf-8")
    start = top.index('<Item NodeName="Languages"')
    end = top.index("/>", start)
    items = "".join(f'<Item Path=".\\" Name="{name}" Code="{code}" Default="{code == "de"}" />' for code, name in LANGUAGES)
    top = top[:end] + f">{items}</Item>" + top[end + 2:]
    top = top.replace('<Item NodeName="Resources"', '<Item NodeName="Resources" x="1"', 1)
    at = top.index(">", top.index('<Item NodeName="Resources"')) + 1
    top = top[:at] + '<Item Path=".\\Texte.jrc" ResourceNamespace="Texte" ResourceFileType="Standard Resource" />' + top[at:]
    path.write_text(top, encoding="utf-8")
    return path, dict(text=text, font=font, variable=ids["StringVariable_Text"], linked=linked, picture=picture)


def window_checks(path: Path, ids: dict, temp: Path):
    """Sprachauswahl und Tabelle im unsichtbaren Fenster."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication
    from poolmaker import gui
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(temp))  # nicht die echten Einstellungen
    broken = []
    sys.excepthook = lambda *err: broken.append(err[1])
    app = QApplication([])
    window, said = gui.Window(), []
    window.settings = QSettings(str(temp / "test.ini"), QSettings.Format.IniFormat)
    window.report = lambda title, text: said.append(text)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    window.open(path)
    document = window.document
    check("Sprachauswahl sichtbar", window.view.isVisible() and window.view.currentData() == "de" and window.view.count() == 3)
    window.show_mask(document.masks_with(ids["text"])[0] if document.masks_with(ids["text"]) else window.mask)
    window.edit_translations()
    dialog = window.translations
    table = dialog.table
    rows = {table.item(row, 1).text(): row for row in range(table.rowCount())}
    check("Tabelle: Standardsprache zuerst", dialog.codes == ["de", "en", "ru"] and set(rows) == {f"Texte::{x}" for x in ("NAME", "FONT", "VAR", "LINKED", "PICTURE")})
    table.setCurrentCell(rows["Texte::NAME"], 4)
    check("Klick zeigt Objekt und Sprache", window.selected == ids["text"] and document.view == "ru" and window.view.currentData() == "ru")
    check("Eigenschaft in der Sprache", any(row.name == "Text [ru]" and row.text == "Размер" for row in document.rows(ids["text"])))
    old = document.files[path.parent / "Texte.jrc"]
    table.item(rows["Texte::NAME"], 4).setText("Длина")
    app.processEvents()
    check("Aendern in der Tabelle", document.dirty and document.seen(ids["text"])["text"] == "Длина".encode("iso8859-5"))
    check("nur dieser Wert ist anders", document.files[path.parent / "Texte.jrc"] == old.replace("Размер".encode(), "Длина".encode()))
    table.item(rows["Texte::NAME"], 4).setText("m²")
    app.processEvents()
    check("fehlendes Zeichen rot und gemeldet", table.item(rows["Texte::NAME"], 4).background().color().name() == "#ffcdd2"
          and any(f.level == "error" and f.text.startswith("[ru]") for f in document.findings))
    window.undo.trigger()
    table.item(rows["Texte::NAME"], 4).setText("Очень длинный русский текст " * 9)
    app.processEvents()
    check("zu langer Text gelb und gemeldet", table.item(rows["Texte::NAME"], 4).background().color().name() == "#fff3c4"
          and any(f.level == "warning" and f.text.startswith("[ru]") and "passt nicht ins Feld" in f.text for f in document.findings))
    window.undo.trigger()
    table.item(rows["Texte::NAME"], 4).setText("m²")
    app.processEvents()
    dialog.wrong.setChecked(True)
    check("nur Zeilen mit Fehlern", [key for key, row in rows.items() if not table.isRowHidden(row)] == ["Texte::NAME"])
    window.undo.trigger()
    check("Rueckgaengig", table.item(rows["Texte::NAME"], 4).text() == "Длина" and not [f for f in document.findings if f.level == "error"])
    row = next(row for row in document.rows(ids["text"]) if row.name == "Text [ru]")
    window.change(ids["text"], row, r"a<&>\nb")
    check("Aendern in den Eigenschaften", document.resources.values["Texte::NAME"]["ru"] == "a<&>\nb")
    window.change(ids["text"], next(row for row in document.rows(ids["text"]) if row.name == "Text [ru]"), "a\\x")
    check("falsche Eingabe gemeldet", len(said) == 1 and document.resources.values["Texte::NAME"]["ru"] == "a<&>\nb")
    window.set_view("de")
    main = document.objects[ids["text"]]["text"]
    check("Hauptpool bleibt deutsch", main == "Größe".encode("latin-1"))
    window.change(ids["text"], next(row for row in document.rows(ids["text"]) if row.name == "Text [de]"), "Ж")
    check("Standardsprache: fehlendes Zeichen abgelehnt", len(said) == 2 and document.objects[ids["text"]]["text"] == main)
    check("Speichern", window.save() and Document(path).resources.values["Texte::NAME"]["ru"] == "a<&>\nb")
    window.set_language("en")
    app.processEvents()
    check("Umschalten der Oberflaeche", window.view.isVisible() and window.translations is None)
    window.close()
    check(f"keine Ausnahme {broken}", not broken)


def run(path: Path, out: Path):
    done = subprocess.run([sys.executable, "-X", "utf8", "-m", "poolmaker", "--lang", "de", str(path), "-o", str(out / "Pool.iop")],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout + done.stderr


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
    base = Path(name)
    path, ids = project(base / "gut", 4)
    out = base / "gut-aus"
    code, said = run(path, out)
    check("Build", code == 0, said)
    check("eine Datei je weiterer Sprache", sorted(x.name for x in out.glob("*.iop")) == ["Pool.iop", "Pool_en.iop", "Pool_ru.iop"], sorted(out.glob("*")))
    pools = {x.stem: {o.id: o for o in parse(x.read_bytes())} for x in out.glob("*.iop")}
    main, en, ru = pools["Pool"], pools["Pool_en"], pools["Pool_ru"]
    check("Standardsprache im ganzen Pool", main[ids["text"]]["text"] == "Größe".encode("latin-1"), main[ids["text"]]["text"])
    check("nur abhaengige Objekte", set(en) == set(ru) == {ids[x] for x in ("text", "font", "variable", "picture")}, (set(en), ids))
    check("Zeilenumbruch als CR LF", en[ids["text"]]["text"] == b"Size\r\nin mm", en[ids["text"]]["text"])
    check("Kyrillisch in Text und Schrift", ru[ids["text"]]["text"] == "Размер".encode("iso8859-5") and ru[ids["font"]]["type"] == 5)
    check("Bild unveraendert", ru[ids["picture"]].values == main[ids["picture"]].values)
    check("Sprache fehlt im Working Set", "Sprache ru fehlt in der Sprachliste" in said and "Sprache en fehlt" not in said, said)
    before, new, _ = validate_update((out / "Pool.iop").read_bytes(), (out / "Pool_ru.iop").read_bytes(), 4)
    check("Update ohne neue Fehler", not [f for f in new if f.level == "error"], new)

    document = Document(path)
    check("Oberflaeche zeigt die Standardsprache", document.objects[ids["text"]]["text"] == "Größe".encode("latin-1"))
    check("Text und Zeichensatz nicht direkt aenderbar", not [f for f in document.fields(ids["text"]) if f.kind == "text"]
          and not [f for f in document.fields(ids["font"]) if f.prop == "ISOFontType"])
    try:
        replace(document, ids["picture"], None)
        check("Bild aus einer Ressource nicht ersetzbar", False)
    except EditError:
        check("Bild aus einer Ressource nicht ersetzbar", True)

    source = path.parent / "Texte.jrc"
    short = source.read_bytes().replace(b"<Text>Text</Text></Resource>", b"</Resource>")
    check("fehlende Eintraege werden aufgefuellt", b"<Text>Text</Text><Text>Text</Text><Text>neu</Text></Resource>" in change_value(short, "VAR", "en", "neu"))
    window_checks(path, ids, base)
    language.use("de")

    for title, vt, changed, want in (
            ("Zeichen fehlt im Zeichensatz", 4, {"NAME": {"de": "m²", "en": "m²", "ru": "m²"}}, '[ru] OutputString_Name'),
            ("Kyrillisch erst ab VT4", 3, {}, "Zeichensatz = 5"),
            ("unbekannter Zeichensatz", 4, {"FONT": {"de": "ISO_Latin1", "en": "Quatsch", "ru": "Cyrillic"}}, "Zeichensatz Quatsch")):
        path, _ids = project(base / title, vt, **changed)
        code, said = run(path, base / f"{title}-aus")
        check(title, code == 1 and want in said and not (base / f"{title}-aus").exists(), said)
    path, _ids = project(base / "leer", 4, NAME={"de": "Größe", "en": "", "ru": "Размер"})
    code, said = run(path, base / "leer-aus")
    check("leere Uebersetzung ist eine Warnung", code == 0 and "[en] OutputString_Name" in said and "Uebersetzung fehlt" in said, said)
    (path.parent / "Texte.jrc").unlink()
    code, said = run(path, base / "weg-aus")
    check("fehlende Ressourcendatei", code == 1 and "Ressourcendatei fehlt" in said, said)

print(f"{failed} Fehler" if failed else "alles in Ordnung")
sys.exit(bool(failed))
