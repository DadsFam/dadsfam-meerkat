# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Brings bookmarks, history and saved passwords over from DadsFam Browser or Microsoft Edge, when the person asks for it on Meerkat's
"Bring your things over" page (import.html).

1. The page talks to the helper (host(), the browser starts it: Chromium's native messaging). Only Meerkat's own
   extension may. The helper says which browsers are here (sources()), looks at the one the person picks and says what
   is there; nothing is changed.
2. "Bring them over" makes the helper start the job (Job.run) in a process of its own, with what the person chose and,
   where there is one, the primary password, through a pipe. The job
   - reads everything from the old profile first (olddata.py, edgedata.py; that profile is never written to),
   - closes the browser the ordinary way (the open tabs come back afterwards),
   - gives bookmarks and passwords to the engine itself, started out of sight on the same profile and with no network,
     so that the passwords are locked by the engine the way it locks its own; they only travel through a pipe,
   - puts the visits into the engine's history database in one step (all or nothing) while the browser is closed,
   - writes how many came over (numbers only: bring-over.json) and opens the browser again on the page, which says so.

What is in Meerkat already wins: a bookmark that is in the same folder, a password for the same name on the same site and
a visit that came over before are left as they are, so doing it twice adds nothing twice. No password is ever written to
a readable file."""
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import struct
import subprocess
import sys
import time

from . import edgedata, layer, layercheck, olddata, selftest, util
from .olddata import NeedsPrimary, OldProblem

NAME = "za.co.dadsfam.meerkat"
WHAT = ("bookmarks", "history", "passwords")
RESULT = "bring-over.json"
ASIDE = "Sessions.bring-over"
CLOSE_WAIT = 40.0
EPOCH = 11644473600                                 # Chromium counts from 1601
CORE = {olddata.LINK: 0, olddata.PERMANENT: 0, olddata.TEMPORARY: 0, olddata.TYPED: 1, olddata.BOOKMARK: 2, olddata.RELOAD: 8}
WHOLE_CHAIN = 0x30000000                            # a visit that no redirect led to
FROM_FIREFOX = 3                                    # visit_source: "imported from Firefox"

HEADING = "Bringing your things over"
FIRST = "Meerkat closes for a moment and opens again by itself, with your tabs."


def _page_url(places):
    ids = util.read_json(os.path.join(places.layer, "ids.json"), {}) or {}
    return f"chrome-extension://{ids.get('meerkat')}/import.html#done"


# ------------------------------------------------------------------------------------------------ the browsers

def sources():
    """What can be brought over from, by its name for the page: {id: a reader}. An id is all the page can ask for: it
    never gives the helper a folder."""
    old = olddata.Old()
    out = {"dadsfam": old} if old.there() else {}
    for e in edgedata.profiles():
        out["edge-" + hashlib.sha256(os.fsencode(e.folder)).hexdigest()[:12]] = e
    return out


def _listed(found):
    several = sum(k != "dadsfam" for k in found) > 1
    return [{"id": k, "browser": r.browser, "profile": r.label() if several and k != "dadsfam" else ""} for k, r in found.items()]


# ------------------------------------------------------------------------------------------------ the helper

def _read_message(stream):
    head = stream.read(4)
    if len(head) < 4:
        return None
    n = struct.unpack("=I", head)[0]
    if n > 1 << 16:
        return None
    data = json.loads(stream.read(n).decode("utf-8"))
    return data if isinstance(data, dict) else None


def answer(message, places=None, start=None):
    """What the helper says to one message of the page."""
    places = places or util.Places()
    what = message.get("what")
    last = util.read_json(os.path.join(places.data, RESULT))
    if what == "peek":                              # quick, for the start page: is there anything at all?
        return {"ok": True, "sources": [k.partition("-")[0] for k in sources()], "last": last}
    if what == "list":
        return {"ok": True, "sources": _listed(sources()), "last": last}
    if what in ("look", "start"):
        old = sources().get(message.get("source"))
        if not old:
            return {"ok": False, "problem": "That browser's data isn't there any more. Nothing was changed."}
    if what == "look":
        with old:
            return {"ok": True, "browser": old.browser, **old.look()}
    if what == "start":
        choice = {k: bool(message.get(k)) for k in WHAT}
        if not any(choice.values()):
            return {"ok": False, "problem": "Nothing was chosen."}
        primary = message.get("primary") or ""
        if not isinstance(primary, str):
            return {"ok": False, "problem": "That isn't a password."}
        if choice["passwords"]:
            with old:
                old.check_primary(primary)          # before anything closes
        (start or _start_job)(places, {**choice, "source": message["source"], "primary": primary})
        return {"ok": True}
    return {"ok": False, "problem": "Meerkat's page and its helper don't match. Close Meerkat and open it again."}


def host():
    """The browser starts this for one message of Meerkat's page: a length and JSON in, the same out."""
    if util.WINDOWS:
        import msvcrt
        msvcrt.setmode(0, os.O_BINARY)
        msvcrt.setmode(1, os.O_BINARY)
    message = _read_message(sys.stdin.buffer)
    if message is None:
        return 1
    try:
        reply = answer(message)
    except NeedsPrimary as e:
        reply = {"ok": False, "primary": True, "problem": str(e)}
    except OldProblem as e:
        reply = {"ok": False, "problem": str(e)}
    except Exception as e:  # noqa: BLE001
        util.log(f"bringing over: {type(e).__name__}")
        reply = {"ok": False, "problem": "Something went wrong. Nothing was changed."}
    data = json.dumps(reply).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()
    return 0


def _start_job(places, choice):
    """The job outlives the browser that asked for it. What was chosen goes through a pipe, never on a command line."""
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.PIPE, "close_fds": True}
    if util.WINDOWS:
        cmd, p = [os.path.join(places.install, "DadsFam Meerkat.exe"), "--bring-over"], None
        for flags in (0x00000208 | 0x01000000, 0x00000208):      # detached, a group of its own (and out of any job)
            try:
                p = subprocess.Popen(cmd, creationflags=flags, **quiet)
                break
            except OSError:
                continue
        if p is None:
            raise OldProblem("Meerkat's helper couldn't start. Nothing was changed.")
    else:
        p = subprocess.Popen([sys.executable, "-I", os.path.join(util.APP, "run.py"), "bring-over"],
                             start_new_session=True, cwd="/", **quiet)
    p.stdin.write(json.dumps(choice).encode("utf-8"))
    p.stdin.close()


# ------------------------------------------------------------------------------------------------ closing the browser

def _open_browser(profile):
    """The process number of the browser that has this profile open, 0 when that isn't known, None when none has."""
    if util.WINDOWS:
        lock = os.path.join(profile, "lockfile")    # there as long as the browser runs; it can't be removed then
        try:
            os.unlink(lock)
        except FileNotFoundError:
            return None
        except OSError:
            return 0
        return None
    try:
        pid = int(os.readlink(os.path.join(profile, "SingletonLock")).rpartition("-")[2])
        exe = os.readlink(f"/proc/{pid}/exe")
    except (OSError, ValueError):
        return None                                 # none, or the leftover of one that ended badly
    return pid if os.path.basename(exe.removesuffix(" (deleted)")) == "chrome" else None


def _windows_goodbye(engines):
    """Tells our browser's windows that the session ends, as Windows does when the person signs out: the browser keeps
    its open tabs for next time and closes."""
    import ctypes
    from ctypes import wintypes
    from .cli import _windows_browsers
    ours = _windows_browsers(engines)
    u = ctypes.WinDLL("user32")
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows.argtypes = [proc, wintypes.LPARAM]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT,
                                      wintypes.UINT, ctypes.c_void_p]
    found = []

    def each(w, _):
        pid, name = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
        u.GetWindowThreadProcessId(w, ctypes.byref(pid))
        u.GetClassNameW(w, name, 64)
        if pid.value in ours and name.value.startswith("Chrome_WidgetWin_") and u.IsWindowVisible(w):
            found.append(w)
        return True
    u.EnumWindows(proc(each), 0)
    for message, wparam in ((0x0011, 0), (0x0016, 1)):           # WM_QUERYENDSESSION, WM_ENDSESSION
        for w in found:
            u.SendMessageTimeoutW(w, message, wparam, 0, 0x0002, 10000, None)


def close_browser(places):
    pid = _open_browser(places.profile)
    if pid is None:
        return
    time.sleep(1)                                   # the page shows that it starts
    if util.WINDOWS:
        _windows_goodbye(places.engines)
    else:
        os.kill(pid, signal.SIGTERM)
    end = time.monotonic() + CLOSE_WAIT
    while time.monotonic() < end:
        if _open_browser(places.profile) is None:
            time.sleep(0.5)
            return
        time.sleep(0.2)
    raise OldProblem("Meerkat didn't close, so nothing was brought over. Close all its windows and try again.")


# ------------------------------------------------------------------------------------------------ into the engine

# Adds one lot of bookmarks: [[folder names], title, address]. Same folder and address: it is there already.
_ADD_BOOKMARKS = """(async lot => {
  const at = window.meerkatFolders ??= new Map(), here = window.meerkatHere ??= new Map(), out = [0, 0, 0];
  const inside = async id => {
    if (!here.has(id)) here.set(id, new Set((await chrome.bookmarks.getChildren(id)).filter(n => n.url).map(n => n.url)));
    return here.get(id);
  };
  if (!at.size) for (const n of await chrome.bookmarks.getChildren("0"))
    at.set(JSON.stringify([n.folderType == "bookmarks-bar" || n.id == "1" ? "bar" : n.folderType == "other" || n.id == "2" ? "other" : n.id]), n.id);
  for (const [path, title, url] of lot) {
    try {
      let id = at.get(JSON.stringify(path.slice(0, 1)));
      for (let i = 2; i <= path.length; i++) {
        const key = JSON.stringify(path.slice(0, i));
        if (!at.has(key)) {
          const same = (await chrome.bookmarks.getChildren(id)).find(n => !n.url && n.title == path[i - 1]);
          at.set(key, (same ?? await chrome.bookmarks.create({ parentId: id, title: path[i - 1] })).id);
        }
        id = at.get(key);
      }
      const has = await inside(id), href = URL.canParse(url) ? new URL(url).href : url;
      if (has.has(url) || has.has(href)) { out[1]++; continue; }
      has.add((await chrome.bookmarks.create({ parentId: id, title, url })).url);
      out[0]++;
    } catch (e) { out[2]++; }
  }
  return out;
})(%s)"""

# Returns which ones the engine took. It says so before they are written down (see _written), and what came over is
# counted afterwards, from what is really there.
_ADD_PASSWORDS = """(async lot => {
  const took = [];
  for (const [url, username, password] of lot) try {
    took.push(await new Promise(done => chrome.passwordsPrivate.addPassword(
      { url, username, password, note: "", useAccountStore: false }, () => done(!chrome.runtime.lastError))));
  } catch (e) { took.push(false); }
  return took;
})(%s)"""


def _flat(nodes, path):
    for n in nodes:
        if "children" in n:
            yield from _flat(n["children"], path + [n["title"]])
        else:
            yield [path, n["title"], n["url"]]


def _realm(url):
    return url.rstrip("/").lower() + "/"


def _saved_logins(profile, running=False):
    """Which names on which sites Meerkat has a password for (their passwords aren't read). running: the engine is open
    and keeps the file locked; it is read all the same, which can fail now and then (sqlite3.Error)."""
    path = os.path.join(profile, "Default", "Login Data")
    if not os.path.isfile(path):
        return set()
    from urllib.request import pathname2url
    db = sqlite3.connect(f"file:{pathname2url(path)}?mode=ro" + ("&immutable=1" if running else ""), uri=True, timeout=10)
    try:
        return {(_realm(r or ""), u or "") for r, u in
                db.execute("SELECT signon_realm, username_value FROM logins WHERE blacklisted_by_user = 0")}
    finally:
        db.close()


def _written(profile, names, first=20, still=5):
    """Waits until the running engine has written these (site, name) pairs down. It says "done" when it has only put a
    password in its queue, and an engine that is closed before its password file is open drops the whole queue: up to
    1.2.0, passwords that came over without bookmarks were mostly lost that way. False when nothing came for `first`
    seconds, or nothing more for `still` seconds: the ones that are missing are counted and told."""
    seen, last = 0, time.monotonic()
    while True:
        try:
            there = len(names & _saved_logins(profile, running=True))
        except sqlite3.Error:                       # read in the middle of a change
            there = seen
        if there == len(names):
            return True
        if there > seen:
            seen, last = there, time.monotonic()
        if time.monotonic() - last > (still if seen else first):
            return False
        time.sleep(0.1)


class Job:
    """The job itself. report() gets where it stands, for the window; should_stop belongs to the window (gui.py): this
    job always finishes."""

    def __init__(self, choice, places=None, report=None, headless=("--headless=new", "--disable-gpu")):
        self.p = places or util.Places()
        self.choice, self.headless = choice, list(headless)
        self.report = report or (lambda info: None)
        self.should_stop = lambda: False
        self.result = {"time": util.iso(util.now())}
        self.ran = False

    def say(self, step, text, got=None, total=None):
        self.report({"step": step, "text": text, "got": got, "total": total})

    def run(self):
        """Never raises: what went wrong is in the result, for the page."""
        self.ran = True
        lock = util.Lock(os.path.join(self.p.data, "bring-over.lock"))
        if not lock.take(wait=0):
            return self.result
        try:
            self._work()
        except OldProblem as e:
            self.result["problem"] = str(e)
        except Exception as e:  # noqa: BLE001 - its words could hold something private: only the kind goes to the log
            util.log(f"bringing over: {type(e).__name__}")
            self.result["problem"] = "Something went wrong half-way. What came over is listed here; you can try again safely."
        finally:
            self.choice["primary"] = ""
            util.log("brought over: " + json.dumps(self.result))
            util.write_json(os.path.join(self.p.data, RESULT), self.result, 0o600)
            lock.drop()
        return self.result

    def _work(self):
        c = self.choice
        old = sources().get(c.get("source"))
        if not old:
            raise OldProblem("That browser's data isn't there any more. Nothing was changed.")
        self.result["browser"] = old.browser
        self.say("reading", f"Reading {old.browser}…")
        with old:
            tree = old.bookmarks() if c.get("bookmarks") else {"bar": [], "other": []}
            marks = [m for part in ("bar", "other") for m in _flat(tree[part], [part])]
            visits = old.history() if c.get("history") else []
            logins, windows, bad = old.passwords(c.get("primary") or "") if c.get("passwords") else ([], 0, 0)
        self.say("closing", "Closing Meerkat for a moment…")
        close_browser(self.p)
        if c.get("passwords"):
            have = _saved_logins(self.p.profile)
            new = [x for x in logins if (_realm(x["url"]), x["username"]) not in have]
            self.result["passwords"] = {"added": 0, "already": len(logins) - len(new), "windows": windows, "bad": bad + len(new)}
        else:
            new = []
        if c.get("bookmarks"):
            self.result["bookmarks"] = {"added": 0, "already": 0, "bad": 0}
        try:
            if marks or new:
                self._through_engine(marks, new)
        finally:
            if new:
                now = _saved_logins(self.p.profile)
                came = sum((_realm(x["url"]), x["username"]) in now for x in new)
                self.result["passwords"].update(added=came, bad=bad + len(new) - came)
        if c.get("history"):
            self.say("history", "Bringing your history…")
            self.result["history"] = add_history(os.path.join(self.p.profile, "Default", "History"), visits)
        self.say("opening", "Opening Meerkat again…")

    def _engine(self):
        if util.WINDOWS:
            return os.path.join(self.p.engines, util.read_text(self.p.current).strip())
        return os.path.realpath(self.p.engine_link)

    def _through_engine(self, marks, logins):
        engine, default = self._engine(), os.path.join(self.p.profile, "Default")
        tabs, aside = os.path.join(default, "Sessions"), os.path.join(default, ASIDE)
        if os.path.isdir(aside):                    # a job before this one was cut off: those are the person's tabs
            shutil.rmtree(tabs, ignore_errors=True)
        elif os.path.isdir(tabs):
            util.rename(tabs, aside)
        cmd = [os.path.join(engine, "chrome.exe" if util.WINDOWS else "chrome"), *self.headless,
               f"--user-data-dir={self.p.profile}", "--no-first-run", "--no-default-browser-check",
               "--load-extension=" + ",".join(layer.extension_dirs(engine)),
               "--host-resolver-rules=MAP * ~NOTFOUND", "--no-pings", *selftest.EXTRA, "about:blank"]
        proc, cdp = layercheck._start(cmd, subprocess.DEVNULL, dict(os.environ))
        try:
            self.say("engine", "Getting the engine ready…")
            if marks:
                page = self._open(cdp, "chrome://bookmarks/", "typeof chrome.bookmarks?.create == 'function'")
                for i in range(0, len(marks), 100):
                    self.say("bookmarks", "Bringing your bookmarks…", i, len(marks))
                    lot = cdp.evaluate(page, _ADD_BOOKMARKS % json.dumps(marks[i:i + 100]), 120)
                    for k, n in zip(("added", "already", "bad"), lot):
                        self.result["bookmarks"][k] += n
            if logins:
                page = self._open(cdp, "chrome://password-manager/passwords", "typeof chrome.passwordsPrivate?.addPassword == 'function'")
                took = set()
                for i in range(0, len(logins), 25):
                    self.say("passwords", "Bringing your passwords…", i, len(logins))
                    lot = logins[i:i + 25]
                    ok = cdp.evaluate(page, _ADD_PASSWORDS % json.dumps([[x["url"], x["username"], x["password"]] for x in lot]), 120)
                    took |= {(_realm(x["url"]), x["username"]) for x, yes in zip(lot, ok) if yes}
                if not _written(self.p.profile, took):
                    util.log("bringing over: the engine didn't write every password down in time")
        finally:
            try:
                cdp.call("Browser.close", timeout=10)   # writes everything down first
            except (layercheck.Failed, RuntimeError):
                pass
            layercheck._stop(proc, wait=30)
            cdp.close()
            end = time.monotonic() + 15
            while _open_browser(self.p.profile) is not None and time.monotonic() < end:
                time.sleep(0.2)
            if os.path.isdir(aside):
                shutil.rmtree(tabs, ignore_errors=True)
                util.rename(aside, tabs)

    @staticmethod
    def _open(cdp, url, ready):
        target, page = cdp.open(url)
        end = time.monotonic() + 45
        while time.monotonic() < end:
            try:
                if cdp.evaluate(page, ready, 10):
                    return page
            except RuntimeError:
                pass
            time.sleep(0.2)
        raise OldProblem("The engine didn't take your things. Nothing was lost; you can try again.")


# ------------------------------------------------------------------------------------------------ history

_URL = {"url", "title", "visit_count", "typed_count", "last_visit_time", "hidden"}
_VISIT = {"url", "visit_time", "from_visit", "transition", "segment_id", "visit_duration"}


def _fits(db, table, ours):
    """Does this table take a row with our columns? (A later engine could ask for more.)"""
    cols = list(db.execute(f"PRAGMA table_info({table})"))
    names = {c[1] for c in cols}
    return ours <= names and not [c for c in cols if c[3] and c[4] is None and not c[5] and c[1] not in ours]


def add_history(path, visits):
    """Puts visits (olddata.Old.history) into the engine's history database, which no browser may have open. One
    transaction: all of them or none. {"added", "already"} count visits; "sites" counts addresses that weren't there."""
    if not os.path.isfile(path):
        raise OldProblem("Meerkat's own history isn't there yet. Open a page or two and try again.")
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    try:
        db.execute("BEGIN EXCLUSIVE")
        if not (_fits(db, "urls", _URL) and _fits(db, "visits", _VISIT) and _fits(db, "visit_source", {"id", "source"})):
            raise OldProblem("This engine keeps history in a new way, so history couldn't come over. The rest did.")
        known = {u: i for i, u in db.execute("SELECT id, url FROM urls ORDER BY id DESC")}
        before = set(db.execute("SELECT url, visit_time FROM visits"))
        added = already = sites = 0
        totals = {}
        for url, title, when, kind in visits:
            t = int(round((when + EPOCH) * 1e6))
            i = known.get(url)
            if i is None:
                i = known[url] = db.execute("INSERT INTO urls (url, title, visit_count, typed_count, last_visit_time, hidden) "
                                            "VALUES (?, ?, 0, 0, 0, 0)", (url, title)).lastrowid
                sites += 1
            if (i, t) in before:
                already += 1
                continue
            before.add((i, t))
            v = db.execute("INSERT INTO visits (url, visit_time, from_visit, transition, segment_id, visit_duration) "
                           "VALUES (?, ?, 0, ?, 0, 0)", (i, t, CORE[kind] | WHOLE_CHAIN)).lastrowid
            db.execute("INSERT OR REPLACE INTO visit_source (id, source) VALUES (?, ?)", (v, FROM_FIREFOX))
            n = totals.setdefault(i, [0, 0, 0, ""])
            n[0] += 1
            n[1] += kind == olddata.TYPED
            n[2] = max(n[2], t)
            n[3] = title or n[3]
            added += 1
        db.executemany("UPDATE urls SET visit_count = visit_count + ?, typed_count = typed_count + ?, "
                       "last_visit_time = MAX(last_visit_time, ?), title = CASE WHEN COALESCE(title, '') = '' THEN ? ELSE title END "
                       "WHERE id = ?", [(*n, i) for i, n in totals.items()])
        db.execute("COMMIT")
        return {"added": added, "already": already, "sites": sites}
    except sqlite3.Error as e:
        raise OldProblem("Meerkat's history couldn't be changed, so history didn't come over. The rest did.") from e
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")
        db.close()


# ------------------------------------------------------------------------------------------------ the command

def command(pipe):
    """run.py bring-over: the job, with what was chosen on its standard input. Linux shows its own window and opens the
    browser again; on Windows the starter does both, from progress lines (--pipe)."""
    try:
        choice = json.loads(sys.stdin.buffer.read(1 << 16).decode("utf-8"))
    except ValueError:
        return 1
    from . import gui
    places = util.Places()
    job = Job(choice, places)
    if pipe:
        job.report = lambda info: print(json.dumps({**info, "fraction": round(gui.overall(info), 4)}), flush=True)
        job.run()
        print(json.dumps({"done": True}), flush=True)
        return 0
    gui.HEADING, gui.FIRST = HEADING, FIRST
    try:
        gui.run_with_window(job.run, job, os.path.join(places.layer, "pictures", "meerkat-64.png"))
        if not job.ran:
            job.run()                               # the window couldn't open: the job still gets done
    finally:
        starter = os.environ.get("CHROME_WRAPPER") or "/usr/bin/dadsfam-meerkat"
        subprocess.Popen([starter, _page_url(places)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True, cwd=os.path.expanduser("~"))
    return 0
