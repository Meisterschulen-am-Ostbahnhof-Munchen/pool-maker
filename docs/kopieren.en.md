# Copying

[Deutsch](kopieren.md)

Implemented in `poolmaker/copying.py`.

## What it is about

A button is never alone: it has text, a font, a variable and macros. When copying, it must be clear what is created
anew and what stays shared.

## Three actions

| Action | Result | Example |
|---|---|---|
| **Copy** (Ctrl+C, Ctrl+V) | new, independent objects | second button with its own text |
| **Use again** (Ctrl+C, Ctrl+Shift+V) | the same object at another location, a change affects all of them | `Line_W`, logo |
| **Create series** | several copies at a fixed distance, numbers count up | `Q01` becomes `Q02` to `Q12` |

All three also work for a multiple selection.

## What is created anew when copying

| Object | Default |
|---|---|
| Containers, buttons, texts, numbers, shapes | new, with all their content |
| Font, line, fill, input attributes | stays shared |
| Pictures | stays shared, saves memory |
| Macros | stays shared, see below for the exception |
| Variables | **new** |

- **Variables:** if several copied objects use the same variable (number and bar graph), their copies also share one
  new variable. With the old one, the copy would always show the same value as the original.
- **Macros:** if a macro addresses an object that is copied too, it would still affect the original. It is then copied
  as well, and its commands point to the copies.
- **References within the selection** point to the copies in the copy, references to the outside stay as they are.
- **Contained more than once:** if an object occurs several times in the selection, only one copy is created and used
  just as often.

## Names, IDs, key codes

- **Name:** fonts, lines, fills and macros get `_2`, because their numbers mean something (6x8, 25 %). Otherwise the
  last number counts up and keeps its digits: `Button_I08` becomes `Button_I09`. Without a number, `_2` is added.
  Everything copied together counts by the same step, so that button and text match. The selected objects define the
  step. If the number is the ID of the object, the new name contains the new ID.
- **ID:** the next free one in the range of the type (start values in the `.jot`). Existing IDs never change, the ECU
  program uses them.
- **Key code:** the next free one, so that two keys do not report the same.

## Create series (Ctrl+R)

- Set number and distance, the copies go into the same parent. The default is directly below. A preview shows names
  and texts, and a warning tells from which copy on something extends beyond the parent.
- Numbers in texts count up if they also appear in the name: `Button_Q01` with "Q01 12 V" becomes "Q02 12 V". If there
  is no such number, the option is off; when switched on, it counts up the last number in every text.
- The whole series is one step for Ctrl+Z.

## Pasting

- A window shows what is created anew and what stays shared. Every line can be switched, Enter accepts the default. It
  only appears if variables or macros are involved, and for "Create series" (number, distance).
- The copy is placed at the mouse position. If the mouse is not over the mask: at the same position in another mask, or
  shifted by 10 pixels in the same mask. Never into the original itself.
- The target of an Object Pointer stays shared unless it is copied too.
- If the target does not allow an object (Table A.2, VT version), nothing is pasted and the reason is given.
- Everything together is one step for Ctrl+Z.

## To another project

Ctrl+C, open the other project, Ctrl+V. Implemented in `poolmaker/transfer.py`.

- **Everything the copy needs comes along**, including the Soft Key Mask of a mask, the target of an Object Pointer
  and picture files. Fonts, lines, fills, pictures and macros that already exist in the target project in equivalent
  form are used from there. Variables are created anew, but can be switched to the one with the same name.
- **ID, name and key code are kept** if they are free in the target project. Otherwise the rules above apply.
- **Macro targets outside the selection** (e.g. "go to mask"): if the target project has an object with the same name
  and type, it is used, unless the name consists only of type and ID. Otherwise the command stays with "still missing",
  and the pool cannot be built until a target is selected. Masks can be taken along in the window.
- Masks get the mask size of the target project, the objects in them keep their size.
- Whatever is not allowed in the VT version of the target project is refused, with the reason.

## Reserved IDs

The `.jops` contains the user's own folders in the object tree, including objects deleted long ago. These IDs count as
taken and are never used again. The file itself is not changed.

## Checks

- After copying, no existing object may have changed except the parent.
- The pool still conforms to the standard, which is checked by the built-in validator.
