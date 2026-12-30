# Pool Maker

[Deutsch](README.de.md)

Pool Maker creates, checks and edits object pools for ISOBUS terminals (Virtual Terminal, ISO 11783-6).

[![The Pool Maker window: object tree, mask, properties and messages](docs/Screenshot.en.png)](docs/Screenshot.en.png)

- **Build:** turns a project (`.jvp`, `.jop`, `.jvi`) into an object pool (`.iop`) with a header file (`.iop.h`),
  optionally also constants for 4diac (`.gcf`).
- **Check:** the validator reads any `.iop` and reports errors in plain language, also against the capabilities of a
  particular terminal or together with an update at runtime.
- **Edit:** the user interface shows masks and soft keys as on the terminal. Objects, masks, macros and pictures can be
  created, changed, moved and copied.

The user interface and all messages are available in German and English.

Projects for VT version 2 to 6 are supported.

Pool Maker is an independent project and not a product of any manufacturer.

## Setup

Python 3.11 or later is required. Pool Maker is developed and tested on Windows 11 with Python 3.13.

Double-click `PoolMaker.bat`. On the first start it sets up the Python environment in the `.venv` folder and downloads
the required packages, which takes a few minutes. By hand:

    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt

On Linux, `PoolMaker.sh` sets itself up on the first start (internet connection required). Run this once in a terminal

    ./PoolMaker.sh --menue

to add Pool Maker to the application menu. After that, one click is enough. Repeat the command if you move the folder.

## Usage

    PoolMaker.bat [Project.jvp]                                 user interface
    ./PoolMaker.sh [Project.jvp]                                user interface on Linux
    .venv\Scripts\python -m poolmaker Project.jvp -o Pool.iop   build
    .venv\Scripts\python -m poolmaker.validate Pool.iop         check

If the pool contains errors, nothing is written. To create an example to try out, run

    .venv\Scripts\python tests/example.py examples

Messages appear in the Windows language, `--lang de` or `--lang en` overrides it. In the user interface the language is
switched under *View > Sprache / Language*.

The user interface cannot create a new, empty project yet. The dimensions of mask and soft keys come from the
`JVER.xml` next to the project. If it is missing, they belong in the `poolmaker.toml` there:

    [display]
    mask_width = 480
    mask_height = 480
    key_width = 80
    key_height = 80

More: [user interface](docs/oberflaeche.en.md), [copying](docs/kopieren.en.md), [validator](docs/validator.en.md).

## Multilingual pools

Texts, character sets and pictures can come from the resources (`.jrc`) of the project, with one value per language. The
build then writes the complete pool in the default language (`Pool.iop`) and one small file per further language
(`Pool_en.iop`, `Pool_fr.iop` ...) that contains only the objects depending on the language. The control unit loads it as
an update after a language change. Every language is checked together with the complete pool.

- If a character does not exist in the character set of the font, for example "²" in Cyrillic, the build stops.
- Latin 2, Latin 4, Cyrillic and Greek are only available from VT version 4.
- An empty translation and a language missing from the list of the working set give a warning.

In the user interface, "Pool language" shows any of the languages, *Project > Translations* opens the table of all texts.

## Output for 4diac

The `poolmaker.toml` next to the project takes one section per target folder:

    [[4diac]]
    folder = "../4diac/const"       # relative to poolmaker.toml
    name = "MyPool"
    package = "const::pool"

The build creates the `.gcf` files there. Details are at the beginning of `poolmaker/gcf.py` (in German).

## Limits

- The validator is no substitute for certification. Test the pool on the real terminal before use.
- The standard is not included. Only clause and table numbers from ISO 11783-6:2018 are mentioned.
- What cannot be created yet is listed at the end of [docs/oberflaeche.en.md](docs/oberflaeche.en.md).

## Contributing and reporting errors

Please report errors in Pool Maker as an issue, in German or English, if possible with a small project that shows the
error. Errors in other programs belong to their manufacturer, not here. Report security problems privately, see
[SECURITY.md](SECURITY.md). Comments in the code are in German.

## License

EPL-2.0, with GPL-2.0 or later as Secondary License, see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).
The packages used and their licenses are listed in [sbom.cdx.json](sbom.cdx.json) (CycloneDX).

Copyright (c) 2026 Franz Höpfinger, Meisterschulen am Ostbahnhof, München
