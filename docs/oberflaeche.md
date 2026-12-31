# Oberfläche

[English](oberflaeche.en.md)

Start mit `python -m poolmaker.gui [Projekt.jvp]`, unter Windows auch mit `PoolMaker.bat`, unter Linux
mit `PoolMaker.sh`. Eine Projektdatei lässt sich auf die `.bat` ziehen. Beim ersten Start richten beide die
Python-Umgebung in `.venv` ein.

Links steht der Objektbaum, in der Mitte die Maske, rechts die Eigenschaften, unten die Meldungen. Reiter in der
Mitte zeigen außerdem die Vorschau mit Softkeys und eine sortierbare Liste aller Objekte.

- Gezeigt werden die Startwerte des Pools. Was Makros oder das Steuergerät ändern, fehlt.
- Schrift und Rahmen sind eine Näherung, jedes Terminal zeichnet sie etwas anders.
- Nach jeder Änderung wird der ganze Pool neu gebaut und geprüft. Macht eine Änderung den Pool fehlerhaft, wird sie zurückgenommen.
- Auf die Platte kommt erst etwas mit Strg+S. Hat ein anderes Programm die Datei inzwischen geändert, wird nicht gespeichert.
- Der Build bricht bei Fehlern ab und schreibt dann nichts.

## Sprache

*Ansicht > Sprache / Language* schaltet zwischen Deutsch und Englisch um. Das wirkt sofort, Projekt, ungespeicherte
Änderungen und Rückgängig bleiben. Die Wahl wird gemerkt, beim ersten Start gilt die Sprache von Windows.

## Softkeys und Terminal

*Projekt > Einstellungen* ist die einzige Stelle für reale und virtuelle Softkeys, Anordnung, Tasten je Spalte und
die Terminaldatei (siehe [validator.md](validator.md)). Gespeichert wird in `poolmaker.toml` neben dem Projekt. Ohne
Eintrag gilt die Anordnung aus der `JVER.xml`.

- Die Zahl der Softkeys ist nie fest. Der Editor zeigt so viele, wie die Soft Key Mask hat, die Vorschau so viele wie das Terminal.
- Bei zwei Spalten rechts liegen F1 bis F6 außen, F7 bis F12 links daneben.
- **Blättern** nach ISO 11783-6, 4.5.3.5: Passt alles, gibt es keine Blättertasten. Sonst belegen sie die letzten Plätze,
  auf jeder Seite dieselben: 12 reale, davon 2 zum Blättern, 13 Tasten = 10 + 3. Ist in eine Richtung Schluss, ist die
  Taste grau. Wie viele Tasten ein Terminal dafür belegt (0, 1 oder 2), legt der Hersteller fest, Vorgabe ist 2.
- Object Pointer ohne Ziel zeigt der Editor, die Vorschau nicht: in der Maske als kleinen Kreis mit Kreuz, als Softkey
  mit einem grauen Rahmen. Sie lassen sich anklicken und löschen, auch wenn derselbe mehrfach vorkommt, in
  der Maske auch verschieben.
- Die Farbe der Soft Key Mask füllt den ganzen Tastenbereich. Ein Klick auf eine freie Stelle wählt die Soft Key Mask.
- Leere Plätze zählen immer mit, auch am Ende und beim Blättern in der Vorschau. Dieselbe Soft Key Mask behält beim Maskenwechsel ihre Seite.

## Ändern

- Klick auf einen Wert rechts. Felder, die in der VT-Version des Projekts nicht wirken, erscheinen nicht.
- **Farben** öffnen eine Tafel mit allen ISOBUS-Farben und ihren Nummern. Gesperrt sind Farben, die das Terminal nicht
  kann. 16 Farben gibt es doppelt (196 hat denselben Wert wie 12). Das Projekt speichert RGB, beim Bauen wird daraus die
  kleinere Nummer. In der Tafel steht dort "=12", ein Klick wählt die 12. Verschieden sehen beide erst aus, wenn eine
  Colour Map oder Colour Palette nur eine von ihnen ändert.
- **Rahmen einer Taste:** Licht und Schatten kommen von der Rahmenfarbe. Bei Schwarz ist kein Schatten zu sehen.
- **Name und Verweise** (Schrift, Variable, Linienart, Füllung, Eingaberegel, Ziel eines Object Pointers) sind änderbar.
  Bei Masken ändert sich nur der Name, ihre `.jvi` heißt weiter wie bisher.
- **Punkte** eines Polygons als `(x,y)(x,y)(x,y)`, 3 bis 255 Stück, nie negativ. Die Größe folgt daraus.
- **Winkel** in Grad gegen den Uhrzeigersinn: 0 rechts, 90 oben, 180 links. Der Pool kennt nur gerade Zahlen.
- **Linienart:** durchgezogen, gestrichelt und weitere Muster zur Auswahl. Bei "eigenes Muster" kommt eine Zeile mit
  16 Ziffern dazu, 1 für einen Pixel Linie, 0 für eine Lücke.
- **Bargraph:** "Wächst" stellt die Richtung ein, "Nur Strich statt Fläche" zeigt den Wert als Strich.
- **Listen:** Jeder Eintrag ist ein Objekt und hat eine eigene Zeile, "Weiterer Eintrag" hängt einen an, "keine" nimmt ihn heraus.
- **Animation:** Jedes Kind ist ein Bild. Reichte sie bis zum letzten Bild, gilt das auch nach dem Einfügen oder Entfernen.
- **Aux-Zeiger:** Ziel und Art sind wählbar. Bei "das eigene Working Set" muss das Ziel leer sein.

## Verschieben und auswählen

- Im Reiter Maske ziehen, Pfeiltasten (Umschalt: 10 Pixel) oder die Lage eintippen. Umschalt beim Ziehen hält die
  Richtung, Esc bricht ab. Gezogen wird das gewählte Objekt, sonst das äußerste, also die Taste und nicht ihr Text.
- Mehrere wählen: Strg+Klick, Rahmen ab einer freien Stelle (was ganz darin liegt) oder Strg+A. Immer nur Geschwister,
  sonst wanderte ein Kind mit seinem Container doppelt.

## Anlegen und löschen

- Gezeichnetes aus dem Menü *Einfügen* kommt dorthin, wo als Nächstes in die Maske geklickt wird. Elternobjekt wird das
  vorderste Objekt unter dem Klick, das so ein Kind haben darf (Tabelle A.2, VT-Version). Softkeys, Variablen, Schriften,
  Linien und Füllungen entstehen sofort. Ein Object Pointer kommt mit einem Klick auf eine freie Stelle im Tastenbereich
  ans Ende der Soft Key Mask. Ist sie (oder eine Key Group) schon gewählt, entsteht er dort sofort. Was es in der VT-Version des Projekts nicht gibt, fehlt im Menü.
- Schrift und Linienart sind die im Projekt am meisten verwendeten. Bestehende IDs ändern sich nie.
- Entf nimmt die gewählte Stelle heraus. Verwendet das Objekt danach niemand mehr, wird es mit seinem Inhalt gelöscht.
  Schriften, Variablen, Bilder, Makros und Ziele von Zeigern bleiben. Unbenutztes ohne Lage wird direkt gelöscht, Benutztes nicht.
- Kopieren, Nochmal verwenden, Reihe anlegen, in andere Projekte übernehmen: siehe [kopieren.md](kopieren.md).

## Gruppieren und auflösen (Strg+G, Strg+Umschalt+G)

- Gruppieren legt einen Container um die gewählten Geschwister, an die Stelle des vordersten. Auflösen setzt den Inhalt
  an die Stelle des Containers. Die Lage auf der Maske bleibt.
- Überlappen sich Objekte oder schnitt der Container etwas ab, kann sich das Bild ändern. Die Statuszeile sagt es dann.
- Auflösen wird verweigert, wenn der Container versteckt oder leer ist, mehrfach vorkommt, Makros trägt oder von Makros
  oder Zeigern angesprochen wird. Ob das Steuergerät ihn anspricht, sieht Pool Maker nicht.
- In einer Animation geht beides nicht, dort ist jedes Kind ein eigenes Bild.

## Makros

- Jedes Objekt zeigt seine möglichen Ereignisse. Der Wert ist das Makro, „neues Makro anlegen“ legt eines an und springt
  hin. Mehrere je Ereignis laufen in der gezeigten Reihenfolge.
- Im Makro stehen die Befehle mit ihren Werten. Ein Klick auf „Befehl 1“ tauscht, verschiebt oder entfernt ihn. Angeboten
  wird, was es in der VT-Version des Projekts und im Projektformat gibt.
- Fehlt noch ein Ziel, steht dort „fehlt noch“ und unten die Meldung.
- **Attribut ändern** zeigt die Attribute des gewählten Objekts mit Namen. Der neue Wert beginnt mit dem jetzigen und wird
  passend eingegeben: Farbtafel, Auswahl, Winkel, Faktor oder Objekt. Nur lesbare Attribute fehlen, z. B. der Wert eines
  Bargraphs. Dafür gibt es "Zahlenwert ändern".
- Ist der neue Wert ein Objekt, zählt das als Verwendung: Es lässt sich nicht löschen und wird mitkopiert.
- Texte in Befehlen: keine Leerzeichen am Rand, keine Steuerzeichen.

## Masken

- *Einfügen* legt Daten-, Alarm- und Soft Key Masks an, ab VT-Version 4 auch Window Masks und Key Groups. Strg+C/V kopiert eine Maske mit Inhalt, ihre Soft Key Mask bleibt gemeinsam.
- Window Mask und Key Group bekommen gleich einen Text als Namen, die Key Group auch ihre erste Taste. Weitere Tasten
  kommen in die gewählte Key Group.
- Ein freies Fenster hat 1 bis 2 Spalten und 1 bis 6 Zeilen. Die anderen Fenstertypen legen Größe und Inhalt fest, was
  noch fehlt, steht unten als Fehler. Solche Fenster zeichnet das Terminal selbst, im Reiter Maske bleiben sie leer.
- Eine kopierte Window Mask oder Key Group behält Name, Titel und Symbol des Originals. In andere Projekte lassen sich
  beide nicht kopieren.
- Die Startmaske wird am Working Set gewählt.
- Startmaske, verwendete Masken und das Working Set lassen sich nicht löschen, der Grund wird genannt.
- Beim Löschen einer Maske bleibt ihre `.jvi` im Ordner liegen. Vorhandene Dateien werden nie überschrieben.

## Mehrsprachige Pools (Strg+T)

- Kommen Texte aus Ressourcen, steht über der Maske die Auswahl **Poolsprache**. Sie gilt für Maske, Vorschau und den
  Text in den Eigenschaften, dort lässt er sich in dieser Sprache ändern.
- *Projekt > Übersetzungen* zeigt alle Ressourcen mit einer Spalte je Sprache und kann neben dem Fenster offen bleiben.
  Ein Klick zeigt das Objekt in dieser Sprache, ein Doppelklick ändert den Wert. Zeichensätze stehen zur Auswahl.
- Rot: Ein Zeichen gibt es im Zeichensatz der Schrift nicht, oder der Zeichensatz passt nicht zur VT-Version. So lässt
  sich der Pool nicht bauen. In der Standardsprache wird eine solche Eingabe gleich abgelehnt. Gelb: Die Übersetzung fehlt
  oder passt nicht ins Feld.
- Kopien eines Objekts benutzen dieselbe Ressource. Eine Änderung gilt für alle, "(+2)" hinter dem Namen zeigt, wie viele es sind.
- Noch nicht möglich: Ressourcen und Sprachen anlegen oder löschen, Bilder je Sprache tauschen.

## Bilder

- *Einfügen > Bild ...* nimmt PNG, BMP, JPG und GIF. Der Dialog zeigt das Bild wie auf dem Terminal, dazu Größe und KB im
  Pool. Danach in die Maske klicken.
- Das Bild wird auf die gewählte Breite und die ISOBUS-Farben umgerechnet und beim Speichern als `.bmp` in `Images` gelegt.
  Vergrößert wird nie, das macht das Terminal.
- Durchsichtige Stellen werden Farbe 13 (Magenta) mit Transparenz. Mit 2 Farben geht das nicht, dann wird es Weiß.
- RLE wird eingeschaltet, wenn es kleiner ist. Alles lässt sich danach rechts ändern.
- *Bearbeiten > Bild ersetzen ...* tauscht das Bild an allen Stellen. Alte Dateien bleiben liegen.

## Zoom auf 100 %

*Projekt > Zoom aller Objekte auf 100 %*: Manche Projekte enthalten einen Zoomfaktor und krumme Größen (449.999989 statt
450). Der Befehl trägt die ganze Zahl ein, die ohnehin im Pool steht, und setzt den Faktor auf 1. Der Pool ändert sich
dabei nicht, sonst wird abgebrochen.

## Noch nicht möglich

Scaled Graphic und Auxiliary-Objekte lassen sich ansehen und ändern, aber noch nicht neu anlegen.
