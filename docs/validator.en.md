# Validator

[Deutsch](validator.md)

    python -m poolmaker.validate Pool.iop [--vt 4 | --terminal Terminal.txt] [--lang en]

Checks any `.iop`, even without a project. If the `.iop.h` is next to it, the messages contain the object names. The
generator checks its own output after every build, using the VT version of the project.

Return value: 0 = no errors, 1 = errors, 2 = not readable. `--lang de` or `--lang en` selects the language of the
messages, otherwise the Windows language decides.

## Levels

| Level | Content | Status |
|---|---|---|
| 1 | Readability, value ranges, references | done |
| 2 | Parent-child relations, events, macros, nesting, window types | done |
| 3 | Capabilities of the terminal: fonts, colours, soft keys, soft key designator | done, only with `--terminal` |
| 4 | Checking pool and update together | done, only with `--update` |

## Checking against a terminal

A text file states what the terminal supports. The first seven entries are mandatory:

    vt_version=4
    designator_area_max_x_dots=60     soft key designator, at least 60x32, from VT6 on 60x60
    designator_area_max_y_dots=32
    font_size=7FFF                    hexadecimal, bit 0 = 8x8 to bit 6 = 32x32, bit 8 = 32x48 to bit 14 = 128x192
    font_style=7F                     hexadecimal, bits as in the font style
    graphic_type=2                    0 = black and white, 1 = 16 colours, 2 = 256 colours
    number_virtual_softkeys_max=64    keys per mask, from VT4 on always 64
    number_physical_softkeys=6        optional: keys visible at the same time

In the file, comments after a value must start with `#`.

| What | Message |
|---|---|
| Colour, picture format, font size, font style or number of virtual soft keys beyond what the terminal supports | Error |
| Colour table with fewer colours than the terminal | Error |
| Content extends beyond the soft key designator (Working Set, Key, Aux, label graphic) | Warning, the terminal clips it |
| Mask with more keys than physical soft keys | Note, paging is required |

Virtual and physical soft keys are two different things: the virtual ones limit how many keys a mask may have. The
physical ones only tell how many are visible at the same time. Paging only works as long as the mask has no more keys
than there are virtual soft keys. With 6 physical and 6 virtual ones there is no paging: the seventh key is an error.

The pool is checked as it is in the file. If the ECU scales it before uploading, messages about the soft key designator
and font sizes only apply to the unscaled version.

Colours and fonts that are only set by a macro or by the ECU are not checked.

## Update at runtime

    python -m poolmaker.validate Pool.iop --update Update.iop [--merged Result.iop]

Objects with the same ID are replaced, new ones are added. First the active pool is checked on its own, then the
result. The update may refer to objects that only exist in the active pool, and vice versa (C.2.6).

| What | Message |
|---|---|
| Change of type under the same ID (4.6.10.3) | Error |
| Any error that only arises from the update | Error |
| Same ID twice in the update | Warning, the standard does not cover it |
| Auxiliary function or input changed (J.7.7, J.7.10) | Note on the required procedure |

If an update has errors, the terminal deletes the whole pool, not just the update. `--merged` only writes the result if
it has no errors.

## How strict is the check?

- **Error:** the pool violates the standard, or a terminal cannot display it. The build stops.
- **Warning:** permitted or not clearly regulated, but probably not intended.
- **Note:** nothing wrong, good to know.

Where the standard leaves room, the following applies:

| Item | Message | Reason |
|---|---|---|
| Loops between containers or Object Pointers | Error | cannot be displayed, even though the standard has no explicit ban |
| Own text of an Output or Input String wider or higher than the field | Warning | the terminal clips it. With automatic wrapping, the height of all lines counts. Not checked: texts from variables, proportional fonts |
| More than 30 levels | Warning | the minimum a terminal must support from version 5 on (4.6.1.3) |
| Container and Object Pointer where Table A.2 does not list them | Error | Table A.2 |
| Manufacturer-specific events 240 to 254 | Warning | provided for in the standard |
| Colour table larger than needed | allowed | B.17 |
| Transparency colour too high, but picture not transparent | Warning, nothing for the Graphics Context | the colour is not used |
| Empty Object Pointers at the end of the Soft Key Mask | do not count as keys, warning if the limit is exceeded | take up no position (B.5) |
| Odd number of keys in the Soft Key Mask, from 3 on | Warning | not a violation. If the keys are arranged in pairs, one has no partner. Empty Object Pointers count here |
| Manufacturer-specific font type | Warning | permitted (Table B.46) |
| Background colour of Aux objects too high | Warning | |
| Auxiliary Function and Input Type 1 (AUX-O, types 29 and 30) from VT version 3 on | Error | the terminal ignores them, AUX-N (types 31 and 32) applies. In version 2, conversely, AUX-N is an error |
| Auxiliary function type 31 | Warning | does not describe a function |
| "Change Attribute" on an attribute that does not exist or is read-only, or with a value that is not allowed | Error | tables in Annex B |

The clause numbers refer to ISO 11783-6:2018. The validator is no substitute for certification.

## Checking the validator

`tests/check_validator.py` checks fixed cases and 3000 randomly corrupted files.
