#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The DadsFam Meerkat logo: a meerkat standing guard in front of the DadsFam ring, on the family's navy square.
One drawing, with less detail when it gets small so that it stays clear in a task bar.

    python3 -I art/meerkat.py DIR      writes the SVG files that tools/build.py turns into pictures

  full     48 pixels and up     ring, sand, eyes with light in them, paws
  small    under 48             a bolder meerkat, no ring
"""
import os
import sys

FUR, FUR_DARK, FUR_LIGHT, BELLY = "#d9984f", "#a8682f", "#e8b06f", "#f6dcae"
PATCH, NOSE = "#3a210f", "#24140a"


def defs():
    return ('<defs>'
            '<linearGradient id="sq" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0a1734"/>'
            '<stop offset="1" stop-color="#17396f"/></linearGradient>'
            '<linearGradient id="ring" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#22d3ee"/>'
            '<stop offset=".5" stop-color="#3d8bfd"/><stop offset="1" stop-color="#8a6bff"/></linearGradient>'
            '<linearGradient id="sand" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f0bd73"/>'
            '<stop offset="1" stop-color="#c98640"/></linearGradient>'
            f'<linearGradient id="fur" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{FUR_DARK}"/>'
            f'<stop offset=".35" stop-color="{FUR}"/><stop offset=".65" stop-color="{FUR}"/>'
            f'<stop offset="1" stop-color="{FUR_DARK}"/></linearGradient>'
            '<radialGradient id="glow" cx=".5" cy=".55" r=".5"><stop offset="0" stop-color="#4c97ff" stop-opacity=".55"/>'
            '<stop offset="1" stop-color="#3d8bfd" stop-opacity="0"/></radialGradient>'
            '<clipPath id="box"><rect x="8" y="8" width="240" height="240" rx="58"/></clipPath>'
            '</defs>')


def meerkat(detail):
    """The animal, facing us, standing up straight. Feet on the line y=206."""
    body = ("M128 98C111 98 101 114 99 136C96 164 97 190 104 206H152C159 190 160 164 157 136C155 114 145 98 128 98Z")
    head = ("M128 42C111 42 99 53 99 68C99 81 108 91 117 97L124 103Q128 106 132 103L139 97C148 91 157 81 157 68"
            "C157 53 145 42 128 42Z")
    parts = [
        # tail along the ground, curling up at the end
        f'<path d="M146 203C168 209 190 210 206 202C214 198 217 190 214 184" fill="none" stroke="{FUR_DARK}" '
        f'stroke-width="{11 if detail == "full" else 14}" stroke-linecap="round"/>',
        f'<path d="{body}" fill="url(#fur)"/>',
        f'<ellipse cx="128" cy="160" rx="{17 if detail == "full" else 15}" ry="36" fill="{BELLY}"/>',
        # ears
        f'<circle cx="101" cy="60" r="8" fill="{FUR_DARK}"/><circle cx="155" cy="60" r="8" fill="{FUR_DARK}"/>',
        f'<path d="{head}" fill="{FUR_LIGHT}"/>',
        # the dark patches round the eyes that make a meerkat a meerkat
        f'<ellipse cx="115" cy="71" rx="10" ry="7.5" transform="rotate(-24 115 71)" fill="{PATCH}"/>',
        f'<ellipse cx="141" cy="71" rx="10" ry="7.5" transform="rotate(24 141 71)" fill="{PATCH}"/>',
        f'<ellipse cx="128" cy="98" rx="5.5" ry="4" fill="{NOSE}"/>',
    ]
    if detail == "full":
        parts += [
            '<circle cx="116" cy="69.5" r="3.5" fill="#fff"/><circle cx="140" cy="69.5" r="3.5" fill="#fff"/>',
            '<circle cx="116.4" cy="70.1" r="2" fill="#0c0c0c"/><circle cx="139.6" cy="70.1" r="2" fill="#0c0c0c"/>',
            f'<circle cx="101" cy="60" r="3.6" fill="{PATCH}"/><circle cx="155" cy="60" r="3.6" fill="{PATCH}"/>',
            # paws held in front of the chest, the way a meerkat on guard holds them
            f'<path d="M112 120C106 128 106 140 111 146" fill="none" stroke="{FUR_DARK}" stroke-width="9" stroke-linecap="round"/>',
            f'<path d="M144 120C150 128 150 140 145 146" fill="none" stroke="{FUR_DARK}" stroke-width="9" stroke-linecap="round"/>',
            f'<ellipse cx="113" cy="206" rx="12" ry="5" fill="{FUR_DARK}"/><ellipse cx="143" cy="206" rx="12" ry="5" fill="{FUR_DARK}"/>',
        ]
    else:
        parts += [f'<rect x="104" y="202" width="48" height="8" rx="4" fill="{FUR_DARK}"/>']
    return "".join(parts)


def face():
    """Only the head, filling the square: what is left of a meerkat at 16 pixels."""
    return (f'<circle cx="54" cy="96" r="26" fill="{FUR_DARK}"/><circle cx="202" cy="96" r="26" fill="{FUR_DARK}"/>'
            f'<circle cx="54" cy="96" r="12" fill="{PATCH}"/><circle cx="202" cy="96" r="12" fill="{PATCH}"/>'
            f'<path d="M128 40C76 40 44 72 44 116C44 154 72 182 100 200L120 216Q128 222 136 216L156 200C184 182 212 154 '
            f'212 116C212 72 180 40 128 40Z" fill="{FUR_LIGHT}"/>'
            f'<ellipse cx="92" cy="122" rx="30" ry="21" transform="rotate(-24 92 122)" fill="{PATCH}"/>'
            f'<ellipse cx="164" cy="122" rx="30" ry="21" transform="rotate(24 164 122)" fill="{PATCH}"/>'
            '<circle cx="95" cy="118" r="9" fill="#fff"/><circle cx="161" cy="118" r="9" fill="#fff"/>'
            f'<ellipse cx="128" cy="200" rx="15" ry="11" fill="{NOSE}"/>')


def mark(detail="full"):
    """Everything on the square: glow, ring, sand and meerkat."""
    if detail == "small":
        return face()
    return ('<circle cx="128" cy="132" r="104" fill="url(#glow)"/>'
            '<circle cx="128" cy="128" r="84" fill="none" stroke="url(#ring)" stroke-width="12"/>'
            '<path d="M8 204C66 192 190 192 248 204V248H8Z" fill="url(#sand)" clip-path="url(#box)"/>'
            '<path d="M8 204C66 192 190 192 248 204" fill="none" stroke="#ffd79a" stroke-width="3" opacity=".7" '
            'clip-path="url(#box)"/>' + meerkat("full"))


def level(px):
    return "small" if px < 48 else "full"


def svg(px=256, detail=None):
    detail = detail or level(px)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" viewBox="0 0 256 256">{defs()}'
            f'<rect x="8" y="8" width="240" height="240" rx="58" fill="url(#sq)"/>{mark(detail)}</svg>\n')


def wordmark(width, height, dark=False, words="DadsFam Meerkat"):
    """The square and the name beside it, for the places where the engine shows its name as a picture."""
    ink = "#e8eefc" if dark else "#14254a"
    room = width - height * 1.22
    size = min(height * 0.62, room / (len(words) * 0.6))
    inner = svg(256, "small" if height < 48 else "full").split(">", 1)[1].rsplit("</svg>", 1)[0]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<svg x="0" y="0" width="{height}" height="{height}" viewBox="0 0 256 256">{inner}</svg>'
            f'<text x="{height * 1.18:.1f}" y="{height * 0.72:.1f}" font-family="Noto Sans, DejaVu Sans, sans-serif" '
            f'font-weight="600" font-size="{size:.1f}" fill="{ink}">{words}</text></svg>\n')


TICK = ('<path d="M7.6 11.6l3 3 5.8-6.1" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" '
        'stroke-linejoin="round"/>')
SHIELD = {
    # nothing on this page needed stopping: green, like DadsFam Browser's "You're protected"
    "clear": ("#3ddc97", "#127a52", TICK),
    # something was stopped: the DadsFam accent, with the count on the badge beside it
    "on": ("#5b86ff", "#6a46f0", TICK),
    # a scam or malware page was stopped
    "alert": ("#ff7a70", "#d23a2f", '<path d="M12 6.8v6.1" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>'
              '<circle cx="12" cy="16.9" r="1.6" fill="#fff"/>'),
    # blocking is off for this site
    "off": ("#aab5cc", "#6b7a99", '<path d="M8.2 12h7.6" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>'),
}


def shield_badge(px, state="on"):
    """The Shield button on the toolbar: green with a tick when nothing needed stopping, the accent with a tick when
    something was stopped, red with a mark when it stopped a dangerous page, grey with a dash when blocking is off."""
    top, bottom, sign = SHIELD[state]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" viewBox="0 0 24 24">'
            f'<defs><linearGradient id="s" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{top}"/>'
            f'<stop offset="1" stop-color="{bottom}"/></linearGradient></defs>'
            '<path d="M12 1.8 3.6 4.9v6.3c0 5.3 3.4 9.3 8.4 11.1 5-1.8 8.4-5.8 8.4-11.1V4.9z" fill="url(#s)" '
            f'stroke="#0a1230" stroke-width="1.2" stroke-linejoin="round"/>{sign}</svg>\n')


def write_all(out):
    os.makedirs(out, exist_ok=True)
    files = {}
    for px in (16, 24, 32, 48, 64, 96, 128, 192, 256, 512):
        files[f"meerkat-{px}.svg"] = svg(px)
    for state in SHIELD:
        for px in (16, 24, 32):
            files[f"shield-{state}-{px}.svg"] = shield_badge(px, state)
    files["wordmark-97x22.svg"] = wordmark(97, 22, words="Meerkat")
    files["wordmark-97x22-dark.svg"] = wordmark(97, 22, True, words="Meerkat")
    files["wordmark-194x44.svg"] = wordmark(194, 44, words="Meerkat")
    files["wordmark-194x44-dark.svg"] = wordmark(194, 44, True, words="Meerkat")
    files["wordmark-171x32.svg"] = wordmark(171, 32)
    files["wordmark-171x32-dark.svg"] = wordmark(171, 32, True)
    files["wordmark-342x64.svg"] = wordmark(342, 64)
    files["wordmark-342x64-dark.svg"] = wordmark(342, 64, True)
    files["logo.svg"] = svg(256)
    for name, text in files.items():
        with open(os.path.join(out, name), "w") as f:
            f.write(text)
    return sorted(files)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__.strip())
        sys.exit(2)
    print(len(write_all(sys.argv[1])), "files written to", sys.argv[1])
