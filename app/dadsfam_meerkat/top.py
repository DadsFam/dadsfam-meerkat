# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam's top bar. The engine carries a toolbar that is a page of its own (chrome://webui-toolbar.top-chrome): back,
forward, reload, home, the address bar, the extensions and the menu button. Google is still trying it out, so it is off
unless it is asked for (FEATURES, which the starters pass when the engine folder has DadsFam's menu in it). As a page it
can be dressed like the engine's other pages (pages.py); its menu button opens DadsFam's own menu, a small extension
(layer/extensions/menu).

Nothing is found by a number or a place: the toolbar's script and the address bar list's by the names of their parts,
the toolbar's page by its script. Every part in NEEDED has to be there, or NotThere says what is missing. An engine
without them, or on which the start test finds this bar not working (layercheck.check_top), gets the engine's own bar,
menu button and list back (level "bar"), and everything else works as before."""
import gzip
import os
import re

from . import pages

FEATURES = "InitialWebUI,WebUIToolbar"
MARK = "--dadsfam-top"                # a variable in top.css: how the start test sees that our look is there
SCRIPT = "webui_toolbar.js"           # the page is found by this
NEEDED = ("toolbar-app", "location-bar", "app-menu-button", "webui-toolbar-extension")
LIST = "omnibox-popup-app"
MENU = "menu"                         # the extension's folder: there only at the level that has this bar
# the shared colours reach this page too, with a dark background for a whole page: the bar is seen through
CLEAR = "html:not(#a):not(#b),body{background:transparent!important}"


class NotThere(Exception):
    """This engine's toolbar page isn't as DadsFam's bar needs it."""


def read(folder, menu_id, shield_id):
    """(the styles, the script) of DadsFam's bar from the layer's "pages" folder, checked."""
    with open(os.path.join(folder, "top.css"), encoding="utf-8") as f:
        parts, texts, sheets = pages.pieces(f.read(), "top.css")
    if texts or sheets or MARK not in parts.get("toolbar-app", ""):
        raise ValueError("top.css isn't as it should be")
    with open(os.path.join(folder, "top.js"), encoding="utf-8") as f:
        script = f.read()
    for name, ext_id in ("@MENU_ID@", menu_id), ("@MEERKAT_ID@", shield_id):
        if not re.fullmatch("[a-p]{32}", ext_id or "") or script.count(name) != 1 or "</script" in script:
            raise ValueError("top.js isn't as it should be")
        script = script.replace(name, ext_id)
    return parts, script


class _Look:
    """Only the parts of top.css, for pages.dress_script."""
    everywhere, texts, sheets = "", {}, {}

    def __init__(self, parts):
        self.parts = parts


def dress(pak, folder, menu_id, shield_id, out=print):
    """Puts DadsFam's bar in the pack. Returns the numbers of the pages it is in, which pages.dress then leaves alone;
    NotThere (and nothing changed) when this engine doesn't have them all."""
    parts, script = read(folder, menu_id, shield_id)
    look, found, new = _Look(parts), set(), {}
    page = menu = 0
    for number, blob in pak.items.items():
        opened = pages.open_text(blob) if len(blob) > 400 else None
        if not opened:
            continue
        text, packed = opened
        if SCRIPT in text and "</style>" in text and text.lstrip()[:9].lower() == "<!doctype":
            text, page = text.replace("</style>", CLEAR + "</style>", 1), page + 1
        elif "css`" in text and pages.part_names(text) & {"toolbar-app", "app-menu-button", "location-bar", LIST}:
            names = pages.part_names(text)
            text = pages.dress_script(text, look, found, {})
            if "app-menu-button" in names and "webui-toolbar-extension" in names:
                text, menu = text.rstrip() + "\n" + script, menu + 1
        else:
            continue
        new[number] = (text, packed)
    missing = [n for n in NEEDED if n not in found]
    if page != 1 or menu != 1 or missing:
        raise NotThere("this engine's toolbar page isn't as DadsFam's bar needs it (" + ", ".join(
            [*missing, *(["its page"] if page != 1 else []), *(["its menu button"] if menu != 1 else [])]) + ")")
    for number, (text, packed) in new.items():
        data = text.encode("utf-8")
        pak.items[number] = gzip.compress(data, 9, mtime=0) if packed else data
    left = sorted(set(parts) - found)
    out(f"top bar: DadsFam's, in {len(new)} files" + (f"; not found in this engine: {', '.join(left)}" if left else ""))
    return set(new)
