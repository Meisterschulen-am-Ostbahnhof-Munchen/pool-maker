"""Neue Objekte als XML fuer die .jop: unsere Vorgaben je Klasse, daraus entsteht der Text."""
from __future__ import annotations

from base64 import b64encode
from functools import lru_cache
from xml.sax.saxutils import quoteattr

BLACK, GREY, WHITE, RED = 0, 0x999999, 0xFFFFFF, 0x0000FF  # wie im Projekt: Blau, Gruen, Rot


class Raw(str):
    """Steht im Projekt als CDATA."""


def coded(text: str) -> Raw:
    """Texte stehen im Projekt als Base64 von UTF-16 mit Null am Ende."""
    return Raw(b64encode((text + "\0").encode("utf-16-le")).decode("ascii"))


def corners(width: int, height: int) -> str:
    return f"(0,0)({width},0)({width},{height})(0,{height})"


def _shape(points: str) -> dict:
    return {"Points": points, "OriginalPoints": points}


def _size(width: int, height: int) -> dict:
    return {"Width": width, "Height": height}


_NOTE = {"Comment": coded("")}
_SHOWN = {"Visible": 1, "Locked": 0, **_NOTE, "Disabled": 0}
_SHARED = {**_SHOWN, "ExternalReferenceAllowed": 0}
_ROTATION = {"PenJoinStyle": 0, "RotationAngle": "0.000000"}
_IDENTITY = "".join(f"({value:.16f})" for value in (1, 0, 0, 0, 1, 0))


def _format(text: str, right: bool) -> dict:
    """Was Texte und Zahlen gemeinsam haben, ob Ausgabe oder Eingabe."""
    return {"Text": coded(text), "ResourceID": "", "AlignH": 2 if right else 0, "AlignV": 0, "WrapOnHyphen": 0, "Numeric": int(right),
            "Offset": 0, "Scale": 1, "FormatType": 0, "FormatString": 0, "NoOfDecimals": 0, "SetLengthAsMaximumLength": 0,
            "StringLength": 4, "LeadingZeros": 0, "ZeroAsBlank": 0, "Truncate": 0, **_size(100, 20)}


def _output(text: str, number=False) -> dict:
    return {**_format(text, number), "Value": coded(text), "MultiLine": 1, "WordBreak": 0, "Appearance": 0, "ControlType": 0,
            "Transparent": 1, "BkColor": WHITE, "RoundEdgeRadius": 0, **(_SHOWN if number else _SHARED)}


def _input(text: str, number=False) -> dict:
    return {**_format(text, number), "Value": str(coded(text)), "Multiline": 1, "Wordbreak": int(number), "BackColor": WHITE, "BackMode": 2,
            "BorderStyle": 2, "RoundEdgeRadius": "0.000000", "InputDlgFlags": 0, "InputDlgTitle": Raw(), "InputDlgLabel": Raw(),
            "InputDlgResourceID": Raw(), "MinValue": 0, "MaxValue": 65535, "Enabled": 1, "RealTimeDataInput": 0,
            **(_SHOWN if number else _SHARED)}


def _rectangle(width: int, height: int) -> dict:
    return {**_shape(corners(width, height)), **_size(width, height), "LineSupression": "0000", "RoundEdgeRadius": 0, "Transform": _IDENTITY}


def _bar(kind: int, ticks: int, target: int | None) -> dict:
    """Blatt fuer beide Bargraphs. target: Zielwert, None ohne Ziellinie."""
    return {"Type": kind, "Tag": Raw(), "Min": Raw(0), "Max": Raw(100), "PosVal": Raw(0), "TargetVal": Raw(target or 0),
            "ShowTargetLine": int(target is not None), "TargetLineColor": RED, "TargetLineWidth": 0,
            "Color": BLACK, "FillType": 0, "BackMode": 1, "BackColor": WHITE, "ShowBorder": 1,
            "ShowTicks": int(ticks > 0), "NoOfTicks": ticks, "TickColor": BLACK, "TickLength": 7, "TickWidth": 0,
            "StartAngle": -30, "EndAngle": 210, "PosValVariableObjectID": -1, "TargetValVariableObjectID": -1,
            "MinValVarObjectID": -1, "MaxValVarObjectID": -1, "VariableUpdateInterval": 0}


# Schluessel: (Klasse, Name in Masken oder None, Eigenschaften ohne Blatt, Blaetter)
_OBJECTS: dict[str, tuple[str, str | None, dict, dict[str, dict]]] = {
    "CGroup": ("CGroup", "Group", {}, {"Group": {"Hidden": 0, "ClipsChildren": 1, **_size(160, 80), **_SHARED}}),
    "CButton": ("CButton", "Button", {}, {"Button": {
        "KeyCode": 1, "Hotkey": 0, "Enabled": 1, "Latchable": 0, "Latched": 0, "BackColor": GREY, "TransparentBackground": 0,
        "BorderColor": GREY, "NoBorder": 0, "SuppressBorder": 0, "3DStyle": 0, "RoundEdgeRadius": 0, "AutoAdjustTextarea": 0,
        **_size(100, 50), **_SHOWN}}),
    "CSoftKey": ("CSoftKey", "SoftKey", {}, {"SoftKey": {
        "KeyCode": 1, "Hotkey": 0, "BackColor": GREY, **_size(80, 80), "Visible": 1, **_NOTE, "Disabled": 0, "ExternalReferenceAllowed": 0}}),
    "COutputText": ("COutputText", "Text", {}, {"Text": _output("Text")}),
    "COutputNumber": ("COutputNumber", "Text", {}, {"Text": _output("0", number=True)}),
    "CInputText": ("CInputText", "Edit", {}, {"EditBox": _input("abc")}),
    "CInputNumber": ("CInputNumber", "Edit", {}, {"EditBox": _input("0", number=True)}),
    "CCheckBox": ("CCheckBox", "Checkbox", {}, {"Checkbox": {
        "Text": coded(""), "ResourceID": "", "3DStyle": 1, "BackColor": WHITE, "Fixed-Size": 0, "RoundEdgeRadius": "0.000000", "checked": 0,
        "Offset": 0, "Scale": "", "FormatType": 0, "FormatString": 0, "NoOfDecimals": 0, "Value": coded(""), "SetLengthAsMaximumLength": 0,
        "StringLength": 0, "Enabled": 1, "LeadingZeros": 0, "ZeroAsBlank": 0, "Truncate": 0, "RealTimeDataInput": 0, **_size(30, 30), **_SHOWN}}),
    "CInputList": ("CInputList", "InputList", {}, {"InputList": {
        "ListIndex": 0, "Enabled": 1, "RealTimeDataInput": 0, **_size(120, 30), **_SHOWN}}),
    "COutputList": ("COutputList", "OutputList", {}, {"OutputList": {"ListIndex": 0, **_size(120, 30), **_SHARED}}),
    "CAnimation": ("CAnimation", "Animation", {}, {"Animation": {
        "Enabled": 1, "RefreshInterval": 500, "IndexShown": 0, "IndexFirstChild": 0, "IndexLastChild": 0, "IndexDefaultChild": 0,
        "SequenceType": 1, "DisableBehaviour": 0, **_size(100, 100), "Visible": 1, "Locked": 0, **_NOTE, "ExternalReferenceAllowed": 0}}),
    "CRectangle": ("CRectangle", "Rectangle", {}, {"Rectangle": {**_rectangle(100, 60), **_SHARED}}),
    "CEllipse": ("CEllipse", "Ellipse", {}, {"Ellipse": {"Type": 0, "StartAngle": 0, "EndAngle": 0, **_size(60, 60), **_SHARED}}),
    "CLine": ("CLine", "Line", {}, {"Line": {**_shape("(0,0)(100,1)"), **_ROTATION, **_SHARED}}),
    "CPolygon": ("CPolygon", "Polygon", {}, {"Polygon": {**_shape("(20,0)(40,40)(0,40)"), **_ROTATION, **_SHARED}}),
    "CMeter": ("CMeter", "Meter", {}, {"Meter": {
        "MinValue": 0, "MaxValue": 100, "Value": 0, "StartAngle": -30, "EndAngle": 210, "DeflectionDirection": 1,
        "NeedleColor": BLACK, "NeedleWidth": 1, "NeedlePos": 0, "DrawArc": 1, "DrawTicks": 1, "NoOfTicks": 9, "ArcAndTickColor": BLACK,
        "DrawBorder": 0, "BorderColor": BLACK, "BackMode": 1, "BackColor": WHITE, **_size(120, 120), **_SHOWN}}),
    "Bargraph": ("CRectangle", "Rectangle", {}, {"Rectangle": {**_rectangle(160, 24), **_SHOWN}, "Bargraph": _bar(3, 10, None)}),
    "CArc": ("CArc", "Arc", {}, {"Arc": {"StartAngle": -30, "EndAngle": 210, "ArcWidth": 30, **_size(120, 120), **_SHOWN},
                                 "Bargraph": _bar(7, 0, 50)}),
    "CPointer": ("CPointer", "Pointer", {}, {"Pointer": _SHARED}),
    "CImage": ("CImage", "Image", {}, {"Image": {  # Datei, Groesse und Farbtiefe traegt pictures.py ein
        "Path": Raw(), "ResourceID": "", "BitPerPixel": 1, "Encoding": 0, "Extended": 0, "RealImageWidth": 1, "RealImageHeight": 1,
        "Retain Aspect Ratio": 1, "RotationAngle": "0.000000", "Transparency": 0, "TransColor": 0xFF00FF, "IsFlashing": 0,
        "ControlType": 0, **_size(1, 1), **_SHARED}}),
    "CNumberVariable": ("CNumberVariable", None, {"Group": "", **_NOTE}, {"NumberVariable": {"Value": 0}}),
    "CStringVariable": ("CStringVariable", None, {"Group": "", **_NOTE}, {"StringVariable": {
        "Value": coded("Text"), "Length": 4, "ResourceID": "NULL: none"}}),
    "CFontStyle": ("CFontStyle", None, {}, {"Font": {
        "Name": "Lucida Console", "Size": 12, "Width": 12, "Height": 16, "PointWidth": 9, "Color": BLACK, "Weight": 400, "Italic": 0,
        "Underline": 0, "Strikeout": 0, "Inverted": 0, "FlashInverted": 0, "FlashHidden": 0, "Proportional": 0, "ISOFontType": 0,
        "ResourceID": "", **_NOTE}}),
    "CLineStyle": ("CLineStyle", None, {}, {"LineStyle": {
        "Color": BLACK, "Width": 1, "LineArtBits": "1" * 16, "Style": 0, "Transparent": 0, "CapStyle": 0, **_NOTE}}),
    "CFillStyle": ("CFillStyle", None, {}, {"FillStyle": {
        "FillType": 2, "ForeColor": WHITE, "BackColor": WHITE, "FillPatternObjectID": -1, "FillStyle": 0, "HatchStyle": 0,
        "TransparentBackground": 1, "FillTransparent": 0, "GradientDirection": "0.000000", "RadialRefPointIsCenter": 1,
        "DistanceInPercentFromStart": "0.000000", **_NOTE}}),
    "CMacro": ("CMacro", None, _NOTE, {}),
}
_VERSIONS = {"Bargraph": 2, "FillStyle": 2}  # Blaetter in zweiter Fassung


def properties(values: dict, tabs: str) -> list[str]:
    lines = []
    for name, value in values.items():
        lines.append(f'{tabs}<Property Name={quoteattr(name)}>')
        if isinstance(value, Raw):
            lines += [f"{tabs}\t<Value>", f"{tabs}\t\t<![CDATA[{value}]]>", f"{tabs}\t</Value>"]
        else:
            lines.append(f"{tabs}\t<Value>{value}</Value>" if value != "" else f"{tabs}\t<Value/>")
        lines.append(f"{tabs}</Property>")
    return lines


def label(key: str) -> tuple[str, str | None]:
    """Klasse und Name, unter denen eine Maske das Objekt fuehrt."""
    return _OBJECTS[key][:2]


@lru_cache(maxsize=None)
def template(key: str) -> str:
    """Das Objekt mit ID 0 und ohne Namen, eingerueckt wie in der .jop."""
    cls, name, loose, sheets = _OBJECTS[key]
    lines = [f'\t\t<Object Class="{cls}"' + (f' Name="{name}"' if name else "") + ' ObjectName="" Pinned="FALSE" JVS-ID="0">']
    if key == "CMacro":
        lines.append("\t\t\t<Commands/>")
    lines += properties(loose, "\t\t\t")
    for sheet, values in sheets.items():
        version = f' Version="{_VERSIONS[sheet]}"' if sheet in _VERSIONS else ""
        lines += [f'\t\t\t<PropertySheet Name="{sheet}"{version}>', *properties(values, "\t\t\t\t"), "\t\t\t</PropertySheet>"]
    return "\n".join([*lines, "\t\t</Object>"])
