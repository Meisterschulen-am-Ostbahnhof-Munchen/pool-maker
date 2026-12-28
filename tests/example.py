"""Beispielprojekt fuer die Pruefungen, vollstaendig aus unseren eigenen Vorgaben erzeugt.

    python tests/example.py <Ordner>          # legt die Projekte der Pruefungen dort an

Zuerst entsteht ein leeres Projekt aus Working Set und Datenmaske, alles Weitere legt Document an,
also derselbe Weg wie in der Oberflaeche.
"""
import sys
import uuid
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from poolmaker import pictures  # noqa: E402
from poolmaker.document import Document  # noqa: E402
from poolmaker.edit import replace_values  # noqa: E402
from poolmaker.objects import NAME, references  # noqa: E402
from poolmaker.templates import GREY, Raw, coded, properties  # noqa: E402

MASK, KEY = 480, 80
VERSION = 'ProductVersion="5.7.2.6664"'  # fehlt sie in einer Datei, gilt das Projekt als veraltet
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_PLATFORM = {2: 6, 3: 8, 4: 9, 5: 14, 6: 15}


def _sheet(name: str, values: dict, tabs: str) -> list[str]:
    return [f'{tabs}<PropertySheet Name="{name}">', *properties(values, tabs + "\t"), f"{tabs}</PropertySheet>"]


def _view(oid: int, kind: int, pool: str, active: int) -> bytes:
    """Leere .jvi. kind: 1 = Datenmaske, 3 = Working Set."""
    side = MASK if kind == 1 else KEY
    general = {
        "ObjectID": oid, "MaskType": kind, "Titel": Raw(), "RelatedObjectPool": f".\\{pool}", "Width": side, "Height": side, "BackColor": GREY,
        "SoftKeyMask": -1, "ActiveMask": active, "ActiveMaskExtended": -1, "Selectable": 1, "Languages": "en;de",
        "AlarmPriority": 1, "AcusticSignal": 1, "Available": 1, "Transparent": 1, "CellFormat": 1, "WindowType": 0,
        **dict.fromkeys(("WindowNameObjectID", "KeyGroupNameObjectID", "WindowTitleObjectID", "WindowIconObjectID", "WindowRefObjectID1",
                         "WindowRefObjectID2"), -1), "DisplayType": 1, "ScalingAspectRatioMode": 1, "EnableScrolling": 0}
    layout = {"GridVisible": 1, "SnapToGrid": 0, "AngleSnap": 1, "RulerVisible": 1, "VerticalSpacing": 10, "HorizontalSpacing": 10,
              "GridColor": 0x808080, "MagnificationX": 100, "MagnificationY": 100}
    lines = [f'<JetView-Document Version="0" ObjectPoolVersion="3.0" {VERSION}>', "\t<PropertySheets>", *_sheet("General", general, "\t\t"),
             *_sheet("Image", {"ObjectID": -1}, "\t\t"), *_sheet("Layout", layout, "\t\t"), "\t</PropertySheets>",
             "\t<Components>", "\t</Components>", "</JetView-Document>"]
    return (_XML + "\n".join(lines)).encode("utf-8")


def _entry(cls: str, oid: int, name: str, kind: int) -> list[str]:
    return [f'\t\t<Object Class="{cls}" Name="" ObjectName="{name}" Pinned="FALSE" JVS-ID="{oid}">',
            *_sheet("Model", {"MaskType": kind, "Path": f".\\{name}.jvi", "Comment": coded("")}, "\t\t\t"), "\t\t</Object>"]


def empty(folder: Path, vt=4, name="DefaultPool") -> Path:
    """Das kleinste Projekt: ein Working Set und eine leere Datenmaske."""
    folder.mkdir(parents=True, exist_ok=True)
    start = 1000
    pool = f"{name}.jop"
    (folder / "WorkingSet_0.jvi").write_bytes(_view(0, 3, pool, start))
    (folder / "DataMask_M1.jvi").write_bytes(_view(start, 1, pool, -1))
    lines = [f'<JetView-ObjectPool Version="3.0" {VERSION}>', "\t<Objects>", *_entry("CWorkingSet", 0, "WorkingSet_0", 3),
             *_entry("CDataMask", start, "DataMask_M1", 1), "\t</Objects>", "</JetView-ObjectPool>"]
    (folder / pool).write_bytes((_XML + "\n".join(lines)).encode("utf-8"))
    ids = (uuid.uuid5(uuid.NAMESPACE_URL, f"{name}{number}") for number in range(6))  # immer dieselben
    (folder / f"{name}.jvp").write_bytes(f"""<?xml version="1.0" encoding="utf-8"?>
<JetView-Project {VERSION} PlatformID="{_PLATFORM[vt]}" Flags="0" StartPage=".\\DataMask_M1.jvi" StartPageExtended="" NeedsWorkingSet="1" NeedsStartPage="1">
  <Item NodeName="Languages" guid="{next(ids)}" />
  <Item NodeName="Resources" guid="{next(ids)}">
    <Item Path=".\\Devices_{name}.jrc" guid="{next(ids)}" Flags="0" ResourceNamespace="Devices_{name}" ResourceFileType="Hardware Resource" />
  </Item>
  <Item NodeName="Visualisation" guid="{next(ids)}">
    <Item Path=".\\WorkingSet_0.jvi" guid="{next(ids)}" Flags="0" />
    <Item Path=".\\DataMask_M1.jvi" guid="{next(ids)}" Flags="0" />
  </Item>
</JetView-Project>""".encode("utf-8"))
    (folder / "JVER.xml").write_text(f"""<JVER-Project><DisplaySettings>
\t<Orientation>6</Orientation><Order>1</Order><NavigationKeys>0</NavigationKeys><NoOfSoftKeysPerLine>6</NoOfSoftKeysPerLine>
\t<KeyWidth>{KEY}</KeyWidth><KeyHeight>{KEY}</KeyHeight><MaskWidth>{MASK}</MaskWidth><MaskHeight>{MASK}</MaskHeight>
</DisplaySettings></JVER-Project>""", encoding="utf-8")
    return folder / f"{name}.jvp"


def _drop() -> Image.Image:
    image = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    ImageDraw.Draw(image).polygon([(20, 2), (34, 26), (20, 38), (6, 26)], fill=(0, 0, 255, 255))
    return image


def build(folder: Path, vt=4) -> Path:
    """Projekt mit jeder Objektart, die sich anlegen laesst, Softkeys und einem Bild.

    check_gui.py bedient die erste Maske mit der Maus und verlaesst sich auf Namen und Lage der Objekte.
    """
    document = Document(empty(folder, vt))
    root, first = 0, 1000

    def add(key, parent, x=0, y=0, name=None, size=None, text=None, **refs):
        oid = document.insert(key, parent, x, y)
        if name:
            document.change(oid, NAME, name)
        for prop, value in (*zip(("width", "height"), size or ()), *([("text", text)] if text else ())):
            document.change(oid, next(f for f in document.fields(oid) if f.key == prop), str(value))
        for field in references(document, oid):
            if field.key in refs:
                document.change(oid, field, dict(field.choices)[str(refs[field.key])])
        return oid

    def button(name, parent, x, y):
        oid = add("CButton", parent, x, y, name, (160, 80))
        add("COutputText", oid, 72, 50, f"OutputString_{name}", (80, 20), name.split("_")[1])
        return oid

    def rows(oid, what):
        return [row.field for row in document.rows(oid) if row.field and row.field.part and row.field.part[0] == what]

    def go_to(name, target, *buttons):
        """Makro, das auf eine Maske umschaltet, am Loslassen der Tasten."""
        macro = add("CMacro", None, name=name)
        document.change(macro, rows(macro, "command")[-1], "Maske wechseln")
        for number in range(len(rows(macro, "param"))):  # neu lesen, die Auswahl haengt von den Werten davor ab
            field = rows(macro, "param")[number]
            wanted = [text for _, text in field.choices if text in (target, "WorkingSet_0")]
            document.change(macro, field, wanted[0])
        for oid in buttons:
            document.change(oid, next(f for f in rows(oid, "event") if f.part[1] == 25), name)

    add("COutputText", root, 2, 30, "OutputString_Name", (76, 20), "Pool")
    value, text = add("CNumberVariable", None, name="NumberVariable_Wert"), add("CStringVariable", None, name="StringVariable_Text")
    document.change(value, next(f for f in document.fields(value) if f.key == "value"), "42")
    fill = add("CFillStyle", None, name="FillAttributes_Weiss")
    second = add("CDataMask", None, name="DataMask_M2")
    third = add("CDataMask", None, name="DataMask_M3")
    add("COutputText", third, 10, 10, "OutputString_M3", text="Maske 3")
    alarm = add("CAlarmMask", None, name="AlarmMask_A1")
    add("COutputText", alarm, 100, 100, "OutputString_Alarm", text="Alarm")

    for name, count, users in (("SoftKeyMask_S1", 12, (first, second)), ("SoftKeyMask_S2", 2, (alarm,))):
        keys = add("CSoftKeyMask", None, name=name)
        for index in range(1, count + 1):
            label = f"SoftKey_{'F' if count == 12 else 'A'}{index}"
            add("COutputText", add("CSoftKey", keys, name=label), 5, 25, f"OutputString_{label}", (60, 20), label[8:])
        for mask in users:
            document.change(mask, next(f for f in references(document, mask) if f.key == "soft_key_mask"), name)

    # Erste Maske: links fuenf Zeilen mit Werten, rechts Tasten
    box = add("CGroup", first, 320, 0, "Container_B", (160, 160))
    left, right = button("Button_A1", box, 0, 0), button("Button_A2", box, 0, 80)
    go_to("Macro_Zu_M1", "DataMask_M1", left)
    go_to("Macro_Zu_M2", "DataMask_M2", right)
    document.reuse([(box, 320, 0)], second, 320, 0)
    line = add("CLine", first, 0, 80, "Line_W", (240, 1))
    for y in (160, 240, 320, 400):
        document.reuse([(line, 0, y)], first, 0, y)
    for index in (1, 2):
        add("COutputNumber", first, 0, 80 * index - 78, f"OutputNumber_N{index}", (200, 40),
            **({"variable": value} if index == 2 else {}))
        add("COutputText", first, 0, 80 * index - 22, f"OutputString_OutputNumber_N{index}", (200, 20), f"Wert {index}")
    add("CInputNumber", first, 0, 244, "InputNumber_I1", (200, 40), variable=value)
    add("CInputText", first, 0, 324, "InputString_S1", (200, 40), variable=text)
    add("COutputText", first, 0, 404, "OutputString_S2", (200, 40), variable=text)
    button("Button_L1", first, 300, 280)
    pointer = add("CPointer", first, 320, 180, "ObjectPointer_P1")
    document.change(pointer, references(document, pointer)[0], "OutputNumber_N1")

    # Zweite Maske: Formen, Anzeigen und ein Bild
    go_to("Macro_Zu_M3", "DataMask_M3", button("Button_A3", second, 320, 160))
    for key, x, y in (("CRectangle", 10, 10), ("CEllipse", 130, 10), ("CPolygon", 230, 10), ("CMeter", 10, 100), ("CArc", 150, 100),
                      ("Bargraph", 10, 260)):
        add(key, second, x, y, variable=value, fill=fill)
    document.insert_picture(pictures.prepare(_drop(), "Tropfen", 40, 8, True), second, 230, 260)

    # Dritte Maske: Eingaben mit Auswahl. Fenster, Tastengruppe und Animation gibt es erst in spaeteren VT-Versionen
    font = next(oid for oid, src in document.sources.items() if src.cls == "CFontStyle")
    add("CCheckBox", third, 10, 60, "InputBoolean_J1", foreground=font)
    entries = [add("COutputText", None, name=f"OutputString_L{number}", text=f"Wahl {number}") for number in (1, 2)]
    for key, y in (("CInputList", 110), *((("COutputList", 160),) if vt >= 4 else ())):
        oid = add(key, third, 10, y, f"{key[1:]}_L1")
        for entry in entries:
            document.change(oid, next(f for f in references(document, oid) if f.slot == len(document.objects[oid]["items"])), document.name(entry))
    dotted = add("CLineStyle", None, name="LineAttributes_Muster")
    document.change(dotted, next(f for f in document.fields(dotted) if f.prop == "Style"), "eigenes Muster")
    document.change(add("CLine", third, 10, 220, "Line_Muster", (200, 1)), references(document, max(
        oid for oid, src in document.sources.items() if src.name == "Line_Muster"))[0], "LineAttributes_Muster")
    if vt >= 4:
        add("COutputNumber", add("CWindowMask", None, name="WindowMask_W1"), 5, 5, "OutputNumber_W1")
        add("CKeyGroup", None, name="KeyGroup_K1")
    if vt >= 5:
        film = add("CAnimation", third, 250, 60, "Animation_B1")
        add("CRectangle", film, 0, 0, "Rectangle_B1", (90, 90))
        add("CEllipse", film, 0, 0, "Ellipse_B2", (90, 90))
    document.save()
    _zoom(document, [oid for oid, src in document.sources.items() if src.name in (
        "OutputNumber_N1", "OutputNumber_N2", "InputNumber_I1", "InputString_S1")])
    return document.path


def _zoom(document, oids: list[int]):
    """Als haette jemand mit der Maus daran gezogen: die Breite liegt knapp neben der ganzen Zahl."""
    jop = document.path.with_suffix(".jop")
    data = jop.read_bytes()
    for oid in oids:
        data = replace_values(data, oid, {"Width": f"{document.objects[oid]['width'] - 1}.999989"})
    jop.write_bytes(data)


def workspaces(folder: Path):
    """Die Projekte, mit denen die Pruefungen arbeiten: je VT-Version ein gefuelltes und ein fast leeres."""
    for name, vt in (("Workspace", 4), ("Workspace_VT2", 2), ("Workspace_VT3", 3), ("Workspace_VT5", 5), ("Workspace_VT6", 6)):
        build(folder / name / "DefaultPool", vt)
    document = Document(empty(folder / "Workspace_Empty" / "DefaultPool"))
    document.insert("COutputText", 0, 2, 30)  # ein Working Set braucht mindestens ein Kind
    document.save()


if __name__ == "__main__":
    workspaces(Path(sys.argv[1]))
