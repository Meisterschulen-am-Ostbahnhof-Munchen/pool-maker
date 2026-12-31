# Validator

[English](validator.en.md)

    python -m poolmaker.validate Pool.iop [--vt 4 | --terminal Terminal.txt] [--lang en]

Prüft jede `.iop`, auch ohne Projekt. Liegt die `.iop.h` daneben, stehen die
Objektnamen in den Meldungen. Der Generator prüft seine Ausgabe nach jedem Build
mit der VT-Version des Projekts selbst.

Rückgabe: 0 = keine Fehler, 1 = Fehler, 2 = nicht lesbar. `--lang de` oder `--lang en` legt die
Sprache der Meldungen fest, sonst gilt die von Windows.

## Stufen

| Stufe | Inhalt | Stand |
|---|---|---|
| 1 | Lesbarkeit, Wertebereiche, Verweise | fertig |
| 2 | Eltern-Kind-Beziehungen, Ereignisse, Makros, Verschachtelung, Fenstertypen | fertig |
| 3 | Fähigkeiten des Terminals: Schriften, Farben, Softkeys, Tastenfeld | fertig, nur mit `--terminal` |
| 4 | Pool und Update zusammen prüfen | fertig, nur mit `--update` |

## Prüfung gegen ein Terminal

Eine Textdatei nennt, was das Terminal kann. Die ersten sieben Angaben sind Pflicht:

    vt_version=4
    designator_area_max_x_dots=60     Tastenfeld, mindestens 60x32, ab VT6 60x60
    designator_area_max_y_dots=32
    font_size=7FFF                    hexadezimal, Bit 0 = 8x8 bis Bit 6 = 32x32, Bit 8 = 32x48 bis Bit 14 = 128x192
    font_style=7F                     hexadezimal, Bits wie im Schriftstil
    graphic_type=2                    0 = Schwarzweiß, 1 = 16 Farben, 2 = 256 Farben
    number_virtual_softkeys_max=64    Tasten je Maske, ab VT4 immer 64
    number_physical_softkeys=6        freiwillig: gleichzeitig sichtbare Tasten

Erläuterungen hinter einem Wert gehören in der Datei hinter ein `#`.

| Was | Meldung |
|---|---|
| Farbe, Bildformat, Schriftgröße, Schriftstil oder Zahl der virtuellen Softkeys über dem, was das Terminal kann | Fehler |
| Farbtabelle mit weniger Farben als das Terminal | Fehler |
| Inhalt ragt aus dem Tastenfeld (Working Set, Key, Aux, Labelgrafik) | Warnung, das Terminal schneidet ab |
| Maske mit mehr Tasten als realen Softkeys | Hinweis, es muss geblättert werden |

Virtuelle und reale Softkeys sind zweierlei: Die virtuellen begrenzen, wie viele
Tasten eine Maske haben darf. Die realen sagen nur, wie viele gleichzeitig zu sehen
sind. Geblättert werden kann nur, solange die Maske höchstens so viele Tasten hat, wie
es virtuelle Softkeys gibt. Bei 6 realen und 6 virtuellen
gibt es kein Blättern: Die siebte Taste ist ein Fehler.

Geprüft wird der Pool, wie er in der Datei steht. Skaliert das Steuergerät ihn vor
dem Hochladen, gelten Meldungen zu Tastenfeld und Schriftgröße nur für die
unskalierte Fassung.

Nicht geprüft werden Farben und Schriften, die erst ein Makro oder das Steuergerät setzt.

## Update zur Laufzeit

    python -m poolmaker.validate Pool.iop --update Update.iop [--merged Ergebnis.iop]

Objekte mit gleicher ID werden ersetzt, neue kommen dazu. Geprüft wird erst der
aktive Pool allein, dann das Ergebnis. Das Update darf auf Objekte verweisen, die nur
im aktiven Pool stehen, und umgekehrt (C.2.6).

| Was | Meldung |
|---|---|
| Typwechsel unter gleicher ID (4.6.10.3) | Fehler |
| Jeder Fehler, der erst durch das Update entsteht | Fehler |
| Gleiche ID zweimal im Update | Warnung, die Norm regelt es nicht |
| Aux-Funktion oder Aux-Eingang geändert (J.7.7, J.7.10) | Hinweis auf den nötigen Ablauf |

Ein fehlerhaftes Update löscht im Terminal den ganzen Pool, nicht nur das Update.
`--merged` schreibt das Ergebnis nur, wenn es fehlerfrei ist.

## Wie streng wird geprüft?

- **Fehler:** Der Pool verstößt gegen die Norm, oder ein Terminal kann ihn nicht darstellen. Der Build bricht ab.
- **Warnung:** zulässig oder nicht eindeutig geregelt, aber wahrscheinlich nicht gewollt.
- **Hinweis:** nichts falsch, gut zu wissen.

Wo die Norm Spielraum lässt, gilt:

| Punkt | Meldung | Grund |
|---|---|---|
| Kreise zwischen Containern oder Object Pointern | Fehler | nicht darstellbar, auch wenn kein ausdrückliches Verbot in der Norm steht |
| Eigener Text eines Output oder Input String breiter oder höher als das Feld | Warnung | das Terminal schneidet ab. Mit automatischem Umbruch zählt die Höhe aller Zeilen. Nicht geprüft: Texte aus Variablen, proportionale Schriften |
| Mehr als 30 Ebenen | Warnung | so viele muss ein Terminal ab Version 5 mindestens können (4.6.1.3) |
| Container und Object Pointer, wo Tabelle A.2 sie nicht nennt | Fehler | Tabelle A.2 |
| Herstellerspezifische Ereignisse 240 bis 254 | Warnung | in der Norm vorgesehen |
| Farbtabelle größer als nötig | erlaubt | B.17 |
| Transparenzfarbe zu hoch, Bild aber nicht transparent | Warnung, beim Graphics Context nichts | die Farbe wird nicht benutzt |
| Leere Object Pointer am Ende der Soft Key Mask | zählen nicht als Taste, Warnung bei Überschreitung | belegen keinen Platz (B.5) |
| Ungerade Zahl von Tasten in der Soft Key Mask, ab 3 | Warnung | kein Verstoß. Liegen die Tasten paarweise, bleibt eine ohne Partner. Leere Object Pointer zählen hier mit |
| Herstellerspezifischer Zeichensatz | Warnung | zulässig (Tabelle B.46) |
| Hintergrundfarbe der Aux-Objekte zu hoch | Warnung | |
| Auxiliary Function und Input Type 1 (AUX-O, Typ 29 und 30) ab VT-Version 3 | Fehler | Das Terminal überliest sie, es gilt AUX-N (Typ 31 und 32). In Version 2 ist umgekehrt AUX-N ein Fehler |
| Auxiliary-Funktionsart 31 | Warnung | beschreibt keine Funktion |
| "Attribut ändern" an einem Attribut, das es nicht gibt oder das nur lesbar ist, oder mit unerlaubtem Wert | Fehler | Tabellen in Anhang B |

Die Klauselnummern gehören zu ISO 11783-6:2018. Der Validator ersetzt keine Zertifizierung.

## Prüfung des Validators

`tests/check_validator.py` prüft feste Fälle und 3000 zufällig zerstörte Dateien.
