# Pool Maker

<img width="1402" height="892" alt="image" src="docs/Screenshot.png" />


Pool Maker erzeugt, prüft und bearbeitet Object Pools für ISOBUS-Terminals (Virtual Terminal, ISO 11783-6).

- **Bauen:** aus einem Projekt (`.jvp`, `.jop`, `.jvi`) wird ein Object Pool (`.iop`) mit Kopfdatei (`.iop.h`),
  auf Wunsch auch Konstanten für 4diac (`.gcf`).
- **Prüfen:** Der Validator liest jede `.iop` und meldet Fehler im Klartext, auch gegen die Fähigkeiten eines
  bestimmten Terminals oder zusammen mit einem Update zur Laufzeit.
- **Bearbeiten:** Die Oberfläche zeigt Masken und Softkeys wie auf dem Terminal. Objekte, Masken, Makros und Bilder
  lassen sich anlegen, ändern, verschieben und kopieren.

Unterstützt werden Projekte für VT-Version 3 bis 6, der Validator prüft Version 2 bis 6.

Pool Maker ist ein unabhängiges Projekt und kein Produkt eines Herstellers.

## Einrichten

Nötig ist Python ab 3.11. Entwickelt und geprüft wird unter Windows 11 mit Python 3.13.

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

Ein neues, leeres Projekt kann die Oberfläche noch nicht anlegen. Die Maße von Maske und Softkeys kommen aus der
`JVER.xml` neben dem Projekt. Fehlt sie, gehören sie in die `poolmaker.toml` daneben:

    [display]
    mask_width = 480
    mask_height = 480
    key_width = 80
    key_height = 80

Mehr dazu: [Oberfläche](docs/oberflaeche.md), [Kopieren](docs/kopieren.md), [Validator](docs/validator.md).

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
Programmen gehören zu deren Hersteller, nicht hierher.

## Lizenz

EPL-2.0, mit GPL-2.0 oder neuer als Secondary License, siehe [LICENSE](LICENSE) und [NOTICE.md](NOTICE.md).

Copyright (c) 2026 Franz Höpfinger, Meisterschulen am Ostbahnhof, München
