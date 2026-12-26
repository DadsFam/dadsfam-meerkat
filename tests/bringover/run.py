#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Bringing things over from DadsFam Browser, as a person does it: the installed package, its start page, the import page
and its buttons, on a private screen, with the made-up profiles of make_old.py (inside a throwaway container; see run.sh).

    run.py plain|open|primary|none      which old profile the made-up person has ("plain" with a GNOME keyring)

/old has the profiles, /rel the package, /engine an unpacked engine, /out takes pictures and results.json."""
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import traceback
import urllib.request

sys.dont_write_bytecode = True
sys.path[:0] = ["/src/tests", "/src/tests/bringover"]
import cdp  # noqa: E402
import make_old  # noqa: E402

KIND = sys.argv[1]
HOME = "/home/person"
DATA, PROFILE = f"{HOME}/.local/share/dadsfam-meerkat", f"{HOME}/.config/dadsfam-meerkat"
OLD = f"{HOME}/.local/share/dadsfam-browser/profile"
OUT, PORT, DISPLAY, RUN = "/out", 9222, ":77", "/tmp/run-person"
MINE = "Meerkat-Own-1"                    # the person has another password in Meerkat for a name and site of the old one
results = []


def record(name, ok, detail=""):
    results.append({"name": name, "ok": bool(ok), "detail": str(detail)})
    print(f"{'ok  ' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""), flush=True)


def person(cmd, **kw):
    return subprocess.run(["runuser", "-u", "person", "--", *cmd], capture_output=True, text=True, **kw)


def session():
    """A made-up desktop session: a screen, D-Bus and (plain) an unlocked GNOME keyring."""
    os.makedirs(RUN, mode=0o700, exist_ok=True)
    shutil.chown(RUN, "person", "person")
    env = {"HOME": HOME, "USER": "person", "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "XDG_RUNTIME_DIR": RUN, "DISPLAY": DISPLAY,
           "XDG_CURRENT_DESKTOP": "GNOME" if KIND == "plain" else "X-Test", "DADSFAM_MEERKAT_NO_WATCH": "1"}
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    subprocess.Popen(["runuser", "-u", "person", "--", "Xvfb", DISPLAY, "-screen", "0", "1280x900x24", "-nolisten", "tcp"], **quiet)
    r = person(["env", "-i", *(f"{k}={v}" for k, v in env.items()), "dbus-daemon", "--session", "--fork", "--print-address"])
    env["DBUS_SESSION_BUS_ADDRESS"] = r.stdout.strip()
    whole = ["env", "-i", *(f"{k}={v}" for k, v in env.items())]
    if KIND == "plain":
        p = subprocess.run(["runuser", "-u", "person", "--", *whole, "gnome-keyring-daemon", "--unlock", "--components=secrets",
                            "--daemonize"], input=b"made-up-login", **quiet)
        record("the test session has a keyring", p.returncode == 0)
    subprocess.Popen(["runuser", "-u", "person", "--", *whole, "openbox"], **quiet)
    time.sleep(1)
    return whole


def browsers():
    out = []
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                with open(f"/proc/{p}/cmdline", "rb") as f:
                    line = f.read().decode("utf-8", "replace").replace("\0", " ")      # the engine joins it with spaces
            except OSError:
                continue
            if line.split(" ")[0].endswith("/chrome") and " --type=" not in line and "--headless=new" not in line:
                out.append((int(p), line))
    return out


def pages():
    try:
        return [t["url"] for t in cdp.targets(PORT) if t["type"] == "page"]
    except (OSError, ValueError):
        return []


def until(test, seconds=30, every=0.3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = test()
        if v:
            return v
        time.sleep(every)
    return None


def start(env):
    subprocess.Popen(["runuser", "-u", "person", "--", *env, "/usr/bin/dadsfam-meerkat", f"--remote-debugging-port={PORT}"],
                     stdout=open(f"{OUT}/browser.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    until(pages, 40, 0.2)
    time.sleep(2)


def stop():
    for pid, _ in browsers():
        os.kill(pid, signal.SIGTERM)
    until(lambda: not browsers(), 30, 0.2)
    time.sleep(0.5)


def js(match, code, wait=20):
    try:
        return cdp.evaluate(PORT, match, code, wait)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - cdp.py stops the program when a page is missing
        return f"{type(e).__name__}: {e}"


def open_tab(url):
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?{url}", method="PUT"), timeout=10) as r:
        r.read()
    time.sleep(1.5)


def picture(name):
    person(["env", f"DISPLAY={DISPLAY}", "import", "-window", "root", f"{RUN}/{name}.png"])
    shutil.copyfile(f"{RUN}/{name}.png", f"{OUT}/{name}.png")


def sums(folder):
    out = {}
    for top, _, files in os.walk(folder):
        out[top] = os.lstat(top).st_mtime_ns
        for f in files:
            p = os.path.join(top, f)
            s = os.lstat(p)
            if os.path.islink(p):
                what = os.readlink(p)
            else:
                with open(p, "rb") as g:
                    what = hashlib.sha256(g.read()).hexdigest()
            out[p] = (what, s.st_mtime_ns, s.st_size)
    return out


def readable_passwords():
    """Files of this person (or anybody's temporary ones) with a made-up password in them as text."""
    want = []
    for p in [x[4] for x in make_old.LOGINS] + [make_old.PRIMARY]:
        want += [p.encode("utf-8"), p.encode("utf-16-le"), json.dumps(p)[1:-1].encode()]
    found = []
    for base in (HOME, "/tmp", "/var/tmp", "/run", "/dev/shm"):
        for top, _, files in os.walk(base):
            for f in files if "/engines/" not in top else ():
                p = os.path.join(top, f)
                try:
                    if os.path.isfile(p) and not os.path.islink(p):
                        with open(p, "rb") as g:
                            data = g.read()
                        if any(w in data for w in want):
                            found.append(p)
                except OSError:
                    pass
    return found


def import_done(before):
    """The job's result, once the browser it opens again is there too."""
    def there():
        try:
            with open(f"{DATA}/bring-over.json") as f:
                r = json.load(f)
        except (OSError, ValueError):
            return None
        return r if r != before and any("import.html#done" in c for _, c in browsers()) else None
    return until(there, 45)


READY = """
import os, shutil, sys
sys.path.insert(0, "/usr/lib/dadsfam-meerkat/app")
from dadsfam_meerkat import layer
from dadsfam_meerkat.update import Updater
u = Updater()
os.makedirs(u.p.engines, exist_ok=True)
folder = os.path.join(u.p.engines, "159.0.8154.112-1_test")
shutil.copytree("/engine", folder, symlinks=True, ignore=shutil.ignore_patterns("extensions", "chrome-wrapper", "chromedriver"))
layer.apply(folder, "linux", u.layer, "full", u.layer.bundled_ublock(), {"engine": "159.0.8154.112-1"}, lambda line: None)
u.switch(folder)
print(u.ready())"""


def install():
    rpm = [n for n in os.listdir("/rel") if n.endswith(".rpm")][0]
    r = subprocess.run(["rpm", "-U", "--nosignature", "--nodeps", f"/rel/{rpm}"], capture_output=True, text=True)
    record("the package installs", r.returncode == 0, r.stderr[-300:])
    if KIND != "none":
        os.makedirs(os.path.dirname(OLD))
        shutil.copytree(f"/old/{KIND}", OLD, symlinks=True)
    subprocess.run(["chown", "-hR", "person:", HOME], check=True)
    r = person(["env", f"HOME={HOME}", "python3", "-I", "-B", "-c", READY])
    record("an engine is ready", r.stdout.strip() == "True", r.stdout[-200:] + r.stderr[-400:])
    if not results[-1]["ok"]:
        raise RuntimeError("no engine")


ADD = ("new Promise(r => chrome.passwordsPrivate.addPassword({url: %s, username: %s, password: %s, note: '', useAccountStore: false},"
       " () => r(chrome.runtime.lastError?.message || 'ok')))")
KEYS = "chrome.passwordsPrivate.getCredentialGroups().then(gs => gs.flatMap(g => g.entries.map(e => [e.affiliatedDomains[0].signonRealm + ' ' + e.username, e.id])))"
TREE = "chrome.bookmarks.getTree().then(t => { const f = n => n.children ? [n.title, n.children.map(f)] : [n.title, n.url]; return t[0].children.map(f); })"
HISTORY_ROWS = "document.querySelector('history-app').shadowRoot.querySelector('#history').shadowRoot.querySelectorAll('history-item').length"
BAR = [["Mine", "https://mine.example/"], ["DadsFam", "https://www.dadsfam.example/"],
       ["School", [["Maths <homework> & more", "https://school.example/maths?a=1&b=2"], ["Grade 7", [["Bibliotéka 漢字", "https://library.example/%C3%A9"]]]]],
       ["", "https://notitle.example/"]]
OTHER = [["Recipes", "https://food.example/braai"], ["Same as on the toolbar", "https://www.dadsfam.example/"], ["Later", "https://later.example/"],
         ["Tidy the page", "javascript:void(document.title='tidy')"]]


def chosen_page(mid):
    open_tab(f"chrome-extension://{mid}/import.html")
    until(lambda: js("import.html", "document.getElementById('choose').hidden === false") is True)


def after_checks(got, tabs):
    """What is really in Meerkat's profile: first the files with the browser closed, then its own pages."""
    stop()
    db = sqlite3.connect(f"{PROFILE}/Default/Login Data")
    kinds = {bytes(r[0])[:3] for r in db.execute("SELECT password_value FROM logins")}
    db.close()
    record("the engine locked every password its own way" + (", with the keyring's key" if KIND == "plain" else ""),
           kinds == ({b"v11"} if KIND == "plain" else {b"v10"}), kinds)
    h = sqlite3.connect(f"{PROFILE}/Default/History")
    visits, sites = h.execute("SELECT count(*), count(DISTINCT v.url) FROM visits v JOIN visit_source s ON s.id = v.id WHERE s.source = 3").fetchone()
    unwanted = h.execute("SELECT count(*) FROM urls WHERE url LIKE '%ancient%' OR url LIKE '%file.example%'").fetchone()[0]
    top = h.execute("SELECT visit_count, typed_count, title FROM urls WHERE url = 'https://www.dadsfam.example/'").fetchone()
    whole = h.execute("PRAGMA integrity_check").fetchone()[0]
    h.close()
    record("history: the right visits, no very old ones or downloads, the database whole",
           visits == (9 if KIND == "primary" else 64) == (got.get("history") or {}).get("added") and not unwanted
           and top == (3, 3, "DadsFam") and whole == "ok", f"{visits} visits, {sites} pages, {top}, {whole}")
    start(ENV)
    now = pages()
    record("the tabs that were open are there", not [u for u in tabs if u not in now], f"before {tabs}, now {now}")
    open_tab("chrome://bookmarks/")
    tree = js("chrome://bookmarks", TREE)
    right = isinstance(tree, list) and tree[0][1] == BAR and tree[1][1] == OTHER
    record("the bookmarks are right, in their folders and order", right, "" if right else tree)
    open_tab("chrome://password-manager/passwords")
    time.sleep(1)
    have = {}
    for name, i in js("chrome://password-manager", KEYS) or []:
        have[name] = js("chrome://password-manager", f"chrome.passwordsPrivate.requestPlaintextPassword({i}, 'COPY').then(() => 'copied', e => 'ERR ' + (e?.message ?? e))")
    want = {f"{o}/ {u}" for o, _, r, u, _ in make_old.LOGINS if r is None}
    record("the password page lists every name and site once", set(have) == want, have if set(have) != want else "")
    open_tab("chrome://history/")
    rows = until(lambda: js("chrome://history", HISTORY_ROWS) or None, 10)
    record("the history page shows the pages", isinstance(rows, int) and rows > 0, rows)
    picture("5-history")


def stored():
    """The passwords themselves, to the letter. Without a keyring the engine on Linux locks them with a key that is the
    same everywhere ("v10"), so this test can open them; with a keyring ("v11") it can't, which is the point of it."""
    sys.path.insert(0, "/src/app")
    from dadsfam_meerkat import olddata
    key = hashlib.pbkdf2_hmac("sha1", b"peanuts", b"saltysalt", 1, 16)
    db = sqlite3.connect(f"{PROFILE}/Default/Login Data")
    have = {r + " " + u: olddata._unpad(olddata.aes_cbc_decrypt(key, b" " * 16, bytes(p)[3:]), 16).decode("utf-8")
            for r, u, p in db.execute("SELECT signon_realm, username_value, password_value FROM logins")}
    db.close()
    want = {f"{o}/ {u}": p for o, _, r, u, p in make_old.LOGINS if r is None}
    want["https://shop.example/ sam@family.example"] = MINE
    record("every password is right to the letter, and Meerkat's own was kept", have == want,
           "" if have == want else {k: have.get(k) == want.get(k) for k in {**have, **want}})


def main():
    global ENV
    install()
    old = sums(OLD) if KIND != "none" else {}
    ENV = session()
    start(ENV)
    card = until(lambda: js("newtab", "document.getElementById('bring').hidden === false") is True, 8)
    mid = js("newtab", "chrome.runtime.id")
    if KIND == "none":
        record("no DadsFam Browser: the start page doesn't offer anything", not card)
        open_tab(f"chrome-extension://{mid}/import.html")
        words = until(lambda: (lambda t: t if isinstance(t, str) and "wasn't found" in t else None)(js("import.html", "document.getElementById('say-words').textContent")))
        record("no DadsFam Browser: the page says so", words, words)
        picture("none")
        stop()
        return
    record("the start page offers it", card, js("newtab", "document.querySelector('#bring .words').innerText"))
    picture("1-start")
    # the person's own things in Meerkat: a bookmark, and a password for a name and site that the old browser has too
    open_tab("chrome://bookmarks/")
    js("chrome://bookmarks", "chrome.bookmarks.create({parentId: '1', title: 'Mine', url: 'https://mine.example/'}).then(() => 1)")
    open_tab("chrome://password-manager/passwords")
    record("a password of the person's own is in Meerkat first",
           js("chrome://password-manager", ADD % ("'https://shop.example/'", "'sam@family.example'", json.dumps(MINE))) == "ok")
    chosen_page(mid)
    says = js("import.html", "['n-bookmarks','n-history','n-passwords'].map(i => document.getElementById(i).textContent)")
    want = ["8 bookmarks", ("7" if KIND == "primary" else "62") + " pages from the last 90 days",
            "7 passwords" + (", behind your primary password" if KIND == "primary" else "")]
    record("the page shows what it found, before anything is done", says == want, says)
    picture("2-found")
    record("looking changed nothing in the old profile", sums(OLD) == old)
    secret = f"document.getElementById('primary').value = {json.dumps(make_old.PRIMARY)}"
    if KIND == "primary":
        js("import.html", "document.getElementById('primary').value = 'wrong'; document.getElementById('go').click()")
        wrong = until(lambda: js("import.html", "document.getElementById('wrong').textContent") or None)
        time.sleep(3)
        record("a wrong primary password: it says so and nothing closes", "isn't right" in str(wrong) and len(browsers()) == 1, wrong)
        picture("2b-wrong")
        js("import.html", secret)
    tabs = sorted(u for u in pages() if "import.html" not in u)
    t = time.monotonic()
    js("import.html", "document.getElementById('go').click()", 5)
    until(lambda: not browsers(), 20, 0.1)
    time.sleep(1.5)
    picture("3-window")
    got = import_done(None) or {}
    took = time.monotonic() - t
    time.sleep(4)
    picture("4-done")
    record("it closes, does the work and opens again by itself", got and "problem" not in got, f"{took:.1f} s; {got}")
    record("counts: passwords", got.get("passwords") == {"added": 5, "already": 1, "windows": 1, "bad": 0}, got.get("passwords"))
    record("counts: bookmarks", got.get("bookmarks") == {"added": 8, "already": 0, "bad": 0}, got.get("bookmarks"))
    record("the old profile is byte for byte what it was", sums(OLD) == old)
    left = readable_passwords()
    record("no password as readable text in any file", not left, left)
    left = [n for d in (RUN, DATA) for n in os.listdir(d) if n.startswith(("dadsfam-meerkat-", ".tmp-"))]
    record("no temporary folder left behind", not left, left)
    after_checks(got, tabs)
    chosen_page(mid)
    if KIND == "primary":
        js("import.html", secret)
    js("import.html", "document.getElementById('go').click()", 5)
    again = import_done(got) or {}
    record("a second time brings nothing twice", "problem" not in again and [again.get(k, {}).get("added") for k in ("bookmarks", "history", "passwords")] == [0, 0, 0], again)
    record("the old profile is still byte for byte what it was", sums(OLD) == old)
    left = readable_passwords()
    record("still no password as readable text in any file", not left, left)
    time.sleep(3)
    picture("6-again")
    stop()
    if KIND != "plain":
        stored()


ENV = []
try:
    main()
except Exception as e:  # noqa: BLE001
    traceback.print_exc()
    record("the test itself", False, f"{type(e).__name__}: {e}")
if os.path.exists(f"{DATA}/update.log"):
    shutil.copyfile(f"{DATA}/update.log", f"{OUT}/update.log")
    with open(f"{OUT}/update.log") as f:
        record("the log names no site and no person", not re.search(r"\.example|sam|Made-Up", f.read()))
with open(f"{OUT}/results.json", "w") as f:
    json.dump(results, f, indent=1)
bad = sum(not r["ok"] for r in results)
print(f"{len(results) - bad} passed, {bad} failed")
sys.exit(1 if bad else 0)
