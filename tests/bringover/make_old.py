#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Made-up DadsFam Browser profiles, made by the real DadsFam Browser, for the tests of bringing things over.

    python3 make_old.py MARIONETTE_FOLDER ENGINE OUT

MARIONETTE_FOLDER has DadsFam Browser's own tests/marionette.py. OUT gets the folders "plain", "primary" (its passwords
are behind the primary password below) and "open" (copied while the browser had it open, with its newest history only in
places.sqlite-wal). Nothing in them is anybody's: every site ends in .example."""
import os
import shutil
import sys
import time

PRIMARY = "Braai-Vleis-ä-42"
LOGINS = [
    # origin, form address, realm, user, password
    ("https://shop.example", "https://shop.example", None, "sam@family.example", "Made-Up-1-pädström"),
    ("https://school.example", "", None, "sam", "Made-Up-2-\u6f22\u5b57-\U0001f98a"),
    ("https://school.example", "", None, "alex", "Made-Up-3"),
    ("https://nouser.example", "https://nouser.example", None, "", "Made-Up-4"),
    ("http://old.example:8080", "http://old.example:8080", None, "gran", "Made-Up-5 with spaces "),
    ("https://router.example", None, "Router", "admin", "Made-Up-6-http-auth"),
    ("https://long.example", "https://long.example", None, "long", "Made-Up-7-" + "x" * 300),
]
FILL = """
const { PlacesUtils } = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
const B = PlacesUtils.bookmarks, F = B.TYPE_FOLDER, day = 86400000, now = Date.now();
await B.eraseEverything();
const add = (parentGuid, title, url) => B.insert({ parentGuid, title, url });
await add(B.toolbarGuid, "DadsFam", "https://www.dadsfam.example/");
const school = await B.insert({ parentGuid: B.toolbarGuid, type: F, title: "School" });
await add(school.guid, "Maths <homework> & more", "https://school.example/maths?a=1&b=2");
const deep = await B.insert({ parentGuid: school.guid, type: F, title: "Grade 7" });
await add(deep.guid, "Bibliotéka \u6f22\u5b57", "https://library.example/%C3%A9");
await B.insert({ parentGuid: B.toolbarGuid, type: B.TYPE_SEPARATOR });
await add(B.toolbarGuid, "", "https://notitle.example/");
await add(B.menuGuid, "Recipes", "https://food.example/braai");
await add(B.menuGuid, "Same as on the toolbar", "https://www.dadsfam.example/");
await add(B.unfiledGuid, "Later", "https://later.example/");
await add(B.unfiledGuid, "Tidy the page", "javascript:void(document.title='tidy')");
await add(B.unfiledGuid, "Settings", "about:preferences");
await B.insert({ parentGuid: B.menuGuid, type: F, title: "Empty folder" });
PlacesUtils.tagging.tagURI(Services.io.newURI("https://later.example/"), ["sometime"]);
const T = PlacesUtils.history.TRANSITIONS, pages = [];
for (let i = 0; i < arguments[0]; i++)
  pages.push({ url: `https://news.example/story-${i}`, title: `Story ${i}`, visits: [{ date: new Date(now - (i % 80) * day - i * 1000), transition: T.LINK }] });
pages.push({ url: "https://www.dadsfam.example/", title: "DadsFam", visits: [1, 2, 3].map(d => ({ date: new Date(now - d * day), transition: T.TYPED })) });
pages.push({ url: "https://ancient.example/", title: "Long ago", visits: [{ date: new Date(now - 200 * day), transition: T.LINK }] });
pages.push({ url: "https://both.example/", title: "Old and new", visits: [{ date: new Date(now - 200 * day) }, { date: new Date(now - 5 * day) }] });
pages.push({ url: "https://file.example/a.zip", title: "a.zip", visits: [{ date: new Date(now - day), transition: T.DOWNLOAD }] });
await PlacesUtils.history.insertMany(pages);
const old = await Services.logins.getAllLogins();
for (const l of old) Services.logins.removeLogin(l);
const LI = Components.Constructor("@mozilla.org/login-manager/loginInfo;1", Ci.nsILoginInfo, "init");
for (const [o, f, r, u, p] of arguments[1]) await Services.logins.addLoginAsync(new LI(o, f, r, u, p, "", ""));
return [(await Services.logins.getAllLogins()).length, pages.length];
"""


def main(argv):
    sys.path.insert(0, argv[1])
    from marionette import Browser
    engine, out = argv[2], argv[3]
    os.makedirs(out, exist_ok=True)
    prefs = {"places.history.expiration.max_pages": 200000, "browser.shell.checkDefaultBrowser": False}
    for kind in ("plain", "primary"):
        folder = os.path.join(out, kind)
        shutil.rmtree(folder, ignore_errors=True)
        b = Browser(engine, folder, args=("--headless",), prefs=prefs)
        try:
            if kind == "primary":
                b.ajs("""const t = Cc["@mozilla.org/security/internalkeytoken;1"].createInstance(Ci.nsIPKCS11Token);
                         await t.changePassword("", arguments[0]);
                         if (!t.hasPassword) throw new Error("no primary password was set");""", PRIMARY)
            print(kind, b.ajs(FILL, 60 if kind == "plain" else 5, LOGINS, timeout=60000), flush=True)
            if kind == "plain":
                time.sleep(4)                                # logins.json is written a moment later
                live = os.path.join(out, "open")
                shutil.rmtree(live, ignore_errors=True)
                shutil.copytree(folder, live, symlinks=True,
                                ignore=shutil.ignore_patterns("cache2", "startupCache", "*-shm", "*-journal", "lock"))
        finally:
            try:
                b.ajs("setTimeout(() => Services.startup.quit(Ci.nsIAppStartup.eForceQuit), 200);")
                b.proc.wait(30)
            except Exception:  # noqa: BLE001
                b.proc.kill()
        os.path.exists(os.path.join(folder, "user.js")) and os.unlink(os.path.join(folder, "user.js"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
