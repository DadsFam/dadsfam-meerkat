# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam's navy in the engine's own menus and small windows (right-click menus, bookmark folders, "Bookmark added",
site details): they are drawn by the engine's program from its scales of grey and blue, and a theme can't reach them.

The two scales stand in the program as one table (Chromium's ui/color/ref_color_mixer.cc): 11 blues and later 19 greys,
each written once, always the same number of bytes apart. Only when both are found exactly so, once, are the colours
replaced, by others of the same length; nothing else in the program is touched. What isn't found stays as the engine
has it, and the menus are grey: a matter of looks, which never holds up an engine. Ours can be put back exactly."""
import struct

FILES = {"linux": "chrome", "windows": "chrome.dll"}
GREYS = ("0E0E0F 131314 161818 1F1F1F 1F2020 282828 2A2A2A 303030 343535 393939 3C3C3C 474747 5E5E5E 757575 8F8F8F "
         "ABABAB C7C7C7 DADADA E3E3E3").split()
NAVY = ("0A0F24 0D1330 10173A 151D42 18214A 1D2757 202B5D 243066 28346C 2B3873 2F3D7A 3D4A80 46548F 6D7AA8 8A95BD "
        "A7B0D2 C3CBE8 D6DCF2 E8ECFC").split()
BLUES = "041E49 062E6F 073888 0842A0 0B57D0 1B6EF3 4C8DF6 7CACF8 A8C7FA D3E3FD ECF3FE".split()
VIOLETS = "10174A 1B2570 24308C 2D3BA8 4550E6 5B66F2 7C86F7 9FA8FA BCC4FC DDE1FE EFF1FF".split()
WIDEST = 0x180                       # between two neighbours: 166 bytes in Linux's engine 159, 110 in Windows'
REACH = 0x6000                       # the blues are at most this far before the greys


def _bytes(colour):
    return struct.pack("<I", 0xFF000000 | int(colour, 16))


def _scale(data, colours, start, end):
    """Where the scale stands between start and end: every colour in turn, all the same distance apart, and there only
    once; else None."""
    first, second = _bytes(colours[0]), _bytes(colours[1])
    found = []
    at = data.find(first, start, end)
    while at >= 0:
        next_at = data.find(second, at + 4, at + WIDEST)
        while next_at >= 0:
            step = next_at - at
            if all(data[at + i * step:at + i * step + 4] == _bytes(c) for i, c in enumerate(colours)):
                found.append([at + i * step for i in range(len(colours))])
            next_at = data.find(second, next_at + 1, at + WIDEST)
        at = data.find(first, at + 1, end)
    return found[0] if len(found) == 1 else None


def changes(data, ours=True):
    """[(place, bytes)] that turn the engine's scales into ours (or back), [] when they are so already, or None when the
    table isn't as it should be."""
    greys = blues = None
    for have_greys, have_blues, right in ((GREYS, BLUES, not ours), (NAVY, VIOLETS, ours)):
        greys = _scale(data, have_greys, 0, len(data))
        blues = greys and _scale(data, have_blues, max(0, greys[0] - REACH), greys[0])
        if blues:
            if right:
                return []
            want = VIOLETS + NAVY if ours else BLUES + GREYS
            return [(at, _bytes(c)) for at, c in zip(blues + greys, want)]
    return None
