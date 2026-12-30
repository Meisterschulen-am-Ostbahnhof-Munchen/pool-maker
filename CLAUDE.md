# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Pool Maker erzeugt, prüft und bearbeitet ISOBUS VT Object Pools (ISO 11783-6) aus Projekten mit `.jvp`, `.jop` und `.jvi` und baut daraus `.iop`, `.iop.h` und `.gcf` für 4diac. Sprache in Doku, Meldungen und Commits: Deutsch. Bezeichner im Code sind englisch, Kommentare und Docstrings deutsch ohne Umlaute, sichtbare Texte der Oberfläche mit Umlauten.

- Keine Normtexte ins Repo, höchstens Klauselnummern.
- Fehler anderer Programme werden hier nicht beschrieben, auch nicht in Commits und Issues. Sie gehören zu deren Hersteller.

## Befehle

Einrichten: `PoolMaker.bat` und unter Linux `PoolMaker.sh` machen es beim ersten Start selbst, von Hand `python -m venv .venv`, dann `.venv\Scripts\pip install -r requirements.txt`. Oberfläche: `PoolMaker.bat [Projekt.jvp]`, `PoolMaker.sh [Projekt.jvp]` oder `python -m poolmaker.gui`.

```
.venv/Scripts/python -m poolmaker <Projekt.jvp> -o <Ausgabe.iop>       # bauen, bei Fehlern wird nichts geschrieben
.venv/Scripts/python -m poolmaker.validate <Pool.iop> [--vt 4] [--terminal Datei] [--update Pool2.iop]
```

Es gibt kein pytest und keinen Linter. Die Prüfungen sind Skripte in `tests/` mit Exitcode 1 bei Fehlern:

```
.venv/Scripts/python tests/check_validator.py
.venv/Scripts/python tests/check_translations.py                       # mehrsprachige Pools
.venv/Scripts/python tests/check_language.py [--fehlend]             # Übersetzung vollständig, Umschalten im Fenster
.venv/Scripts/python tests/check_edit.py --nur one_project refused   # einzelne Prüfungen, sonst alle
.venv/Scripts/python tests/check_gui.py [--bilder out/gui]           # Fenster unsichtbar bedienen
.venv/Scripts/python tools/make_sbom.py [--check]                     # SBOM, nach jeder Änderung an requirements.txt oder der Version
.venv/Scripts/python tools/make_tag.py [--check]                      # Tag der Version setzen, lädt nichts hoch
```

- `--nur` nimmt die Namen der Funktionen in `check_edit.py` (Liste der `jobs` am Dateiende). Das Skript nutzt schon zwei Drittel der Kerne, also nicht mehrere Läufe davon gleichzeitig starten.
- Die Projekte dafür erzeugt `tests/example.py`. `check_gui.py` verlässt sich dort auf Namen und Lage der Objekte. Mit `POOL_PROJECTS=<Ordner>` laufen `check_edit.py` und `check_gui.py` an eigenen Projekten (`<Name>/<Ordner>/<Projekt>.jvp`), immer an Kopien. `check_gui.py` braucht darin dieselben Namen wie im Beispiel.

## Aufbau

**Bauen:** `project.load` liest `.jvp`, `.jop` und `.jvi` in `Source`-Objekte, `generator.Generator` macht daraus `VTObject`s (je Projektklasse eine gleichnamige Methode, z. B. `CButton`), `iop.serialize` schreibt die Bytes. `iop.TYPES` beschreibt jeden der 49 Objekttypen als Feldliste. Dieselben Feldnamen (`width`, `font`, `children` ...) gelten in Generator, Validator, Renderer und Oberfläche.

**Regeln:** `validate.py` prüft in Stufen (Objekt, Beziehungen, Terminal, Update, siehe `docs/validator.md`). Die Tabellen der Norm liegen in `relations.py` (Kinder, Ereignisse, Befehle), `validate.RANGES`/`REFS` und `attributes.py` (Attributnummern). Oberfläche und Bearbeitung benutzen dieselben Tabellen, um nur Erlaubtes anzubieten. Kinderregeln gelten durch Container und Object Pointer hindurch.

**Bearbeiten:** `document.Document` ist die Mitte und kennt PySide6 nicht. Es hält alle Projektdateien als Bytes in `files`. Jede Änderung liefert ein neues `files`-Dict, `_apply` baut daraus den ganzen Pool neu und nimmt bei neuen Fehlern alles zurück. Rückgängig ist ein Stapel solcher Dicts, auf die Platte kommt erst etwas mit `save`. Die Module darunter erzeugen nur die neuen Dateien:

- `fields.py` legt fest, welche Eigenschaft änderbar ist und wie sie im Projekt steht, `edit.py` ersetzt einzelne Werte, `structure.py` fügt XML-Elemente ein oder entfernt sie. Beide arbeiten auf Bytes: Alles nicht Betroffene muss Byte für Byte gleich bleiben, deshalb nie das XML neu schreiben.
- `objects.py` (Anlegen aus den Vorgaben in `templates.py`, Löschen, Verweise), `masks.py`, `macros.py`, `pictures.py`, `grouping.py`, `copying.py` (im selben Projekt), `transfer.py` (in ein anderes), `zoom.py`.

**Mehrsprachige Pools:** `translations.py` (nicht `language.py`) liest die `.jrc` nach `Project.resources`. `Source.resource` nennt die Ressource eines Objekts (`Datei::ID`), `Generator(project, "ru")` übersetzt in dieser Sprache, `build_translations` liefert je weiterer Sprache nur die abhängigen Objekte. Texte werden immer im Zeichensatz ihrer Schrift kodiert. Bearbeitet wird immer der Pool in der Standardsprache, `Document.view` wählt nur, welche Sprache `renderer`, `seen` und `rows` zeigen. `_check_languages` prüft alle Sprachen nur neu, wenn sich etwas geändert hat, wovon sie abhängen.

**Sprachen:** Im Code steht der deutsche Text, `tr("{count} Objekte", count=3)` sucht ihn in `english.py`. Feste Tabellen bleiben deutsch und werden erst beim Anzeigen übersetzt (`label`/`title` sind Properties). Arten von Verweisen (`document.links`) sind `Word`, das Programm vergleicht ihren deutschen Text, angezeigt wird `shown(word)`. Ausgaben und `poolmaker.toml` hängen nie von der Sprache ab. Jeder neue sichtbare Text braucht einen Eintrag in `english.py`, `tests/check_language.py` meldet fehlende. Ohne `language.use` gilt Deutsch, darauf verlassen sich die Tests.

`render.py` zeichnet mit Pillow, `gui.py` enthält nur das Fenster und ruft `Document`.

**Version:** Die Nummer steht nur in `poolmaker/__init__.py`, Fenstertitel, `--version`, SBOM und Tag kommen daher. In die Ausgaben (`.iop`, `.iop.h`, `.gcf`) kommt sie nicht. 0.x.0 bei neuen Funktionen, 0.x.y nur bei Fehlerbehebungen. Ablauf: Nummer ohne `-dev` eintragen, SBOM neu, alle Prüfungen, pushen, `tools/make_tag.py`, danach die nächste Nummer mit `-dev`. Ein veröffentlichter Tag wird nie verschoben.

## Eigenheiten des Projektformats

- Die Lage eines Kindes steht in der `.jop` in einem eigenen `CProxy`-Objekt (ID ab 4194304), bei Masken in der `.jvi` als `Component`. Kinder einer Taste liegen im Projekt 4 Pixel weiter rechts und unten als im Pool.
- Eine Maske steht an drei Stellen: `.jop`, eigene `.jvi`, Eintrag in der `.jvp`. Ihre Eigenschaften stehen in der `.jvi` (`Source.mask`), Makros aber immer in der `.jop`.
- IDs aus der `.jops` (`Document.reserved`) nie neu vergeben, sie gelten als belegt. Objekte aus der `.jod` nicht löschen oder umbenennen.
- Mehrere Makros eines Ereignisses trennt `|` (`44|13|23`). Kommas stammen aus Pool Maker vor dem 28.12.2026 und werden nur noch gelesen.
- Viele Werte stehen doppelt (Points/OriginalPoints, Left/Transform, Text/Value) und müssen zusammen geändert werden.
- `poolmaker.toml` neben der `.jvp` enthält unsere eigenen Einstellungen: Softkeys, Terminal, 4diac-Ziele.

## Festlegungen

- Der Build bricht bei Fehlern ab, kein "Trotzdem schreiben".
- Die Zahl der Softkeys ist nie fest. Reale und virtuelle Softkeys werden nur in den Projekteinstellungen gewählt.
- Alle Makros eines Ereignisses werden ausgegeben.
- Die Bedienung beschreiben `docs/oberflaeche.md` und `docs/kopieren.md`. Vor Änderungen an der Oberfläche dort nachsehen und sie danach nachführen, auch die englischen Fassungen (`*.en.md`). `README.md` ist englisch, `README.de.md` deutsch.
