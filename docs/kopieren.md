# Kopieren

[English](kopieren.en.md)

Umgesetzt in `poolmaker/copying.py`.

## Worum es geht

Eine Taste ist nie allein: An ihr hängen Text, Schrift, Variable und Makros. Beim Kopieren
muss klar sein, was neu entsteht und was gemeinsam bleibt.

## Drei Aktionen

| Aktion | Ergebnis | Beispiel |
|---|---|---|
| **Kopieren** (Strg+C, Strg+V) | neue, unabhängige Objekte | zweite Taste mit eigenem Text |
| **Nochmal verwenden** (Strg+C, Strg+Umschalt+V) | dasselbe Objekt an einer weiteren Stelle, eine Änderung wirkt überall | `Line_W`, Logo |
| **Reihe anlegen** | mehrere Kopien mit festem Abstand, Nummern zählen weiter | aus `Q01` werden `Q02` bis `Q12` |

Alle drei gelten auch für eine Mehrfachauswahl.

## Was beim Kopieren neu wird

| Objekt | Vorgabe |
|---|---|
| Container, Tasten, Texte, Zahlen, Formen | neu, mit allem Inhalt |
| Schrift, Linie, Füllung, Eingaberegel | bleibt gemeinsam |
| Bilder | bleibt gemeinsam, spart Speicher |
| Makros | bleibt gemeinsam, Ausnahme siehe unten |
| Variablen | **neu** |

- **Variablen:** Nutzen mehrere kopierte Objekte dieselbe Variable (Zahl und Bargraph),
  teilen sich auch die Kopien eine neue. Bliebe die alte, zeigte die Kopie immer denselben
  Wert wie das Original.
- **Makros:** Spricht ein Makro ein mitkopiertes Objekt an, wirkte es weiter auf das
  Original. Es wird dann ebenfalls kopiert, seine Befehle zeigen auf die Kopien.
- **Verweise innerhalb der Auswahl** zeigen in der Kopie auf die Kopien, Verweise nach
  außen bleiben, wie sie sind.
- **Mehrfach enthalten:** Kommt ein Objekt in der Auswahl mehrmals vor, entsteht nur eine
  Kopie, die ebenso oft verwendet wird.

## Namen, IDs, Key Codes

- **Name:** Bei Schriften, Linien, Füllungen und Makros kommt `_2` dazu, ihre Zahlen bedeuten etwas
  (6x8, 25 %). Sonst: Die letzte Zahl zählt weiter, die Stellenzahl bleibt: `Button_I08` wird
  `Button_I09`. Ohne Zahl kommt `_2` dazu. Alles zusammen Kopierte zählt um denselben Schritt,
  damit Taste und Text zueinander passen. Den Schritt geben die gewählten Objekte vor. Ist die Zahl die ID des
  Objekts, steht im neuen Namen die neue ID.
- **ID:** die nächste freie im Bereich des Typs (Startwerte in der `.jot`). Bestehende IDs
  ändern sich nie, das Steuergeräteprogramm verwendet sie.
- **Key Code:** der nächste freie, damit zwei Tasten nicht dasselbe melden.

## Reihe anlegen (Strg+R)

- Anzahl und Abstand einstellen, die Kopien kommen ins selbe Elternobjekt. Vorgabe ist direkt
  darunter. Eine Vorschau zeigt Namen und Texte, eine Warnung, ab wann etwas herausragt.
- Zahlen in Texten zählen mit, wenn sie auch im Namen stehen: `Button_Q01` mit „Q01 12 V“
  ergibt „Q02 12 V“. Gibt es keine solche Zahl, ist die Option aus; eingeschaltet zählt sie
  dann die letzte Zahl in jedem Text.
- Die ganze Reihe ist ein Schritt für Strg+Z.

## Einfügen

- Ein Fenster zeigt, was neu wird und was gemeinsam bleibt. Jede Zeile lässt sich
  umschalten, Enter übernimmt die Vorgabe. Es erscheint nur, wenn Variablen oder Makros
  betroffen sind, und bei „Reihe anlegen“ (Anzahl, Abstand).
- Eingefügt wird an der Mausposition. Steht die Maus nicht im Bild: in einer anderen Maske an
  derselben Stelle, in derselben Maske um 10 Pixel versetzt. Nie in das Original selbst.
- Das Ziel eines Object Pointers bleibt gemeinsam, außer es wird selbst mitkopiert.
- Erlaubt das Ziel ein Objekt nicht (Tabelle A.2, VT-Version), wird nichts eingefügt und
  der Grund genannt.
- Alles zusammen ist ein Schritt für Strg+Z.

## In ein anderes Projekt

Strg+C, das andere Projekt öffnen, Strg+V. Umgesetzt in `poolmaker/transfer.py`.

- **Mit kommt alles, was das Kopierte braucht**, auch die Soft Key Mask einer Maske, das Ziel eines Object
  Pointers und Bilddateien. Schriften, Linien, Füllungen, Bilder und Makros, die es im Ziel gleichwertig
  schon gibt, werden dort benutzt. Variablen entstehen neu, umschaltbar auf die gleichnamige.
- **ID, Name und Key Code bleiben**, wenn sie im Ziel frei sind. Sonst gelten die Regeln von oben.
- **Makroziele außerhalb** (z. B. „Gehe zu Maske“): Gibt es im Ziel ein Objekt mit gleichem Namen und Typ, wird
  es genommen, außer der Name besteht nur aus Typ und ID. Sonst bleibt der Befehl mit „fehlt noch“ stehen. So
  lässt sich der Pool nicht bauen, bis ein Ziel gewählt ist. Masken lassen sich im Fenster mitnehmen.
- Masken bekommen die Maskengröße des Ziels, die Objekte darin behalten ihre Größe.
- Was in der VT-Version des Ziels nicht erlaubt ist, wird mit Begründung abgelehnt.

## Gesperrte IDs

In der `.jops` stehen die selbst angelegten Ordner im Objektbaum, auch mit längst gelöschten Objekten.
Diese IDs gelten als vergeben und werden nie neu benutzt. Die Datei selbst bleibt unverändert.

## Prüfen

- Nach dem Kopieren darf sich kein bestehendes Objekt ändern außer dem Elternobjekt.
- Der Pool bleibt normgerecht, das prüft der eigene Validator.
