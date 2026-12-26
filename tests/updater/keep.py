# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""A person's own things in Meerkat, put in before an update and looked for after it: bookmarks, a password, history,
settings of the engine and of the extensions (used by run.py here and by tests/wine/run.py, in their containers only).

plant() and look() need a running browser with a debugging port; on_disk() a closed one."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.request

sys.path[:0] = [p for p in ("/src/tests", "/src/tests/bringover") if p not in sys.path]
import cdp  # noqa: E402
from want import ADD, KEYS, TREE  # noqa: E402

MARKS = [["Kept bookmark", "https://kept.example/"], ["Kept folder", [["Inside", "https://inside.example/a?b=1"]]]]
LOGIN = ("https://kept.example/", "thabo", "Kept-Made-Up-1")
SETTINGS = {"bookmark_bar.show_on_all_tabs": True, "webkit.webprefs.default_font_size": 19, "download.prompt_for_download": True}


def tab(port, url):
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{url}", method="PUT"), timeout=10) as r:
        r.read()
    time.sleep(3)


def ask(port, match, code, wait=30):
    try:
        return cdp.evaluate(port, match, code, wait)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - cdp.py stops the program when a page is missing
        return f"{type(e).__name__}: {e}"


def plant(port, meerkat):
    tab(port, "chrome://bookmarks/")
    ask(port, "chrome://bookmarks", """(async () => { await chrome.bookmarks.create({parentId: "1", title: "Kept bookmark", url: "https://kept.example/"});
        const f = await chrome.bookmarks.create({parentId: "1", title: "Kept folder"});
        await chrome.bookmarks.create({parentId: f.id, title: "Inside", url: "https://inside.example/a?b=1"}); return 1; })()""")
    tab(port, "chrome://password-manager/passwords")
    ask(port, "chrome://password-manager", ADD % tuple(json.dumps(x) for x in LOGIN))
    tab(port, "chrome://settings/")
    for key, value in SETTINGS.items():
        ask(port, "chrome://settings", f"chrome.settingsPrivate.setPref({json.dumps(key)}, {json.dumps(value)})")
    ask(port, f"{meerkat}/background.js", "chrome.storage.local.set({keptByTest: 'yes'}).then(() => 1)")
    ask(port, "background.html", "new Promise(r => chrome.storage.local.set({keptByTest: 'yes'}, () => r(1)))")
    time.sleep(4)
    return look(port, meerkat)


def look(port, meerkat):
    out = {}
    tab(port, "chrome://bookmarks/")
    tree = ask(port, "chrome://bookmarks", TREE)
    out["bookmarks"] = tree[0][1] if isinstance(tree, list) else tree
    tab(port, "chrome://password-manager/passwords")
    names = ask(port, "chrome://password-manager", KEYS)
    out["passwords"] = [n for n, _ in names] if isinstance(names, list) else names
    tab(port, "chrome://settings/")
    out["settings"] = {k: ask(port, "chrome://settings", f"chrome.settingsPrivate.getPref({json.dumps(k)}).then(p => p.value)") for k in SETTINGS}
    out["meerkat's own settings"] = ask(port, f"{meerkat}/background.js", "chrome.storage.local.get('keptByTest').then(v => v.keptByTest)")
    out["uBlock Origin's own settings"] = ask(port, "background.html", "new Promise(r => chrome.storage.local.get('keptByTest', v => r(v.keptByTest)))")
    return out


WANT = {"bookmarks": MARKS, "passwords": [LOGIN[0] + " " + LOGIN[1]], "settings": SETTINGS,
        "meerkat's own settings": "yes", "uBlock Origin's own settings": "yes"}


def helper(port, meerkat):
    """Can the start page talk to Meerkat's helper (the "bring your things over" page needs it)?"""
    tab(port, f"chrome-extension://{meerkat}/import.html")
    time.sleep(4)
    return ask(port, "/import.html", """(async () => ({ allowed: await chrome.permissions.contains({permissions: ["nativeMessaging"]}),
        says: document.getElementById("say-words").textContent || document.getElementById("n-bookmarks").textContent }))()""")


def on_disk(profile):
    """The locked password and the visits, straight from the files."""
    out = {}
    with tempfile.TemporaryDirectory() as t:
        for name, sql in (("Login Data", "SELECT signon_realm, username_value, password_value FROM logins ORDER BY id"),
                          ("History", "SELECT u.url, v.visit_time FROM visits v JOIN urls u ON u.id = v.url WHERE u.url LIKE 'http%' ORDER BY v.id")):
            for end in ("", "-journal", "-wal"):
                if os.path.exists(f"{profile}/Default/{name}{end}"):
                    shutil.copyfile(f"{profile}/Default/{name}{end}", f"{t}/{name}{end}")
            db = sqlite3.connect(f"{t}/{name}")
            out[name] = [tuple(bytes(x).hex() if isinstance(x, bytes) else x for x in r) for r in db.execute(sql)]
            db.close()
    try:
        with open(f"{profile}/Local State", encoding="utf-8") as f:
            out["key"] = (json.load(f).get("os_crypt") or {}).get("encrypted_key")
    except (OSError, ValueError):
        out["key"] = None
    return out


def same_on_disk(before, after):
    """The password still locked with the same key and unchanged, and every visit still there."""
    return (before["Login Data"] == after["Login Data"] and bool(before["Login Data"]) and before["key"] == after["key"]
            and bool(before["History"]) and not set(before["History"]) - set(after["History"]))
