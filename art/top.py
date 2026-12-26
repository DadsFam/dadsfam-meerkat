#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The pictures behind Meerkat's tabs, toolbar and bookmarks bar (layer/extensions/theme): a navy window with a violet
and a blue glow, the tab in use in the family's blue to violet, and a fine line of the same under the bookmarks bar.

    python3 -I art/top.py DIR      writes the SVG files that tools/build.py turns into pictures

The engine repeats a picture sideways, so each one ends as it begins. It keeps every picture in memory, whole and more
than once: that is why none is wider than it has to be (3840 pixels wide they took about 60 MB, like this about 15).
Where things are, in the engine's own measure: a picture starts 16 above the window; the tabs begin at 22, the toolbar
at 56, the bookmarks bar at 102, and it ends at 136."""
import math
import os
import sys

BLUE, VIOLET = "#3f6bff", "#8a55ff"
TAB, TOOLBAR, BOOKMARKS, END = 22, 56, 102, 136


def _glow(name, colour, strength):
    """A soft light: strong in the middle, gone at the edge, without a visible border."""
    stops = "".join(f'<stop offset="{i / 10:g}" stop-color="{colour}" stop-opacity="{strength * math.exp(-(2.3 * i / 10) ** 2):.4f}"/>'
                    for i in range(10)) + f'<stop offset="1" stop-color="{colour}" stop-opacity="0"/>'
    return f'<radialGradient id="{name}">{stops}</radialGradient>'


def _svg(w, h, defs, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f"<defs>{defs}</defs>{body}</svg>\n")


def frame(inactive=False, private=False):
    """Behind the tabs."""
    w, h = 1920, 120
    top, end = ("#24164f", "#160f33") if private else ("#111d47", "#0c1536")
    first, second = ("#8a4df0", "#5a46f0") if private else ("#5a46f0", "#2f5cf0")
    defs = (f'<linearGradient id="g" x2="0" y2="1"><stop stop-color="{top}"/><stop offset="1" stop-color="{end}"/></linearGradient>'
            + _glow("a", first, .42) + _glow("b", second, .22))
    lights = "".join(f'<ellipse cx="{x + o}" cy="{y}" rx="{rx}" ry="{ry}" fill="url(#{n})"/>' for o in (-w, 0, w)
                     for n, x, y, rx, ry in (("a", 120, -10, 1330, 260), ("b", 900, -40, 1500, 200)))
    grey = f'<rect width="{w}" height="{h}" fill="#141a33" opacity=".32"/>' if inactive else ""
    return _svg(w, h, defs, f'<rect width="{w}" height="{h}" fill="url(#g)"/>{lights}{grey}')


def toolbar():
    """The tab in use, the toolbar and the bookmarks bar are one picture, seen through their own shapes."""
    w, h = 1520, 200
    wave = "".join(f'<stop offset="{i / 4}" stop-color="{(BLUE, VIOLET)[i % 2]}"/>' for i in range(5))
    line = "".join(f'<stop offset="{i / 2}" stop-color="{(BLUE, VIOLET)[i % 2]}"/>' for i in range(3))
    deep = TOOLBAR + 2 - TAB                              # the colour is gone just inside the toolbar
    fade = "".join(f'<stop offset="{i / 8}" stop-color="#fff" stop-opacity="{.92 * (1 - i / 8) ** .62:.4f}"/>' for i in range(9))
    defs = (f'<linearGradient id="wave">{wave}</linearGradient><linearGradient id="line">{line}</linearGradient>'
            f'<linearGradient id="fade" gradientUnits="userSpaceOnUse" x1="0" y1="{TAB}" x2="0" y2="{TAB + deep}">{fade}</linearGradient>'
            f'<mask id="m"><rect width="{w}" height="{h}" fill="url(#fade)"/></mask>'
            f'<linearGradient id="bar" gradientUnits="userSpaceOnUse" x1="0" y1="{TOOLBAR}" x2="0" y2="{BOOKMARKS}">'
            '<stop stop-color="#1b2860"/><stop offset="1" stop-color="#131b45"/></linearGradient>'
            f'<linearGradient id="shelf" gradientUnits="userSpaceOnUse" x1="0" y1="{BOOKMARKS}" x2="0" y2="{END}">'
            '<stop stop-color="#1b2659"/><stop offset="1" stop-color="#151e4b"/></linearGradient>')
    return _svg(w, h, defs,
                f'<rect width="{w}" height="{h}" fill="url(#bar)"/><rect width="{w}" height="{h}" fill="url(#wave)" mask="url(#m)"/>'
                f'<rect y="{TAB}" width="{w}" height="1" fill="#fff" opacity=".45"/>'
                f'<rect y="{BOOKMARKS}" width="{w}" height="{h - BOOKMARKS}" fill="url(#shelf)"/>'
                f'<rect y="{BOOKMARKS}" width="{w}" height="1" fill="#33417f"/>'
                f'<rect y="{END - 2}" width="{w}" height="2" fill="url(#line)"/>')


def tab():
    """The other tabs: quiet cards on the window."""
    return _svg(64, 64, '<linearGradient id="g" x2="0" y2="1"><stop stop-color="#26336f"/><stop offset="1" stop-color="#131b45"/></linearGradient>',
                '<rect width="64" height="64" fill="url(#g)"/>')


PICTURES = {"top-frame": frame, "top-frame-inactive": lambda: frame(inactive=True),
            "top-frame-private": lambda: frame(private=True),
            "top-frame-private-inactive": lambda: frame(inactive=True, private=True), "top-toolbar": toolbar, "top-tab": tab}


NAMES = tuple(PICTURES)


def write_all(out):
    os.makedirs(out, exist_ok=True)
    for name, draw in PICTURES.items():
        with open(os.path.join(out, name + ".svg"), "w", encoding="utf-8") as f:
            f.write(draw())
    return [name + ".svg" for name in PICTURES]


if __name__ == "__main__":
    print("\n".join(write_all(sys.argv[1])))
