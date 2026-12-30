# Pool Maker

[English](README.md)

Pool Maker erzeugt, prüft und bearbeitet Object Pools für ISOBUS-Terminals (Virtual Terminal, ISO 11783-6).

[![Das Fenster von Pool Maker: Objektbaum, Maske, Eigenschaften und Meldungen](docs/Screenshot.png)](docs/Screenshot.png)

- **Bauen:** aus einem Projekt (`.jvp`, `.jop`, `.jvi`) wird ein Object Pool (`.iop`) mit Kopfdatei (`.iop.h`),
  auf Wunsch auch Konstanten für 4diac (`.gcf`).
- **Prüfen:** Der Validator liest jede `.iop` und meldet Fehler im Klartext, auch gegen die Fähigkeiten eines
  bestimmten Terminals oder zusammen mit einem Update zur Laufzeit.
- **Bearbeiten:** Die Oberfläche zeigt Masken und Softkeys wie auf dem Terminal. Objekte, Masken, Makros und Bilder
  lassen sich anlegen, ändern, verschieben und kopieren.

Oberfläche und Meldungen gibt es auf Deutsch und Englisch.

Unterstützt werden Projekte für VT-Version 2 bis 6.

Pool Maker ist ein unabhängiges Projekt und kein Produkt eines Herstellers.

## Einrichten

Nötig ist Python ab 3.11. Entwickelt und geprüft wird unter Windows 11 mit Python 3.13.

`PoolMaker.bat` doppelklicken. Beim ersten Start richtet sie die Python-Umgebung im Ordner `.venv` ein und lädt die
nötigen Pakete, das dauert ein paar Minuten. Von Hand geht es so:

    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt

Unter Linux richtet sich `PoolMaker.sh` beim ersten Start selbst ein (Internet nötig). Einmal im Terminal

    ./PoolMaker.sh --menue

legt Pool Maker ins Anwendungsmenü. Danach genügt ein Klick. Wird der Ordner verschoben, den Befehl wiederholen.

## Benutzen

    PoolMaker.bat [Projekt.jvp]                                 Oberfläche
    ./PoolMaker.sh [Projekt.jvp]                                Oberfläche unter Linux
    .venv\Scripts\python -m poolmaker Projekt.jvp -o Pool.iop   bauen
    .venv\Scripts\python -m poolmaker.validate Pool.iop         prüfen

Enthält der Pool Fehler, wird nichts geschrieben. Ein Beispiel zum Ausprobieren erzeugt

    .venv\Scripts\python tests/example.py beispiele

Die Meldungen kommen in der Sprache von Windows, `--lang de` oder `--lang en` legt sie fest. In der Oberfläche wird unter
*Ansicht > Sprache / Language* umgeschaltet.

Ein neues, leeres Projekt kann die Oberfläche noch nicht anlegen. Die Maße von Maske und Softkeys kommen aus der
`JVER.xml` neben dem Projekt. Fehlt sie, gehören sie in die `poolmaker.toml` daneben:

    [display]
    mask_width = 480
    mask_height = 480
    key_width = 80
    key_height = 80

Mehr dazu: [Oberfläche](docs/oberflaeche.md), [Kopieren](docs/kopieren.md), [Validator](docs/validator.md).

## Mehrsprachige Pools

Texte, Zeichensätze und Bilder können aus den Ressourcen (`.jrc`) des Projekts kommen, mit einem Wert je Sprache. Der
Build schreibt dann den ganzen Pool in der Standardsprache (`Pool.iop`) und zu jeder weiteren Sprache eine kleine Datei
(`Pool_en.iop`, `Pool_fr.iop` ...) nur mit den Objekten, die von der Sprache abhängen. Das Steuergerät lädt sie nach
einem Sprachwechsel als Update nach. Geprüft wird jede Sprache zusammen mit dem ganzen Pool.

- Gibt es ein Zeichen im Zeichensatz der Schrift nicht, zum Beispiel "²" bei Kyrillisch, bricht der Build ab.
- Latin 2, Latin 4, Kyrillisch und Griechisch gibt es erst ab VT-Version 4.
- Eine leere Übersetzung und eine Sprache, die in der Liste des Working Set fehlt, ergeben eine Warnung.

In der Oberfläche zeigt die Auswahl "Poolsprache" jede Sprache, *Projekt > Übersetzungen* öffnet die Tabelle aller Texte.

## Ausgabe für 4diac

In die `poolmaker.toml` neben dem Projekt gehört ein Abschnitt je Zielordner:

    [[4diac]]
    folder = "../4diac/const"       # relativ zur poolmaker.toml
    name = "MeinPool"
    package = "const::pool"

Beim Bauen entstehen dort die `.gcf`. Einzelheiten stehen am Anfang von `poolmaker/gcf.py`.

## Grenzen

- Der Validator ersetzt keine Zertifizierung. Den Pool vor dem Einsatz am echten Terminal prüfen.
- Die Norm liegt nicht bei. Genannt werden nur Klausel- und Tabellennummern aus ISO 11783-6:2018.
- Was sich noch nicht anlegen lässt, steht am Ende von [docs/oberflaeche.md](docs/oberflaeche.md).

## Fehler melden

Fehler in Pool Maker bitte als Issue melden, möglichst mit einem kleinen Projekt, das den Fehler zeigt. Fehler in anderen
Programmen gehören zu deren Hersteller, nicht hierher. Sicherheitslücken bitte vertraulich melden, siehe
[SECURITY.md](SECURITY.md).

## Lizenz

EPL-2.0, mit GPL-2.0 oder neuer als Secondary License, siehe [LICENSE](LICENSE) und [NOTICE.md](NOTICE.md).
Die verwendeten Pakete und ihre Lizenzen stehen in [sbom.cdx.json](sbom.cdx.json) (CycloneDX).

Copyright (c) 2026 Franz Höpfinger, Meisterschulen am Ostbahnhof, München
