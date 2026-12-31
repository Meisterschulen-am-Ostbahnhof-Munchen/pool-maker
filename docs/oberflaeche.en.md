# User interface

[Deutsch](oberflaeche.md)

Start with `python -m poolmaker.gui [Project.jvp]`, on Windows also with `PoolMaker.bat`, on Linux with
`PoolMaker.sh`. You can drag a project file onto the `.bat`. On the first start, both set up the Python environment
in `.venv`.

The object tree is on the left, the mask in the middle, the properties on the right and the messages at the bottom.
Tabs in the middle also show the preview with soft keys and a sortable list of all objects.

- What you see are the initial values of the pool. Changes made by macros or by the ECU are not shown.
- Fonts and borders are an approximation, every terminal draws them slightly differently.
- After every change the whole pool is rebuilt and checked. If a change makes the pool faulty, it is taken back.
- Nothing is written to disk until you press Ctrl+S. If another program has changed the file in the meantime, nothing is saved.
- The build stops on errors and then writes nothing.

## Language

*View > Sprache / Language* switches between German and English. The change takes effect immediately; the project,
unsaved changes and undo are kept. The choice is remembered. On the first start, the Windows language decides.

## Soft keys and terminal

*Project > Settings* is the only place for physical and virtual soft keys, layout, keys per column and the terminal
file (see [validator.en.md](validator.en.md)). They are saved in `poolmaker.toml` next to the project. Without an
entry, the layout from `JVER.xml` applies.

- The number of soft keys is never fixed. The editor shows as many as the Soft Key Mask has, the preview as many as the terminal.
- With two columns on the right, F1 to F6 are on the outside, F7 to F12 to their left.
- **Paging** follows ISO 11783-6, 4.5.3.5: if everything fits, there are no paging keys. Otherwise they take the last
  positions, the same ones on every page: 12 physical keys, 2 of them for paging, 13 keys = 10 + 3. At either end, the
  key is greyed out. How many keys a terminal uses for this (0, 1 or 2) is up to the manufacturer, the default is 2.
- The editor shows Object Pointers without a target, the preview does not: in the mask as a small circle with a cross, as
  a soft key with a grey frame. They can be clicked and deleted, even if the same one is used more than once.
  In the mask they can also be moved.
- The colour of the Soft Key Mask fills the whole key area. A click on a free spot selects the Soft Key Mask.
- Empty positions always count, also at the end and for paging in the preview. The same Soft Key Mask keeps its page when the mask changes.

## Changing values

- Click a value on the right. Fields that have no effect in the project's VT version are not shown.
- **Colours** open a table with all ISOBUS colours and their numbers. Colours the terminal does not support are
  blocked. 16 colours exist twice (196 has the same value as 12). The project stores RGB, and the build turns it into
  the lower number. The table shows "=12" there, a click selects 12. The two only look different if a Colour Map or
  Colour Palette changes just one of them.
- **Button border:** highlight and shadow are derived from the border colour. With black, no shadow is visible.
- **Name and references** (font, variable, line style, fill, input attributes, target of an Object Pointer) can be
  changed. For masks only the name changes, their `.jvi` keeps its file name.
- **Points** of a polygon as `(x,y)(x,y)(x,y)`, 3 to 255 of them, never negative. The size follows from them.
- **Angles** in degrees, counter-clockwise: 0 right, 90 top, 180 left. The pool only stores even numbers.
- **Line style:** solid, dashed and other patterns to choose from. With "own pattern" there is an additional row with
  16 digits, 1 for a pixel of line, 0 for a gap.
- **Bar graph:** "Grows" sets the direction, "Line only, not filled" shows the value as a line.
- **Lists:** every item is an object and has its own row, "Another item" appends one, "none" removes it.
- **Animation:** every child is a frame. If it ran up to the last frame, it still does after inserting or removing one.
- **Auxiliary pointers:** target and type can be selected. With "own Working Set" the target must be empty.

## Moving and selecting

- Drag in the Mask tab, use the arrow keys (Shift: 10 pixels) or type the position. Shift while dragging keeps the
  direction, Esc cancels. The selected object is dragged, otherwise the outermost one, so the button and not its text.
- Select several: Ctrl+click, a frame starting from a free spot (whatever is completely inside) or Ctrl+A. Only
  siblings can be selected together, otherwise a child would move twice, once with its container.

## Creating and deleting

- Visible objects from the *Insert* menu go where you click in the mask next. The parent is the frontmost object under
  the click that may have such a child (Table A.2, VT version). Soft keys, variables, fonts, lines and fills are
  created immediately. Clicking a free spot in the key area adds an Object Pointer at the end of the Soft Key Mask. If
  the Soft Key Mask (or a Key Group) is already selected, it is added there immediately. Whatever does not exist in the VT version of the project is missing from the menu.
- Font and line style are the ones used most in the project. Existing IDs never change.
- Del removes the object from the selected location. If nothing uses it any more, it is deleted with its content.
  Fonts, variables, pictures, macros and pointer targets are kept. Unused objects without a position are deleted
  directly, used ones are not.
- Copying, using again, creating a series, transferring to other projects: see [kopieren.en.md](kopieren.en.md).

## Grouping and ungrouping (Ctrl+G, Ctrl+Shift+G)

- Grouping puts a container around the selected siblings, at the place of the frontmost one. Ungrouping puts the
  content in place of the container. The position on the mask stays the same.
- If objects overlap or the container clipped something, the appearance may change. The status bar then says so.
- Ungrouping is refused if the container is hidden or empty, is used more than once, has macros or is addressed by
  macros or pointers. Pool Maker cannot see whether the ECU addresses it.
- Neither works inside an animation, where every child is a separate picture.

## Macros

- Every object shows its possible events. The value is the macro; "create new macro" creates one and goes to it.
  Several macros on one event run in the order shown.
- A macro lists its commands with their values. Click "Command 1" to replace, move or remove it. Only commands that
  exist in the project's VT version and in the project format are offered.
- If a target is missing, it says "still missing", with the message below.
- **Change Attribute** shows the attributes of the selected object by name. The new value starts with the current one
  and has a matching input: colour table, choice, angle, scale or object. Read-only attributes are not offered, e.g.
  the value of a bar graph. Use "Change Numeric Value" for that.
- If the new value is an object, this counts as a use: it cannot be deleted and is copied along.
- Texts in commands: no leading or trailing spaces, no control characters.

## Masks

- *Insert* creates Data, Alarm and Soft Key Masks, from VT version 4 on also Window Masks and Key Groups. Ctrl+C/V copies a mask with its content, its Soft Key Mask is shared.
- A new Window Mask or Key Group comes with a text as its name, the Key Group also with its first key. Further keys go
  into the selected Key Group.
- A free window has 1 to 2 columns and 1 to 6 rows. The other window types define size and content, whatever is still
  missing is shown as an error below. The terminal draws such windows itself, they stay empty in the Mask tab.
- A copied Window Mask or Key Group keeps the name, title and icon of the original. Neither can be copied to other projects.
- The start mask is selected at the Working Set.
- The start mask, masks in use and the Working Set cannot be deleted, the reason is given.
- When a mask is deleted, its `.jvi` remains in the folder. Existing files are never overwritten.

## Multilingual pools (Ctrl+T)

- If texts come from resources, the selection **Pool language** appears above the mask. It applies to mask, preview and
  the text in the properties, where the text can be changed in that language.
- *Project > Translations* lists all resources with one column per language and can stay open next to the window. A click
  shows the object in that language, a double-click changes the value. Character sets are offered as a list.
- Red: a character does not exist in the character set of the font, or the character set does not fit the VT version. The
  pool cannot be built like this. In the default language such an input is refused right away. Yellow: translation missing
  or too long for the field.
- Copies of an object use the same resource. A change applies to all of them, "(+2)" after the name shows how many.
- Not possible yet: creating or deleting resources and languages, replacing pictures per language.

## Pictures

- *Insert > Picture ...* accepts PNG, BMP, JPG and GIF. The dialog shows the picture as on the terminal, with its size
  and KB in the pool. Then click in the mask.
- The picture is converted to the chosen width and the ISOBUS colours and stored as `.bmp` in `Images` when saving. It
  is never enlarged, the terminal does that.
- Transparent areas become colour 13 (magenta) with transparency. This is not possible with 2 colours, they become white.
- RLE is switched on if it is smaller. Everything can be changed on the right afterwards.
- *Edit > Replace picture ...* replaces the picture everywhere it is used. Old files remain.

## Zoom to 100 %

*Project > Zoom of all objects to 100 %*: some projects contain a zoom factor and odd sizes (449.999989 instead of 450).
The command enters the whole number that is in the pool anyway and sets the factor to 1. The pool does not change,
otherwise the command is aborted.

## Not possible yet

Scaled Graphic and Auxiliary objects can be viewed and changed, but not created yet.
