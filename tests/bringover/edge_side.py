# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""A made-up person's Microsoft Edge, filled by the real Edge itself (for run.py, in its container without a network).
Every site ends in .example and is answered by this test."""
import http.server
import json
import os
import sqlite3
import subprocess
import threading
import time

import cdp

PORT, WEB = 9333, 8099
LOGINS = [("https://shop.example/", "sam@family.example", "Edge-Made-Up-1-pädström"), ("https://bank.example/", "sam", "Edge-Made-Up-2-\u6f22\u5b57-\U0001f98a"),
          ("https://long.example/", "long", "Edge-Made-Up-3-" + "x" * 300)]
FILL = """(async () => {
  const add = (parentId, title, url) => chrome.bookmarks.create({ parentId, title, url });
  await add("1", "Braai", "https://braai.example/");
  const f = await add("1", "Work"); await add(f.id, "Mail <b> & more", "https://mail.example/?a=1&b=2");
  const g = await add(f.id, "Deep"); await add(g.id, "漢字", "https://deep.example/");
  await add("1", "Engine page", "edge://settings/"); await add("2", "Later", "https://later.example/");
  return "ok"; })()"""
BAR = [["Braai", "https://braai.example/"], ["Work", [["Mail <b> & more", "https://mail.example/?a=1&b=2"], ["Deep", [["漢字", "https://deep.example/"]]]]]]
OTHER = [["Later", "https://later.example/"]]
FOUND = ["4 bookmarks", "3 pages from the last 90 days", "3 passwords"]


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(f"<title>Page {self.path[1:]}</title>".encode())

    def log_message(self, *a):
        pass


def _has(path, words):
    try:
        with open(path, "rb") as f:
            return words in f.read()
    except FileNotFoundError:
        return False


def fill(person_env, folder, open_tab, more=()):
    """Starts Edge on folder, fills it the way its own pages do, closes it. Returns what Edge itself says it has."""
    web = http.server.ThreadingHTTPServer(("127.0.0.1", WEB), Page)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    p = subprocess.Popen(["runuser", "-u", "person", "--", *person_env, "/edge/msedge", "--no-first-run", "--no-default-browser-check",
                          f"--remote-debugging-port={PORT}", f"--user-data-dir={folder}", "--disable-gpu",
                          f"--host-resolver-rules=MAP *.example 127.0.0.1:{WEB}, MAP * ~NOTFOUND", *more, "about:blank"],
                         stdout=open("/out/edge.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(100):
        time.sleep(0.3)
        try:
            cdp.targets(PORT)
            break
        except OSError:
            pass
    says = []
    open_tab("edge://favorites/", PORT)
    says.append(cdp.evaluate(PORT, "edge://favorites", FILL, 20))
    for page in ("one", "two", "old"):
        open_tab(f"http://news.example/{page}", PORT)
    open_tab("https://nothing.invalid/", PORT)
    says += passwords(open_tab)
    # Edge writes its history and its bookmarks down some ten seconds later, each in its own time; closed before
    # that, it can lose them (the history's database is locked as long as Edge is open)
    there = {"History": b"http://news.example/old", "Bookmarks": b"https://later.example/"}
    for _ in range(80):
        there = {name: words for name, words in there.items() if not _has(f"{folder}/Default/{name}", words)}
        if not there:
            break
        time.sleep(0.5)
    else:
        says.append(f"Edge didn't write down: {', '.join(there)}")
    subprocess.run(["pkill", "-TERM", "-o", "-f", "^/edge/msedge"])
    p.wait(30)
    time.sleep(1)
    db = sqlite3.connect(f"{folder}/Default/History")                    # one visit gets an old date, one page stays recent
    db.execute("INSERT INTO urls (url, title, visit_count, typed_count, last_visit_time, hidden) VALUES ('https://ancient.example/', 'Long ago', 1, 0, 1, 0)")
    old = int((time.time() - 200 * 86400 + 11644473600) * 1e6)
    db.execute("INSERT INTO visits (url, visit_time, from_visit, transition, segment_id, visit_duration) "
               "VALUES ((SELECT id FROM urls WHERE url LIKE '%ancient%'), ?, 0, 805306368, 0, 0)", (old,))
    db.commit()
    db.close()
    web.shutdown()
    subprocess.run(["chown", "-hR", "person:", folder], check=True)
    return says


def passwords(open_tab):
    """Edge's settings pages are a kind of their own in its list, which cdp.evaluate doesn't look at."""
    open_tab("edge://settings/autofill/passwords", PORT)
    time.sleep(2)
    keep = cdp.targets
    cdp.targets = lambda port: [{**t, "type": "page" if t["type"] == "browser_ui" else t["type"]} for t in keep(port)]
    try:
        return [cdp.evaluate(PORT, "edge://settings", "chrome.passwordsPrivate.addPassword({url: %s, username: %s, password: %s, note: '', useAccountStore: false})"
                             ".then(() => 'ok', e => String(e))" % tuple(json.dumps(x) for x in login), 20) for login in LOGINS]
    finally:
        cdp.targets = keep


def locks(folder):
    db = sqlite3.connect(f"file:{folder}/Default/Login Data?mode=ro", uri=True)
    try:
        return {bytes(r[0])[:3] for r in db.execute("SELECT password_value FROM logins WHERE length(password_value) > 0")}
    finally:
        db.close()
